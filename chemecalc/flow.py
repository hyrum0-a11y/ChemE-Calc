"""Mean velocity in a round pipe from a volumetric or mass flow rate: v = Q / (πD²/4)."""

from __future__ import annotations

import math

import pint

from chemecalc.errors import CalcError
from chemecalc.units import Q_, ureg

VOLUME_FLOW_UNITS = ("m**3/h", "L/min", "L/s", "gal/min", "ft**3/min", "oil_barrel/day", "m**3/s")
MASS_FLOW_UNITS = ("kg/h", "kg/s", "t/day", "lb/h", "short_ton/day")
FLOW_UNITS = VOLUME_FLOW_UNITS + MASS_FLOW_UNITS


def _q(label: str, value: float, unit: str) -> pint.Quantity:
    try:
        return Q_(float(value), unit)
    except (pint.errors.UndefinedUnitError, pint.errors.DefinitionSyntaxError, AttributeError, TypeError,
            ValueError) as e:
        raise CalcError(f"{label}: unknown unit '{unit}'") from e


def velocity(flow: tuple[float, str], D: tuple[float, str], rho: tuple[float, str] | None = None,
             unit: str = "m/s") -> float:
    """Mean velocity (in `unit`) for a flow through a round pipe of inside diameter D.

    A mass flow needs the density `rho`; a volumetric flow doesn't. ("gal" is the US gallon.)
    """
    q = _q("Flow rate", *flow)
    d = _q("Diameter", *D)
    if q.magnitude <= 0 or d.magnitude <= 0:
        raise CalcError("Flow rate and diameter must be greater than zero")
    if d.dimensionality != ureg.m.dimensionality:
        raise CalcError("Diameter must be a length")
    if q.dimensionality == (ureg.kg / ureg.s).dimensionality:
        if rho is None:
            raise CalcError("A mass flow needs the density: enter ρ first")
        r = _q("Density", *rho)
        if r.dimensionality != (ureg.kg / ureg.m ** 3).dimensionality or r.magnitude <= 0:
            raise CalcError("Density must be a positive density")
        q = q / r
    elif q.dimensionality != (ureg.m ** 3 / ureg.s).dimensionality:
        raise CalcError(f"'{flow[1]}' is not a volumetric or mass flow unit")
    v = (q / (math.pi * d ** 2 / 4)).to("m/s")
    try:
        return float(v.to(unit).magnitude)
    except pint.errors.DimensionalityError as e:
        raise CalcError(f"'{unit}' is not a velocity unit") from e


def flow_rate(v: tuple[float, str], D: tuple[float, str], unit: str, rho: tuple[float, str] | None = None) -> float:
    """Volumetric or mass flow (in `unit`) for a mean velocity v in a round pipe of inside diameter D."""
    vq, d = _q("Velocity", *v), _q("Diameter", *D)
    if d.dimensionality != ureg.m.dimensionality or vq.dimensionality != (ureg.m / ureg.s).dimensionality:
        raise CalcError("Need a velocity and a diameter")
    q = vq * math.pi * d ** 2 / 4
    target = _q("Flow unit", 1, unit)
    if target.dimensionality == (ureg.kg / ureg.s).dimensionality:
        if rho is None:
            raise CalcError("A mass flow needs the density: enter ρ first")
        q = q * _q("Density", *rho)
    try:
        return float(q.to(unit).magnitude)
    except pint.errors.DimensionalityError as e:
        raise CalcError(f"'{unit}' is not a volumetric or mass flow unit") from e
