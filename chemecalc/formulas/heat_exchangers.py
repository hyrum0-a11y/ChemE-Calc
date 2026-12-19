"""Heat transfer: heat duty, the LMTD design equation (with the shell-and-tube F factor),
the ε-NTU method, and the overall coefficient U from film, wall and fouling resistances.
"""

from __future__ import annotations

import math
from typing import Mapping

from chemecalc.errors import CalcError
from chemecalc.model import Condition, ExplicitFormula, PowerLawFormula, Preset, Variable
from chemecalc.numeric import find_root

CATEGORY = "Heat transfer"

Q_UNITS = ("kW", "W", "MW", "Btu/hr", "MMBtu/hr", "kcal/hr", "ton_of_refrigeration")
MDOT_UNITS = ("kg/s", "kg/hr", "t/hr", "lb/hr", "lb/s")
CP_UNITS = ("kJ/(kg*K)", "J/(kg*K)", "Btu/(lb*delta_degF)", "kcal/(kg*K)")
DT_UNITS = ("delta_degC", "delta_degF", "K")
T_UNITS = ("degC", "degF", "K", "degR")
U_UNITS = ("W/(m**2*K)", "kW/(m**2*K)", "Btu/(hr*ft**2*delta_degF)")
A_UNITS = ("m**2", "ft**2", "cm**2")
R_UNITS = ("m**2*K/W", "hr*ft**2*delta_degF/Btu")
BTU_HR = 0.29307107017222  # W
FT2 = 0.09290304  # m2
U_BTU = 5.678263341  # W/(m2 K) per Btu/(hr ft2 °F)


def _g(x: float) -> str:
    return f"{x:.4g}" if abs(x) < 1e4 else f"{x:,.0f}"


def _duty(q: float) -> str:
    return (f"{_g(q / 1000)} kW · {_g(q / BTU_HR)} Btu/h · {_g(q / BTU_HR / 1e6)} MMBtu/h · "
            f"{_g(q / 3516.8533)} TR (tons of refrigeration)")


def _temp(t: float) -> str:
    return f"{t - 273.15:.4g} °C ({(t - 273.15) * 1.8 + 32:.4g} °F)"


def _dtemp(dt: float) -> str:
    return f"{dt:.4g} K = {dt:.4g} Δ°C ({dt * 1.8:.4g} Δ°F)"


def _ua(ua: float) -> str:
    return f"{_g(ua / 1000)} kW/K ({_g(ua / BTU_HR * 5 / 9)} Btu/(h·°F))"


Q_VAR = Variable("Q", "Heat duty (heat transferred)", "Q", "W", "kW", Q_UNITS)
DUTY_DEF = ("Heat duty: rate of heat transferred, e.g. picked up by the cold stream. kW, Btu/h or TR (ton of "
            "refrigeration = 12,000 Btu/h = 3.517 kW).")


# --- 1. Heat duty -----------------------------------------------------------------

DUTY_SENSIBLE = PowerLawFormula(
    id="heat_duty",
    name="Heat duty, sensible (Q = ṁ·cp·ΔT)",
    category=CATEGORY,
    equation="Q = ṁ·cp·ΔT",
    description="Heat a stream gains or loses when its temperature changes without a phase change. Do it for "
                "each side of an exchanger: both should give the same Q (less any heat lost to surroundings).",
    variables=(
        Q_VAR,
        Variable("mdot", "Mass flow", "ṁ", "kg/s", "kg/hr", MDOT_UNITS),
        Variable("cp", "Specific heat (constant pressure)", "cp", "J/(kg*K)", "kJ/(kg*K)", CP_UNITS, property="cp"),
        Variable("dT", "Temperature change |T_out − T_in|", "ΔT", "K", "delta_degC", DT_UNITS),
    ),
    exponents={"mdot": 1, "cp": 1, "dT": 1, "Q": -1},
    extras=lambda v: {"Heat duty": _duty(v["Q"]), "ṁ·cp (heat capacity rate)": _ua(v["mdot"] * v["cp"])},
    notes=("Enter ΔT in Δ°C or Δ°F (a temperature difference): 10 Δ°C = 10 K = 18 Δ°F.",),
    definitions={
        "Q": DUTY_DEF,
        "mdot": "Mass flow of the stream.",
        "cp": "Specific heat at constant pressure, at the mean temperature (T_in + T_out)/2. Water ≈ 4.18 kJ/(kg·K) "
              "(1 Btu/(lb·°F)); NaCl brine (26 %) ≈ 3.3; 50 % NaOH ≈ 3.2; Cl₂ gas ≈ 0.48; air ≈ 1.006. Load it "
              "from a fluid, or tick cp on the Properties tab.",
        "dT": "Temperature change of the stream, outlet minus inlet, as a positive difference.",
    },
    assumptions=(
        "No phase change in the stream (use the latent calculator for condensing or boiling, and add both "
        "parts if a stream is heated and then boils).",
        "cp constant over the range, taken at the mean temperature. For wide ranges or near a phase change, use "
        "the enthalpy difference: Q = ṁ·(h_out − h_in) (Properties tab gives h).",
        "Steady flow; kinetic and potential energy changes and pressure work neglected.",
    ),
    references=("Perry's Chemical Engineers' Handbook, 9th ed., Sec. 11 (Heat-Transfer Equipment).",
                "Incropera et al., Fundamentals of Heat and Mass Transfer, 7th ed., ch. 11.",),
)

