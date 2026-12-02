"""Acceso al catálogo MariaDB de LoveMakeup (RF-02 / RF-03).

La búsqueda semántica es nativa de la base (tipo VECTOR + VEC_DISTANCE_COSINE):
requiere MariaDB 11.7+.
"""
import json
import logging

import aiomysql

from config import get_settings
from schemas import MensajeHistorial, PerfilDetectado, Producto

_pool: aiomysql.Pool | None = None

log = logging.getLogger("angel.db")


class CatalogoSinIndexarError(RuntimeError):
    """El catálogo tiene productos activos sin embedding."""


async def init_pool() -> None:
    global _pool
    s = get_settings()
    _pool = await aiomysql.create_pool(
        host=s.db_host,
        port=s.db_port,
        user=s.db_user,
        password=s.db_password,
        db=s.db_name,
        minsize=1,
        maxsize=10,
        autocommit=True,
        charset="utf8mb4",
    )


async def healthcheck() -> None:
    if _pool is None:
        raise RuntimeError("El pool de base de datos no está inicializado")

    async with _pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT 1")
            await cur.fetchone()


async def close_pool() -> None:
    if _pool:
        _pool.close()
        await _pool.wait_closed()


# --- Cola de indexado (worker de fondo) --------------------------------------

async def contar_pendientes() -> int:
    """Productos activos sin embedding: la cola implícita del worker."""
    if _pool is None:
        raise RuntimeError("El pool de base de datos no está inicializado")
    async with _pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """SELECT COUNT(*) FROM producto p
                   WHERE p.estatus = 1
                     AND NOT EXISTS (
                         SELECT 1 FROM angel_producto_ai ai
                         WHERE ai.id_producto = p.id_producto
                           AND ai.embedding IS NOT NULL)"""
            )
            (pendientes,) = await cur.fetchone()
    return int(pendientes or 0)


async def traer_pendientes(limite: int) -> list[dict]:
    """Primeros `limite` productos congelados con los datos del embedding.

    LEFT JOIN + NULL cubre tanto productos sin fila en angel_producto_ai
    (altas nuevas) como filas creadas sin vector. Orden estable por ID para
    que las pasadas del worker avancen de forma determinista.
    """
    if _pool is None:
        raise RuntimeError("El pool de base de datos no está inicializado")
    async with _pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                """SELECT p.id_producto, p.nombre, p.descripcion,
                          c.nombre AS categoria, m.nombre AS marca,
                          ai.tipo_piel, ai.ingredientes_activos
                   FROM producto p
                   LEFT JOIN categoria c ON c.id_categoria = p.id_categoria
                   LEFT JOIN marca m ON m.id_marca = p.id_marca
                   LEFT JOIN angel_producto_ai ai ON ai.id_producto = p.id_producto
                   WHERE p.estatus = 1
                     AND (ai.id_producto IS NULL OR ai.embedding IS NULL)
                   ORDER BY p.id_producto
                   LIMIT %s""",
                (limite,),
            )
            return list(await cur.fetchall())


async def guardar_embedding(id_producto: int, vector: list[float]) -> None:
    """Upsert atómico del vector: la fila entra CON embedding, nunca NULL."""
    if _pool is None:
        raise RuntimeError("El pool de base de datos no está inicializado")
    async with _pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """INSERT INTO angel_producto_ai (id_producto, embedding)
                   VALUES (%s, VEC_FromText(%s))
                   ON DUPLICATE KEY UPDATE embedding = VALUES(embedding)""",
                (id_producto, embedding_a_texto(vector)),
            )


def embedding_a_texto(vec: list[float]) -> str:
    """Serializa el vector como texto `[...]`, formato que acepta VEC_FromText."""
    esperado = get_settings().embedding_dim
    if len(vec) != esperado:
        raise ValueError(f"Se esperaba un embedding de {esperado} dimensiones; recibido: {len(vec)}")
    return json.dumps(vec, separators=(",", ":"))


