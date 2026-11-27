# AGENTS.md — Ángel (microservicio de recomendaciones LoveMakeup)

FastAPI + MariaDB 11.7+. Estructura plana de módulos: se ejecuta **desde esta carpeta** (no hay paquete ni `pyproject.toml`). Todo el repo está en **español** (comentarios, docstrings, errores de API, `SYSTEM_PROMPT`): mantén ese idioma en el código.

**IA vía OpenRouter** (una sola `OPENROUTER_API_KEY`, cliente del SDK `openai` con `base_url`): embeddings con `baai/bge-m3` (1024 dims, multilingüe; `qwen/qwen3-embedding-0.6b` ya no tiene endpoints en OpenRouter: no lo uses) y redacción con Qwen chat **multimodal** (`LLM_MODEL`, por defecto `qwen/qwen3-vl-30b-a3b-instruct`: redacta texto y describe fotos). `VISION_MODEL` es opcional: dedica un modelo VL aparte a la visión si `LLM_MODEL` quedara en uno solo-texto. No hay SDK de OpenAI ni Anthropic propios; no los reintroduzcas.

## Comandos

```powershell
# Setup (PowerShell, Python 3.10+)
python -m venv venv; venv\Scripts\Activate.ps1; pip install -r requirements.txt
Copy-Item .env.example .env   # luego completar DB_* y OPENROUTER_API_KEY (el JWT ya usa RS256 por defecto)

uvicorn main:app --reload --port 8000        # servir; /health y /docs para verificar
pytest -v                                    # tests unitarios puros (sin BD ni red)
pytest test_api.py::test_jwt_valido          # test individual
python seed.py reindex                       # indexar embeddings (requiere BD MariaDB 11.7+ + OPENROUTER_API_KEY)
python seed.py conocimiento                  # vectorizar las fichas de angel_conocimiento (BD/angel_chat.sql)
python seed.py reindex 123                   # reindexar un producto
python seed.py conocimiento 12               # reindexar una ficha modificada
python seed.py conocimiento --pendientes      # solo fichas activas sin embedding
python seed.py todo                           # catálogo y conocimiento completos
python prueba_e2e.py                         # e2e contra el servidor local (401/422/chat con JWT RS256; no lo recoge pytest)
```

MariaDB local en la PC (Windows): el servicio **`MariaDB-Angel` (11.8.4, puerto 23307)** es el que corre el microservicio (MSI de `archive.mariadb.org`, datadir `C:\MariaDB-Angel\data`). Los dos XAMPP (`c:\xampp2` en 3306 y `c:\xampp` en 3307, MariaDB 10.x) **no tienen tipo VECTOR**: solo sirven como referencia de catálogo. `docker pull` muere en blobs grandes con `tls: bad record MAC` en esta red: no perder tiempo con Docker para esto.

## Reglas de la base de datos