# Latent heats from CoolProp (water: IAPWS-95; chlorine: HEOS), saturated at the stated condition.
LATENT = (
    Preset("steam_0", "Steam, 0 psig (100 °C / 212 °F): 2,256 kJ/kg", {"lam": (2256.4, "kJ/kg")}),
    Preset("steam_15", "Steam, 15 psig (121 °C / 250 °F): 2,199 kJ/kg", {"lam": (2199.4, "kJ/kg")}),
    Preset("steam_50", "Steam, 50 psig (148 °C / 298 °F): 2,121 kJ/kg", {"lam": (2121.2, "kJ/kg")}),
    Preset("steam_100", "Steam, 100 psig (170 °C / 338 °F): 2,049 kJ/kg", {"lam": (2049.1, "kJ/kg")}),
    Preset("steam_150", "Steam, 150 psig (185 °C / 366 °F): 1,994 kJ/kg", {"lam": (1994.5, "kJ/kg")}),
    Preset("cl2_nbp", "Chlorine at 1 atm (−34 °C): 287 kJ/kg", {"lam": (287.0, "kJ/kg")}),
    Preset("cl2_0", "Chlorine at 0 °C (3.68 bar abs): 266 kJ/kg", {"lam": (266.1, "kJ/kg")}),
    Preset("cl2_20", "Chlorine at 20 °C (6.76 bar abs): 252 kJ/kg", {"lam": (251.8, "kJ/kg")}),
)

DUTY_LATENT = PowerLawFormula(
    id="heat_duty_latent",
    name="Heat duty, condensing or boiling (Q = ṁ·λ)",
    category=CATEGORY,
    equation="Q = ṁ·λ",
    description="Heat released by a condensing vapour (e.g. heating steam) or taken up by a boiling liquid, at "
                "constant temperature. Solve for ṁ to get the steam needed for a duty.",
    variables=(
        Q_VAR,
        Variable("mdot", "Mass condensed or boiled", "ṁ", "kg/s", "kg/hr", MDOT_UNITS),
        Variable("lam", "Latent heat of vaporisation", "λ", "J/kg", "kJ/kg", ("kJ/kg", "J/kg", "Btu/lb", "kcal/kg")),
    ),
    exponents={"mdot": 1, "lam": 1, "Q": -1},
    extras=lambda v: {"Heat duty": _duty(v["Q"])},
    presets=LATENT,
    preset_label="Fluid",
    preset_custom="Custom (enter λ)",
    definitions={
        "Q": DUTY_DEF,
        "mdot": "Mass of vapour condensed (or liquid boiled) per unit time.",
        "lam": "Latent heat of vaporisation h_fg = h_vapour − h_liquid at the saturation pressure. It falls as "
               "pressure rises, to zero at the critical point. Steam presets are at the gauge pressure in the "
               "steam chest (atmosphere 14.696 psia).",
    },
    assumptions=(
        "Vapour enters saturated and leaves as saturated liquid. Superheat (ṁ·cp,v·ΔT) and condensate subcooling "
        "(ṁ·cp,l·ΔT) add to Q: work them out with the sensible calculator. A steam trap usually drains "
        "condensate near saturation.",
        "Pure fluid, so condensing or boiling at one temperature. Mixtures change temperature as they condense.",
        "Wet steam of quality x gives only x·λ per kg.",
    ),
    references=("IAPWS-95 (water) and CoolProp HEOS (chlorine), via CoolProp 6: Bell et al., Ind. Eng. Chem. Res. "
                "53 (2014) 2498.", "Perry's Chemical Engineers' Handbook, 9th ed., Sec. 2 (steam tables).",),
)


# --- 2. LMTD design equation with the F factor ------------------------------------

ARR_LMTD = {
    "counter": "Counter-current (true counter-flow, double pipe)",
    "parallel": "Co-current (parallel flow)",
    "shell1": "Shell-and-tube: 1 shell pass, 2, 4, 6… tube passes",
    "shell2": "Shell-and-tube: 2 shell passes, 4, 8… tube passes",
    "shell3": "Shell-and-tube: 3 shell passes, 6, 12… tube passes",
}
TEMPS = ("Th_in", "Th_out", "Tc_in", "Tc_out")


def _lmtd(d1: float, d2: float) -> float:
    if d1 <= 0 or d2 <= 0:
        raise ValueError("terminal difference must be > 0")
    if abs(d1 - d2) <= 1e-9 * max(d1, d2):
        return 0.5 * (d1 + d2)
    return (d1 - d2) / math.log(d1 / d2)


