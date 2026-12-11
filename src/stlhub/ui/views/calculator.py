# src/stlhub/ui/views/calculator.py — C6/T56: ventana de la calculadora (RF-47…RF-50)
# Estructura de la ventana: dos columnas de campos (RF-48) dentro de un único
# `QScrollArea` (RF-49, enmienda C6a: el cuerpo es alcanzable desplazando) y
# mínimo 1100×720. La vista SOLO pinta y emite `save_requested`; el cálculo
# vive en `core/printing_cost.py` (constitución nº 3).
# Código en inglés; textos de la UI en español (constitución nº 6).
from __future__ import annotations

from PySide6.QtCore import QLocale, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from stlhub.core.printing_cost import PrintCostInputs, calculate_print_cost

CURRENCIES = ("USD", "EUR", "GBP", "CZK")


def _field(value: object) -> QLineEdit:
    """`QLineEdit` con el valor renderizado (15.0 → «15») y alineación derecha."""
    if isinstance(value, float) and value.is_integer():
        text = str(int(value))
    else:
        text = str(value)
    edit = QLineEdit(text)
    edit.setAlignment(Qt.AlignmentFlag.AlignRight)
    return edit


def _format_amount(value: float, locale: QLocale, currency: str) -> str:
    """Importe con 2 decimales + código de moneda elegido (RF-63).

    Enmienda C6a: la moneda por defecto es USD y su importe se muestra con el
    símbolo `$` delante (`$0,20 USD`); el resto de monedas solo llevan el
    código. La rama «—» (sección desactivada) no llevan `$` (RF-57).
    """
    number = locale.toString(value, "f", 2)
    if currency == "USD":
        return f"${number} {currency}"
    return f"{number} {currency}"


def _section(title: str) -> tuple[QGroupBox, QFormLayout]:
    """Sección de una columna: cabecera en negrita + `QFormLayout` de campos.

    Las secciones opcionales añaden su `QCheckBox` «Opcional» (literal de la
    fuente `<fieldset disabled>`) como primera fila: al desactivarlo el
    subtotal pasa a «—» y el coste queda fuera del total (RF-57, plan §8).
    """
    group = QGroupBox()
    layout = QVBoxLayout(group)
    layout.setContentsMargins(8, 8, 8, 8)
    label = QLabel(title)
    font = QFont()
    font.setBold(True)
    label.setFont(font)
    layout.addWidget(label)
    form = QFormLayout()
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    layout.addLayout(form)
    return group, form


def _add_subtotal(layout: QVBoxLayout, text: str) -> QLabel:
    """Fila de subtotal de una sección (RF-57: «—» si está desactivada)."""
    subtotal = QLabel(text)
    font = QFont()
    font.setBold(True)
    subtotal.setFont(font)
    layout.addWidget(subtotal)
    return subtotal


