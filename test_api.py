"""Pruebas unitarias (XP): PLN y JWT RS256. Ejecutar: pytest -v"""
import asyncio
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# Par RSA efímero para probar el flujo RS256 sin depender de las llaves reales
_privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_privada_pem = _privada.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode("ascii")
_ruta_publica = Path(tempfile.mkdtemp(prefix="angel_tests_")) / "publica_test.pem"
_ruta_publica.write_text(
    _privada.public_key()
    .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    .decode("ascii")
)
os.environ.setdefault("JWT_ALGORITHM", "RS256")
os.environ.setdefault("JWT_PUBLIC_KEY", str(_ruta_publica))

import jwt  # noqa: E402
import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.security import HTTPAuthorizationCredentials  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from auth import verificar_token  # noqa: E402
from config import get_settings  # noqa: E402
import llm  # noqa: E402
import main  # noqa: E402
import seed  # noqa: E402
from db import embedding_a_texto  # noqa: E402
from llm import (  # noqa: E402
    ResultadoRedaccion,
    _finalizar_respuesta,
    _quitar_asteriscos_markdown,
    _quitar_saludo_repetido,
    _respuesta_repetida,
)
from nlp import es_saludo, extraer_perfil, se_refiere_a_tercera_persona  # noqa: E402
from schemas import ConsultaChat, MensajeHistorial, PerfilDetectado, SolicitudReindexacion


def _cred(token: str):
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def test_detecta_piel_grasa_y_presupuesto():
    p = extraer_perfil("Tengo la piel grasa y con acné, busco una base de menos de $15")
    assert p.tipo_piel == "grasa"
    assert "acne" in p.necesidades
    assert p.categoria == "base"
    assert p.precio_max == 15.0


def test_detecta_piel_seca():
    p = extraer_perfil("mi piel está muy reseca, qué crema me recomiendas")
    assert p.tipo_piel == "seca"
    assert p.categoria == "skincare"


def test_detecta_consulta_de_conversion_dolar():
    assert main._requiere_conversion_dolar("¿Cuánto son $25 en bolívares?")
    assert main._buscar_monto_usd("¿Cuánto son $25 en bolívares?") == 25
    assert not main._requiere_conversion_dolar("Quiero una base para piel seca")


def test_brillo_en_zona_t_no_se_confunde_con_piel_grasa():
    assert extraer_perfil("ligero brillo en zona T").tipo_piel == "mixta"
    assert extraer_perfil("me brilla la cara").tipo_piel == "grasa"
    assert extraer_perfil("quiero un labial con brillo").tipo_piel is None


def test_jwt_valido():
    token = jwt.encode({"sub": "1", "exp": time.time() + 60}, _privada_pem, algorithm="RS256")
    assert verificar_token(_cred(token))["sub"] == "1"


def test_jwt_expirado():
    token = jwt.encode({"sub": "1", "exp": time.time() - 10}, _privada_pem, algorithm="RS256")
    with pytest.raises(HTTPException) as e:
        verificar_token(_cred(token))
    assert e.value.status_code == 401
    assert "expirado" in e.value.detail


def test_jwt_invalido():
    with pytest.raises(HTTPException) as e:
        verificar_token(_cred("basura"))
    assert e.value.status_code == 401


def test_falta_token():
    with pytest.raises(HTTPException) as e:
        verificar_token(None)
    assert e.value.status_code == 401


def test_solicitud_reindexacion_valida_id_y_filtros():
    solicitud = SolicitudReindexacion(
        tipo="conocimiento",
        ids=[2, 5],
        solo_pendientes=True,
    )
    assert solicitud.ids == [2, 5]
    with pytest.raises(ValidationError):
        SolicitudReindexacion(tipo="todo", id=3)
    with pytest.raises(ValidationError):
        SolicitudReindexacion(tipo="productos", solo_pendientes=True)


def test_reindexacion_exige_token_con_scope_especifico():
    solicitud = SolicitudReindexacion(tipo="productos", id=7)
    with pytest.raises(HTTPException) as e:
        asyncio.run(main.reindexar(solicitud, {"sub": "1"}))
    assert e.value.status_code == 403


