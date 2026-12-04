# TODO — Ángel × LoveMakeup (estado del día: 2026-11-26)

> Congelación del estado al cerrar la sesión de integración en la VM (Ubuntu 26.04 en Termux proot).
> Este archivo va versionado (no está en `.gitignore`): continúa desde la PC con este checklist.
> Actualización 11-11-2026: se corrigió el caso donde una respuesta afirmativa corta ("Siii") hacía que el modelo recuperara una respuesta antigua: la detección compara todo el historial y reintenta una vez como continuación de la última pregunta.
> **Actualización de la tarde (PC Windows)**: entorno local completo funcionando — ver "Hecho hoy".
> **22-10 (VM)**: fase de visión en marcha — fotos en `/api/chat` con `qwen/qwen3-vl-30b-a3b-instruct` (un solo modelo multimodal para texto y fotos; la descripción entra al embedding `bge-m3` y al prompt). Pendiente e2e con fotos en la PC.
> **22-10 (PC)**: ítem 7 del plan PC aplicado y probado — tablas + GRANTs + 10 fichas + seed + e2e de memoria y fichas; umbral de conocimiento calibrado 0.45 → 0.55.
> **18-11 (PC)**: base de conocimiento experta de cosmetología — ver "Hecho hoy".
> **19-11 (PC)**: reindexación automática/bajo demanda implementada en Ángel y conectada al CRUD PHP; pendiente validar en ejecución con la MariaDB/OpenRouter del entorno.
> **26-11 (PC)**: worker de indexado automático en reposo — ver "Hecho hoy".
> **02-12 (PC)**: saludo aislado sin búsqueda de productos; historial del widget prioritario (BD solo si el widget contiene el saludo inicial), contexto solo para seguimientos ambiguos, separación de perfil al consultar por una persona en foto, mensajes LLM estructurados, temperatura 0.65, respuestas de respaldo excluidas de memoria, detección de repetición por similitud y límite de historial alineado a 4000 caracteres.
> **04-12 (PC)**: conversión USD/Bs integrada con DolarAPI Venezuela (`oficial` por defecto), caché en memoria y cálculo determinista de montos. Validación: `39/39` pruebas verdes y consulta real a DolarAPI confirmada.

## Mapa rápido

| Proyecto | Ruta | Estado global |
|---|---|---|
| **IAngel** (FastAPI, este repo) | VM `/root/IAngel` · PC `Desktop\IA-angel\IAngel` | Código y docs al día; **local Windows e2e completo**; falta despliegue |
| **Lovemakeup-3.0** (PHP tienda) | VM `/root/Lovemakeup-3.0` (rama `Local`) | `chat.php` y llave A en disco; falta commit de la pública + passconfig + despliegue (no hay clon en la PC) |

## ✅ Hecho hoy (no repetir)

- [x] **(04-12, PC) Conversión de precios USD a bolívares con DolarAPI**: `main.py` consulta `https://ve.dolarapi.com/v1/dolares`, usa la fuente configurada `DOLAR_API_FUENTE=oficial` y conserva la tasa `DOLAR_API_CACHE_SEGUNDOS=300` segundos. Si el cliente pide convertir un monto, detecta `$`/`USD`/bolívares y calcula con `Decimal` el resultado exacto antes de pasarlo al prompt de `llm.py`; si no encuentra el monto, entrega la tasa vigente. `GET /api/tasa` expone fuente, tasa y fecha. Al fallar DolarAPI, el chat continúa sin bloquearse. Configuración nueva en `config.py` y `.env.example`. `pytest`: 39/39.

