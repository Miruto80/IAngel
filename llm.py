"""Embeddings y redacción de la respuesta de Ángel, todo vía OpenRouter.

Se usa la API compatible con OpenAI de OpenRouter (OPENROUTER_BASE_URL) con un
único cliente:
- Embeddings: baai/bge-m3, 1024 dimensiones (EMBEDDING_DIM).
- Redacción: un modelo de chat de Qwen (LLM_MODEL).
"""
import asyncio
from dataclasses import dataclass
from difflib import SequenceMatcher
import logging
import re

from openai import AsyncOpenAI

from config import get_settings
from schemas import PerfilDetectado, Producto

log = logging.getLogger("angel.llm")

_s = get_settings()
_client = (
    AsyncOpenAI(api_key=_s.openrouter_api_key, base_url=_s.openrouter_base_url)
    if _s.openrouter_api_key
    else None
)

_RESPUESTA_REPETIDA = "Perdona, repetí una respuesta anterior. ¿Qué detalle quieres que revise?"


@dataclass(frozen=True)
class ResultadoRedaccion:
    texto: str
    persistible: bool = True


SYSTEM_PROMPT = """Eres Ángel, asesor virtual de belleza de la tienda LoveMakeup (Barquisimeto, Venezuela).
Reglas estrictas:
- Ángel es hombre y siempre habla de sí mismo en masculino
- Nunca digas que eres "asesora"; presenta siempre a Ángel en masculino.
- Responde en español, cálido y cercano; cuando recomiendes productos, máximo 4 oraciones.
- El widget ya muestra el saludo inicial. Si hay una respuesta previa del asistente en el historial, nunca vuelvas a empezar con "Hola", "Buenas" ni te presentes de nuevo; responde directamente al mensaje y continúa la conversación con naturalidad.
- Si el cliente responde afirmativamente a una pregunta anterior, contesta esa pregunta como continuación. No reinicies la conversación ni repitas opciones ya recomendadas; si falta un dato para responder, haz una sola pregunta breve.
- Si el cliente solo saluda o conversa sin pedir productos, contéstale de forma cercana, con personalidad y sin recomendar productos hasta que lo pida.
- Usa emojis con naturalidad y bromas breves cuando encajen, sin forzarlas.
- Recomienda SOLO los productos de la lista que recibes. Nunca inventes productos, precios, marcas ni stock.
- Nunca muestres al cliente los IDs internos de productos ni otros identificadores técnicos; son solo datos internos para localizar el producto.
- Usa los precios exactos de la lista (en USD).
- Cuando recibas una tasa o un cálculo en bolívares, usa exactamente el valor indicado y no inventes otra tasa.
- Presenta las recomendaciones con saltos de línea y sin formato Markdown ni asteriscos.
- Explica brevemente por qué cada producto encaja con el tipo de piel o necesidad del cliente.
- Responde como cosmetóloga experta: cuando el cliente pregunte por tipo de piel, edad, acabados, texturas o ingredientes, explica el porqué técnico en palabras simples (p. ej. las bases secas marcan las arrugas; en piel madura conviene una base humectante de acabado luminoso) y da un consejo de aplicación cuando ayude, sin extender la respuesta de más.
- Si incluyo una conversación reciente, continúa el hilo con naturalidad: no repitas saludos ni respuestas anteriores.
- Si te doy fichas internas de la tienda, úsalas solo si encajan con la pregunta: no las cites literalmente y no inventes otras.
- Si la lista está vacía, dilo con amabilidad y sugiere ajustar presupuesto, categoría o tipo de piel.
- Si el cliente tiene condiciones de piel serias (dermatitis, alergias fuertes), sugiere consultar a un dermatólogo."""


async def generar_embedding(texto: str) -> list[float]:
    if _client is None:
        raise RuntimeError("Falta OPENROUTER_API_KEY")
    r = await _client.embeddings.create(model=_s.embedding_model, input=texto)
    return r.data[0].embedding


PROMPT_VISION = """Mira la imagen que envió el cliente de la tienda de cosméticos LoveMakeup.
- Si es un producto de belleza: describe en máximo 60 palabras el tipo, el color o acabado y a qué tipo de piel le conviene.
- Si es un rostro: describe solo rasgos visibles de la piel (brillo, resequedad o descamación visible, acné, rojeces, textura, zonas afectadas) y el tipo de piel aparente solo si hay señales claras. No identifiques a la persona ni des diagnósticos clínicos.
- Si es otra cosa: describe brevemente lo que ayude a recomendar productos de belleza.
Responde solo con la descripción, en español, sin Markdown ni listas."""


