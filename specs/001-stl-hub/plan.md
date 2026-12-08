# Plan técnico — Spec 001 (STL-Hub Unified)

Cero código productivo. Mapea RF por sección. Contiene la arquitectura (tu `SPEC.md`), los contratos Pydantic (tu `DATA_MODELS`) y los hitos (tu `PLAN.md`).

## Estructura de módulos
```
stl_search_engine/
├── src/stlhub/
│   ├── core/                      # núcleo testeable SIN Qt (constitución nº 3)
│   │   ├── models.py              # contratos Pydantic (RF-8)
│   │   ├── errors.py              # errores de red/plataforma (RF-7, RF-32)
│   │   ├── config.py              # rutas, ajustes, platformdirs (RF-13, RF-16, RF-25)
│   │   ├── adapters/
│   │   │   ├── base.py            # BaseRepositoryAdapter + capacidad (RF-1, RF-2)
│   │   │   └── <plataforma>.py    # 8 adaptadores (RF-3, RF-4, RF-5)
│   │   ├── search.py              # búsqueda paralela, merge, paginación (RF-6..RF-11)
│   │   ├── download.py            # cola, semáforo(3), trimesh, ruta (RF-14..RF-20)
│   │   └── vault.py               # cifrado de credenciales, keyring (RF-21..RF-27)
│   └── ui/                        # PySide6 + qasync (capa fina)
│       ├── app.py                 # arranque, tema nativo, 3 vistas (RF-29, RF-30)
│       ├── bridge.py              # puente UI↔async (qasync) (RF-28)
│       └── views/                 # explorer.py, downloads.py, vault_view.py (RF-12, RF-15)
├── tests/                         # pytest (unit + integración con fakes)
├── build/                         # scripts Nuitka (RF-33)
├── requirements.txt               # versiones exactas
└── pyproject.toml                 # ruff + pytest
```
- `core/` → lógica de negocio sin Qt (RF-1..RF-27, RF-31..RF-34).
- `ui/` → solo presentación y puente (RF-12, RF-15, RF-28..RF-30).

## Modelo de datos (contratos Pydantic) — tu `DATA_MODELS.py`
```python
# models.py (descripción; el .py lo genera el agente de build)
class PlatformCapability(BaseModel):     # RF-2
    platform: str
    requires_auth: bool
    allows_guest: bool
    auth_kind: Literal["none", "api_key", "token", "password"]

class Model3D(BaseModel):                # RF-8 (normalizado)
    id: str
    title: str
    author: str
    platform: str
    thumbnail: str | None
    download_url: str
    license: str | None
    formats: list[str]                   # ["stl","3mf","zip"]
    published_at: datetime | None
    download_count: int | None

class Page(BaseModel):                   # RF-9 (paginación unificada)
    items: list[Model3D]
    page: int
    page_size: int                       # p. ej. 24
    total: int | None
    has_next: bool

class Credentials(BaseModel):            # RF-21 (nunca en claro en disco)
    platform: str
    api_key: str | None = None
    token: str | None = None
    username: str | None = None
    password: str | None = None

class DownloadTask(BaseModel):           # RF-14, RF-15, RF-18, RF-20
    id: str
    model: Model3D
    status: Literal["queued","running","done","failed"]
    progress: float                      # 0.0..1.0
    path: str | None
    error: str | None
```
Ejemplo de resultado normalizado (`Model3D`):
```json
{
  "id": "printables:3161",
  "title": "3D Benchy",
  "author": "CreativeTools",
  "platform": "Printables",
  "thumbnail": "https://.../thumb.png",
  "download_url": "https://.../file.stl",
  "license": "CC-BY",
  "formats": ["stl"],
  "published_at": "2024-05-31T10:00:00Z",
  "download_count": 15230
}
```

## Algoritmo / lógica clave
**Selección de modo por adaptador (RF-1..RF-5)**
1. Cada adaptador declara `capability` (requiere-auth / permite-invited).
2. Si hay credenciales → modo autenticado (RF-3).
3. Si no hay credenciales y `allows_guest` → modo invitado (RF-4).
4. Si no hay credenciales y `requires_auth` → auto-omitir + notificar (RF-5).

**Búsqueda unificada (RF-6..RF-11)**
1. Recoger en paralelo (`asyncio.gather`) las plataformas activas/filtradas (RF-6).
2. Cada tarea que falla o devuelve rate-limit → se captura y se omite, continuando con el resto (RF-7).
3. Normalizar cada resultado a `Model3D` (RF-8).
4. Fusionar en una lista ordenada y paginar en cliente (`page_size=24`) (RF-9).
5. Si la lista final está vacía → mensaje «sin resultados» (RF-11).

**Puente UI↔async con qasync (RF-28)**
1. El bucle asyncio se integra en el bucle de eventos de Qt vía `qasync`.
2. La UI lanza corutinas (`asyncio.ensure_future`) para red/descargas; la UI nunca espera de forma síncrona.
3. Los resultados vuelven a la UI mediante signals/`call_soon_threadsafe`.

**Cola de descargas (RF-14..RF-20)**
1. `asyncio.Semaphore(3)` limita a 3 descargas simultáneas; el resto espera en cola (RF-14).
2. Descargar a un temporal `.partial`; progreso → barra (RF-15).
3. Sanitizar nombre + sufijo único en `/Descargas/{Plataforma}/{Modelo}/` (RF-16).
4. Si se interrumpe → descartar `.partial`, marcar fallida (RF-18).
5. Al terminar → validar con `trimesh` (RF-19); **si es `.zip` → extraer en un temporal y validar cada malla**; si falla → borrar, marcar fallida, reintento (RF-20).

**Vault de credenciales (RF-21..RF-27)**
1. Contraseña maestra → `PBKDF2HMAC`/`Argon2` deriva clave; o `keyring` aporta el secreto (RF-26).
2. Cifrar con `Fernet` (AES+HMAC autenticado) antes de persistir en `stlhub_vault.enc` (RF-22).
3. Nunca registrar ni mostrar en claro (RF-27).

## Contrato de interfaz
- **Adaptador** (core): `capability -> PlatformCapability`; `async search(query, page) -> Page`; `async download(model, dest) -> Path`.
- **Vault** (core): `unlock()`, `get_credentials(platform)`, `set_credentials(creds)`, `test_connection(platform) -> bool`.
- **Búsqueda** (core): `async unified_search(query, platforms, page) -> Page`.
- **UI** (vistas): Explorador (RF-12), Gestor de descargas (RF-15), Bóveda/Config (RF-30); 3 vistas navegables.

## Decisiones técnicas
- **qasync** en vez de hilos/`QtConcurrent`+asyncio separado → integra asyncio en el bucle Qt sin bloquear (constitución nº 3, RF-28).
- **`httpx` por defecto; `curl_cffi` solo donde haga falta fingir TLS; `gql` para GraphQL** en vez de Playwright → red ligera sin procesos de navegador (RF-34). Descartado: Playwright (pesado).
- **Pydantic** en vez de `dataclass` → validación/serialización estricta de contratos (RF-8).
- **Fernet** en vez de AES-CBC manual → cifrado autenticado, menos errores de implementación (security.md).
- **PBKDF2HMAC/Argon2** vía `cryptography` en vez de hash simple → derivación de clave resistente a fuerza bruta (security.md).
- **`Semaphore(3)`** en vez de descargas ilimitadas → evitar rate-limit/baneo (RF-14).
- **Sanitizar + sufijo único** en vez de sobreescribir → nunca perder archivos (RF-16).
- **Capacidad declarada por adaptador** en vez de sondeo en runtime → determinista, sin peticiones desperdiciadas (RF-2).
- **Cola en memoria** en vez de base de datos → la cola es volátil; no se necesita persistencia (RF-14).
- **Caché de miniaturas en `platformdirs`** en vez de carpeta propia → ubicación estándar por SO (RF-13).
- **`trimesh`** para validar en vez de comprobación manual → detección robusta de malla corrupta (RF-19).
- **Nuitka** (indicado por el usuario) en vez de PyInstaller → binario nativo según requisito (RF-33).
- **Tests con fakes manuales de adaptadores** en vez de red real ni `pytest-httpx` obligatorio → tests sin red ni dependencias extra.

## Estrategia de tests
- **Unitarios** (`pytest`, sin red, sin Qt): validación de `Model3D`/`Page` (RF-8, RF-9); sanitizado+sufijo de ruta (RF-16); selección de modo por capacidad (RF-2..RF-5); cripto del vault roundtrip (RF-21, RF-22); paginación/merge (RF-9).
- **Integración**: adaptadores con respuestas HTTP simuladas (fakes) → modo invitado/auto-omitir (RF-4, RF-5); cola de descargas con servidor falso → semáforo(3), `.partial`, validación (RF-14..RF-20).
- **UI / build**: no automatizable de forma fiable (qasync, render, Nuitka) → **demo manual** conforme a constitución nº 4 (RF-12, RF-15, RF-28..RF-30, RF-33).
- **Herramienta**: `pytest` + `ruff` (`.venv/bin/pytest -q`, `.venv/bin/ruff check`).

## Hitos de implementación (tu `PLAN.md`, venv → Nuitka)
1. **M0 — Entorno**: `python3.12 -m venv .venv`, `requirements.txt` con versiones exactas, `ruff`+`pytest` configurados.
2. **M1 — Núcleo de datos**: `models.py`, `errors.py`, `config.py` + tests (RF-8, RF-32).
3. **M2 — Adaptadores**: `base.py` + capacidad + 8 adaptadores (mejor esfuerzo) + tests con fakes (RF-1..RF-5).
4. **M3 — Búsqueda**: paralela, merge, paginación + tests (RF-6..RF-11).
5. **M4 — Descargas**: cola, semáforo(3), ruta, `trimesh` + tests (RF-14..RF-20).
6. **M5 — Vault**: cifrado, keyring, probar conexión + tests (RF-21..RF-27).
7. **M6 — UI**: PySide6 + qasync, 3 vistas, tema nativo (RF-12, RF-15, RF-28..RF-30).
8. **M7 — Build**: scripts Nuitka Linux (+ Windows/macOS preparados) (RF-33).
9. **M8 — Validación**: `ruff` + `pytest` + demo de todos los RF.

---

## Cambio C3 — descarga real MMF/MakerWorld + token Thingiverse (RF-35…RF-39)

Sección añadida al plan para el cambio C3 ya aprobado en spec. No reescribe M0–M10; se ejecuta como hito adicional posterior a M8.

### 1. Alcance / RF
- **RF-35**: descarga real en **MyMiniFactory** y **MakerWorld**.
- **RF-36**: guardias de fallo honestas (enlace no resoluble / extensión no permitida → `DownloadError` con mensaje en español).
- **RF-37**: **Thingiverse** solo con token (`Authorization: Bearer`).
- **RF-38**: probar conexión de Thingiverse antes de guardar credenciales (401 → no guardar).
- **RF-39**: mensajes de error honestos en Thangs (401 → `AuthRequiredError`) y MakerOnline (`code:11111` → `PlatformError`).
- **Fuera de alcance**: cola de descargas (`build_download_worker`, `download_filename`), resolver enlaces antes de nombrar el archivo final, límites de descarga por sesión invitada, nuevos endpoints autenticados de MakerWorld.

### 2. Sondeo en vivo (resultados reales, 2026-11-17)
Scripts de sondeo: `/tmp/opencode/probe_c3_mmf.py`, `/tmp/opencode/probe_c3_makerworld.py` (solo GET/POST de sondeo, `Range: bytes=0-63`, sin descargas grandes).

- **MyMiniFactory (RF-35) — verificado end-to-end en 3 objetos** (2 `.stl`, 1 `.zip`):
  1. `GET https://www.myminifactory.com/download/{obj_id}` → `302 Location: https://dl4.myminifactory.com/object-assets/<hash>/threedfiles/<archivo>.stl|.zip?...`
  2. `GET` del `Location` con `Range: bytes=0-63` → `206` con bytes reales.
  - `obj_id` = `raw["obj_id"]` del search (**no** el id del print; p. ej. search `id=17885` → `obj_id=84304`).
  - Descartados: `GET /api/v2/objects/{id}` → `401 access_denied`; `GET /myObjects/{id}/downloadables` → `404`.
- **MakerWorld (RF-35/36) — endpoint medido, invitado bloqueado**:
  - `GET https://makerworld.com/api/v1/design-service/design/{designId}/model?type=download` (y `/api/v1/design-service/instance/{instanceId}/f3mf?type=download`) con headers `X-BBL-Client-Type: web`, `X-BBL-Client-Version: 00.00.00.01`, `X-BBL-App-Source: makerworld`, `X-BBL-Client-Name: MakerWorld` → **`403 {"code":1,"error":"Please log in to download models."}`**.
  - Límite de invitado reportado en la web oficial ≈ 5 modelos/día sin sesión; gate de login activo ahora mismo.
  - Shape en `200` inferido del JS de la app: `{url, name}` — **NO verificado en vivo** → exige sondeo previo en fase de tareas con credenciales o con sesión que devuelva 200.