- [x] **(26-11, PC) Worker de indexado automático (sustituye al reindexado externo)**: tarea async en el `lifespan` de `main.py` (`WORKER_ACTIVO=true`); despierta cada `WORKER_INTERVALO_SEGUNDOS` (300) y solo indexa si la app lleva `WORKER_INACTIVIDAD_SEGUNDOS` (600) sin atender `/api/chat` ni `/api/reindexar` (timestamp en memoria, re-chequeo por producto: si vuelve el tráfico, corta la pasada). Toma los congelados de la cola implícita (`db.traer_pendientes`: LEFT JOIN + `embedding IS NULL`, hasta `WORKER_LOTE`=10, orden por ID) y los indexa con la MISMA pool de `db.py` (`db.guardar_embedding`, upsert atómico: la fila entra CON vector, nunca NULL) reutilizando `seed.embed` — cero conexiones dedicadas, adiós doble pull. `/health` expone `pendientes_indexar`. Nuevo `seed.texto_de_producto` como contrato compartido del texto de embedding (seed.py y worker; test de contrato incluido). Errores del worker: log + corte de pasada (backoff natural), jamás tocan al chat. `pytest` 24/24. Falta: desplegar en el VPS (reiniciar uvicorn — settings cacheados), `texto_hash` para detectar ediciones (fase 2) y borrar el backup git local con el secreto (`git branch -D backup-antes-limpieza`) cuando ya no haga falta.

- [x] **(25-11, PC) Congelación por fila: el chat ya no cae con productos sin indexar**: `db.buscar_productos` lanzaba `CatalogoSinIndexarError` (503 TOTAL para todos los clientes) si había UN solo activo sin `embedding` — y como `seed.py` inserta primero sin vector, cualquier reindex en horario de tráfico tumbaba el chat durante toda la corrida. Ahora los pendientes quedan **congelados** (la búsqueda ya los excluía con `ai.embedding IS NOT NULL`: sin vector no hay coseno posible) y el 503 solo salta si los pendientes superan `UMBRAL_SIN_INDEXAR` (0.5 del catálogo activo, en `config.py`: dump fresco o cambio de embeddings sin reindexar). `pytest` 12/12. Pendiente del mismo plan: worker de inactividad dentro de la app (mata el "doble pull" del reindex externo), `texto_hash` para detectar productos editados y `pendientes_indexar` en `/health`

- [x] **(18-11, PC) Base de conocimiento EXPERTA de cosmetología**: `angel_conocimiento` pasó de 10 a **42 fichas activas** con `BD/angel_conocimiento_experto.sql` (nuevo, 32 fichas re-ejecutables con `NOT EXISTS` por tema; no borra nada y funciona con el usuario `angel` sin permiso DELETE). Cobertura: piel madura/anti-edad (criterio del negocio: las bases secas marcan las arrugas, conviene base humectante de acabado luminoso — más polvos y arrugas, ojeras y correctores, labiales, párpados, cejas, rubor), tipos de piel (grasa, seca vs. deshidratada, mixta, sensible/rosácea, acné), tono/subtonos y oxidación de la base, teoría de color de correctores, acabados y texturas de base, ingredientes activos (hialurónico, niacinamida, vitamina C, retinol, salicílico), técnica y rutina (orden, primer de ojos, fijación en clima caluroso, esponja vs. brocha, errores comunes), manchas/SPF y límites de seguridad (cuándo derivar a dermatólogo). Aplicado a MariaDB-Angel local y **42/42 vectorizadas** con `seed.py conocimiento`. Cambios de código: `CONOCIMIENTO_TOP` 3 → **5** (dos temas por consulta se quedaban sin ficha), `SYSTEM_PROMPT` pide razonar como cosmetóloga explicando el porqué técnico, y `nlp.py` amplió diccionarios (`arrugas` += arruguitas/antiarrugas/líneas finas/madura/edad; nueva necesidad `ojeras`; `acne` += granito/barrito/espinilla; `sensible` += rosácea) para que el perfil refuerce el embedding. **Pendiente de sync al hosting**: ejecutar el SQL en phpMyAdmin + `seed.py conocimiento` + subir el código

## 🔜 Pendiente — IAngel / entornos (añadido 18-11)

