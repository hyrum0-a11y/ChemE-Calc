"""Electrolysis: Faraday's law, production rate, specific energy, current density.

Set up for chlor-alkali (2 NaCl + 2 H2O -> Cl2 + H2 + 2 NaOH) by default: the Cl2
preset is applied first, and results for Cl2 also show the co-products, salt and
water use, and the gas volume.
"""

from __future__ import annotations

from chemecalc.model import PowerLawFormula, Preset, Variable

F = 96485.33212  # C/mol, Faraday constant (CODATA 2018, exact)
V_M_STP = 0.022413969  # m3/mol, ideal gas at 0 degC and 1 atm

M_CL2, M_H2, M_NAOH, M_NACL, M_H2O, M_O2 = 0.070906, 0.00201588, 0.039997, 0.058443, 0.018015, 0.031998  # kg/mol

PRESETS = (
    Preset("cl2", "Cl₂ (chlor-alkali, brine)", {"z": (2, "dimensionless"), "M": (70.906, "g/mol")}),
    Preset("naoh", "NaOH (chlor-alkali caustic)", {"z": (1, "dimensionless"), "M": (39.997, "g/mol")}),
    Preset("h2", "H₂", {"z": (2, "dimensionless"), "M": (2.01588, "g/mol")}),
    Preset("o2", "O₂ (water electrolysis)", {"z": (4, "dimensionless"), "M": (31.998, "g/mol")}),
    Preset("na", "Na metal (molten NaCl)", {"z": (1, "dimensionless"), "M": (22.98977, "g/mol")}),
    Preset("cu", "Cu (plating / refining)", {"z": (2, "dimensionless"), "M": (63.546, "g/mol")}),
    Preset("al", "Al (Hall–Héroult)", {"z": (3, "dimensionless"), "M": (26.98154, "g/mol")}),
)

# Products we know the chlor-alkali stoichiometry for, keyed by (z, M in kg/mol).
# Per mole of electrons: 1 NaCl + 1 H2O -> 1/2 Cl2 + 1/2 H2 + 1 NaOH.
GASES = {"Cl₂": (2, M_CL2), "H₂": (2, M_H2), "O₂": (4, M_O2)}


def _is(z: float, M: float, zz: int, MM: float) -> bool:
    return abs(z - zz) < 1e-6 and abs(M - MM) < 0.0005 * MM


def _chlor_alkali(z: float, M: float) -> bool:
    return any(_is(z, M, zz, MM) for zz, MM in ((2, M_CL2), (1, M_NAOH), (2, M_H2)))


def _fmt(x: float) -> str:
    return f"{x:.4g}" if abs(x) < 1e5 else f"{x:,.0f}"


def _mass(kg: float) -> str:
    return f"{_fmt(kg / 1000)} t" if abs(kg) >= 1000 else f"{_fmt(kg)} kg"


def _gas(n_e: float, z: float, M: float, per: str = "") -> dict[str, str]:
    """Volume of a gaseous product, if it is one we know."""
    for gas, (zz, MM) in GASES.items():
        if _is(z, M, zz, MM):
            return {f"{gas} gas volume": f"{_fmt(n_e / zz * V_M_STP)} Nm³{per} (ideal, 0 °C, 1 atm)"}
    return {}


def _balance(n_e: float, z: float, M: float, mass=_mass) -> dict[str, str]:
    """Chlor-alkali products and feed for n_e moles of electrons (only for Cl2/NaOH/H2)."""
    if not _chlor_alkali(z, M):
        return {}
    return {
        "Cl₂": mass(n_e / 2 * M_CL2),
        "NaOH (100 % basis)": mass(n_e * M_NAOH),
        "H₂": mass(n_e / 2 * M_H2),
        "NaCl consumed": mass(n_e * M_NACL),
        "H₂O consumed (reaction)": mass(n_e * M_H2O),
    }


def _faraday_extras(v) -> dict[str, str]:
    n_e = v["eff"] * v["I"] * v["t"] / F
    return _gas(n_e, v["z"], v["M"]) | _balance(n_e, v["z"], v["M"])


def _rate_extras(v) -> dict[str, str]:
    n_e_per_h = v["eff"] * v["I"] * v["N"] / F * 3600
    t_per_day = lambda kg_per_h: f"{_fmt(kg_per_h * 24 / 1000)} t/day"  # noqa: E731
    return _gas(n_e_per_h, v["z"], v["M"], "/h") | _balance(n_e_per_h, v["z"], v["M"], mass=t_per_day)


def _energy_extras(v) -> dict[str, str]:
    out = {}
    if _is(v["z"], v["M"], 2, M_CL2):  # quote per tonne of co-product caustic too (industry habit)
        per_t_naoh = v["w"] * 1000 / 3.6e6 * M_CL2 / (2 * M_NAOH)
        out["Per t NaOH co-product"] = f"{per_t_naoh:,.0f} kWh/t"
    out["Current efficiency loss"] = f"{(1 - v['eff']) * 100:.3g} % of charge"
    return out