def test_reindexacion_devuelve_cantidad_por_tipo(monkeypatch):
    async def reindexar_falso(tipo, **kwargs):
        assert tipo == "productos"
        assert kwargs["id"] == 7
        return {"productos": 1}

    monkeypatch.setattr(main.seed, "ejecutar_reindexacion", reindexar_falso)
    respuesta = asyncio.run(
        main.reindexar(
            SolicitudReindexacion(tipo="productos", id=7),
            {"sub": "admin", "scope": "angel:reindex"},
        )
    )
    assert respuesta["estado"] == "completado"
    assert respuesta["procesados"] == 1
    assert respuesta["detalle"] == {"productos": 1}


def test_reindexacion_informa_progreso_si_falla(monkeypatch):
    async def reindexar_falso(tipo, **kwargs):
        raise main.seed.ErrorReindexacion(
            "No se pudo indexar el producto ID 9",
            {"productos": 2},
        )

    monkeypatch.setattr(main.seed, "ejecutar_reindexacion", reindexar_falso)
    with pytest.raises(HTTPException) as e:
        asyncio.run(
            main.reindexar(
                SolicitudReindexacion(tipo="productos"),
                {"sub": "admin", "scope": "angel:reindex"},
            )
        )
    assert e.value.status_code == 502
    assert e.value.detail["procesados"] == 2
    assert e.value.detail["detalle"] == {"productos": 2}


def test_indexa_solo_ids_de_conocimiento_y_recalcula_vector(monkeypatch):
    class CursorFalso:
        def __init__(self):
            self.consultas = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def execute(self, consulta, parametros=None):
            self.consultas.append((consulta, parametros))

        async def fetchall(self):
            if self.consultas[-1][0].startswith("SELECT id FROM angel_conocimiento"):
                return [(12,)]
            return [(12, "Envíos", "faq", "Texto curado")]

    class ConexionFalsa:
        def __init__(self):
            self.cursor_falso = CursorFalso()

        def cursor(self):
            return self.cursor_falso

    async def embedding_falso(texto):
        return [0.0] * get_settings().embedding_dim

    conexion = ConexionFalsa()
    monkeypatch.setattr(seed, "embed", embedding_falso)
    cantidad = asyncio.run(seed.indexar_conocimiento(conexion, ids=[12]))

    consulta_select, parametros = conexion.cursor_falso.consultas[0]
    consulta_update, parametros_update = conexion.cursor_falso.consultas[2]
    assert "id IN (%s)" in consulta_select
    assert parametros == [12]
    assert consulta_update.startswith("UPDATE angel_conocimiento SET embedding")
    assert parametros_update[1] == 12
    assert cantidad == 1


def test_conocimiento_pendiente_filtra_fichas_sin_embedding():
    class CursorFalso:
        consulta = ""

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def execute(self, consulta, parametros=None):
            self.consulta = consulta

        async def fetchall(self):
            return []

    class ConexionFalsa:
        def __init__(self):
            self.cursor_falso = CursorFalso()

        def cursor(self):
            return self.cursor_falso

    conexion = ConexionFalsa()
    cantidad = asyncio.run(
        seed.indexar_conocimiento(conexion, solo_pendientes=True)
    )
    assert "embedding IS NULL" in conexion.cursor_falso.consulta
    assert cantidad == 0


def test_indexar_productos_filtra_por_id(monkeypatch):
    class CursorFalso:
        def __init__(self):
            self.consultas = []
            self.rowcount = 1

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def execute(self, consulta, parametros=None):
            self.consultas.append((consulta, parametros))

        async def fetchall(self):
            return [(9, "Crema", "Descripción", "Cuidado facial", "Marca", None, None)]

    class ConexionFalsa:
        def __init__(self):
            self.cursor_falso = CursorFalso()

        def cursor(self):
            return self.cursor_falso

    async def embedding_falso(texto):
        return [0.0] * get_settings().embedding_dim

    conexion = ConexionFalsa()
    monkeypatch.setattr(seed, "embed", embedding_falso)
    cantidad = asyncio.run(seed.indexar_productos(conexion, producto_id=9))

    insercion, parametros_insert = conexion.cursor_falso.consultas[0]
    consulta_select, parametros_select = conexion.cursor_falso.consultas[1]
    assert "id_producto = %s" in insercion
    assert parametros_insert == (9,)
    assert "AND p.id_producto = %s" in consulta_select
    assert parametros_select == [9]
    assert cantidad == 1