- [ ] **Sync de la base experta al hosting**: phpMyAdmin (base `u417714339_Lovemakeupbd`) → pegar `BD/angel_conocimiento_experto.sql` → `python seed.py conocimiento` apuntando al hosting (o regenerar ahí). Sin esto, Ángel en producción sigue con las 10 fichas viejas
- [x] **(18-11, PC) Política de devoluciones ajustada (decisión del negocio: no devoluciones de dinero, sí cambio por defectuoso)**: la ficha 'Garantía de productos' (id 3) se renombró a **'Devoluciones, cambios y garantía'** ("no se hacen devoluciones de dinero: ventas finales; por garantía sí cambia lo defectuoso en 5 días con foto y factura") y se añadió la ficha **'Producto defectuoso al recibir'** (id 43) como gancho semántico propio — el diagnóstico con bge-m3 mostró que "me llegó una base defectuosa" dejaba la ficha de política fuera del top-5 (0.512, rank 6) y la ficha dedicada la sube a **#1 (0.435)**. Ambas plantillas actualizadas en `BD/angel_chat.sql` y `BD/bd.sql`; **43 fichas activas re-vectorizadas**; `pytest` 12/12

- [x] **Reindexación automática y bajo demanda (19-11)**: `seed.py` ahora ofrece funciones reutilizables para productos completos/por ID y conocimiento completo/por IDs/solo pendientes, manteniendo CLI; `POST /api/reindexar` verifica JWT más `scope=angel:reindex`; PHP añade `controlador/api/reindexar_angel.php`, protegido por sesión, rol administrador y permiso del módulo Productos. El CRUD reindexa el producto luego de crear/editar (si Ángel falla, conserva el guardado e informa que queda pendiente). Cómo invocarlo desde el panel y ejemplos JSON están en `README.md`. Falta smoke-test con el servicio y OpenRouter reales.
- [x] **RS256 en IAngel**: `config.py` (`JWT_ALGORITHM=RS256` por defecto + `JWT_PUBLIC_KEY`; `jwt_secret` queda como modo legado HS256), `auth.py` (verifica la firma leyendo el PEM), `test_api.py` con par RSA efímero → `pytest` **7/7 verde** (válido/inválido/expirado/sin token + NLP + dimensiones)
- [x] **RS256 desde el lado PHP ya existía**: `login.php`, `issue_jwt.php` y ~8 APIs firman/verifican con `config/jwt_{private,public}.pem` (openssl_sign SHA256); no hay secreto compartido HS256 que sincronizar
- [x] **LLM de pago**: `qwen/qwen3-30b-a3b-instruct-2507` (instructivo, sin razonamiento) y `LLM_TIMEOUT_SECONDS=6.0`
- [x] **Embeddings**: `qwen/qwen3-embedding-0.6b` **ya no tiene endpoints en OpenRouter** (404 "No endpoints found"). Reemplazado por **`baai/bge-m3`**: 1024 dimensiones nativas (la columna `VECTOR(1024)` queda intacta), multilingüe, ~$0.01/M tokens. Cambio aplicado en `config.py`, `llm.py`, `.env`, `.env.example`, `README.md`, `AGENTS.md`
- [x] **Llaves RSA par A** (2048 bits, emparejadas y verificadas) copiadas en la VM a: `IAngel/ai_private.pem` + `ai_public.pem` y `Lovemakeup-3.0/config/jwt_{private,public}.pem` (600)
- [x] **`.env` de IAngel en la VM**: completo y validado (RS256, MariaDB, `OPENROUTER_API_KEY` con crédito $50/mes). ES SECRETO: no versionar
- [x] **`chat.php` en el clon** (rama `Local`, commit "Angel V1"): firma su propio JWT RS256 de 1 h (`sub=love_makeup_user`) con `ANGEL_PRIVATE_KEY_PATH` de `passconfig.env`, llama a `ANGEL_API_URL` con `Authorization: Bearer` y envía `historial` (IAngel lo ignora por ahora, base de la Fase 2)
- [x] Docs de IAngel actualizadas y sincronizadas con el código (README, AGENTS.md, .env.example)
- [x] **(Tarde, PC Windows) Entorno local completo y e2e verde**:
  - Deps del venv reinstaladas (faltaba `cryptography`) → `pytest` 7/7
  - `.env` local regenerado al estado actual (RS256 + `ai_public.pem` + `bge-m3` + LLM pago); la key OpenRouter vieja del PC estaba revocada (401 User not found) → reemplazada por la válida
  - Llaves `ai_private.pem`/`ai_public.pem` verificadas en disco (par emparejado, 2048, sin passphrase) — **es el par de PRUEBA local; no el par A del hosting**
  - **MariaDB 11.8.4 instalada nativa en Windows** (MSI `archive.mariadb.org`, servicio `MariaDB-Angel`, puerto **23307**, datadir `C:\MariaDB-Angel\data`). Docker descartado: `docker pull` muere en blobs grandes con `tls: bad record MAC` (Wi-Fi USB del PC; pulls chicos OK; sin proxy en el sistema)
  - Base `u417714339_lovemakeupbd` + import de `BD/bd.sql` (21 tablas, 58 productos) + `BD/schema.sql` + usuario `angel`@`%` con grants mínimos
  - `python seed.py reindex` → **57/57 productos activos indexados** (0 sin vector)
  - `GET /health` → `{"status":"ok"}`; e2e con JWT RS256 firmado por `prueba_e2e.py` (nuevo script, no lo recoje pytest): chat 200 con producto real (`Base Matte` $5.00 stock 39; labiales multi-producto con precios reales), **401 token basura y 422 mensaje corto verificados**
