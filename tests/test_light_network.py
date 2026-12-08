# tests/test_light_network.py — T20 (M7): verificación de red ligera.
# RF-34: el sistema usa exclusivamente `httpx`/`gql`/`curl_cffi` para la red,
#        sin Playwright ni procesos de navegador externos.
# Hecho cuando: requirements.txt no incluye navegadores y `grep` lo confirma
# (aquí lo automatizo con análisis de líneas + AST sobre `src/`).
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
REQUIREMENTS = ROOT / "requirements.txt"

# Las 3 librerías de red admitidas por la spec (RF-34)
ALLOWED_NETWORK_ROOTS = {"httpx", "gql", "curl_cffi"}

# Navegadores / automatizadores de navegador prohibidos (tanto por línea en
# requirements como por importación en el código)
BROWSER_TOKENS = (
    "playwright",
    "selenium",
    "pyppeteer",
    "chromedriver",
    "geckodriver",
    "webdriver",
    "webengine",  # QtWebEngine = Chromium embebido
    "qtwebengine",
    "requests-html",
    "splash",
)

# Otras librerías de red que NO son las declaradas en la spec
FORBIDDEN_NETWORK_ROOTS = {"requests", "aiohttp", "httpx2", "urllib3"}
FORBIDDEN_NETWORK_PATHS = {"urllib.request", "http.client", "ftplib"}

# Procesos externos: la app no debe lanzar (navegadores ni nada) desde core/ui
PROCESS_ROOTS = {"subprocess"}
PROCESS_CALLS = {"system", "popen"}


def requirement_names() -> list[str]:
    """Nombres de paquete de requirements.txt (sin versión, en minúsculas)."""
    names = []
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        names.append(line.split("==", 1)[0].lower())
    return names


def source_files() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def imported_names() -> set[str]:
    """Todos los nombres importados por `src/` (raíz y ruta completa)."""
    names: set[str] = set()
    for path in source_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    names.add(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module)
    return names


def imports_network_or_browser_libs() -> set[str]:
    """Importaciones que son librerías de red conocidas (permitidas o no)."""
    known_roots = ALLOWED_NETWORK_ROOTS | FORBIDDEN_NETWORK_ROOTS | PROCESS_ROOTS
    found = set()
    for name in imported_names():
        root = name.split(".", 1)[0]
        lowered = name.lower()
        if root in known_roots or name in FORBIDDEN_NETWORK_PATHS:
            found.add(name)
        if "qtwebengine" in lowered:
            found.add(name)
    return found


# ---------- RF-34: requirements sin navegadores ----------


def test_requirements_contains_no_browser_packages():
    """Hecho cuando: `requirements.txt` NO incluye navegadores (grep limpio)."""
    offenders = [
        name
        for name in requirement_names()
        if any(token in name for token in BROWSER_TOKENS)
    ]
    assert not offenders, f"requirements.txt incluye navegadores: {offenders}"


def test_requirements_pins_the_three_allowed_network_libraries():
    """RF-34: las y SOLO las librerías declaradas están fijadas."""
    pinned = set(requirement_names())
    for lib in ALLOWED_NETWORK_ROOTS:
        assert lib in pinned, f"Falta {lib}== en requirements.txt (RF-34)"


# ---------- RF-34: código solo con httpx/gql/curl_cffi ----------


def test_source_network_imports_are_exactly_the_allowed_libraries():
    """`src/` solo importa red de httpx/gql/curl_cffi (nada de requests/urllib)."""
    network_imports = {
        name
        for name in imported_names()
        if name.split(".", 1)[0] in (ALLOWED_NETWORK_ROOTS | FORBIDDEN_NETWORK_ROOTS)
        or name in FORBIDDEN_NETWORK_PATHS
    }
    forbidden = {
        name
        for name in network_imports
        if name.split(".", 1)[0] not in ALLOWED_NETWORK_ROOTS
    }
    assert not forbidden, f"src/ usa librerías de red no declaradas: {forbidden}"


def test_source_never_imports_browsers_or_automation():
    """Sin Playwright ni QtWebEngine/Chromium en el código (RF-34)."""
    offenders = {
        name
        for name in imported_names()
        if any(token in name.lower() for token in BROWSER_TOKENS)
    }
    assert not offenders, f"src/ importa navegadores: {offenders}"


def test_source_imports_at_least_the_core_network_library():
    """Sanidad: la red real está efectivamente en httpx (no muerto de risa)."""
    roots = {name.split(".", 1)[0] for name in imported_names()}
    assert "httpx" in roots


# ---------- RF-34: sin procesos de navegador externos ----------


def test_source_launches_no_external_processes():
    """`src/` no usa subprocess/os.system → imposible lanzar un navegador."""
    assert not (imported_names() & PROCESS_ROOTS), "src/ importa subprocess"
    offenders = set()
    for path in source_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "os"
                    and node.func.attr in PROCESS_CALLS
                ):
                    offenders.add(f"{path.name}: os.{node.func.attr}")
    assert not offenders, f"Llamadas de proceso en src/: {offenders}"


def test_browser_libs_are_not_installed_in_the_project_venv():
    """Ni Playwright ni Selenium instalados en el entorno del proyecto."""
    from importlib import metadata  # noqa: PLC0415

    installed = {
        dist.metadata["Name"].lower().replace("_", "-")
        for dist in metadata.distributions()
        if dist.metadata and dist.metadata.get("Name")
    }
    forbidden = {"playwright", "selenium", "pyppeteer"}
    assert not (installed & forbidden), f"Navegador instalado: {installed & forbidden}"


def test_network_import_scan_agrees_with_the_spec():
    """Barrido conjunto: toda librería de red detectada pertenece al allows-set."""
    offending = {
        name
        for name in imports_network_or_browser_libs()
        if name.split(".", 1)[0] not in ALLOWED_NETWORK_ROOTS
    }
    # `urllib.parse` no es red (solo parseo) y no aparece en la lista
    assert not offending, f"Red no permitida detectada: {offending}"