def _pr(thi: float, tho: float, tci: float, tco: float) -> tuple[float, float]:
    """P (cold-side effectiveness) and R (ratio of heat capacity rates C_c/C_h)."""
    return (tco - tci) / (thi - tci), (thi - tho) / (tco - tci)


def f_factor(p: float, r: float, shells: int) -> float:
    """LMTD correction F for `shells` shell passes with 2n tube passes each (Bowman, Mueller and
    Nagle 1940): F = NTU of a counter-flow exchanger / NTU actually needed for the same P and R.
    Raises ValueError where the arrangement can't reach this P (too large a temperature cross)."""
    if not 0 < p < 1 or r < 0:
        raise ValueError("P out of range")
    if r * p >= 1:
        raise ValueError("P·R >= 1")
    if abs(r - 1) < 1e-9:
        ntu_cf = p / (1 - p)
        p1 = p / (shells - (shells - 1) * p)
    else:
        ntu_cf = math.log((1 - p * r) / (1 - p)) / (1 - r)
        x = ((1 - p * r) / (1 - p)) ** (1 / shells)
        p1 = (x - 1) / (x - r)
    s = math.sqrt(r * r + 1)
    den = 2 - p1 * (r + 1 + s)
    if den <= 0:
        raise ValueError("infeasible for this shell count")
    ntu1 = math.log((2 - p1 * (r + 1 - s)) / den) / s
    return ntu_cf / (shells * ntu1)


def _check_order(arr: str, thi: float, tho: float, tci: float, tco: float) -> None:
    if thi < tho:
        raise CalcError("The hot stream must cool: T_h,in ≥ T_h,out")
    if tco < tci:
        raise CalcError("The cold stream must warm: T_c,out ≥ T_c,in")
    if thi - tho + tco - tci <= 0:
        raise CalcError("Both streams keep their temperature, so no heat flows; check the temperatures")
    if arr == "parallel":
        if not (thi > tci and tho > tco):
            raise CalcError("Co-current: the hot stream must stay hotter at both ends (T_h,out > T_c,out)")
    elif not (thi > tco and tho > tci):
        raise CalcError("Each end needs the hot stream hotter: T_h,in > T_c,out and T_h,out > T_c,in")


def mean_dt(arr: str, thi: float, tho: float, tci: float, tco: float) -> tuple[float, float, float, float]:
    """(ΔT₁, ΔT₂, LMTD, F); raises CalcError for impossible temperatures."""
    _check_order(arr, thi, tho, tci, tco)
    if arr == "parallel":
        d1, d2 = thi - tci, tho - tco
    else:
        d1, d2 = thi - tco, tho - tci
    lm = _lmtd(d1, d2)
    f = 1.0
    if arr.startswith("shell") and thi > tho and tco > tci:  # an isothermal side gives F = 1
        p, r = _pr(thi, tho, tci, tco)
        try:
            f = f_factor(p, r, int(arr[-1]))
        except ValueError:
            raise CalcError(f"These temperatures need more shell passes: with {arr[-1]} shell pass(es) the "
                            f"temperature cross is too large (F has no value). Try more shells or counter-flow") from None
    return d1, d2, lm, f


def _arr(v: Mapping) -> str:
    return v.get("arr", "counter")


def _lmtd_solve(key: str, v: Mapping[str, float]) -> float:
    arr = _arr(v)
    if key in ("Q", "U", "A"):
        _, _, lm, f = mean_dt(arr, *(v[t] for t in TEMPS))
        if key == "Q":
            return v["U"] * v["A"] * f * lm
        return v["Q"] / (v["A" if key == "U" else "U"] * f * lm)
    # a temperature: no closed form once F depends on it, so find the root
    ua = v["U"] * v["A"]

    def resid(x: float) -> float:
        t = {k: v.get(k, x) for k in TEMPS} | {key: x}
        _, _, lm, f = mean_dt(arr, *(t[k] for k in TEMPS))
        return ua * f * lm / v["Q"] - 1

    known = [v[k] for k in TEMPS if k != key]
    reach = 30 * (max(known) - min(known) + v["Q"] / ua) + 50  # LMTD needs ΔT within this of the others
    lo, hi = max(1e-6, min(known) - reach), max(known) + reach
    names = {"Th_in": "hot inlet", "Th_out": "hot outlet", "Tc_in": "cold inlet", "Tc_out": "cold outlet"}
    return find_root(resid, lo, hi, n=20000, what=f"{names[key]} temperature", prefer="first")


