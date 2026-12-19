"""Solutions and mixing: dilution (by molarity and by mass fraction), concentration unit
conversions, and the temperature of two mixed streams.
"""

from __future__ import annotations

from typing import Mapping

from chemecalc.errors import CalcError
from chemecalc.formulas.common import (CP_UNITS, FRACTION_UNITS, LB, M_UNITS, MASS_UNITS, MDOT_UNITS, RHO_UNITS,
                                       T_UNITS, V_UNITS, GAL, g, temp, volume)
from chemecalc.model import ExplicitFormula, PowerLawFormula, Preset, Variable

CATEGORY = "Solutions & mixing"
M_WATER = 0.018015  # kg/mol
C_UNITS = ("mol/L", "mmol/L", "mol/m**3", "lb_mol/ft**3")

# --- Dilution by molarity --------------------------------------------------------------

DILUTION = PowerLawFormula(
    id="dilution",
    name="Dilution (C₁V₁ = C₂V₂)",
    category=CATEGORY,
    equation="C₁·V₁ = C₂·V₂",
    description="Volume of stock solution needed to make a weaker one, or the strength after diluting. The moles "
                "of solute stay the same.",
    variables=(
        Variable("C1", "Stock concentration", "C₁", "mol/m**3", "mol/L", C_UNITS),
        Variable("V1", "Stock volume used", "V₁", "m**3", "L", V_UNITS),
        Variable("C2", "Final concentration", "C₂", "mol/m**3", "mol/L", C_UNITS),
        Variable("V2", "Final volume", "V₂", "m**3", "L", V_UNITS),
    ),
    exponents={"C1": 1, "V1": 1, "C2": -1, "V2": -1},
    extras=lambda v: {"Solvent to add V₂ − V₁ (approx.)": volume(v["V2"] - v["V1"]),
                      "Dilution factor V₂/V₁": g(v["V2"] / v["V1"])},
    notes=("Works for any concentration per volume (mol/L, g/L, ppm by volume…) as long as C₁ and C₂ use the same "
           "unit. For weight %, use Dilution by mass.",),
    definitions={
        "C1": "Concentration of the stock (stronger) solution, amount per volume of solution.",
        "V1": "Volume of stock solution taken.",
        "C2": "Concentration wanted after dilution.",
        "V2": "Final volume of the diluted solution.",
    },
    assumptions=(
        "Solute is conserved: no reaction, precipitation or evaporation.",
        "Volumes are of solution. Mixing volumes aren't strictly additive (e.g. strong acids, caustic, ethanol), so "
        "V₂ − V₁ only approximates the solvent added: make up to the final volume V₂.",
    ),
    references=("Harris, Quantitative Chemical Analysis, ch. 1.",),
)

# --- Dilution by mass fraction ---------------------------------------------------------


def _mass_extras(v: Mapping[str, float]) -> dict[str, str]:
    dm = v["m2"] - v["m1"]
    what = "Water (solvent) to add" if dm >= 0 else "Water to evaporate (remove)"
    return {what + " m₂ − m₁": f"{g(abs(dm))} kg · {g(abs(dm) / LB)} lb",
            "Solute": f"{g(v['m1'] * v['w1'])} kg · {g(v['m1'] * v['w1'] / LB)} lb"}


DILUTION_MASS = PowerLawFormula(
    id="dilution_mass",
    name="Dilution by mass (w₁m₁ = w₂m₂)",
    category=CATEGORY,
    equation="w₁·m₁ = w₂·m₂",
    description="Water to add to dilute a solution by weight %, e.g. 50 % NaOH down to 32 %, or water to evaporate "
                "to concentrate it. Masses can be flows too (same unit throughout, e.g. kg per hour).",
    variables=(
        Variable("w1", "Starting concentration (mass fraction)", "w₁", "dimensionless", "percent", FRACTION_UNITS),
        Variable("m1", "Mass of starting solution", "m₁", "kg", "kg", MASS_UNITS),
        Variable("w2", "Final concentration (mass fraction)", "w₂", "dimensionless", "percent", FRACTION_UNITS),
        Variable("m2", "Mass of final solution", "m₂", "kg", "kg", MASS_UNITS),
    ),
    exponents={"w1": 1, "m1": 1, "w2": -1, "m2": -1},
    extras=_mass_extras,
    notes=("For flows, read kg as kg/h (or any time basis) everywhere.",
           "Diluting strong caustic or acid releases heat: add the concentrate to the water."),
    definitions={
        "w1": "Mass fraction (wt %) of solute in the starting solution.",
        "m1": "Mass (or mass flow) of the starting solution.",
        "w2": "Mass fraction of solute wanted.",
        "m2": "Mass (or mass flow) of the final solution = m₁ + water added.",
    },
    assumptions=(
        "Solute mass conserved; the diluent is pure solvent (water). If diluting with a weaker solution, use the "
        "Mixing calculator's mass balance instead.",
        "Masses add exactly (unlike volumes).",
    ),
    references=("Felder & Rousseau, Elementary Principles of Chemical Processes, 3rd ed., ch. 4.",),
)

