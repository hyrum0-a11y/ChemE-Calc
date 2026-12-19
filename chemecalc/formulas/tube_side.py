"""Tube-side film coefficient (Gnielinski, Dittus-Boelter, laminar Nu) and pressure drop
(Darcy-Weisbach with Colebrook friction factor)."""

from __future__ import annotations

import math
from typing import Mapping

from chemecalc.errors import CalcError
from chemecalc.formulas.heat_exchangers import CATEGORY, CP_UNITS, H_UNITS, U_BTU, _g
from chemecalc.formulas.reynolds import flow_regime
from chemecalc.model import Condition, ExplicitFormula, Preset, Variable
from chemecalc.numeric import find_root, find_roots

G = 9.80665
PSI = 6894.757293168

RHO = Variable("rho", "Fluid density", "ρ", "kg/m**3", "kg/m**3", ("kg/m**3", "g/cm**3", "lbm/ft**3"),
               property="density")
MU = Variable("mu", "Dynamic viscosity (bulk)", "μ", "Pa*s", "cP", ("cP", "mPa*s", "Pa*s", "lbm/(ft*s)"),
              property="viscosity")
V = Variable("v", "Mean velocity in the tube", "v", "m/s", "m/s", ("m/s", "ft/s", "cm/s"), flow=("D", "rho"))
D = Variable("D", "Tube inside diameter", "D", "m", "mm", ("mm", "in", "m", "cm"))
REF_RE = "Reynolds number Re = ρ·v·D/μ (same as the Reynolds calculator)."
FLUID_DEFS = {
    "rho": "Fluid density at the bulk mean temperature.",
    "mu": "Dynamic viscosity at the bulk mean temperature. Water at 25 °C ≈ 0.89 cP; Cl₂ gas ≈ 0.013 cP.",
    "v": "Mean velocity = volumetric flow per tube / (π·D²/4). Typical tube-side: liquids 1–2.5 m/s (water ≥ 1 "
         "m/s limits fouling), gases 10–30 m/s.",
    "D": "Tube inside diameter (3/4 in 16 BWG: 15.75 mm; 1 in 14 BWG: 21.18 mm). For other ducts, the hydraulic "
         "diameter 4·area/wetted perimeter.",
}


# --- 5. Film coefficient ----------------------------------------------------------

CORR = {
    "gnielinski": "Gnielinski (best general choice)",
    "db_heat": "Dittus-Boelter, fluid being heated (n = 0.4)",
    "db_cool": "Dittus-Boelter, fluid being cooled (n = 0.3)",
}


def friction_smooth(re: float) -> float:
    """Petukhov smooth-tube Darcy friction factor, used inside Gnielinski."""
    return (0.790 * math.log(re) - 1.64) ** -2


def nusselt(corr: str, re: float, pr: float) -> float:
    if re < 2300:
        return 3.66  # fully developed laminar, constant wall temperature
    if corr == "gnielinski":
        f = friction_smooth(re)
        return (f / 8) * (re - 1000) * pr / (1 + 12.7 * math.sqrt(f / 8) * (pr ** (2 / 3) - 1))
    return 0.023 * re ** 0.8 * pr ** (0.4 if corr == "db_heat" else 0.3)


def _film(v: Mapping) -> tuple[float, float, float, float]:
    re = v["rho"] * v["v"] * v["D"] / v["mu"]
    pr = v["cp"] * v["mu"] / v["k"]
    nu = nusselt(v.get("corr", "gnielinski"), re, pr)
    return nu * v["k"] / v["D"], re, pr, nu


def _film_solve(key: str, v: Mapping[str, float]) -> float:
    if key == "h":
        return _film(v)[0]
    names = {"v": "velocity", "D": "diameter", "rho": "density", "mu": "viscosity", "cp": "specific heat",
             "k": "conductivity"}
    roots = find_roots(lambda x: _film(v | {key: x})[0] / v["h"] - 1, 1e-10, 1e10, log=True)
    if not roots:
        raise CalcError(f"No {names[key]} gives this h with these inputs. Note laminar flow (Re < 2300) gives "
                        "h = 3.66·k/D whatever the velocity")
    return _turbulent(roots, lambda x: _film(v | {key: x})[1])


def _turbulent(roots: list[float], reynolds) -> float:
    """Of several answers (one laminar, one turbulent), the turbulent one."""
    turb = [x for x in roots if reynolds(x) >= 2300]
    return (turb or roots)[-1]


