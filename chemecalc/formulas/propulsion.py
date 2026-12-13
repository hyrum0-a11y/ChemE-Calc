"""Propulsion: rocket thrust from exhaust velocity and nozzle pressure, and the
acceleration it gives a vehicle, in g (standard gravity g0 = 9.80665 m/s2).
"""

from __future__ import annotations

from typing import Mapping

from chemecalc.errors import CalcError
from chemecalc.model import ExplicitFormula, PowerLawFormula, Preset, Variable

G0 = 9.80665  # m/s2, standard gravity (exact, 3rd CGPM 1901)
P_SL = 101325.0  # Pa, standard sea-level atmosphere
LBF = 4.4482216152605  # N


def _fmt(x: float) -> str:
    return f"{x:.4g}" if abs(x) < 1e4 else f"{x:,.0f}"


def _force(F: float) -> str:
    kn = f"{_fmt(F / 1000)} kN" if abs(F) >= 1000 else f"{_fmt(F)} N"
    return f"{kn} · {_fmt(F / G0)} kgf · {_fmt(F / LBF)} lbf"


# --- Thrust: F = mdot*ve + (Pe - Pa)*Ae --------------------------------------------

def _thrust_solve(key: str, v: Mapping[str, float]) -> float:
    for k in ("Pe", "Pa"):
        if k in v and v[k] < 0:
            raise CalcError("Pressures are absolute and can't be below zero")
    if key == "F":
        return v["mdot"] * v["ve"] + (v["Pe"] - v["Pa"]) * v["Ae"]
    if key in ("mdot", "ve"):
        other = v["ve"] if key == "mdot" else v["mdot"]
        return (v["F"] - (v["Pe"] - v["Pa"]) * v["Ae"]) / other
    momentum = v["mdot"] * v["ve"]
    if key == "Ae":
        if v["Pe"] == v["Pa"]:
            raise CalcError("With Pₑ = Pₐ the pressure term is zero, so the exit area doesn't affect thrust")
        return (v["F"] - momentum) / (v["Pe"] - v["Pa"])
    if key == "Pe":
        x = v["Pa"] + (v["F"] - momentum) / v["Ae"]
    else:  # Pa
        x = v["Pe"] - (v["F"] - momentum) / v["Ae"]
    if x < 0:
        raise CalcError("No answer: the pressure would be below zero absolute; check the inputs")
    return x


def _thrust_extras(v) -> dict[str, str]:
    F, mdot, ve, Pe, Pa, Ae = (v[k] for k in ("F", "mdot", "ve", "Pe", "Pa", "Ae"))
    c = F / mdot
    p_term = (Pe - Pa) * Ae
    out = {
        "Thrust as sea-level weight": f"{_force(F)}: holds up {_fmt(F / G0 / 1000)} t at sea level" if F >= G0 * 1000
        else f"{_force(F)}: holds up {_fmt(F / G0 * 1000)} g at sea level",
        "Effective exhaust velocity c = F/ṁ": f"{_fmt(c)} m/s ({_fmt(c / 0.3048)} ft/s)",
        "Specific impulse Isp = c/g₀": f"{c / G0:.4g} s (from vₑ alone: {ve / G0:.4g} s)",
        "Pressure thrust (Pₑ − Pₐ)·Aₑ": f"{_fmt(p_term / 1000)} kN, {p_term / F * 100:.3g} % of thrust" if F else "",
        "Same engine at sea level / in vacuum": f"{_force(mdot * ve + (Pe - P_SL) * Ae)} / {_force(mdot * ve + Pe * Ae)}",
    }
    if Pa == 0 or Pe > Pa * 1.005:
        out["Nozzle"] = "Under-expanded (Pₑ > Pₐ): a longer nozzle would add thrust here"
    elif Pe < Pa * 0.995:
        out["Nozzle"] = "Over-expanded (Pₑ < Pₐ): a shorter nozzle would add thrust here"
        if Pe < 0.4 * Pa:
            out["Nozzle"] += (". Pₑ < 0.4·Pₐ: flow may separate from the nozzle wall (Summerfield criterion), "
                              "and real thrust differs from this equation")
    else:
        out["Nozzle"] = "Ideally expanded (Pₑ ≈ Pₐ): best thrust for this ṁ and chamber"
    return out


