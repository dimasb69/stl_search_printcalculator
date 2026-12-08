# src/stlhub/core/errors.py — errores de red/plataforma (spec 001, RF-32, RF-7)
# Degradación controlada: todo error lleva un `user_message` claro en español
# para la barra de estado; la app nunca cierra de forma inesperada.
from typing import Any


class StlHubError(Exception):
    """Base de todos los errores capturables por la app (RF-32)."""

    def __init__(self, user_message: str, detail: str | None = None) -> None:
        self.user_message: str = user_message
        self.detail: str | None = detail
        super().__init__(user_message)

    def __str__(self) -> str:
        return self.user_message


class NetworkError(StlHubError):
    """Sin conexión, timeout o fallo de transporte (RF-31, RF-32)."""

    def __init__(self, user_message: str, detail: str | None = None) -> None:
        super().__init__(user_message, detail)


class RateLimitError(NetworkError):
    """Rate-limit de una plataforma → omisión controlada (RF-7)."""


class PlatformError(StlHubError):
    """La plataforma falla o cambia de API → degradación (RF-7, RF-32)."""


class AuthRequiredError(PlatformError):
    """Requiere credenciales no configuradas → auto-omisión (RF-5)."""


class AuthRejectedError(PlatformError):
    """Credenciales inválidas o caducadas (401/403) → RF-24: error y re-ingreso."""


class DownloadError(StlHubError):
    """Fallo de descarga o validación de malla (RF-18, RF-20)."""


class ConfigError(StlHubError):
    """Ajustes ilegibles o inválidos (RF-25, RF-32)."""


class VaultError(StlHubError):
    """Vault inexistente, corrupto o contraseña incorrecta (RF-21, RF-27).

    Nunca incluye en el mensaje la contraseña ni el contenido descifrado.
    """


def to_user_message(exc: Any) -> str:
    """Devuelve un mensaje mostrable para cualquier excepción (RF-32).

    Los StlHubError aportan su mensaje en español; el resto se traduce a un
    mensaje genérico sin filtrar trazas ni secretos a la UI.
    """
    if isinstance(exc, StlHubError):
        return exc.user_message
    return "Se produjo un error inesperado. La operación se ha cancelado."