def _lmtd_extras(v) -> dict[str, str]:
    arr = _arr(v)
    thi, tho, tci, tco = (v[k] for k in TEMPS)
    d1, d2, lm, f = mean_dt(arr, thi, tho, tci, tco)
    q = v["Q"]
    out = {
        "Heat duty": _duty(q),
        "Terminal differences ΔT₁, ΔT₂": f"{d1:.4g} K, {d2:.4g} K (approach {min(d1, d2):.4g} K)",
        "LMTD": _dtemp(lm),
        "F (LMTD correction)": f"{f:.4f}" + ("" if arr.startswith("shell") else " (pure counter/co-current flow)"),
        "Effective mean ΔT = F·LMTD": _dtemp(f * lm),
        "U·A": _ua(v["U"] * v["A"]),
    }
    if thi > tho and tco > tci:
        p, r = _pr(thi, tho, tci, tco)
        out["P, R"] = f"P = {p:.4f} (cold-side effectiveness), R = {r:.4f} (= C_c/C_h)"
    if thi > tho:
        out["Hot side ṁ·cp = Q/ΔT_h"] = _ua(q / (thi - tho))
    if tco > tci:
        out["Cold side ṁ·cp = Q/ΔT_c"] = _ua(q / (tco - tci))
    if arr.startswith("shell") and f < 0.75:
        out["Warning"] = "F < 0.75: steep part of the F curve, so small errors in temperature give big errors " \
                         "in area. Use more shell passes or a counter-flow exchanger."
    elif arr.startswith("shell") and tco > tho:
        out["Note"] = "Temperature cross (T_c,out > T_h,out): workable here, but check F stays above 0.75–0.8."
    return out


def _arr_condition(options: dict[str, str]) -> Condition:
    return Condition("arr", "Flow arrangement", "", None, tuple(options), labels=options)


LMTD = ExplicitFormula(
    id="hx_lmtd",
    name="Exchanger design: Q = U·A·F·LMTD",
    category=CATEGORY,
    equation="Q = U·A·F·ΔT_lm,   ΔT_lm = (ΔT₁ − ΔT₂) / ln(ΔT₁/ΔT₂)",
    description="The design equation. With all four terminal temperatures known, size the area (solve for A), "
                "check an existing exchanger (solve for U, the U it is achieving), or find one temperature. Pick "
                "the flow arrangement below: shell-and-tube exchangers get the F correction automatically.",
    variables=(
        Q_VAR,
        Variable("U", "Overall heat transfer coefficient", "U", "W/(m**2*K)", "W/(m**2*K)", U_UNITS),
        Variable("A", "Heat transfer area", "A", "m**2", "m**2", A_UNITS),
        Variable("Th_in", "Hot stream inlet temperature", "T_h,in", "K", "degC", T_UNITS),
        Variable("Th_out", "Hot stream outlet temperature", "T_h,out", "K", "degC", T_UNITS),
        Variable("Tc_in", "Cold stream inlet temperature", "T_c,in", "K", "degC", T_UNITS),
        Variable("Tc_out", "Cold stream outlet temperature", "T_c,out", "K", "degC", T_UNITS),
    ),
    solve_fn=_lmtd_solve,
    extras=_lmtd_extras,
    conditions=(_arr_condition(ARR_LMTD),),
    conditions_label="Exchanger",
    notes=("Condensing steam or boiling: enter the same inlet and outlet temperature for that side (F = 1).",
           "Q here comes from the heat duty calculators (Q = ṁ·cp·ΔT for either stream)."),
    definitions={
        "Q": DUTY_DEF,
        "U": "Overall coefficient, based on the same area A (usually the tube outside area). Use the U from "
             "resistances calculator, or typical values: water–water 800–1,500 W/(m²·K); steam–water 1,500–4,000; "
             "gas (1 atm)–water 10–50; organic liquids 250–750. 1 Btu/(h·ft²·°F) = 5.678 W/(m²·K).",
        "A": "Heat transfer area on which U is based. Shell-and-tube: A = N_tubes·π·D_o·L.",
        "Th_in": "Hot stream temperature entering the exchanger.",
        "Th_out": "Hot stream temperature leaving.",
        "Tc_in": "Cold stream temperature entering.",
        "Tc_out": "Cold stream temperature leaving.",
        "arr": "How the streams flow. Counter-current gives the largest mean ΔT. Shell-and-tube with N shell "
               "passes and 2N or more tube passes is part counter, part co-current: F < 1 corrects the "
               "counter-current LMTD for it.",
        "LMTD": "Log-mean temperature difference ΔT_lm, from the end differences: counter-current ΔT₁ = T_h,in − "
                "T_c,out, ΔT₂ = T_h,out − T_c,in; co-current ΔT₁ = T_h,in − T_c,in, ΔT₂ = T_h,out − T_c,out. "
                "Shell-and-tube uses the counter-current LMTD.",
        "F": "LMTD correction factor F(P, R) ≤ 1, with P = (T_c,out − T_c,in)/(T_h,in − T_c,in) and R = (T_h,in − "
             "T_h,out)/(T_c,out − T_c,in). Computed exactly (Bowman et al. 1940), not read off a chart. Keep F ≥ "
             "0.75–0.8 in design.",
    },
    assumptions=(
        "Steady state, no heat lost to surroundings, U and cp constant along the exchanger (take them at mean "
        "temperatures). If U varies a lot (e.g. a gas cooled from hot to cold, or partial condensation with "
        "non-condensables such as Cl₂ with water vapour), split the exchanger into zones.",
        "F for shell-and-tube assumes TEMA E shells, equal area per pass, well-mixed shell fluid across any cross "
        "section and an even number of tube passes per shell. Tube-pass count beyond 2 per shell barely changes F.",
        "A side that condenses or boils at one temperature (inlet = outlet) gives F = 1 for any arrangement.",
        "Solving for a temperature uses a root search; if F makes two answers possible, the lower one is given.",
    ),
    references=(
        "Bowman, Mueller & Nagle, \"Mean temperature difference in design\", Trans. ASME 62 (1940) 283–294.",
        "Kern, Process Heat Transfer (McGraw-Hill, 1950), ch. 5 and 7.",
        "TEMA Standards, 10th ed. (2019), Sec. 7: mean temperature difference.",
        "Perry's Chemical Engineers' Handbook, 9th ed., Sec. 11 (typical U values).",
    ),
)