AMBIENT = (
    Preset("sl", "Sea level (Pₐ = 1 atm)", {"Pa": (101.325, "kPa")}),
    Preset("vac", "Vacuum / space (Pₐ = 0)", {"Pa": (0, "kPa")}),
)

PRESSURE_UNITS = ("kPa", "MPa", "bar", "psia", "atm", "Pa")

THRUST = ExplicitFormula(
    id="rocket_thrust",
    name="Rocket thrust",
    category="Propulsion",
    equation="F = ṁ·vₑ + (Pₑ − Pₐ)·Aₑ",
    description="Thrust of a rocket engine from its exhaust momentum plus the nozzle-exit pressure term. Also "
                "gives thrust in kgf and lbf (the weight it can hold up at sea level) and specific impulse.",
    variables=(
        Variable("F", "Thrust", "F", "N", "kN", ("kN", "MN", "N", "lbf", "kgf", "tf")),
        Variable("mdot", "Propellant mass flow", "ṁ", "kg/s", "kg/s", ("kg/s", "lb/s", "g/s", "mg/s")),
        Variable("ve", "Exhaust velocity at the nozzle exit", "vₑ", "m/s", "m/s", ("m/s", "km/s", "ft/s")),
        Variable("Pe", "Nozzle exit pressure (absolute)", "Pₑ", "Pa", "kPa", PRESSURE_UNITS, positive=False),
        Variable("Pa", "Ambient pressure (absolute)", "Pₐ", "Pa", "kPa", PRESSURE_UNITS, positive=False),
        Variable("Ae", "Nozzle exit area", "Aₑ", "m**2", "m**2", ("m**2", "cm**2", "ft**2", "in**2")),
    ),
    solve_fn=_thrust_solve,
    extras=_thrust_extras,
    presets=AMBIENT,
    preset_label="Ambient",
    preset_custom="Custom (enter Pₐ)",
    notes=("Engine data sheets give Isp, i.e. the effective exhaust velocity c = Isp·g₀, which already includes "
           "the pressure term. Use the Rocket acceleration calculator for those.",),
    definitions={
        "F": "Thrust: net force the engine exerts on the vehicle along its axis.",
        "mdot": "Total propellant mass flow through the nozzle (fuel + oxidiser).",
        "ve": "Actual mean gas velocity at the nozzle exit plane. Not the same as the effective exhaust velocity c "
              "(= Isp·g₀) on data sheets, which also includes the pressure term: c = vₑ + (Pₑ − Pₐ)·Aₑ/ṁ.",
        "Pe": "Static pressure of the exhaust at the nozzle exit plane, absolute. Set by chamber pressure and the "
              "nozzle's area ratio Aₑ/A*.",
        "Pa": "Surrounding pressure, absolute: 101.325 kPa at sea level, falling with altitude to 0 in space.",
        "Ae": "Area of the nozzle exit plane, π·Dₑ²/4.",
        "g0": "Standard gravity g₀ = 9.80665 m/s² (exact), used for kgf, lbf and Isp = c/g₀.",
    },
    assumptions=(
        "Steady flow, axial exhaust: vₑ is the mean axial velocity at the exit. A conical nozzle of half-angle α "
        "loses a factor λ = (1 + cos α)/2 (about 0.983 at 15°); a bell nozzle about 0.99. Fold that into vₑ.",
        "Exit conditions uniform over Aₑ. Pₑ and vₑ are set by the engine; Pₐ only changes the pressure term, so "
        "the same engine gives more thrust in vacuum than at sea level.",
        "Valid while the nozzle flows full. Strongly over-expanded nozzles (Pₑ below roughly 0.25–0.4·Pₐ) separate "
        "and the equation over-predicts the loss.",
        "Thrust in kgf or lbf is the mass whose weight at standard gravity equals F; it is a force unit, not mass.",
    ),
    references=(
        "Sutton & Biblarz, Rocket Propulsion Elements, 9th ed. (Wiley, 2017), ch. 2–3: thrust equation, "
        "effective exhaust velocity, nozzle expansion and separation.",
        "NASA Glenn Research Center, Beginner's Guide to Rockets: \"Rocket Thrust Equation\".",
    ),
)


# --- Acceleration: a = N*mdot*c / m -----------------------------------------------

