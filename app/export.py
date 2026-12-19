"""CSV export of saved calculations (opens in Excel, Google Sheets, pandas)."""

from __future__ import annotations

import csv
import io
from typing import Iterable

from app.models import Calculation
from chemecalc import CALCULATORS


def _label(calc, key: str) -> str:
    """Column label for a variable or condition key, e.g. "ρ · Density"."""
    if calc is not None:
        for v in calc.variables:
            if v.key == key:
                return f"{v.symbol} · {v.name}"
        for c in calc.conditions:
            if c.key == key:
                return f"{c.symbol} · {c.name}" if c.symbol else c.name
    return key


def calculations_csv(items: Iterable[Calculation]) -> str:
    """One row per saved calculation. Each variable gets a value and a unit column; the
    solved-for variable holds the result. Several calculators share a file by column label."""
    items = list(items)
    cols: list[str] = []  # value labels in first-seen order (calculator's variable order)
    extras: list[str] = []
    rows = []
    for it in items:
        calc = CALCULATORS.get(it.calculator)
        keys = [v.key for v in calc.variables] + [c.key for c in calc.conditions] if calc else []
        keys += [k for k in [it.solve_for, *it.inputs] if k not in keys]
        values: dict[str, tuple[object, str]] = {}
        for k in keys:
            if k == it.solve_for:
                values[_label(calc, k)] = (it.result_value, it.result_unit)
            elif k in it.inputs:
                x = it.inputs[k]
                cond = next((c for c in calc.conditions if c.key == k), None) if calc else None
                if cond is not None and cond.dimension is None:  # a choice: its label, no unit
                    values[_label(calc, k)] = (cond.labels.get(x["unit"], x["unit"]), "")
                else:
                    values[_label(calc, k)] = (x["value"], x["unit"])
        for label in values:
            if label not in cols:
                cols.append(label)
        for k in it.result_extras or {}:
            if k not in extras:
                extras.append(k)
        rows.append((it, calc, values))

    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["Name", "Calculator", "Solved for", "Saved (UTC)",
                *[h for c in cols for h in (c, f"{c.split(' · ')[0]} unit")],
                *[k.capitalize() if k == "regime" else k for k in extras], "Fluid", "Notes"])
    for it, calc, values in rows:
        fluid = ""
        if it.fluid:
            f = it.fluid
            fluid = " ".join(str(x) for x in [f.get("name") or f.get("substance"), f.get("phase")] if x)
        w.writerow([
            it.name, calc.name if calc else it.calculator, _label(calc, it.solve_for),
            it.updated_at.strftime("%Y-%m-%d %H:%M"),
            *[x for c in cols for x in (values.get(c) or ("", ""))],
            *[(it.result_extras or {}).get(k, "") for k in extras],
            fluid, it.notes or "",
        ])
    # BOM so Excel reads UTF-8 (ρ, μ, ³) correctly.
    return "\ufeff" + buf.getvalue()