- **Thingiverse (RF-37/38)**: sin token → `401 NO_TOKEN_PROVIDED` (verificado en sondas previos).
- **Thangs / MakerOnline (RF-39)**: 401 → `AuthRequiredError`; `code:11111` → `PlatformError` (comportamiento ya honesto, verificado en sondas previos).

### 3. Módulos a tocar
- `src/stlhub/core/adapters/base.py`: ampliar `RequestSpec` (NamedTuple) con `headers: dict | None = None` y `follow: bool = True`; helper compartido `download_resolving(model, dest, resolver, on_progress)` en `HttpGuestAdapter` (guardia de URL directa + resolver + validar extensión RF-36 + `model_copy(update={"download_url": link})`).
- `src/stlhub/core/adapters/mymimifactory.py`: `parse_item` pasa `download_url = https://www.myminifactory.com/download/{obj_id}` (sin extensión → RF-17 usa `formats`); `download()` resuelve con `follow=False` (seguir `302` a mano), valida extensión del `Location` (RF-36), descarga con `Range` opcional.
- `src/stlhub/core/adapters/makerworld.py`: `download()` llama al endpoint medido con headers `X-BBL-*`; si 403/login → `DownloadError` RF-36 en español (con reintento si aplica); si 200 → resolver `url` del body y descargar vía helper.
- `src/stlhub/core/adapters/thingiverse.py`: `capability` pasa a `requires_auth=True, allows_guest=False` (RF-5 auto-omite sin petición); headers `Authorization: Bearer <token>` desde `Credentials.token` (RF-37).
- `src/stlhub/core/vault.py`: sin cambios de lógica — RF-38 ya cubierto por `test_connection`/`set_credentials_if_valid` (401 → `AuthRejected` → no guardar); solo asegurar que el flujo de Thingiverse usa `auth_kind="token"`.
- `src/stlhub/core/adapters/thangs.py` / `makeronline.py`: sin cambios de código (comportamiento ya honesto) — solo tests RF-39.
- Tests: `tests/test_rf_coverage.py` (rango RF-1…RF-39 + entradas RF-35…RF-39), `tests/test_guest_adapters.py` (Thingiverse fuera de `GUEST_ADAPTERS`, fixture MMF con `obj_id` y nueva expectativa de `download_url`), `tests/test_auth_adapters.py` (Thingiverse en `AUTH_ADAPTERS` + RF-37/38), nuevos tests de resolución MMF/MakerWorld.

### 4. Modelo de datos
- `Model3D.download_url` (MMF): `https://www.myminifactory.com/download/{obj_id}` — sin extensión; la extensión la aporta `formats` (RF-17).
- `Model3D.download_url` (MakerWorld): endpoint `type=download`; el enlace real se obtiene en `download()` y se inyecta con `model_copy(update={"download_url": link})` antes de bajar (patrón ya usado por Printables).
- `Credentials.token` → cabecera `Authorization: Bearer <token>` (Thingiverse, RF-37). Sin campos nuevos en contratos.
- `RequestSpec` (NamedTuple, aditivo y compatible con constructores existentes): `headers: dict | None = None`, `follow: bool = True`.
- `DownloadTask` / cola: **sin cambios**.

### 5. Decisiones (con alternativa descartada)
1. **MMF vía `GET /download/{obj_id}` + seguir `302` a mano (`follow=False`)** — descartado: seguir redirects automáticamente en `_send` (no permite validar la extensión del `Location` antes de escribir el archivo → RF-36 se volvería un fallo tardío de "malla corrupta"); y `GET /api/v2/objects/{id}` o `/downloadables` (medidos: 401/404).
2. **Helper compartido `download_resolving` en `HttpGuestAdapter`** en vez de triplicar la lógica en Printables/MMF/MakerWorld — descartado: copiar el patrón de Printables en cada adaptador (deriva de implementación; la suite T23 de Printables deja de ser regresión común).
3. **Thingiverse `allows_guest=False` + `requires_auth=True`** — descartado: mantener capability guest actual (RF-5 dejaría de auto-omitir y cada búsqueda lanzaría una petición destinada a fallar con 401, desperdiciando red y ensuciando RF-7).
4. **MakerWorld: pre-check con `DownloadError` RF-36 en español ante 403/login** — descartado: propagar el error crudo 403 de la plataforma (RF-36 exige mensaje honesto en español) o reintentar en bucle (el gate es de sesión/invitado, no transitorio).
5. **RF-39 sin cambios de código** — descartado: tocar Thangs/MakerOnline para "mejorar" mensajes (ya emiten `AuthRequiredError`/`PlatformError` honestos; cualquier retoque solo añade riesgo de regresión).
6. **Cola de descargas intacta**: la resolución de enlaces ocurre dentro de `download()` — descartado: resolver antes de encolar para nombrar el archivo con la extensión real (mejora futura; requeriría cambiar `build_download_worker` y `download_filename` fuera del alcance de C3). Consecuencia aceptada: si el enlace resuelto no coincide con la extensión del nombre final (p. ej. MMF `.zip` con nombre `.stl`), el pre-check RF-36 falla de forma honesta en vez de fallar después como "malla corrupta".

### 6. Estrategia de tests (tests primero)
- **RF-35 MMF**: MockTransport que reproduce la cadena `302 Location` → `206` bytes; aserciones: petición a `/download/{obj_id}` (no al id del print), `follow=False`, extensión del `Location` validada (RF-36), archivo escrito. Negativos: `Location` sin extensión permitida → `DownloadError` ES; sin `Location` → `DownloadError` ES.
- **RF-35 MakerWorld**: mock 200 `{url, name}` → descarga del `url` resuelto (helper); mock 403 `{"code":1,...}` → `DownloadError` ES (RF-36). **Requiere sondeo previo real (ver §7)** para confirmar el shape del 200.
- **RF-36**: tests de guardia en los tres adaptadores (extensión no permitida / enlace no resoluble → mensaje en español, sin excepción cruda).
- **RF-37**: Thingiverse con `Credentials.token` → cabecera `Bearer` presente; sin token → capacidad `allows_guest=False` → RF-5 auto-omite sin petición (sin 401 desperdiciado).
- **RF-38**: flujo `set_credentials_if_valid`/`test_connection` con mock 401 → no guarda; con mock 200 → guarda. Nota: no definir un test llamado `test_connection` (pytest lo colectaría como test); usar `vault.test_connection` por atributo o `VaultSession.set_credentials_if_valid`.
- **RF-39**: Thangs 401 → `AuthRequiredError`; MakerOnline `code:11111` → `PlatformError` (regresión de mensajes honestos).
- **Regresión**: suite T23 Printables intacta tras extraer `download_resolving`; `tests/test_rf_coverage.py` ampliado a RF-1…RF-39 con entradas RF-35…RF-39; `GUEST_ADAPTERS`/`AUTH_ADAPTERS` reordenados.
- **Comandos**: `.venv/bin/pytest -q` y `.venv/bin/ruff check` en verde antes de dar por cerrada cada tarea.

### 7. Sondeo obligatorio previo (fase de tareas)
- **Re-sondear MakerWorld en vivo antes de escribir el test del 200**: repetir `GET /api/v1/design-service/design/{id}/model?type=download` con headers `X-BBL-*` desde `/tmp/opencode/probe_c3_makerworld_*.py` (solo lectura, `Range: bytes=0-63`). Si sigue en 403 para invitados, confirmar el shape `{url, name}` desde el JS o con sesión autenticada; si no es posible verificarlo, marcar `[NECESITA ACLARACIÓN: shape del 200 de MakerWorld]` y diseñar el mock en función de la especificación declarada, dejándolo explícito en tasks.
- Re-sondear MMF con al menos un objeto nuevo para confirmar que la cadena `302` → CDN sigue vigente (enlaces firmados con caducidad).
- Sondeo Thingiverse `401 NO_TOKEN_PROVIDED` y `Bearer` con token real (si el usuario aporta credenciales de prueba) antes de cerrar RF-37/38.

**Resultado del re-sondeo T24 (2026-11-17, `/tmp/opencode/probe_c3_t24.py`, solo lectura):**
- **MMF ✅ vigente con objeto nuevo** (`id=21861`, `obj_id=70889`, «Pointy Vase»): `GET /download/70889` → `302 Location: https://dl4.myminifactory.com/object-assets/…/pointy-vase-by-arwen-grune-1.obj?response-content-disposition=…` → GET del CDN con `Range` → **`206`**, 64 bytes. **Hallazgo real para RF-36**: el `Location` apuntó a un fichero **`.obj`** (formato NO permitido) → la guardia de extensión del `Location` debe rechazarlo con `DownloadError` en español (caso negativo con evidencia en vivo para el test de T27).
- **MakerWorld ❌ gate confirmado**: `GET /api/v1/design-service/design/40146/model?type=download` (designId 40146 desde `__NEXT_DATA__`) con headers `X-BBL-*` → **`403 {"code":1,"error":"Please log in to download models."}`** en `makerworld.com` y `www.makerworld.com`. → `[NECESITA ACLARACIÓN: shape del 200 de MakerWorld]` (no verificable sin sesión); el mock de T28 se diseña según la especificación declarada `{url, name}` (inferida del JS, pendiente de confirmación con credenciales).
- **Thingiverse ✅ sin token**: `GET https://api.thingiverse.com/things/search?q=benchy` → `401 {"error":"Unauthorized access. No authentication was provided.","code":401,"type":"NO_TOKEN_PROVIDED"}`. `Bearer` con token real: pendiente de credenciales de prueba del usuario.

### 8. Riesgos / limitaciones
- **MakerWorld bloquea a invitados (403)**: RF-35 puede quedar parcialmente satisfecha (endpoint medido, comportamiento honesto RF-36) hasta que haya token de plataforma; el límite ≈5/día y el gate de login pueden cambiar sin aviso.
- **Shape del 200 de MakerWorld no verificado en vivo**: el mock puede divergir de la API real; mitigado por el sondeo obligatorio §7.
- **Enlaces firmados de MMF con caducidad**: el `Location` del CDN puede caducar; se resuelve en el momento de la descarga (no se cachea), pero una descarga encolada mucho tiempo puede recibir un 403/410 → tratar como `DownloadError` RF-36 reintenable (RF-20).
- **Extensión final vs. nombre del archivo (MMF `.zip`, MW `.3mf`)**: pre-check RF-36 con mensaje honesto en vez de fallo confuso de malla; mejora futura (nombrar tras resolver) fuera de alcance.
- **Capacidad Thingiverse cambia de invitado a autenticado**: cualquier test/fixture que asumía búsqueda guest en Thingiverse debe moverse a `AUTH_ADAPTERS` (churn en tests, no en código de producción).
- **Dependencia de credenciales para sondeos reales**: sin token Thingiverse / sesión MakerWorld, algunos caminos solo se validan con mocks; se documenta en tasks qué quedó verificado en vivo y qué solo con mock.

---

## Cambio C4 — paginación alcanzable y miniaturas en producción (RF-40…RF-42)

Sección añadida al plan para el cambio C4 **aprobado** en spec (2026-12-03). No reescribe M0–M11 ni las secciones C1–C3; se ejecuta como hito adicional posterior a M11. Cero código productivo: solo diseño.

### 1. Alcance / RF
- **RF-40**: mientras la cuadrícula exceda el área visible, el Explorador se desplaza hasta hacer alcanzables los controles de paginación (defecto A medido: `grid_host` 1064×1524 px en ventana 1100×720 → botones en y=1713, fuera de pantalla).
- **RF-41**: tras cada búsqueda, descarga en segundo plano las miniaturas que falten en la caché local y las guarda (defecto B medido: `run()` construye la ventana sin caché y `fetch_thumbnail` no se invoca nunca desde la app → 0/24 miniaturas).
- **RF-42**: fallo de descarga o contenido no-imagen → marcador de posición en esa tarjeta; el resto de la vista sigue operativo (RF-32; miniaturas decorativas).
- **Fuera de alcance** (spec C4): precarga de páginas no visitadas, descarga de miniaturas al arranque sin búsqueda, render 3D, cambios en el diseño de tarjetas más allá del scroll, nuevas dependencias.

