"""Tanks: liquid volume ↔ level for vertical and horizontal cylinders and spheres, time to
fill or empty at a constant flow, and gravity drain time through a hole in the bottom.
"""

from __future__ import annotations

import math
from typing import Mapping

from chemecalc.errors import CalcError
from chemecalc.formulas.common import HEAD_UNITS, L_UNITS, Q_UNITS, V_UNITS, G, g, volume
from chemecalc.model import Condition, ExplicitFormula, PowerLawFormula, Variable
from chemecalc.numeric import find_root

CATEGORY = "Tanks"
RHO_C = Condition("rho", "Liquid density (for the mass held)", "ρ", "kg/m**3", ("kg/m**3", "g/cm**3", "lbm/ft**3"))
RHO_C_DEF = "Optional. Liquid density, to show the mass of liquid in the tank."
LEN_UNITS = ("m", "ft", "in", "mm", "cm")


def _fill_extras(v_liq: float, v_full: float, v: Mapping[str, float]) -> dict[str, str]:
    out = {"Liquid volume": volume(v_liq), "Full capacity": volume(v_full),
           "Percent full": f"{g(v_liq / v_full * 100)} %"}
    if "rho" in v:
        m = v_liq * v["rho"]
        out["Liquid mass"] = f"{g(m / 1000)} t · {g(m)} kg · {g(m / 0.45359237)} lb"
    return out


def _level_check(h: float, top: float) -> None:
    if h > top * (1 + 1e-9):
        raise CalcError("Level is above the top of the tank (more than full)")


# --- Vertical cylinder ---------------------------------------------------------------

VERTICAL = PowerLawFormula(
    id="tank_vertical",
    name="Tank volume, vertical cylinder",
    category=CATEGORY,
    equation="V = (π/4)·D²·h",
    description="Liquid volume in an upright cylindrical tank from its level, or the level for a volume. Flat "
                "bottom.",
    variables=(
        Variable("V", "Liquid volume", "V", "m**3", "m**3", V_UNITS),
        Variable("D", "Tank inside diameter", "D", "m", "m", LEN_UNITS),
        Variable("h", "Liquid level", "h", "m", "m", LEN_UNITS),
    ),
    # pi/4 = V / (D^2 h)
    exponents={"V": 1, "D": -2, "h": -1},
    constant="pi/4",
    extras=lambda v: {"Liquid volume": volume(v["V"]),
                      "Volume per unit of level": f"{g(math.pi / 4 * v['D'] ** 2)} m³/m · "
                                                  f"{g(math.pi / 4 * v['D'] ** 2 / 0.003785411784 * 0.0254)} gal/in"}
                     | ({"Liquid mass": f"{g(v['V'] * v['rho'] / 1000)} t · {g(v['V'] * v['rho'] / 0.45359237)} lb"}
                        if "rho" in v else {}),
    conditions=(RHO_C,),
    conditions_label="Contents (optional)",
    definitions={
        "V": "Volume of liquid in the tank.",
        "D": "Inside diameter of the shell.",
        "h": "Liquid level measured from the flat bottom.",
        "rho": RHO_C_DEF,
    },
    assumptions=(
        "Flat bottom. A dished or conical bottom holds a different volume below the shell: add it separately.",
        "Tank vertical and the level read from the bottom of the shell.",
    ),
    references=("Perry's Chemical Engineers' Handbook, 9th ed., Sec. 10 (storage of liquids).",),
)

# --- Horizontal cylinder -------------------------------------------------------------


def _segment(h: float, D: float) -> float:
    """Area of a circular segment of depth h in a circle of diameter D."""
    r = D / 2
    h = min(max(h, 0.0), D)
    return r * r * math.acos((r - h) / r) - (r - h) * math.sqrt(max(2 * r * h - h * h, 0.0))


def _horizontal_solve(key: str, v: Mapping[str, float]) -> float:
    if "h" in v and "D" in v:
        _level_check(v["h"], v["D"])
    if key == "V":
        return _segment(v["h"], v["D"]) * v["L"]
    if key == "L":
        return v["V"] / _segment(v["h"], v["D"])
    if key == "h":
        frac = v["V"] / (math.pi / 4 * v["D"] ** 2 * v["L"])
        if frac > 1 + 1e-9:
            raise CalcError("Volume is more than the tank holds when full")
        return find_root(lambda h: _segment(h, v["D"]) * v["L"] / v["V"] - 1, 0, v["D"], what="level")
    # D: the smallest diameter with the level inside it
    return find_root(lambda D: (_segment(v["h"], D) * v["L"] / v["V"] - 1) if D >= v["h"] else None,
                     v["h"], 10 * max(v["h"], (3 * v["V"] / v["L"] / (4 * v["h"] ** 1.5)) ** 2), log=True, what="diameter",
                     prefer="first")


