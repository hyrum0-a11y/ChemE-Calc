"""Redox cell voltage from standard reduction potentials (Nernst equation), corrected for
temperature (dE°/dT and optionally ΔCp°) and for gas pressures and activities.

    E = E°cell(T) − (R·T / n·F) · [ln Q + ν_cat·ln(p_cat/P°) + ν_an·ln(p_an/P°)]
    E°cell(T) = (E°cat − E°an) + (dE°/dT)·(T − T₀) − (ΔCp°/n·F)·[(T − T₀) − T·ln(T/T₀)]

Sign convention: E = E_cathode − E_anode, so E > 0 for a galvanic (spontaneous) cell and
E < 0 for an electrolysis, which needs at least |E| applied. Set up for chlor-alkali by
default (the first preset).
"""

from __future__ import annotations

import math
from typing import Mapping

from chemecalc import naoh, numeric
from chemecalc.errors import CalcError
from chemecalc.gas import WATER_ACTIVITY, water_vapour_pressure
from chemecalc.model import Condition, ExplicitFormula, Preset, Variable

F = 96485.33212  # C/mol (CODATA 2018, exact)
R = 8.314462618  # J/(mol K) (exact)
T0 = 298.15  # K, reference temperature of the tables
P0 = 1e5  # Pa, standard pressure (1 bar, IUPAC)
X_CAUSTIC = 0.32  # NaOH mass fraction of membrane-cell catholyte, for "wet, chlor-alkali"

WET_LABELS = {
    "dry": "Dry: pressures are the gases' own (partial) pressures",
    "water": "Wet: each gas saturated over water at T (water vapour subtracted)",
    "chloralkali": "Wet, chlor-alkali: anode gas over depleted brine, cathode gas over 32 % NaOH",
}

P_UNITS = ("psig", "psia", "kPag", "kPa", "barg", "bar", "atm")

CONDITIONS = (
    Condition("nu_cat", "Moles of gas made at the cathode (− if used)", "ν_cat", "dimensionless",
              ("dimensionless",), positive=False),
    Condition("P_cat", "Cathode gas pressure", "p_cat", "Pa", P_UNITS),
    Condition("nu_an", "Moles of gas made at the anode (− if used)", "ν_an", "dimensionless",
              ("dimensionless",), positive=False),
    Condition("P_an", "Anode gas pressure", "p_an", "Pa", P_UNITS),
    Condition("P_atm", "Local atmospheric pressure (used for gauge)", "Pₐₜₘ", "Pa", ("psia", "kPa", "bar", "mmHg"),
              default=(14.696, "psia")),
    Condition("wet", "Gas", "", None, tuple(WET_LABELS), default=(0, "dry"), labels=WET_LABELS),
    Condition("dCp", "Heat capacity change of the reaction", "ΔCp°", "J/mol/K", ("J/mol/K",), positive=False),
)


def _water_activity(side: str, wet: str, T: float) -> float:
    if wet == "water":
        return 1.0
    if side == "an":
        return WATER_ACTIVITY["brine"]
    return naoh.water_activity(X_CAUSTIC, T - 273.15)


def _gas_pressures(v: Mapping[str, float], T: float) -> dict[str, tuple[float, float, float]]:
    """{side: (nu, partial pressure of the reacting gas in Pa, water vapour pressure in Pa)} for
    each electrode that makes or uses gas (nu != 0). No pressure given = standard 1 bar, dry."""
    wet = v.get("wet", "dry")
    out = {}
    for side, name in (("cat", "Cathode"), ("an", "Anode")):
        nu = v.get(f"nu_{side}", 0.0)
        P = v.get(f"P_{side}")
        if P is not None and nu == 0:
            raise CalcError(f"{name} gas pressure given but no gas moles ν at the {name.lower()}: "
                            "enter how many moles of gas it makes (or uses, negative)")
        if nu == 0:
            continue
        if P is None:
            if wet != "dry":
                raise CalcError(f"Wet gas: enter the {name.lower()} gas pressure (total, as measured)")
            out[side] = (nu, P0, 0.0)
            continue
        p_w = 0.0
        if wet != "dry":
            p_w = _water_activity(side, wet, T) * water_vapour_pressure(T)
            if p_w >= P:
                raise CalcError(f"{name}: water would boil at {T - 273.15:.4g} °C and {P / 1000:.4g} kPa abs "
                                f"(vapour pressure {p_w / 1000:.4g} kPa)")
        out[side] = (nu, P - p_w, p_w)
    return out