### 2. Estructura de módulos a tocar (solo diseño)
- `src/stlhub/ui/views/explorer.py` → **RF-40**: envolver la cuadrícula **y** la fila de paginación en un `QScrollArea` (barra de búsqueda y etiqueta de estado quedan fijas arriba). **RF-41/RF-42**: método nuevo `set_thumbnail_for(model_id: str, path: Path) -> None` (pinta la miniatura si la tarjeta con ese `id` está en la página actual; no-op si no). API pública intacta: `cards()`, `grid_layout()`, `set_page()`, `set_status()`, botones y señales siguen igual → tests T17 no se tocan.
- `src/stlhub/ui/app.py` → **RF-41/RF-42**: `run()` crea la caché de producción y la pasa a `build_window`; `MainWindow` guarda `self._cache`, programa `self._thumbnails_worker(page, generation)` con `Bridge.schedule` tras `set_page`, y gestiona deduplicación + guardia de generación; cliente `httpx` de miniaturas inyectable (tests) y cerrado al cerrar la ventana.
- `src/stlhub/core/thumbnails.py` → **sin cambios**: `fetch_thumbnail(cache, url, client)` ya cumple (caché primero, HTTP error → `None`, `put` con LRU). El núcleo sigue sin Qt (constitución nº 3).
- `src/stlhub/ui/bridge.py` → **sin cambios**: se reutiliza `Bridge.schedule` (RF-28).
- `tests/test_explorer_view.py` → tests nuevos **RF-40** (scroll offscreen).
- `tests/test_thumbnail_wiring.py` (**fichero nuevo**) → tests **RF-41/RF-42** (cableado de producción con `httpx.MockTransport`).
- `tests/test_rf_coverage.py` → rango RF-1…RF-42 + entradas RF-40/41/42 (nota ya en el registro de cambios de la spec).
- `tests/test_ui_wiring.py` → **sin cambios de comportamiento**: `make_window` construye `MainWindow(cache=None)` → el worker de miniaturas se auto-desactiva (guardia `cache is None`) → ninguna red inesperada en los tests existentes.

### 3. Modelo de datos
- **Sin campos nuevos** en `Model3D`, `Page`, `Credentials` ni `DownloadTask` (RF-8/RF-9 intactos). La miniatura ya viaja en `Model3D.thumbnail: str | None`.
- Estado interno nuevo (no es contrato persistente): en `MainWindow` — `_cache: ThumbnailCache | None`, `_thumb_client: httpx.AsyncClient | None`, `_inflight_thumbnails: dict[str, asyncio.Future[Path | None]]` (dedupe por URL), `_search_generation: int` (guardia de página). En `ExplorerView` — el `QScrollArea` interno.

### 4. Algoritmo / lógica clave

**RF-40 — scroll que alcanza la paginación**
1. `ExplorerView.__init__`: `QScrollArea` con `widgetResizable=True`; su widget interno alberga `QVBoxLayout` con el `QGridLayout` (`grid_host`) **y** la fila de paginación (◀ / etiqueta / ▶).
2. `search_row` y `status_label` quedan **fuera** del scroll (siempre visibles).
3. `set_page()` no cambia de lógica: limpia/rellena `self._grid` (que ahora vive dentro del área de desplazamiento).
4. Con 24 tarjetas (~1500 px) en ventana de 720 px → `verticalScrollBar().maximum() > 0`; al llevar el scroll al máximo, los botones de paginación quedan dentro del `viewport` → alcanzables (RF-40).
5. Al cambiar de página **se conserva la posición del scroll** (no se resetea a 0) → quien ya está junto a la paginación no tiene que bajar de nuevo (evita recaer en el defecto).

**RF-41 — worker de miniaturas (tras `set_page`, en el bucle qasync)**
```
_search_worker(...):
    ... pintar página y resumen (como hoy) ...
    self._search_generation += 1
    generation = self._search_generation
    if self._cache is not None:
        self._bridge.schedule(self._thumbnails_worker(result, generation))   # YA devuelve (RF-28)

_thumbnails_worker(page, generation):
    for model in page.items:
        if not model.thumbnail: continue                      # RF-41: sin URL → marcador (ya pintado)
        if generation != self._search_generation: return      # página nueva: no se pinta nada
        if url in self._inflight_thumbnails:                  # dedupe: misma URL en vuelo
            await self._inflight_thumbnails[url]              # se espera la descarga ajena
            path = cache.get(url)                             # ya quedó en caché
        else:
            fut = ensure_future(fetch_thumbnail(cache, url, self._thumb_client))
            self._inflight_thumbnails[url] = fut
            try:    path = await fut
            except Exception: path = None                     # RF-32: nunca rompe la vista
            finally: self._inflight_thumbnails.pop(url, None)
        if path is not None and generation == self._search_generation:
            self.explorer_view.set_thumbnail_for(model.id, path)   # resuelve por id en la lista ACTUAL
```
- **Nunca se guardan referencias a tarjetas entre `await`**: `set_page()` llama `deleteLater()` a las viejas; el worker solo resuelve por `model.id` contra `explorer_view.cards()` **después** del `await` y con la generación vigente → cero riesgo de pintar sobre un widget borrado.
- **RF-42**: `path is None` (404, timeout, red caída, `fetch_thumbnail` ya devuelve `None`) → no se pinta y la tarjeta conserva el marcador «Sin miniatura»; las capturas del `try` cubren también fallos de disco (`OSError` en `cache.put`).
- **No bloquear (RF-28)**: todo vive en corutinas programadas por el `Bridge`; la UI solo pinta al volver del `await`.

**RF-42 — contenido que no es imagen**
- `ModelCard.set_thumbnail` ya comprueba `pixmap.isNull()` → bytes no-imágenes (HTML de error con 200) → marcador, sin excepción. Sin validación nueva en `core/`.

### 5. Contrato de interfaz (UI)
- `ExplorerView`: misma API pública + `set_thumbnail_for(model_id: str, path: Path) -> None`; atributo interno del área de desplazamiento accesible para tests (`scroll_area`).
- `MainWindow.__init__(cache=None, *, adapter_classes=None, vault=None, thumbnail_client: httpx.AsyncClient | None = None)` → kw-only aditivo y retrocompatible (los tests existentes no lo pasan).
- `build_window(...)` gana el mismo kw-only opcional y lo reenvía.
- `run()` → compone producción vía helper testeable `build_production_window()` = `build_window(cache=ThumbnailCache.default(), thumbnail_client=None)`.
- `core/thumbnails.py`: contrato `fetch_thumbnail` **sin cambios**.

### 6. Decisiones (con alternativa descartada)
1. **`QScrollArea` envolviendo cuadrícula + fila de paginación** (búsqueda y estado fijos arriba) — descartado: (a) *paginación anclada fija* bajo un scroll solo de la cuadrícula, porque el usuario pidió literalmente «deslizarse hasta donde están los botones» y RF-40 se redactó como «desplazar… hasta alcanzar los controles», y porque mantiene la paginación en el flujo vertical junto a la cuadrícula que controla; (b) *scroll de la ventana completa* (QMainWindow/QStackedWidget), porque la barra de búsqueda y el resumen se perderían al hacer scroll y afectaría a las 3 vistas (RF-30). (constitución nº 3, RF-40, RF-12)
2. **Worker de miniaturas en `MainWindow._search_worker` tras `set_page`** — descartado: (a) *dentro de `ExplorerView`*, porque la vista es capa fina sin red (su propio docstring: `_thumbnail_for` «nunca descarga aquí») y el estado de dedupe/generación no pertenece a la presentación; (b) *puente dedicado nuevo*, porque `Bridge` ya programa corutinas en el bucle qasync y un segundo puente duplica superficie sin beneficio (RF-28). (constitución nº 3)
3. **`ThumbnailCache.default()` creada en `run()` (raíz de composición) y pasada a `build_window(cache=...)`** — descartado: *autocrearla en `MainWindow.__init__` cuando `cache is None`*, porque introduce un efecto oculto de disco (`platformdirs`) en cada ventana de test y rompe la inyección explícita ya diseñada (`build_window(cache=None)`). Para que el cableado sea testeable, la composición de `run()` se extrae a `build_production_window()` (`run()` sigue siendo demo manual: bloquea en `run_forever`, decisión T16). (RF-41, RF-13)
4. **Dedupe por URL con futuro compartido (`_inflight_thumbnails`) + guardia de generación** — descartado: (a) *sin dedupe, solo caché*, porque paginar rápido puede lanzar dos GET de la misma miniatura antes de que la primera pueble la caché (la spec pide descargar solo «las que falten»); (b) *cancelar las tareas anteriores al paginar*, porque cancelar peticiones en vuelo complica `CancelledError`, ahorra poco (imágenes pequeñas) y perdería la caché que la tarea vieja estaba a punto de poblar. La generación bloquea el pintado obsoleto; la caché poblada por la tarea vieja sigue siendo un beneficio. (RF-41)
5. **Cliente `httpx.AsyncClient` único por ventana, kw-only inyectable** — descartado: (a) *cliente nuevo por worker* (recrear por búsqueda: sin pooling, más churn; y cerrarlo mal genera `ResourceWarning`), (b) *sin inyección (red real en tests)*, porque la suite entera usa `httpx.MockTransport` y los tests no deben salir a la red. Timeout corto (**5 s**) por miniatura: es decorativa; una CDN colgada no debe retener tareas (RF-42). Cierre en `closeEvent`. (RF-28, RF-42)
6. **Sin cambios en `core/thumbnails.py`** — descartado: *añadir un lote `fetch_thumbnails(cache, urls, client)` en core*, porque la lógica (caché, errores → `None`) ya vive en `fetch_thumbnail`; el bucle es orquestación de UI y meterlo en core solo añade semántica de cancelación sin requisito. (constitución nº 3)
7. **Validación de imagen solo en la vista (`QPixmap.isNull`, ya existente)** — descartado: *validar magic-bytes en core*, porque excluiría bytes no-imágenes de la caché sin dependencia nueva de imágenes (no se añaden deps) y el RF-42 ya queda garantizado por el chequeo de `QPixmap`; los bytes basura solo ocupan LRU espacio hasta ser evictados. (RF-42, RF-13)

### 7. Estrategia de tests (tests primero)

**Nuevos — RF-40 (rojo hoy: no existe `QScrollArea`)**
- `test_explorer_view.py::test_pagination_is_reachable_by_scrolling_in_1100x720` — vista/redimensionada a 1100×720, `set_page` con 24 tarjetas (la evidencia en vivo): existe `QScrollArea`, `verticalScrollBar().maximum() > 0`, y tras `setValue(max)` + `processEvents`, `previous_button.mapTo(scroll.viewport(), …)` cae dentro del `viewport` (hoy: botón fuera → rojo).
- `test_explorer_view.py::test_search_bar_stays_outside_the_scroll_area` — `search_field`/`status_label` no son descendientes del scroll (barra siempre visible).
- API intacta: los 13 tests T17 de `test_explorer_view.py` siguen en verde sin tocarlos (usan `cards()`, `grid_layout()`, botones, señales).

**Nuevos — RF-41 (rojo hoy: `fetch_thumbnail` nunca se llama desde la app)** — fichero `tests/test_thumbnail_wiring.py`, reutilizando los patrones de `test_ui_wiring.py` (`fresh_loop`, `finish`, `search_in`) y `from test_thumbnails import png_bytes`:
- `test_search_populates_the_thumbnail_cache_and_shows_images` — `MainWindow(cache=ThumbnailCache(tmp), thumbnail_client=MockTransport(PNG))` + `OkAdapter` con `thumbnail` URL → tras la búsqueda: `cache.get(url)` existe **y** `card.has_thumbnail()` (hoy: 0/24 → rojo).
- `test_search_paints_grid_before_thumbnails_finish` — transporte de miniaturas retenido con un `asyncio.Event`: la cuadrícula y el resumen ya están pintados mientras la miniatura sigue en vuelo → **RF-28 sin bloqueo** (patrón del test de «la UI sigue latiendo» de T16).
- `test_production_window_is_built_with_a_real_cache` — `build_production_window()` con `ThumbnailCache.default` monkeypateado a `tmp_path` → `window.explorer_view._cache is not None` (ancla el defecto B1 de `run()`).
- `test_window_without_cache_skips_thumbnail_downloads` — `MainWindow(cache=None)` (los tests T22 existentes) → ninguna petición de miniatura (regresión: cero red inesperada).

**Nuevos — RF-42 (rojo hoy: sin cableado no hay nada que degradar)** — mismos helpers, transporte que falla:
- `test_thumbnail_http_error_keeps_placeholder_and_view_intact` — 500/timeout en la URL → tarjeta con «Sin miniatura», las N tarjetas y el resumen siguen ahí, `bridge.failed` NO emitido, sin excepción.
- `test_thumbnail_non_image_body_shows_placeholder` — 200 con bytes HTML → `pixmap.isNull()` → marcador, vista intacta.
- `test_mixed_results_paint_ok_cards_and_keep_failed_placeholders` — URL A pinta, URL B falla → coexisten en la misma página.

**Nuevos — dedupe/generación**
- `test_same_url_requested_twice_downloads_once` — paginar ida y vuelta con transporte contando peticiones → **1 GET** para esa URL (caché o futuro compartido).
- `test_stale_worker_does_not_paint_on_a_newer_page` — worker viejo que termina tras un `set_page` posterior → no pinta sobre las tarjetas nuevas (guardia de generación), sin crash (`deleteLater`).

