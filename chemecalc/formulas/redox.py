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

from chemecalc import brine, numeric
from chemecalc.errors import CalcError
from chemecalc.gas import WATER_ACTIVITY, water_vapour_pressure
from chemecalc.model import Condition, ExplicitFormula, Preset, Variable

F = 96485.33212  # C/mol (CODATA 2018, exact)
R = 8.314462618  # J/(mol K) (exact)
T0 = 298.15  # K, reference temperature of the tables
P0 = 1e5  # Pa, standard pressure (1 bar, IUPAC)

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
    Condition("c_NaCl", "Chlor-alkali anolyte (depleted brine) NaCl", "c_NaCl", "kg/m**3", ("g/L",)),
    Condition("w_NaOH", "Chlor-alkali catholyte NaOH strength", "w_NaOH", "dimensionless", ("percent",)),
)

DEFAULT_BRINE, DEFAULT_CAUSTIC = 200.0, 0.32  # g/L NaCl, NaOH mass fraction (membrane cell)


def _water_activity(v: Mapping[str, float], side: str, wet: str, T: float) -> float:
    if wet == "water":
        return 1.0
    if side == "an":
        if "c_NaCl" in v:
            return brine.nacl(brine.nacl_molality(v["c_NaCl"]), T)[1]
        return WATER_ACTIVITY["brine"]
    return brine.naoh_water_activity(v.get("w_NaOH", DEFAULT_CAUSTIC), T)


def _cathode_kind(v: Mapping[str, float]) -> str | None:
    """Which chlor-alkali cell the potentials describe: "h2" (H₂-evolving), "odc" (O₂-depolarised)."""
    if abs(v["E_an"] - CL2[0]) > 1e-4:
        return None
    if abs(v["E_cat"] - H2O_H2[0]) < 1e-4:
        return "h2"
    if abs(v["E_cat"] - O2_OH[0]) < 1e-4:
        return "odc"
    return None


def _electrolyte(v: Mapping[str, float], T: float, kind: str | None = "auto") -> dict[str, float] | None:
    """Chlor-alkali electrolyte activities when brine and caustic strengths are given, with
    ln q1: the activity quotient per electron, (γ±m)²_NaOH / ((γ±m)²_NaCl · a_w^k), k = 1 for an
    H₂ cathode (one H₂O per e⁻) and ½ for an O₂-depolarised one."""
    if "c_NaCl" not in v and "w_NaOH" not in v:
        return None
    if kind == "auto":
        kind = _cathode_kind(v)
    if kind is None:
        return None
    if "c_NaCl" not in v or "w_NaOH" not in v:
        raise CalcError("Enter both the anolyte NaCl (g/L) and the catholyte NaOH (%), or neither")
    w = v["w_NaOH"]
    if not 0 < w < 0.5:
        raise CalcError("Catholyte NaOH must be between 0 and 50 %")
    m_cl, m_oh = brine.nacl_molality(v["c_NaCl"]), brine.naoh_molality(w)
    g_cl, aw_an = brine.nacl(m_cl, T)
    g_oh = brine.naoh_gamma(m_oh, T)
    aw_cat = brine.naoh_water_activity(w, T)
    k = 1.0 if kind == "h2" else 0.5
    ln_na = math.log(g_oh * m_oh) - math.log(g_cl * m_cl)  # Na⁺ moved from anolyte to catholyte, per e⁻
    ln_q1 = 2 * math.log(g_oh * m_oh) - 2 * math.log(g_cl * m_cl) - k * math.log(aw_cat)
    return {"ln_na": ln_na, "m_cl": m_cl, "g_cl": g_cl, "aw_an": aw_an, "m_oh": m_oh, "g_oh": g_oh, "aw_cat": aw_cat,
            "ln_q1": ln_q1}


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
            p_w = _water_activity(v, side, wet, T) * water_vapour_pressure(T)
            if p_w >= P:
                raise CalcError(f"{name}: water would boil at {T - 273.15:.4g} °C and {P / 1000:.4g} kPa abs "
                                f"(vapour pressure {p_w / 1000:.4g} kPa)")
        out[side] = (nu, P - p_w, p_w)
    return out