def _film_extras(v) -> dict[str, str]:
    h, re, pr, nu = _film(v)
    corr = v.get("corr", "gnielinski")
    out = {
        "Re": f"{re:,.0f} ({flow_regime(re)})",
        "Pr = cp·μ/k": f"{pr:.4g}",
        "Nu = h·D/k": f"{nu:.4g}",
        "h in other units": f"{_g(h)} W/(m²·K) · {_g(h / U_BTU)} Btu/(h·ft²·°F)",
        "Film resistance 1/h": f"{1 / h:.4g} m²·K/W",
    }
    warn = []
    if re < 2300:
        warn.append("Laminar: Nu = 3.66 is for fully developed flow with constant wall temperature (4.36 for "
                    "constant heat flux). Short tubes give more (Sieder-Tate entry correction). Raise velocity or "
                    "use fewer tubes per pass to get turbulent flow")
    elif corr == "gnielinski" and re < 3000:
        warn.append("Re 2300–3000: transitional, h uncertain (±30 % or more)")
    elif corr != "gnielinski" and re < 10000:
        warn.append("Dittus-Boelter needs Re ≥ 10,000; it over-predicts h below that. Use Gnielinski")
    if corr == "gnielinski" and not 0.5 <= pr <= 2000 and re >= 2300:
        warn.append("Pr outside Gnielinski's 0.5–2,000")
    if corr != "gnielinski" and not 0.6 <= pr <= 160 and re >= 2300:
        warn.append("Pr outside Dittus-Boelter's 0.6–160")
    if warn:
        out["Check"] = "; ".join(warn) + "."
    return out


FILM = ExplicitFormula(
    id="hx_film_tube",
    name="Tube-side film coefficient (Gnielinski / Dittus-Boelter)",
    category=CATEGORY,
    equation="h = Nu·k/D,   Gnielinski: Nu = (f/8)(Re − 1000)Pr / [1 + 12.7·√(f/8)·(Pr^⅔ − 1)]",
    description="Heat transfer coefficient for flow inside a tube, from the fluid's properties and velocity. "
                "Load ρ, μ, cp and k from a fluid in one go. Feeds h_i into the Overall U calculator.",
    variables=(
        Variable("h", "Film coefficient", "h", "W/(m**2*K)", "W/(m**2*K)", H_UNITS),
        V, D, RHO, MU,
        Variable("cp", "Specific heat", "cp", "J/(kg*K)", "kJ/(kg*K)", CP_UNITS, property="cp"),
        Variable("k", "Thermal conductivity of the fluid", "k", "W/(m*K)", "W/(m*K)",
                 ("W/(m*K)", "Btu/(hr*ft*delta_degF)"), property="conductivity"),
    ),
    solve_fn=_film_solve,
    extras=_film_extras,
    conditions=(Condition("corr", "Correlation", "", None, tuple(CORR), labels=CORR),),
    conditions_label="Correlation",
    notes=("Dittus-Boelter: Nu = 0.023·Re^0.8·Pr^n. Laminar flow (Re < 2300) uses Nu = 3.66 with either choice.",),
    definitions={
        "h": "Film (convective) heat transfer coefficient between the tube wall and the bulk fluid: q = h·(T_wall "
             "− T_bulk).",
        **FLUID_DEFS,
        "cp": "Specific heat at the bulk mean temperature.",
        "k": "Thermal conductivity of the fluid (not the tube) at the bulk mean temperature. Water ≈ 0.6 W/(m·K); "
             "gases 0.01–0.03.",
        "corr": "Gnielinski (1976) is accurate to about ±10 % over 3,000 < Re < 5×10⁶, 0.5 < Pr < 2,000. "
                "Dittus-Boelter (1930) is the classic, ±25 %, for Re > 10,000, 0.6 < Pr < 160.",
        "Re": REF_RE,
        "Pr": "Prandtl number Pr = cp·μ/k: momentum vs heat diffusivity. Gases ≈ 0.7, water 2–7, oils 100+.",
        "Nu": "Nusselt number Nu = h·D/k.",
        "f": "Darcy friction factor for smooth tubes in Gnielinski: f = (0.790·ln Re − 1.64)⁻² (Petukhov).",
    },
    assumptions=(
        "Fully developed flow in a smooth round tube (L/D > 10–60). Entrance regions give higher h; rough tubes "
        "a little higher.",
        "Properties at the bulk mean temperature. For viscous liquids with a large wall-to-bulk difference, apply "
        "the Sieder-Tate correction (μ_bulk/μ_wall)^0.14 by hand.",
        "Single-phase flow: not for condensing or boiling inside tubes.",
        "Laminar flow uses the fully developed constant-wall-temperature value Nu = 3.66 (conservative).",
        "Solving for v, D or a property: if both a laminar and a turbulent answer fit, the turbulent one is given.",
    ),
    references=(
        "Gnielinski, V., Int. Chem. Eng. 16 (1976) 359–368.",
        "Dittus & Boelter, Univ. Calif. Publ. Eng. 2 (1930) 443; see Winterton, Int. J. Heat Mass Transfer 41 "
        "(1998) 809 on its origin.",
        "Incropera et al., Fundamentals of Heat and Mass Transfer, 7th ed., Sec. 8.5.",
    ),
)


