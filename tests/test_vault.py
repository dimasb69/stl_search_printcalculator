# tests/test_vault.py — T14 (M5): derivación de clave + Fernet roundtrip
# RF-21 (persistencia cifrada en el vault externo), RF-22 (cifrar antes de
# persistir) y RF-27 (nunca en claro ni en logs; autenticación del ciphertext).
from pathlib import Path

import pytest

from stlhub.core.errors import VaultError
from stlhub.core.vault import (
    ITERATIONS,
    SALT_SIZE,
    VAULT_FILENAME,
    decrypt_bytes,
    derive_key,
    encrypt_bytes,
    load_vault,
    save_vault,
    vault_path,
)

PASSWORD = "contraseña-maestra-de-prueba"


# ---------- Derivación de clave (PBKDF2HMAC / security.md) ----------


def test_derive_key_is_deterministic_with_same_salt():
    salt = b"0123456789abcdef"
    assert derive_key(PASSWORD, salt) == derive_key(PASSWORD, salt)


def test_derive_key_differs_with_different_salt():
    k1 = derive_key(PASSWORD, b"0123456789abcdef")
    k2 = derive_key(PASSWORD, b"fedcba9876543210")
    assert k1 != k2


def test_derive_key_differs_with_different_password():
    salt = b"0123456789abcdef"
    assert derive_key(PASSWORD, salt) != derive_key("otra", salt)


def test_derive_key_is_fernet_sized():
    """La clave derivada tiene el formato que exige Fernet (32B urlsafe-b64)."""
    key = derive_key(PASSWORD, b"0123456789abcdef")
    assert len(key) == 44  # 32 bytes en base64 urlsafe
    assert key.endswith(b"=")


def test_iterations_at_least_security_minimum():
    """security.md: PBKDF2HMAC SHA-256 con ≥100k iteraciones."""
    assert ITERATIONS >= 100_000


# ---------- RF-22: cifrado/descifrado roundtrip con Fernet ----------


def test_encrypt_decrypt_roundtrip_bytes():
    """RF-22: roundtrip exacto de bytes con la misma contraseña."""
    data = b"api_key=super-secreta-123"
    blob = encrypt_bytes(data, PASSWORD)
    assert decrypt_bytes(blob, PASSWORD) == data


def test_encrypt_decrypt_roundtrip_unicode_text():
    data = "secreto con acentos: ñ á é ✅".encode()
    assert decrypt_bytes(encrypt_bytes(data, PASSWORD), PASSWORD) == data


def test_each_encryption_uses_fresh_salt():
    """RF-22: dos cifrados del mismo dato → blobs distintos (salt aleatorio)."""
    data = b"mismo dato"
    blob1 = encrypt_bytes(data, PASSWORD)
    blob2 = encrypt_bytes(data, PASSWORD)
    assert blob1 != blob2
    assert blob1[:SALT_SIZE] != blob2[:SALT_SIZE]
    assert decrypt_bytes(blob1, PASSWORD) == data
    assert decrypt_bytes(blob2, PASSWORD) == data


def test_salt_is_prepended_to_blob():
    """Formato: salt(16B) || token Fernet — el salt viaja con el ciphertext."""
    data = b"datos"
    salt = b"0123456789abcdef"
    blob = encrypt_bytes(data, PASSWORD, salt=salt)
    assert blob[:SALT_SIZE] == salt  # salt como prefijo
    # el resto es un token Fernet (IV aleatorio → cifrado NO determinista)
    from cryptography.fernet import Fernet

    token = blob[SALT_SIZE:]
    assert Fernet(derive_key(PASSWORD, salt)).decrypt(token) == data
    assert decrypt_bytes(blob, PASSWORD) == data


# ---------- RF-21 / RF-27: nunca en claro ----------


def test_ciphertext_leaks_no_plaintext():
    """RF-22/RF-27: el ciphertext NO contiene el secreto (ni en claro ni b64)."""
    import base64

    secret = "mi-clave-super-secreta-para-buscar"
    blob = encrypt_bytes(secret.encode(), PASSWORD)
    assert secret.encode() not in blob
    assert base64.b64encode(secret.encode()) not in blob
    assert base64.urlsafe_b64encode(secret.encode()) not in blob