def _engine(id_: str, name: str, thrust_n: float, isp_s: float) -> Preset:
    """A preset from published thrust and Isp at the same condition: c = Isp*g0, mdot = F/c."""
    mdot = thrust_n / (isp_s * G0)
    unit, scale = ("kg/s", 1) if mdot >= 0.1 else ("mg/s", 1e6)
    return Preset(id_, name, {"N": (1, "dimensionless"), "mdot": (float(f"{mdot * scale:.5g}"), unit),
                              "c": (isp_s, "s_Isp")})


# Published sea-level (SL) or vacuum thrust and Isp. Sources in REFERENCES below.
ENGINES = (
    Preset("falcon9", "Falcon 9 at liftoff: 9 × Merlin 1D, 549 t (LOX/RP-1, SL)",
           {"N": (9, "dimensionless"), "m": (549, "t"),
            "mdot": (float(f"{845e3 / (282 * G0):.5g}"), "kg/s"), "c": (282, "s_Isp")}),
    _engine("merlin_sl", "Merlin 1D, sea level (LOX/RP-1): 845 kN, 282 s", 845e3, 282),
    _engine("merlin_vac", "Merlin 1D, vacuum (LOX/RP-1): 914 kN, 311 s", 914e3, 311),
    _engine("f1_sl", "F-1, Saturn V, sea level (LOX/RP-1): 6,770 kN, 263 s", 6770e3, 263),
    _engine("rd180_sl", "RD-180, sea level (LOX/RP-1): 3,827 kN, 311.9 s", 3826.555e3, 311.9),
    _engine("raptor2_sl", "Raptor 2, sea level (LOX/CH₄): 2,256 kN, ≈327 s", 2256e3, 327),
    _engine("rs25_sl", "RS-25, sea level (LOX/LH₂): 1,860 kN, 366 s", 1860e3, 366),
    _engine("rs25_vac", "RS-25, vacuum (LOX/LH₂): 2,279 kN, 452.3 s", 2279e3, 452.3),
    _engine("rl10_vac", "RL10B-2, vacuum (LOX/LH₂): 110.1 kN, 465.5 s", 110.093e3, 465.5),
    _engine("aj10_vac", "AJ10-190 Shuttle OMS, vacuum (MMH/N₂O₄ hypergolic): 26.7 kN, 316 s", 26.689e3, 316),
    _engine("srb_sl", "Shuttle SRB, sea level (APCP solid): ≈12,000 kN, 242 s", 12000e3, 242),
    _engine("srb_vac", "Shuttle SRB, vacuum (APCP solid): 268 s, same ṁ as SL", 12000e3 * 268 / 242, 268),
    _engine("spt100", "SPT-100 Hall thruster (xenon): 80 mN, 1,600 s", 0.080, 1600),
    _engine("nstar", "NSTAR ion thruster, Deep Space 1 / Dawn (xenon): 92 mN, 3,100 s", 0.092, 3100),
)


def _accel_extras(v) -> dict[str, str]:
    a, m, N, mdot, c = (v[k] for k in ("a", "m", "N", "mdot", "c"))
    F = a * m
    twr = a / G0
    net = a - G0
    out = {
        "Total thrust": _force(F),
        "Thrust-to-weight ratio at sea level": f"{twr:.4g} " + (
            "(> 1: it can lift off vertically)" if twr > 1 else "(≤ 1: thrust can't lift its own weight at sea level)"),
        "Net vertical acceleration at liftoff (a − g₀)": (
            f"{net / G0:.4g} g ({_fmt(net)} m/s², {_fmt(net / 0.3048)} ft/s²) upward" if net > 0
            else "None: the vehicle stays on the pad"),
        "Specific impulse Isp = c/g₀": f"{c / G0:.4g} s (c = {_fmt(c)} m/s)",
        "Propellant used": f"{_fmt(N * mdot)} kg/s ({_fmt(N * mdot * 60 / 1000)} t/min)" if N * mdot >= 1
        else f"{N * mdot * 1e6:.4g} mg/s ({N * mdot * 86400:.4g} kg/day)",
    }
    return out


