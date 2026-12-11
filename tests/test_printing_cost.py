# tests/test_printing_cost.py — T54/T55 (M14, C6): núcleo de cálculo de precios.
# RF-51…RF-56: las 5 fórmulas + IVA extraídas de la calculadora de Prusa
# (blog + script `PriceCalculator.BcC347vc.js`, medido 2026-12-07).
# RF-60/61/62: vacío/no finito → 0, división por cero y negativos → mensaje ES.
# Núcleo PURO sin Qt (constitución nº 3): sin PySide6, sin red, determinista.
import math

import pytest

from stlhub.core.printing_cost import (
    PrintCostBreakdown,
    PrintCostInputs,
    calculate_print_cost,
)

# ---------- T54: modelo y sanitización ----------


def test_print_cost_inputs_default_to_the_usd_source_variant():
    """RF-63: defaults = variante USD literal de la fuente (enmienda C6a)."""
    inputs = PrintCostInputs()
    assert inputs.currency == "USD"
    assert inputs.spool_price == 24.99
    assert inputs.spool_weight_g == 1000
    assert inputs.markup_percent == 20
    assert inputs.power_w == 100
    assert inputs.energy_price == 0.12
    assert inputs.prep_rate == 20
    assert inputs.post_rate == 20
    assert inputs.printer_price == 750
    assert inputs.investment_years == 2
    assert inputs.daily_usage_hours == 6
    assert inputs.repair_percent == 5
    assert inputs.vat_percent == 0
    assert inputs.copies == 1


def test_negative_values_are_zeroed_with_a_spanish_message():
    """RF-62: negativo → 0 con aviso en español (nunca lanza)."""
    breakdown = calculate_print_cost(PrintCostInputs(markup_percent=-10, other_costs=-5))
    assert any("negativo" in message.lower() for message in breakdown.messages)
    assert breakdown.others == 0.0  # other_costs negativo → sanitizado a 0


def test_spool_weight_zero_yields_finite_totals_with_a_spanish_message():
    """RF-61: peso de bobina 0 → filamento 0 + aviso ES + total finito."""
    breakdown = calculate_print_cost(PrintCostInputs(spool_weight_g=0, weight_g=20))
    assert breakdown.filament == 0.0
    assert breakdown.messages
    assert math.isfinite(breakdown.total)


def test_copies_below_one_are_clamped_to_one():
    """RF-51: `copies` por debajo de 1 → 1 (como mínimo una copia)."""
    breakdown = calculate_print_cost(PrintCostInputs(hours=1, minutes=0, copies=0))
    assert breakdown.time_hours == 1.0


def test_time_is_decimal_hours_multiplied_by_copies():
    """RF-51: tiempo = (h + min÷60) × copias → 1 h 30 min × 2 = 3.0."""
    breakdown = calculate_print_cost(PrintCostInputs(hours=1, minutes=30, copies=2))
    assert breakdown.time_hours == 3.0


def test_zero_inputs_produce_zero_breakdown():
    """RF-60: todos los campos a 0 → subtotales 0.0 y sin excepción."""
    breakdown = calculate_print_cost(
        PrintCostInputs(
            hours=0,
            minutes=0,
            weight_g=0,
            copies=0,
            spool_price=0,
            other_costs=0,
            electricity_enabled=True,
            labor_enabled=True,
            machine_enabled=True,
        )
    )
    assert isinstance(breakdown, PrintCostBreakdown)
    assert breakdown.time_hours == 0.0
    assert breakdown.filament == 0.0
    assert breakdown.electricity == 0.0
    assert breakdown.labor == 0.0
    assert breakdown.machine == 0.0
    assert breakdown.others == 0.0
    assert breakdown.total == 0.0


# ---------- T55: las 5 fórmulas + IVA (valores de la fuente) ----------


def test_filament_cost_matches_the_source_example():
    """RF-52: precio bobina ÷ peso × peso modelo × copias × (1 + margen)."""
    blog = calculate_print_cost(
        PrintCostInputs(
            spool_price=24.99,
            spool_weight_g=1000,
            weight_g=6.27,
            copies=1,
            markup_percent=0,
        )
    )
    assert blog.filament == pytest.approx(0.1567, abs=1e-4)  # 0.1566873
    default = calculate_print_cost(
        PrintCostInputs(weight_g=20, copies=1)
    )  # 29.99/1000 × 20 × 1.20
    assert default.filament == pytest.approx(0.59976, rel=1e-4)  # 24.99×20/1000×1.2


def test_electricity_cost_matches_the_source_values():
    """RF-53: tiempo(h) × precio/kWh × W ÷ 1000 → 1 h × 100 W × 0.12."""
    breakdown = calculate_print_cost(
        PrintCostInputs(
            hours=1,
            minutes=0,
            electricity_enabled=True,
            power_w=100,
            energy_price=0.12,
        )
    )
    assert breakdown.electricity == pytest.approx(0.012, rel=1e-6)


def test_labor_cost_matches_the_source_values():
    """RF-54: 5 min ÷ 60 × 9.50/h = 0.7916… (caso literal del blog)."""
    breakdown = calculate_print_cost(
        PrintCostInputs(
            labor_enabled=True,
            prep_minutes=5,
            prep_rate=9.50,
            post_minutes=0,
            post_rate=0,
        )
    )
    assert breakdown.labor == pytest.approx(0.791666, rel=1e-4)


def test_machine_cost_matches_the_source_values():
    """RF-55: 750 × 1.05 ÷ (2×365×6) × 1 h = 0.1798…"""
    breakdown = calculate_print_cost(
        PrintCostInputs(
            hours=1,
            minutes=0,
            machine_enabled=True,
            printer_price=750,
            investment_years=2,
            daily_usage_hours=6,
            repair_percent=5,
        )
    )
    assert breakdown.machine == pytest.approx(0.1797945, rel=1e-4)


def test_final_price_applies_vat_on_the_total():
    """RF-56: total = (Σ secciones + otros) × (1 + IVA/100)."""
    inputs = PrintCostInputs(
        weight_g=20,
        copies=1,
        other_costs=1.0,
        vat_percent=21,
        labor_enabled=False,
    )
    breakdown = calculate_print_cost(inputs)
    subtotal = breakdown.filament + 1.0
    assert breakdown.total == pytest.approx(subtotal * 1.21, rel=1e-9)
    zero_vat = calculate_print_cost(
        PrintCostInputs(weight_g=20, copies=1, vat_percent=0, labor_enabled=False)
    )
    assert zero_vat.total == pytest.approx(zero_vat.filament, rel=1e-9)


def test_disabled_sections_are_none_and_excluded_from_the_total():
    """RF-57: sección desactivada → `None` y fuera del total."""
    breakdown = calculate_print_cost(
        PrintCostInputs(weight_g=20, copies=1, electricity_enabled=False)
    )
    assert breakdown.electricity is None
    assert breakdown.total == pytest.approx(
        breakdown.filament + (breakdown.labor or 0.0), rel=1e-9
    )


def test_machine_guards_zero_years_and_zero_daily_usage():
    """RF-61: años o uso diario a 0 → machine 0.0 + mensaje ES, sin excepción."""
    for inputs in (
        PrintCostInputs(machine_enabled=True, investment_years=0),
        PrintCostInputs(machine_enabled=True, daily_usage_hours=0),
    ):
        breakdown = calculate_print_cost(inputs)
        assert breakdown.machine == 0.0
        assert any("impresora" in message.lower() for message in breakdown.messages)
        assert math.isfinite(breakdown.total)
