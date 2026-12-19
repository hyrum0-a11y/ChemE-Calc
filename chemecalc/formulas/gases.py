"""Everyday gas calculators: combined gas law, partial pressure, gas density and molar
volume, and adiabatic (isentropic) compression power and outlet temperature.
"""

from __future__ import annotations

from typing import Mapping

from chemecalc.errors import CalcError
from chemecalc.formulas.common import (FRACTION_UNITS, GAUGE_NOTE, M_UNITS, MDOT_UNITS, P_ATM, P_ATM_DEF, P_UNITS,
                                       POWER_UNITS, R, RHO_UNITS, T_UNITS, V_UNITS, FT, LB, g, power, pressure, temp)
from chemecalc.model import ExplicitFormula, PowerLawFormula, Preset, Variable

CATEGORY = "Gases"
ATM_LABEL = "Atmospheric pressure (for gauge units)"

# --- Combined gas law ----------------------------------------------------------------

COMBINED = PowerLawFormula(
    id="combined_gas",
    name="Combined gas law (P₁V₁/T₁ = P₂V₂/T₂)",
    category=CATEGORY,
    equation="P₁·V₁ / T₁ = P₂·V₂ / T₂",
    description="The same amount of gas at two states: e.g. a volume at operating conditions to standard "
                "conditions, the pressure in a closed vessel after heating, or a gas volume after compression.",
    variables=(
        Variable("P1", "Pressure at state 1", "P₁", "Pa", "kPa", P_UNITS),
        Variable("V1", "Volume at state 1", "V₁", "m**3", "m**3", V_UNITS),
        Variable("T1", "Temperature at state 1", "T₁", "K", "degC", T_UNITS),
        Variable("P2", "Pressure at state 2", "P₂", "Pa", "kPa", P_UNITS),
        Variable("V2", "Volume at state 2", "V₂", "m**3", "m**3", V_UNITS),
        Variable("T2", "Temperature at state 2", "T₂", "K", "degC", T_UNITS),
    ),
    # 1 = P1 V1 T2 / (T1 P2 V2)
    exponents={"P1": 1, "V1": 1, "T1": -1, "P2": -1, "V2": -1, "T2": 1},
    extras=lambda v: {"Pressure ratio P₂/P₁": g(v["P2"] / v["P1"]), "Volume ratio V₂/V₁": g(v["V2"] / v["V1"])},
    conditions=(P_ATM,),
    conditions_label=ATM_LABEL,
    notes=(GAUGE_NOTE, "Volumes may also be volume flows (e.g. m³/h at each state): enter both in m³."),
    definitions={
        "P1": "Pressure of the gas at the first state. Absolute in the equation; a gauge unit is converted.",
        "V1": "Volume the gas fills at the first state (or its volume flow, if both V are flows).",
        "T1": "Temperature at the first state (°C and °F are converted to K).",
        "P2": "Pressure at the second state.",
        "V2": "Volume at the second state.",
        "T2": "Temperature at the second state.",
        "P_atm": P_ATM_DEF,
    },
    assumptions=(
        "Fixed amount of gas (closed system, or the same mass flow at both states): no leaks, reaction or "
        "condensation.",
        "Ideal gas, or the same compressibility factor Z at both states. For a real gas multiply each side by "
        "1/Z: P₁V₁/(Z₁T₁) = P₂V₂/(Z₂T₂).",
        "Temperatures and pressures are absolute in the equation; °C, °F and gauge inputs are converted.",
    ),
    references=("Felder & Rousseau, Elementary Principles of Chemical Processes, 3rd ed., §5.2.",),
)

# --- Partial pressure (Dalton) -------------------------------------------------------

