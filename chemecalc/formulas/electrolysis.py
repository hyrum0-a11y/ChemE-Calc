"""Electrolysis: Faraday's law, production rate, specific energy, current density.

Set up for chlor-alkali (2 NaCl + 2 H2O -> Cl2 + H2 + 2 NaOH) by default: the Cl2
preset is applied first, and results for Cl2 also show the co-products, salt and
water use, and the gas volume.
"""

from __future__ import annotations

from chemecalc import gas
from chemecalc.errors import CalcError
from chemecalc.model import Condition, PowerLawFormula, Preset, Variable

F = 96485.33212  # C/mol, Faraday constant (CODATA 2018, exact)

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


WET_LABELS = {"dry": "Dry", "water": "Wet: saturated over water",
              "brine": "Wet: saturated over brine (~200 g/L NaCl)"}

# Operating conditions for gas volumes: optional, never solved for.
CONDITIONS = (
    Condition("T_op", "Operating temperature", "T", "K", ("degF", "degC", "K")),
    Condition("P_op", "Operating pressure (gauge or absolute)", "P", "Pa",
              ("psig", "psia", "kPag", "kPa", "barg", "bar", "atm")),
    Condition("P_atm", "Local atmospheric pressure (used for gauge)", "Pₐₜₘ", "Pa", ("psia", "kPa", "bar", "mmHg"),
              default=(14.696, "psia")),
    Condition("wet", "Gas", "", None, tuple(WET_LABELS), default=(0, "dry"), labels=WET_LABELS),
)


def _is(z: float, M: float, zz: int, MM: float) -> bool:
    return abs(z - zz) < 1e-6 and abs(M - MM) < 0.0005 * MM


def _chlor_alkali(z: float, M: float) -> bool:
    return any(_is(z, M, zz, MM) for zz, MM in ((2, M_CL2), (1, M_NAOH), (2, M_H2)))


def _fmt(x: float) -> str:
    return f"{x:.4g}" if abs(x) < 1e5 else f"{x:,.0f}"


SHORT_TON = 907.18474  # kg; 2,000 lb (US ton). A metric tonne "t" is 1,000 kg.


def _mass(kg: float) -> str:
    if abs(kg) < 1000:
        return f"{_fmt(kg)} kg"
    return f"{_fmt(kg / 1000)} t (metric) · {_fmt(kg / SHORT_TON)} short ton"


def _temp(T: float) -> str:
    return f"{T - 273.15:.4g} °C ({(T - 273.15) * 1.8 + 32:.4g} °F)"


def _pres(P: float) -> str:
    return f"{P / 1000:.4g} kPa abs ({P / 6894.757:.4g} psia)"


def _gas(n: float, z: float, M: float, v, rate: bool = False) -> dict[str, str]:
    """Volumes of a gaseous product we know: n is mol, or mol/s when `rate`.

    Standard volumes are dry, real gas. Actual volume needs the operating T and P conditions.
    """
    name = next((g for g, (zz, MM) in GASES.items() if _is(z, M, zz, MM)), None)
    if name is None:
        return {}
    # display: Nm3/h and SCFM for rates, Nm3 and SCF for amounts
    m3, ft3 = ((3600, "/h"), (60, "M")) if rate else ((1, ""), (1, ""))
    v_n, z_n = gas.standard_volume(name, n, gas.NORMAL)
    v_s, _ = gas.standard_volume(name, n, gas.SCF)
    out = {f"{name} standard {'flow' if rate else 'volume'} (dry)":
           f"{_fmt(v_n * m3[0])} Nm³{m3[1]} at 0 °C, 1 atm · {_fmt(v_s / gas.FT3 * ft3[0])} SCF{ft3[1]} at 60 °F, "
           f"14.696 psia (real gas, Z = {z_n:.4f} at 0 °C)"}
    label = f"{name} actual {'flow' if rate else 'volume'}"
    if "T_op" not in v or "P_op" not in v:
        out[label] = "Enter operating temperature and pressure below"
        return out
    T, P, wet = v["T_op"], v["P_op"], v.get("wet", "dry")
    try:
        a = gas.actual_volume(name, n, T, P, wet)
    except CalcError as e:  # e.g. Cl2 would condense, or water would boil: keep the main result
        out[label] = str(e)
        return out
    act = "AC" + ("FM" if rate else "F")
    out[label] = (f"{_fmt(a.volume * m3[0])} m³{m3[1]} · {_fmt(a.volume / gas.FT3 * ft3[0])} {act} at {_temp(T)}, "
                  f"{_pres(P)}, {WET_LABELS[wet][0].lower() + WET_LABELS[wet][1:]}")
    out[f"{name} compressibility Z"] = f"{a.z:.4f} at operating conditions (ideal gas = 1)"
    if wet != "dry":
        kg = a.water_mol * gas.M_H2O * (3600 if rate else 1)
        out["Water vapour carried"] = f"{a.y_water * 100:.3g} mol % of wet gas · {_mass(kg)}{'/h' if rate else ''}"
    return out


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
    return _gas(n_e / v["z"], v["z"], v["M"], v) | _balance(n_e, v["z"], v["M"])


