"""Solve one calculator for many cases at once: the spreadsheet grid and the Python API.

    >>> from chemecalc import solve_table
    >>> rows = solve_table("reynolds", "Re",
    ...     [{"v": 0.5}, {"v": 1.0}, {"v": 2.0}],
    ...     units={"rho": "kg/m**3", "v": "m/s", "D": "m", "mu": "Pa*s"},
    ...     common={"rho": 998, "D": 0.05, "mu": 1.0e-3})
    >>> [round(r["value"]) for r in rows]
    [24950, 49900, 99800]

Each row is a mapping of variable (or condition) key to either a number, read in
`units[key]` (or the variable's default unit), or a ``(value, unit)`` pair. `common`
values apply to every row unless the row gives its own. A row that can't be solved
gets ``{"error": "..."}`` instead of stopping the whole table.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from chemecalc.errors import CalcError
from chemecalc.registry import get_calculator
from chemecalc.solver import solve

Cell = float | int | tuple[float, str]
MAX_ROWS = 1000


def _cell(value: Cell, unit: str) -> tuple[float, str]:
    if isinstance(value, (tuple, list)):
        v, u = value
        return float(v), str(u or unit)
    return float(value), unit


def solve_table(calc_id: str, solve_for: str, rows: Iterable[Mapping[str, Cell]], *,
                units: Mapping[str, str] | None = None, output_unit: str | None = None,
                common: Mapping[str, Cell] | None = None) -> list[dict[str, Any]]:
    """Solve `calc_id` for `solve_for` once per row.

    Returns one dict per row: ``{"value", "unit", "si_value", "si_unit", "extras"}``,
    or ``{"error": message}`` for a row whose inputs don't solve.
    """
    try:
        formula = get_calculator(calc_id)
    except KeyError as e:
        raise CalcError(str(e)) from None
    rows = list(rows)
    if len(rows) > MAX_ROWS:
        raise CalcError(f"At most {MAX_ROWS} rows at a time")
    units = dict(units or {})
    defaults = {v.key: v.default_unit for v in formula.variables}
    defaults.update({c.key: (c.default[1] if c.default else c.units[0]) for c in formula.conditions})
    out: list[dict[str, Any]] = []
    for row in rows:
        merged = {**(common or {}), **row}
        try:
            inputs = {k: _cell(v, units.get(k) or defaults.get(k, "")) for k, v in merged.items()
                      if k != solve_for and v is not None}
            r = solve(calc_id, solve_for, inputs, output_unit or units.get(solve_for))
        except CalcError as e:
            out.append({"error": str(e)})
            continue
        except (TypeError, ValueError, ArithmeticError) as e:
            out.append({"error": f"Can't solve this row: {e}"})
            continue
        out.append({"value": r.value, "unit": r.unit, "si_value": r.si_value, "si_unit": r.si_unit,
                    "extras": dict(r.extras)})
    return out