PARTIAL = PowerLawFormula(
    id="partial_pressure",
    name="Partial pressure (Dalton's law)",
    category=CATEGORY,
    equation="pᵢ = yᵢ · P",
    description="Partial pressure of one gas in a mixture from its mole (or volume) fraction and the total "
                "pressure, or the fraction from a partial pressure.",
    variables=(
        Variable("p", "Partial pressure of the component", "pᵢ", "Pa", "kPa", P_UNITS[:7] + ("inH2O",)),
        Variable("y", "Mole fraction (= volume fraction for gases)", "yᵢ", "dimensionless", "percent", FRACTION_UNITS),
        Variable("P", "Total pressure", "P", "Pa", "kPa", P_UNITS),
    ),
    exponents={"P": 1, "y": 1, "p": -1},
    extras=lambda v: {"Partial pressure": pressure(v["p"]) + f" · {g(v['p'] / 133.322368)} mmHg",
                      "Mole fraction": f"{g(v['y'] * 100)} % · {g(v['y'] * 1e6)} ppm(v)"},
    conditions=(P_ATM,),
    conditions_label=ATM_LABEL,
    notes=(GAUGE_NOTE,),
    definitions={
        "p": "Partial pressure: the pressure the component would exert alone in the same volume and temperature. "
             "Always absolute.",
        "y": "Mole fraction of the component in the gas. For ideal gases it equals the volume fraction (vol %, ppmv).",
        "P": "Total pressure of the mixture.",
        "P_atm": P_ATM_DEF,
    },
    assumptions=(
        "Ideal-gas mixture: each gas behaves as if alone (Dalton's law). Good at low to moderate pressure.",
        "For water vapour in a gas, pᵢ can't exceed the vapour pressure at that temperature (it would condense): "
        "see the Humidity calculator.",
    ),
    references=("Smith, Van Ness & Abbott, Introduction to Chemical Engineering Thermodynamics, §10.",),
)

# --- Gas density and molar volume ----------------------------------------------------

GASES_M = (  # (id, label, M g/mol, k = cp/cv at about 25 °C, 1 atm)
    ("air", "Air", 28.965, 1.40),
    ("n2", "Nitrogen N₂", 28.014, 1.40),
    ("o2", "Oxygen O₂", 31.998, 1.395),
    ("h2", "Hydrogen H₂", 2.016, 1.41),
    ("cl2", "Chlorine Cl₂", 70.906, 1.33),
    ("co2", "Carbon dioxide CO₂", 44.009, 1.29),
    ("ch4", "Methane CH₄", 16.043, 1.31),
    ("nh3", "Ammonia NH₃", 17.031, 1.31),
    ("hcl", "Hydrogen chloride HCl", 36.461, 1.40),
    ("steam", "Steam H₂O", 18.015, 1.33),
    ("ar", "Argon Ar", 39.948, 1.67),
)


def _density_extras(v: Mapping[str, float]) -> dict[str, str]:
    vm = v["M"] / v["rho"]  # m3/mol
    return {
        "Molar volume Vm = Z·R·T/P": f"{g(vm * 1000)} L/mol · {g(vm * 1000)} m³/kmol · "
                                     f"{g(vm * 453.59237 / FT ** 3)} ft³/lbmol",
        "Specific volume 1/ρ": f"{g(1 / v['rho'])} m³/kg · {g(1 / v['rho'] * LB / FT ** 3)} ft³/lb",
        "Density": f"{g(v['rho'])} kg/m³ · {g(v['rho'] / 16.018463)} lb/ft³",
        "Specific gravity vs air (same T, P)": g(v["M"] / 0.028965),
    }


