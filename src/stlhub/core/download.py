# src/stlhub/core/download.py — cola de descargas + rutas de destino (spec 001)
# RF-14: máximo 3 descargas simultáneas (Semaphore(3)); el resto espera en
#        cola, sin bloquear el hilo de la interfaz (cola en memoria).
# RF-15: progreso (0.0..1.0) por descarga para las barras del gestor.
# RF-16: raíz configurable + /{Plataforma}/{Modelo}/, sanitizado, sufijo único
#        (nunca sobreescribir).
# RF-17: formatos .stl, .3mf y .zip.
# T23 (M10): `build_download_worker` es el worker real de la cola — ruta
#        configurable → `adapter.download` con progreso → `fetch_and_validate`.
import asyncio
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import urlparse

from stlhub.core.adapters.base import BaseRepositoryAdapter
from stlhub.core.config import AppConfig, model_download_dir
from stlhub.core.errors import DownloadError, StlHubError, to_user_message
from stlhub.core.models import DownloadTask, Model3D

DEFAULT_MAX_CONCURRENT = 3  # RF-14

ProgressReporter = Callable[[float], None]
Worker = Callable[[DownloadTask, ProgressReporter], Awaitable[None]]
ProgressCallback = Callable[[DownloadTask], None]

# RF-17 — formatos que el sistema descarga
ALLOWED_EXTENSIONS = frozenset({".stl", ".3mf", ".zip"})

MAX_NAME_LENGTH = 100  # límite por componente de nombre
UNNAMED_FALLBACK = "unnamed"
_FORBIDDEN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class DownloadQueue:
    """Cola en memoria con semáforo de concurrencia (decisión del plan: sin BD)."""

    def __init__(
        self,
        max_concurrent: int = DEFAULT_MAX_CONCURRENT,
        on_progress: ProgressCallback | None = None,
    ) -> None:
        if max_concurrent < 1:
            raise ValueError("max_concurrent debe ser >= 1")
        self.max_concurrent = max_concurrent
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self.on_progress = on_progress

    def _emit(self, task: DownloadTask) -> None:
        if self.on_progress is not None:
            self.on_progress(task)

    async def submit(self, task: DownloadTask, worker: Worker) -> DownloadTask:
        """Ejecuta UNA descarga respetando el límite de concurrencia (RF-14).

        - Mientras no hay hueco, `task` permanece `queued` (en cola).
        - `worker(task, report)` llama a `report(fraction)` para su progreso
          (RF-15); el valor se acota a 0.0..1.0 y se notifica a la UI.
        - Nunca lanza: un fallo deja la tarea `failed` con `error` claro
          (RF-18/T13 se ocuparán de `.partial` y reintentos) y libera el hueco.
        """
        async with self._semaphore:
            task.status = "running"
            self._emit(task)

            def report(progress: float) -> None:
                task.progress = min(max(float(progress), 0.0), 1.0)
                self._emit(task)

            try:
                await worker(task, report)
            except Exception as exc:  # noqa: BLE001 — degradación controlada
                task.status = "failed"
                task.error = (
                    exc.user_message
                    if isinstance(exc, StlHubError)
                    else to_user_message(exc)
                )
                self._emit(task)
                return task

            task.status = "done"
            task.progress = 1.0
            self._emit(task)
            return task


async def run_queue(
    tasks: list[DownloadTask],
    worker: Worker,
    queue: DownloadQueue | None = None,
) -> list[DownloadTask]:
    """Encola TODAS las tareas y espera a que terminen (RF-14).

    Solo 3 avanzan a la vez; el resto espera en `queued`.
    """
    active_queue = queue or DownloadQueue()
    results = await asyncio.gather(
        *(active_queue.submit(task, worker) for task in tasks)
    )
    return list(results)


# ---------- RF-16 / RF-17: sanitizado, sufijo único y formatos ----------


def sanitize_name(name: str, max_length: int = MAX_NAME_LENGTH) -> str:
    """Hace seguro UN componente de nombre de ruta (archivo o carpeta).

    - Sustituye caracteres prohibidos por «_» (Windows/POSIX y controles).
    - Recorta espacios/puntos finales (Windows los rechaza) y colapsa «__».
    - Nombre vacío tras limpiar → «unnamed»; nunca supera `max_length`.
    """
    text = _FORBIDDEN_CHARS.sub("_", str(name))
    text = text.strip()
    text = re.sub(r"_{2,}", "_", text)
    text = text.rstrip("_ .")
    if not text:
        return UNNAMED_FALLBACK
    if len(text) > max_length:
        text = text[:max_length].rstrip("_ .")
    return text or UNNAMED_FALLBACK


