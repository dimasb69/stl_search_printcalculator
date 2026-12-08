# tests/test_keyring_and_connection.py — T15 (M5): keyring con fallback +
# «probar conexión».
# RF-26 (keyring → fallback a contraseña maestra), RF-23 (probar conexión según
# capacidad declarada) y RF-24 (credenciales inválidas → error, no se guardan).
import asyncio
import json

import httpx
import keyring.errors
import pytest

from stlhub.core.adapters.base import BaseRepositoryAdapter
from stlhub.core.adapters.thingiverse import ThingiverseAdapter
from stlhub.core.errors import (
    AuthRejectedError,
    AuthRequiredError,
    NetworkError,
    VaultError,
)
from stlhub.core.models import Credentials, Model3D, Page, PlatformCapability
from stlhub.core.vault import (
    VAULT_FILENAME,
    VaultSession,
    keyring_get,
    keyring_set,
    save_vault,
)
from stlhub.core.vault import test_connection as probe_connection  # evitar colecta pytest

PASSWORD = "maestra-123"


class FakeKeyring:
    """Llavero funcional en memoria (doble de prueba)."""

    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, account: str) -> str | None:
        return self.store.get((service, account))

    def set_password(self, service: str, account: str, password: str) -> None:
        self.store[(service, account)] = password


class BrokenKeyring:
    """SO sin llavero disponible (SecretService ausente)."""

    def get_password(self, service: str, account: str) -> str | None:
        raise keyring.errors.NoKeyringError("no backend")

    def set_password(self, service: str, account: str, password: str) -> None:
        raise keyring.errors.NoKeyringError("no backend")


class FakeAdapter(BaseRepositoryAdapter):
    """Adaptador cuyo `search` simula la prueba de conexión (llamada ligera)."""

    def __init__(
        self,
        platform: str = "Printables",
        *,
        requires_auth: bool = False,
        allows_guest: bool = True,
        outcome: str = "ok",
    ) -> None:
        self._platform = platform
        self._requires_auth = requires_auth
        self._allows_guest = allows_guest
        self.outcome = outcome
        self.calls = 0

    @property
    def capability(self) -> PlatformCapability:
        return PlatformCapability(
            platform=self._platform,
            requires_auth=self._requires_auth,
            allows_guest=self._allows_guest,
            auth_kind="api_key",
        )

    async def search(self, query: str, page: int) -> Page:
        self.calls += 1
        if self.outcome == "rejected":
            raise AuthRejectedError(
                f"Credenciales rechazadas por «{self._platform}» (HTTP 401)."
            )
        if self.outcome == "network":
            raise NetworkError("Sin conexión a internet.")
        return Page(items=[], page=page, page_size=24, total=0, has_next=False)

    async def download(self, model: Model3D, dest):  # noqa: ANN001, ANN201
        raise NotImplementedError


def make_session(tmp_path, backend) -> VaultSession:
    return VaultSession(path=tmp_path / VAULT_FILENAME, keyring_backend=backend)


# ---------- RF-26: keyring con fallback a contraseña maestra ----------


def test_keyring_roundtrip_stores_master_password():
    """RF-26: DONDE hay llavero, lo usa — guardar/obtener la contraseña."""
    backend = FakeKeyring()
    assert keyring_set(PASSWORD, keyring_backend=backend) is True
    assert keyring_get(keyring_backend=backend) == PASSWORD


def test_keyring_set_fails_gracefully_without_backend():
    """RF-26: SI el SO no ofrece llavero, ENTONCES no revienta (False)."""
    assert keyring_set(PASSWORD, keyring_backend=BrokenKeyring()) is False


def test_keyring_get_returns_none_without_backend():
    """RF-26: sin llavero → None (señal para recurrir a la contraseña maestra)."""
    assert keyring_get(keyring_backend=BrokenKeyring()) is None


def test_unlock_prefers_keyring_secret(tmp_path):
    """RF-26: DONDE keyring, EL SISTEMA obtiene la contraseña del llavero."""
    path = tmp_path / VAULT_FILENAME
    stored = {"Printables": {"platform": "Printables", "api_key": "k"}}
    save_vault(path, json.dumps(stored), PASSWORD)
    backend = FakeKeyring()
    keyring_set(PASSWORD, keyring_backend=backend)

    session = make_session(tmp_path, backend)
    source = session.unlock()  # sin pedir contraseña a nadie
    assert source == "keyring"
    assert session.get_credentials("Printables") is not None