# --- 6. Darcy-Weisbach pressure drop -------------------------------------------------

def friction_factor(re: float, rel_rough: float) -> float:
    """Darcy friction factor: 64/Re laminar, Colebrook-White (iterated) for Re ≥ 2300."""
    if re < 2300:
        return 64 / re
    # Swamee-Jain start, then fixed-point on x = 1/sqrt(f)
    x = -2 * math.log10(rel_rough / 3.7 + 5.74 / re ** 0.9)
    for _ in range(100):
        nx = -2 * math.log10(rel_rough / 3.7 + 2.51 * x / re)
        if abs(nx - x) < 1e-13 * abs(x):
            x = nx
            break
        x = nx
    return 1 / (x * x)


def _dp(v: Mapping) -> tuple[float, float, float]:
    if v["eps"] < 0:
        raise CalcError("Roughness can't be negative")
    re = v["rho"] * v["v"] * v["D"] / v["mu"]
    f = friction_factor(re, v["eps"] / v["D"])
    return f * v["L"] / v["D"] * v["rho"] * v["v"] ** 2 / 2, re, f


def _dp_solve(key: str, v: Mapping[str, float]) -> float:
    if key == "dP":
        return _dp(v)[0]
    if key == "L":
        return v["dP"] / _dp(v | {"L": 1.0})[0]
    names = {"v": "velocity", "D": "diameter", "rho": "density", "mu": "viscosity", "eps": "roughness"}
    if key == "eps":
        smooth = _dp(v | {"eps": 0.0})[0]
        if v["dP"] < smooth * (1 - 1e-9):
            raise CalcError(f"Even a smooth pipe gives ΔP = {_g(smooth / 1000)} kPa here, more than the ΔP entered")
        if v["dP"] <= smooth * (1 + 1e-9):
            return 0.0
        return find_root(lambda x: _dp(v | {"eps": x})[0] / v["dP"] - 1, 1e-12, v["D"], log=True,
                         what=names[key], prefer="first")
    roots = find_roots(lambda x: _dp(v | {key: x})[0] / v["dP"] - 1, 1e-10, 1e10, log=True)
    if not roots:
        raise CalcError(f"No {names[key]} fits these inputs; check them")
    return _turbulent(roots, lambda x: _dp(v | {key: x})[1])


def _dp_extras(v) -> dict[str, str]:
    dp, re, f = _dp(v)
    vh = v["rho"] * v["v"] ** 2 / 2
    out = {
        "ΔP in other units": f"{_g(dp / 1000)} kPa · {_g(dp / PSI)} psi · {_g(dp / 1e5)} bar",
        "Head loss h_f = ΔP/(ρ·g)": f"{_g(dp / (v['rho'] * G))} m of fluid ({_g(dp / (v['rho'] * G) / 0.3048)} ft)",
        "Re": f"{re:,.0f} ({flow_regime(re)})",
        "Darcy friction factor f": f"{f:.5g} (Fanning f/4 = {f / 4:.4g}); relative roughness ε/D = "
                                   f"{v['eps'] / v['D']:.3g}",
        "Per 100 m (per 100 ft)": f"{_g(dp / v['L'] * 100 / 1000)} kPa/100 m ({_g(dp / v['L'] * 30.48 / PSI)} "
                                  "psi/100 ft)",
        "Velocity head ρv²/2": f"{_g(vh / 1000)} kPa; shell-and-tube return losses add 4·ρv²/2 = "
                               f"{_g(4 * vh / 1000)} kPa per tube pass (Kern)",
    }
    if 2300 <= re <= 4000:
        out["Check"] = "Transitional flow: f is uncertain; Colebrook used."
    return out