def sanitize_filename(filename: str, max_length: int = MAX_NAME_LENGTH) -> str:
    """Sanitiza un nombre de archivo CONSERVANDO su extensión (RF-16)."""
    lowered = str(filename).lower()
    suffix = next(
        (ext for ext in sorted(ALLOWED_EXTENSIONS, key=len, reverse=True) if lowered.endswith(ext)),
        "",
    )
    stem = str(filename)[: len(str(filename)) - len(suffix)] if suffix else str(filename)
    safe_stem = sanitize_name(stem, max_length=max(1, max_length - len(suffix)))
    return f"{safe_stem}{suffix}"


def check_extension(filename: str) -> str:
    """RF-17: SI la extensión no es .stl/.3mf/.zip, ENTONCES DownloadError."""
    ext = Path(str(filename)).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        given = ext or "(sin extensión)"
        raise DownloadError(
            f"Formato no soportado «{given}». Solo se descargan: {allowed}."
        )
    return ext


def unique_dest(dest_dir: Path, filename: str) -> Path:
    """RF-16: ruta libre de colisiones; si existe, sufijo `_1`, `_2`, … jamás pisa."""
    candidate = dest_dir / filename
    if not candidate.exists():
        return candidate
    stem, suffix = Path(filename).stem, Path(filename).suffix
    counter = 1
    while True:
        alternative = dest_dir / f"{stem}_{counter}{suffix}"
        if not alternative.exists():
            return alternative
        counter += 1


def prepare_download_path(
    config: AppConfig, platform: str, model: str, filename: str
) -> Path:
    """RF-16 + RF-17: ruta final `/Raíz/{Plataforma}/{Modelo}/{archivo_único}`.

    Valida el formato (RF-17), sanitiza componentes y garantiza sufijo único.
    No crea directorios (lo hace la descarga al empezar a escribir).
    """
    check_extension(filename)
    directory = model_download_dir(
        config, sanitize_name(platform), sanitize_name(model)
    )
    return unique_dest(directory, sanitize_filename(filename))


def download_filename(model: Model3D) -> str:
    """RF-17: nombre del fichero a descargar.

    - Si la URL trae extensión, manda la URL (`.stl`, `.3mf`, `.zip`).
    - Si es una URL de página (sin extensión), se usa el formato declarado
      en `model.formats`; si ninguno es descargable → `DownloadError` claro.
    """
    url_name = Path(urlparse(model.download_url).path).name
    if Path(url_name).suffix:
        candidate = url_name  # la URL decide; `check_extension` la valida
    else:
        normalized = [
            f".{str(fmt).strip().lstrip('.').lower()}" for fmt in model.formats
        ]
        allowed = next((ext for ext in normalized if ext in ALLOWED_EXTENSIONS), None)
        if allowed is not None:
            candidate = f"{model.title}{allowed}"
        else:  # sin formato descargable → mensaje honesto de RF-17
            candidate = f"{model.title}.{str(model.formats[0]).strip().lstrip('.')}"
    check_extension(candidate)
    return candidate


# ---------- RF-18 / RF-19 / RF-20: .partial, validación y reintento ----------

PARTIAL_SUFFIX = ".partial"
MESH_EXTENSIONS = frozenset({".stl", ".3mf", ".obj", ".ply", ".off"})


def partial_path(dest: Path) -> Path:
    """RF-18: temporal `.partial` junto al destino final."""
    return dest.with_name(dest.name + PARTIAL_SUFFIX)


def _validate_single(path: Path, file_type: str) -> None:
    """Valida UNA malla con trimesh (RF-19); DownloadError si está corrupta."""
    import trimesh

    label = path.name
    try:
        loaded = trimesh.load(path, file_type=file_type.lstrip("."))
    except Exception as exc:
        raise DownloadError(
            f"Descarga corrupta: «{label}» no es una malla válida."
        ) from exc

    if isinstance(loaded, trimesh.Scene):
        geometries = list(loaded.geometry.values())
    elif isinstance(loaded, (list, tuple)):
        geometries = list(loaded)
    else:
        geometries = [loaded]
    vertices = sum(
        len(getattr(g, "vertices", ())) for g in geometries
    )
    if vertices == 0:
        raise DownloadError(
            f"Descarga corrupta: «{label}» no contiene ninguna geometría."
        )