def _parts(v: Mapping[str, float], T: float, kind: str | None = "auto") -> dict[str, float]:
    """Each term of the Nernst equation at T (all in V, n from v)."""
    n = v["n"]
    dCp = v.get("dCp", 0.0)
    e_std = v["E_cat"] - v["E_an"]
    lin = v["dEdT"] * (T - T0)
    cp = -dCp / (n * F) * ((T - T0) - T * math.log(T / T0))
    gases = _gas_pressures(v, T)
    gas = -R * T / (n * F) * sum(nu * math.log(p / P0) for nu, p, _ in gases.values())
    act = -R * T / (n * F) * math.log(v["Q"])
    el = _electrolyte(v, T, kind)
    est = -R * T / F * el["ln_q1"] if el else 0.0  # n·ln q1 / n: independent of n
    return {"std": e_std, "lin": lin, "cp": cp, "gas": gas, "act": act, "est": est, "el": el,
            "E": e_std + lin + cp + gas + act + est}


def _solve(key: str, v: Mapping[str, float]) -> float:
    if key != "Q" and v.get("Q", 1) <= 0:
        raise CalcError("The activity quotient Q must be greater than zero")
    E = v.get("E")
    if key == "E":
        return _parts(v, v["T"])["E"]
    if key == "T":
        def residual(T):
            return _parts(v, T)["E"] - E  # in V: a root within 1 µV is an answer
        lo, hi = 250.0, 600.0
        if v.get("wet", "dry") != "dry":
            hi = 646.0
        if _cathode_kind(v) and ("c_NaCl" in v or "w_NaOH" in v):
            lo, hi = brine.T_MIN, brine.T_MAX
        roots = numeric.find_roots(residual, lo, hi, n=600)
        if not roots:
            raise CalcError(f"No temperature between {lo - 273.15:.0f} and {hi - 273.15:.0f} °C gives this voltage; "
                            "check the inputs")
        return roots[-1]  # E(T) can curve back (ΔCp°, activities): give the higher temperature
    T = v["T"]
    if key in ("E_cat", "E_an"):
        # Try each chlor-alkali cell the answer could be (the brine/caustic estimate depends on it);
        # keep the one the answer turns out to be, else the plain answer.
        plain = None
        for kind in ("h2", "odc", None):
            p = _parts(v | {key: 0.0}, T, kind)
            x = E - p["E"] if key == "E_cat" else p["E"] - E
            if kind is None or _cathode_kind(v | {key: x}) == kind:
                if kind is not None or plain is None:
                    plain = x
                if kind is not None:
                    return x
        return plain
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
        denom = p["std"] + p["lin"] + p["est"] - E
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
    el = p["el"]
    if el:
        na = -R * T / F * el["ln_na"]
        out["Brine and caustic activities"] = (
            f"{_mv(p['est'])}, of which {_mv(na)} is Na⁺ crossing the membrane (without it E = {E - na:.5g} V, as "
            f"decomposition voltages are often quoted): anolyte {el['m_cl']:.4g} mol/kg NaCl, γ± = {el['g_cl']:.4g}, a_w = {el['aw_an']:.3f}; "
            f"catholyte {el['m_oh']:.4g} mol/kg NaOH, γ± = {el['g_oh']:.4g}, a_w = {el['aw_cat']:.3f} "
            f"(estimated Q = {math.exp(n * el['ln_q1']):.4g})")
    elif ("c_NaCl" in v or "w_NaOH" in v) and not _cathode_kind(v):
        out["Brine and caustic activities"] = "Not used: they apply only to the chlor-alkali cells (Cl₂ anode)"
    out["Activity term −(RT/nF)·ln Q"] = f"{_mv(p['act'])} (Q = {v['Q']:.4g}" + (
        ", on top of the brine and caustic estimate)" if el else ")")
    out["Nernst slope (RT/nF)·ln 10"] = f"{R * T / (n * F) * math.log(10) * 1000:.4g} mV per tenfold change in Q"
    out["ΔG of the reaction"] = f"{dG / 1000:.5g} kJ per mol of reaction as written (n = {n:g} mol e⁻)"
    if E < 0:
        e_tn = dH / (n * F)
        out["Cell type"] = (f"Electrolysis (non-spontaneous): needs at least {-E:.4g} V applied, the reversible "
                            "decomposition voltage. Real cells add overpotentials and ohmic drop.")
        out["Thermoneutral voltage ΔH/nF"] = (
            f"{e_tn:.4g} V (standard ΔH; heats of mixing and dilution not included): a cell run above it heats up"
            + (f", between {-E:.4g} V and {e_tn:.4g} V it absorbs heat" if e_tn > -E else ""))
    elif E > 0:
        out["Cell type"] = f"Galvanic (spontaneous): delivers up to {E:.4g} V at zero current"
        if dH < 0:
            out["Thermal voltage −ΔH/nF"] = (f"{-dH / (n * F):.4g} V; highest possible efficiency ΔG/ΔH = "
                                            f"{dG / dH * 100:.3g} %")
    else:
        out["Cell type"] = "At equilibrium (E = 0): no net reaction"
    return out