# --- 3. ε-NTU ---------------------------------------------------------------------

ARR_NTU = ARR_LMTD | {
    "cross_unmixed": "Cross-flow, both streams unmixed (plate-fin, tube bank)",
    "cross_cmax_mixed": "Cross-flow, C_max stream mixed, C_min unmixed",
    "cross_cmin_mixed": "Cross-flow, C_min stream mixed, C_max unmixed",
}


def effectiveness(arr: str, ntu: float, cr: float) -> float:
    """ε(NTU, C_r) for each arrangement (Incropera Table 11.3; Kays & London)."""
    if ntu <= 0:
        return 0.0
    if cr < 1e-9:
        return 1 - math.exp(-ntu)
    if arr == "counter":
        if abs(cr - 1) < 1e-9:
            return ntu / (1 + ntu)
        e = math.exp(-ntu * (1 - cr))
        return (1 - e) / (1 - cr * e)
    if arr == "parallel":
        return (1 - math.exp(-ntu * (1 + cr))) / (1 + cr)
    if arr.startswith("shell"):
        n = int(arr[-1])
        n1 = ntu / n
        s = math.sqrt(1 + cr * cr)
        x = math.exp(-n1 * s)
        e1 = 2 / (1 + cr + s * (1 + x) / (1 - x))
        if n == 1:
            return e1
        if abs(cr - 1) < 1e-9:
            return n * e1 / (1 + (n - 1) * e1)
        k = ((1 - e1 * cr) / (1 - e1)) ** n
        return (k - 1) / (k - cr)
    if arr == "cross_unmixed":
        return 1 - math.exp(ntu ** 0.22 / cr * (math.exp(-cr * ntu ** 0.78) - 1))
    if arr == "cross_cmax_mixed":
        return (1 - math.exp(-cr * (1 - math.exp(-ntu)))) / cr
    if arr == "cross_cmin_mixed":
        return 1 - math.exp(-(1 - math.exp(-cr * ntu)) / cr)
    raise CalcError(f"Unknown arrangement '{arr}'")


def _rates(v: Mapping[str, float]) -> tuple[float, float, float, float]:
    ch, cc = v["mh"] * v["cph"], v["mc"] * v["cpc"]
    return ch, cc, min(ch, cc), max(ch, cc)


def _ntu_q(v: Mapping[str, float]) -> float:
    ch, cc, cmin, cmax = _rates(v)
    if v["Th_in"] <= v["Tc_in"]:
        raise CalcError("The hot inlet must be hotter than the cold inlet")
    return effectiveness(_arr(v), v["U"] * v["A"] / cmin, cmin / cmax) * cmin * (v["Th_in"] - v["Tc_in"])


def _ntu_solve(key: str, v: Mapping[str, float]) -> float:
    if key == "Q":
        return _ntu_q(v)
    q = v["Q"]
    if key in ("Th_in", "Tc_in"):  # ε doesn't depend on temperatures: closed form
        ch, cc, cmin, cmax = _rates(v)
        dt = q / (effectiveness(_arr(v), v["U"] * v["A"] / cmin, cmin / cmax) * cmin)
        return v["Tc_in"] + dt if key == "Th_in" else v["Th_in"] - dt
    if key in ("U", "A"):
        ch, cc, cmin, cmax = _rates(v)
        if v["Th_in"] <= v["Tc_in"]:
            raise CalcError("The hot inlet must be hotter than the cold inlet")
        eps = q / (cmin * (v["Th_in"] - v["Tc_in"]))
        cr, arr = cmin / cmax, _arr(v)
        eps_max = effectiveness(arr, 1e3, cr)
        if eps >= eps_max:
            raise CalcError(f"Q needs effectiveness ε = {eps:.4g}, but this arrangement tops out at ε = "
                            f"{eps_max:.4g} (Q_max = {_g(eps_max * cmin * (v['Th_in'] - v['Tc_in']) / 1000)} kW) "
                            "however large the exchanger")
        ntu = find_root(lambda n: effectiveness(arr, n, cr) / eps - 1, 1e-9, 1e3, log=True, what="NTU",
                        prefer="first")
        return ntu * cmin / v["U" if key == "A" else "A"]
    # a flow or cp: Q rises with each, so a log scan finds it
    return find_root(lambda x: _ntu_q(v | {key: x}) / q - 1, 1e-10, 1e10, log=True,
                     what={"mh": "hot flow", "mc": "cold flow"}.get(key, "specific heat"), prefer="first")