ACCEL = PowerLawFormula(
    id="rocket_accel",
    name="Rocket acceleration (in g)",
    category="Propulsion",
    equation="a = N·ṁ·c / m   (thrust F = N·ṁ·c, c = Isp·g₀)",
    description="Acceleration a rocket's thrust gives its mass, in g (1 g = 9.80665 m/s², sea-level gravity). "
                "Pick a real engine for its measured mass flow and exhaust velocity. Also gives thrust-to-weight "
                "and the net upward acceleration at liftoff.",
    variables=(
        Variable("a", "Thrust acceleration", "a", "m/s**2", "g_0", ("g_0", "m/s**2", "ft/s**2")),
        Variable("m", "Vehicle mass (current)", "m", "kg", "t", ("t", "kg", "lb", "g")),
        Variable("N", "Number of engines firing", "N", "dimensionless", "dimensionless", ("dimensionless",)),
        Variable("mdot", "Propellant mass flow per engine", "ṁ", "kg/s", "kg/s", ("kg/s", "lb/s", "g/s", "mg/s")),
        Variable("c", "Effective exhaust velocity (Isp·g₀)", "c", "m/s", "s_Isp", ("s_Isp", "m/s", "km/s", "ft/s")),
    ),
    # 1 = N * mdot * c / (a * m)
    exponents={"N": 1, "mdot": 1, "c": 1, "a": -1, "m": -1},
    extras=_accel_extras,
    presets=ENGINES,
    preset_label="Engine",
    preset_custom="Custom (enter ṁ and c)",
    notes=("Enter c in seconds of Isp (unit \"s (Isp)\") or as a velocity: c = Isp × 9.80665 m/s².",
           "a is what an accelerometer on board reads (the g-load the crew feels). At liftoff, the net upward "
           "acceleration is a − 1 g."),
    definitions={
        "a": "Thrust acceleration F/m: thrust divided by the vehicle's mass, in g (1 g = g₀ = 9.80665 m/s²). It "
             "equals the thrust-to-weight ratio at sea level and the g-load the crew feels. Gravity and drag are "
             "not subtracted; see the net acceleration line for vertical liftoff.",
        "m": "Vehicle mass right now: structure + payload + the propellant still on board. It falls as propellant "
             "burns, so a rises through the burn.",
        "N": "Number of identical engines firing at once (e.g. 9 Merlins on a Falcon 9 first stage).",
        "mdot": "Propellant (fuel + oxidiser) mass flow through one engine. The presets take ṁ = F/c from the "
                "published thrust and Isp.",
        "c": "Effective exhaust velocity c = F/ṁ = Isp·g₀, as measured for the engine. It includes the nozzle "
             "pressure term, so it is higher in vacuum than at sea level for the same engine. Typical: solids "
             "2.4–2.6 km/s, LOX/RP-1 2.6–3.4, LOX/CH₄ 3.2–3.7, LOX/LH₂ 3.6–4.6, hypergolics 3.1, Hall "
             "thrusters 15–20, gridded ion 20–40 km/s.",
        "g0": "Standard gravity g₀ = 9.80665 m/s² (exact): sea-level gravity used to express a in g and Isp in s.",
    },
    assumptions=(
        "Thrust F = N·ṁ·c: all engines identical and at the same throttle, thrust along the direction of travel.",
        "Instantaneous: a is for the mass entered. Propellant burns at N·ṁ, so a grows during the burn "
        "(velocity gained over a burn is the rocket equation Δv = c·ln(m₀/m_f)).",
        "Sea-level gravity g₀ for the g unit and for liftoff; ignores drag, which is zero at liftoff and grows with "
        "speed, and the small fall of gravity with altitude (about 3 % lower at 100 km).",
        "Engine presets use published nominal values at one condition (sea level or vacuum). Sea-level presets are "
        "for liftoff; vacuum presets for upper stages and spacecraft. Throttle, altitude and engine version change "
        "them, and Raptor 2's sea-level Isp is approximate.",
        "Falcon 9 preset: 549 t liftoff mass (Full Thrust), 9 Merlin 1D at the sea-level figures.",
    ),
    references=(
        "Sutton & Biblarz, Rocket Propulsion Elements, 9th ed. (Wiley, 2017), ch. 2–4.",
        "Engine data: Wikipedia, \"Comparison of orbital rocket engines\" and the pages for SpaceX Merlin, RS-25, "
        "SpaceX Raptor, Space Shuttle Solid Rocket Booster, Falcon 9 Full Thrust, SPT-100 and NSTAR (retrieved "
        "Dec 2026). RS-25 and RL10 also on L3Harris (Aerojet Rocketdyne) spec sheets.",
        "g₀ = 9.80665 m/s²: 3rd CGPM (1901); ISO 80000-3.",
    ),
)