HORIZONTAL = ExplicitFormula(
    id="tank_horizontal",
    name="Tank volume, horizontal cylinder",
    category=CATEGORY,
    equation="V = L·[R²·acos((R−h)/R) − (R−h)·√(2Rh − h²)]",
    description="Liquid volume in a horizontal cylindrical tank (or pipe) from its level, or the level for a "
                "volume: a dip-chart calculator. Flat ends.",
    variables=(
        Variable("V", "Liquid volume", "V", "m**3", "m**3", V_UNITS),
        Variable("D", "Tank inside diameter", "D", "m", "m", LEN_UNITS),
        Variable("L", "Shell length (straight side)", "L", "m", "m", LEN_UNITS),
        Variable("h", "Liquid level (depth)", "h", "m", "m", LEN_UNITS),
    ),
    solve_fn=_horizontal_solve,
    extras=lambda v: _fill_extras(v["V"], math.pi / 4 * v["D"] ** 2 * v["L"], v),
    conditions=(RHO_C,),
    conditions_label="Contents (optional)",
    definitions={
        "V": "Volume of liquid in the tank.",
        "D": "Inside diameter of the shell (R = D/2).",
        "L": "Length of the cylindrical shell between the ends.",
        "h": "Depth of liquid measured from the bottom of the shell.",
        "rho": RHO_C_DEF,
    },
    assumptions=(
        "Flat ends. Dished heads add volume: a 2:1 elliptical head holds π·D³/24 when full (each), a hemispherical "
        "head π·D³/12; add their partial volume separately.",
        "Tank level (horizontal axis).",
    ),
    references=("Perry's Chemical Engineers' Handbook, 9th ed., Sec. 10 (volume of partially filled horizontal "
                "tanks).",),
)

# --- Sphere --------------------------------------------------------------------------


def _sphere_solve(key: str, v: Mapping[str, float]) -> float:
    if "h" in v and "D" in v:
        _level_check(v["h"], v["D"])
    if key == "V":
        return math.pi * v["h"] ** 2 * (1.5 * v["D"] - v["h"]) / 3
    if key == "D":  # V = pi h^2 (3D/2 - h)/3  ->  D = (2/3)(3V/(pi h^2) + h)
        return 2 / 3 * (3 * v["V"] / (math.pi * v["h"] ** 2) + v["h"])
    if v["V"] > math.pi / 6 * v["D"] ** 3 * (1 + 1e-9):
        raise CalcError("Volume is more than the sphere holds when full")
    return find_root(lambda h: math.pi * h ** 2 * (1.5 * v["D"] - h) / 3 / v["V"] - 1, 0, v["D"], what="level")


SPHERE = ExplicitFormula(
    id="tank_sphere",
    name="Tank volume, sphere",
    category=CATEGORY,
    equation="V = π·h²·(3R − h) / 3",
    description="Liquid volume in a spherical tank from its level, or the level for a volume.",
    variables=(
        Variable("V", "Liquid volume", "V", "m**3", "m**3", V_UNITS),
        Variable("D", "Sphere inside diameter", "D", "m", "m", LEN_UNITS),
        Variable("h", "Liquid level (depth)", "h", "m", "m", LEN_UNITS),
    ),
    solve_fn=_sphere_solve,
    extras=lambda v: _fill_extras(v["V"], math.pi / 6 * v["D"] ** 3, v),
    conditions=(RHO_C,),
    conditions_label="Contents (optional)",
    definitions={
        "V": "Volume of liquid in the sphere.",
        "D": "Inside diameter of the sphere (R = D/2).",
        "h": "Depth of liquid from the bottom of the sphere.",
        "rho": RHO_C_DEF,
    },
    assumptions=("Perfect sphere; nozzles and internals neglected.",),
    references=("Perry's Chemical Engineers' Handbook, 9th ed., Sec. 10.",),
)

# --- Fill or empty time at a constant flow -------------------------------------------

TIME_UNITS = ("min", "hr", "s", "day")
FILL_TIME = PowerLawFormula(
    id="fill_time",
    name="Fill or empty time (constant flow)",
    category=CATEGORY,
    equation="t = V / Q",
    description="Time to fill or pump out a volume at a steady flow, or the flow needed to do it in a given time.",
    variables=(
        Variable("t", "Time", "t", "s", "min", TIME_UNITS),
        Variable("V", "Volume to fill or empty", "V", "m**3", "m**3", V_UNITS),
        Variable("Q", "Volume flow (net in or out)", "Q", "m**3/s", "m**3/h", Q_UNITS),
    ),
    exponents={"V": 1, "t": -1, "Q": -1},
    extras=lambda v: {"Time": f"{g(v['t'] / 60)} min · {g(v['t'] / 3600)} h · {g(v['t'] / 86400)} days"},
    definitions={
        "t": "Time to move the volume.",
        "V": "Volume to fill or empty (e.g. from the tank volume calculators: full minus current).",
        "Q": "Net flow: inflow minus outflow if both run at once.",
    },
    assumptions=("Constant flow. A gravity drain slows as the level falls: use Gravity drain time.",),
)