**Ampliación de cobertura**
- `tests/test_rf_coverage.py`: renombrar `test_spec_declares_exactly_rf_1_through_rf_39` → `…_rf_42` con `range(1, 43)`; entradas nuevas `RF-40` (scroll tests), `RF-41` (wiring tests), `RF-42` (degradación tests) más `demos: ["demo C4 …"]`. Ojo: los node ids deben existir realmente (`test_every_mapped_test_exists_in_the_suite`) → se amplía el rango **junto con** los tests nuevos (patrón C3/T34), nunca antes.
- **Intactos (regresión)**: `test_thumbnails.py` (11), `test_explorer_view.py` (13), `test_ui_wiring.py`, `test_ui_bridge_app.py`, `test_vault_and_navigation.py`, `test_download_wiring.py`, `test_rf_coverage.py` (los guardias C3 siguen en verde).

**Demo C4 (constitución nº 4)** — `/tmp/opencode/demo_c4.py` offscreen o en vivo: ventana 1100×720, búsqueda real «vase» → (1) scroll hasta abajo → botones ◀/▶ dentro del viewport, clic en «Siguiente ▶» cambia de página; (2) miniaturas visibles en las tarjetas (o marcador si el CDN bloquea), captura como evidencia. Opcional: reconstruir el binario (`build/build_linux.sh`) para repetir el hallazgo original en el ejecutable.

**Comandos obligatorios**: `.venv/bin/pytest -q` (con `PYTEST_EXIT=0`) y `.venv/bin/ruff check` en verde al cerrar cada tarea (AGENTS.md).

### 8. Riesgos / limitaciones
- **CDN con anti-hotlink o bloqueo** → marcador en producción (RF-42 por diseño); la demo puede mostrar marcadores sin que sea fallo. Mitigación: se distingue «caché poblada» (RF-41 cumplido) de «pintado» (depende del CDN).
- **Tests de geometría sensibles a fuente/DPI**: el overflow se fuerza con 24 tarjetas + resize 1100×720 y se afirma `scrollbar.maximum() > 0` antes de comprobar la posición (evita falsos rojos en fuentes distintas).
- **Widgets borrados (`deleteLater`)**: el worker jamás retiene tarjetas entre `await`; resolución por `model.id` + guardia de generación (mitiga crash use-after-free).
- **Cliente sin cerrar**: cierre en `closeEvent` de `MainWindow` y en los tests que inyectan su cliente (`ResourceWarning` como señal).
- **`run()` no es testeable** (bloquea en `run_forever`, decisión T16): su cableado se cubre con `build_production_window()` + la demo C4 manual.
- **Sin dependencias nuevas**: solo `PySide6` (`QScrollArea`, ya instalado) y `httpx` (`MockTransport`, ya instalado). Sin cambios en `requirements.txt`.

---

## Cambio C5 — enlace a la página del diseño bajo cada tarjeta (RF-43…RF-46)

Sección añadida al plan para el cambio C5 **aprobado** en spec (2026-12-05). No reescribe M0–M11 ni las secciones C1–C4; se ejecuta como hito adicional posterior a M12 (C4 cerrado: 44/44 tareas, suite **437 passed / PYTEST_EXIT=0**, `ruff` limpio). Cero código productivo: solo diseño. Estado de cobertura heredado: `tests/test_rf_coverage.py` ya declara **RF-1…46** (rango ampliado en T43) y las entradas **RF-43…RF-46** hoy tienen `tests: []` + `demos: ["[PENDIENTE C5] …"]` → este hito debe sustituirlas por node ids reales (patrón C3/T34 y C4/T42).

### 1. Alcance / RF
- **RF-43**: `page_url` (URL de la página pública del diseño) en cada resultado normalizado; vacía si la plataforma no la conoce. (Toca la enmienda **RF-8**.)
- **RF-44**: icono de enlace bajo el contenido de la tarjeta **solo** cuando `page_url` no está vacía (sin URL → sin control, nunca enlace roto).
- **RF-45**: al activar el icono, abrir `page_url` en el navegador del sistema por defecto.
- **RF-46**: si el navegador no abre la URL (falso o excepción) → mensaje en español en la barra de estado; vista y tarjeta intactas (RF-32).
- **RF tocados de rebote**: **RF-8** (enmienda: `page_url` en la lista de campos — única modificación de un RF aprobado), **RF-12 intacto** (el icono es un control nuevo que RF-12 no enumera; su frase «miniatura, título, autor, plataforma y botón de descarga» no se reescribe — regla 1 frase = 1 RF), **RF-30/RF-32** (el error vive en la barra de estado de `MainWindow`, igual que RF-5/RF-7), **RF-28** (la apertura no hace red de la app ni bloquea el hilo de Qt), **RF-34** (sin navegador embebido), **RF-35** (la descarga de Printables sigue resolviéndose desde `download_url`/`model.id`, sin cambios).
- **Fuera de alcance** (spec C5): re-scrapear páginas para obtener la URL, navegador embebido, forzar icono con URL no verificada, modificar «Descargar»/cola/resolución de ficheros. Sin dependencias nuevas (`PySide6` y `httpx` ya en `requirements.txt`).

### 2. Estructura de módulos a tocar (solo diseño)
- `src/stlhub/core/models.py` → **RF-43**: campo nuevo `page_url: str | None = None` en `Model3D` (enmienda RF-8). **Núcleo sin Qt**: solo Pydantic (constitución nº 3).
- `src/stlhub/core/adapters/*.py` (8 adaptadores) → **RF-43**: `parse_item` rellena `page_url`. La derivación es **construcción de cadenas dentro de `core/`** → el núcleo sigue sin Qt (constitución nº 3): ni `models.py` ni los adaptadores importan PySide6.

  **Sondeo en vivo `2026-12-05`, `/tmp/opencode/probe_c5_urls.py`** (usa los mismos adaptadores reales con `_send`/`parse_search`, sin credenciales — fuente de la tabla):

  | Adaptador | Fuente de `page_url` | Estado (medido 2026-12-05) |
  |---|---|---|
  | `printables.py` | misma URL que `download_url` (`https://www.printables.com/model/{id}-{slug}`) | ✅ **verificado**: HTTP 200, 10000 resultados; payload `id`+`slug` (p. ej. `131488`/`spiral-vase-rose`); la URL ya se construye hoy |
  | `mymimifactory.py` | `raw["url"] or raw["absolute_url"]` (el payload **la trae**) | ✅ **medido**: HTTP 200, 556 resultados; `url`/`absolute_url` = `https://www.myminifactory.com/prints/…-16889` (también `makerUrl`, `user_url`); hoy la descarta (`mymimifactory.py:61` solo usa `obj_id`) |
  | `makerworld.py` | derivable de `id`+`slug` (p. ej. `1665014`/`shizu-japandi-vase`) | ⚠️ **derivable pero patrón NO confirmado**: HTTP 200, 4105 resultados, el payload **no** trae la URL pública completa → o se verifica en vivo con un diseño conocido o se deja `None` (no inventar) |
  | `thingiverse.py` | payload con token o patrón `thing:{id}` | ⛔ 401 `NO_TOKEN_PROVIDED` sin token → **sondeo diferido** a cuando el usuario añada el token a la Bóveda; hoy `None` |
  | `thangs.py` | patrón derivado de `id` (requiere auth/turnstile) | ⛔ 401 → diferido con credenciales; hoy `None` |
  | `cults3d.py` | patrón derivado (requiere API key) | ⛔ 403 → sin credenciales; hoy `None` (posiblemente «control oculto» permanente, coherente con RF-5) |
  | `crealitycloud.py` | patrón derivado (requiere cuenta) | ⛔ 403 → sin credenciales; hoy `None` |
  | `makeronline.py` | **no aplica** (servidor roto, RF-39 → sin resultados) | ⚠️ 200 con «error interno del servidor» → `None` |

  **Consecuencia**: RF-43 es viable **sin scraping** para las 3 plataformas que hoy devuelven resultados (MMF, Printables, MakerWorld-verificando); las otras 5 quedan en `page_url=None` → RF-44 oculta el icono **sin bloquear el C5** (honestidad tipo RF-39/RF-5).
- `src/stlhub/ui/views/explorer.py` → **RF-44/RF-45**: `ModelCard` gana `page_button: QPushButton | None` (creado debajo de `download_button` solo si `model.page_url`) y la señal `page_open_requested = Signal(str)`; `ExplorerView` re-emite (mismo encadenamiento que `download_requested`).
- `src/stlhub/ui/app.py` → **RF-45/RF-46**: `MainWindow` gana el handler `_on_page_open_requested(url)` y llama a `QDesktopServices.openUrl(QUrl(url))` vía un opener **inyectable**; `False` o excepción → `statusBar().showMessage(...)` en español. Sin tocar el bucle qasync → RF-28.
- Tests: `tests/test_models.py`, `tests/test_guest_adapters.py`, `tests/test_auth_adapters.py`, `tests/test_explorer_view.py`, fichero nuevo `tests/test_page_open_wiring.py`, `tests/test_rf_coverage.py` (sustituir marcadores + guardia C5).

### 3. Modelo de datos
- `Model3D` (enmienda RF-8):
  ```python
  class Model3D(BaseModel):
      ...
      download_url: str = Field(min_length=1)
      page_url: str | None = None      # RF-43: vacía si la plataforma no la conoce
      license: str | None = None
      ...
  ```
  - **Opcional con `default None`** → aditivo y retrocompatible: los ~15 constructores `Model3D(...)` de tests y las fixtures siguen construyéndose **sin tocarse**; `m.page_url` pasa a existir siempre.
  - Serialización: `model_dump()` incluirá `page_url` (a menudo `None`) → grep verificado: **ningún test compara dumps ni JSON golden** de `Model3D` (solo construcción con kwargs, p. ej. `Model3D(**payload)` en `test_merge_pagination.py` → payload sin la clave → default `None` OK).
  - Sin cambios en `Page`, `Credentials`, `DownloadTask`; `Model3D` no se persiste a disco.
  - Ejemplo (RF-43, Printables): `"page_url": "https://www.printables.com/model/3161-3d-benchy"` conviviendo con `"download_url": "https://www.printables.com/model/3161-3d-benchy"` **en Printables** (misma cadena por diseño; ver decisión 2) y con `"download_url": "https://www.myminifactory.com/download/417712"` + `"page_url": "https://www.myminifactory.com/object/3d-print-spiral-vase-872041"` en MMF.

### 4. Algoritmo / lógica clave

**RF-43 — obtención de `page_url` (jerarquía estricta, sin inventar URLs; base: sondeo `2026-12-05`, `/tmp/opencode/probe_c5_urls.py`)**
1. Si el payload de búsqueda ya trae la URL de página → usarla: **MMF** `raw.get("url") or raw.get("absolute_url")` (medido 2026-12-05; la trae y hoy se descarta).
2. Si la plataforma ya tiene un patrón verificado en vivo → derivarlo en `parse_item` (solo concatenación de campos medidos): **Printables** usa la URL que ya construye hoy (`id`+`slug`, verificada con 200).
3. Si es derivable pero el patrón aún no está confirmado (**MakerWorld**: `id`+`slug` medidos, URL pública completa **no** medida) → verificación en vivo con un diseño conocido antes de escribir el patrón; confirmada → en el adaptador.
4. Si no es accesible hoy (**Thingiverse** 401 sin token, **Thangs** 401, **Cults3D** 403, **Creality** 403, **MakerOnline** servidor roto) → **`page_url = None`** → RF-44 oculta el control; sondeo diferido (§6 decisión 3) y no bloquea el C5.

**RF-44 — visibilidad en la tarjeta**
```
ModelCard.__init__(model):
    ...miniatura/título/autor/plataforma...
    self.download_button = QPushButton("Descargar")
    layout.addWidget(self.download_button)
    self.page_button = None
    if model.page_url:                       # vacía/None → jamás se crea
        self.page_button = QPushButton("🔗 Abrir página")
        self.page_button.setToolTip(model.page_url)
        self.page_button.setAccessibleName("Abrir la página del diseño en el navegador")
        self.page_button.clicked.connect(lambda: self.page_open_requested.emit(self.model.page_url))
        layout.addWidget(self.page_button)   # DEBAJO de «Descargar»
```
- Orden verificable en tests con `layout().indexOf(...)` (índice del icono > índice de `download_button`).

**RF-45 — apertura (cadena de señales, patrón `download_requested`)**
```
ModelCard.page_open_requested(str)  →  ExplorerView.page_open_requested(str)  →  MainWindow._on_page_open_requested(url)
                                                                                     → self._open_url(url)   # inyectable
```
- `MainWindow.__init__(..., *, open_url: Callable[[str], bool] | None = None)`; default = envoltorio de `QDesktopServices.openUrl(QUrl(url))` (hilo de Qt, llamada local al SO: **sin red de la app y sin await** → RF-28 intacto; el navegador externo hace su propia red, RF-34).