# --- Concentration conversions ---------------------------------------------------------

SOLUTES = (  # (id, label, M g/mol)
    ("naoh", "NaOH (caustic soda)", 39.997),
    ("nacl", "NaCl (salt)", 58.443),
    ("koh", "KOH", 56.106),
    ("hcl", "HCl", 36.461),
    ("h2so4", "H₂SO₄", 98.079),
    ("naocl", "NaOCl (bleach)", 74.442),
    ("na2co3", "Na₂CO₃ (soda ash)", 105.988),
    ("na2so4", "Na₂SO₄", 142.04),
    ("cacl2", "CaCl₂", 110.98),
    ("hno3", "HNO₃", 63.012),
    ("nh3", "NH₃ (ammonia)", 17.031),
)


def _conc_extras(v: Mapping[str, float]) -> dict[str, str]:
    w, rho, M = v["w"], v["rho"], v["M"]
    out = {
        "Mass concentration w·ρ": f"{g(w * rho)} g/L · {g(w * rho * GAL / LB)} lb/gal",
        "Molarity": f"{g(v['C'] / 1000)} mol/L",
        "Mass fraction": f"{g(w * 100)} wt % · {g(w * 1e6)} ppm (mass)",
    }
    if w < 1:
        out["Molality (per kg water)"] = f"{g(w / ((1 - w) * M))} mol/kg"
        out["Mole fraction of solute"] = g((w / M) / (w / M + (1 - w) / M_WATER))
    return out


CONCENTRATION = PowerLawFormula(
    id="concentration",
    name="Concentration converter (wt % ↔ mol/L)",
    category=CATEGORY,
    equation="C = w·ρ / M",
    description="Converts between weight %, molarity, g/L, molality and mole fraction of a solute in water. Look "
                "up the solution density for common solutions (NaOH, NaCl, HCl…).",
    variables=(
        Variable("C", "Molar concentration (molarity)", "C", "mol/m**3", "mol/L", C_UNITS),
        Variable("w", "Mass fraction (weight %)", "w", "dimensionless", "percent", FRACTION_UNITS),
        Variable("rho", "Solution density", "ρ", "kg/m**3", "kg/m**3", RHO_UNITS + ("g/L",), property="density"),
        Variable("M", "Molar mass of the solute", "M", "kg/mol", "g/mol", M_UNITS),
    ),
    exponents={"w": 1, "rho": 1, "C": -1, "M": -1},
    presets=tuple(Preset(i, f"{lab}, M = {m}", {"M": (m, "g/mol")}) for i, lab, m in SOLUTES),
    preset_label="Solute",
    preset_custom="Custom (enter M)",
    extras=_conc_extras,
    notes=("Density depends on concentration and temperature: \"Look up\" ρ for the same strength.",),
    definitions={
        "C": "Moles of solute per litre of solution (molarity, M).",
        "w": "Mass of solute ÷ mass of solution (wt %).",
        "rho": "Density of the solution (not of water) at its temperature, e.g. 32 % NaOH ≈ 1,350 kg/m³ and 26 % "
               "NaCl ≈ 1,200 kg/m³ at 20 °C.",
        "M": "Molar mass of the solute (formula weight).",
    },
    assumptions=(
        "Binary solution of one solute in water (molality and mole fraction use water as the solvent).",
        "Solute counted as its formula unit (no dissociation in the mole fraction).",
    ),
    references=("Perry's Chemical Engineers' Handbook, 9th ed., Sec. 2 (densities of aqueous solutions).",),
)

# --- Mixing temperature ----------------------------------------------------------------


