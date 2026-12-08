# src/stlhub/core/vault.py — vault de credenciales cifrado (spec 001)
# RF-21: credenciales solo en `stlhub_vault.enc` cifrado (o keyring), nunca
#        en claro ni embebidas en el código.
# RF-22: cifrar ANTES de persistir (Fernet = AES-128-CBC + HMAC autenticado).
# RF-27: jamás registrar en logs ni mostrar en claro; errores sin secretos.
# Derivación: PBKDF2HMAC (SHA-256, ≥100k iteraciones) — security.md.
# Formato del archivo: salt(16B) || token(Fernet) — el token ya incluye IV+HMAC.
import base64
import json
import secrets
from pathlib import Path

import keyring
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from platformdirs import user_data_dir

from stlhub.core.adapters.base import BaseRepositoryAdapter, select_mode
from stlhub.core.errors import AuthRejectedError, AuthRequiredError, VaultError
from stlhub.core.models import Credentials

APP_NAME = "stlhub"
VAULT_FILENAME = "stlhub_vault.enc"
ITERATIONS = 260_000  # security.md: ≥100k iteraciones (SHA-256)
SALT_SIZE = 16
_KEY_LENGTH = 32


def vault_path() -> Path:
    """RF-21: ruta del archivo externo `stlhub_vault.enc` (platformdirs)."""
    return Path(user_data_dir(APP_NAME)) / VAULT_FILENAME


def derive_key(
    password: str | bytes, salt: bytes, iterations: int = ITERATIONS
) -> bytes:
    """Deriva la clave Fernet desde la contraseña maestra (PBKDF2HMAC).

    Devuelve 32 bytes codificados en base64 urlsafe (formato que exige Fernet).
    El salt hace que la misma contraseña produzca claves distintas.
    """
    pw = password.encode("utf-8") if isinstance(password, str) else password
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=_KEY_LENGTH,
        salt=salt,
        iterations=iterations,
    )
    return base64.urlsafe_b64encode(kdf.derive(pw))


def encrypt_bytes(
    data: bytes,
    password: str | bytes,
    *,
    salt: bytes | None = None,
    iterations: int = ITERATIONS,
) -> bytes:
    """RF-22: cifra `data` → `salt(16B) || token(Fernet)` (autenticado con HMAC)."""
    if salt is None:
        salt = secrets.token_bytes(SALT_SIZE)
    key = derive_key(password, salt, iterations)
    return salt + Fernet(key).encrypt(data)


def decrypt_bytes(blob: bytes, password: str | bytes) -> bytes:
    """RF-21/RF-27: descifra; contraseña incorrecta o dañado → VaultError.

    Nunca devuelve datos parciales: Fernet verifica el HMAC antes de entregar.
    """
    if len(blob) <= SALT_SIZE:
        raise VaultError("El vault está vacío o dañado; no se ha descifrado nada.")
    salt, token = blob[:SALT_SIZE], blob[SALT_SIZE:]
    key = derive_key(password, salt)
    try:
        return Fernet(key).decrypt(token)
    except InvalidToken as exc:
        raise VaultError(
            "Contraseña incorrecta o vault dañado; no se ha descifrado nada."
        ) from exc


def save_vault(path: Path, data: bytes | str, password: str | bytes) -> Path:
    """RF-21/RF-22: cifra y persiste en `path` (crea directorios si faltan)."""
    plaintext = data.encode("utf-8") if isinstance(data, str) else data
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encrypt_bytes(plaintext, password))
    return path


def load_vault(path: Path, password: str | bytes) -> bytes:
    """RF-21: lee y descifra el vault; errores claros, sin contenido en el mensaje."""
    path = Path(path)
    if not path.exists():
        raise VaultError(f"No existe el vault «{path.name}» todavía.")
    blob = path.read_bytes()
    if not blob:
        raise VaultError("El vault está vacío o dañado; no se ha descifrado nada.")
    return decrypt_bytes(blob, password)


# ---------- RF-26: llavero del SO con fallback a contraseña maestra ----------

KEYRING_SERVICE = APP_NAME
KEYRING_ACCOUNT = "master-password"


def keyring_set(password: str, *, keyring_backend: object | None = None) -> bool:
    """RF-26: guarda la contraseña maestra en el llavero; False si no hay SO llavero."""
    backend = keyring_backend if keyring_backend is not None else keyring
    try:
        backend.set_password(KEYRING_SERVICE, KEYRING_ACCOUNT, password)
        return True
    except Exception:  # noqa: BLE001 — sin llavero disponible → fallback
        return False