- El servicio **solo lee** las tablas de la tienda PHP (`producto`, `categoria`, `marca`). **Nunca las modifiques ni las recrees.** La única tabla propia es `angel_producto_ai` (`BD/schema.sql`); aplicarla no altera el esquema de la tienda.
- Los embeddings se guardan como **`VECTOR(1024)`** (tipo nativo de MariaDB 11.7+) y la búsqueda es `ORDER BY VEC_DISTANCE_COSINE(ai.embedding, VEC_FromText(%s))` en SQL — no en Python. La dimensión viene de `EMBEDDING_DIM` en config: **cambiar de modelo de embeddings implica recrear la columna `VECTOR(N)` y reindexar todo**.
- La columna `embedding` es **NULL-able a propósito**: `seed.py` inserta primero las filas sin vector y las rellena después; con `NOT NULL` ese `INSERT` fallaría. Los productos sin indexar quedan **congelados por fila** (excluidos de la búsqueda con `ai.embedding IS NOT NULL`; el chat sigue con el resto del catálogo). `CatalogoSinIndexarError` (503) solo salta cuando los pendientes superan `UMBRAL_SIN_INDEXAR` (0.5 por defecto, en `config.py`) del catálogo activo: dump recién importado o cambio de modelo de embeddings sin reindexar.
- El índice `VECTOR INDEX` está comentado en `schema.sql`: crearlo solo con el catálogo completo indexado.
- Migración desde el esquema viejo (JSON/LONGTEXT): drop + add de la columna (comentada en `schema.sql`); la conversión directa no existe.
- Hay dos dumps con catálogos distintos: `BD/bd.sql` (hosting, MariaDB 11.8.9, base `u417714339_Lovemakeupbd` — valor por defecto de `DB_NAME`) y el dump local antiguo (base `lovemakeupbd1`). `DB_NAME` en `.env` debe coincidir con la base realmente importada; los ids del dump pueden no coincidir con el hosting.
- La memoria y la base de conocimiento viven en `BD/angel_chat.sql`: `angel_chat_mensaje` guarda los intercambios por `sub` (cédula del token real; `anon_*` NO se guarda — solo usuarios logueados), con retención `HISTORIAL_GUARDAR`; `angel_conocimiento` son fichas curadas (phpMyAdmin) que se vectorizan con `python seed.py conocimiento` y entran al prompt solo si el coseno queda bajo `CONOCIMIENTO_DISTANCIA_MAX` (cuántas: `CONOCIMIENTO_TOP`). Las fichas EXPERTAS de cosmetología (piel madura, acabados, texturas, ingredientes activos, teoría de color, técnica, límites de seguridad) se aplican con `BD/angel_conocimiento_experto.sql` — script re-ejecutable (INSERT con `NOT EXISTS` por tema; no borra ni toca las fichas de negocio) y luego `python seed.py conocimiento`. Para crear las tablas hace falta el permiso CREATE (root/admin) y los GRANT están comentados en el SQL.
- **Altas nuevas (worker automático)**: las indexa solo el **worker de fondo de `main.py`** (tarea async del lifespan, `WORKER_ACTIVO=true` por defecto): despierta cada `WORKER_INTERVALO_SEGUNDOS` y procesa hasta `WORKER_LOTE` congelados **solo si la app lleva `WORKER_INACTIVIDAD_SEGUNDOS` sin atender peticiones** (re-chequea entre producto y producto; si vuelve el tráfico, corta). Usa la MISMA pool de `db.py` (nada de conexiones dedicadas) y una llamada OpenRouter por producto vía `seed.embed`. `/health` expone `pendientes_indexar` para vigilar la cola. `seed.py` queda como herramienta manual (carga inicial, un ID puntual, cambio de modelo).
- **Ediciones de productos** o de los campos auxiliares `tipo_piel`/`ingredientes_activos`: el vector queda VIEJO (el worker solo detecta `embedding IS NULL`, no cambios de contenido). Reindexar el ID con `POST /api/reindexar {tipo: productos, id: X}` o `python seed.py reindex X`. La detección automática de ediciones (`texto_hash`) es fase futura. El texto que se embedde es el contrato compartido `seed.texto_de_producto` (test: `test_texto_de_producto_es_el_contrato_compartido`): cambiarlo exige reindexar TODO el catálogo.
- Solo se recomiendan productos con `estatus = 1` y `stock_disponible > 0`. No atribuir tipo de piel ni ingredientes que no estén en `angel_producto_ai`.
- El filtro por `tipo_piel` es **opt-in**: con la columna NULL la fila pasa el SQL y la idoneidad la decide la similitud del vector (la descripción ya entra al embedding); solo las filas con dato curado restringen con `FIND_IN_SET`. El hosting no tiene ese dato en columna: curarlo a mano en `angel_producto_ai` activa el filtro fila por fila (luego `python seed.py reindex`, porque el texto del embedding cambia).

## Flujo de `/api/chat` (en este orden)