def test_embedding_a_texto_exige_la_dimension_configurada():
    dim = get_settings().embedding_dim
    with pytest.raises(ValueError, match=str(dim)):
        embedding_a_texto([0.1])


def test_historial_acepta_formato_del_widget():
    c = ConsultaChat(
        mensaje="buenas",
        historial=[
            {"role": "user", "content": "hola"},
            {"role": "assistant", "content": "¿qué buscas hoy?"},
        ],
    )
    assert c.historial[0].rol == "usuario"
    assert c.historial[1].rol == "asistente"


def test_historial_acepta_respuestas_de_hasta_4000_caracteres():
    contenido = "x" * 4000
    c = ConsultaChat(
        mensaje="¿Qué me recomiendas?",
        historial=[{"role": "assistant", "content": contenido}],
    )
    assert len(c.historial[0].contenido) == 4000


def test_historial_rechaza_demasiados_turnos():
    muchos = [{"role": "user", "content": f"m{i}"} for i in range(20)]
    with pytest.raises(ValidationError):
        ConsultaChat(mensaje="buenas", historial=muchos)


def test_saludo_aislado_se_reconoce_sin_clasificar_preguntas():
    assert es_saludo("¡Hola!")
    assert es_saludo("¿Cómo estás?")
    assert not es_saludo("Hola, ¿qué base me recomiendas?")


def test_detecta_referencia_a_tercera_persona():
    assert se_refiere_a_tercera_persona("¿Y para ella?")
    assert se_refiere_a_tercera_persona("¿Qué base para esta chica?")
    assert se_refiere_a_tercera_persona("¿Y para él?")
    assert se_refiere_a_tercera_persona("¿Y para el?")
    assert se_refiere_a_tercera_persona("¿Qué base para el chico?")
    assert not se_refiere_a_tercera_persona("¿Qué labial me recomiendas?")
    assert not se_refiere_a_tercera_persona("¿Qué labial con brillo para el rostro?")


def test_widget_tiene_prioridad_salvo_si_solo_trae_un_saludo():
    widget = [
        MensajeHistorial(rol="usuario", contenido="¿Qué labial me recomiendas?"),
        MensajeHistorial(rol="asistente", contenido="Te recomiendo un labial."),
    ]
    base = [MensajeHistorial(rol="usuario", contenido="Busco una base.")]
    assert main._seleccionar_historial(widget, base) == (widget, "widget")

    saludo = [MensajeHistorial(rol="usuario", contenido="hola")]
    assert main._seleccionar_historial(saludo, base) == (base, "bd_visita_anterior")
    saludo_inicial = [
        MensajeHistorial(
            rol="asistente",
            contenido="¡Hola! Soy Angel, Asesor de Belleza. ¿En qué puedo ayudarte hoy?",
        )
    ]
    assert main._seleccionar_historial(saludo_inicial, base) == (
        base,
        "bd_visita_anterior",
    )
    assert main._seleccionar_historial(None, base) == ([], "ninguna")


def test_mensaje_corto_usa_los_dos_ultimos_mensajes_del_usuario():
    historial = [
        MensajeHistorial(rol="usuario", contenido="hola"),
        MensajeHistorial(rol="asistente", contenido="¿En qué te ayudo?"),
        MensajeHistorial(rol="usuario", contenido="Busco un labial"),
        MensajeHistorial(rol="asistente", contenido="¿Qué acabado prefieres?"),
        MensajeHistorial(rol="usuario", contenido="Para ella"),
    ]
    assert main._mensaje_con_contexto("¿Y para ella?", historial) == (
        "Busco un labial Para ella ¿Y para ella?"
    )
    assert main._mensaje_con_contexto(
        "Quiero un labial para piel normal", historial
    ) == "Quiero un labial para piel normal"
    assert main._mensaje_con_contexto(
        "Recomiéndame una base líquida para piel muy grasa", historial
    ) == "Recomiéndame una base líquida para piel muy grasa"