def test_unlock_falls_back_to_master_password(tmp_path):
    """RF-26: SI el SO no ofrece llavero, ENTONCES pide la contraseña maestra."""
    path = tmp_path / VAULT_FILENAME
    save_vault(path, b"{}", PASSWORD)

    session = make_session(tmp_path, BrokenKeyring())
    with pytest.raises(VaultError) as excinfo:  # señal clara para la UI
        session.unlock()
    assert "contraseña maestra" in str(excinfo.value).lower()
    # con la contraseña maestra → modo password
    assert session.unlock(PASSWORD) == "password"


def test_unlock_with_wrong_master_password(tmp_path):
    session = make_session(tmp_path, FakeKeyring())
    session.unlock(PASSWORD)  # crea bóveda nueva
    other = make_session(tmp_path, FakeKeyring())
    with pytest.raises(VaultError):
        other.unlock("contraseña-mala")
    assert not other.unlocked


def test_first_run_creates_encrypted_vault_and_persists(tmp_path):
    """RF-21/RF-26: primera apertura → set_credentials persiste cifrado."""
    session = make_session(tmp_path, FakeKeyring())
    session.unlock(PASSWORD)
    assert session.get_credentials("Cults3D") is None

    creds = Credentials(platform="Cults3D", api_key="super-secreta")
    session.set_credentials(creds)

    raw = session.path.read_bytes()
    assert b"super-secreta" not in raw  # nunca en claro en disco

    reopened = make_session(tmp_path, FakeKeyring())
    reopened.unlock(PASSWORD)
    assert reopened.get_credentials("Cults3D").api_key == "super-secreta"


def test_lock_clears_secrets_from_memory(tmp_path):
    session = make_session(tmp_path, FakeKeyring())
    session.unlock(PASSWORD)
    session.set_credentials(credentials := Credentials(platform="P", api_key="k"))
    assert credentials.platform == "P"
    session.lock()
    assert not session.unlocked
    assert session.get_credentials("P") is None


# ---------- RF-23: probar conexión según capacidad declarada ----------


def test_connection_ok_returns_true():
    """RF-23: llamada ligera con las credenciales → True si verifica."""
    adapter = FakeAdapter("Printables", outcome="ok")
    creds = Credentials(platform="Printables", api_key="k")
    assert asyncio.run(probe_connection(adapter, creds)) is True
    assert adapter.calls == 1  # exactamente una llamada ligera


def test_connection_invalid_credentials_return_false():
    """RF-24: credenciales rechazadas (401) → False (no válidas)."""
    adapter = FakeAdapter("Printables", outcome="rejected")
    creds = Credentials(platform="Printables", api_key="caducada")
    assert asyncio.run(probe_connection(adapter, creds)) is False


def test_connection_requires_credentials_on_auth_platform():
    """RF-23: plataforma que exige auth sin credenciales → error claro."""
    adapter = FakeAdapter("Cults3D", requires_auth=True, allows_guest=False)
    with pytest.raises(AuthRequiredError) as excinfo:
        asyncio.run(probe_connection(adapter, None))
    assert excinfo.value.user_message
    assert adapter.calls == 0  # no se gastó petición inútil


def test_connection_network_error_propagates():
    """RF-32: sin conexión la prueba no puede decidir → error claro."""
    adapter = FakeAdapter("Printables", outcome="network")
    creds = Credentials(platform="Printables", api_key="k")
    with pytest.raises(NetworkError):
        asyncio.run(probe_connection(adapter, creds))


def test_connection_guest_platform_without_credentials():
    """Capacidad invitado: probar conexión sin credenciales también funciona."""
    adapter = FakeAdapter("Thingiverse", outcome="ok")
    assert asyncio.run(probe_connection(adapter, None)) is True
    assert adapter.calls == 1


def test_real_adapter_raises_auth_rejected_on_401():
    """RF-23/RF-24: el adaptador HTTP distingue 401/403 (auth) de otros 5xx."""
    import httpx

    from stlhub.core.adapters.printables import PrintablesAdapter

    adapter = PrintablesAdapter(
        credentials=Credentials(platform="Printables", api_key="bad"),
        transport=httpx.MockTransport(lambda request: httpx.Response(401)),
    )
    with pytest.raises(AuthRejectedError):
        asyncio.run(adapter.search("q", 1))