GAS_DENSITY = PowerLawFormula(
    id="gas_density",
    name="Gas density and molar volume",
    category=CATEGORY,
    equation="ρ = P·M / (Z·R·T)",
    description="Density of a gas at a temperature and pressure from its molar mass, plus molar and specific "
                "volume. Solve for M to get the mean molar mass of a gas from its measured density.",
    variables=(
        Variable("rho", "Gas density", "ρ", "kg/m**3", "kg/m**3", RHO_UNITS[:3] + ("g/L",)),
        Variable("P", "Pressure", "P", "Pa", "kPa", P_UNITS, property="pressure"),
        Variable("M", "Molar mass", "M", "kg/mol", "g/mol", M_UNITS, property="molar_mass"),
        Variable("T", "Temperature", "T", "K", "degC", T_UNITS, property="temperature"),
        Variable("Z", "Compressibility factor", "Z", "dimensionless", "dimensionless", ("dimensionless",),
                 property="z", default=(1.0, "dimensionless")),
    ),
    # R = P M / (rho Z T)
    exponents={"P": 1, "M": 1, "rho": -1, "Z": -1, "T": -1},
    constant="molar_gas_constant",
    presets=tuple(Preset(i, f"{lab} (M = {m})", {"M": (m, "g/mol")}) for i, lab, m, _ in GASES_M),
    preset_label="Gas",
    preset_custom="Custom (enter M)",
    extras=_density_extras,
    conditions=(P_ATM,),
    conditions_label=ATM_LABEL,
    notes=(GAUGE_NOTE, "At 0 °C and 1 atm an ideal gas fills 22.414 L/mol; at 60 °F and 14.696 psia, 379.5 ft³/lbmol."),
    definitions={
        "rho": "Mass of gas per unit volume at the T and P entered.",
        "P": "Absolute pressure of the gas (a gauge unit is converted).",
        "M": "Molar mass. For a mixture, the mole-fraction average Σ yᵢ·Mᵢ (dry air 28.965 g/mol).",
        "T": "Gas temperature (°C and °F are converted to K).",
        "Z": "Compressibility factor: 1 for an ideal gas (the default). \"Look up\" gets Z for a pure gas or a "
             "two-gas mixture at this T and P.",
        "R": "Universal gas constant, 8.314462618 J/(mol·K).",
        "P_atm": P_ATM_DEF,
    },
    assumptions=(
        "Ideal gas with Z = 1 unless Z is entered or looked up: within about 1–2 % for permanent gases near ambient "
        "temperature up to about 10 bar; use Z for condensable vapours (Cl₂, NH₃, CO₂, steam) or high pressure.",
        "Single gas phase: no condensation.",
    ),
    references=("Felder & Rousseau, Elementary Principles of Chemical Processes, 3rd ed., §5.2–5.3.",),
)

# --- Adiabatic compression -----------------------------------------------------------


def _ratio_term(v: Mapping[str, float]) -> float:
    e = (v["k"] - 1) / v["k"]
    return (v["P2"] / v["P1"]) ** e - 1


def _compress_solve(key: str, v: Mapping[str, float]) -> float:
    if "k" in v and v["k"] <= 1:
        raise CalcError("k = cp/cv must be greater than 1")
    if "eta" in v and v["eta"] > 1:
        raise CalcError("Efficiency can't be above 100 %")
    k = v["k"]
    e = (k - 1) / k
    if key != "W":
        if key in ("P1", "P2"):
            x = 1 + v["W"] * v["eta"] * v["M"] / (v["mdot"] * R * v["T1"] / e)
            return v["P1"] * x ** (1 / e) if key == "P2" else v["P2"] / x ** (1 / e)
        if v["P2"] <= v["P1"]:
            raise CalcError("Outlet pressure P₂ must be above inlet pressure P₁ for a compressor")
        if key == "M":
            return v["mdot"] * R / e * _ratio_term(v) * v["T1"] / (v["W"] * v["eta"])
        ideal_per_kg = R / v["M"] / e * _ratio_term(v)  # J/kg per K of T1
        if key == "mdot":
            return v["W"] * v["eta"] / (ideal_per_kg * v["T1"])
        if key == "T1":
            return v["W"] * v["eta"] / (ideal_per_kg * v["mdot"])
        return ideal_per_kg * v["T1"] * v["mdot"] / v["W"]  # eta
    if v["P2"] <= v["P1"]:
        raise CalcError("Outlet pressure P₂ must be above inlet pressure P₁ for a compressor")
    return v["mdot"] * R / v["M"] / e * v["T1"] * _ratio_term(v) / v["eta"]


def _compress_extras(v: Mapping[str, float]) -> dict[str, str]:
    r = v["P2"] / v["P1"]
    t2s = v["T1"] * r ** ((v["k"] - 1) / v["k"])
    t2 = v["T1"] + (t2s - v["T1"]) / v["eta"]
    head = R / v["M"] * v["T1"] * v["k"] / (v["k"] - 1) * _ratio_term(v)  # J/kg, isentropic
    out = {
        "Compression ratio P₂/P₁": g(r),
        "Outlet temperature, actual": temp(t2),
        "Outlet temperature, isentropic": temp(t2s),
        "Isentropic head": f"{g(head / 1000)} kJ/kg · {g(head / 9.80665 / FT)} ft·lbf/lbm",
        "Shaft power": power(v["W"]),
        "Gas power (ideal, η = 100 %)": power(v["W"] * v["eta"]),
    }
    if r > 4 or t2 > 450:
        out["Note"] = ("High ratio or outlet temperature: real machines split this into stages with intercooling "
                       "(about 3–4 per stage, outlet usually kept below about 150–175 °C)")
    return out