**RF-46 — degradación honesta**
- El handler envuelve la apertura en `try/except Exception`; `False` **o** excepción → `statusBar().showMessage("No se pudo abrir la página en el navegador.", 8000)` (mismo canal y duración que RF-5/RF-7/RF-32).
- Nunca se propaga: `bridge.failed` no se emite por este camino, la cuadrícula y la paginación siguen operativas; el mensaje no menciona la URL cruda en claro si es sospechosa (se muestra el motivo genérico en español).

### 5. Contrato de interfaz (UI)
- `ModelCard`: atributo `page_button: QPushButton | None` (None = sin URL, RF-44) + señal `page_open_requested = Signal(str)`. `download_requested` y el resto intactos.
- `ExplorerView`: nueva señal `page_open_requested = Signal(str)` (reenvío); API pública existente (`cards()`, `set_page()`, `set_status()`, botones, `set_thumbnail_for`) **sin cambios** → tests T17/T37–T42 intactos.
- `MainWindow.__init__(..., *, open_url: Callable[[str], bool] | None = None)` y `build_window(..., open_url=...)`: kw-only **aditivo y retrocompatible** (mismo patrón que el `thumbnail_client` de C4); los tests existentes no lo pasan → usan el default, que solo se invocaría en la demo.
- `core/models.py` + adaptadores: sin Qt, sin nuevas dependencias.

### 6. Decisiones (con alternativa descartada)
1. **Campo nuevo `page_url: str | None = None` en `Model3D`** (enmienda RF-8) — descartado: (a) *derivar la URL en la UI* (meter 8 patrones de plataforma en la capa de presentación rompe la separación núcleo/UI de la constitución nº 3, y la vista quedaría acoplada a cada repositorio); (b) *reutilizar `download_url`* (en 7 de 8 apunta al fichero o a un endpoint API: el icono abriría un `.stl` o JSON — y en Printables «funcionaría» solo porque `download_url` ES la página, un caso especial no generalizable que mezclaría RF-35 con RF-45). (RF-43, RF-8, constitución nº 3)
2. **Printables: convivencia de `download_url` y `page_url` con el mismo valor** — `page_url` recibe la misma cadena que hoy lleva `download_url`; la descarga (RF-35/T23) sigue resolviendo desde `model.id` con `getDownloadLink`, **intacta** — descartado: (a) *cambiar `download_url` de Printables al fichero directo* (rompe el flujo T23/RF-35 y sus tests); (b) *no dar `page_url` a Printables* (sería el único caso con el icono oculto pudiendo mostrarlo, contradictorio con RF-44). (RF-35, RF-44)
3. **URL de página donde el payload no la trae: sondeo en vivo con evidencia medida; sin ella, `None`** (duda abierta de spec `[NECESITA ACLARACIÓN: patrones de URL de página por sondear en vivo]`), patrón C3/T24: scripts **solo en `/tmp/opencode/probe_c5_*.py`**, solo lectura (`HEAD`/`GET` con `Range: bytes=0-63`), **sin inventar URLs**. **Primer sondeo YA EJECUTADO — 2026-12-05, `/tmp/opencode/probe_c5_urls.py`** (adaptadores reales con `_send`/`parse_search`, sin credenciales): MMF **200/556** con `url`+`absolute_url` en el payload; Printables **200/10000** con `id`+`slug` (la URL ya se construye); MakerWorld **200/4105** con `id`+`slug` pero **sin** URL pública completa; Thingiverse **401 `NO_TOKEN_PROVIDED`**, Thangs **401**, Cults3D **403**, Creality **403**, MakerOnline **200 con error interno**. — descartado: (a) *derivar de `id`/slug sin verificar* (URL inventada = enlace roto, que RF-44 prohíbe expresamente); (b) *scraping de la página del modelo para la URL canónica* (fuera de alcance de la spec C5); (c) *exponer el icono siempre* (mentiría en plataformas sin URL); (d) *bloquear el C5 a la espera de las 5 plataformas inaccesibles* (RF-44 ya cubre «sin `page_url` → sin icono»: el C5 se cierra con lo medible y el resto queda como sondeo diferido documentado). **Umbral de éxito y plan diferido**:
   - *MyMiniFactory* ✅ **cerrado con el sondeo de 2026-12-05**: `page_url = raw.get("url") or raw.get("absolute_url")` (sin nuevo sondeo; la fixture ya lo cubre).
   - *Printables* ✅ **cerrado**: `page_url` = la misma URL que hoy construye con `id`+`slug` (verificada con 200; `download_url` intacto, decisión 2).
   - *MakerWorld* ⚠️ **verificación de patrón como paso previo**: con un diseño conocido del sondeo (p. ej. `id=1665014`, `slug=shizu-japandi-vase`) comprobar en vivo qué URL pública devuelve 200 con esa ficha; confirmada → patrón en `parse_item`; si no se confirma → `page_url=None` → RF-44 oculta el icono (mejor un icono de menos que un enlace roto).
   - *Thingiverse* ⏳ **sondeo diferido**: repetir con el `token` de desarrollador cuando el usuario lo añada a la Bóveda (C3/T31): revisar si el payload de `/things/search` trae un campo de URL; si no, verificar `https://www.thingiverse.com/thing:{id}` → 200 con la ficha. Hasta entonces `None`.
   - *Thangs (401) / Cults3D (403) / Creality (403)* ⏳ **sondeo diferido con credenciales**; sin ellas quedan `None` → «control oculto» posiblemente permanente, coherente con el auto-omisionismo honesto de RF-5/RF-39. No bloquean el C5.
   - *MakerOnline* **no se sondea** (servidor roto, RF-39 → la plataforma se omite y no hay tarjetas) → `None`.
   - **Regla final**: si una plataforma no da patrón fiable → `page_url = None` y el control queda oculto; `tasks.md` debe listar qué plataformas quedaron con URL verificada y cuáles no (honestidad tipo RF-39).
4. **Icono: `QPushButton` con texto `"🔗 Abrir página"` + `setToolTip` + `setAccessibleName` en español** — descartado: (a) *`QIcon.fromTheme(...)`* (iconos del tema: varían por SO; en Windows/macOS puede no existir y dejar un botón vacío, inconsistente con RF-29); (b) *`QIcon` con asset propio* o *imagen embebida* (recurso nuevo que habría que empaquetar en el build Nuitka e inventar un asset binario — por un icono decorativo). Sin dependencias ni recursos nuevos; emoji Unicode se renderiza en los 3 SO. Texto corto para que no se recorte en las tarjetas de 4 columnas; la URL completa va en el tooltip. (RF-44, RF-29, sin dependencias)
5. **Quién abre: `MainWindow`, vía señal encadenada `card → ExplorerView → MainWindow`** — descartado: (a) *abrir dentro de `ModelCard`* (la tarjeta no tiene `statusBar` para RF-46 y el mensaje se duplicaría 24 veces); (b) *abrir en `ExplorerView`* (la vista no tiene barra de estado; RF-30/RF-32 viven en la ventana). Mismo encadenamiento que `download_requested` → consistencia y un solo punto de error. (RF-30, RF-32, RF-45, RF-46)
6. **Apertura con `QDesktopServices.openUrl(QUrl(...))` en el hilo de Qt** — descartado: (a) *`subprocess` + `xdg-open`/`start`* (manual por SO, procesos externos y encaja mal con «red ligera, sin procesos de navegador» de RF-34); (b) *módulo `webbrowser` de stdlib* (fuera del patrón Qt y más frágil de doblar); (c) *navegador embebido WebEngine* (RF-34 lo prohíbe). Devuelve `bool` → base directa de RF-46; la llamada es local (sin red ni `await` → RF-28). (RF-45, RF-46, RF-28, RF-34)
7. **RF-46: mensaje en la barra de estado de la ventana** (`statusBar().showMessage(msg, 8000)`, canal de RF-5/RF-7/RF-32) — descartado: (a) *mensaje en la tarjeta* (inconsistente con el resto de errores de la app, difícil de doblar y 24 mensajes posibles); (b) *`QMessageBox` modal* (bloquea la vista; RF-32 exige degradar sin romper). (RF-32, RF-30)
8. **Opener inyectable kw-only `open_url`** (patrón C4 del `thumbnail_client`) — descartado: *monkeypatch global de `QDesktopServices`* (efecto sobre todo el proceso de pytest y frágil ante orden de imports). Con inyección, la suite **nunca** invoca navegador ni red real: el default solo se usa en la demo. (RF-45, RF-46, RF-28)

### 7. Estrategia de tests (tests primero)

**Orden de ejecución previsto** (datos → verificación → UI → sondeo diferido):
1. **Datos con evidencia ya medida**: `core/models.py` (`page_url`) → MMF (`url or absolute_url`) → Printables (convivencia con `download_url`) — RF-43 con tests en rojo primero.
2. **Verificación de patrón MakerWorld** en vivo (diseño `1665014`) → si confirma, patrón + test; si no, `None` + RF-44 oculto.
3. **UI** (`ModelCard` + señal + `MainWindow` con opener inyectable) — RF-44/45/46.
4. **Sondeo diferido** (Thingiverse con token, Thangs/Cults3D/Creality con credenciales) como tarea **opcional/limitación anotada**: no bloquea el cierre del C5 (RF-44 cubre «sin `page_url` → sin icono»).
5. **Cobertura y validación**: sustituir marcadores `[PENDIENTE C5]`, guardia nueva, suelo ≥437.

**Nuevos — RF-43 (rojo hoy: `Model3D` no tiene `page_url` → `AttributeError`)**
- `tests/test_models.py`: `Model3D(**VALID_MODEL)` sin la clave → `page_url is None`; con `page_url="https://…"` → se conserva y sale en `model_dump()` (ancla la enmienda RF-8).
- `tests/test_guest_adapters.py`: Printables → `page_url == download_url == "https://www.printables.com/model/3161-3d-benchy"` (misma cadena, decisión 2); MyMiniFactory → `page_url` == la URL de página medida (fixture con `url` **y** `absolute_url` para cubrir la prioridad `raw.get("url") or raw.get("absolute_url")`) **y** `download_url` sigue siendo `/download/417712` (regresión RF-35/T26: los dos campos no se confunden). Todos los `GUEST_ADAPTERS`: atributo presente (parametrizado).
- `tests/test_auth_adapters.py`: MakerWorld → **el patrón verificado en vivo** si la verificación de §6.3 dio 200, o `None` si no se confirmó (la suite es determinista con mocks; lo que no está verificado en vivo no se afirma); Thingiverse/Thangs/Cults3D/Creality → `None` (hoy sin acceso, medido 2026-12-05). Todos los `AUTH_ADAPTERS` con el atributo presente.

**Nuevos — RF-44 (rojo hoy: `ModelCard` sin `page_button`)** — `tests/test_explorer_view.py`:
- `test_card_with_page_url_shows_link_button_below_download` — tarjeta con `page_url` → `card.page_button is not None`, **visible**, y en el layout **después** de `download_button` (`layout().indexOf(...) >`).
- `test_card_without_page_url_has_no_link_button` — `page_url=None` → `card.page_button is None` (nunca control vacío ni enlace roto).

**Nuevos — RF-45/RF-46** — fichero `tests/test_page_open_wiring.py` (patrones de `test_ui_wiring.py`/`test_thumbnail_wiring.py`):
- `test_clicking_the_card_link_emits_page_open_requested_with_the_url` — clic en `page_button` → señal con **exactamente** `model.page_url` (no `download_url`); el clic de «Descargar» sigue emitiendo `download_requested` (regresión).
- `test_window_opens_the_page_url_with_the_injected_opener` — `MainWindow(..., open_url=fake)` → tras buscar y clic: `fake` recibió `page_url` y devolvió `True` → **sin** mensaje de error en la barra de estado.
- `test_open_failure_shows_spanish_message_and_keeps_the_view_intact` — `open_url=lambda _: False` → la barra de estado contiene el mensaje en español (RF-46), la cuadrícula con sus tarjetas y la paginación siguen operativas, `bridge.failed` **no** emitido, sin excepción.
- `test_open_failure_raising_is_also_caught` — opener que lanza excepción → mismo resultado (try/except de RF-46).
- **Guardia de capa**: ningún test de la suite invoca el opener real (el default solo se usa en la demo; verificado porque todos los tests de `test_page_open_wiring.py` inyectan `open_url`).