def _parts(v: Mapping[str, float], T: float) -> dict[str, float]:
    """Each term of the Nernst equation at T (all in V, n from v)."""
    n = v["n"]
    dCp = v.get("dCp", 0.0)
    e_std = v["E_cat"] - v["E_an"]
    lin = v["dEdT"] * (T - T0)
    cp = -dCp / (n * F) * ((T - T0) - T * math.log(T / T0))
    gases = _gas_pressures(v, T)
    gas = -R * T / (n * F) * sum(nu * math.log(p / P0) for nu, p, _ in gases.values())
    act = -R * T / (n * F) * math.log(v["Q"])
    return {"std": e_std, "lin": lin, "cp": cp, "gas": gas, "act": act, "E": e_std + lin + cp + gas + act}


def _solve(key: str, v: Mapping[str, float]) -> float:
    if key != "Q" and v.get("Q", 1) <= 0:
        raise CalcError("The activity quotient Q must be greater than zero")
    E = v.get("E")
    if key == "E":
        return _parts(v, v["T"])["E"]
    if key == "T":
        def residual(T):
            return _parts(v, T)["E"] - E  # in V: a root within 1 µV is an answer
        roots = numeric.find_roots(residual, 200.0, 646.0 if v.get("wet", "dry") != "dry" else 1500.0)
        if not roots:
            raise CalcError("No temperature between 200 K and 1,500 K gives this voltage; check the inputs")
        return min(roots, key=lambda T: abs(T - T0))
    T = v["T"]
    if key in ("E_cat", "E_an"):
        p = _parts(v | {key: 0.0}, T)
        return E - p["E"] if key == "E_cat" else p["E"] - E
    if key == "dEdT":
        if abs(T - T0) < 1e-9:
            raise CalcError("At 25 °C the temperature coefficient has no effect: use another temperature")
        return (E - _parts(v | {"dEdT": 0.0}, T)["E"]) / (T - T0)
    if key == "Q":
        p = _parts(v | {"Q": 1.0}, T)
        ln_q = (p["E"] - E) * v["n"] * F / (R * T)
        if ln_q > 700 or ln_q < -700:
            raise CalcError("Q would be beyond 10^±300; check the inputs")
        return math.exp(ln_q)
    if key == "n":
        # E = e_std + lin - K/n, with K = n·(-(cp + gas + act)) independent of n
        p = _parts(v | {"n": 1.0}, T)
        K = -(p["cp"] + p["gas"] + p["act"])
        denom = p["std"] + p["lin"] - E
        if abs(denom) < 1e-12 or abs(K) < 1e-15:
            raise CalcError("n has no effect at these inputs (the Nernst terms are zero); it can't be solved for")
        return K / denom
    raise CalcError(f"Can't solve for {key}")


def _mv(x: float) -> str:
    mv = x * 1000
    return "0 mV" if abs(mv) < 5e-5 else f"{mv:+.4g} mV"


