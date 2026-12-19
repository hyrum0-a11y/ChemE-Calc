"""Vapour pressure (Antoine equation) and humidity / dew point of moist air or gas."""

from __future__ import annotations

import math
from typing import Mapping

from chemecalc.errors import CalcError
from chemecalc.formulas.common import P_UNITS, R, T_UNITS, g, pressure, temp
from chemecalc.gas import _coolprop
from chemecalc.model import Condition, ExplicitFormula, Preset, Variable
from chemecalc.numeric import find_root

CATEGORY = "Vapor pressure & humidity"
MMHG = 133.322368  # Pa

# --- Antoine equation ----------------------------------------------------------------

# Basis of the constants: (pressure unit in Pa, temperature offset added to K)
BASES = {"mmHg_C": (MMHG, -273.15), "bar_K": (1e5, 0.0), "kPa_C": (1000.0, -273.15), "Pa_K": (1.0, 0.0)}
BASIS_LABELS = {"mmHg_C": "P in mmHg, T in °C (most handbooks)", "bar_K": "P in bar, T in K (NIST WebBook)",
                "kPa_C": "P in kPa, T in °C", "Pa_K": "P in Pa, T in K"}

# Constants fitted to the saturation curves of CoolProp's reference equations of state (water: IAPWS-95),
# P in mmHg and T in °C; largest error over the stated range in brackets.
ANTOINE = (
    ("water", "Water, 1–100 °C (0.2 %)", 8.08363, 1738.08, 234.14),
    ("water_hi", "Water, 100–200 °C (0.02 %)", 7.93049, 1645.732, 225.94),
    ("chlorine", "Chlorine, −60 to 40 °C (0.1 %)", 6.97972, 878.547, 248.28),
    ("ammonia", "Ammonia, −60 to 40 °C (0.1 %)", 7.47467, 968.072, 244.04),
    ("methanol", "Methanol, 0–100 °C (0.1 %)", 8.0906, 1588.136, 240.34),
    ("ethanol", "Ethanol, 0–100 °C (0.3 %)", 8.2055, 1651.673, 231.75),
    ("acetone", "Acetone, −10 to 100 °C (0.03 %)", 7.11414, 1206.467, 228.91),
    ("benzene", "Benzene, 10–120 °C (0.02 %)", 6.90084, 1208.062, 220.44),
    ("toluene", "Toluene, 10–140 °C (0.1 %)", 6.97299, 1355.749, 220.7),
    ("hexane", "n-Hexane, −10 to 100 °C (0.04 %)", 6.89256, 1178.889, 225.14),
)


def _antoine_solve(key: str, v: Mapping[str, float]) -> float:
    p_unit, t_off = BASES[v.get("basis", "mmHg_C")]
    A, B, C = v["A"], v["B"], v["C"]
    if key == "P":
        t = v["T"] + t_off
        if t + C <= 0:
            raise CalcError("T + C must be above zero: the temperature is far outside this equation's range")
        return 10 ** (A - B / (C + t)) * p_unit
    denom = A - math.log10(v["P"] / p_unit)
    if denom <= 0:
        raise CalcError("No temperature fits: the pressure is far outside this equation's range")
    return B / denom - C - t_off


ANTOINE_EQ = ExplicitFormula(
    id="antoine",
    name="Vapor pressure / boiling point (Antoine)",
    category=CATEGORY,
    equation="log₁₀ P = A − B / (C + T)",
    description="Vapour pressure of a pure liquid at a temperature, or its boiling point at a pressure (e.g. under "
                "vacuum), from Antoine constants. Pick a liquid or enter constants from a handbook.",
    variables=(
        Variable("P", "Vapour pressure", "P", "Pa", "kPa", P_UNITS[:7] + ("torr", "inHg")),
        Variable("T", "Temperature (boiling point at P)", "T", "K", "degC", T_UNITS),
        Variable("A", "Antoine constant A", "A", "dimensionless", "dimensionless", ("dimensionless",), positive=False),
        Variable("B", "Antoine constant B", "B", "dimensionless", "dimensionless", ("dimensionless",)),
        Variable("C", "Antoine constant C", "C", "dimensionless", "dimensionless", ("dimensionless",),
                 positive=False),
    ),
    solve_fn=_antoine_solve,
    solvable=("P", "T"),
    conditions=(Condition("basis", "Units of the constants", "", None, tuple(BASES), default=(0, "mmHg_C"),
                          labels=BASIS_LABELS),),
    conditions_label="Antoine constants are for",
    presets=tuple(Preset(i, lab, {"A": (a, "dimensionless"), "B": (b, "dimensionless"), "C": (c, "dimensionless"),
                                  "basis": (0, "mmHg_C")}) for i, lab, a, b, c in ANTOINE),
    preset_label="Liquid",
    preset_custom="Custom (enter A, B, C)",
    extras=lambda v: {"Vapour pressure": pressure(v["P"]) + f" · {g(v['P'] / MMHG)} mmHg",
                      "Boiling point at this pressure": temp(v["T"])},
    notes=("Pure fluids: the Look up on the Properties tab gives vapour pressure from full equations of state.",),
    definitions={
        "P": "Vapour (saturation) pressure of the pure liquid, absolute. The liquid boils when the pressure above it "
             "falls to this value.",
        "T": "Temperature of the liquid; when solving for T, the boiling point at pressure P.",
        "A": "Antoine constant A (depends on the pressure unit).",
        "B": "Antoine constant B (in the temperature unit).",
        "C": "Antoine constant C (in the temperature unit: C(K) = C(°C) − 273.15).",
        "basis": "Units the constants were fitted in. Handbook tables (Lange's, Perry's, Felder) mostly use mmHg and "
                 "°C; the NIST WebBook uses bar and K.",
    },
    assumptions=(
        "Valid only over the temperature range the constants were fitted to; extrapolation errors grow quickly.",
        "Pure component. For a solution (e.g. caustic or brine), the vapour pressure is lower: water activity × the "
        "pure-water value.",
        "Built-in constants are fitted to CoolProp's reference equations of state (water: IAPWS-95) over the range "
        "named, with the largest error shown.",
    ),
    references=("Poling, Prausnitz & O'Connell, The Properties of Gases and Liquids, 5th ed., §7-3.",
                "Bell et al., Ind. Eng. Chem. Res. 53 (2014) 2498 (CoolProp).",),
)