# --- Gravity drain time --------------------------------------------------------------


def _drain_solve(key: str, v: Mapping[str, float]) -> float:
    # t = (D/d)^2 / Cd * sqrt(2/g) * (sqrt(h1) - sqrt(h2))
    if key == "t":
        if v["h2"] > v["h1"]:
            raise CalcError("Final level must be below the starting level")
        return (v["D"] / v["d"]) ** 2 / v["Cd"] * math.sqrt(2 / G) * (math.sqrt(v["h1"]) - math.sqrt(v["h2"]))
    if key in ("h1", "h2"):
        s = v["t"] * v["Cd"] * (v["d"] / v["D"]) ** 2 / math.sqrt(2 / G)  # sqrt(h1) - sqrt(h2)
        if key == "h1":
            return (math.sqrt(v["h2"]) + s) ** 2
        if s > math.sqrt(v["h1"]):
            raise CalcError("The tank empties to the hole before this time")
        return (math.sqrt(v["h1"]) - s) ** 2
    if v["h2"] >= v["h1"]:
        raise CalcError("Final level must be below the starting level")
    k = math.sqrt(2 / G) * (math.sqrt(v["h1"]) - math.sqrt(v["h2"]))  # t = (D/d)^2 / Cd * k
    if key == "Cd":
        return (v["D"] / v["d"]) ** 2 * k / v["t"]
    if key == "d":
        return v["D"] * math.sqrt(k / (v["Cd"] * v["t"]))
    return v["d"] * math.sqrt(v["t"] * v["Cd"] / k)  # D


def _drain_extras(v: Mapping[str, float]) -> dict[str, str]:
    a = math.pi / 4 * v["d"] ** 2
    q0 = v["Cd"] * a * math.sqrt(2 * G * v["h1"])
    return {"Time": f"{g(v['t'] / 60)} min · {g(v['t'] / 3600)} h",
            "Starting flow": f"{g(q0 * 3600)} m³/h · {g(q0 / 0.003785411784 * 60)} US gpm",
            "Volume drained": volume(math.pi / 4 * v["D"] ** 2 * (v["h1"] - v["h2"]))}


DRAIN = ExplicitFormula(
    id="drain_time",
    name="Gravity drain time (Torricelli)",
    category=CATEGORY,
    equation="t = (A_tank / (Cd·A_hole)) · √(2/g) · (√h₁ − √h₂)",
    description="Time for a vertical tank to drain by gravity through a hole or short nozzle in the bottom, from "
                "one level to another, or the hole size to drain it in a given time.",
    variables=(
        Variable("t", "Drain time", "t", "s", "min", TIME_UNITS),
        Variable("D", "Tank inside diameter", "D", "m", "m", LEN_UNITS),
        Variable("d", "Hole or nozzle diameter", "d", "m", "mm", L_UNITS),
        Variable("Cd", "Discharge coefficient", "Cd", "dimensionless", "dimensionless", ("dimensionless",),
                 default=(0.61, "dimensionless"),
                 choices=(("Sharp-edged hole", 0.61, "dimensionless"), ("Short tube / nozzle stub", 0.82,
                                                                        "dimensionless"),
                          ("Rounded entrance", 0.97, "dimensionless"))),
        Variable("h1", "Starting liquid level above the hole", "h₁", "m", "m", HEAD_UNITS),
        Variable("h2", "Final liquid level above the hole", "h₂", "m", "m", HEAD_UNITS, positive=False,
                 default=(0.0, "m")),
    ),
    solve_fn=_drain_solve,
    extras=_drain_extras,
    definitions={
        "t": "Time for the level to fall from h₁ to h₂.",
        "D": "Inside diameter of the (vertical, cylindrical) tank.",
        "d": "Diameter of the outlet hole or nozzle.",
        "Cd": "Discharge coefficient of the outlet: 0.61 sharp-edged hole, about 0.8 short nozzle, up to 0.97 "
              "well-rounded.",
        "h1": "Liquid height above the outlet at the start.",
        "h2": "Liquid height above the outlet at the end (0 = empty to the outlet).",
        "g": "Standard gravity g = 9.80665 m/s².",
    },
    assumptions=(
        "Open tank (or the same gas pressure above the liquid and at the outlet), vertical cylinder, outlet in the "
        "bottom discharging freely.",
        "Quasi-steady Torricelli flow v = Cd·√(2gh); hole small next to the tank. Pipe friction downstream of the "
        "outlet is neglected (it makes draining slower).",
    ),
    references=("Perry's Chemical Engineers' Handbook, 9th ed., Sec. 6 (tank draining).",),
)
