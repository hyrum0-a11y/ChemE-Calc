"""Solve a formula for any one of its variables, with unit handling."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

import pint

from chemecalc.errors import CalcError
from chemecalc.model import Condition, ExplicitFormula, Formula
from chemecalc.registry import get_calculator
from chemecalc.units import Q_, ureg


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


def _to_quantity(formula: Formula, key: str, value: float, unit: str, p_atm: float = 101325.0) -> pint.Quantity:
    var = formula.var(key)
    unit = unit or var.default_unit
    try:
        if unit in GAUGE:  # gauge pressure: add the atmosphere
            q = Q_(float(value), GAUGE[unit]).to("Pa") + Q_(p_atm, "Pa")
        else:
            q = Q_(float(value), unit)
    except (pint.errors.UndefinedUnitError, pint.errors.DefinitionSyntaxError, AttributeError, TypeError, ValueError) as e:
        raise CalcError(f"{var.name}: unknown unit '{unit}'") from e
    if q.dimensionality != ureg(var.dimension).dimensionality:
        raise CalcError(f"{var.name}: '{unit}' is not a unit of {var.dimension}")
    q = q.to_base_units()
    if var.positive and q.magnitude <= 0:
        raise CalcError(f"{var.name} must be greater than zero (absolute)")
    return q


# Gauge pressure units: value + local atmospheric pressure = absolute pressure.
GAUGE = {"psig": "psi", "barg": "bar", "kPag": "kPa"}
P_ATM_KEY = "P_atm"  # a condition with this key sets the atmospheric pressure for gauge inputs
STD_ATM = 101325.0  # Pa


def _quantity(name: str, value: float, unit: str, dimension: str) -> float:
    """value in `unit` -> magnitude in `dimension`, or CalcError."""
    try:
        q = Q_(float(value), unit)
    except (pint.errors.UndefinedUnitError, pint.errors.DefinitionSyntaxError, AttributeError, TypeError, ValueError) as e:
        raise CalcError(f"{name}: unknown unit '{unit}'") from e
    if q.dimensionality != ureg(dimension).dimensionality:
        raise CalcError(f"{name}: '{unit}' is not a unit of {dimension}")
    return float(q.to(dimension).magnitude)


def _conditions(conds: tuple[Condition, ...], inputs: Inputs) -> dict[str, object]:
    """Parse the optional conditions present in `inputs` (pressures made absolute)."""
    out: dict[str, object] = {}
    p_atm = STD_ATM
    by_key = {c.key: c for c in conds}
    order = sorted((k for k in inputs if k in by_key), key=lambda k: k != P_ATM_KEY)  # P_atm first
    for key in order:
        c = by_key[key]
        value, unit = inputs[key]
        unit = unit or (c.default[1] if c.default else c.units[0])
        if c.dimension is None:
            if unit not in c.units:
                raise CalcError(f"{c.name}: choose one of {', '.join(c.labels.get(u, u) for u in c.units)}")
            out[key] = unit
            continue
        gauge = unit in GAUGE
        m = _quantity(c.name, value, GAUGE.get(unit, unit), c.dimension)
        if gauge:
            m += p_atm
        if c.positive and m <= 0:
            raise CalcError(f"{c.name} must be greater than zero (absolute)"
                            + (" — check the atmospheric pressure" if gauge else ""))
        if key == P_ATM_KEY:
            p_atm = m
        out[key] = m
    return out


def solve(calc_id: str, solve_for: str, inputs: Inputs, output_unit: str | None = None) -> Result:
    try:
        formula = get_calculator(calc_id)
    except KeyError as e:
        raise CalcError(str(e)) from None
    keys = [v.key for v in formula.variables]
    if solve_for not in keys:
        raise CalcError(f"'{solve_for}' is not a variable of {formula.name}")
    if formula.solvable is not None and solve_for not in formula.solvable:
        raise CalcError(f"{formula.name} can't be solved for {formula.var(solve_for).name.lower()}")

    conds = _conditions(formula.conditions, inputs)
    p_atm = float(conds.get(P_ATM_KEY, STD_ATM))
    known: dict[str, pint.Quantity] = {}
    for key in keys:
        if key == solve_for:
            continue
        if key in inputs:
            value, unit = inputs[key]
        elif formula.var(key).default:
            value, unit = formula.var(key).default
        else:
            raise CalcError(f"Missing input: {formula.var(key).name}")
        known[key] = _to_quantity(formula, key, value, unit, p_atm)

    target = formula.var(solve_for)
    if isinstance(formula, ExplicitFormula):
        si_known = {k: float(q.to(formula.var(k).dimension).magnitude) for k, q in known.items()}
        x = formula.solve_fn(solve_for, si_known | conds)
        if target.positive and not x > 0:
            raise CalcError(f"No positive {target.name.lower()} fits these inputs; check them")
        answer = Q_(x, target.dimension)
    else:
        # constant = prod(x_i ** a_i)  =>  x_k = (constant / prod_{i!=k} x_i ** a_i) ** (1 / a_k)
        rest = Q_(1.0, "dimensionless")
        for key, q in known.items():
            rest = rest * q ** formula.exponents[key]
        constant = ureg(formula.constant)
        a_k = formula.exponents[solve_for]
        answer = ((constant / rest) ** (1.0 / a_k)).to_base_units()

    si = answer.to(target.dimension)
    unit = output_unit or target.default_unit
    try:
        out = (si.to("Pa") - Q_(p_atm, "Pa")).to(GAUGE[unit]) if unit in GAUGE else si.to(unit)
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
        values.update(conds)
        result.extras.update(formula.extras(values))
    return result