async def buscar_productos(
    vec: list[float], perfil: PerfilDetectado, limite: int = 5
) -> list[Producto]:
    """Filtra el catálogo en SQL y ordena por distancia coseno en MariaDB.

    La similitud la calcula la propia base comparando `ai.embedding` con el
    vector de la consulta; retorna atributos reales, sin inventar precios ni
    disponibilidad. Los productos activos sin embedding quedan congelados
    (excluidos por `ai.embedding IS NOT NULL`); solo si los pendientes superan
    `umbral_sin_indexar` del catálogo activo se lanza CatalogoSinIndexarError.
    """
    if _pool is None:
        raise RuntimeError("El pool de base de datos no está inicializado")
    s = get_settings()
    if len(vec) != s.embedding_dim:
        raise ValueError(
            f"Se esperaba un embedding de {s.embedding_dim} dimensiones; recibido: {len(vec)}"
        )

    where = [
        "p.estatus = 1",
        "p.nombre IS NOT NULL",
        "p.precio_detal IS NOT NULL",
        "COALESCE(p.stock_disponible, 0) > 0",
    ]
    params: list = []

    if perfil.precio_max is not None:
        where.append("p.precio_detal <= %s")
        params.append(perfil.precio_max)
    if perfil.categoria:
        where.append("LOWER(c.nombre) LIKE %s")
        params.append(f"%{perfil.categoria.rstrip('s')}%")
    if perfil.marca:
        where.append("LOWER(m.nombre) LIKE %s")
        params.append(f"%{perfil.marca}%")
    if perfil.tipo_piel:
        # Filtro opt-in: solo restringe filas con tipo_piel curado en la tabla;
        # con la columna NULL decide la similitud del vector, no el SQL.
        where.append(
            "(ai.tipo_piel IS NULL "
            "OR FIND_IN_SET(%s, ai.tipo_piel) > 0 "
            "OR FIND_IN_SET('todo_tipo', ai.tipo_piel) > 0)"
        )
        params.append(perfil.tipo_piel)

    joins = """
        FROM producto p
        LEFT JOIN categoria c ON c.id_categoria = p.id_categoria
        LEFT JOIN marca m ON m.id_marca = p.id_marca
        LEFT JOIN angel_producto_ai ai ON ai.id_producto = p.id_producto
    """
    condiciones = " AND ".join(where)

    # Congelación por fila: los productos activos sin embedding quedan
    # excluidos de la búsqueda de abajo (`ai.embedding IS NOT NULL`) y el chat
    # sigue funcionando con el resto. Solo se lanza 503 cuando los pendientes
    # superan UMBRAL_SIN_INDEXAR del catálogo activo: dump recién importado o
    # cambio de EMBEDDING_MODEL sin reindexar (recomendar desde un subconjunto
    # mínimo sería peor que fallar).
    async with _pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """SELECT SUM(p.estatus = 1) AS total,
                          SUM(p.estatus = 1
                              AND NOT EXISTS (
                                  SELECT 1 FROM angel_producto_ai ai
                                  WHERE ai.id_producto = p.id_producto
                                    AND ai.embedding IS NOT NULL)) AS sin_indexar
                   FROM producto p"""
            )
            total, sin_indexar = await cur.fetchone()
        if total and sin_indexar / total > s.umbral_sin_indexar:
            raise CatalogoSinIndexarError(
                f"{sin_indexar} de {total} productos activos sin embedding; "
                "ejecute `python seed.py reindex`"
            )
        if sin_indexar:
            log.info(
                "Catálogo parcial: %d de %d productos congelados a la espera de indexado",
                sin_indexar,
                total,
            )

        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                f"""SELECT p.id_producto AS id,
                           p.nombre,
                           COALESCE(c.nombre, 'Sin categoría') AS categoria,
                           NULLIF(m.nombre, 'Sin Marca') AS marca,
                           p.precio_detal AS precio,
                           p.stock_disponible AS stock,
                           ai.tipo_piel,
                           ai.ingredientes_activos
                    {joins}
                    WHERE {condiciones} AND ai.embedding IS NOT NULL
                    ORDER BY VEC_DISTANCE_COSINE(ai.embedding, VEC_FromText(%s)) ASC
                    LIMIT %s""",
                [*params, embedding_a_texto(vec), limite],
            )
            filas = await cur.fetchall()

    return [
        Producto(
            id=f["id"],
            nombre=f["nombre"] or "",
            categoria=f["categoria"],
            marca=f["marca"],
            precio=float(f["precio"]),
            stock=int(f["stock"]),
            tipo_piel=f["tipo_piel"],
            ingredientes_activos=f["ingredientes_activos"],
        )
        for f in filas
    ]


