"""Solve a formula for any one of its variables, with unit handling."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

import pint

from chemecalc.model import PowerLawFormula
from chemecalc.registry import get_calculator
from chemecalc.units import Q_, ureg


class CalcError(ValueError):
    """Bad input: unknown variable, wrong units, non-physical value, ..."""


@dataclass
class Result:
    calculator: str
    solve_for: str
    value: float
    unit: str
    si_value: float
    si_unit: str
    extras: dict[str, str] = field(default_factory=dict)


Inputs = Mapping[str, tuple[float, str]]  # key -> (value, unit)


def _to_quantity(formula: PowerLawFormula, key: str, value: float, unit: str) -> pint.Quantity:
    var = formula.var(key)
    unit = unit or var.default_unit
    try:
        q = Q_(float(value), unit)
    except (pint.errors.UndefinedUnitError, pint.errors.DefinitionSyntaxError, AttributeError, TypeError, ValueError) as e:
        raise CalcError(f"{var.name}: unknown unit '{unit}'") from e
    if q.dimensionality != ureg(var.dimension).dimensionality:
        raise CalcError(f"{var.name}: '{unit}' is not a unit of {var.dimension}")
    q = q.to_base_units()
    if var.positive and q.magnitude <= 0:
        raise CalcError(f"{var.name} must be greater than zero (absolute)")
    return q


def solve(calc_id: str, solve_for: str, inputs: Inputs, output_unit: str | None = None) -> Result:
    try:
        formula = get_calculator(calc_id)
    except KeyError as e:
        raise CalcError(str(e)) from None
    keys = [v.key for v in formula.variables]
    if solve_for not in keys:
        raise CalcError(f"'{solve_for}' is not a variable of {formula.name}")

    known: dict[str, pint.Quantity] = {}
    for key in keys:
        if key == solve_for:
            continue
        if key not in inputs:
            raise CalcError(f"Missing input: {formula.var(key).name}")
        value, unit = inputs[key]
        known[key] = _to_quantity(formula, key, value, unit)

    # constant = prod(x_i ** a_i)  =>  x_k = (constant / prod_{i!=k} x_i ** a_i) ** (1 / a_k)
    rest = Q_(1.0, "dimensionless")
    for key, q in known.items():
        rest = rest * q ** formula.exponents[key]
    constant = ureg(formula.constant)
    a_k = formula.exponents[solve_for]
    answer = ((constant / rest) ** (1.0 / a_k)).to_base_units()

    target = formula.var(solve_for)
    si = answer.to(target.dimension)
    unit = output_unit or target.default_unit
    try:
        out = si.to(unit)
    except (pint.errors.DimensionalityError, pint.errors.UndefinedUnitError, AttributeError) as e:
        raise CalcError(f"Can't express {target.name} in '{unit}'") from e

    result = Result(
        calculator=calc_id,
        solve_for=solve_for,
        value=float(out.magnitude),
        unit=unit,
        si_value=float(si.magnitude),
        si_unit=target.dimension,
    )
    if formula.extras:
        values = {k: float(q.to(formula.var(k).dimension).magnitude) for k, q in known.items()}
        values[solve_for] = result.si_value
        result.extras.update(formula.extras(values))
    return result