def _extras(v) -> dict[str, str]:
    T, n, E = v["T"], v["n"], v["E"]
    p = _parts(v, T)
    dCp = v.get("dCp", 0.0)
    # ΔH from ΔS = n·F·dE°/dT at T0, plus ΔCp°·(T − T0); per reaction as written
    dH0 = -n * F * (p["std"] - T0 * v["dEdT"])
    dH = dH0 + dCp * (T - T0)
    dG = -n * F * E
    e_t = p["std"] + p["lin"] + p["cp"]
    out = {
        "E°cell at 25 °C = E°cat − E°an": f"{p['std']:.5g} V",
        f"E°cell at {T - 273.15:.4g} °C": f"{e_t:.5g} V (temperature correction {_mv(p['lin'] + p['cp'])}"
                                          + (f", of which ΔCp° {_mv(p['cp'])})" if dCp else ")"),
    }
    gases = _gas_pressures(v, T)
    if gases:
        names = {"cat": "cathode", "an": "anode"}
        detail = "; ".join(f"{names[s]} {pp / 1000:.4g} kPa abs (ν = {nu:g}"
                           + (f", water vapour {pw / 1000:.3g} kPa)" if pw else ")")
                           for s, (nu, pp, pw) in gases.items())
        out["Gas pressure term"] = f"{_mv(p['gas'])} at {detail}"
    out["Activity term −(RT/nF)·ln Q"] = f"{_mv(p['act'])} (Q = {v['Q']:.4g})"
    out["Nernst slope (RT/nF)·ln 10"] = f"{R * T / (n * F) * math.log(10) * 1000:.4g} mV per tenfold change in Q"
    out["ΔG of the reaction"] = f"{dG / 1000:.5g} kJ per mol of reaction as written (n = {n:g} mol e⁻)"
    if E < 0:
        e_tn = dH / (n * F)
        out["Cell type"] = (f"Electrolysis (non-spontaneous): needs at least {-E:.4g} V applied, the reversible "
                            "decomposition voltage. Real cells add overpotentials and ohmic drop.")
        out["Thermoneutral voltage ΔH/nF"] = (
            f"{e_tn:.4g} V: above this the cell heats up; between {-E:.4g} V and {e_tn:.4g} V it absorbs heat"
            if e_tn > -E else f"{e_tn:.4g} V (below the reversible voltage: the reaction releases heat even when reversible)")
    elif E > 0:
        out["Cell type"] = f"Galvanic (spontaneous): delivers up to {E:.4g} V at zero current"
        if dH < 0:
            out["Thermal voltage −ΔH/nF"] = (f"{-dH / (n * F):.4g} V; highest possible efficiency ΔG/ΔH = "
                                            f"{dG / dH * 100:.3g} %")
    else:
        out["Cell type"] = "At equilibrium (E = 0): no net reaction"
    return out


def _cell(id_: str, name: str, cat: tuple[float, float], an: tuple[float, float], n: int,
          nu_cat: float, nu_an: float, dCp: float) -> Preset:
    """A cell from two reduction half-reactions, each (E° in V, dE°/dT in mV/K)."""
    values = {"E_cat": (cat[0], "V"), "E_an": (an[0], "V"), "dEdT": (round(cat[1] - an[1], 4), "mV/K"),
              "n": (n, "dimensionless"), "Q": (1, "dimensionless"),
              "nu_cat": (nu_cat, "dimensionless"), "nu_an": (nu_an, "dimensionless"), "dCp": (dCp, "J/mol/K")}
    return Preset(id_, name, values)


# Reduction half-reactions at 25 °C: (E° V vs SHE, isothermal dE°/dT mV/K). Bratsch 1989.
CL2 = (1.35827, -1.248)  # Cl₂(g) + 2e⁻ → 2Cl⁻
H2O_H2 = (-0.8277, -0.836)  # 2H₂O + 2e⁻ → H₂(g) + 2OH⁻
H_H2 = (0.0, 0.0)  # 2H⁺ + 2e⁻ → H₂(g)  (SHE, zero by definition)
O2_H2O = (1.229, -0.846)  # O₂(g) + 4H⁺ + 4e⁻ → 2H₂O
O2_OH = (0.4013, -1.680)  # O₂(g) + 2H₂O + 4e⁻ → 4OH⁻
CU = (0.3419, 0.011)  # Cu²⁺ + 2e⁻ → Cu
ZN = (-0.7618, 0.119)  # Zn²⁺ + 2e⁻ → Zn