async def leer_conversacion(usuario: str, limite: int = 8) -> list[MensajeHistorial]:
    """Memoria: últimos `limite` turnos (ida+vuelta) en orden cronológico."""
    if _pool is None:
        raise RuntimeError("El pool de base de datos no está inicializado")
    async with _pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                """SELECT rol, contenido FROM angel_chat_mensaje
                   WHERE usuario = %s
                   ORDER BY id DESC LIMIT %s""",
                (usuario, limite * 2),
            )
            filas = list(reversed(await cur.fetchall()))
    return [MensajeHistorial(rol=f["rol"], contenido=f["contenido"]) for f in filas]


async def guardar_conversacion(usuario: str, turnos: list[tuple[str, str]]) -> None:
    """Persiste los turnos nuevos y recorta el histórico hasta HISTORIAL_GUARDAR.

    autocommit=True en el pool: sin transacciones explícitas. La eliminación
    conserva los `historial_guardar` mensajes más recientes del usuario.
    """
    if _pool is None or not turnos:
        return
    async with _pool.acquire() as conn:
        async with conn.cursor() as cur:
            for rol, contenido in turnos:
                await cur.execute(
                    "INSERT INTO angel_chat_mensaje (usuario, rol, contenido) VALUES (%s, %s, %s)",
                    (usuario, rol, contenido[:4000]),
                )
            await cur.execute(
                """DELETE m FROM angel_chat_mensaje m
                   LEFT JOIN (SELECT id FROM angel_chat_mensaje
                              WHERE usuario = %s ORDER BY id DESC LIMIT %s) keep
                     ON m.id = keep.id
                   WHERE m.usuario = %s AND keep.id IS NULL""",
                (usuario, get_settings().historial_guardar, usuario),
            )


async def buscar_conocimiento(
    vec: list[float], limite: int | None = None, distancia_max: float | None = None
) -> list[tuple[str, str, str]]:
    """Base de conocimiento: fichas internas más similares (coseno).

    Solo filas activas con embedding (lo llena seed.py). `limite` y umbral de
    distancia vienen de config (CONOCIMIENTO_TOP / CONOCIMIENTO_DISTANCIA_MAX);
    si una ficha queda lejos, se descarta y no contamina el prompt.
    """
    if _pool is None:
        raise RuntimeError("El pool de base de datos no está inicializado")
    s = get_settings()
    if len(vec) != s.embedding_dim:
        raise ValueError(
            f"Se esperaba un embedding de {s.embedding_dim} dimensiones; recibido: {len(vec)}"
        )
    limite = limite if limite is not None else s.conocimiento_top
    distancia_max = distancia_max if distancia_max is not None else s.conocimiento_distancia_max

    async with _pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                """SELECT tema, tipo, contenido,
                          VEC_DISTANCE_COSINE(embedding, VEC_FromText(%s)) AS distancia
                   FROM angel_conocimiento
                   WHERE activo = 1 AND embedding IS NOT NULL
                   ORDER BY distancia ASC
                   LIMIT %s""",
                (embedding_a_texto(vec), limite),
            )
            filas = await cur.fetchall()
    return [
        (f["tema"], f["tipo"], f["contenido"])
        for f in filas
        if float(f["distancia"]) <= distancia_max
    ]