- [x] **Decisión de diseño — filtro `tipo_piel` opt-in**: el hosting no tiene columna de tipo de piel; esa semántica vive en la descripción (que ya entra en el vector). `db.buscar_productos` ahora filtra solo filas con `tipo_piel` curado (`ai.tipo_piel IS NULL` pasa el filtro y decide el coseno). No se fabrican datos; la columna queda lista para cocción manual futura desde phpMyAdmin. `pytest` sigue 7/7
- [x] **(22-10, VM) Fase de visión implementada**: `ConsultaChat.imagenes` (data URLs base64, máx. `MAX_IMAGENES=3`, ~3 MB c/u); `llm.describir_imagen` describe con el propio `LLM_MODEL` (`qwen/qwen3-vl-30b-a3b-instruct`: un solo modelo multimodal para texto y fotos) y la descripción entra al perfil, al embedding (`texto_para_embedding`) y al prompt de redacción. Si la visión falla o tarda (`VISION_TIMEOUT_SECONDS=15`), el flujo sigue con solo texto (nunca 502 por una foto). Manejo de rostro: solo rasgos de piel visibles, sin identificar personas ni diagnósticos. `pytest` 7/7; llamada de visión validada en vivo contra OpenRouter. El widget `chat.php` ahora SÍ envía las imágenes (canvas máx 1024px + JPEG 0.85, limpieza tras enviar, badge con el contador, texto por defecto si van solo fotos); `prueba_e2e.py` soporta `imagen ruta.jpg`. Pendiente: e2e completo con foto en la PC (ítem 5 del plan PC)
- [x] **(22-10, e2e en PC) Visión con Foto REAL de rostro VERDE**: la descripción detectó "tono uniforme con ligero brillo en zona T, sin acné ni rojeces" → entró al embedding → recomendación correcta. Pipeline completo 16.1s (visión ~11s + embedding + redacción). Optimización disponible si molesta la latencia: `detail: "low"` en `describir_imagen`
- [x] **(22-10, VM) Memoria de conversaciones + base de conocimiento ("Ángel aprende")**: `BD/angel_chat.sql` con `angel_chat_mensaje` (por `sub`; **solo usuarios logueados**, `anon_*` no se guarda — decisión del equipo) y `angel_conocimiento` (fichas curadas en phpMyAdmin + `VECTOR(1024)`); `db.leer_conversacion` (últimos `HISTORIAL_PROMPT=8` turnos al prompt) y `db.guardar_conversacion` (best-effort + retención `HISTORIAL_GUARDAR=50`) y `db.buscar_conocimiento` (coseno ≤ `CONOCIMIENTO_DISTANCIA_MAX=0.55` tras calibración, `CONOCIMIENTO_TOP=3`); `llm.redactar_respuesta` recibe historial + fichas (SYSTEM_PROMPT: continuar el hilo, usar fichas solo si encajan); `seed.py conocimiento` (bge-m3); `chat.php` firma el JWT con la cédula de `$_SESSION['id']` (invitados: `anon_*`). Tests **9/9** (2 nuevos de historial). En PC: ver "Hecho hoy" del 22-10 (ítem 7 aplicado y probado)
- [x] **(22-10, PC) Ítem 7 aplicado y probado en local**: `BD/angel_chat.sql` ejecutado como root en MariaDB-Angel (tablas `angel_conocimiento` + `angel_chat_mensaje` creadas) + GRANTs del usuario `angel`@`%` (SELECT/INSERT/UPDATE en conocimiento; SELECT/INSERT/UPDATE/DELETE en mensajes); sembradas **10 fichas de prueba** (3 plantillas del SQL + 7 tips genéricos por tipo de piel — las reales las cura el negocio en phpMyAdmin); `seed.py conocimiento` → **10/10 vectorizadas**. e2e verde: memoria (3 turnos persistidos; follow-up "ese producto" resuelto por el historial con perfil vacío), ficha garantía usada textualmente ("5 días con foto y factura"), ficha envíos usada tras el ajuste de umbral ("48 y 72 horas")
- [x] **(22-10, PC) Ángel ya no responde "seco" ni recomienda con cualquier mensaje**: tres causas halladas con diagnóstico en vivo (batería de saludos con subs `anon_*`, que no tocan memoria): 1) fallback silencioso —si la redacción pasaba de `LLM_TIMEOUT_SECONDS=6.0` caía a `_respuesta_plantilla` (bullets secos: "¡Hola! Esto es lo que te recomiendo…") **sin loguear nada**; reproducido con "buenas tardes" a 6.4s—; 2) `max_tokens=300` cortaba respuestas a media frase; 3) el prompt SIEMPRE llevaba 5 productos (el ORDER BY vectorial devuelve algo aunque digas "hola") y el SYSTEM_PROMPT no contemplaba saludos, así que recomendaba igual. Fix en `llm.py`: log del fallback (`angel.llm`, `log.exception`), regla de small-talk en SYSTEM_PROMPT (saluda y pregunta qué busca; NO recomendar hasta que pidan) y `max_tokens` 300 → 450; y `LLM_TIMEOUT_SECONDS` 6.0 → 10.0 en `config.py` + `.env` + `.env.example` (la plantilla queda como último recurso). Verificación: 8/8 saludos cálidos SIN recomendaciones ni plantillas (0.9-5.7s), caso real de producto completo en 7.5s, `pytest` 9/9. Observación menor: Qwen a veces ignora la regla "sin Markdown" (preexistente)
- [x] **(22-10, PC) Umbral de conocimiento calibrado: `CONOCIMIENTO_DISTANCIA_MAX` 0.45 → 0.55**: con bge-m3 las fichas pertinentes quedan ~0.4-0.5 (garantía 0.404, horario 0.242, tip grasa 0.364) y la de envíos —correcta— medía 0.507 y NO entraba con 0.45; el ruido arranca ~0.51-0.54 y el SYSTEM_PROMPT ya decide si aplica la ficha inyectada. Cambio en `config.py` (default), `.env` y `.env.example`; `pytest` 9/9 y e2e de envíos re-verificado con uvicorn reiniciado (settings cacheados al arranque)