def _mix_solve(key: str, v: Mapping[str, float]) -> float:
    if key == "Tm":
        a1, a2 = v["m1"] * v["cp1"], v["m2"] * v["cp2"]
        return (a1 * v["T1"] + a2 * v["T2"]) / (a1 + a2)
    # stream i's (m, cp, T) and the other stream j: a_i (T_i - Tm) = a_j (Tm - T_j)
    i, j = ("1", "2") if key[-1] == "1" else ("2", "1")
    if key.startswith("T"):
        a_i, a_j = v["m" + i] * v["cp" + i], v["m" + j] * v["cp" + j]
        return v["Tm"] + a_j * (v["Tm"] - v["T" + j]) / a_i
    if not min(v["T1"], v["T2"]) < v["Tm"] < max(v["T1"], v["T2"]):
        raise CalcError("The mixed temperature must lie between the two stream temperatures")
    q_j = v["m" + j] * v["cp" + j] * (v["Tm"] - v["T" + j])
    if key.startswith("m"):
        return q_j / (v["cp" + i] * (v["T" + i] - v["Tm"]))
    return q_j / (v["m" + i] * (v["T" + i] - v["Tm"]))  # cp


def _mix_extras(v: Mapping[str, float]) -> dict[str, str]:
    m = v["m1"] + v["m2"]
    return {"Mixed temperature": temp(v["Tm"]),
            "Total flow m₁ + m₂": f"{g(m * 3600)} kg/h · {g(m * 3600 / LB)} lb/h",
            "Heat moved from hot to cold stream": f"{g(abs(v['m1'] * v['cp1'] * (v['T1'] - v['Tm'])) / 1000)} kW"}


CP_CHOICES = (("Water", 4.18, "kJ/(kg*K)"), ("32 % NaOH", 3.4, "kJ/(kg*K)"), ("50 % NaOH", 3.2, "kJ/(kg*K)"),
              ("26 % NaCl brine", 3.3, "kJ/(kg*K)"), ("Light hydrocarbon oil", 2.1, "kJ/(kg*K)"),
              ("Air", 1.006, "kJ/(kg*K)"))
MIXING = ExplicitFormula(
    id="mixing_temperature",
    name="Mixing temperature of two streams",
    category=CATEGORY,
    equation="T_mix = (ṁ₁·cp₁·T₁ + ṁ₂·cp₂·T₂) / (ṁ₁·cp₁ + ṁ₂·cp₂)",
    description="Temperature after mixing two streams (or batches) with no heat loss, or the flow of one stream "
                "needed to reach a target temperature, e.g. cooling water to temper a hot stream.",
    variables=(
        Variable("Tm", "Mixed temperature", "T_mix", "K", "degC", T_UNITS),
        Variable("m1", "Stream 1 mass flow", "ṁ₁", "kg/s", "kg/h", MDOT_UNITS),
        Variable("cp1", "Stream 1 specific heat", "cp₁", "J/(kg*K)", "kJ/(kg*K)", CP_UNITS, property="cp",
                 choices=CP_CHOICES),
        Variable("T1", "Stream 1 temperature", "T₁", "K", "degC", T_UNITS),
        Variable("m2", "Stream 2 mass flow", "ṁ₂", "kg/s", "kg/h", MDOT_UNITS),
        Variable("cp2", "Stream 2 specific heat", "cp₂", "J/(kg*K)", "kJ/(kg*K)", CP_UNITS, property="cp",
                 choices=CP_CHOICES),
        Variable("T2", "Stream 2 temperature", "T₂", "K", "degC", T_UNITS),
    ),
    solve_fn=_mix_solve,
    extras=_mix_extras,
    notes=("For batches, read kg/h as kg: only the ratio matters.",),
    definitions={
        "Tm": "Temperature of the combined stream after full mixing.",
        "m1": "Mass flow (or mass) of stream 1.",
        "cp1": "Specific heat of stream 1 over its temperature range.",
        "T1": "Temperature of stream 1.",
        "m2": "Mass flow (or mass) of stream 2.",
        "cp2": "Specific heat of stream 2.",
        "T2": "Temperature of stream 2.",
    },
    assumptions=(
        "Adiabatic mixing: no heat lost to surroundings.",
        "No phase change and no heat of mixing or reaction. Diluting strong acids or caustic releases heat of "
        "solution, so the real temperature is higher (e.g. 50 % → 20 % NaOH can rise by tens of °C).",
        "Constant cp for each stream over the range.",
    ),
    references=("Felder & Rousseau, Elementary Principles of Chemical Processes, 3rd ed., ch. 8.",),
)