def keyring_get(*, keyring_backend: object | None = None) -> str | None:
    """RF-26: obtiene la contraseña del llavero; None si el SO no ofrece llavero."""
    backend = keyring_backend if keyring_backend is not None else keyring
    try:
        return backend.get_password(KEYRING_SERVICE, KEYRING_ACCOUNT)
    except Exception:  # noqa: BLE001 — SecretService ausente/roto → fallback
        return None


# ---------- RF-23 / RF-24: probar conexión ----------


async def test_connection(
    adapter: BaseRepositoryAdapter, credentials: Credentials | None
) -> bool:
    """RF-23: verifica credenciales según la capacidad declarada del adaptador.

    - Exige-auth sin credenciales → AuthRequiredError (nada que probar).
    - Una llamada ligera con las credenciales puestas; si el adaptador devuelve
      resultados → True (verifica).
    - SI rechaza las credenciales (401/403 → AuthRejectedError), ENTONCES False
      (RF-24: inválidas/caducadas → no se guardan y se piden de nuevo).
    - Errores de red → se propagan (RF-32, la prueba no puede decidir).
    """
    capability = adapter.capability
    if select_mode(capability, credentials) == "skip":
        raise AuthRequiredError(
            f"«{capability.platform}» requiere credenciales para probar la conexión."
        )
    try:
        await adapter.search("connection test", 1)  # llamada ligera
    except AuthRejectedError:
        return False
    return True


class VaultSession:
    """Sesión del vault: desbloqueo (RF-26) y credenciales en memoria (RF-21)."""

    def __init__(
        self,
        path: Path | None = None,
        keyring_backend: object | None = None,
    ) -> None:
        self.path = Path(path) if path is not None else vault_path()
        self._keyring_backend = keyring_backend
        self._password: str | None = None
        self._credentials: dict[str, dict] = {}

    @property
    def unlocked(self) -> bool:
        return self._password is not None

    def unlock(self, password: str | None = None) -> str:
        """RF-26: desbloquea la bóveda.

        - Con `password` → modo contraseña maestra.
        - Sin `password` → intenta el llavero; si el SO no ofrece llavero,
          ENTONCES pide la contraseña maestra (VaultError con mensaje claro).
        Devuelve el origen usado: "password" | "keyring".
        """
        source = "password"
        if password is None:
            password = keyring_get(keyring_backend=self._keyring_backend)
            if password is None:
                raise VaultError(
                    "Introduce la contraseña maestra para abrir la bóveda."
                )
            source = "keyring"

        if self.path.exists():
            data = load_vault(self.path, password)
        else:
            data = b"{}"
            save_vault(self.path, data, password)  # primera ejecución

        try:
            self._credentials = json.loads(data.decode("utf-8")) if data else {}
        except ValueError as exc:
            raise VaultError(
                "El vault está dañado; no se ha descifrado nada."
            ) from exc
        self._password = password
        return source

    def get_credentials(self, platform: str) -> Credentials | None:
        raw = self._credentials.get(platform)
        if not raw:
            return None
        return Credentials.model_validate(raw)

    def set_credentials(self, credentials: Credentials) -> None:
        """RF-21: persiste cifrado; el contenido en memoria se re-sobrescribe."""
        if self._password is None:
            raise VaultError("La bóveda está bloqueada; introduce la contraseña.")
        self._credentials[credentials.platform] = credentials.model_dump()
        self._persist()

    async def set_credentials_if_valid(
        self, adapter: BaseRepositoryAdapter, credentials: Credentials
    ) -> bool:
        """RF-23/RF-24: probar conexión ANTES de guardar.

        SI el adaptador rechaza las credenciales, ENTONCES AuthRejectedError
        (error para la UI) y NO se guardan; las previas quedan intactas.
        """
        if not await test_connection(adapter, credentials):
            raise AuthRejectedError(
                f"Credenciales inválidas o caducadas para "
                f"«{credentials.platform}». Introdúcelas de nuevo."
            )
        self.set_credentials(credentials)
        return True

    def lock(self) -> None:
        """RF-27: borra secretos de la sesión (mejor esfuerzo en memoria)."""
        self._credentials.clear()
        self._password = None

    def _persist(self) -> None:
        assert self._password is not None
        save_vault(
            self.path,
            json.dumps(self._credentials, ensure_ascii=False),
            self._password,
        )