def test_saludo_no_consulta_embedding_ni_catalogo(monkeypatch):
    async def no_debe_llamarse(*args, **kwargs):
        pytest.fail("Un saludo aislado no debe iniciar una búsqueda")

    monkeypatch.setattr(main, "generar_embedding", no_debe_llamarse)
    monkeypatch.setattr(main.db, "buscar_productos", no_debe_llamarse)
    monkeypatch.setattr(main.db, "buscar_conocimiento", no_debe_llamarse)

    resultado = asyncio.run(
        main.chat(ConsultaChat(mensaje="¡Hola!"), {"sub": "anon_prueba"})
    )

    assert resultado.respuesta == "¡Hola! ¿En qué te puedo ayudar hoy? 😊"
    assert resultado.productos == []
    assert resultado.perfil.tipo_piel is None


def test_foto_de_tercera_persona_no_hereda_piel_del_historial(monkeypatch):
    historial = [
        MensajeHistorial(rol="usuario", contenido="Busco un labial para piel grasa"),
        MensajeHistorial(rol="asistente", contenido="Te recomiendo un labial ligero."),
    ]
    captura = {}

    async def describir(*args, **kwargs):
        return "La piel de la foto se ve seca y con descamación visible."

    async def generar(texto):
        captura["embedding"] = texto
        return [0.0]

    async def buscar_productos(vec, perfil, limite):
        captura["perfil"] = perfil
        return []

    async def sin_fichas(*args, **kwargs):
        return []

    async def redactar(*args, **kwargs):
        captura["perfil_redaccion"] = args[1]
        captura["sobre_persona_foto"] = kwargs["consulta_sobre_persona_en_foto"]
        return ResultadoRedaccion("Respuesta de prueba")

    monkeypatch.setattr(main, "describir_imagen", describir)
    monkeypatch.setattr(main, "generar_embedding", generar)
    monkeypatch.setattr(main.db, "buscar_productos", buscar_productos)
    monkeypatch.setattr(main.db, "buscar_conocimiento", sin_fichas)
    monkeypatch.setattr(main, "redactar_respuesta", redactar)

    consulta = ConsultaChat(
        mensaje="Y para ella?",
        historial=[{"role": h.rol, "content": h.contenido} for h in historial],
        imagenes=["data:image/jpeg;base64,abc"],
    )
    asyncio.run(main.chat(consulta, {"sub": "anon_prueba"}))

    assert captura["perfil"].categoria == "labial"
    assert captura["perfil"].tipo_piel == "seca"
    assert captura["perfil_redaccion"].tipo_piel == "seca"
    assert "piel grasa" not in captura["embedding"].casefold()
    assert "categoría labial" in captura["embedding"].casefold()
    assert captura["sobre_persona_foto"]


def test_respuesta_de_respaldo_no_se_guarda_en_historial(monkeypatch):
    async def sin_historial(*args, **kwargs):
        return []

    async def embedding_falso(*args, **kwargs):
        return [0.0]

    async def sin_productos(*args, **kwargs):
        return []

    async def respuesta_de_respaldo(*args, **kwargs):
        return ResultadoRedaccion("Respuesta temporal de respaldo", persistible=False)

    guardados = []

    async def guardar(*args, **kwargs):
        guardados.append((args, kwargs))

    monkeypatch.setattr(main.db, "leer_conversacion", sin_historial)
    monkeypatch.setattr(main, "generar_embedding", embedding_falso)
    monkeypatch.setattr(main.db, "buscar_productos", sin_productos)
    monkeypatch.setattr(main.db, "buscar_conocimiento", sin_productos)
    monkeypatch.setattr(main, "redactar_respuesta", respuesta_de_respaldo)
    monkeypatch.setattr(main.db, "guardar_conversacion", guardar)

    resultado = asyncio.run(
        main.chat(ConsultaChat(mensaje="Recomiéndame un labial"), {"sub": "123"})
    )

    assert resultado.respuesta == "Respuesta temporal de respaldo"
    assert guardados == []


def test_quita_saludo_si_ya_hubo_respuesta_del_asistente():
    historial = ConsultaChat(
        mensaje="hola",
        historial=[{"role": "assistant", "content": "¡Hola! ¿En qué te ayudo?"}],
    ).historial
    assert _quitar_saludo_repetido("¡Hola! Claro, te ayudo 😊", historial) == "Claro, te ayudo 😊"


def test_conserva_saludo_si_no_hay_historial_del_asistente():
    historial = ConsultaChat(
        mensaje="hola",
        historial=[{"role": "user", "content": "hola"}],
    ).historial
    respuesta = "¡Hola! ¿En qué te ayudo?"
    assert _quitar_saludo_repetido(respuesta, historial) == respuesta