def _ntu_extras(v) -> dict[str, str]:
    ch, cc, cmin, cmax = _rates(v)
    q, thi, tci = v["Q"], v["Th_in"], v["Tc_in"]
    tho, tco = thi - q / ch, tci + q / cc
    qmax = cmin * (thi - tci)
    out = {
        "Hot outlet T_h,out": _temp(tho),
        "Cold outlet T_c,out": _temp(tco),
        "Heat duty": _duty(q),
        "Effectiveness ε = Q/Q_max": f"{q / qmax:.4f} (Q_max = C_min·(T_h,in − T_c,in) = {_g(qmax / 1000)} kW)",
        "NTU = U·A/C_min": f"{v['U'] * v['A'] / cmin:.4g}",
        "C_r = C_min/C_max": f"{cmin / cmax:.4g} (C_min is the {'hot' if ch <= cc else 'cold'} stream)",
        "Heat capacity rates ṁ·cp": f"hot {_g(ch / 1000)} kW/K, cold {_g(cc / 1000)} kW/K",
    }
    arr = _arr(v)
    if arr in ARR_LMTD and tho > tci and thi > tco and (arr != "parallel" or tho > tco):
        try:
            _, _, lm, f = mean_dt(arr, thi, tho, tci, tco)
            out["LMTD check"] = f"LMTD {lm:.4g} K, F {f:.4f}: U·A·F·LMTD = {_g(v['U'] * v['A'] * f * lm / 1000)} kW"
        except CalcError:
            pass
    return out


ENTU = ExplicitFormula(
    id="hx_entu",
    name="Exchanger rating: ε-NTU (outlet temperatures)",
    category=CATEGORY,
    equation="Q = ε·C_min·(T_h,in − T_c,in),   ε = f(NTU, C_r),   NTU = U·A/C_min",
    description="Predicts what an existing exchanger does: from its U·A, the two flows and the two inlet "
                "temperatures, gives the duty and both outlet temperatures (under the result). Solve for A to "
                "size an exchanger from a duty when the outlets aren't fixed.",
    variables=(
        Q_VAR,
        Variable("U", "Overall heat transfer coefficient", "U", "W/(m**2*K)", "W/(m**2*K)", U_UNITS),
        Variable("A", "Heat transfer area", "A", "m**2", "m**2", A_UNITS),
        Variable("mh", "Hot stream mass flow", "ṁ_h", "kg/s", "kg/hr", MDOT_UNITS),
        Variable("cph", "Hot stream specific heat", "cp,h", "J/(kg*K)", "kJ/(kg*K)", CP_UNITS, property="cp"),
        Variable("Th_in", "Hot stream inlet temperature", "T_h,in", "K", "degC", T_UNITS),
        Variable("mc", "Cold stream mass flow", "ṁ_c", "kg/s", "kg/hr", MDOT_UNITS),
        Variable("cpc", "Cold stream specific heat", "cp,c", "J/(kg*K)", "kJ/(kg*K)", CP_UNITS, property="cp"),
        Variable("Tc_in", "Cold stream inlet temperature", "T_c,in", "K", "degC", T_UNITS),
    ),
    solve_fn=_ntu_solve,
    extras=_ntu_extras,
    conditions=(_arr_condition(ARR_NTU),),
    conditions_label="Exchanger",
    notes=("Outlet temperatures are listed under the result.",
           "A condensing or boiling side has C → ∞: enter a very large cp for it (e.g. 10⁶ kJ/(kg·K)), or use "
           "the LMTD calculator with equal inlet and outlet temperatures."),
    definitions={
        "Q": DUTY_DEF,
        "U": "Overall coefficient based on area A (see Exchanger design for typical values).",
        "A": "Heat transfer area on which U is based.",
        "mh": "Mass flow of the hot stream.",
        "cph": "Specific heat of the hot stream at its mean temperature.",
        "Th_in": "Hot stream inlet temperature.",
        "mc": "Mass flow of the cold stream.",
        "cpc": "Specific heat of the cold stream at its mean temperature.",
        "Tc_in": "Cold stream inlet temperature.",
        "arr": "Flow arrangement; sets ε(NTU, C_r). For cross-flow, \"mixed\" means the stream is free to mix "
               "across the flow direction (e.g. the gas over a bank of tubes without fins).",
        "C": "Heat capacity rate C = ṁ·cp of a stream; C_min and C_max are the smaller and larger. C_r = C_min/C_max.",
        "NTU": "Number of transfer units U·A/C_min: the exchanger's size relative to the smaller stream.",
        "ε": "Effectiveness Q/Q_max, where Q_max = C_min·(T_h,in − T_c,in) is what an infinite counter-flow "
             "exchanger would transfer.",
    },
    assumptions=(
        "Steady state, no heat loss, U and cp constant (taken at mean temperatures), no phase change except as "
        "the C → ∞ limit.",
        "Shell-and-tube: TEMA E shells in series, each with an even number of tube passes. Cross-flow both "
        "unmixed uses the usual approximate formula (within about 1 % of the exact series).",
        "Solving for U, A, a flow or a cp uses a root search; temperatures solve exactly.",
    ),
    references=(
        "Kays & London, Compact Heat Exchangers, 3rd ed. (McGraw-Hill, 1984).",
        "Incropera, DeWitt, Bergman & Lavine, Fundamentals of Heat and Mass Transfer, 7th ed. (Wiley, 2011), "
        "Sec. 11.4 and Table 11.3.",
    ),
)


