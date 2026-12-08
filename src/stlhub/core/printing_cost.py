# src/stlhub/core/printing_cost.py — C6/T54: coste de impresión 3D (RF-51…RF-62)
# Fórmulas extraídas de la calculadora de Prusa (blog + su script
# `PriceCalculator.BcC347vc.js`, medido 2026-12-07; verificación de órdenes
# de magnitud en la spec C6). Núcleo PURO sin Qt (constitución nº 3):
# solo Pydantic + stdlib, sin red, sin estado global, determinista.
# Código en inglés; mensajes al usuario en español (constitución nº 6).
from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field


class PrintCostInputs(BaseModel):
    """Entrada de la calculadora; también es lo que se persiste (RF-58/59).

    Defaults = variante EUR literal de la fuente (`o.EUR` del script de Prusa).
    """

    currency: Literal["USD", "EUR", "GBP", "CZK"] = "EUR"
    # Impresión (RF-51)
    hours: int = 0
    minutes: int = 0
    weight_g: float = 0.0
    copies: int = 1
    # Filamento (RF-52)
    spool_price: float = 29.99
    spool_weight_g: float = 1000.0
    markup_percent: float = 20.0
    # Electricidad opcional (RF-53)
    electricity_enabled: bool = False
    power_w: float = 100.0
    energy_price: float = 0.2
    # Mano de obra opcional (RF-54)
    labor_enabled: bool = True
    prep_minutes: float = 0.0
    prep_rate: float = 15.0
    post_minutes: float = 0.0
    post_rate: float = 15.0
    # Impresora opcional / amortización (RF-55)
    machine_enabled: bool = False
    printer_price: float = 780.0
    investment_years: float = 2.0
    daily_usage_hours: float = 6.0
    repair_percent: float = 5.0
    # Otros + IVA (RF-56)
    other_costs: float = 0.0
    vat_percent: float = 0.0


class PrintCostBreakdown(BaseModel):
    """Salida numérica: subtotales + total + avisos en español (RF-61/62).

    `None` = sección desactivada → la vista la muestra como «—» (RF-57).
    """

    time_hours: float
    filament: float
    electricity: float | None = None
    labor: float | None = None
    machine: float | None = None
    others: float
    total: float
    messages: list[str] = Field(default_factory=list)