PRESETS = (
    _cell("chloralkali", "Chlor-alkali (membrane/diaphragm): 2Cl⁻ + 2H₂O → Cl₂ + H₂ + 2OH⁻",
          H2O_H2, CL2, 2, 1, 1, -112.1),
    _cell("odc", "Chlor-alkali, O₂-depolarised cathode: 4Cl⁻ + O₂ + 2H₂O → 2Cl₂ + 4OH⁻",
          O2_OH, CL2, 4, -1, 2, -160.5),
    _cell("hcl", "HCl electrolysis: 2HCl(aq) → H₂ + Cl₂", H_H2, CL2, 2, 1, 1, 335.5),
    _cell("water_alk", "Water electrolysis, alkaline: H₂O → H₂ + ½O₂", H2O_H2, O2_OH, 2, 1, 0.5, -31.8),
    _cell("water_pem", "Water electrolysis, PEM (acid): H₂O → H₂ + ½O₂", H_H2, O2_H2O, 2, 1, 0.5, -31.8),
    _cell("fuel_cell", "H₂–O₂ fuel cell: H₂ + ½O₂ → H₂O(l)", O2_H2O, H_H2, 2, -0.5, -1, 31.8),
    _cell("daniell", "Daniell cell: Zn + Cu²⁺ → Zn²⁺ + Cu", CU, ZN, 2, 0, 0, 0),  # ΔCp° not tabulated
)

HALF_REACTIONS = (
    "Cl₂(g) + 2e⁻ → 2Cl⁻: E° = +1.3583 V, dE°/dT = −1.248 mV/K",
    "O₂(g) + 4H⁺ + 4e⁻ → 2H₂O: +1.229 V, −0.846 mV/K",
    "O₂(g) + 2H₂O + 4e⁻ → 4OH⁻: +0.4013 V, −1.680 mV/K",
    "Cu²⁺ + 2e⁻ → Cu: +0.3419 V, +0.011 mV/K",
    "2H⁺ + 2e⁻ → H₂(g): 0 V, 0 mV/K (the reference, by definition)",
    "Zn²⁺ + 2e⁻ → Zn: −0.7618 V, +0.119 mV/K",
    "2H₂O + 2e⁻ → H₂(g) + 2OH⁻: −0.8277 V, −0.836 mV/K",
    "Na⁺ + e⁻ → Na(s): −2.71 V, −0.758 mV/K",
)