# --- 4. Overall U from resistances ---------------------------------------------------

def _resistances(v: Mapping[str, float]) -> dict[str, float]:
    do, di = v["Do"], v["Di"]
    if di >= do:
        raise CalcError("The tube inside diameter must be smaller than the outside diameter")
    if v["Rfo"] < 0 or v["Rfi"] < 0:
        raise CalcError("Fouling resistances can't be negative")
    return {
        "Outside film 1/h_o": 1 / v["ho"],
        "Outside fouling R_f,o": v["Rfo"],
        "Tube wall": do * math.log(do / di) / (2 * v["kw"]),
        "Inside fouling R_f,i·D_o/D_i": v["Rfi"] * do / di,
        "Inside film D_o/(D_i·h_i)": do / (di * v["hi"]),
    }


def _u_solve(key: str, v: Mapping[str, float]) -> float:
    if key == "U":
        return 1 / sum(_resistances(v).values())
    if key in ("Do", "Di"):
        return find_root(lambda x: 1 / sum(_resistances(v | {key: x}).values()) / v["U"] - 1, 1e-6, 10,
                         log=True, what="diameter", prefer="first")
    full = _resistances(v | {key: 1.0})
    del full[{"ho": "Outside film 1/h_o", "Rfo": "Outside fouling R_f,o", "kw": "Tube wall",
              "Rfi": "Inside fouling R_f,i·D_o/D_i", "hi": "Inside film D_o/(D_i·h_i)"}[key]]
    left = 1 / v["U"] - sum(full.values())  # what this one resistance must be
    if key in ("Rfo", "Rfi") and left > -1e-12 / v["U"]:
        left = max(left, 0.0)  # rounding: a clean exchanger gives exactly 0
    elif left <= 0:
        raise CalcError("The other resistances already add up to more than 1/U; no value fits")
    do, di = v["Do"], v["Di"]
    if key == "Rfo":
        return left
    if key == "Rfi":
        return left * di / do
    return {"ho": 1 / left, "hi": do / (di * left), "kw": do * math.log(do / di) / (2 * left)}[key]


def _u_extras(v) -> dict[str, str]:
    r = _resistances(v)
    total = sum(r.values())
    clean = total - r["Outside fouling R_f,o"] - r["Inside fouling R_f,i·D_o/D_i"]
    u, uc = 1 / total, 1 / clean
    big = max(r, key=r.get)
    out = {
        "U (dirty, design)": f"{_g(u)} W/(m²·K) ({_g(u / U_BTU)} Btu/(h·ft²·°F))",
        "U clean (no fouling)": f"{_g(uc)} W/(m²·K) ({_g(uc / U_BTU)} Btu/(h·ft²·°F))",
        "Capacity lost to fouling": f"{(1 - u / uc) * 100:.3g} % (same area and ΔT); "
                                    f"needs {(uc / u - 1) * 100:.3g} % more area to make up",
        "Controlling resistance": f"{big}: {r[big] / total * 100:.3g} % of the total",
    }
    for name, x in r.items():
        out[name] = f"{x:.4g} m²·K/W ({x / total * 100:.3g} %)"
    out["U based on inside area U_i = U_o·D_o/D_i"] = f"{_g(u * v['Do'] / v['Di'])} W/(m²·K)"
    return out


WALLS = (
    Preset("cs", "Carbon steel: k = 45 W/(m·K)", {"kw": (45, "W/(m*K)")}),
    Preset("ss316", "Stainless 316: k = 16", {"kw": (16, "W/(m*K)")}),
    Preset("ti", "Titanium Gr 2 (brine, wet Cl₂): k = 21", {"kw": (21, "W/(m*K)")}),
    Preset("ni", "Nickel 200 (caustic): k = 70", {"kw": (70, "W/(m*K)")}),
    Preset("monel", "Monel 400: k = 22", {"kw": (22, "W/(m*K)")}),
    Preset("cu", "Copper: k = 390", {"kw": (390, "W/(m*K)")}),
    Preset("admiralty", "Admiralty brass: k = 111", {"kw": (111, "W/(m*K)")}),
    Preset("graphite", "Impervious graphite (HCl, wet Cl₂): k ≈ 100", {"kw": (100, "W/(m*K)")}),
    Preset("glass", "Borosilicate glass: k = 1.1", {"kw": (1.1, "W/(m*K)")}),
)