COMPRESSION = ExplicitFormula(
    id="compression",
    name="Compressor power (adiabatic)",
    category=CATEGORY,
    equation="Ẇ = ṁ·(k/(k−1))·(R·T₁/M)·[(P₂/P₁)^((k−1)/k) − 1] / η",
    description="Shaft power to compress a gas from P₁ to P₂ in one stage, and the outlet temperature. A quick "
                "estimate for compressors and blowers.",
    variables=(
        Variable("W", "Shaft power", "Ẇ", "W", "kW", POWER_UNITS[:5]),
        Variable("mdot", "Gas mass flow", "ṁ", "kg/s", "kg/h", MDOT_UNITS),
        Variable("T1", "Inlet temperature", "T₁", "K", "degC", T_UNITS),
        Variable("P1", "Inlet pressure", "P₁", "Pa", "kPa", P_UNITS),
        Variable("P2", "Outlet pressure", "P₂", "Pa", "kPa", P_UNITS),
        Variable("k", "Heat capacity ratio cp/cv", "k", "dimensionless", "dimensionless", ("dimensionless",)),
        Variable("M", "Molar mass", "M", "kg/mol", "g/mol", M_UNITS),
        Variable("eta", "Isentropic efficiency", "η", "dimensionless", "percent", ("percent", "dimensionless"),
                 default=(75.0, "percent"),
                 choices=(("Centrifugal compressor", 75, "percent"), ("Reciprocating compressor", 80, "percent"),
                          ("Rotary screw", 70, "percent"), ("Blower / fan", 65, "percent"))),
    ),
    solve_fn=_compress_solve,
    solvable=("W", "mdot", "T1", "P1", "P2", "eta", "M"),
    presets=tuple(Preset(i, f"{lab} (k = {k}, M = {m})", {"k": (k, "dimensionless"), "M": (m, "g/mol")})
                  for i, lab, m, k in GASES_M),
    preset_label="Gas",
    preset_custom="Custom (enter k and M)",
    extras=_compress_extras,
    conditions=(P_ATM,),
    conditions_label=ATM_LABEL,
    notes=(GAUGE_NOTE, "Shaft power excludes mechanical and motor losses: a motor is often sized about 10 % above."),
    definitions={
        "W": "Power delivered to the compressor shaft (gas power ÷ isentropic efficiency).",
        "mdot": "Mass flow of gas through the compressor.",
        "T1": "Gas temperature at the suction.",
        "P1": "Suction pressure (absolute in the equation; gauge is converted).",
        "P2": "Discharge pressure.",
        "k": "Ratio of heat capacities cp/cv at suction: 1.40 for air, N₂, O₂; about 1.3 for CO₂, Cl₂, CH₄, steam.",
        "M": "Molar mass of the gas (for a mixture, Σ yᵢ·Mᵢ).",
        "eta": "Isentropic (adiabatic) efficiency: ideal isentropic power ÷ actual gas power. Also sets the actual "
               "outlet temperature T₂ = T₁ + (T₂s − T₁)/η.",
        "R": "Universal gas constant, 8.314462618 J/(mol·K).",
        "P_atm": P_ATM_DEF,
    },
    assumptions=(
        "Ideal gas with constant k (cp/cv), one stage, no cooling during compression (adiabatic).",
        "Z ≈ 1. For a real gas multiply the power by the average Z of suction and discharge.",
        "Kinetic energy changes neglected. Efficiency lumps all losses inside the machine.",
    ),
    references=("GPSA Engineering Data Book, Sec. 13 (Compressors and Expanders).",
                "Perry's Chemical Engineers' Handbook, 9th ed., Sec. 10.",),
)