# Typical absolute roughness of clean pipe and tube walls (Moody 1944; Crane TP-410; Perry's).
ROUGHNESS_CHOICES = (
    ("Drawn tubing (exchanger tubes, Cu, SS, Ti)", 0.0015, "mm"),
    ("Commercial steel pipe, new", 0.045, "mm"),
    ("PVC, PE, FRP, glass", 0.0015, "mm"),
    ("Asphalted cast iron", 0.12, "mm"),
    ("Galvanised iron", 0.15, "mm"),
    ("Cast iron", 0.26, "mm"),
    ("Old, corroded steel (≈)", 0.5, "mm"),
    ("Concrete, smooth (≈)", 0.3, "mm"),
    ("Concrete, rough (≈)", 3.0, "mm"),
    ("Riveted steel (≈, 0.9–9 mm)", 3.0, "mm"),
)
ROUGHNESS = (
    Preset("drawn", "Drawn tubing (exchanger tubes, Cu, SS, Ti): ε = 0.0015 mm", {"eps": (0.0015, "mm")}),
    Preset("steel", "Commercial steel pipe, new: ε = 0.045 mm", {"eps": (0.045, "mm")}),
    Preset("plastic", "PVC, PE, FRP, glass: ε ≈ 0.0015 mm", {"eps": (0.0015, "mm")}),
    Preset("galv", "Galvanised iron: ε = 0.15 mm", {"eps": (0.15, "mm")}),
    Preset("castiron", "Cast iron: ε = 0.26 mm", {"eps": (0.26, "mm")}),
    Preset("rusty", "Old, corroded steel: ε ≈ 0.5 mm", {"eps": (0.5, "mm")}),
)

DARCY = ExplicitFormula(
    id="pressure_drop",
    name="Tube/pipe pressure drop (Darcy-Weisbach)",
    category=CATEGORY,
    equation="ΔP = f·(L/D)·ρv²/2,   1/√f = −2·log₁₀(ε/(3.7D) + 2.51/(Re·√f))",
    description="Frictional pressure drop for flow in a straight pipe or tube, with the friction factor from "
                "Colebrook (turbulent) or 64/Re (laminar). For exchanger tubes, L is the tube length × number "
                "of tube passes.",
    variables=(
        Variable("dP", "Frictional pressure drop", "ΔP", "Pa", "kPa", ("kPa", "Pa", "bar", "psi", "inH2O")),
        Variable("L", "Flow length", "L", "m", "m", ("m", "ft", "km")),
        V, D, RHO, MU,
        Variable("eps", "Wall roughness", "ε", "m", "mm", ("mm", "in", "m", "um"), positive=False,
                 choices=ROUGHNESS_CHOICES),
    ),
    solve_fn=_dp_solve,
    extras=_dp_extras,
    presets=ROUGHNESS,
    preset_label="Pipe material",
    preset_custom="Custom (enter ε)",
    notes=("Shell-and-tube tube side: total ΔP = this ΔP (L = tube length × passes) + 4·N_passes·ρv²/2 for the "
           "return bends and headers (shown under the result).",),
    definitions={
        "dP": "Pressure lost to wall friction over length L (straight pipe only; add fittings separately).",
        "L": "Flow length. Exchanger tubes: tube length × number of tube passes.",
        **FLUID_DEFS,
        "eps": "Absolute roughness of the wall (average height of its bumps). Drawn tubing 0.0015 mm; commercial "
               "steel 0.045 mm. Only matters in turbulent flow.",
        "Re": REF_RE,
        "f": "Darcy (Moody) friction factor. Laminar: 64/Re. Turbulent: Colebrook-White, solved iteratively "
             "(the Moody chart). The Fanning factor used in some texts is f/4.",
    },
    assumptions=(
        "Steady, fully developed, single-phase flow in a straight round pipe of constant diameter.",
        "Incompressible: for gases valid while ΔP < about 10 % of the inlet pressure; otherwise split the line "
        "or use average density.",
        "Newtonian fluid. Properties at the mean temperature.",
        "Fittings, valves, entrance/exit and exchanger header losses are not included (K·ρv²/2 each).",
        "Transitional flow (Re 2,300–4,000) is uncertain; Colebrook is used from Re 2,300.",
        "Solving for v, D, ρ or μ: if both a laminar and a turbulent answer fit, the turbulent one is given.",
    ),
    references=(
        "Colebrook, C. F., J. Inst. Civ. Eng. 11 (1939) 133–156; Moody, L. F., Trans. ASME 66 (1944) 671.",
        "Crane Co., Technical Paper 410, Flow of Fluids through Valves, Fittings and Pipe.",
        "Kern, Process Heat Transfer (1950), eq. 7.44 (tube-side return losses).",
        "Perry's Chemical Engineers' Handbook, 9th ed., Sec. 6 (roughness values, Table 6-1).",
    ),
)
