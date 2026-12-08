# tests/test_adapters_base.py — T5 (M2): BaseRepositoryAdapter + modos
# RF-1 (tres modos), RF-2 (capacidad declarada), RF-3 (autenticado),
# RF-4 (invitado), RF-5 (auto-omisión + notificación).
from pathlib import Path

import pytest

from stlhub.core.adapters.base import (
    MODES,
    BaseRepositoryAdapter,
    has_credentials,
    select_mode,
    skip_message,
)
from stlhub.core.models import Credentials, Model3D, Page, PlatformCapability

GUEST_CAP = PlatformCapability(
    platform="Printables",
    requires_auth=False,
    allows_guest=True,
    auth_kind="none",
)
AUTH_CAP = PlatformCapability(
    platform="Cults3D",
    requires_auth=True,
    allows_guest=False,
    auth_kind="api_key",
)
LIMITED_CAP = PlatformCapability(
    platform="MakerWorld",
    requires_auth=False,
    allows_guest=True,
    auth_kind="token",
)


class FakeAdapter(BaseRepositoryAdapter):
    """Doble de prueba concreto (sin red)."""

    def __init__(self, capability: PlatformCapability) -> None:
        self._capability = capability

    @property
    def capability(self) -> PlatformCapability:
        return self._capability

    async def search(self, query: str, page: int) -> Page:
        return Page(items=[], page=page, page_size=24, total=0, has_next=False)

    async def download(self, model: Model3D, dest: Path) -> Path:
        return dest


def creds(**kwargs) -> Credentials:
    return Credentials(platform=kwargs.pop("platform", "X"), **kwargs)


# ---------- RF-1: tres modos ----------


def test_three_modes_are_defined():
    """RF-1: el sistema expone exactamente tres modos."""
    assert set(MODES) == {"authenticated", "guest", "skip"}


def test_mode_always_one_of_three():
    """RF-1: la selección siempre devuelve uno de los tres modos."""
    for capability in (GUEST_CAP, AUTH_CAP, LIMITED_CAP):
        for credentials in (None, creds(api_key="k"), creds()):
            mode = select_mode(capability, credentials)
            assert mode in MODES


def test_base_adapter_is_abstract():
    """RF-1: BaseRepositoryAdapter no se instancia sin implementar search/download."""
    with pytest.raises(TypeError):
        BaseRepositoryAdapter()  # type: ignore[abstract]


# ---------- RF-2: capacidad declarada y usada ----------


def test_adapter_exposes_capability():
    """RF-2: cada adaptador declara su capacidad."""
    adapter = FakeAdapter(GUEST_CAP)
    assert adapter.capability.platform == "Printables"
    assert adapter.capability.requires_auth is False


def test_selection_uses_declared_capability():
    """RF-2: el sistema usa la capacidad declarada para elegir el modo."""
    # Misma ausencia de credenciales, distinta capacidad → distinto modo
    assert select_mode(GUEST_CAP, None) == "guest"
    assert select_mode(AUTH_CAP, None) == "skip"


# ---------- RF-3: con credenciales → autenticado ----------


def test_credentials_select_authenticated_mode():
    """RF-3: con credenciales para la plataforma → modo autenticado."""
    assert select_mode(GUEST_CAP, creds(api_key="secret")) == "authenticated"
    assert select_mode(AUTH_CAP, creds(token="t")) == "authenticated"
    assert select_mode(AUTH_CAP, creds(username="u", password="p")) == "authenticated"


def test_has_credentials_true_when_any_secret_set():
    """RF-3: 'hay credenciales' = algún campo secreto presente."""
    assert has_credentials(creds(api_key="k")) is True
    assert has_credentials(creds(password="p")) is True


# ---------- RF-4: sin credenciales + permite invitado → invitado ----------


def test_guest_mode_without_credentials():
    """RF-4: sin credenciales y capacidad anónima → modo invitado."""
    assert select_mode(GUEST_CAP, None) == "guest"
    assert select_mode(GUEST_CAP, creds()) == "guest"  # credenciales vacías = sin credenciales
    assert select_mode(LIMITED_CAP, None) == "guest"


# ---------- RF-5: requiere auth y sin credenciales → auto-omisión ----------


def test_skip_mode_when_auth_required_and_no_credentials():
    """RF-5: requiere-auth sin credenciales → auto-omisión, SIN excepción."""
    mode = select_mode(AUTH_CAP, None)
    assert mode == "skip"
    assert select_mode(AUTH_CAP, creds()) == "skip"


def test_skip_is_controlled_no_error():
    """RF-5: la omisión es controlada (no lanza; la app continúa)."""
    try:
        mode = select_mode(AUTH_CAP, None)
    except Exception as exc:  # pragma: no cover
        pytest.fail(f"la omisión debe ser sin error, lanzó {exc!r}")
    assert mode == "skip"


def test_skip_carries_status_bar_notification():
    """RF-5: la omisión se notifica en la barra de estado (mensaje en español)."""
    notice = skip_message(AUTH_CAP)
    assert notice is not None
    assert "Cults3D" in notice
    assert notice.strip()


def test_no_skip_message_for_guest_mode():
    """RF-5: no hay aviso de omisión si la plataforma puede operar como invitado."""
    assert skip_message(GUEST_CAP) is None
