# tests/test_vault_and_navigation.py — T18 (M6): Bóveda/Configuración +
# navegación entre las vistas (enmienda C8: DOS vistas).
# RF-30 (enmienda C8): el sistema ofrece Explorador unificado y
#        Bóveda/Configuración — navegables. La vista Descargas se dio de baja.
# Qt offscreen (tests/conftest.py).
from stlhub.ui.app import MainWindow, build_window, create_application
from stlhub.ui.views.explorer import ExplorerView
from stlhub.ui.views.vault_view import VaultView


def make_window() -> MainWindow:
    create_application()  # QApplication única (offscreen)
    return build_window()


# ---------- RF-30 (enmienda C8): dos vistas ----------


def test_main_window_offers_exactly_the_two_spec_views():
    """RF-30 (C8): Explorador unificado + Bóveda/Configuración navegables."""
    window = make_window()
    assert window.view_names() == ("explorer", "vault")
    assert isinstance(window.explorer_view, ExplorerView)
    assert isinstance(window.vault_view, VaultView)
    assert not hasattr(window, "downloads_view")  # vista dada de baja (C8)
    assert window.stack().count() == 2  # las dos montadas


def test_default_view_is_explorer_and_title_kept():
    window = make_window()
    assert window.current_view_name() == "explorer"
    assert window.current_view() is window.explorer_view
    assert window.windowTitle() == "STL-Hub Unified"  # regresión T16


def test_navigation_buttons_exist_in_spanish():
    window = make_window()
    buttons = window.nav_buttons()
    assert set(buttons) == {"explorer", "vault"}  # C8: sin «Descargas»
    assert buttons["explorer"].text() == "Explorador"
    assert buttons["vault"].text() == "Bóveda / Configuración"


def test_switch_view_changes_the_visible_view():
    window = make_window()
    window.switch_view("vault")
    assert window.current_view_name() == "vault"
    assert window.current_view() is window.vault_view

    window.switch_view("explorer")
    assert window.current_view() is window.explorer_view


def test_clicking_nav_buttons_navigates():
    window = make_window()
    window.nav_buttons()["vault"].click()
    assert window.current_view_name() == "vault"
    window.nav_buttons()["explorer"].click()
    assert window.current_view_name() == "explorer"


def test_unknown_view_name_is_rejected_clearly():
    import pytest

    window = make_window()
    with pytest.raises(ValueError) as excinfo:
        window.switch_view("no-existe")
    assert "no-existe" in str(excinfo.value)


# ---------- RF-30: vista Bóveda/Configuración ----------


def test_vault_view_has_credentials_form_with_hidden_secret():
    create_application()
    from PySide6.QtWidgets import QLineEdit

    view = VaultView()
    assert view.platform()  # campo de plataforma editable
    assert isinstance(view.secret_field, QLineEdit)
    assert view.secret_field.echoMode() == QLineEdit.EchoMode.Password  # nunca a la vista
    assert view.save_button.text() == "Guardar credenciales"
    assert view.test_button.text() == "Probar conexión"


def test_save_button_emits_platform_and_secret():
    create_application()
    view = VaultView()
    view.set_platform("Cults3D")
    view.set_secret("super-secreta")

    emitted: list[tuple[str, str]] = []
    view.save_requested.connect(lambda p, s: emitted.append((p, s)))
    view.save_button.click()

    assert emitted == [("Cults3D", "super-secreta")]


def test_test_connection_button_emits_platform_and_secret():
    create_application()
    view = VaultView()
    view.set_platform("Printables")
    view.set_secret("k-123")

    emitted: list[tuple[str, str]] = []
    view.test_connection_requested.connect(lambda p, s: emitted.append((p, s)))
    view.test_button.click()

    assert emitted == [("Printables", "k-123")]


def test_status_message_is_shown_in_spanish():
    create_application()
    view = VaultView()
    view.set_status("Conexión verificada con «Printables».")
    assert view.status_label.text() == "Conexión verificada con «Printables»."


def test_secret_is_not_displayed_anywhere_in_labels():
    """RF-27 (complemento): el secreto vive solo en el campo de contraseña."""
    from PySide6.QtWidgets import QLabel

    create_application()
    view = VaultView()
    view.set_platform("Thangs")
    view.set_secret("valor-secreto-xyz")
    labels_text = " ".join(label.text() for label in view.findChildren(QLabel))
    assert "valor-secreto-xyz" not in labels_text
    assert view.secret_field.text() == "valor-secreto-xyz"  # sí en el campo (para editar)
