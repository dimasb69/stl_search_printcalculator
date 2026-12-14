# tests/test_calculator_wiring.py — T56/T57/T58 (M14, C6): ventana de la
# calculadora: estructura (RF-48/49), botón + recálculo (RF-47/50/57/63) y
# persistencia de los valores (RF-58/59/32).
# RF-12/RF-30 (enmienda C8): `explorer.py` sin tocar y las 2 vistas navegables.
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QScrollArea,
)

from stlhub.core.printing_cost import PrintCostInputs
from stlhub.ui.app import create_application
from stlhub.ui.views.calculator import CalculatorWindow

# Los ~25 atributos públicos del plan §5 (contrato para T57).
FIELD_ATTRIBUTES = (
    "hours_field",
    "minutes_field",
    "weight_field",
    "copies_field",
    "spool_price_field",
    "spool_weight_field",
    "markup_field",
    "power_field",
    "energy_field",
    "prep_time_field",
    "prep_rate_field",
    "post_time_field",
    "post_rate_field",
    "printer_price_field",
    "years_field",
    "daily_field",
    "repair_field",
    "other_field",
    "vat_field",
)
CHECK_ATTRIBUTES = (
    "electricity_check",
    "labor_check",
    "machine_check",
)


def make_window() -> CalculatorWindow:
    create_application()  # QApplication única (offscreen)
    return CalculatorWindow(PrintCostInputs())


def column_groups(window: CalculatorWindow) -> list[QGroupBox]:
    """Las dos columnas: `QGroupBox` CON TÍTULO dentro del cuerpo.

    C6a: el cuerpo vive dentro de un `QScrollArea`, así que los grupos ya no
    son hijos directos de la ventana; se buscan por título (las secciones de
    `_section` son `QGroupBox` sin título).
    """
    return [
        child
        for child in window.findChildren(QGroupBox)
        if child.title()
    ]


def test_calculator_window_has_two_columns_of_fields():
    """RF-48: dos `QGroupBox` hermanos en el cuerpo, ~10 campos por columna."""
    window = make_window()
    groups = column_groups(window)
    assert len(groups) == 2, "el cuerpo debe tener exactamente dos columnas"
    counts = [len(group.findChildren(QLineEdit)) for group in groups]
    # ~10 campos por columna (9 y 10 en el reparto del plan §5).
    assert all(5 <= count <= 14 for count in counts), counts
    assert sum(counts) == 19, "los 19 campos de entrada deben estar repartidos"


def test_calculator_window_allows_scrolling_to_reach_all_content():
    """RF-49 (C6a): exactamente un `QScrollArea` envolviendo el cuerpo."""
    window = make_window()
    areas = window.findChildren(QScrollArea)
    assert len(areas) == 1, "una única área desplazable envolviendo el cuerpo"
    scroll = areas[0]
    assert scroll.widgetResizable()
    groups = column_groups(window)
    assert len(groups) == 2, "el cuerpo debe tener exactamente dos columnas"
    assert all(scroll.isAncestorOf(group) for group in groups), (
        "las columnas deben quedar dentro del área desplazable"
    )
    assert scroll.isAncestorOf(window.total_label)
    assert scroll.isAncestorOf(window.messages_label)


def test_calculator_window_minimum_size_is_1100x720():
    """RF-49: `setMinimumSize(1100, 720)` (nunca por debajo; maximizable)."""
    window = make_window()
    size = window.minimumSize()
    assert (size.width(), size.height()) == (1100, 720)


def test_calculator_window_exposes_public_field_attributes():
    """Plan §5: atributos públicos para tests (patrón `ModelCard`)."""
    window = make_window()
    for name in FIELD_ATTRIBUTES:
        assert isinstance(getattr(window, name), QLineEdit), name
    for name in CHECK_ATTRIBUTES:
        assert isinstance(getattr(window, name), QCheckBox), name
    assert isinstance(window.currency_combo, QComboBox)

    assert isinstance(window.total_label, QLabel)
    assert isinstance(window.messages_label, QLabel)


# ---------- T57: botón, apertura, recálculo, subtotales y moneda ----------


from stlhub.ui.app import build_window  # noqa: E402