REDOX = ExplicitFormula(
    id="redox_cell",
    name="Cell voltage from reduction potentials (Nernst)",
    category="Electrolysis",
    equation="E = E°cat − E°an + (dE°/dT)·(T − 25 °C) − (RT/nF)·ln[Q·(p_cat/P°)^ν_cat·(p_an/P°)^ν_an]",
    description="Reversible (zero-current) voltage of a redox cell from the two electrodes' standard reduction "
                "potentials, corrected to your temperature and gas pressures with the Nernst equation. Negative E "
                "means an electrolysis: |E| is the minimum (decomposition) voltage. Also gives ΔG and the "
                "thermoneutral voltage. Pick a cell to fill the half-reaction data.",
    variables=(
        Variable("E", "Cell voltage, reversible (E_cat − E_an)", "E", "V", "V", ("V", "mV"), positive=False),
        Variable("E_cat", "Cathode standard reduction potential, 25 °C", "E°cat", "V", "V", ("V", "mV"),
                 positive=False),
        Variable("E_an", "Anode standard reduction potential, 25 °C", "E°an", "V", "V", ("V", "mV"),
                 positive=False),
        Variable("T", "Temperature", "T", "K", "degC", ("degC", "degF", "K")),
        Variable("Q", "Activity quotient of dissolved species and liquids (gases excluded)", "Q",
                 "dimensionless", "dimensionless", ("dimensionless",)),
        Variable("n", "Electrons transferred per reaction", "n", "dimensionless", "dimensionless",
                 ("dimensionless",)),
        Variable("dEdT", "Temperature coefficient of E°cell (cathode − anode)", "dE°/dT", "V/K", "mV/K",
                 ("mV/K", "V/K"), positive=False),
    ),
    solvable=("E", "E_cat", "E_an", "T", "Q", "n", "dEdT"),
    solve_fn=_solve,
    extras=_extras,
    conditions=CONDITIONS,
    conditions_label="Gas pressures and heat capacity (optional; blank pressure = 1 bar)",
    presets=PRESETS,
    preset_label="Cell",
    preset_custom="Custom (enter E°, dE°/dT, n, ν)",
    notes=("Sign: E = E_cathode − E_anode. E < 0 is an electrolysis (chlor-alkali at 25 °C: −2.186 V, so at least "
           "2.186 V must be applied); E > 0 a battery or fuel cell.",
           "Gas pressures enter through ν, the moles of gas each electrode makes per reaction as written (negative "
           "if it uses gas). Pick gauge units (psig, kPag, barg) for a gauge reading.",),
    definitions={
        "E": "Reversible cell voltage at your temperature, pressures and activities, E = E_cathode − E_anode, with "
             "no current flowing. For an electrolysis it is negative; |E| is the decomposition voltage, the least "
             "that must be applied. The voltage of a working cell is higher by the overpotentials and the ohmic "
             "drop in electrolyte, membrane and hardware.",
        "E_cat": "Standard reduction potential of the cathode half-reaction (where reduction happens), vs the "
                 "standard hydrogen electrode, at 25 °C, unit activities and 1 bar. Table: "
                 + "; ".join(HALF_REACTIONS) + ".",
        "E_an": "Standard reduction potential of the anode half-reaction, written as a reduction (the table's "
                "value, sign unchanged). For chlor-alkali the anode is Cl₂/Cl⁻, +1.3583 V.",
        "T": "Temperature of the cell (electrolyte). Membrane chlor-alkali cells run at about 85–90 °C.",
        "Q": "Reaction quotient of everything except the gases: Π(activity of products)^ν ÷ Π(activity of "
             "reactants)^ν, for the reaction as written. Pure solids and pure water are 1. 1 = all at standard "
             "activity. Chlor-alkali: Q = a(OH⁻)²/(a(Cl⁻)²·a(H₂O)²), with a = γ±·m (mol/kg). Strong brine and "
             "caustic are far from ideal (γ± well away from 1), so use measured activity coefficients; this "
             "calculator doesn't estimate them.",
        "n": "Electrons transferred in the reaction as written (chlor-alkali 2Cl⁻ + 2H₂O → Cl₂ + H₂ + 2OH⁻: n = 2). "
             "ν, Q and ΔCp° must be for the same reaction.",
        "dEdT": "dE°cell/dT = ΔS°/(nF): the cathode's minus the anode's isothermal temperature coefficient "
                "(Bratsch 1989; the table is under E°cat). Chlor-alkali: −0.836 − (−1.248) = +0.412 mV/K, so its "
                "decomposition voltage falls about 27 mV from 25 to 90 °C before activities.",
        "nu_cat": "Optional. Moles of gas the cathode makes per reaction as written (H₂ in chlor-alkali: +1). "
                  "Negative if it consumes gas (O₂ in a fuel cell or depolarised cathode). Zero or blank: no gas.",
        "P_cat": "Optional. Pressure of the cathode gas. Blank = standard 1 bar. Gauge units add the atmospheric "
                 "pressure. Enter the gas's own partial pressure, or choose a wet option and enter the total.",
        "nu_an": "Optional. Moles of gas the anode makes per reaction as written (Cl₂ in chlor-alkali: +1).",
        "P_an": "Optional. Pressure of the anode gas (Cl₂ header), as for the cathode.",
        "P_atm": "Local atmospheric (barometric) pressure, added to gauge readings. 14.696 psia at sea level; about "
                 "0.5 psi less per 1,000 ft of elevation.",
        "wet": "How to read the gas pressures. Dry: they are the reacting gases' partial pressures. Wet: the gas is "
               "saturated with water vapour at T, and p_w = a_w·Psat(T) (IAPWS-95) is subtracted from the total "
               "you enter. Chlor-alkali: a_w = 0.865 over depleted brine (anode) and Olsson et al. 1997 for 32 % "
               "NaOH (cathode, about 0.48 at 90 °C).",
        "dCp": "Optional. ΔCp° of the reaction (products − reactants, standard partial molar heat capacities at "
               "25 °C, NBS tables). Adds the curvature of E°(T): about −4 mV at 90 °C for chlor-alkali. Blank = 0.",
        "constants": "F = 96,485.332 C/mol, R = 8.314463 J/(mol·K), T₀ = 298.15 K, P° = 1 bar (10⁵ Pa).",
    },
    assumptions=(
        "Equilibrium (zero-current) voltage only. Overpotentials (Tafel), ohmic drop and current efficiency are "
        "not included.",
        "E°cell(T) = E°(25 °C) + (dE°/dT)·(T − T₀) − (ΔCp°/nF)·[(T − T₀) − T·ln(T/T₀)]: ΔS° from the temperature "
        "coefficients and a constant ΔCp°. Ionic heat capacities vary with temperature, so expect errors of a "
        "few mV at 90 °C and more above about 150 °C. Aqueous data only: not for molten salts.",
        "Gases ideal: activity = p/P°, P° = 1 bar. The fugacity correction is under 0.5 mV for Cl₂ up to about "
        "3 bar abs, and far less for H₂ and O₂. Gas dissolved in the electrolyte is taken to be in equilibrium with the gas phase.",
        "Pressure acts through the gases only; the effect of pressure on liquids and solids (ΔV of the "
        "condensed phases) is ignored: about 0.4 mV per 10 bar for chlor-alkali.",
        "Q is for dissolved species and liquids and is entered by you. Activity coefficients and water activity "
        "at plant concentrations are not estimated (except water vapour pressure for the wet-gas options).",
        "Thermoneutral voltage uses ΔH(T) = ΔH°(25 °C) + ΔCp°·(T − T₀) at standard activities; for chlor-alkali "
        "about 2.31 V at 25 °C. Heats of mixing and dilution are not included.",
        "Tabulated E° are for 1 bar. Older tables use 1 atm; the difference is (RT/nF)·ν·ln 1.01325, 0.17 mV for "
        "n = 2 and one mole of gas.",
    ),
    references=(
        "S. G. Bratsch, \"Standard electrode potentials and temperature coefficients in water at 298.15 K\", "
        "J. Phys. Chem. Ref. Data 18 (1989) 1–21: E° and isothermal dE°/dT.",
        "CRC Handbook of Chemistry and Physics, \"Electrochemical series\"; Bard, Parsons & Jordan, Standard "
        "Potentials in Aqueous Solution (IUPAC, 1985).",
        "D. D. Wagman et al., \"The NBS tables of chemical thermodynamic properties\", J. Phys. Chem. Ref. Data 11 "
        "Suppl. 2 (1982): S° and Cp° behind dE°/dT and ΔCp°.",
        "T. F. O'Brien, T. V. Bommaraju & F. Hine, Handbook of Chlor-Alkali Technology, vol. I (Springer, 2005), "
        "ch. 4: thermodynamics and decomposition voltage of chlor-alkali cells.",
        "Olsson, Jernqvist & Aly, Int. J. Thermophysics 18 (1997) 779–793: water vapour pressure over NaOH "
        "solutions.",
    ),
)
