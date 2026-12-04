"""Microservicio de IA "Ángel" - LoveMakeup C.A.

Ejecutar:  uvicorn main:app --reload --port 8000
Docs automáticas (Swagger):  http://localhost:8000/docs
"""
import asyncio
import logging
import re
import time
from contextlib import asynccontextmanager
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import httpx

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

import db
import seed
from auth import verificar_token
from config import get_settings
from llm import describir_imagen, generar_embedding, redactar_respuesta
from nlp import (
    es_saludo,
    extraer_perfil,
    se_refiere_a_tercera_persona,
    texto_para_embedding,
)
from schemas import (
    ConsultaChat,
    MensajeHistorial,
    Producto,
    RespuestaChat,
    SolicitudReindexacion,
)

log = logging.getLogger("angel")
logging.basicConfig(level=logging.INFO)

_cache_dolar: dict | None = None
_cache_dolar_desde: float = 0.0
_lock_dolar = asyncio.Lock()


def _requiere_conversion_dolar(mensaje: str) -> bool:
    texto = mensaje.casefold()
    return any(
        clave in texto
        for clave in (
            "dólar", "dolar", "bolívar", "bolivar", "bolívares",
            "bolivares", " bs", "bs.", "usd", "tasa",
            "convertir", "conversión", "conversion", "equivale",
        )
    )


def _buscar_monto_usd(mensaje: str) -> Decimal | None:
    texto = mensaje.casefold().replace(",", ".")
    montos = re.findall(r"(?:\$|usd)\s*([0-9]+(?:\.[0-9]+)?)", texto)
    if not montos:
        montos = re.findall(
            r"([0-9]+(?:\.[0-9]+)?)[ ]*(?:d[oó]lares?|usd)",
            texto,
        )
    if not montos:
        return None
    try:
        return Decimal(montos[-1])
    except InvalidOperation:
        return None


def _seleccionar_tasa_dolar(datos, fuente_preferida: str) -> dict:
    if isinstance(datos, dict):
        return datos
    if not isinstance(datos, list):
        raise ValueError("DolarAPI devolvió un formato inesperado")

    preferida = fuente_preferida.casefold()
    for registro in datos:
        if isinstance(registro, dict):
            nombre = str(registro.get("fuente") or registro.get("nombre") or "").casefold()
            if nombre == preferida:
                return registro
    for registro in datos:
        if isinstance(registro, dict):
            nombre = str(registro.get("fuente") or registro.get("nombre") or "").casefold()
            if nombre in {"oficial", "bcv"}:
                return registro
    if datos and isinstance(datos[0], dict):
        return datos[0]
    raise ValueError("DolarAPI no devolvió ninguna tasa")


async def obtener_tasa_dolar() -> dict:
    """Consulta DolarAPI con caché en memoria y falla sin afectar el chat."""
    global _cache_dolar, _cache_dolar_desde

    ajustes = get_settings()
    ahora = time.monotonic()
    if _cache_dolar is not None and ahora - _cache_dolar_desde < ajustes.dolar_api_cache_segundos:
        return _cache_dolar

    async with _lock_dolar:
        ahora = time.monotonic()
        if _cache_dolar is not None and ahora - _cache_dolar_desde < ajustes.dolar_api_cache_segundos:
            return _cache_dolar

        async with httpx.AsyncClient(timeout=ajustes.dolar_api_timeout_segundos) as cliente:
            respuesta = await cliente.get(ajustes.dolar_api_url)
            respuesta.raise_for_status()
            datos = respuesta.json()

        registro = _seleccionar_tasa_dolar(datos, ajustes.dolar_api_fuente)
        valor = registro.get("promedio")
        if valor is None:
            valor = registro.get("venta")
        if valor is None:
            valor = registro.get("precio")
        tasa = float(valor)
        if tasa <= 0:
            raise ValueError("DolarAPI devolvió una tasa no positiva")

        _cache_dolar = {
            "fuente": str(
                registro.get("fuente")
                or registro.get("nombre")
                or ajustes.dolar_api_fuente
            ),
            "tasa_bs_por_usd": tasa,
            "fecha_actualizacion": (
                registro.get("fechaActualizacion")
                or registro.get("fecha")
            ),
        }
        _cache_dolar_desde = time.monotonic()
        return _cache_dolar


def _widget_solo_saludo(historial: list[MensajeHistorial]) -> bool:
    mensajes_usuario = [h for h in historial if h.rol == "usuario"]
    if len(historial) > 2:
        return False
    if len(mensajes_usuario) == 1:
        return es_saludo(mensajes_usuario[0].contenido)
    if len(historial) == 1 and historial[0].rol == "asistente":
        contenido = historial[0].contenido.casefold().replace("¡", "").replace("!", "")
        contenido = " ".join(contenido.split())
        return contenido.startswith("hola soy angel") and "ayud" in contenido
    return False