H_UNITS = U_UNITS
D_UNITS = ("mm", "in", "m", "cm")

U_RES = ExplicitFormula(
    id="hx_overall_u",
    name="Overall U from film, wall and fouling resistances",
    category=CATEGORY,
    equation="1/U_o = 1/h_o + R_f,o + D_o·ln(D_o/D_i)/(2k_w) + R_f,i·D_o/D_i + D_o/(D_i·h_i)",
    description="Adds the resistances in series across a tube wall, based on the outside area. Shows how much "
                "each one controls and how much capacity fouling costs. Solve for a fouling factor to back out "
                "how dirty an exchanger is from its measured U.",
    variables=(
        Variable("U", "Overall coefficient (outside area)", "U_o", "W/(m**2*K)", "W/(m**2*K)", U_UNITS),
        Variable("ho", "Outside (shell-side) film coefficient", "h_o", "W/(m**2*K)", "W/(m**2*K)", H_UNITS),
        Variable("hi", "Inside (tube-side) film coefficient", "h_i", "W/(m**2*K)", "W/(m**2*K)", H_UNITS),
        Variable("Rfo", "Outside fouling resistance", "R_f,o", "m**2*K/W", "m**2*K/W", R_UNITS, positive=False),
        Variable("Rfi", "Inside fouling resistance", "R_f,i", "m**2*K/W", "m**2*K/W", R_UNITS, positive=False),
        Variable("kw", "Tube wall thermal conductivity", "k_w", "W/(m*K)", "W/(m*K)",
                 ("W/(m*K)", "Btu/(hr*ft*delta_degF)")),
        Variable("Do", "Tube outside diameter", "D_o", "m", "mm", D_UNITS),
        Variable("Di", "Tube inside diameter", "D_i", "m", "mm", D_UNITS),
    ),
    solve_fn=_u_solve,
    extras=_u_extras,
    presets=WALLS,
    preset_label="Tube material",
    preset_custom="Custom (enter k_w)",
    notes=("Tube-side h_i: use the Tube-side film coefficient calculator. 3/4 in 16 BWG tube: D_o 19.05 mm, D_i "
           "15.75 mm; 1 in 14 BWG: 25.4 / 21.18 mm.",),
    definitions={
        "U": "Overall coefficient referred to the tube outside area A_o = π·D_o·L per tube, the usual basis for "
             "shell-and-tube. Q = U_o·A_o·F·LMTD.",
        "ho": "Shell-side (outside) film coefficient. Typical W/(m²·K): condensing steam 5,000–15,000; boiling water "
              "3,000–10,000; water 1,000–5,000 (shell side); light organics 500–1,500; gas at 1 atm 20–200.",
        "hi": "Tube-side (inside) film coefficient, e.g. from Dittus-Boelter or Gnielinski.",
        "Rfo": "Fouling resistance on the outside. TEMA design values, m²·K/W: treated cooling-tower water "
               "0.00018–0.00035; river water 0.00035–0.0005; brackish/sea water 0.00018–0.00035; steam (clean) "
               "0.00009; light organics 0.00018; caustic solutions 0.00035; brine 0.00018–0.00035. "
               "1 h·ft²·°F/Btu = 0.1761 m²·K/W. 0 for a clean exchanger.",
        "Rfi": "Fouling resistance on the inside, per inside area (converted to the outside basis by D_o/D_i).",
        "kw": "Thermal conductivity of the tube wall material at the wall temperature.",
        "Do": "Tube outside diameter.",
        "Di": "Tube inside diameter = D_o − 2·wall thickness.",
    },
    assumptions=(
        "Plain round tubes, steady conduction through a cylindrical wall; resistances in series. Finned tubes "
        "need fin efficiency, not included.",
        "Film coefficients and fouling factors are averages over the exchanger. Fouling factors are design "
        "allowances: real fouling grows with time, and over-allowing it oversizes the exchanger.",
        "For a flat wall (plate exchanger) use D_o ≈ D_i (very thin) and fold the plate's t/k into a fouling term.",
    ),
    references=(
        "TEMA Standards, 10th ed. (2019), Sec. 10 (RGP-T-2.4, fouling resistances).",
        "Kern, Process Heat Transfer (McGraw-Hill, 1950), ch. 6.",
        "Perry's Chemical Engineers' Handbook, 9th ed., Sec. 11 (U, fouling) and Sec. 2 (metal conductivities).",
        "Incropera et al., Fundamentals of Heat and Mass Transfer, 7th ed., Sec. 11.2.",
    ),
)