## 🔜 Pendiente priorizado — para hacer en la PC

- [ ] **1. Widget de punta a punta — PARCIAL (22-10)**: ya existe el clon en `c:\xampp\htdocs\LoveMakeup\Lovemakeup-3.0` (rama `Local` al día, HEAD `5fdd661`) con `config/jwt_{private,public}.pem` y `passconfig.env` con SMTP/Cloudinary/BD. **Falta añadir al final de `passconfig.env`** (gitignored, no se versiona):
  ```dotenv
  ANGEL_API_URL=http://127.0.0.1:8000/api/chat
  ANGEL_PRIVATE_KEY_PATH=C:\Users\Administrador\Desktop\IA-angel\IAngel\ai_private.pem
  ```
  (la privada del par de PRUEBA de la PC — IAngel local verifica con `ai_public.pem`; con la del par A del clon todo devolvería 401). Tienda servida por `c:\xampp\apache` en `http://localhost:8080/LoveMakeup/Lovemakeup-3.0`. Luego: login en la tienda → chat real en navegador, texto y con foto (sin esas vars, `chat.php` no firma token y el chat queda en modo degradado sin llamar a Ángel)
- [ ] **2. Decisión de despliegue**: dónde correrá Ángel en producción (¿hosting con Passenger? ¿VPS?) — de esto salen `CORS_ORIGINS`, `ANGEL_API_URL` público y el hosting de las llaves
- [ ] **3. Uniformar llaves al desplegar**: en el hosting colocar `config/jwt_private.pem` **y** `config/jwt_public.pem` del mismo par **a la vez** (si no, los logins fallarían; tokens de 1 h → ventana sin impacto). El par del PC es de PRUEBA; el "par A real" está en la VM (`ai_*.pem` de Download)
- [ ] **4. (Opcional) MariaDB en la VM**: quedó rota (`mariadb-server` en estado `iHR`, datadir vacío); solo si se quiere dev desde el teléfono — la BD real de desarrollo vive en la PC (`MariaDB-Angel`, 11.8.4, puerto 23307)
- [ ] **5. e2e con fotos en la PC**: `python prueba_e2e.py imagen ruta.jpg` contra el servidor local, una vez integrada la fase de visión ítems de abajo
- [x] **6. `.env` con modelo solo-texto — HECHO en la copia de esta PC (22-10)**: `LLM_MODEL=qwen/qwen3-vl-30b-a3b-instruct` en `IAngel/.env` + uvicorn reiniciado (`pytest` 9/9, `/health` ok). **OJO: la OTRA copia (`C:\Proyectos\IAgel`, PC de migue, Python 3.15) sigue con el modelo solo-texto** — allí la visión falló con `404 - No endpoints found that support image input` y el chat continuó solo con texto (200 en 4.2s: fallback esperado, nunca 502 por una foto). Fix en esa copia: `LLM_MODEL=qwen/qwen3-vl-30b-a3b-instruct` en su `.env` **y reiniciar uvicorn** (o `VISION_MODEL=qwen/qwen3-vl-30b-a3b-instruct` dedicado si se quiere conservar un LLM de texto para redacción). `VISION_MODEL` vacío = usa `LLM_MODEL`
- [x] **7. Base de conocimiento + memoria (NUEVO, "Ángel aprende") — HECHO en la PC el 22-10** (detalle en "Hecho hoy"):
  1) `git pull` — estaba al día (commit `2664ee2`)
  2) `BD/angel_chat.sql` aplicado como root en MariaDB-Angel 23307 + GRANTs de `angel`@`%` (la única cuenta angel es la de host `%`)
  3) 10 fichas de prueba sembradas (3 plantillas del SQL + 7 tips genéricos de piel) — las fichas de producción las escribe el equipo en phpMyAdmin
  4) `python seed.py conocimiento` → 10/10 vectorizadas
  5) e2e verde: memoria por usuario (3 turnos + follow-up resuelto por historial), ficha garantía, ficha envíos
  6) Ajuste fino hecho: `CONOCIMIENTO_DISTANCIA_MAX` 0.45 → 0.55; `HISTORIAL_PROMPT` queda en 8. Si algún día inyecta fichas que sobran, bajarlo (el ruido bge-m3 vive ~0.51-0.54)