def _rate_extras(v) -> dict[str, str]:
    n_e_per_h = v["eff"] * v["I"] * v["N"] / F * 3600
    t_per_day = lambda kg_per_h: (f"{_fmt(kg_per_h * 24 / 1000)} t/day (metric) · "  # noqa: E731
                                  f"{_fmt(kg_per_h * 24 / SHORT_TON)} short ton/day")
    n_per_s = n_e_per_h / 3600 / v["z"]
    return _gas(n_per_s, v["z"], v["M"], v, rate=True) | _balance(n_e_per_h, v["z"], v["M"], mass=t_per_day)


def _energy_extras(v) -> dict[str, str]:
    out = {}
    if _is(v["z"], v["M"], 2, M_CL2):  # quote per tonne of co-product caustic too (industry habit)
        per_kg_naoh = v["w"] / 3.6e6 * M_CL2 / (2 * M_NAOH)
        out["Per ton NaOH co-product"] = (f"{per_kg_naoh * 1000:,.0f} kWh/t (metric) · "
                                          f"{per_kg_naoh * SHORT_TON:,.0f} kWh/short ton")
    out["Current efficiency loss"] = f"{(1 - v['eff']) * 100:.3g} % of charge"
    return out


# Definitions shared by the electrolysis calculators
DEFS = {
    "m": "Mass of the chosen product made during time t.",
    "mdot": "Production rate (mass per time) of the chosen product for the whole cell line. t/day is metric "
            "tonnes (1,000 kg) per day; short ton/day is US tons (2,000 lb = 907.18 kg) per day. 1 t/day = "
            "1.1023 short ton/day.",
    "Tons": "\"t\" is the metric tonne, 1,000 kg (2,204.6 lb). \"short ton\" is the US ton, 2,000 lb "
            "(907.18 kg). Results with a tonnage show both.",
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
    "w": "DC electrical energy per mass of product = cell voltage × charge per unit mass. kWh/t is per metric "
         "tonne; kWh/short ton is per 2,000 lb (1 kWh/short ton = 1.1023 kWh/t).",
    "j": "Current density: current per active (projected) electrode or membrane area.",
    "A": "Active electrode or membrane area per cell, as the projected (flat) area, not the true surface of a mesh "
         "or coated electrode.",
    "T_op": "Optional. Temperature of the gas where you want its actual volume (e.g. leaving the cell or in the "
            "header). With P, gives actual flow (m³/h, ACFM).",
    "P_op": "Optional. Pressure at that point. Choose a gauge unit (psig, kPag, barg) for a gauge reading: the local "
            "atmospheric pressure is added. psia, kPa, bar and atm are absolute.",
    "P_atm": "Local atmospheric (barometric) pressure, added to gauge readings. 14.696 psia (101.325 kPa) at sea "
             "level; about 0.5 psi less per 1,000 ft of elevation.",
    "wet": "Dry gas, or gas saturated with water vapour at the operating temperature. Cell gas leaves wet; it is dry "
           "after the sulfuric acid drying towers. Over depleted brine the water vapour pressure is about 13 % lower "
           "than over pure water.",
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
    "Gas volumes (Cl₂, H₂, O₂) use the real gas's compressibility Z from CoolProp's reference equation of state "
    "(Cl₂: Thol et al. 2021), so Cl₂ at 0 °C, 1 atm is 1.7 % smaller than ideal (22.03 vs 22.41 L/mol).",
    "Standard volumes are dry gas at two named states: Nm³ at 0 °C and 1 atm, and SCF at 60 °F and 14.696 psia. "
    "Some suppliers use 0 °C/1 bar, 15 °C or 70 °F instead; those differ by up to 8 %.",
    "Actual volume is at the operating temperature and absolute pressure you enter, for the pure product gas. Cell "
    "gas also carries O₂, CO₂ and N₂ (typically 1–4 % in Cl₂), which this does not include.",
    "Wet gas: water vapour at partial pressure p_w = a_w·Psat(T) (IAPWS-95), and the product gas fills the volume at "
    "P − p_w (Dalton's law). a_w = 1 over pure water and 0.865 over depleted anolyte of about 200 g/L NaCl (3.7 "
    "mol/kg, osmotic coefficient from Robinson & Stokes). Gas from hotter cells or stronger brine varies a little.",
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
        Variable("m", "Mass of product", "m", "kg", "kg", ("kg", "g", "t", "short_ton", "lb")),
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
    definitions={k: DEFS[k] for k in ("m", "I", "t", "M", "z", "eff", "T_op", "P_op", "P_atm", "wet", "F", "Tons")},
    assumptions=FARADAY_ASSUMPTIONS,
    references=("O'Brien, Bommaraju & Hine, Handbook of Chlor-Alkali Technology (Springer, 2005).",
                "Bard & Faulkner, Electrochemical Methods, Ch. 1.",
                "Thol, Herrig, Span & Lemmon, AIChE J. 67 (2021) e17326: Cl₂ equation of state (via CoolProp).",
                "Robinson & Stokes, Electrolyte Solutions, 2nd ed. (1959): water activity of NaCl solutions."),
    conditions=CONDITIONS,
)