def test_error_messages_do_not_leak_password_or_secret():
    """RF-27: los mensajes de error no filtran la contraseña ni el contenido."""
    blob = encrypt_bytes(b"contenido-secreto", PASSWORD)
    with pytest.raises(VaultError) as wrong:
        decrypt_bytes(blob, "contraseña-equivocada")
    assert PASSWORD not in str(wrong.value)
    assert "contenido-secreto" not in str(wrong.value)
    assert "contraseña-equivocada" not in str(wrong.value)


def test_vault_file_name_is_external_enc():
    """RF-21: el vault es el archivo externo `stlhub_vault.enc` (security.md)."""
    path = vault_path()
    assert path.name == VAULT_FILENAME == "stlhub_vault.enc"
    assert path.is_absolute()
    assert "stlhub" in str(path).lower()


# ---------- RF-21: persistencia en archivo cifrado ----------


def test_save_and_load_vault_file_roundtrip(tmp_path):
    """RF-21: guardar → archivo cifrado en disco; cargar → dato original."""
    path = tmp_path / VAULT_FILENAME
    original = b'{"platform": "Cults3D", "api_key": "k-123"}'
    save_vault(path, original, PASSWORD)
    assert path.exists()
    assert original not in path.read_bytes()  # en disco NUNCA en claro
    assert load_vault(path, PASSWORD) == original


def test_save_vault_accepts_text(tmp_path):
    path = tmp_path / VAULT_FILENAME
    save_vault(path, "texto", PASSWORD)
    assert load_vault(path, PASSWORD) == b"texto"


def test_missing_vault_gives_clear_error(tmp_path):
    """Vault inexistente → mensaje claro (no un traceback crudo)."""
    with pytest.raises(VaultError) as excinfo:
        load_vault(tmp_path / "nope.enc", PASSWORD)
    assert excinfo.value.user_message


def test_corrupt_vault_gives_clear_error_without_partial_decrypt(tmp_path):
    """security.md: vault corrupto → mensaje claro, sin descifrar parcialmente."""
    path = tmp_path / VAULT_FILENAME
    save_vault(path, b"datos importantes", PASSWORD)
    raw = bytearray(path.read_bytes())
    raw[-1] ^= 0xFF  # altera el token → el HMAC de Fernet debe rechazarlo
    path.write_bytes(bytes(raw))
    with pytest.raises(VaultError) as excinfo:
        load_vault(path, PASSWORD)
    assert "datos importantes" not in str(excinfo.value)
    assert excinfo.value.user_message


def test_truncated_vault_rejected(tmp_path):
    path = tmp_path / VAULT_FILENAME
    path.write_bytes(b"ab")  # más corto que el salt
    with pytest.raises(VaultError):
        load_vault(path, PASSWORD)


def test_empty_vault_file_rejected(tmp_path):
    path = tmp_path / VAULT_FILENAME
    path.write_bytes(b"")
    with pytest.raises(VaultError):
        load_vault(path, PASSWORD)


def test_wrong_password_cannot_read_saved_vault(tmp_path):
    """RF-21: con otra contraseña NO se obtiene el contenido."""
    path = tmp_path / VAULT_FILENAME
    save_vault(path, b"secretisimo", PASSWORD)
    with pytest.raises(VaultError):
        load_vault(path, "otra-contraseña")


def test_save_vault_creates_parent_dirs(tmp_path):
    path = tmp_path / "sub" / "dir" / VAULT_FILENAME
    save_vault(path, b"x", PASSWORD)
    assert path.exists()


def test_path_argument_is_untouched_on_failure(tmp_path):
    """Un fallo de descifrado no modifica ni deja restos del fichero."""
    path = tmp_path / VAULT_FILENAME
    save_vault(path, b"original", PASSWORD)
    before = path.read_bytes()
    with pytest.raises(VaultError):
        load_vault(path, "mala")
    assert path.read_bytes() == before
    assert isinstance(path, Path)
