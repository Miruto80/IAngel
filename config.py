from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Ruta relativa a este archivo, no al directorio de ejecución
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parent / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_user: str = "angel"
    db_password: str = ""
    db_name: str = "u417714339_Lovemakeupbd"

    # El JWT lo firma el PHP con RS256 (Lovemakeup-3.0/config/jwt_private.pem);
    # este servicio solo verifica la firma con la llave pública.
    jwt_algorithm: str = "RS256"
    jwt_public_key: str = ""  # PEM público; ruta relativa a este repositorio (JWT_PUBLIC_KEY)
    jwt_secret: str = ""  # solo para el modo legado HS256

    # Toda la IA pasa por OpenRouter con un único cliente compatible con OpenAI:
    # embeddings (baai/bge-m3, 1024 dims nativas) y un modelo multimodal de chat
    # de Qwen (texto y fotos, qwen3-vl).
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    embedding_model: str = "baai/bge-m3"
    embedding_dim: int = 1024  # debe coincidir con EMBEDDING_MODEL y con VECTOR(N)

    llm_model: str = "qwen/qwen3-vl-30b-a3b-instruct"
    # Modelo dedicado para la fase de visión. Vacío = usa llm_model (failover
    # si el LLM de texto queda configurado y no acepta imágenes).
    vision_model: str = ""
    # Redacción con texto. 10.0 porque OpenRouter responde en ~2-5.5s con picos
    # por encima de 6.0 (diagnóstico 22-10: la plantilla seca saltaba justo
    # ahí). La plantilla queda como último recurso, no como rutina.
    llm_timeout_seconds: float = 10.0
    vision_timeout_seconds: float = 15.0  # descripción de la imagen (tarda más)
    max_imagenes: int = 3

    # Memoria de conversaciones y base de conocimiento
    historial_prompt: int = 8        # turnos máx (ida+vuelta) en el prompt
    historial_guardar: int = 50      # mensajes conservados por usuario
    guardar_anon: bool = False       # invitados (sub anon_*) no se guardan
    # 5 fichas (antes 3): con la base experta ampliada (~42 fichas de
    # cosmetología) 3 quedaban cortas cuando la consulta toca dos temas a la
    # vez (p. ej. piel madura + base + polvos). El SYSTEM_PROMPT decide cuáles
    # aplican, y el umbral de abajo filtra el ruido.
    conocimiento_top: int = 5        # fichas internas inyectadas al prompt
    # Umbral coseno para usar una ficha. Calibrado con bge-m3 el 22-10: las
    # fichas pertinentes quedan ~0.4-0.5 y el ruido arranca ~0.51+; con 0.45
    # quedaban fuera fichas correctas (la de envíos medía 0.507). El
    # SYSTEM_PROMPT ya indica al modelo usar cada ficha solo si encaja.
    conocimiento_distancia_max: float = 0.55

    # Congelación por fila: los productos activos sin embedding quedan
    # excluidos de la búsqueda (invisibles para Ángel) y el chat sigue con el
    # resto del catálogo. Solo se lanza 503 cuando los pendientes superan esta
    # proporción del catálogo activo (dump recién importado o cambio de
    # EMBEDDING_MODEL sin reindexar).
    umbral_sin_indexar: float = 0.5

    # Worker de indexado automático (sustituye al reindexado externo): una
    # tarea de fondo en main.py revisa la cola de congelados (embedding NULL)
    # y los indexa con la MISMA pool de db.py, una llamada OpenRouter por
    # producto, solo cuando la app lleva worker_inactividad_segundos sin
    # atender peticiones. seed.py queda como herramienta manual (carga
    # inicial, un producto puntual o cambio de modelo de embeddings).
    worker_activo: bool = True
    worker_intervalo_segundos: int = 300      # cada cuánto despierta a mirar la cola
    worker_inactividad_segundos: int = 600    # reposo requerido para actuar
    worker_lote: int = 10                     # máx. productos por pasada

    cors_origins: str = "http://localhost,http://127.0.0.1"
    dolar_api_url: str = "https://ve.dolarapi.com/v1/dolares"
    dolar_api_fuente: str = "oficial"
    dolar_api_cache_segundos: int = 300
    dolar_api_timeout_segundos: float = 5.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