PRODUCTION_RATE = PowerLawFormula(
    id="production_rate",
    name="Electrolysis production rate",
    equation="ṁ = ε·I·N·M / (z·F)",
    description="Plant or cell-room output from current and number of cells in series.",
    variables=(
        Variable("mdot", "Production rate", "ṁ", "kg/s", "t/day", ("t/day", "short_ton/day", "kg/h", "kg/s", "lb/h")),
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
    definitions={k: DEFS[k] for k in ("mdot", "I", "N", "M", "z", "eff", "T_op", "P_op", "P_atm", "wet", "F", "Tons")},
    assumptions=("Steady operation; every cell has the same current efficiency.",
                 "Cells are electrically in series, so the line current equals the cell current. Parallel circuits "
                 "add their outputs.") + FARADAY_ASSUMPTIONS[1:],
    references=("O'Brien, Bommaraju & Hine, Handbook of Chlor-Alkali Technology (Springer, 2005).",
                "Thol, Herrig, Span & Lemmon, AIChE J. 67 (2021) e17326: Cl₂ equation of state (via CoolProp).",
                "Robinson & Stokes, Electrolyte Solutions, 2nd ed. (1959): water activity of NaCl solutions."),
    conditions=CONDITIONS,
)

SPECIFIC_ENERGY = PowerLawFormula(
    id="specific_energy",
    name="Electrolysis specific energy",
    equation="w = z·F·V / (M·ε)",
    description="DC electrical energy per mass of product from cell voltage and current efficiency.",
    variables=(
        Variable("w", "Specific energy (DC)", "w", "J/kg", "kWh/t", ("kWh/t", "kWh/short_ton", "kWh/kg", "MJ/kg", "kWh/lb")),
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
    definitions={k: DEFS[k] for k in ("w", "V", "M", "z", "eff", "F", "Tons")},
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