**Cobertura — `tests/test_rf_coverage.py`**
- Sustituir las 4 entradas `RF-43…RF-46` (`tests: []` + `demos: ["[PENDIENTE C5] …"]`) por `tests:` con los **node ids reales** de los tests anteriores + `demos: ["demo C5 …"]` (ojo: `test_every_mapped_test_exists_in_the_suite` exige que existan).
- Guardia nueva **`test_no_c5_pending_markers_left`** → 0 coincidencias de `[PENDIENTE C5]` (patrón exacto de `test_no_c3_pending_markers_left` y `test_no_c4_pending_markers_left`, líneas 484/515).
- `test_spec_declares_exactly_rf_1_through_rf_46` **intacto** (rango ya `range(1, 47)` desde T43); actualizar su docstring de marcadores cuando ya no apliquen.
- **Suelo de suite**: validación final C5 con **≥437 passed** (hoy 437 + los nuevos) + `PYTEST_EXIT=0` + `ruff check` limpio.
- **Intactos (regresión)**: `test_explorer_view.py` T17 (13), `test_ui_wiring.py` T22, `test_download_wiring.py` (clics de `download_button`), `test_models.py`, `test_guest_adapters.py`/`test_auth_adapters.py` (aserciones T26/T28 de `download_url` intactas), guardias C3/C4 de `test_rf_coverage.py`.

**Demo C5 (constitución nº 4)** — `/tmp/opencode/demo_c5.py` (solo ahí, patrón T44): búsqueda real → captura con el icono debajo de las tarjetas que tienen `page_url` y **sin** icono en las que no; clic con opener real → la ficha se abre en el navegador del sistema (solo en la demo); variante con opener falso → mensaje en español en la barra de estado y vista intacta. Contar y mostrar en la salida qué plataformas quedaron con/sin URL verificada (resultado del sondeo §6.3).

**Comandos obligatorios**: `.venv/bin/pytest -q` (con `PYTEST_EXIT=0`) y `.venv/bin/ruff check` en verde al cerrar cada tarea (AGENTS.md).

### 8. Riesgos / limitaciones
- **Plataformas sin `page_url`** → icono oculto **por diseño** (RF-44), según el sondeo de 2026-12-05: con evidencia medida la demo C5 mostrará iconos en **MMF y Printables** (+ **MakerWorld** solo si confirma su patrón); **Thingiverse** depende de añadir el token a la Bóveda (sondeo diferido); **Thangs/Cults3D/Creality** pueden quedar **siempre** en control oculto (coherente con RF-5) y **MakerOnline** ni siquiera genera tarjetas (RF-39). Se documenta en tasks, sin maquillar (honestidad tipo RF-39).
- **Sondeo dependiente de credenciales** (token Thingiverse, API key Cults3D, cuenta Creality, turnstile Thangs) y de anti-bot (Cloudflare) → mismo límite que C3: lo no verificable queda `None` + documentado; **nunca** una URL deducida sin 200.
- **Confusión `download_url` vs `page_url` en Printables** (mismo string) → los tests T26/T28 de MMF/MakerWorld son la red de seguridad; en Printables la aserción clave es que la descarga **no** usa `page_url`.
- **Comparaciones exactas de `Model3D`**: grep sin coincidencias de `model_dump()` en tests; si una tarea topa con una, se actualiza en el test (no en producción) con revisión explícita.
- **Navegador real en la suite**: imposible por diseño (opener inyectable); el comportamiento real se cubre con la demo C5.
- **Recorte de texto en tarjeta**: 4 columnas; texto corto (`🔗 Abrir página`) + tooltip con la URL completa; si el emoji no renderiza en algún SO, el texto sigue siendo legible.
- **Sin dependencias nuevas**: solo `PySide6` (`QPushButton`, `QDesktopServices`, `QUrl` — ya instalados). `requirements.txt` intacto.

## Cambio C6 — ventana de calculadora de precios de impresión (RF-47…RF-63)

Sección añadida al plan para el cambio C6 **aprobado** en spec (2026-12-07; moneda inicial **EUR** aceptada con la aprobación). No reescribe M0–M11 ni las secciones C1–C5; se ejecuta como hito adicional posterior a M13 (C5 cerrado: 53/53 tareas, suite **464 passed / PYTEST_EXIT=0**). Cero código productivo: solo diseño. Estado de cobertura heredado: `tests/test_rf_coverage.py` sigue con `range(1, 47)` y la spec ya declara **RF-1…63** → **2 fallos heredados esperados hoy** (`test_spec_declares_exactly_rf_1_through_rf_46` y `test_every_rf_has_at_least_one_test_or_demo`; resto de la suite **462 passed**, `ruff` limpio) → este hito amplía el rango a 63 con entradas `[PENDIENTE C6]` (patrón C4/T42 y C5/T50) y los sustituye por tests reales.

### 1. Alcance / RF
- **RF-47**: botón «Calculadora» en la barra de navegación de `MainWindow` → abre una ventana independiente.
- **RF-48**: campos de entrada en dos columnas.
- **RF-49**: ventana con mínimo 1100×720 → todos los campos y resultados visibles **sin scroll** (sin `QScrollArea`).
- **RF-50**: recálculo y actualización de importes al modificar cualquier campo.
- **RF-51**: tiempo = (h + min÷60) × copias, mínimo 1 copia.
- **RF-52**: filamento = precio bobina ÷ peso bobina × peso × copias × (1 + margen÷100).
- **RF-53**: electricidad = tiempo(h) × W ÷ 1000 × precio/kWh.
- **RF-54**: mano de obra = prep(min)÷60×tarifa + post(min)÷60×tarifa.
- **RF-55**: máquina = precio impresora × (1+rep÷100) ÷ (años×365×uso diario) × tiempo(h).
- **RF-56**: precio final = (Σ secciones + otros) × (1 + IVA÷100).
- **RF-57**: secciones opcionales desactivables → excluidas del precio final.
- **RF-58/RF-59**: guardar al cerrar / restaurar al abrir (configuración existente, sin secretos).
- **RF-60/RF-61/RF-62**: vacío o no numérico → 0; división por cero / no finito → mensaje ES e importe nunca inválido; negativo → mensaje ES + 0.
- **RF-63**: importes con la moneda elegida (USD/EUR/GBP/CZK), sin conversión.
- **RF tocados de rebote**: **RF-30 intacto** (el botón NO es una 4ª vista: abre una ventana aparte; `VIEW_NAMES` sigue con 3 entradas), **RF-12 intacto** (no se toca `ExplorerView`), **RF-32** (mensajes en español ante valores imposibles y `config.json` corrupto), **RF-28** (el recálculo es aritmética local síncrona de ~µs, sin red ni `await`: nada bloquea el hilo de Qt), **RF-21 NO aplica** (solo números, nunca credenciales → fuera del vault), **RF-34** (la calculadora no hace ninguna petición de red), **RF-29** (controles nativos, sin forzar tema).
- **Fuera de alcance** (spec C6): gcode, compartir/imprimir, tipo de filamento automático, nombre del trabajo, varias líneas de «otros», conversión de divisas, envío/resina, red, layout adaptativo. Sin dependencias nuevas (solo PySide6 + Pydantic ya instalados).

### 2. Estructura de módulos a tocar (solo diseño)
- `src/stlhub/core/printing_cost.py` (**nuevo**) → **RF-51…RF-56, RF-60…RF-62**: contratos Pydantic `PrintCostInputs`/`PrintCostBreakdown` y la función pura `calculate_print_cost(inputs)`. **Núcleo sin Qt** (constitución nº 3): ni `math` fuera de stdlib, ni PySide6; nombre elegido por consistencia con los módulos `core/` vecinos (`search.py`, `download.py`, `thumbnails.py`) y porque dice qué calcula (descartado `core/cost.py`, ambiguo con «coste de descarga»).
- `src/stlhub/ui/views/calculator.py` (**nuevo**) → **RF-47…RF-50, RF-57, RF-63**: `CalculatorWindow(QWidget)` de nivel superior con el formulario en dos columnas, subtotales y barra de precio final; la vista **solo pinta** y delega el cálculo en el núcleo.
- `src/stlhub/ui/app.py` → **RF-47, RF-58/59**: `MainWindow` gana `calculator_button` (tras `nav.addStretch(1)`, fuera del grupo de las 3 vistas), `_open_calculator()` y el persistidor de `closeEvent` con `load_config`/`save_config` (mismo patrón de captura `StlHubError` que `_downloads_config`, `app.py:470-475`).
- `src/stlhub/core/config.py` → **RF-58/59**: `AppConfig` gana un campo opcional con default `calculator: PrintCostInputs` (aditivo: un `config.json` antiguo sin la clave valida igual).
- Tests: fichero nuevo `tests/test_printing_cost.py`, fichero nuevo `tests/test_calculator_wiring.py`, `tests/test_rf_coverage.py` (rango 63 + marcadores + guardia C5→C6). **No se tocan** `tasks.md` ni código hasta la fase de tareas/implantación.

### 3. Modelo de datos
- `core/printing_cost.py` (Pydantic, sin Qt):
  ```python
  class PrintCostInputs(BaseModel):            # entrada + persistencia (RF-58/59)
      currency: Literal["USD","EUR","GBP","CZK"] = "EUR"   # EUR: aprobado en C6
      hours: int = 0; minutes: int = 0; weight_g: float = 0; copies: int = 1
      spool_price: float = 29.99; spool_weight_g: float = 1000; markup_percent: float = 20
      electricity_enabled: bool = False; power_w: float = 100; energy_price: float = 0.2
      labor_enabled: bool = True
      prep_minutes: float = 0; prep_rate: float = 15
      post_minutes: float = 0; post_rate: float = 15
      machine_enabled: bool = False
      printer_price: float = 780; investment_years: float = 2
      daily_usage_hours: float = 6; repair_percent: float = 5
      other_costs: float = 0; vat_percent: float = 0

  class PrintCostBreakdown(BaseModel):         # salida numérica
      time_hours: float
      filament: float
      electricity: float | None                # None = sección desactivada → «—» (RF-57)
      labor: float | None
      machine: float | None
      others: float
      total: float
      messages: list[str] = []                 # avisos en español (RF-61/62), nunca excepción
  ```
  - **Defaults EUR** = variante literal de la fuente (`PriceCalculator.BcC347vc.js`, objeto `o.EUR`: `energyCost .2`, `hourly 15`, `printerCost 780`; PLA EUR `29.99/1000 g`; resto iguales: margen 20 %, 100 W, 2 años, 6 h, 5 %, IVA 0).
  - `AppConfig` gana `calculator: PrintCostInputs = Field(default_factory=PrintCostInputs)` → un JSON antiguo sin esa clave sigue validando (aditivo, retrocompatible; grep de la spec: ningún test compara el JSON de config completo).
  - Ejemplo (RF-56 con defaults EUR, 1 h, 20 g, margen 20): `filament = 29.99/1000 × 20 × 1.20 = 0.72`; `total = 0.72` (electricidad/máquina desactivadas por defecto, como en la fuente).

### 4. Algoritmo / lógica clave

**Núcleo `calculate_print_cost(inputs) -> PrintCostBreakdown` (puro, RF-51…56, 60…62)**
```
1. Sanitizar cada campo numérico:  valor < 0            → 0 + messages.append("…negativo…")   (RF-62)
                                  no finito (nan/inf)   → 0 + messages.append(…)             (RF-60/61)
                                  copies = max(1, copies)                                    (RF-51)
2. time_hours = (hours + minutes/60) * copies                                                  (RF-51)
3. guardas de división: spool_weight_g > 0, investment_years > 0, daily_usage_hours > 0;
   si alguna falla → ese subtotal = 0 + messages.append("…no se puede calcular…")  (RF-61)
4. filament  = spool_price / spool_weight_g * weight_g * copies * (1 + markup_percent/100)      (RF-52)
   electricity = time_hours * energy_price * power_w / 1000   si enabled  else None            (RF-53/57)
   labor     = prep_minutes/60*prep_rate + post_minutes/60*post_rate  si enabled else None     (RF-54/57)
   machine   = printer_price*(1+repair/100)/(investment_years*365*daily_usage_hours)
               * time_hours                        si enabled  else None                       (RF-55/57)
   others    = other_costs
5. total = (filament + (electricity or 0) + (labor or 0) + (machine or 0) + others)
           * (1 + vat_percent/100)                                                             (RF-56)
6. Nunca devolver NaN/Infinity: todo subtotal se pasa por `math.isfinite` (patrón `f()` de la fuente).
```
- La fórmula de máquina usa `años×365×uso_diario` (equivalente algebraico del script de la fuente, decisión 5 de spec/registro C6).