def test_detecta_repeticion_de_cualquier_respuesta_anterior():
    primera = (
        "Con tu descripción, me encantaría ayudarte a encontrar el labial perfecto para ella. "
        "Te recomiendo el Lipgloss Dije Tacón de Ushas por su acabado hidratante. "
        "¿Te gustaría que te recomiende un tono en específico?"
    )
    historial = ConsultaChat(
        mensaje="Siii",
        historial=[
            {"role": "assistant", "content": "¡Hola! ¿En qué puedo ayudarte?"},
            {"role": "user", "content": "¿Qué labial le recomiendas?"},
            {"role": "assistant", "content": primera},
            {"role": "user", "content": "Recomiéndame un tono"},
            {"role": "assistant", "content": "¿Qué estilo de tono prefieres?"},
        ],
    ).historial

    assert _respuesta_repetida(primera, historial)
    assert "repetí una respuesta anterior" in _finalizar_respuesta(primera, historial)


def test_reintenta_si_el_modelo_repite_una_respuesta_antigua(monkeypatch):
    primera = (
        "Con tu descripción, me encantaría ayudarte a encontrar el labial perfecto para ella. "
        "Te recomiendo el Lipgloss Dije Tacón de Ushas por su acabado hidratante. "
        "¿Te gustaría que te recomiende un tono en específico?"
    )
    historial = ConsultaChat(
        mensaje="Siii",
        historial=[
            {"role": "assistant", "content": primera},
            {"role": "user", "content": "Recomiéndame un tono"},
            {"role": "assistant", "content": "¿Qué estilo de tono prefieres?"},
        ],
    ).historial

    class RespuestasDePrueba:
        def __init__(self):
            self.llamadas = []
            self.respuestas = iter([
                primera,
                "Para sugerirte un tono, ¿prefiere nude, rosado o rojo?",
            ])

        async def create(self, **parametros):
            self.llamadas.append(parametros)
            contenido = next(self.respuestas)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=contenido))]
            )

    respuestas = RespuestasDePrueba()
    cliente = SimpleNamespace(
        chat=SimpleNamespace(completions=respuestas)
    )
    monkeypatch.setattr(llm, "_client", cliente)

    resultado = asyncio.run(
        llm.redactar_respuesta("Siii", PerfilDetectado(), [], historial=historial)
    )

    assert resultado.texto == "Para sugerirte un tono, ¿prefiere nude, rosado o rojo?"
    assert resultado.persistible
    assert len(respuestas.llamadas) == 2
    assert "Interpreta el mensaje actual" in respuestas.llamadas[1]["messages"][0]["content"]
    assert [m["role"] for m in respuestas.llamadas[0]["messages"]] == [
        "system",
        "assistant",
        "user",
        "assistant",
        "user",
    ]
    assert [m["role"] for m in respuestas.llamadas[1]["messages"]] == [
        "system",
        "assistant",
        "user",
        "assistant",
        "user",
    ]
    assert respuestas.llamadas[0]["temperature"] == 0.65


def test_respuesta_similar_a_una_anterior_se_detecta():
    anterior = (
        "Te recomiendo el Lipgloss Dije Tacón de Ushas por su acabado hidratante. "
        "¿Te gustaría que te recomiende un tono en específico?"
    )
    respuesta = anterior.replace("acabado hidratante", "acabado muy hidratante")
    historial = ConsultaChat(
        mensaje="hola",
        historial=[{"role": "assistant", "content": anterior}],
    ).historial

    assert _respuesta_repetida(respuesta, historial)
    assert "repetí una respuesta anterior" in _finalizar_respuesta(respuesta, historial)


def test_historial_de_visita_anterior_se_etiqueta_en_sistema():
    mensajes = llm._mensajes_chat(
        "Mensaje del cliente: labial",
        [MensajeHistorial(rol="usuario", contenido="Busco una base")],
        historial_visita_anterior=True,
    )
    assert "visita anterior" in mensajes[0]["content"]
    assert [mensaje["role"] for mensaje in mensajes] == ["system", "user"]
    assert "Busco una base" in mensajes[1]["content"]
    assert "Mensaje del cliente: labial" in mensajes[1]["content"]