def close_calculator_windows() -> None:
    """Cierra instancias huérfanas entre tests (QApplication es de sesión)."""
    app = QApplication.instance()
    if app is None:
        return
    for widget in app.topLevelWidgets():
        if isinstance(widget, CalculatorWindow):
            # blockSignals: cerrar aquí NUNCA debe guardar la config real
            # del usuario (solo los tests que lo prueban guardan, RF-58).
            widget.blockSignals(True)
            widget.close()
    app.processEvents()


def open_calculator(window) -> CalculatorWindow:
    """Pulsa el botón y devuelve la ventana de ESA ventana (una sola instancia)."""
    window.calculator_button.click()
    app = QApplication.instance()
    app.processEvents()
    calc = getattr(window, "_calculator_window", None)
    if isinstance(calc, CalculatorWindow):
        return calc
    for widget in app.topLevelWidgets():
        if isinstance(widget, CalculatorWindow) and not widget.isHidden():
            return widget
    raise AssertionError("el botón Calculadora no abrió CalculatorWindow")


def test_main_window_has_a_calculator_button_after_the_view_buttons(tmp_path, monkeypatch):
    """RF-47/RF-30: botón tras el stretch, FUERA del grupo de vistas (2 vistas)."""
    # Aislamiento RF-58: NUNCA leer ni escribir la config real del usuario.
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    close_calculator_windows()
    close_calculator_windows()
    create_application()
    window = build_window()
    assert window.VIEW_NAMES == ("explorer", "vault")  # RF-30 (C8)
    assert hasattr(window, "calculator_button")
    nav_host = window.centralWidget().layout().itemAt(0).widget()
    layout = nav_host.layout()
    order: list[object] = []
    for index in range(layout.count()):
        item = layout.itemAt(index)
        widget = item.widget()
        if widget is not None:
            order.append(widget)
    view_buttons = list(window.nav_buttons().values())
    positions = [order.index(button) for button in view_buttons]
    assert max(positions) < order.index(window.calculator_button), (
        "el botón Calculadora debe ir DESPUÉS de los botones de vista"
    )


def test_clicking_the_calculator_button_opens_the_window_without_touching_the_views(
    tmp_path, monkeypatch
):
    """RF-47: abre una ventana independiente; la vista actual sigue intacta."""
    # Aislamiento RF-58: NUNCA leer ni escribir la config real del usuario.
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    close_calculator_windows()
    close_calculator_windows()
    create_application()
    window = build_window()
    first = open_calculator(window)
    assert window.current_view_name() == "explorer"  # RF-30: sin cambios
    assert window.stack().count() == 2  # RF-30 (C8): las dos vistas intactas
    second = open_calculator(window)  # re-pulsar → misma instancia
    assert second is first


def test_editing_a_field_recalculates_the_total_immediately(tmp_path, monkeypatch):
    """RF-50: al modificar cualquier campo el total cambia sin botón intermedio."""
    # Aislamiento RF-58: NUNCA leer ni escribir la config real del usuario.
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    close_calculator_windows()
    close_calculator_windows()
    create_application()
    window = build_window()
    calc = open_calculator(window)
    calc.electricity_check.setChecked(True)  # el tiempo pasa a costar
    before = calc.total_label.text()
    calc.hours_field.setText("2")  # 2 h × 100 W × 0,12 USD/kWh = 0,024 → 0,02
    assert calc.total_label.text() != before
    assert "0,02" in calc.total_label.text()


def test_disabling_an_optional_section_shows_dash_and_lowers_the_total(tmp_path, monkeypatch):
    """RF-57: sección desactivada → subtotal «—» y total sin esa parte."""
    # Aislamiento RF-58: NUNCA leer ni escribir la config real del usuario.
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    close_calculator_windows()
    close_calculator_windows()
    create_application()
    window = build_window()
    calc = open_calculator(window)
    calc.hours_field.setText("1")  # la amortización depende del tiempo (RF-51)
    calc.machine_check.setChecked(True)  # 780 × 1,05 ÷ (2×365×6) por hora
    assert "—" not in calc.subtotal_label("machine").text()
    with_machine = calc.total_label.text()
    calc.machine_check.setChecked(False)
    assert "—" in calc.subtotal_label("machine").text()
    assert calc.total_label.text() != with_machine