# --- Humidity and dew point ----------------------------------------------------------

M_W = 0.018015  # kg/mol
M_AIR = 0.028965
T_TRIPLE, P_TRIPLE = 273.16, 611.657


def _p_ice(T: float) -> float:
    """Vapour pressure over ice (Murphy & Koop 2005), T in K (> 110 K)."""
    return math.exp(9.550426 - 5723.265 / T + 3.53068 * math.log(T) - 0.00728332 * T)


def psat(T: float) -> float:
    """Saturation pressure of water (over ice below the triple point), Pa."""
    if T < 150:
        raise CalcError("Temperature too low for water vapour (below −123 °C)")
    if T < T_TRIPLE:
        return _p_ice(T)
    if T >= 647.096:
        raise CalcError("Above water's critical temperature (374 °C): no saturation")
    return _coolprop(lambda CP: CP.PropsSI("P", "T", T, "Q", 0, "Water"))


def tsat(p: float) -> float:
    """Dew (or frost) point: temperature where water's saturation pressure is p, K."""
    if p >= 22.064e6:
        raise CalcError("Water partial pressure above the critical pressure")
    if p >= P_TRIPLE:
        return _coolprop(lambda CP: CP.PropsSI("T", "P", p, "Q", 0, "Water"))
    return find_root(lambda t: _p_ice(t) / p - 1, 150, T_TRIPLE, what="frost point")


def _humid_solve(key: str, v: Mapping[str, float]) -> float:
    if "RH" in v and v["RH"] > 1:
        raise CalcError("Relative humidity can't be above 100 %")
    if key == "Tdp":
        return tsat(v["RH"] * psat(v["T"]))
    if key == "RH":
        if v["Tdp"] > v["T"] + 1e-9:
            raise CalcError("Dew point can't be above the temperature")
        return psat(v["Tdp"]) / psat(v["T"])
    return tsat(psat(v["Tdp"]) / v["RH"])  # T


def _humid_extras(v: Mapping[str, float]) -> dict[str, str]:
    P = v.get("P", 101325.0)
    pw = v["RH"] * psat(v["T"])
    if pw >= P:
        raise CalcError(f"Water vapour pressure {pw / 1000:.4g} kPa is above the total pressure: it would boil")
    w = M_W / M_AIR * pw / (P - pw)
    out = {
        "Water partial pressure": pressure(pw),
        "Humidity ratio (per dry air)": f"{g(w * 1000)} g/kg · {g(w * 7000)} grains/lb",
        "Absolute humidity": f"{g(pw * M_W / (R * v['T']) * 1000)} g/m³",
        "Water content": f"{g(pw / P * 100)} vol % · {g(pw / P * 1e6)} ppm(v)",
        "Dew point": temp(v["Tdp"]) + (" (frost point: over ice)" if v["Tdp"] < T_TRIPLE else ""),
    }
    return out


HUMIDITY = ExplicitFormula(
    id="humidity",
    name="Humidity and dew point",
    category=CATEGORY,
    equation="RH = p_w / p_sat(T),   p_sat(T_dp) = p_w",
    description="Dew point from temperature and relative humidity (or back), plus the water content of the air or "
                "gas: humidity ratio, absolute humidity and ppm(v).",
    variables=(
        Variable("T", "Temperature (dry bulb)", "T", "K", "degC", T_UNITS),
        Variable("RH", "Relative humidity", "RH", "dimensionless", "percent", ("percent", "dimensionless")),
        Variable("Tdp", "Dew point", "T_dp", "K", "degC", T_UNITS),
    ),
    solve_fn=_humid_solve,
    extras=_humid_extras,
    conditions=(Condition("P", "Total pressure (absolute)", "P", "Pa", ("kPa", "psia", "bar", "atm", "mmHg"),
                          default=(101.325, "kPa")),),
    conditions_label="Total pressure (for humidity ratio and ppm)",
    definitions={
        "T": "Temperature of the air or gas (dry-bulb).",
        "RH": "Relative humidity: water partial pressure ÷ saturation pressure at T. Below 0 °C it is taken over ice "
              "(weather stations report it over liquid water, which differs by up to about 20 % at −20 °C).",
        "Tdp": "Dew point: temperature at which the water vapour starts to condense when the gas is cooled at "
               "constant pressure. Below 0 °C it is the frost point.",
        "P": "Total absolute pressure of the gas; 101.325 kPa at sea level. Only the extras (humidity ratio, ppm) "
             "depend on it.",
    },
    assumptions=(
        "Water vapour behaves as an ideal gas mixed with air or another inert gas (Dalton's law); the small "
        "enhancement factor (about 0.5 % at 1 atm) is neglected.",
        "Saturation pressure from IAPWS-95 (CoolProp) above 0.01 °C and Murphy–Koop over ice below.",
        "Humidity ratio uses the molar mass of air: for another gas multiply by M_air/M_gas (28.965/M).",
    ),
    references=("ASHRAE Handbook — Fundamentals, ch. 1 (Psychrometrics).",
                "Murphy & Koop, Q. J. R. Meteorol. Soc. 131 (2005) 1539.",),
)