**Vista `CalculatorWindow` (RF-48…50, 57, 63)**
```
Layout:  QVBoxLayout root
  ├─ header:  QLabel "Calculadora de precios de impresión"  +  QComboBox moneda (RF-63)
  ├─ body:    QHBoxLayout  →  [QGroupBox izq: Impresión(4) + Filamento(3) + Electricidad(2)]
  │                        →  [QGroupBox dcho: Mano de obra(4) + Máquina(4) + Otros+IVA(2)]
  │           cada campo = QLabel + QLineEdit/QDoubleSpinBox en QFormLayout (≈28 px/fila)
  │           subtotales por grupo (≈22 px) con «—» si la sección está desactivada (RF-57)
  ├─ status:  QLabel de mensajes en español (RF-61/62)
  └─ footer:  QLabel "Precio final: X,XX EUR"  (QLocale es_ES, 2 decimales)
+ QCheckBox «Opcional» en el título de Electricidad/Mano de obra/Máquina (literal de la fuente)
setMinimumSize(1100, 720)   # RF-49: mínimo, maximizable; sin QScrollArea en el árbol
```
- **RF-50**: `textChanged` de cada `QLineEdit`, `toggled` de los 3 checkboxes y `currentIndexChanged` del combo → parsear → `calculate_print_cost` → repintar etiquetas. Cálculo síncrono local (≤20 float ops, µs) → no se usa `Bridge` ni corutinas (RF-28 satisfecho trivialmente).
- **Parseo de campos (RF-60)**: `float(text.strip() or 0)` dentro de `try/except ValueError → 0` (vacío o texto → 0); negativos/no finitos los sanciona el núcleo con mensaje (RF-61/62).

**Cadena de apertura y persistencia (RF-47, 58/59)**
```
MainWindow.calculator_button.clicked → _open_calculator()
    → si ya existe y está visible: raise_() (una sola instancia)
    → load_config()  → inputs = cfg.calculator   (StlHubError → defaults + statusBar msg, RF-32)
    → CalculatorWindow(inputs, parent=self).show()   # no modal: la principal sigue usable
CalculatorWindow.closeEvent → self.save_requested.emit(inputs) → MainWindow._on_calculator_save(inputs)
    → cfg = load_config(); cfg.calculator = inputs; save_config(cfg)   (try/except StlHubError/OSError → statusBar)
```
- Tests con `monkeypatch` de `stlhub.core.config.config_file` → `tmp_path/"config.json"` (patrón T38 de monkeypatch; decision 7).

### 5. Contrato de interfaz (UI)
- `CalculatorWindow(inputs: PrintCostInputs, *, parent: QWidget | None = None)`: atributos públicos para tests (patrón `ModelCard`): `hours_field`, `minutes_field`, `weight_field`, `copies_field`, `spool_price_field`, `spool_weight_field`, `markup_field`, `power_field`, `energy_field`, `prep_time_field`, `prep_rate_field`, `post_time_field`, `post_rate_field`, `printer_price_field`, `years_field`, `daily_field`, `repair_field`, `other_field`, `vat_field`, `currency_combo`, `electricity_check`, `labor_check`, `machine_check`, `total_label`, `messages_label` y `subtotal_label(grupo)`.
- Señal `save_requested = Signal(object)` (emite `PrintCostInputs` al cerrar) → la I/O de config vive en `MainWindow`, igual que `_choose_downloads_root`.
- `MainWindow`: `calculator_button: QPushButton` + método `_open_calculator()`; **sin cambios** en `VIEW_NAMES`, `switch_view`, `build_window` ni en las 3 vistas existentes → `test_vault_and_navigation.py`, `test_ui_wiring.py` y `test_explorer_view.py` intactos.
- `core/` sin Qt: `printing_cost.py` no importa PySide6; la vista no contiene fórmulas (constitución nº 3).

### 6. Decisiones (con alternativa descartada)
1. **Ventana independiente NO modal (`QWidget` top-level)** — descartado: (a) *diálogo modal* (bloquea `MainWindow` mientras está abierto: no se puede buscar ni navegar — el usuario pidió «una ventana», no un modal); (b) *4ª vista en la pila* (exigiría enmienda a RF-30 «tres vistas» y reestructurar la navegación — «no dañar la UI principal» es requisito explícito). Se permite maximizar; el mínimo 1100×720 garantiza RF-49. (RF-47, RF-30, RF-49)
2. **Fórmulas en `core/printing_cost.py` con contratos Pydantic y función pura `calculate_print_cost`** — descartado: (a) *dataclass* (AGENTS.md exige modelos Pydantic); (b) *fórmulas dentro de la vista* (rompe la constitución nº 3: el cálculo dejaría de ser testeable sin Qt); (c) *módulo `core/cost.py`* (ambiguo con el coste de descarga). (RF-51…56, constitución nº 3)
3. **Recálculo en `textChanged` + `toggled` + `currentIndexChanged`, síncrono** — descartado: (a) *botón «Calcular»* (RF-50 exige recalcular al modificar cualquier campo; el botón añade un paso y deja importes desactualizados); (b) *`editingFinished`* (no dispara al cambiar un checkbox ni al modificar con el ratón hasta perder el foco → viola «al modificar cualquier campo»); (c) *recalcular en un worker/`Bridge`* (20 operaciones flotantes no justifican async y añadiría carreras de repintado). (RF-50, RF-28)
4. **Persistencia reutilizando `AppConfig`/`save_config`/`load_config` con el campo nuevo `calculator`** — descartado: (a) *fichero propio `calculator.json`* (dos fuentes de verdad para los ajustes); (b) *vault cifrado* (RF-21 es solo para secretos; aquí hay números); (c) *`QSettings`* (persistencia en la capa Qt, fuera del núcleo y no declarada en la spec). Campos guardados: **los 22 de `PrintCostInputs`**; guardar al cerrar, restaurar al abrir; `config.json` corrupto → `ConfigError` capturado → valores por defecto + mensaje en la barra de estado (RF-32). (RF-58, RF-59, RF-32, RF-21)
5. **`QComboBox` de moneda (USD/EUR/GBP/CZK), default EUR, solo etiqueta** — descartado: (a) *conversión con tipo de cambio* (requiere red/fuente de divisas que la spec C6 prohíbe y la página no aporta); (b) *sin selector* (la página lo trae y el usuario es hispanohablante — EUR se aprobó con el C6). Al cambiar moneda **no** se pisan los campos introducidos (RF-63). (RF-63, RF-34)
6. **Sanitización de valores en el núcleo (negativo→0+mensaje, división por cero→0+mensaje, `math.isfinite`)** — descartado: (a) *validar solo en la vista* (los casos RF-60/61/62 dejarían de ser testeables sin Qt); (b) *lanzar excepción* (RF-61/62 exigen seguir operativo, no romper); (c) *ocultar el campo inválido* (el usuario debe ver qué falla). El `QLineEdit` solo hace el parseo vacío/texto→0. (RF-60, RF-61, RF-62, RF-32)
7. **Formato de importes con `QLocale("es_ES").toString(v, 'f', 2)` en la vista; núcleo devuelve floats** — descartado: (a) *`locale.setlocale`* (estado global del proceso, frágil en pytest y con efectos colaterales); (b) *redondear en el núcleo* (perdería precisión en los tests de fórmula). Tests de núcleo → floats exactos/con `pytest.approx`; tests de UI → etiquetas. Separación: subtotales por grupo (con «—» si desactivado, RF-57), campo «Otros costes» e «IVA» en la columna derecha y barra final «Precio final». (RF-56, RF-57, RF-63)
8. **Secciones opcionales = `QCheckBox` «Opcional» en el título del `QGroupBox`** (literal de la fuente: `<fieldset disabled>`), que pone el subtotal en «—» y excluye el coste — descartado: (a) *ocultar la sección al desactivarla* (la fuente la deshabilita, no la oculta, y ocultarla cambiaría el conteo de alturas de RF-49); (b) *3 botones de radio* (no expresan «opcional on/off»). (RF-57, RF-49)
9. **Botón en la barra de navegación tras `nav.addStretch(1)`, fuera del grupo de `VIEW_LABELS`** — descartado: (a) *botón en `ExplorerView`* (tocaría RF-12 y solo sería visible en una vista); (b) *menú/toolbar nueva* (más chrome de ventana y peor descubribilidad). Una sola instancia de ventana (re-pulsar la eleva). `setMinimumSize(1100, 720)` y no `setFixedSize` (se puede maximizar; nada por debajo del mínimo → RF-49). (RF-47, RF-30, RF-49)

### 7. Estrategia de tests (tests primero)

**Orden de ejecución previsto** (núcleo → wiring → cobertura → demo):
1. **Núcleo puro** `tests/test_printing_cost.py` — **rojo primero** (el módulo no existe → `ImportError`).
2. **Wiring UI** `tests/test_calculator_wiring.py` — rojo (no existe `calculator_button` ni `CalculatorWindow`).
3. **Cobertura** `tests/test_rf_coverage.py` — rango 63 + marcadores `[PENDIENTE C6]` + guardias (pueden nacer en verde, transparencia T35/T43).
4. **Demo** `/tmp/opencode/demo_c6.py` (constitución nº 4).

**Nuevos — RF-51…RF-56 (fórmulas con valores concretos verificados en la spec)**
- RF-51: 1 h 30 min × 2 copias → `3.0`; `copies=0` → clamp `1`; `minutes=90` → `1.5 h + hours`.
- RF-52: `24.99/1000 × 6.27 = 0.1567…` (`approx` 4 dec., caso del blog) y con margen 20 → `×1.20`; bobina EUR `29.99/1000 × 20 g × 1.20 = 0.71976`.
- RF-53: `1 h × 100 W ÷ 1000 × 0.12 = 0.012` (orden del blog: 0.017 con 150 W/0.09).
- RF-54: `5 min ÷ 60 × 9.50 = 0.7916… ≈ 0.8` (literal del blog).
- RF-55: `750 × 1.05 ÷ (2×365×6) × 1 h = 0.17987… ≈ 0.18` (verificado en spec C6).
- RF-56: suma con IVA 21 % → `×1.21`; IVA 0 → igual que la suma; electricidad/máquina desactivadas por defecto no suman.
- RF-57: `electricity_enabled=False` → `breakdown.electricity is None` y `total` sin esa parte.

**Nuevos — RF-60/61/62 (límites del núcleo)**
- RF-60: `weight_g=0`, `spool_price=0` → totales `0.0`, sin excepción; (el parseo vacío/texto→0 se testa en la vista).
- RF-61: `spool_weight_g=0` → `filament=0.0` + mensaje en español, `math.isfinite(total)`; `investment_years=0` y `daily_usage_hours=0` → ídem en máquina.
- RF-62: `markup_percent=-10` → `0.0` + mensaje; ningún subtotal negativo en la salida.

**Nuevos — RF-47…49, 50, 57, 58/59, 63 (wiring UI, offscreen, patrón `test_page_open_wiring.py`)**
- RF-47: `calculator_button` existe, está **tras** el último botón de vista en el layout de navegación y `MainWindow.VIEW_NAMES` sigue en 3 (regresión RF-30); clic → aparece `CalculatorWindow` **sin** tocar la vista actual (RF-12: `explorer_view` sigue intacto).
- RF-48: el árbol de la ventana contiene **dos columnas** de campos (dos `QGroupBox` hermanos en un `QHBoxLayout` con ~10 campos cada uno) y **cero** `QScrollArea` en todo el árbol.
- RF-49: `minimumSize() == (1100, 720)`; tras `resize(1100,720)` + asentamiento, **todos** los campos y el `total_label` caen dentro del viewport (`mapToGlobal` vs `rect()`) — sin desplazamiento.
- RF-50: `hours_field.setText("2")` → `total_label` cambia en el mismo ciclo (sin pulsar nada).
- RF-57: desmarcar `machine_check` → su subtotal pasa a «—» y el total baja.
- RF-58/59: `monkeypatch` de `config_file` → `tmp_path`; rellenar valores → cerrar (`close()`/`closeEvent`) → reabrir → **los mismos valores**; sin escritura si el guardado falla (captura → statusBar).
- RF-62/32 en UI: `config.json` corrupto (`"{mal"`) → la ventana abre con defaults y `statusBar` muestra el mensaje en español, sin excepción propagada.
- RF-63: cambiar `currency_combo` a «USD» → el símbolo/código del total cambia y **los campos no se modifican**.
- **Guardia**: ningún test de la suite abre una segunda ventana real ni usa red; `bridge.failed == []` en toda la serie.

**Cobertura — `tests/test_rf_coverage.py`**
- Renombrar `test_spec_declares_exactly_rf_1_through_rf_46` → `…_rf_63` con `range(1, 64)` → cierra los **2 fallos heredados** de hoy.
- Añadir entradas **RF-47…RF-63** con `tests: []` + `demos: ["[PENDIENTE C6] …"]` (patrón T34) y sustituirlas por node ids reales cuando existan; guardia **`test_no_c6_pending_markers_left`** + `test_c6_rfs_have_real_tests_not_only_demos` (literal por concatenación, como C3/C4/C5).
- **Suelo propuesto: `C6_BASELINE = 464`** (recuento actual de la suite, que hoy ya incluye los 2 test que quedarán en verde al renombrar el rango); a confirmar/ajustar en la fase de tareas si se decide otra cifra — hoy: 462 passed + 2 heredados = 464 recogidos.
- **Intactos (regresión)**: los 464 previos (RF-12/RF-30/RF-43…46 con sus tests de C5, guardias C3/C4/C5 de `test_rf_coverage`); `ruff check` limpio.