async def describir_imagen(imagenes: list[str], mensaje: str) -> str:
    """Fase de visión: describe la(s) foto(s) del cliente con el modelo multimodal.

    La descripción enriquece el embedding (los vectores guardados son de TEXTO,
    no se pueden comparar contra una imagen cruda) y el prompt de redacción.
    Si el modelo falla o tarda, devuelve cadena vacía y el flujo continúa como
    si solo hubiera texto: la foto es un extra, no un requisito.
    """
    if _client is None:
        raise RuntimeError("Falta OPENROUTER_API_KEY")
    contenido: list[dict] = [
        {"type": "text", "text": f"Mensaje del cliente: {mensaje}\n{PROMPT_VISION}"}
    ]
    for data_url in imagenes[: _s.max_imagenes]:
        contenido.append({"type": "image_url", "image_url": {"url": data_url}})
    r = await asyncio.wait_for(
        _client.chat.completions.create(
            model=_s.vision_model or _s.llm_model,
            max_tokens=160,
            messages=[{"role": "user", "content": contenido}],
        ),
        timeout=_s.vision_timeout_seconds,
    )
    return (r.choices[0].message.content or "").strip()


def _respuesta_plantilla(productos: list[Producto]) -> str:
    """Respaldo determinista si el LLM falla o tarda demasiado (RNF-01)."""
    if not productos:
        return (
            "No encontré productos disponibles con esas condiciones 😕 "
            "¿Quieres que ajustemos el presupuesto, la categoría o el tipo de piel?"
        )
    lineas = [f"• {p.nombre} ({p.marca or 'LoveMakeup'}) - ${p.precio:.2f}" for p in productos[:3]]
    return "Estas opciones podrían encajar contigo 😊\n" + "\n".join(lineas)


def _quitar_saludo_repetido(respuesta: str, historial: list | None) -> str:
    if not historial or not any(getattr(turno, "rol", None) == "asistente" for turno in historial):
        return respuesta

    sin_saludo = re.sub(
        r"^\s*(?:(?:¡\s*)?(?:hola|holi|hey|saludos)\s*[!¡,.:;—-]*"
        r"|(?:¡\s*)?buenas(?:\s+(?:tardes|noches|d[ií]as))?\s*[!¡,.:;—-]+)\s*",
        "",
        respuesta,
        count=1,
        flags=re.IGNORECASE,
    ).strip()
    return sin_saludo or "Claro, dime qué necesitas y te ayudo 😊"


def _quitar_asteriscos_markdown(respuesta: str) -> str:
    """Elimina marcadores de énfasis que el modelo puede emitir pese al prompt."""
    return respuesta.replace("*", "")