def _seleccionar_historial(
    historial_widget: list[MensajeHistorial] | None,
    historial_bd: list[MensajeHistorial],
) -> tuple[list[MensajeHistorial], str]:
    if historial_widget and not _widget_solo_saludo(historial_widget):
        return historial_widget, "widget"
    if historial_widget and _widget_solo_saludo(historial_widget) and historial_bd:
        return historial_bd, "bd_visita_anterior"
    if historial_widget:
        return historial_widget, "widget"
    return [], "ninguna"


def _mensaje_con_contexto(mensaje: str, historial: list[MensajeHistorial]) -> str:
    if len(mensaje.split()) > 6:
        return mensaje
    perfil_actual = extraer_perfil(mensaje)
    if (
        perfil_actual.tipo_piel
        or perfil_actual.necesidades
        or perfil_actual.precio_max is not None
        or perfil_actual.categoria
        or perfil_actual.marca
    ):
        return mensaje
    mensajes_anteriores = [
        turno.contenido for turno in historial if turno.rol == "usuario"
    ][-2:]
    return " ".join([*mensajes_anteriores, mensaje])


def _categoria_en_historial(historial: list[MensajeHistorial]) -> str | None:
    for turno in reversed(historial):
        if turno.rol == "usuario":
            categoria = extraer_perfil(turno.contenido).categoria
            if categoria:
                return categoria
    return None


# --- Worker de indexado automático -------------------------------------------
# Sustituye al reindexado externo: los productos activos sin embedding
# (congelados) se indexan desde la MISMA pool de db.py, una llamada OpenRouter
# por producto, y solo cuando la app lleva WORKER_INACTIVIDAD_SEGUNDOS sin
# atender peticiones. Si vuelve el tráfico a mitad de pasada, se corta y el
# resto espera al siguiente ciclo. La cola es implícita (embedding IS NULL):
# sobrevive a reinicios sin tablas ni servicios extra.

_ultima_actividad: float = time.monotonic()  # arranca "activo": gracia inicial


def _marcar_actividad() -> None:
    """Registra que la app está atendiendo una petición (reloj monotónico)."""
    global _ultima_actividad
    _ultima_actividad = time.monotonic()


async def worker_cola() -> None:
    """Tarea de fondo del lifespan: vigila la cola de congelados.

    Nunca muere: cualquier error se loggea y se reintenta en el próximo
    intervalo; los fallos del worker jamás afectan al chat.
    """
    s = get_settings()
    log.info(
        "Worker de indexado activo (cada %ds; reposo >%ds; lote %d)",
        s.worker_intervalo_segundos,
        s.worker_inactividad_segundos,
        s.worker_lote,
    )
    while True:
        await asyncio.sleep(s.worker_intervalo_segundos)
        try:
            await _pasada_worker()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Worker: ciclo falló; reintenta en el próximo intervalo")