def test_identidad_de_angel_se_define_en_masculino():
    mensajes = llm._mensajes_chat("¿Eres hombre o mujer?", [], False)

    assert mensajes[0]["role"] == "system"
    assert "Ángel es hombre" in mensajes[0]["content"]
    assert 'Nunca digas que eres "asesora"' in mensajes[0]["content"]


def test_historial_no_se_transfiere_a_tercera_persona_en_foto():
    mensajes = llm._mensajes_chat(
        "Mensaje del cliente: ¿y para ella?",
        [MensajeHistorial(rol="usuario", contenido="Tengo piel grasa")],
        historial_visita_anterior=False,
        consulta_sobre_persona_en_foto=True,
    )
    assert "no atribuyas a esa persona" in mensajes[0]["content"].casefold()
    assert [mensaje["role"] for mensaje in mensajes] == ["system", "user"]
    assert all("Tengo piel grasa" not in mensaje["content"] for mensaje in mensajes)


def test_respuesta_de_plantilla_no_es_persistible(monkeypatch):
    monkeypatch.setattr(llm, "_client", None)
    resultado = asyncio.run(
        llm.redactar_respuesta("¿Qué me recomiendas?", PerfilDetectado(), [])
    )
    assert isinstance(resultado, ResultadoRedaccion)
    assert not resultado.persistible


def test_quita_asteriscos_de_negritas_markdown():
    respuesta = (
        "Te recomiendo el **Polvo suelto premium de Salome** ($6.00). "
        "El **Polvo sencillo de Salome** también es una opción."
    )
    resultado = _quitar_asteriscos_markdown(respuesta)
    assert "*" not in resultado
    assert "Polvo suelto premium de Salome" in resultado
    assert "Polvo sencillo de Salome" in resultado


def test_texto_de_producto_es_el_contrato_compartido():
    # seed.py (CLI/API) y el worker de main.py generan el MISMO texto:
    # cambiarlo alteraría los vectores existentes del catálogo.
    texto = seed.texto_de_producto(
        "Base Matte", "Alta cobertura", "Base", "Salome", "grasa", "niacinamida"
    )
    assert texto == (
        "Base Matte. Categoría: Base. Marca: Salome. Tipo de piel: grasa. "
        "Ingredientes activos: niacinamida. Alta cobertura"
    )


def test_worker_indexa_pendientes_en_reposo(monkeypatch):
    pendientes = [{
        "id_producto": 7,
        "nombre": "Base Matte",
        "descripcion": "Alta cobertura",
        "categoria": "Base",
        "marca": "Salome",
        "tipo_piel": None,
        "ingredientes_activos": None,
    }]
    llamadas = []

    async def traer_falso(limite):
        llamadas.append(("traer", limite))
        return pendientes

    async def embed_falso(texto):
        llamadas.append(("embed", texto))
        return [0.0] * get_settings().embedding_dim

    async def guardar_falso(id_producto, vector):
        llamadas.append(("guardar", id_producto))

    monkeypatch.setattr(main.seed, "client", object())  # simula key de OpenRouter
    monkeypatch.setattr(main.db, "traer_pendientes", traer_falso)
    monkeypatch.setattr(main.seed, "embed", embed_falso)
    monkeypatch.setattr(main.db, "guardar_embedding", guardar_falso)

    # En reposo: la última actividad quedó muy atrás.
    main._ultima_actividad = time.monotonic() - 10_000
    asyncio.run(main._pasada_worker())

    assert ("traer", get_settings().worker_lote) in llamadas
    assert llamadas[1][0] == "embed" and "Base Matte" in llamadas[1][1]
    assert llamadas[2] == ("guardar", 7)


def test_worker_espera_si_hubo_actividad_reciente(monkeypatch):
    async def traer_falso(limite):
        return [{
            "id_producto": 7,
            "nombre": "X",
            "descripcion": None,
            "categoria": None,
            "marca": None,
            "tipo_piel": None,
            "ingredientes_activos": None,
        }]

    async def embed_falso(texto):
        raise AssertionError("El worker no debe indexar con actividad reciente")

    monkeypatch.setattr(main.seed, "client", object())
    monkeypatch.setattr(main.db, "traer_pendientes", traer_falso)
    monkeypatch.setattr(main.seed, "embed", embed_falso)

    main._ultima_actividad = time.monotonic()  # actividad hace un instante
    asyncio.run(main._pasada_worker())  # no debe indexar ni lanzar excepción