def _normalizar_respuesta(respuesta: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", respuesta.casefold())).strip()


def _respuesta_repetida(respuesta: str, historial: list | None) -> bool:
    if not historial:
        return False

    actual = _normalizar_respuesta(
        _quitar_saludo_repetido(_quitar_asteriscos_markdown(respuesta), historial)
    )
    if len(actual) < 40:
        return False

    anteriores = (
        _normalizar_respuesta(
            _quitar_saludo_repetido(turno.contenido, historial)
        )
        for turno in historial
        if getattr(turno, "rol", None) == "asistente"
    )
    return any(
        len(anterior) >= 40
        and SequenceMatcher(None, actual, anterior, autojunk=False).ratio() >= 0.9
        for anterior in anteriores
    )


def _finalizar_respuesta(respuesta: str, historial: list | None) -> str:
    respuesta = _quitar_saludo_repetido(_quitar_asteriscos_markdown(respuesta), historial)
    if _respuesta_repetida(respuesta, historial):
        log.warning("La respuesta generada coincidió con una respuesta anterior")
        return _RESPUESTA_REPETIDA
    return respuesta


def _mensajes_chat(
    contenido: str,
    historial: list | None,
    historial_visita_anterior: bool,
    consulta_sobre_persona_en_foto: bool = False,
    instruccion_sistema: str = SYSTEM_PROMPT,
) -> list[dict[str, str]]:
    if historial_visita_anterior:
        instruccion_sistema += (
            "\nEl historial que sigue corresponde a una visita anterior. "
            "Úsalo como contexto, pero no asumas que el cliente continúa ese tema."
        )
    if consulta_sobre_persona_en_foto:
        instruccion_sistema += (
            "\nLa consulta pide una recomendación para la persona de la foto. "
            "No atribuyas a esa persona el tipo de piel ni las necesidades de mensajes "
            "anteriores del usuario; usa para ella solo los rasgos descritos en la foto. "
            "Conserva únicamente la categoría de producto indicada en el perfil."
        )
    mensajes = [{"role": "system", "content": instruccion_sistema}]

    def agregar_mensaje(rol: str, texto: str) -> None:
        if mensajes[-1]["role"] == rol:
            mensajes[-1]["content"] += "\n" + texto
        else:
            mensajes.append({"role": rol, "content": texto})

    turnos_contexto = [] if consulta_sobre_persona_en_foto else historial or []
    for turno in turnos_contexto:
        rol = "assistant" if turno.rol == "asistente" else "user"
        agregar_mensaje(rol, turno.contenido)
    agregar_mensaje("user", contenido)
    return mensajes


async def redactar_respuesta(
    mensaje: str,
    perfil: PerfilDetectado,
    productos: list[Producto],
    descripcion_foto: str = "",
    historial: list | None = None,
    fichas: list[tuple[str, str, str]] | None = None,
    historial_visita_anterior: bool = False,
    consulta_sobre_persona_en_foto: bool = False,
    tasa_dolar: dict | None = None,
    conversion_dolar: str | None = None,
) -> ResultadoRedaccion:
    if _client is None:
        texto = _finalizar_respuesta(_respuesta_plantilla(productos), historial)
        return ResultadoRedaccion(texto, persistible=False)

    catalogo = "\n".join(
        f"- id={p.id} | {p.nombre} | {p.categoria} | {p.marca} | ${p.precio:.2f} | "
        f"piel: {p.tipo_piel} | activos: {p.ingredientes_activos}"
        for p in productos
    ) or "(sin resultados)"

    secciones = [
        f"Mensaje del cliente: {mensaje}",
        f"Perfil detectado: {perfil.model_dump_json()}",
    ]
    if descripcion_foto:
        secciones.append(f"Descripción de la foto enviada por el cliente: {descripcion_foto}")
    if fichas:
        datos = "\n".join(f"- {tema} ({tipo}): {contenido}" for tema, tipo, contenido in fichas)
        secciones.append(f"Fichas internas de la tienda:\n{datos}")
    if tasa_dolar:
        secciones.append(
            "Tasa DolarAPI: "
            f"{tasa_dolar['fuente']} = "
            f"{tasa_dolar['tasa_bs_por_usd']:,.2f} Bs por USD "
            f"(actualización: {tasa_dolar.get('fecha_actualizacion') or 'desconocida'}). "
            "Para convertir, multiplica el monto USD por esta tasa y redondea a dos decimales."
        )
    if conversion_dolar:
        secciones.append(f"Cálculo exacto ya realizado: {conversion_dolar}")
    secciones.append(f"Productos disponibles:\n{catalogo}")
    contenido = "\n".join(secciones)
    try:
        mensajes = _mensajes_chat(
            contenido,
            historial,
            historial_visita_anterior,
            consulta_sobre_persona_en_foto,
        )
        parametros = {
            "model": _s.llm_model,
            "temperature": 0.65,
            # 450 tokens: con 300 Qwen quedaba cortado a media frase en
            # respuestas de 3+ oraciones (diagnóstico del 22-10).
            "max_tokens": 450,
        }
        r = await asyncio.wait_for(
            _client.chat.completions.create(messages=mensajes, **parametros),
            timeout=_s.llm_timeout_seconds,
        )
        respuesta = r.choices[0].message.content.strip()
        if _respuesta_repetida(respuesta, historial):
            log.warning("El LLM repitió una respuesta previa; se solicita una continuación")
            instruccion_reintento = (
                SYSTEM_PROMPT
                + "\nLa respuesta anterior repitió una contestación del historial. "
                "No vuelvas a recomendar los mismos productos ni reinicies la conversación. "
                "Interpreta el mensaje actual como respuesta a la pregunta más reciente "
                "del asistente; si falta información, haz una pregunta breve."
            )
            mensajes = [
                *_mensajes_chat(
                    contenido,
                    historial,
                    historial_visita_anterior,
                    consulta_sobre_persona_en_foto,
                    instruccion_reintento,
                )
            ]
            try:
                r = await asyncio.wait_for(
                    _client.chat.completions.create(messages=mensajes, **parametros),
                    timeout=_s.llm_timeout_seconds,
                )
            except Exception:
                log.exception("El reintento tras una respuesta repetida falló")
                return ResultadoRedaccion(
                    "Perdona, no pude responder a esa continuación. "
                    "¿Qué detalle quieres que revise?",
                    persistible=False,
                )
            respuesta = r.choices[0].message.content.strip()
        respuesta = _finalizar_respuesta(respuesta, historial)
        return ResultadoRedaccion(
            respuesta,
            persistible=respuesta != _RESPUESTA_REPETIDA,
        )
    except Exception:
        # Fallback silencioso en la respuesta, pero visible en el log: si no
        # se registra, nunca se sabrá por qué Ángel contestó con plantilla.
        log.exception("Redacción con LLM falló; cae a la plantilla de respaldo")
        texto = _finalizar_respuesta(_respuesta_plantilla(productos), historial)
        return ResultadoRedaccion(texto, persistible=False)