**Demo C6 (constitución nº 4)** — `/tmp/opencode/demo_c6.py` (solo ahí, patrón T44/T52): ventana real `MainWindow` 1100×720 → clic en «Calculadora» → ventana con **todos los campos visibles sin scroll** (imprimir `QScrollArea` ausente y coordenadas del último campo dentro del viewport) → rellenar el caso del blog (24.99/1000 g, 6.27 g, margen 30 %) → subtotal ≈ 0.20 USD → cambiar un campo y ver el total cambiar → cerrar y reabrir con valores persistidos → capturas en `/tmp/opencode/demo_c6_evidence/`.

**Comandos obligatorios**: `.venv/bin/pytest -q` (con `PYTEST_EXIT=0`) y `.venv/bin/ruff check` en verde al cerrar cada tarea (AGENTS.md).

### 8. Riesgos / limitaciones
- **Rojo heredado hasta la fase de tareas**: `test_rf_coverage.py` falla hoy (2) porque la spec ya declara RF-1…63; se cierra ampliando el rango (patrón C4/C5). Ningún otro test está en rojo por el C6 (462 verdes).
- **Altura real del layout**: los ~504 px estimados dependen de la fuente del SO; si la demo muestra desbordamiento, la alternativa mínima (sin scroll) es mover la barra de precio final al pie de las dos columnas o agrupar «Otros+IVA» en una fila — decisión de implementación, **nunca** un `QScrollArea` (RF-49).
- **`config.json` compartido** (descargas + calculator): se relee antes de escribir para no pisar otros ajustes; fallo de escritura → aviso, sin pérdida de datos críticos (no hay secretos, RF-21).
- **Formato `QLocale`**: los tests de núcleo no dependen de locale (floats); los de UI solo comparan el código de moneda o el valor con `approx`, evitando fricción de separadores.
- **Moneda EUR aceptada** (aprobación C6): si el usuario quiere USD por defecto, es cambiar el default de `PrintCostInputs` (un campo).
- **Sin dependencias nuevas, sin red, `core/` sin Qt**: `requirements.txt` intacto; la calculadora no toca adaptadores, cola ni bóveda.

## Cambio C6a — enmienda: scroll permitido + USD por defecto (RF-49, RF-63)

> Enmienda **aprobada por el usuario el 2026-12-08** sobre el C6 ya implementado y validado (62/62 tareas, 496 passed, ruff limpio). Spec: entrada «C6a (2026-12-08)» en Registro de cambios. **Deroga** lo que el plan C6 §7/§8 decía sobre «nunca un `QScrollArea` (RF-49)» y «moneda EUR aceptada»: la enmienda manda. Sin dependencias nuevas, sin red, `core/` sin Qt.

### 1. Alcance / RF
- **RF-49 (enmendado)**: «MIENTRAS la ventana de la calculadora esté en su tamaño mínimo de 1100×720 píxeles, EL SISTEMA **permite desplazar su contenido** para alcanzar todos los campos y todos los resultados» (antes: «sin desplazamiento (sin área de scroll)»). El mínimo 1100×720 **sigue exigiéndose**.
- **RF-63 (enmendado)**: cada importe lleva **siempre** el código de la moneda elegida (USD, EUR, GBP o CZK) **y, cuando esa moneda es USD — la moneda por defecto —, también el símbolo `$`**; «sin convertir valores ni modificar los campos introducidos» intacto.
- **RF-47…RF-62 intactos**; **RF-12 y RF-30 NO se tocan**; sin RF nuevos ni renumeración (la spec sigue con exactamente **RF-1…RF-63**).
- **Defaults RESUELTOS en USD** (duda cerrada en C6a): variante literal de la fuente — bobina **24.99/1000 g**, energía **0.12 USD/kWh**, tarifas **20 USD/h**, impresora **750 USD**; margen 20 %, 100 W, 2 años, 6 h/día, 5 %, IVA 0, copias 1 (sin cambios).
- Sin cambios de alcance: conversión de divisas, layout adaptativo <1100×720, `.gcode`, compartir resultado → siguen fuera de alcance.

### 2. Estructura de módulos a tocar (solo diseño)
| Módulo | Cambio | RF |
|---|---|---|
| `src/stlhub/core/printing_cost.py` | **solo los 6 literales de default** → variante USD (`currency`, `spool_price`, `energy_price`, `prep_rate`, `post_rate`, `printer_price`); fórmulas y sanitización **intactas** | RF-63 (default) |
| `src/stlhub/ui/views/calculator.py` | (a) envolver el cuerpo en **área de desplazamiento vertical** manteniendo `setMinimumSize(1100, 720)`; (b) helper de formato: código **siempre** + `$` delante del número cuando la moneda es USD (p. ej. `$0,20 USD`); (c) docstring actualizado (hoy dice «sin `QScrollArea` (RF-49)») | RF-49, RF-63 |
| `src/stlhub/core/config.py` | **sin cambios** (los defaults viajan dentro de `PrintCostInputs`) | — |
| `tests/test_printing_cost.py` | defaults USD (1 test renombrado) + valor por defecto de filamento | RF-63, RF-52 |
| `tests/test_calculator_wiring.py` | 2 tests de RF-49 renombrados/reescritos, 1 test nuevo de `$`, 3 tests con aserciones de default USD; helper `column_groups` → descendientes (los `QGroupBox` dejan de ser hijos directos al envolverlos) | RF-49, RF-63 (helper: RF-48) |
| `tests/test_rf_coverage.py` | ids renombrados de `RF-49`, entradas nuevas de `RF-63`, suelo `C6A_BASELINE` | cobertura |

### 3. Modelo de datos
Defaults de `PrintCostInputs()` — antes (EUR) → después (USD):

| Campo | Antes (C6) | Después (C6a) |
|---|---|---|
| `currency` | `"EUR"` | `"USD"` |
| `spool_price` | 29.99 | **24.99** |
| `energy_price` | 0.2 | **0.12** |
| `prep_rate` | 15.0 | **20.0** |
| `post_rate` | 15.0 | **20.0** |
| `printer_price` | 780.0 | **750.0** |
| resto (`spool_weight_g` 1000, `markup_percent` 20, `power_w` 100, `investment_years` 2, `daily_usage_hours` 6, `repair_percent` 5, `vat_percent` 0, `copies` 1) | igual | **igual** |

Formato de importes en la vista (`QLocale("es_ES")`, coma decimal): USD → **`$0,20 USD`**; EUR/GBP/CZK → `0,20 EUR` / `0,20 GBP` / `0,20 CZK`. Ejemplo con el caso del blog (24.99 ÷ 1000 × 6.27 × 1.30) → **`$0,20 USD`**.

### 4. Algoritmo / lógica clave
- **Defaults**: solo literales Pydantic; `calculate_print_cost()` no cambia (mismas 5 fórmulas RF-52…56, mismas guardas RF-60…62, mismas sanitizaciones).
- **Formato**: en `recalculate()` y `_set_subtotal()`: `símbolo = "$" if currency == "USD" else ""` → `f"{símbolo}{locale.toString(valor, 'f', 2)} {currency}"`. La rama «—» (sección desactivada) **no** lleva `$` porque no hay importe.
- **Desplazamiento**: `QVBoxLayout` raíz → `QScrollArea` (`widgetResizable=True`) que envuelve **todo el cuerpo** (2 columnas + barra de precio final + mensajes) → barra vertical disponible; `setMinimumSize(1100, 720)` permanece en la ventana; el área de desplazamiento **nunca** se elimina (RF-49 ahora lo exige).

### 5. Contrato de interfaz (UI)
- `CalculatorWindow` conserva **todos** los atributos públicos (`hours_field`…`vat_field`, `currency_combo`, los 3 checks, `total_label`, `messages_label`, `subtotal_label()`) → los tests T56–T58 siguen verificando lo mismo salvo los enmendados.
- `column_groups()` (helper de test) pasa de `window.children()` a `window.findChildren(QGroupBox)` — cambio de **harness**, no de producción.
- `total_label` y subtotales: código siempre + `$` cuando USD.

### 6. Decisiones (con alternativa descartada)
1. **Área de desplazamiento envolvente** (todo el cuerpo: columnas + precio final) — descartadas: **quitar el mínimo 1100×720** (RF-49 aún exige el tamaño mínimo), **scroll solo en una columna** (rompería RF-48 y dejaría el precio final fuera) y **no hacer nada** (la enmienda lo exige).
2. **Código SIEMPRE + `$` adicional en USD** (`$0,20 USD`) — descartadas: **solo `$`** (perdería el código que RF-63 exige siempre) y **solo código** (no cumple la enmienda).
3. **Defaults USD literales de la fuente** — descartada: **cambiar solo `currency` y dejar los números EUR** (la duda RESUELTA exige la variante literal USD).
4. **Renombrar los 2 tests de RF-49** cuyo significado se invierte — descartado: reutilizar nombres engañosos (`…_no_scroll_area`); el node id debe describir el comportamiento y `RF_COVERAGE` se actualiza **en la MISMA tarea**.
5. **Demo en fichero nuevo `demo_c6a.py`** — descartado: reescribir `demo_c6.py` (evidencia cerrada de T61).

### 7. Estrategia de tests (tests primero)
**Rojo esperado** (hoy afirman lo viejo de C6):

| Test (node id estable) | Fichero | RF | Tarea |
|---|---|---|---|
| `test_print_cost_inputs_default_to_the_usd_source_variant` *(renombra al `…_eur_source_variant`)* | `test_printing_cost.py` | RF-63 (default) | T63 |
| `test_filament_cost_matches_the_source_example` *(parte default: 0.71976 → 0.59976)* | `test_printing_cost.py` | RF-52 | T63 |
| `test_app_config_accepts_a_missing_calculator_key` *(EUR/29.99 → USD/24.99)* | `test_calculator_wiring.py` | RF-59 | T63 |
| `test_corrupt_config_shows_spanish_message_and_opens_with_defaults` *(combo EUR → USD)* | `test_calculator_wiring.py` | RF-32 | T63 |
| `test_currency_combo_relabels_without_changing_values` *(inicial EUR → USD; el cambio pasa a EUR)* | `test_calculator_wiring.py` | RF-63 | T63 |
| `test_every_amount_shows_the_selected_currency_code` *(inicial EUR → USD)* | `test_calculator_wiring.py` | RF-63 | T63 |
| `test_calculator_window_allows_scrolling_to_reach_all_content` *(renombra al `…_contains_no_scroll_area`)* | `test_calculator_wiring.py` | RF-49 | T64 |
| `test_calculator_window_content_is_reachable_by_scrolling_at_minimum_size` *(renombra+reescribe al `…_fit_inside_the_minimum_viewport`)* | `test_calculator_wiring.py` | RF-49 | T64 |
| `test_usd_amounts_are_shown_with_the_dollar_symbol` *(nuevo)* | `test_calculator_wiring.py` | RF-63 | T64 |
| `test_suite_has_not_regressed_below_the_c6a_baseline` *(nuevo)* | `test_rf_coverage.py` | guardia | T65 |

- **`RF_COVERAGE`**: `RF-49` → 2 ids sustituidos **en T64 (misma tarea del renombrado)**; `RF-63` += `test_usd_amounts_are_shown_with_the_dollar_symbol` **en T64** y += `test_print_cost_inputs_default_to_the_usd_source_variant` en T65; demo strings de `RF-49`/`RF-63` actualizados a la demo C6a en T65. **`range(1, 64)` intacto; 0 marcadores.**
- **Suelo**: `C6A_BASELINE = 496` (suite al cerrar C6, verificada el 2026-12-08: **496 passed**).
- **Transparencia T35**: las guardias de T65 pueden nacer en verde (T63/T64 ya habrán puesto la suite en verde); esta tarea aporta el anclaje.
- Verificación obligatoria en cada tarea (AGENTS.md): `.venv/bin/pytest -q` → **`PYTEST_EXIT=0`** + `.venv/bin/ruff check .` sin errores.

### 8. Riesgos / limitaciones
- **Geometría**: envolver el cuerpo cambia la jerarquía → `column_groups` (hijos directos) y el test de viewport se actualizan **en la misma tarea T64**; harness con `processEvents` (lección T37/T60).
- **`$` + `QLocale es_ES`** → coma decimal (`$0,20 USD`); los tests de núcleo siguen sin locale (floats con `approx`).
- **Persistencia**: un `config.json` del usuario con valores EUR guardados se restaura tal cual (RF-59 no cambia); solo los arranques **nuevos** usan los defaults USD.
- **RF-12/RF-30 no se tocan**; sin dependencias nuevas; sin red; `core/` sin Qt (constitución nº 3).