def _cell(id_: str, name: str, cat: tuple[float, float], an: tuple[float, float], n: int,
          nu_cat: float, nu_an: float, dCp: float, electrolyte: bool = False) -> Preset:
    """A cell from two reduction half-reactions, each (E° in V, dE°/dT in mV/K)."""
    values = {"E_cat": (cat[0], "V"), "E_an": (an[0], "V"), "dEdT": (round(cat[1] - an[1], 4), "mV/K"),
              "n": (n, "dimensionless"), "Q": (1, "dimensionless"),
              "nu_cat": (nu_cat, "dimensionless"), "nu_an": (nu_an, "dimensionless"), "dCp": (dCp, "J/mol/K")}
    if electrolyte:
        values |= {"c_NaCl": (DEFAULT_BRINE, "g/L"), "w_NaOH": (DEFAULT_CAUSTIC * 100, "percent")}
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
          H2O_H2, CL2, 2, 1, 1, -112.1, electrolyte=True),
    _cell("odc", "Chlor-alkali, O₂-depolarised cathode: 4Cl⁻ + O₂ + 2H₂O → 2Cl₂ + 4OH⁻",
          O2_OH, CL2, 4, -1, 2, -160.5, electrolyte=True),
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
        Variable("Q", "Activity quotient Q of dissolved species (× the brine/caustic estimate, if given)", "Q",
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
    conditions_label="Gases, heat capacity and chlor-alkali electrolytes (optional; blank pressure = 1 bar)",
    presets=PRESETS,
    preset_label="Cell",
    preset_custom="Custom (enter E°, dE°/dT, n, ν)",
    notes=("Sign: E = E_cathode − E_anode. E < 0 is an electrolysis (chlor-alkali at 25 °C: −2.186 V, so at least "
           "2.186 V must be applied); E > 0 a battery or fuel cell.",
           "Gas pressures enter through ν, the moles of gas each electrode makes per reaction as written (negative "
           "if it uses gas). Pick gauge units (psig, kPag, barg) for a gauge reading.",
           "Chlor-alkali presets also fill brine (200 g/L NaCl) and caustic (32 % NaOH) strengths, so their "
           "activities are included. Clear both boxes for standard activities (Q alone).",
           "If two temperatures give the voltage asked for, the higher one is shown.",),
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
             "reactants)^ν, for the reaction as written. Pure solids and pure water are 1; 1 = all at standard "
             "activity. For the chlor-alkali cells, enter the brine and caustic strengths below instead and leave "
             "Q = 1: the calculator then estimates their activities, and Q multiplies that estimate (use it for "
             "anything else, or to apply your own correction).",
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
               "you enter. Chlor-alkali: over the brine and caustic strengths below (Pitzer for brine, Olsson et al. "
               "1997 for caustic), or 0.865 (200 g/L brine) and 32 % NaOH (about 0.48 at 90 °C) when blank.",
        "c_NaCl": "Optional, chlor-alkali cells only. NaCl in the anolyte leaving the cell (depleted brine), g per "
                  "litre of solution, e.g. 200 g/L (feed is about 300 g/L). Converted to mol/kg water with the "
                  "density of NaCl solutions at about 20–25 °C. With the catholyte strength, gives the activities "
                  "of Cl⁻, OH⁻, Na⁺ and water in the Nernst equation.",
        "w_NaOH": "Optional, chlor-alkali cells only. NaOH mass fraction of the catholyte (caustic leaving the "
                  "cell), e.g. 32 % for membrane cells. Valid 2–44 %.",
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
        "Brine and caustic estimate (chlor-alkali cells, when both strengths are given): an ideal cation membrane "
        "that only Na⁺ crosses, so the cell reaction is 2NaCl(anolyte) + 2H₂O(catholyte) → Cl₂ + H₂ + "
        "2NaOH(catholyte) and Q = (γ±m)⁴_NaOH / ((γ±m)⁴_NaCl · a_w²). Half of the log-activity term (the Na⁺ "
        "part) is the membrane's concentration potential; the result line shows it and the voltage without it. "
        "Water dragged through with Na⁺ (about 3.5–4.5 mol per mol) and imperfect membrane selectivity are not "
        "included. Not for diaphragm cells, whose catholyte is a NaOH–NaCl mixture.",
        "NaCl γ± and water activity: Pitzer equations with temperature-dependent NaCl parameters (PHREEQC "
        "pitzer.dat), 0–200 °C up to saturation; matches Hamer & Wu at 25 °C within 0.4 %.",
        "NaOH γ±: Hamer & Wu at 25 °C (0.5–20 mol/kg), corrected to T with Pitzer's NaOH temperature derivatives "
        "up to 6 mol/kg and, above that, with the Gibbs–Helmholtz equation using Olsson et al. NaOH enthalpies. "
        "No published γ± data at 90 °C and 32 % were found to check against, so take the caustic term as an "
        "estimate (an error of 10 % in γ± is about 6 mV at 90 °C). Valid 0–100 °C. Catholyte water activity from "
        "Olsson et al. vapour pressures.",
        "Thermoneutral voltage uses ΔH(T) = ΔH°(25 °C) + ΔCp°·(T − T₀) at standard activities; for chlor-alkali "
        "about 2.31 V at 25 °C. Heats of mixing and dilution are not included.",
        "Tabulated E° are for 1 bar. Older tables use 1 atm; the difference is (RT/nF)·ν·ln 1.01325, 0.17 mV for "
        "n = 2 and one mole of gas.",
    ),
    references=(
        "W. J. Hamer & Y.-C. Wu, \"Osmotic coefficients and mean activity coefficients of uni-univalent electrolytes "
        "in water at 25 °C\", J. Phys. Chem. Ref. Data 1 (1972) 1047: NaOH and NaCl γ±.",
        "K. S. Pitzer & G. Mayorga, J. Phys. Chem. 77 (1973) 2300, and K. S. Pitzer, Activity Coefficients in "
        "Electrolyte Solutions, 2nd ed. (CRC, 1991): Pitzer equations; NaCl and NaOH parameters with temperature "
        "terms as in PHREEQC's pitzer.dat (Parkhurst & Appelo, USGS; C. A. J. Appelo, Appl. Geochem. 55 (2015) 62).",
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