def test_currency_combo_relabels_without_changing_values(tmp_path, monkeypatch):
    """RF-63: cambiar la moneda solo cambia la etiqueta; los campos intactos."""
    # Aislamiento RF-58: NUNCA leer ni escribir la config real del usuario.
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    close_calculator_windows()
    close_calculator_windows()
    create_application()
    window = build_window()
    calc = open_calculator(window)
    calc.weight_field.setText("20")
    before = {
        name: getattr(calc, name).text() for name in FIELD_ATTRIBUTES
    }
    assert "USD" in calc.total_label.text()
    calc.currency_combo.setCurrentText("EUR")
    assert "EUR" in calc.total_label.text()
    after = {name: getattr(calc, name).text() for name in FIELD_ATTRIBUTES}
    assert after == before  # ningún campo se modifica (RF-63)


def test_core_messages_are_shown_in_spanish_in_the_window(tmp_path, monkeypatch):
    """RF-62/RF-32: los avisos del núcleo llegan en español a la ventana."""
    # Aislamiento RF-58: NUNCA leer ni escribir la config real del usuario.
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    close_calculator_windows()
    close_calculator_windows()
    create_application()
    window = build_window()
    calc = open_calculator(window)
    calc.markup_field.setText("-10")
    assert "negativo" in calc.messages_label.text().lower()
    assert "Margen" in calc.messages_label.text()


# ---------- T58: persistencia de los valores (RF-58, RF-59, RF-32) ----------


def fill_saved_values(calc: CalculatorWindow) -> dict[str, object]:
    """Rellena campos identificables para comprobar el guardado/restaurado."""
    calc.hours_field.setText("3")
    calc.weight_field.setText("12.5")
    calc.copies_field.setText("4")
    calc.markup_field.setText("15")
    calc.energy_field.setText("0.12")
    calc.currency_combo.setCurrentText("GBP")
    return {"hours": 3, "weight_g": 12.5, "copies": 4, "markup_percent": 15}


def test_app_config_accepts_a_missing_calculator_key():
    """RF-59: un `config.json` antiguo (sin `calculator`) sigue validando."""
    close_calculator_windows()
    from stlhub.core.config import AppConfig

    config = AppConfig.model_validate({"page_size": 12})
    assert config.page_size == 12
    assert config.calculator.currency == "USD"
    assert config.calculator.spool_price == 24.99


def test_closing_the_calculator_saves_its_values_to_config(tmp_path, monkeypatch):
    """RF-58: al cerrar se guardan todos los valores en `config.json`."""
    close_calculator_windows()
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    create_application()
    window = build_window()
    calc = open_calculator(window)
    expected = fill_saved_values(calc)
    calc.close()
    path = tmp_path / "config.json"
    assert path.exists(), "close() debe persistir la config"
    import json

    saved = json.loads(path.read_text(encoding="utf-8"))["calculator"]
    assert set(saved) == set(PrintCostInputs().model_dump())  # los 23 valores
    for key, value in expected.items():
        assert saved[key] == value, key
    assert saved["currency"] == "GBP"


def test_reopening_the_calculator_restores_saved_values(tmp_path, monkeypatch):
    """RF-59: al volver a abrirla, los campos muestran lo guardado."""
    close_calculator_windows()
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    create_application()
    window = build_window()
    first = open_calculator(window)
    fill_saved_values(first)
    first.close()
    close_calculator_windows()  # cierra sin guardar de nuevo (ya guardado)

    second_window = build_window()
    second = open_calculator(second_window)
    assert second.hours_field.text() == "3"
    assert second.weight_field.text() == "12.5"
    assert second.copies_field.text() == "4"
    assert second.markup_field.text() == "15"
    assert second.currency_combo.currentText() == "GBP"


def test_corrupt_config_shows_spanish_message_and_opens_with_defaults(
    tmp_path, monkeypatch
):
    """RF-32: `config.json` corrupto → ventana con defaults + aviso en español."""
    close_calculator_windows()
    bad = tmp_path / "config.json"
    bad.write_text("{mal", encoding="utf-8")
    monkeypatch.setattr("stlhub.core.config.config_file", lambda: bad)
    create_application()
    window = build_window()
    window.statusBar().clearMessage()
    calc = open_calculator(window)  # sin excepción propagada
    assert calc.hours_field.text() == "0"
    assert calc.copies_field.text() == "1"
    assert calc.currency_combo.currentText() == "USD"
    message = window.statusBar().currentMessage()
    assert message, "la barra de estado debe mostrar el aviso en español"
    assert "corrupto" in message.lower() or "ajustes" in message.lower()