## 🔜 Pendiente — IAngel / entornos

- [ ] **MariaDB en la VM**: quedó a mitad de instalación (`dpkg --configure -a`). En la PC ya existe el servicio `MariaDB-Angel` (11.8.4, puerto 23307) — traer el `.env` real de la VM a la VM-mismo para e2e allá, o replicar este proceso (import + seed)
- [ ] **Sincronizar llaves y `.env`**: el par de la PC es de PRUEBA local; cuando toque despliegue, usar el par A real (VM → PC/hosting) y la key OpenRouter vigente. Al editar `.env`: reiniciar el proceso (`get_settings` y el cliente de `llm.py` van cacheados)
- [ ] **Opcional — curación de `tipo_piel`**: si el negocio quiere el filtro determinista de tipo de piel, llenar `angel_producto_ai.tipo_piel` desde phpMyAdmin (el filtro opt-in lo activa por fila; luego `python seed.py reindex` porque el texto del embedding cambia)
- [ ] **(Opcional) smoke-test del widget**: `php-cli` renderizando `vista/complementos/chat.php` con un `passconfig.env` mínimo para comprobar que `openssl_sign` construye el token sin errores PHP

## 🔜 Pendiente — Lovemakeup-3.0 (PHP)

- [x] **Persistencia del widget al navegar (02-12, PC)**: `vista/complementos/chat.php` restaura el historial de texto con `sessionStorage` al cambiar de página en la misma pestaña; se elimina al cerrar la pestaña. El contador de consultas de invitados también se conserva. Los adjuntos de imagen no se guardan.
- [x] **1. Commitear la pública del par A — HECHO**: commit `1f55e7f` empujado a `origin/Local` desde la VM; HEAD y disco ya son par A (`ad7190…` = `IAngel/ai_public.pem`). En la PC basta `git pull`
- [ ] **2. `passconfig.env` LOCAL** (gitignored, no viene en el clon):
  ```dotenv
  ANGEL_API_URL=http://127.0.0.1:8000/api/chat
  ANGEL_PRIVATE_KEY_PATH=config/jwt_private.pem
  ```
  (la privada del par A ya está en esa ruta del disco, sin passphrase; el resto de variables `DB_*` irán cuando se sincronicen las del hosting)