1. `nlp.extraer_perfil` — reglas deterministas, sin LLM (usa los diccionarios `TIPOS_PIEL`, `NECESIDADES`, `CATEGORIAS`, `MARCAS`; amplíalos ahí, no con LLM).
1b. `llm.describir_imagen` — si el cliente envió fotos: las describe con el modelo multimodal y refuerza el perfil; la descripción también entra a `texto_para_embedding`.
2. `llm.generar_embedding` — OpenRouter `EMBEDDING_MODEL` (por defecto `baai/bge-m3`), obligatorio para buscar.
<<<<<<< HEAD
3. `db.buscar_productos` — filtros en SQL + `VEC_DISTANCE_COSINE` en la misma consulta (una de conteo previa vigila el umbral: pendientes > `UMBRAL_SIN_INDEXAR` → 503; por debajo, los pendientes quedan congelados y el chat sigue). El filtro de `tipo_piel` es opt-in: filas con `tipo_piel` NULL pasan y decide el coseno.
4. `llm.redactar_respuesta` — Qwen chat (`LLM_MODEL`) con timeout `LLM_TIMEOUT_SECONDS`; el prompt lleva mensaje + perfil + (descripción de la foto) + conversación reciente (`HISTORIAL_PROMPT` turnos de `angel_chat_mensaje`, sub = cédula o `anon_*`) + fichas internas de `angel_conocimiento` (coseno ≤ `CONOCIMIENTO_DISTANCIA_MAX`) + productos reales. Si falta la key o falla, cae a `_respuesta_plantilla` (comportamiento esperado, no un bug).
=======
3. `db.buscar_productos` — filtros en SQL + `VEC_DISTANCE_COSINE` en la misma consulta (una de conteo previa detecta catálogo sin indexar). El filtro de `tipo_piel` es opt-in: filas con `tipo_piel` NULL pasan y decide el coseno.
4. `llm.redactar_respuesta` — Qwen chat (`LLM_MODEL`) con timeout `LLM_TIMEOUT_SECONDS`; el prompt lleva mensaje + perfil + (descripción de la foto) + conversación reciente (`HISTORIAL_PROMPT` turnos de `angel_chat_mensaje`, sub = cédula o `anon_*`) + fichas internas de `angel_conocimiento` (coseno ≤ `CONOCIMIENTO_DISTANCIA_MAX`) + productos reales. Las respuestas afirmativas se interpretan como continuación de la última pregunta; si el modelo repite cualquier respuesta anterior, se reintenta una vez y se evita devolverla otra vez. Si falla, cae a `_respuesta_plantilla` (comportamiento esperado, no un bug).
>>>>>>> c1375e15d5f279e18f3438b372081282fcffb440
5. `db.guardar_conversacion` — best-effort tras responder: guarda mensaje + respuesta y recorta el histórico (`HISTORIAL_GUARDAR`); invitados (`anon_*`) no se guardan.

## Configuración y entornos

- `.env` se carga con pydantic-settings; con `JWT_ALGORITHM=RS256` (por defecto) la app no arranca sin `JWT_PUBLIC_KEY`; el modo legado HS256 exige `JWT_SECRET`. `config.get_settings` y el cliente de `llm.py` se crean a nivel de módulo / con `lru_cache`: **los cambios de `.env` requieren reiniciar el proceso**.
- El PHP ya firma **RS256** con `Lovemakeup-3.0/config/jwt_private.pem` y sus APIs verifican con `config/jwt_public.pem` (mismo par; `login.php`, `issue_jwt.php`, `producto.php`, etc.). Python solo verifica: `JWT_PUBLIC_KEY` debe apuntar al PEM público de ese mismo par (`ai_public.pem` es copia de `config/jwt_public.pem`, mantenlas idénticas). No hay secreto compartido con `passconfig.env`; `chat_widget.js` de aquí es solo ejemplo de cliente y el widget `chat.php` no está committeado en el repo PHP.
- `POST /api/reindexar` también verifica JWT, y exige el claim `scope=angel:reindex`; el endpoint PHP administrativo firma ese token. Los JWT usados por `/api/chat` conservan su flujo normal, sin permiso de reindexación.
- La fase de visión está **implementada** (22-10-2026): el widget envía `imagenes` (data URLs base64, máx. `MAX_IMAGENES`) en `ConsultaChat`; `llm.describir_imagen` las interpreta con el propio `LLM_MODEL` y la descripción entra al perfil, al embedding (`texto_para_embedding`) y al prompt de redacción. Si la visión falla o tarda, `/api/chat` continúa con solo texto (nunca 502 por una foto). En fotos de rostro: describir solo rasgos de piel visibles, sin identificar personas ni dar diagnósticos.
- OpenRouter es la única puerta de IA. El embedding es solo texto: ante una foto siempre hay una descripción textual antes de calcular el vector.

## Verificación

No hay linter, formateador ni CI configurados. Para verificar un cambio: `pytest -v` + `GET /health` (confirma acceso a MariaDB) + una petición real a `/api/chat` con JWT firmado manualmente si se tocó el flujo completo.

- `todo.md` (versionado, en este repo y en `Lovemakeup-3.0`) concentra el estado y los pendientes de la integración IAngel ↔ Lovemakeup: mantenlo al día al cerrar tareas.