# Definitions shared by the electrolysis calculators
DEFS = {
    "m": "Mass of the chosen product made during time t.",
    "mdot": "Production rate (mass per time) of the chosen product for the whole cell line.",
    "I": "DC current through each cell. Cells in series all carry the same current (the rectifier current).",
    "t": "Time the current flows.",
    "N": "Number of cells (electrolyser elements) in series on the same current. For bipolar electrolysers, count "
         "every element.",
    "M": "Molar mass of the product (Cl₂ 70.906, NaOH 39.997, H₂ 2.016, O₂ 31.998 g/mol).",
    "z": "Electrons transferred per molecule (or formula unit) of product: 2 Cl⁻ → Cl₂ + 2e⁻ gives z = 2; "
         "NaOH z = 1; H₂ z = 2; O₂ z = 4; Na z = 1; Cu²⁺ z = 2; Al³⁺ z = 3.",
    "eff": "Current (Faradaic) efficiency: fraction of the charge that makes the chosen product. The rest goes to "
           "side reactions.",
    "V": "Average cell voltage at the terminals of one cell, at the operating current density and temperature.",
    "w": "DC electrical energy per mass of product = cell voltage × charge per unit mass.",
    "j": "Current density: current per active (projected) electrode or membrane area.",
    "A": "Active electrode or membrane area per cell, as the projected (flat) area, not the true surface of a mesh "
         "or coated electrode.",
    "F": "Faraday constant, 96,485.332 C/mol: the charge of one mole of electrons.",
}

FARADAY_ASSUMPTIONS = (
    "Constant current. If current varies, use the average current (I × t = total charge ∫I dt).",
    "ε lumps all losses of charge. In chlor-alkali these are mainly O₂ evolution at the anode, hypochlorite or "
    "chlorate formation, and OH⁻ back-migration through the membrane.",
    "Chlor-alkali balance (Cl₂, NaOH, H₂ results): 2 NaCl + 2 H₂O → Cl₂ + H₂ + 2 NaOH, with the same ε for every "
    "product. In real cells, anode (Cl₂) and cathode (NaOH) efficiencies differ slightly.",
    "\"NaCl consumed\" is salt that reacts, not brine feed. Brine is only partly depleted per pass (e.g. about "
    "300 → 200 g/L NaCl).",
    "\"H₂O consumed\" is reaction water only. It excludes water carried through the membrane with Na⁺ (about 3.5–4.5 "
    "mol H₂O per Na⁺) and water used to dilute caustic.",
    "NaOH is on a 100 % basis. Membrane cells typically make about 32 wt % caustic.",
    "Gas volumes are ideal at 0 °C and 1 atm (22.414 L/mol). Real Cl₂ occupies about 1.6 % less.",
)

EFF = Variable("eff", "Current (Faradaic) efficiency", "ε", "dimensionless", "percent", ("percent", "dimensionless"))
CURRENT = Variable("I", "Current", "I", "A", "kA", ("kA", "A", "mA"))
Z = Variable("z", "Electrons per molecule of product", "z", "dimensionless", "dimensionless", ("dimensionless",))
MOLAR = Variable("M", "Molar mass of product", "M", "kg/mol", "g/mol", ("g/mol", "kg/mol", "lb/lbmol"))

FARADAY = PowerLawFormula(
    id="faraday",
    name="Faraday's law",
    equation="m = ε·I·t·M / (z·F)",
    description="Mass made (or current/time needed) by electrolysis. Pick a product to fill z and M.",
    variables=(
        Variable("m", "Mass of product", "m", "kg", "kg", ("kg", "g", "t", "lb")),
        CURRENT,
        Variable("t", "Time", "t", "s", "h", ("h", "min", "s", "day")),
        MOLAR, Z, EFF,
    ),
    # F = eff * I * t * M / (z * m)
    exponents={"eff": 1, "I": 1, "t": 1, "M": 1, "z": -1, "m": -1},
    constant="faraday_constant",
    category="Electrolysis",
    notes=("F = 96,485 C/mol. Chlor-alkali: 2 NaCl + 2 H₂O → Cl₂ + H₂ + 2 NaOH (z = 2 per Cl₂).",
           "Membrane cells typically run at 95–97 % current efficiency."),
    presets=PRESETS,
    extras=_faraday_extras,
    definitions={k: DEFS[k] for k in ("m", "I", "t", "M", "z", "eff", "F")},
    assumptions=FARADAY_ASSUMPTIONS,
    references=("O'Brien, Bommaraju & Hine, Handbook of Chlor-Alkali Technology (Springer, 2005).",
                "Bard & Faulkner, Electrochemical Methods, Ch. 1."),
)