# ---------- RF-24: inválidas → error y NO se guardan ----------


def test_set_credentials_if_valid_saves_when_ok(tmp_path):
    """RF-23: si la prueba pasa, las credenciales se guardan."""
    session = make_session(tmp_path, FakeKeyring())
    session.unlock(PASSWORD)
    adapter = FakeAdapter("Printables", outcome="ok")
    creds = Credentials(platform="Printables", api_key="k")
    saved = asyncio.run(session.set_credentials_if_valid(adapter, creds))
    assert saved is True
    assert session.get_credentials("Printables").api_key == "k"


def test_set_credentials_if_valid_rejects_and_does_not_save(tmp_path):
    """RF-24: SI inválidas, ENTONCES error, NO se guarda y se pide re-ingresar."""
    session = make_session(tmp_path, FakeKeyring())
    session.unlock(PASSWORD)
    adapter = FakeAdapter("Printables", outcome="rejected")
    creds = Credentials(platform="Printables", api_key="caducada")

    with pytest.raises(AuthRejectedError) as excinfo:
        asyncio.run(session.set_credentials_if_valid(adapter, creds))
    assert "re-ingresar" in excinfo.value.user_message or "inválida" in excinfo.value.user_message
    assert session.get_credentials("Printables") is None  # NO se guardaron


def test_rejected_credentials_keep_previous_valid_one(tmp_path):
    """RF-24: un intento inválido NO pisa las credenciales válidas previas."""
    session = make_session(tmp_path, FakeKeyring())
    session.unlock(PASSWORD)
    session.set_credentials(Credentials(platform="Printables", api_key="buena"))

    adapter = FakeAdapter("Printables", outcome="rejected")
    with pytest.raises(AuthRejectedError):
        asyncio.run(
            session.set_credentials_if_valid(
                adapter, Credentials(platform="Printables", api_key="mala")
            )
        )
    assert session.get_credentials("Printables").api_key == "buena"  # intactas


# ---------- T32 (C3): Thingiverse verifica el token ANTES de guardar (RF-38) ----------

# Cuerpo MEDIDO en vivo (sondeo T24/T31, plan §7): gate del token ausente.
THINGIVERSE_401_BODY = {
    "error": "Unauthorized access. No authentication was provided.",
    "code": 401,
    "type": "NO_TOKEN_PROVIDED",
}


def test_thingiverse_rejected_token_is_not_saved(tmp_path):
    """RF-38 (T32): el token que Thingiverse rechaza (401) NO se guarda.

    Flujo real con el adaptador REAL (`auth_kind="token"`): primero la llamada
    ligera de `vault.test_connection` devuelve False y luego
    `VaultSession.set_credentials_if_valid` lanza `AuthRejectedError` sin
    persistir nada (RF-23/RF-24).
    """
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(401, json=THINGIVERSE_401_BODY)

    session = make_session(tmp_path, FakeKeyring())
    session.unlock(PASSWORD)
    creds = Credentials(platform="Thingiverse", token="caducada")
    adapter = ThingiverseAdapter(
        credentials=creds, transport=httpx.MockTransport(handler)
    )

    # la verificación SÍ envía el token y el booleano es False
    assert asyncio.run(probe_connection(adapter, creds)) is False
    assert requests[0].headers.get("authorization") == "Bearer caducada"

    with pytest.raises(AuthRejectedError):
        asyncio.run(session.set_credentials_if_valid(adapter, creds))
    assert session.get_credentials("Thingiverse") is None  # NO se guardó


def test_thingiverse_valid_token_is_saved(tmp_path):
    """RF-38 (T32): si Thingiverse acepta el token (200) → se guarda en `token`."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"hits": []})

    session = make_session(tmp_path, FakeKeyring())
    session.unlock(PASSWORD)
    creds = Credentials(platform="Thingiverse", token="buena")
    adapter = ThingiverseAdapter(
        credentials=creds, transport=httpx.MockTransport(handler)
    )

    saved = asyncio.run(session.set_credentials_if_valid(adapter, creds))
    assert saved is True
    assert asyncio.run(probe_connection(adapter, creds)) is True  # el booleano
    stored = session.get_credentials("Thingiverse")
    assert stored is not None
    assert stored.token == "buena"  # en el campo `token` (RF-37/RF-38)