class CalculatorWindow(QWidget):
    """Ventana independiente con la calculadora de precios de impresión (RF-47).

    No es modal: MainWindow la abre como ventana aparte (RF-47/RF-30: las
    tres vistas existentes no se tocan). El cuerpo va dentro de un
    `QScrollArea` (RF-49, enmienda C6a). Atributos públicos = contrato de
    tests (patrón `ModelCard`, plan §5).
    """

    save_requested = Signal(object)  # emite PrintCostInputs al cerrar (RF-58)

    def __init__(
        self, inputs: PrintCostInputs, *, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Calculadora de precios de impresión")
        self.setMinimumSize(1100, 720)  # RF-49: nunca por debajo, maximizable

        # ---------- Campos de la columna izquierda (RF-48) ----------
        self.hours_field = _field(inputs.hours)
        self.minutes_field = _field(inputs.minutes)
        self.weight_field = _field(inputs.weight_g)
        self.copies_field = _field(inputs.copies)
        self.spool_price_field = _field(inputs.spool_price)
        self.spool_weight_field = _field(inputs.spool_weight_g)
        self.markup_field = _field(inputs.markup_percent)
        self.power_field = _field(inputs.power_w)
        self.energy_field = _field(inputs.energy_price)

        # ---------- Campos de la columna derecha (RF-48) ----------
        self.prep_time_field = _field(inputs.prep_minutes)
        self.prep_rate_field = _field(inputs.prep_rate)
        self.post_time_field = _field(inputs.post_minutes)
        self.post_rate_field = _field(inputs.post_rate)
        self.printer_price_field = _field(inputs.printer_price)
        self.years_field = _field(inputs.investment_years)
        self.daily_field = _field(inputs.daily_usage_hours)
        self.repair_field = _field(inputs.repair_percent)
        self.other_field = _field(inputs.other_costs)
        self.vat_field = _field(inputs.vat_percent)

        # ---------- Secciones opcionales y moneda ----------
        self.electricity_check = QCheckBox("Opcional")
        self.electricity_check.setChecked(inputs.electricity_enabled)
        self.labor_check = QCheckBox("Opcional")
        self.labor_check.setChecked(inputs.labor_enabled)
        self.machine_check = QCheckBox("Opcional")
        self.machine_check.setChecked(inputs.machine_enabled)

        self.currency_combo = QComboBox()
        self.currency_combo.addItems(list(CURRENCIES))
        self.currency_combo.setCurrentText(inputs.currency)

        self.total_label = QLabel("—")
        self.messages_label = QLabel("")
        self.messages_label.setWordWrap(True)

        self._build_layout()
        self._wire_recalculation()
        self.recalculate()

    # ---------- RF-50: recálculo síncrono al modificar cualquier campo ----
    def _input_widgets(self) -> list[QWidget]:
        return [
            self.hours_field,
            self.minutes_field,
            self.weight_field,
            self.copies_field,
            self.spool_price_field,
            self.spool_weight_field,
            self.markup_field,
            self.power_field,
            self.energy_field,
            self.prep_time_field,
            self.prep_rate_field,
            self.post_time_field,
            self.post_rate_field,
            self.printer_price_field,
            self.years_field,
            self.daily_field,
            self.repair_field,
            self.other_field,
            self.vat_field,
            self.currency_combo,
            self.electricity_check,
            self.labor_check,
            self.machine_check,
        ]

    def _wire_recalculation(self) -> None:
        """`textChanged` + `toggled` + `currentIndexChanged` (plan §6.3)."""
        for widget in self._input_widgets():
            if isinstance(widget, QLineEdit):
                widget.textChanged.connect(self.recalculate)
            elif isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(self.recalculate)
            else:
                widget.toggled.connect(self.recalculate)

    def recalculate(self) -> None:
        """Recalcula y repinta importes, subtotales, total y avisos (RF-50)."""
        inputs = self.collect_inputs()
        breakdown = calculate_print_cost(inputs)
        locale = QLocale("es_ES")
        self._set_subtotal("filament", "Material", breakdown.filament, locale, inputs)
        self._set_subtotal(
            "electricity", "Electricidad", breakdown.electricity, locale, inputs
        )
        self._set_subtotal("labor", "Mano de obra", breakdown.labor, locale, inputs)
        self._set_subtotal("machine", "Impresora", breakdown.machine, locale, inputs)
        self._set_subtotal("others", "Otros", breakdown.others, locale, inputs)
        self.total_label.setText(
            _format_amount(breakdown.total, locale, inputs.currency)
        )
        self.messages_label.setText("\n".join(breakdown.messages))

    def _set_subtotal(
        self,
        group: str,
        title: str,
        value: float | None,
        locale: QLocale,
        inputs: PrintCostInputs,
    ) -> None:
        """RF-57: sección desactivada (`None`) → «—»; activa → importe.

        RF-63: cada importe lleva el código de moneda elegido, sin convertir;
        en USD (moneda por defecto, enmienda C6a) además el símbolo `$`.
        """
        label = self.subtotal_label(group)
        if value is None:
            label.setText(f"{title}: — {inputs.currency}")
        else:
            label.setText(f"{title}: {_format_amount(value, locale, inputs.currency)}")

    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        # C6a (RF-49): el cuerpo entero vive en un `QScrollArea`
        # (widgetResizable) para que todos los campos y resultados sean
        # alcanzables desplazando; el mínimo 1100×720 sigue en la ventana.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        scroll.setWidget(body)
        root = QVBoxLayout(self)
        root.addWidget(scroll)
        body_layout = QVBoxLayout(body)
        columns = QHBoxLayout()
        left = QGroupBox("Impresión, filamento y electricidad")
        right = QGroupBox("Mano de obra, impresora y totales")
        left_layout = QVBoxLayout(left)
        right_layout = QVBoxLayout(right)

        # Columna izquierda: Impresión | Filamento | Electricidad (opcional)
        print_group, print_form = _section("Impresión")
        print_form.addRow("Horas", self.hours_field)
        print_form.addRow("Minutos", self.minutes_field)
        print_form.addRow("Peso del modelo (g)", self.weight_field)
        print_form.addRow("Copias", self.copies_field)
        left_layout.addWidget(print_group)

        spool_group, spool_form = _section("Filamento")
        spool_form.addRow("Precio de la bobina", self.spool_price_field)
        spool_form.addRow("Peso de la bobina (g)", self.spool_weight_field)
        spool_form.addRow("Margen (%)", self.markup_field)
        left_layout.addWidget(spool_group)
        filament_subtotal = _add_subtotal(left_layout, "Material: —")

        power_group, power_form = _section("Electricidad")
        power_form.addRow(self.electricity_check)
        power_form.addRow("Potencia (W)", self.power_field)
        power_form.addRow("Precio por kWh", self.energy_field)
        left_layout.addWidget(power_group)
        electricity_subtotal = _add_subtotal(left_layout, "Electricidad: —")

        # Columna derecha: Mano de obra | Impresora | Otros/IVA + total
        labor_group, labor_form = _section("Mano de obra")
        labor_form.addRow(self.labor_check)
        labor_form.addRow("Minutos de preparación", self.prep_time_field)
        labor_form.addRow("Tarifa de preparación (€/h)", self.prep_rate_field)
        labor_form.addRow("Minutos de postproceso", self.post_time_field)
        labor_form.addRow("Tarifa de postproceso (€/h)", self.post_rate_field)
        right_layout.addWidget(labor_group)
        labor_subtotal = _add_subtotal(right_layout, "Mano de obra: —")

        machine_group, machine_form = _section("Impresora (amortización)")
        machine_form.addRow(self.machine_check)
        machine_form.addRow("Precio de la impresora", self.printer_price_field)
        machine_form.addRow("Años de amortización", self.years_field)
        machine_form.addRow("Uso diario (horas)", self.daily_field)
        machine_form.addRow("Reparaciones (%)", self.repair_field)
        right_layout.addWidget(machine_group)
        machine_subtotal = _add_subtotal(right_layout, "Impresora: —")

        others_group, others_form = _section("Otros costes e IVA")
        others_form.addRow("Otros costes", self.other_field)
        others_form.addRow("IVA (%)", self.vat_field)
        others_form.addRow("Moneda", self.currency_combo)
        right_layout.addWidget(others_group)
        others_subtotal = _add_subtotal(right_layout, "Otros: —")

        total_row = QHBoxLayout()
        total_title = QLabel("Precio final:")
        font = QFont()
        font.setBold(True)
        total_title.setFont(font)
        self.total_label.setFont(font)
        total_row.addWidget(total_title)
        total_row.addWidget(self.total_label, 1)
        right_layout.addLayout(total_row)

        columns.addWidget(left)
        columns.addWidget(right)
        body_layout.addLayout(columns, 1)
        body_layout.addWidget(self.messages_label)

        self._subtotals = {
            "filament": filament_subtotal,
            "electricity": electricity_subtotal,
            "labor": labor_subtotal,
            "machine": machine_subtotal,
            "others": others_subtotal,
        }

    # ---------- Contrato público (plan §5) -----------------------------
    def subtotal_label(self, group: str) -> QLabel:
        """Etiqueta de subtotal de la sección `group` (RF-57)."""
        return self._subtotals[group]

    def collect_inputs(self) -> PrintCostInputs:
        """Lee la vista → contrato Pydantic (parseo vacío/texto → 0 aquí;
        la sanitización completa vive en el núcleo, RF-60/61/62)."""
        return PrintCostInputs(
            currency=self.currency_combo.currentText(),
            hours=_number(self.hours_field.text(), 0),
            minutes=_number(self.minutes_field.text(), 0),
            weight_g=_number(self.weight_field.text(), 0.0),
            copies=max(1, _number(self.copies_field.text(), 1)),
            spool_price=_number(self.spool_price_field.text(), 0.0),
            spool_weight_g=_number(self.spool_weight_field.text(), 0.0),
            markup_percent=_number(self.markup_field.text(), 0.0),
            electricity_enabled=self.electricity_check.isChecked(),
            power_w=_number(self.power_field.text(), 0.0),
            energy_price=_number(self.energy_field.text(), 0.0),
            labor_enabled=self.labor_check.isChecked(),
            prep_minutes=_number(self.prep_time_field.text(), 0.0),
            prep_rate=_number(self.prep_rate_field.text(), 0.0),
            post_minutes=_number(self.post_time_field.text(), 0.0),
            post_rate=_number(self.post_rate_field.text(), 0.0),
            machine_enabled=self.machine_check.isChecked(),
            printer_price=_number(self.printer_price_field.text(), 0.0),
            investment_years=_number(self.years_field.text(), 0.0),
            daily_usage_hours=_number(self.daily_field.text(), 0.0),
            repair_percent=_number(self.repair_field.text(), 0.0),
            other_costs=_number(self.other_field.text(), 0.0),
            vat_percent=_number(self.vat_field.text(), 0.0),
        )

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt)
        """RF-58: al cerrar se emiten los valores para que MainWindow los guarde."""
        self.save_requested.emit(self.collect_inputs())
        super().closeEvent(event)


def _number(text: str, fallback: float | int) -> float | int:
    """Parseo defensivo de un `QLineEdit`: vacío o no numérico → `fallback`."""
    cleaned = text.strip().replace(",", ".")
    try:
        value = float(cleaned)
    except ValueError:
        return fallback
    if not isinstance(fallback, int):
        return value
    return int(value)