def _sanitized(value: float | int, field: str, messages: list[str]) -> float:
    """RF-60/61/62: no finito → 0; negativo → 0; siempre con aviso en español."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        messages.append(f"«{field}» no es un número válido: se usa 0.")
        return 0.0
    if not math.isfinite(number):
        messages.append(f"«{field}» no es un valor válido: se usa 0.")
        return 0.0
    if number < 0:
        messages.append(f"Se ignoró el valor negativo de «{field}».")
        return 0.0
    return number


def _sanitized_inputs(inputs: PrintCostInputs, messages: list[str]) -> PrintCostInputs:
    """Copia con TODO el dominio numérico saneado (RF-60/62 + `copies` RF-51)."""
    return PrintCostInputs(
        currency=inputs.currency,
        hours=int(_sanitized(inputs.hours, "Horas", messages)),
        minutes=int(_sanitized(inputs.minutes, "Minutos", messages)),
        weight_g=_sanitized(inputs.weight_g, "Peso del modelo", messages),
        copies=int(max(1.0, _sanitized(inputs.copies, "Copias", messages))),
        spool_price=_sanitized(inputs.spool_price, "Precio de la bobina", messages),
        spool_weight_g=_sanitized(inputs.spool_weight_g, "Peso de la bobina", messages),
        markup_percent=_sanitized(inputs.markup_percent, "Margen", messages),
        electricity_enabled=inputs.electricity_enabled,
        power_w=_sanitized(inputs.power_w, "Potencia", messages),
        energy_price=_sanitized(inputs.energy_price, "Precio de la electricidad", messages),
        labor_enabled=inputs.labor_enabled,
        prep_minutes=_sanitized(inputs.prep_minutes, "Minutos de preparación", messages),
        prep_rate=_sanitized(inputs.prep_rate, "Tarifa de preparación", messages),
        post_minutes=_sanitized(inputs.post_minutes, "Minutos de postproceso", messages),
        post_rate=_sanitized(inputs.post_rate, "Tarifa de postproceso", messages),
        machine_enabled=inputs.machine_enabled,
        printer_price=_sanitized(inputs.printer_price, "Precio de la impresora", messages),
        investment_years=_sanitized(inputs.investment_years, "Años de amortización", messages),
        daily_usage_hours=_sanitized(inputs.daily_usage_hours, "Uso diario", messages),
        repair_percent=_sanitized(inputs.repair_percent, "Reparaciones", messages),
        other_costs=_sanitized(inputs.other_costs, "Otros costes", messages),
        vat_percent=_sanitized(inputs.vat_percent, "IVA", messages),
    )


def calculate_print_cost(inputs: PrintCostInputs) -> PrintCostBreakdown:
    """Calcula el desglose de precio (RF-51…RF-56) sanitizando la entrada.

    Nunca lanza por valores imposibles (RF-60/61/62) y jamás devuelve
    NaN/Infinity: los importes no finitos se sustituyen por 0 con aviso.
    """
    messages: list[str] = []
    clean = _sanitized_inputs(inputs, messages)

    # RF-51: tiempo en horas decimales × copias (mínimo 1 copia)
    time_hours = (clean.hours + clean.minutes / 60.0) * clean.copies

    # Guarda RF-61: el peso de la bobina nunca llega al denominador
    if clean.spool_weight_g <= 0:
        messages.append(
            "No se puede calcular el filamento: el peso de la bobina debe ser mayor que 0."
        )
        filament = 0.0
    else:
        # RF-52: precio bobina ÷ peso bobina × peso × copias × (1 + margen/100)
        filament = (
            clean.spool_price
            / clean.spool_weight_g
            * clean.weight_g
            * clean.copies
            * (1.0 + clean.markup_percent / 100.0)
        )

    if not clean.electricity_enabled:
        electricity: float | None = None
    else:
        # RF-53: tiempo(h) × precio/kWh × W ÷ 1000
        electricity = time_hours * clean.energy_price * clean.power_w / 1000.0

    if not clean.labor_enabled:
        labor: float | None = None
    else:
        # RF-54: prep(min)÷60×tarifa + post(min)÷60×tarifa
        labor = (
            clean.prep_minutes / 60.0 * clean.prep_rate
            + clean.post_minutes / 60.0 * clean.post_rate
        )

    if not clean.machine_enabled:
        machine: float | None = None
    elif clean.investment_years <= 0 or clean.daily_usage_hours <= 0:
        # RF-61: división por cero en la amortización
        messages.append(
            "No se puede calcular la impresora: los años de amortización y el uso "
            "diario deben ser mayores que 0."
        )
        machine = 0.0
    else:
        # RF-55: precio×(1+rep./100) ÷ (años×365×24) × (24/uso diario) × tiempo(h)
        machine = (
            clean.printer_price
            * (1.0 + clean.repair_percent / 100.0)
            / (clean.investment_years * 365.0 * 24.0)
            * (24.0 / clean.daily_usage_hours)
            * time_hours
        )

    # RF-56: Σ secciones activas + otros, × (1 + IVA)
    subtotal = filament + (electricity or 0.0) + (labor or 0.0) + (machine or 0.0)
    total = (subtotal + clean.other_costs) * (1.0 + clean.vat_percent / 100.0)
    if not math.isfinite(total):
        messages.append("El precio final no es un valor válido: se usa 0.")
        total = 0.0

    return PrintCostBreakdown(
        time_hours=time_hours,
        filament=filament,
        electricity=electricity,
        labor=labor,
        machine=machine,
        others=clean.other_costs,
        total=total,
        messages=messages,
    )
