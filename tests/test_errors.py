# tests/test_errors.py — T4 (M1): errores de red/plataforma (RF-32)
import pytest

from stlhub.core.errors import (
    AuthRequiredError,
    DownloadError,
    NetworkError,
    PlatformError,
    RateLimitError,
    StlHubError,
)


def test_base_error_carries_user_message():
    """RF-32: todo error expone un mensaje claro para la UI (user_message)."""
    err = StlHubError("No se pudo conectar con la plataforma.")
    assert err.user_message == "No se pudo conectar con la plataforma."
    assert str(err) == err.user_message


def test_network_error_is_stlhub_error():
    """RF-32: los errores de red son StlHubError → se capturan de forma uniforme."""
    assert issubclass(NetworkError, StlHubError)
    err = NetworkError("Sin conexión a internet.")
    assert isinstance(err, StlHubError)
    assert err.user_message  # mensaje no vacío


def test_rate_limit_error_degrades_to_network_error():
    """RF-7/RF-32: rate-limit es un caso de red (omisión controlada)."""
    assert issubclass(RateLimitError, NetworkError)


def test_platform_and_auth_errors():
    """RF-32: error de plataforma y de autenticación con mensaje claro."""
    p = PlatformError("Cults3D no responde ahora mismo.")
    assert isinstance(p, StlHubError)
    a = AuthRequiredError("Falta configurar credenciales de Creality Cloud.")
    assert isinstance(a, PlatformError)
    assert "credenciales" in a.user_message


def test_download_error():
    """RF-32/RF-20: error de descarga con mensaje para el gestor."""
    d = DownloadError("La descarga falló: malla corrupta.")
    assert isinstance(d, StlHubError)
    assert d.user_message


def test_controlled_degradation_pattern():
    """RF-32: capturar StlHubError evita el cierre inesperado (degradación)."""

    def simulated_platform_call():
        raise NetworkError("Thingiverse no responde.")

    try:
        simulated_platform_call()
    except StlHubError as exc:  # la app sigue viva
        message = exc.user_message
    assert message == "Thingiverse no responde."


def test_error_with_optional_detail():
    """El detalle técnico es opcional; el mensaje de usuario siempre existe."""
    err = NetworkError("Fallo de red.", detail="HTTP 503 from api")
    assert err.detail == "HTTP 503 from api"
    assert err.user_message == "Fallo de red."


def test_user_message_is_spanish_not_empty():
    """RF-32: mensajes claros, en español (constitución nº 6) y no vacíos."""
    for cls in (NetworkError, RateLimitError, PlatformError, DownloadError):
        err = cls("Mensaje de error en español.")
        assert err.user_message.strip()
        assert err.user_message == "Mensaje de error en español."
        with pytest.raises(StlHubError):  # siempre capturable de forma uniforme
            raise err