def _validate_zip(path: Path) -> None:
    """RF-19: `.zip` → extrae en un temporal y valida CADA malla."""
    import tempfile
    import zipfile

    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise DownloadError(
            "Descarga corrupta: el archivo .zip está dañado."
        ) from exc

    with archive, tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for member in archive.infolist():
            target = (root / member.filename).resolve()
            if not target.is_relative_to(root):
                raise DownloadError(
                    "Descarga corrupta: el .zip contiene rutas no válidas."
                )
        try:
            archive.extractall(root)
        except (zipfile.BadZipFile, OSError) as exc:
            raise DownloadError(
                "Descarga corrupta: no se pudo extraer el .zip."
            ) from exc
        mesh_files = sorted(
            p
            for p in root.rglob("*")
            if p.is_file() and p.suffix.lower() in MESH_EXTENSIONS
        )
        if not mesh_files:
            raise DownloadError(
                "Descarga corrupta: el .zip no contiene ninguna malla."
            )
        for mesh_file in mesh_files:
            _validate_single(mesh_file, mesh_file.suffix.lower())


def validate_mesh_file(path: Path, file_type: str) -> None:
    """RF-19/RF-20: valida la integridad; SI falla, ENTONCES DownloadError.

    `file_type` es la extensión del DESTINO (p. ej. `.stl` o `.zip`), porque el
    temporal `.partial` no conserva la extensión original.
    """
    ext = file_type.lower()
    if ext == ".zip":
        _validate_zip(path)
    else:
        _validate_single(path, ext)


async def fetch_and_validate(fetch: Callable[[Path], Awaitable[None]], dest: Path) -> Path:
    """Descarga a `.partial`, valida (trimesh) y solo entonces publica `dest`.

    - RF-18: SI se interrumpe, ENTONCES se descarta el parcial y el error se
      propaga (la cola marca la tarea `failed`; un reintento es posible).
    - RF-19: validación de integridad antes del renombrado atómico; `.zip` →
      extraer en temporal y validar cada malla.
    - RF-20: SI la validación falla, ENTONCES se elimina el parcial, se lanza
      DownloadError y la tarea queda fallida, pudiendo reintentarse.
    """
    dest = Path(dest)
    partial = partial_path(dest)
    file_type = dest.suffix.lower()
    dest.parent.mkdir(parents=True, exist_ok=True)

    try:
        await fetch(partial)
    except BaseException:  # interrupción/cancelación/fallo → RF-18
        partial.unlink(missing_ok=True)
        raise

    try:
        validate_mesh_file(partial, file_type)
    except BaseException:  # RF-20 → sin restos, error claro
        partial.unlink(missing_ok=True)
        raise

    partial.replace(dest)  # atómico: solo aparece si TODO es válido
    return dest


# ---------- T23 (M10): worker real de la cola ----------


def build_download_worker(
    adapter: BaseRepositoryAdapter, config: AppConfig
) -> Worker:
    """Worker real de descarga para `DownloadQueue.submit`.

    Secuencia (spec → plan M10):
    1. Nombre de archivo → RF-17 (URL o `formats`).
    2. `prepare_download_path` → RF-16 (raíz configurable + {Plataforma}/{Modelo}).
    3. `adapter.download` escribiendo el `.partial` con progreso → RF-15.
    4. `fetch_and_validate` → RF-18/RF-19/RF-20 (parcial descartado si falla,
       validación con `trimesh` y publicación atómica solo si todo está bien).
    5. Éxito → `task.path` con la ruta final.
    """

    async def worker(task: DownloadTask, report: ProgressReporter) -> None:
        model = task.model
        filename = download_filename(model)
        dest = prepare_download_path(config, model.platform, model.title, filename)

        async def fetch(partial: Path) -> None:
            await adapter.download(model, partial, on_progress=report)

        task.path = str(await fetch_and_validate(fetch, dest))

    return worker