async def _pasada_worker() -> None:
    """Una pasada: indexa hasta WORKER_LOTE congelados si la app está en reposo."""
    if seed.client is None:  # sin OPENROUTER_API_KEY no hay embeddings posibles
        return
    s = get_settings()
    pendientes = await db.traer_pendientes(s.worker_lote)
    if not pendientes:
        return
    if time.monotonic() - _ultima_actividad < s.worker_inactividad_segundos:
        log.info(
            "Worker: %d producto(s) congelado(s), pero hubo actividad reciente; espera",
            len(pendientes),
        )
        return
    log.info("Worker: app en reposo; indexando %d producto(s) congelado(s)", len(pendientes))
    for fila in pendientes:
        # Re-chequeo por producto: si vuelve el tráfico, corta de inmediato.
        if time.monotonic() - _ultima_actividad < s.worker_inactividad_segundos:
            log.info("Worker: volvió el tráfico; el resto espera al próximo ciclo")
            return
        try:
            texto = seed.texto_de_producto(
                fila["nombre"], fila["descripcion"], fila["categoria"],
                fila["marca"], fila["tipo_piel"], fila["ingredientes_activos"],
            )
            vector = await seed.embed(texto)
            await db.guardar_embedding(fila["id_producto"], vector)
        except Exception:
            log.exception(
                "Worker: falló el indexado del producto ID %s; corta la pasada "
                "(se reintenta en el próximo ciclo)",
                fila["id_producto"],
            )
            return  # backoff natural: sin martillear OpenRouter
        log.info(
            "Worker: producto ID %s ('%s') indexado",
            fila["id_producto"],
            fila["nombre"] or "sin nombre",
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.init_pool()
    tarea_worker: asyncio.Task | None = None
    if get_settings().worker_activo:
        tarea_worker = asyncio.create_task(worker_cola())
    try:
        yield
    finally:
        if tarea_worker is not None:
            tarea_worker.cancel()
            try:
                await tarea_worker
            except asyncio.CancelledError:
                log.info("Worker de indexado detenido")
        await db.close_pool()
        await seed.cerrar_cliente()


app = FastAPI(title="Ángel - Asesor de belleza LoveMakeup", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",")],
    allow_methods=["POST", "GET"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/health")
async def health():
    try:
        await db.healthcheck()
    except Exception as e:
        log.exception("Health check de base de datos falló")
        raise HTTPException(503, "Base de datos no disponible") from e
    respuesta: dict = {"status": "ok"}
    try:
        # Cola del worker: si crece y no baja, algo falló en la indexación.
        respuesta["pendientes_indexar"] = await db.contar_pendientes()
    except Exception:
        log.exception("Health: no se pudo contar los pendientes de indexado")
    return respuesta


@app.get("/api/tasa")
async def tasa_actual():
    """Devuelve la tasa actual utilizada para conversiones USD a bolívares."""
    try:
        return await obtener_tasa_dolar()
    except Exception as e:
        log.exception("No se pudo consultar DolarAPI")
        raise HTTPException(
            502,
            "No se pudo obtener la tasa de cambio desde DolarAPI",
        ) from e


@app.post("/api/reindexar")
async def reindexar(
    solicitud: SolicitudReindexacion,
    usuario_payload: dict = Depends(verificar_token),
):
    if usuario_payload.get("scope") != "angel:reindex":
        raise HTTPException(403, "El token no tiene permiso para reindexar")

    _marcar_actividad()  # una reindexación por API también es actividad
    try:
        procesados = await seed.ejecutar_reindexacion(
            solicitud.tipo,
            id=solicitud.id,
            ids=solicitud.ids,
            solo_pendientes=solicitud.solo_pendientes,
        )
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except seed.ErrorReindexacion as e:
        log.exception("Reindexación parcial de %s", solicitud.tipo)
        cantidad = sum(e.procesados.values())
        raise HTTPException(
            502,
            detail={
                "mensaje": f"{e}. Se procesaron {cantidad} registro(s) antes del fallo.",
                "procesados": cantidad,
                "detalle": e.procesados,
            },
        ) from e
    except Exception as e:
        log.exception("Falló la reindexación de %s", solicitud.tipo)
        raise HTTPException(
            502,
            detail={
                "mensaje": (
                    "No se pudo completar la reindexación. Revise la conexión con "
                    "MariaDB, la configuración de OpenRouter y los logs del servicio."
                ),
                "procesados": 0,
                "detalle": {},
            },
        ) from e

    total = sum(procesados.values())
    return {
        "estado": "completado",
        "tipo": solicitud.tipo,
        "procesados": total,
        "detalle": procesados,
        "mensaje": (
            f"Reindexación completada: {total} registro(s) procesado(s)"
            if total
            else "No había registros que reindexar"
        ),
    }


@app.post("/api/chat", response_model=RespuestaChat)
async def chat(consulta: ConsultaChat, usuario_payload: dict = Depends(verificar_token)):
    t0 = time.perf_counter()
    _marcar_actividad()  # el worker no indexa mientras haya tráfico

    # Identidad real (memoria por usuario): sub del token. Invitados = anon_*
    usuario = (usuario_payload or {}).get("sub") or ""
    es_anonimo = usuario.startswith("anon")

    mensaje = consulta.mensaje.strip()
    if not mensaje:
        raise HTTPException(422, "El mensaje no puede estar vacío")

    # 1) Memoria: el historial del widget representa la conversación activa.
    # La BD solo aporta contexto anterior si el widget contiene únicamente un saludo.
    historial_bd: list[MensajeHistorial] = []
    if (
        usuario
        and not es_anonimo
        and consulta.historial
        and _widget_solo_saludo(consulta.historial)
    ):
        try:
            historial_bd = await db.leer_conversacion(
                usuario, get_settings().historial_prompt
            )
        except Exception:
            log.exception("No se pudo leer la memoria del usuario; sigue sin memoria")
    historial, fuente = _seleccionar_historial(consulta.historial, historial_bd)
    mensaje_contextualizado = _mensaje_con_contexto(mensaje, historial)

    # 1b) Fase de visión: describir la(s) foto(s) si el cliente envió imágenes.
    #     La descripción es texto: entra al perfil, al embedding y al prompt.
    descripcion_foto = ""
    if consulta.imagenes:
        try:
            descripcion_foto = await describir_imagen(consulta.imagenes, mensaje)
            if descripcion_foto:
                log.info("Visión: %s", descripcion_foto[:120])
        except Exception:
            log.exception("Fase de visión falló; continúa solo con texto")

    consulta_sobre_persona_en_foto = bool(consulta.imagenes) and (
        se_refiere_a_tercera_persona(mensaje)
    )
    categoria_contextual = (
        _categoria_en_historial(historial) if consulta_sobre_persona_en_foto else None
    )
    if consulta_sobre_persona_en_foto:
        mensaje_contextualizado = " ".join(
            parte
            for parte in (
                f"Categoría {categoria_contextual}." if categoria_contextual else "",
                mensaje,
            )
            if parte
        )
        texto_perfil = mensaje + (
            " " + descripcion_foto if descripcion_foto else ""
        )
    else:
        texto_perfil = mensaje_contextualizado + (
            " " + descripcion_foto if descripcion_foto else ""
        )

    saludo_aislado = es_saludo(mensaje) and not consulta.imagenes
    if saludo_aislado:
        texto_perfil = mensaje
    perfil = extraer_perfil(texto_perfil)
    if consulta_sobre_persona_en_foto and categoria_contextual and not perfil.categoria:
        perfil.categoria = categoria_contextual
    productos: list[Producto] = []
    persistible = True

    if saludo_aislado:
        texto = "¡Hola! ¿En qué te puedo ayudar hoy? 😊"
        log.info(
            "Chat de saludo: hist_widget=%d hist_bd=%d usando=%s",
            len(consulta.historial or []),
            len(historial_bd),
            fuente,
        )
    else:
        # Los mensajes cortos heredan dos mensajes previos del usuario para
        # perfilar y buscar; el texto actual se conserva aparte para redactar.
        texto_embedding = texto_para_embedding(
            mensaje_contextualizado, perfil, descripcion_foto
        )
        try:
            vec = await generar_embedding(texto_embedding)
        except Exception as e:
            log.exception("Error generando embedding")
            raise HTTPException(502, "Error en el servicio de IA") from e

        try:
            productos = await db.buscar_productos(vec, perfil, limite=5)
        except db.CatalogoSinIndexarError as e:
            log.error("%s", e)
            raise HTTPException(503, str(e)) from e

        try:
            fichas = await db.buscar_conocimiento(vec)
        except Exception:
            log.exception("No se pudo buscar en la base de conocimiento")
            fichas = []

        log.info(
            "hist_widget=%d hist_bd=%d usando=%s emb=%r prods=%s",
            len(consulta.historial or []),
            len(historial_bd),
            fuente,
            texto_embedding[:80],
            [p.id for p in productos],
        )
        tasa_dolar = None
        conversion_dolar = None
        if _requiere_conversion_dolar(mensaje):
            try:
                tasa_dolar = await obtener_tasa_dolar()
                monto_usd = _buscar_monto_usd(mensaje)
                if monto_usd is not None:
                    monto_bs = (
                        monto_usd * Decimal(str(tasa_dolar["tasa_bs_por_usd"]))
                    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    conversion_dolar = (
                        f"USD {monto_usd:.2f} × "
                        f"{tasa_dolar['tasa_bs_por_usd']:,.2f} Bs/USD = "
                        f"Bs. {monto_bs:,.2f}"
                    )
            except Exception:
                log.exception("No se pudo consultar DolarAPI; continúa sin conversión")

        resultado = await redactar_respuesta(
            mensaje,
            perfil,
            productos,
            descripcion_foto,
            historial,
            fichas,
            historial_visita_anterior=fuente == "bd_visita_anterior",
            consulta_sobre_persona_en_foto=consulta_sobre_persona_en_foto,
            tasa_dolar=tasa_dolar,
            conversion_dolar=conversion_dolar,
        )
        texto = resultado.texto
        persistible = resultado.persistible

    # 5) Memoria: guardar el intercambio (best-effort; solo usuarios reales)
    if usuario and not es_anonimo and persistible:
        try:
            await db.guardar_conversacion(
                usuario,
                [("usuario", mensaje[:4000]), ("asistente", texto[:4000])],
            )
        except Exception:
            log.exception("No se pudo guardar la conversación en memoria")

    log.info("chat atendido en %.0f ms", (time.perf_counter() - t0) * 1000)
    return RespuestaChat(respuesta=texto, perfil=perfil, productos=productos)