PRODUCTION_RATE = PowerLawFormula(
    id="production_rate",
    name="Electrolysis production rate",
    equation="ṁ = ε·I·N·M / (z·F)",
    description="Plant or cell-room output from current and number of cells in series.",
    variables=(
        Variable("mdot", "Production rate", "ṁ", "kg/s", "t/day", ("t/day", "kg/h", "kg/s", "lb/h")),
        CURRENT,
        Variable("N", "Cells in series (same current)", "N", "dimensionless", "dimensionless", ("dimensionless",)),
        MOLAR, Z, EFF,
    ),
    # F = eff * I * N * M / (z * mdot)
    exponents={"eff": 1, "I": 1, "N": 1, "M": 1, "z": -1, "mdot": -1},
    constant="faraday_constant",
    category="Electrolysis",
    notes=("Each cell in series passes the full current, so output scales with N.",
           "Rule of thumb: 1 kA for 1 h makes 1.323 kg Cl₂ per cell at 100 % efficiency."),
    presets=PRESETS,
    extras=_rate_extras,
    definitions={k: DEFS[k] for k in ("mdot", "I", "N", "M", "z", "eff", "F")},
    assumptions=("Steady operation; every cell has the same current efficiency.",
                 "Cells are electrically in series, so the line current equals the cell current. Parallel circuits "
                 "add their outputs.") + FARADAY_ASSUMPTIONS[1:],
    references=("O'Brien, Bommaraju & Hine, Handbook of Chlor-Alkali Technology (Springer, 2005).",),
)

SPECIFIC_ENERGY = PowerLawFormula(
    id="specific_energy",
    name="Electrolysis specific energy",
    equation="w = z·F·V / (M·ε)",
    description="DC electrical energy per mass of product from cell voltage and current efficiency.",
    variables=(
        Variable("w", "Specific energy (DC)", "w", "J/kg", "kWh/t", ("kWh/t", "kWh/kg", "MJ/kg", "kWh/lb")),
        Variable("V", "Cell voltage", "V", "V", "V", ("V", "mV")),
        MOLAR, Z, EFF,
    ),
    # F = w * M * eff / (z * V)
    exponents={"w": 1, "M": 1, "eff": 1, "z": -1, "V": -1},
    constant="faraday_constant",
    category="Electrolysis",
    notes=("Membrane chlor-alkali cells run at about 2.9–3.2 V at 4–6 kA/m², i.e. roughly 2,200–2,600 kWh DC per t Cl₂.",
           "Rectifier and auxiliary losses (AC) come on top of this DC figure."),
    presets=PRESETS,
    extras=_energy_extras,
    definitions={k: DEFS[k] for k in ("w", "V", "M", "z", "eff", "F")},
    assumptions=(
        "DC energy at the cell terminals only. It excludes rectifier and transformer losses (about 2–4 %), busbar "
        "losses, and auxiliaries such as brine treatment, pumps, Cl₂ drying and compression, and caustic evaporation.",
        "Uses the average cell voltage. Voltage rises with current density, falls with temperature, and creeps up as "
        "membranes and coatings age.",
        "The thermodynamic minimum for chlor-alkali is about 2.2 V (reversible). The difference from your cell voltage "
        "is overpotentials plus ohmic losses.",
        "\"Per t NaOH\" divides the same energy over the co-product caustic (100 % basis), as plants often quote it.",
    ),
    references=("O'Brien, Bommaraju & Hine, Handbook of Chlor-Alkali Technology (Springer, 2005).",),
)

CURRENT_DENSITY = PowerLawFormula(
    id="current_density",
    name="Current density",
    equation="j = I / A",
    description="Current per electrode area, for sizing electrodes and cells.",
    variables=(
        Variable("j", "Current density", "j", "A/m**2", "kA/m**2", ("kA/m**2", "A/cm**2", "mA/cm**2", "A/ft**2")),
        CURRENT,
        Variable("A", "Electrode area (active)", "A", "m**2", "m**2", ("m**2", "cm**2", "ft**2")),
    ),
    # 1 = I / (j * A)
    exponents={"I": 1, "j": -1, "A": -1},
    category="Electrolysis",
    definitions={k: DEFS[k] for k in ("j", "I", "A")},
    assumptions=("Uniform current distribution over the active area. Real cells have edge effects and gas-bubble "
                 "shielding, so the local current density varies.",
                 "Area is the projected active area, which is the basis datasheets and literature use."),
    notes=("Membrane chlor-alkali: typically 4–6 kA/m². Alkaline water electrolysis: 0.2–0.6 A/cm²; PEM: 1–3 A/cm².",),
)