# ---------- T60: validación final C6 — verificaciones del recorrido ----------


def test_calculator_window_content_is_reachable_by_scrolling_at_minimum_size(
    tmp_path, monkeypatch
):
    """RF-49 (C6a): en 1100×720 todo el cuerpo está en el área desplazable y,
    con la barra al final, el total queda visible en el viewport (alcanzable)."""
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    close_calculator_windows()
    create_application()
    window = build_window()
    calc = open_calculator(window)
    calc.resize(1100, 720)
    calc.show()
    QApplication.processEvents()
    areas = calc.findChildren(QScrollArea)
    assert len(areas) == 1
    scroll = areas[0]
    content = scroll.widget()
    assert content is not None, "el área debe envolver un widget de contenido"
    rect = calc.rect()
    assert (rect.width(), rect.height()) == (1100, 720)
    widgets = [
        getattr(calc, name)
        for name in FIELD_ATTRIBUTES
        if isinstance(getattr(calc, name), QLineEdit)
    ]
    widgets += [
        calc.currency_combo,
        calc.electricity_check,
        calc.labor_check,
        calc.machine_check,
        calc.total_label,
        calc.messages_label,
        calc.subtotal_label("filament"),
        calc.subtotal_label("electricity"),
        calc.subtotal_label("labor"),
        calc.subtotal_label("machine"),
        calc.subtotal_label("others"),
    ]
    outside = [
        widget.objectName() or widget.text()
        for widget in widgets
        if widget.mapTo(content, widget.rect().bottomRight()).y() > content.height()
        or widget.mapTo(content, widget.rect().bottomRight()).x() > content.width()
    ]
    assert not outside, f"fuera del contenido desplazable: {outside}"
    # barra al final -> el total debe caer dentro del viewport (alcanzable)
    bar = scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    QApplication.processEvents()
    viewport = scroll.viewport()
    top = calc.total_label.mapTo(viewport, calc.total_label.rect().topLeft()).y()
    bottom = calc.total_label.mapTo(
        viewport, calc.total_label.rect().bottomRight()
    ).y()
    assert 0 <= top and bottom <= viewport.height(), (
        "con la barra al final el total debe quedar visible en el viewport"
    )


def test_every_amount_shows_the_selected_currency_code(tmp_path, monkeypatch):
    """RF-63: CADA importe lleva el código de moneda elegido (sin convertir)."""
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    close_calculator_windows()
    create_application()
    window = build_window()
    calc = open_calculator(window)
    calc.weight_field.setText("20")
    for group in ("filament", "electricity", "labor", "machine", "others"):
        assert "USD" in calc.subtotal_label(group).text(), group
    assert "USD" in calc.total_label.text()
    calc.currency_combo.setCurrentText("CZK")
    for group in ("filament", "electricity", "labor", "machine", "others"):
        assert "CZK" in calc.subtotal_label(group).text(), group
    assert "CZK" in calc.total_label.text()
    assert calc.weight_field.text() == "20"  # sin convertir ni modificar (RF-63)


def test_usd_amounts_are_shown_with_the_dollar_symbol(tmp_path, monkeypatch):
    """RF-63 (C6a): en USD (moneda por defecto) cada importe lleva `$` + código;
    al cambiar a EUR, sin `$` y con `EUR`. Ningún campo modificado."""
    monkeypatch.setattr(
        "stlhub.core.config.config_file", lambda: tmp_path / "config.json"
    )
    close_calculator_windows()
    create_application()
    window = build_window()
    calc = open_calculator(window)
    calc.electricity_check.setChecked(True)
    calc.machine_check.setChecked(True)
    calc.weight_field.setText("20")
    for group in ("filament", "electricity", "labor", "machine", "others"):
        text = calc.subtotal_label(group).text()
        assert "$" in text and "USD" in text, (group, text)
    assert "$" in calc.total_label.text()
    assert "USD" in calc.total_label.text()
    calc.currency_combo.setCurrentText("EUR")
    for group in ("filament", "electricity", "labor", "machine", "others"):
        text = calc.subtotal_label(group).text()
        assert "$" not in text and "EUR" in text, (group, text)
    assert "$" not in calc.total_label.text()
    assert "EUR" in calc.total_label.text()
    assert calc.weight_field.text() == "20"  # ningún campo modificado (RF-63)