- [ ] **3. Despliegue del par (cuando toque)**: en el hosting colocar `config/jwt_private.pem` = privada A **y** `config/jwt_public.pem` = pública A **ambos a la vez** (si no, los logins fallarían: quien firma y quien verifica quedarían con pares distintos). Tokens de 1 h → ventana sin impacto. Y push de la rama `Local`
- [ ] **4. Prueba post-despliegue**: login real de la tienda → token → `/api/chat` del servidor HTTPS público de Ángel; y ajustar `CORS_ORIGINS` con el dominio real de la tienda

## 🚧 Fase 2 (decisión del usuario: pospuesto)

- [ ] **Historial de conversación**: el widget ya envía `historial` (≤12) y `ConsultaChat` lo ignora; implementar implies añadir campo, prompt con últimos N mensajes y (opcional) contexto en `texto_para_embedding`
- [ ] Limpieza: borrar `package-lock.json` huérfano (85 bytes, sin `package.json`) y decidir sobre `chat_widget.js` de ejemplo
- [ ] `/health` riguroso: comprobar `VERSION()` de MariaDB ≥ 11.7 y disponibilidad del modelo de embeddings
- [ ] `seed.py` en lotes (entrada en arreglo) con límite de tasa para catálogos grandes

## Notas de entorno (VM)

- Los **pipes** largos (`cmd | tail`) pueden colgarse si hay I/O saturado; redirige a archivo y `tail` aparte
- `OPENROUTER_API_KEY` vive solo en `IAngel/.env` (nunca versionar; validar con `/api/v1/auth/key`)
- Módulos/config se leen al arrancar el proceso: tras editar `.env` hay que **reiniciar uvicorn**
- MariaDB: ver también `AGENTS.md` — reglas de BD (solo-lectura del catálogo; tabla propia `angel_producto_ai`)
