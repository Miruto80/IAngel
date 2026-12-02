"""Microservicio de IA "Ángel" - LoveMakeup C.A.

Ejecutar:  uvicorn main:app --reload --port 8000
Docs automáticas (Swagger):  http://localhost:8000/docs
"""
import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

import db
import seed
from auth import verificar_token
from config import get_settings
from llm import describir_imagen, generar_embedding, redactar_respuesta
from nlp import extraer_perfil, texto_para_embedding
from schemas import (
    ConsultaChat,
    MensajeHistorial,
    RespuestaChat,
    SolicitudReindexacion,
)

log = logging.getLogger("angel")
logging.basicConfig(level=logging.INFO)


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

    # 1) PLN: perfil del usuario (RF-01)
    perfil = extraer_perfil(mensaje)

    # 1a) Memoria: historial del usuario desde la BD; respaldo con el que
    #     mandó el widget si la memoria aún no existe.
    historial_bd: list[MensajeHistorial] = []
    if usuario and not es_anonimo:
        try:
            historial_bd = await db.leer_conversacion(
                usuario, get_settings().historial_prompt
            )
        except Exception:
            log.exception("No se pudo leer la memoria del usuario; sigue sin memoria")
    if historial_bd:
        historial = historial_bd
        fuente = "bd"
    elif consulta.historial:
        historial = consulta.historial
        fuente = "widget"
    else:
        historial = []
        fuente = "ninguna"

    # 1b) Fase de visión: describir la(s) foto(s) si el cliente envió imágenes.
    #     La descripción es texto: entra al perfil, al embedding y al prompt.
    descripcion_foto = ""
    if consulta.imagenes:
        try:
            descripcion_foto = await describir_imagen(consulta.imagenes, mensaje)
            if descripcion_foto:
                perfil = extraer_perfil(mensaje + " " + descripcion_foto)
                log.info("Visión: %s", descripcion_foto[:120])
        except Exception:
            log.exception("Fase de visión falló; continúa solo con texto")

    # 2) Embedding de la consulta
    try:
        vec = await generar_embedding(texto_para_embedding(mensaje, perfil, descripcion_foto))
    except Exception as e:
        log.exception("Error generando embedding")
        raise HTTPException(502, "Error en el servicio de IA") from e

    # 3) Consulta híbrida SQL + vectores (RF-02, RF-03)
    try:
        productos = await db.buscar_productos(vec, perfil, limite=5)
    except db.CatalogoSinIndexarError as e:
        log.error("%s", e)
        raise HTTPException(503, str(e)) from e

    # 3b) Base de conocimiento: fichas internas afines a la consulta
    try:
        fichas = await db.buscar_conocimiento(vec)
    except Exception:
        log.exception("No se pudo buscar en la base de conocimiento")
        fichas = []

    # 4) Redacción de la respuesta con datos reales
    log.info(
        "hist_widget=%d hist_bd=%d usando=%s emb=%r prods=%s",
        len(consulta.historial or []),
        len(historial_bd),
        fuente,
        texto_para_embedding(mensaje, perfil, descripcion_foto)[:80],
        [p.id for p in productos],
    )
    texto = await redactar_respuesta(
        mensaje, perfil, productos, descripcion_foto, historial, fichas
    )

    # 5) Memoria: guardar el intercambio (best-effort; solo usuarios reales)
    if usuario and not es_anonimo:
        try:
            await db.guardar_conversacion(
                usuario,
                [("usuario", mensaje[:1000]), ("asistente", texto[:1000])],
            )
        except Exception:
            log.exception("No se pudo guardar la conversación en memoria")

    log.info("chat atendido en %.0f ms", (time.perf_counter() - t0) * 1000)
    return RespuestaChat(respuesta=texto, perfil=perfil, productos=productos)
