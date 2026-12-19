"""Pumps, valves and liquid flow: pump power, pressure ↔ head, NPSH available, control valve
Cv, orifice flow and the Bernoulli (mechanical energy) balance.
"""

from __future__ import annotations

import math
from typing import Mapping

from chemecalc.errors import CalcError
from chemecalc.formulas.common import (DP_UNITS, GAUGE_NOTE, HEAD_UNITS, L_UNITS, P_ATM, P_ATM_DEF, P_UNITS,
                                       POWER_UNITS, PSI, Q_UNITS, RHO_UNITS, G, GAL, g, head, power, pressure)
from chemecalc.model import Condition, ExplicitFormula, PowerLawFormula, Variable

CATEGORY = "Fluid flow"
ATM_LABEL = "Atmospheric pressure (for gauge units)"

RHO = Variable("rho", "Liquid density", "ρ", "kg/m**3", "kg/m**3", RHO_UNITS, property="density")
RHO_DEF = "Density of the liquid at the flowing temperature (water ≈ 998 kg/m³ at 20 °C; 50 % NaOH ≈ 1,520)."
Q = Variable("Q", "Volume flow", "Q", "m**3/s", "m**3/h", Q_UNITS)


def _flow(q: float) -> str:
    return f"{g(q * 3600)} m³/h · {g(q / GAL * 60)} US gpm · {g(q * 1000)} L/s"


# --- Pump power ----------------------------------------------------------------------

PUMP_POWER = PowerLawFormula(
    id="pump_power",
    name="Pump power",
    category=CATEGORY,
    equation="P = ρ·g·Q·H / η",
    description="Shaft power a pump needs to deliver a flow against a total head. Solve for H to get the head "
                "a pump of given power can make, or for Q.",
    variables=(
        Variable("P", "Shaft power", "P", "W", "kW", POWER_UNITS[:4]),
        RHO,
        Q,
        Variable("H", "Total head", "H", "m", "m", HEAD_UNITS),
        Variable("eta", "Pump efficiency", "η", "dimensionless", "percent", ("percent", "dimensionless"),
                 default=(70.0, "percent"),
                 choices=(("Small centrifugal (< 5 kW)", 50, "percent"), ("Mid-size centrifugal", 70, "percent"),
                          ("Large centrifugal (> 100 kW)", 80, "percent"), ("Positive displacement", 85, "percent"))),
    ),
    # g = P eta / (rho Q H)
    exponents={"P": 1, "eta": 1, "rho": -1, "Q": -1, "H": -1},
    constant="standard_gravity",
    extras=lambda v: {
        "Shaft power": power(v["P"]),
        "Hydraulic power ρ·g·Q·H": power(v["P"] * v["eta"]),
        "Pressure rise Δp = ρ·g·H": pressure(v["rho"] * G * v["H"]),
        "Flow": _flow(v["Q"]) + f" · {g(v['Q'] * v['rho'] * 3600)} kg/h",
    },
    notes=("Total head H = discharge head − suction head (static lift + friction + pressure difference ÷ ρg).",
           "Motors are usually sized 10–25 % above the shaft power at the duty point."),
    definitions={
        "P": "Power into the pump shaft (brake power). Hydraulic power ÷ efficiency.",
        "rho": RHO_DEF,
        "Q": "Volume flow through the pump.",
        "H": "Total dynamic head the pump adds, as a height of the pumped liquid: Δp/(ρ·g) plus elevation and "
             "velocity-head changes and friction. Use the Pressure ↔ head calculator to convert a Δp.",
        "eta": "Pump efficiency (hydraulic power ÷ shaft power), from the pump curve at the duty point.",
        "g": "Standard gravity g = 9.80665 m/s².",
    },
    assumptions=(
        "Incompressible liquid; efficiency from the pump curve at this flow.",
        "Viscous liquids (above about 20 cP) reduce head and efficiency; correct with the HI viscosity method.",
        "Shaft power excludes motor and drive losses (motor efficiency about 90–96 %).",
    ),
    references=("Hydraulic Institute, Pump Standards (ANSI/HI 1.3).",
                "Perry's Chemical Engineers' Handbook, 9th ed., Sec. 10 (Pumps).",),
)

# --- Pressure <-> head ---------------------------------------------------------------

HEAD = PowerLawFormula(
    id="pressure_head",
    name="Pressure ↔ head (Δp = ρ·g·h)",
    category=CATEGORY,
    equation="Δp = ρ·g·h",
    description="Converts a pressure difference to a height of liquid and back: hydrostatic pressure at the bottom "
                "of a tank, a level from a pressure gauge, or pump head from a pressure rise.",
    variables=(
        Variable("dp", "Pressure difference", "Δp", "Pa", "kPa", DP_UNITS),
        RHO,
        Variable("h", "Liquid height (head)", "h", "m", "m", HEAD_UNITS),
    ),
    exponents={"dp": 1, "rho": -1, "h": -1},
    constant="standard_gravity",
    extras=lambda v: {
        "Pressure": pressure(v["dp"]),
        "Head": head(v["h"]),
        "Specific gravity (vs water at 4 °C)": g(v["rho"] / 999.972),
        "1 psi of this liquid is": head(PSI / (v["rho"] * G)),
    },
    definitions={
        "dp": "Pressure difference between two points a height h apart in a still liquid (or the pressure a pump "
              "adds). Gauge pressure at the bottom of an open tank.",
        "rho": RHO_DEF,
        "h": "Vertical height of liquid (head).",
        "g": "Standard gravity g = 9.80665 m/s².",
    },
    assumptions=(
        "Liquid at rest (hydrostatics) or, for pump head, Δp measured at the same elevation and velocity.",
        "Constant density over the height (incompressible).",
    ),
    references=("Perry's Chemical Engineers' Handbook, 9th ed., Sec. 6.",),
)

# --- NPSH available ------------------------------------------------------------------


def _npsh_solve(key: str, v: Mapping[str, float]) -> float:
    rg = None if key == "rho" else v["rho"] * G
    if key == "NPSHa":
        return (v["Ps"] - v["Pv"]) / rg + v["z"] - v["hf"]
    if key == "Ps":
        return v["Pv"] + rg * (v["NPSHa"] - v["z"] + v["hf"])
    if key == "Pv":
        return v["Ps"] - rg * (v["NPSHa"] - v["z"] + v["hf"])
    if key == "z":
        return v["NPSHa"] - (v["Ps"] - v["Pv"]) / rg + v["hf"]
    if key == "hf":
        return (v["Ps"] - v["Pv"]) / rg + v["z"] - v["NPSHa"]
    h = v["NPSHa"] - v["z"] + v["hf"]  # rho
    if h == 0 or (v["Ps"] - v["Pv"]) / h <= 0:
        raise CalcError("No density fits: the pressure head (Pₛ − Pᵥ) and NPSHa − z + h_f must have the same sign")
    return (v["Ps"] - v["Pv"]) / (G * h)


def _npsh_extras(v: Mapping[str, float]) -> dict[str, str]:
    rg = v["rho"] * G
    out = {
        "NPSH available": head(v["NPSHa"]),
        "Pressure head (Pₛ − Pᵥ)/ρg": head((v["Ps"] - v["Pv"]) / rg),
    }
    if "NPSHr" in v:
        margin = v["NPSHa"] - v["NPSHr"]
        ok = margin >= 1.0 and v["NPSHa"] >= 1.1 * v["NPSHr"]
        out["Margin NPSHa − NPSHr"] = (f"{head(margin)}, ratio {g(v['NPSHa'] / v['NPSHr'])}: "
                                       + ("OK (≥ 1 m and ≥ 1.1×)" if ok else "too small: risk of cavitation"))
    return out


NPSH = ExplicitFormula(
    id="npsh",
    name="NPSH available",
    category=CATEGORY,
    equation="NPSHa = (Pₛ − Pᵥ)/(ρ·g) + z − h_f",
    description="Net positive suction head available at a pump suction, to compare with the pump's NPSH required "
                "and avoid cavitation.",
    variables=(
        Variable("NPSHa", "NPSH available", "NPSHa", "m", "m", HEAD_UNITS, positive=False),
        Variable("Ps", "Pressure on the liquid surface in the suction vessel", "Pₛ", "Pa", "kPa", P_UNITS),
        Variable("Pv", "Vapour pressure of the liquid at pumping temperature", "Pᵥ", "Pa", "kPa", P_UNITS[:7],
                 property="p_sat"),
        Variable("z", "Liquid level above the pump suction (− if below)", "z", "m", "m", HEAD_UNITS, positive=False),
        Variable("hf", "Friction loss in the suction line", "h_f", "m", "m", HEAD_UNITS, positive=False),
        RHO,
    ),
    solve_fn=_npsh_solve,
    extras=_npsh_extras,
    conditions=(Condition("NPSHr", "NPSH required by the pump (from its curve)", "NPSHr", "m", HEAD_UNITS), P_ATM),
    conditions_label="Pump NPSH required (optional) and atmosphere",
    notes=(GAUGE_NOTE, "Open tank: Pₛ = atmospheric. Boiling liquid in a vessel (e.g. a condenser hotwell): Pₛ = Pᵥ."),
    definitions={
        "NPSHa": "Net positive suction head available: how far the suction pressure is above the liquid's vapour "
                 "pressure, as a head of liquid, at the pump suction flange.",
        "Ps": "Absolute pressure on the free liquid surface of the suction vessel (atmospheric for an open tank).",
        "Pv": "Vapour pressure of the liquid at the pumping temperature (\"Look up\" gives it for pure fluids).",
        "z": "Height of the liquid surface above the pump's suction centreline: + for flooded suction, − for a "
             "suction lift.",
        "hf": "Friction and fitting losses in the suction pipe at the design flow, as head.",
        "rho": RHO_DEF,
        "NPSHr": "Optional. NPSH the pump needs at this flow (from the vendor curve; 3 % head-drop basis).",
        "g": "Standard gravity g = 9.80665 m/s².",
        "P_atm": P_ATM_DEF,
    },
    assumptions=(
        "Velocity head at the suction vessel surface is negligible (large vessel).",
        "Steady flow at the design rate; hf grows about with flow².",
        "Margin: keep NPSHa above NPSHr by at least 1 m (3 ft) or 10–35 %, more for hot water and hydrocarbons "
        "near their boiling point (HI 9.6.1).",
    ),
    references=("ANSI/HI 9.6.1 Rotodynamic Pumps: Guideline for NPSH Margin.",
                "Perry's Chemical Engineers' Handbook, 9th ed., Sec. 10.",),
)

# --- Control valve Cv (liquid) -------------------------------------------------------

WATER_60F = 999.0  # kg/m3, reference density for specific gravity in the Cv definition
KV_PER_CV = 1 / 1.156  # Kv (m3/h at 1 bar) per Cv (US gpm at 1 psi)

CV = PowerLawFormula(
    id="valve_cv",
    name="Control valve, liquid (Cv)",
    category=CATEGORY,
    equation="Q = Cv · √(Δp / SG)   (Q in US gpm, Δp in psi)",
    description="Liquid flow through a valve from its flow coefficient Cv and pressure drop, or the Cv a valve "
                "needs for a flow. Kv (metric) is shown too.",
    variables=(
        Variable("Cv", "Valve flow coefficient", "Cv", "dimensionless", "dimensionless", ("dimensionless",)),
        Q,
        Variable("dp", "Pressure drop across the valve", "Δp", "Pa", "psi", DP_UNITS[:5]),
        RHO,
    ),
    # Q^2 rho / (Cv^2 dp) = (1 gpm)^2 * rho_water / (1 psi)
    exponents={"Q": 2, "rho": 1, "Cv": -2, "dp": -1},
    constant=f"(gallon/minute)**2 * {WATER_60F} * kilogram / meter**3 / psi",
    extras=lambda v: {"Kv (m³/h at Δp = 1 bar, SG = 1)": g(v["Cv"] * KV_PER_CV),
                      "Specific gravity SG": g(v["rho"] / WATER_60F),
                      "Flow": _flow(v["Q"]) + f" · {g(v['Q'] * v['rho'] * 3600)} kg/h"},
    notes=("Size so the valve runs about 20–80 % open at the design flow.",),
    definitions={
        "Cv": "Flow coefficient: US gallons per minute of 60 °F water that pass with a 1 psi pressure drop. "
              "Kv = Cv/1.156 (m³/h of water at 1 bar).",
        "Q": "Volume flow of liquid through the valve.",
        "dp": "Pressure drop across the valve, inlet minus outlet.",
        "rho": RHO_DEF + " SG = ρ/ρ_water(60 °F); enter g/cm³ to type SG directly.",
    },
    assumptions=(
        "Turbulent, non-choked liquid flow: Δp below the choked limit F_L²·(P₁ − F_F·Pᵥ) (IEC 60534-2-1). Flashing or "
        "cavitating service needs the full sizing method.",
        "Valve the same size as the pipe (no reducer correction F_P) and liquid viscosity near water's.",
    ),
    references=("ANSI/ISA-75.01.01 (IEC 60534-2-1), Flow Equations for Sizing Control Valves.",),
)

# --- Orifice flow --------------------------------------------------------------------


def _orifice_solve(key: str, v: Mapping[str, float]) -> float:
    D = v.get("D_pipe")

    def beta_term(d: float) -> float:
        if D is None:
            return 1.0
        if d >= D:
            raise CalcError("Orifice diameter must be smaller than the pipe diameter")
        return math.sqrt(1 - (d / D) ** 4)

    if key == "Q":
        return v["Cd"] * math.pi / 4 * v["d"] ** 2 * math.sqrt(2 * v["dp"] / v["rho"]) / beta_term(v["d"])
    if key == "d":
        k = v["Q"] / (v["Cd"] * math.pi / 4 * math.sqrt(2 * v["dp"] / v["rho"]))  # d^2 / sqrt(1 - (d/D)^4)
        return math.sqrt(k) if D is None else (k ** 2 / (1 + k ** 2 / D ** 4)) ** 0.25
    u = v["Q"] * beta_term(v["d"]) / (math.pi / 4 * v["d"] ** 2)  # = Cd sqrt(2 dp / rho)
    if key == "Cd":
        return u / math.sqrt(2 * v["dp"] / v["rho"])
    if key == "dp":
        return v["rho"] / 2 * (u / v["Cd"]) ** 2
    return 2 * v["dp"] / (u / v["Cd"]) ** 2  # rho


def _orifice_extras(v: Mapping[str, float]) -> dict[str, str]:
    out = {"Flow": _flow(v["Q"]) + f" · {g(v['Q'] * v['rho'] * 3600)} kg/h",
           "Velocity in the orifice Q/A": f"{g(v['Q'] / (math.pi / 4 * v['d'] ** 2))} m/s"}
    if "D_pipe" in v:
        out["β = d/D"] = g(v["d"] / v["D_pipe"])
    return out


ORIFICE = ExplicitFormula(
    id="orifice",
    name="Orifice or nozzle flow (liquid)",
    category=CATEGORY,
    equation="Q = Cd · (π/4)·d² · √(2·Δp/ρ) / √(1 − β⁴)",
    description="Liquid flow through an orifice plate, nozzle or hole from the pressure drop across it, or the hole "
                "size for a flow (e.g. a restriction orifice or a leak).",
    variables=(
        Q,
        Variable("Cd", "Discharge coefficient", "Cd", "dimensionless", "dimensionless", ("dimensionless",),
                 default=(0.61, "dimensionless"),
                 choices=(("Sharp-edged orifice", 0.61, "dimensionless"), ("Short tube", 0.82, "dimensionless"),
                          ("Flow nozzle", 0.97, "dimensionless"), ("Venturi", 0.98, "dimensionless"))),
        Variable("d", "Orifice (hole) diameter", "d", "m", "mm", L_UNITS),
        Variable("dp", "Pressure drop across the orifice", "Δp", "Pa", "kPa", DP_UNITS),
        RHO,
    ),
    solve_fn=_orifice_solve,
    extras=_orifice_extras,
    conditions=(Condition("D_pipe", "Pipe inside diameter (leave blank for a hole in a tank)", "D", "m", L_UNITS),),
    conditions_label="Pipe (for the approach-velocity factor)",
    definitions={
        "Q": "Volume flow of liquid through the orifice.",
        "Cd": "Discharge coefficient: real flow ÷ ideal flow. About 0.61 for a sharp-edged orifice at high Reynolds "
              "number (0.60–0.62 for β up to about 0.7).",
        "d": "Diameter of the orifice bore or hole.",
        "dp": "Pressure drop between the upstream and downstream taps (flange or corner taps for an orifice "
              "plate), not the permanent pressure loss.",
        "rho": RHO_DEF,
        "D_pipe": "Optional. Inside diameter of the pipe the orifice sits in, for the approach-velocity factor "
                  "1/√(1 − β⁴), β = d/D. Leave blank for a hole in a large tank (β ≈ 0).",
    },
    assumptions=(
        "Incompressible liquid, turbulent flow (Re > about 10⁴ for a constant Cd), no cavitation or flashing.",
        "Cd is the overall coefficient (contraction and friction). For metering accuracy use ISO 5167, where Cd "
        "depends on β, Re and tap location.",
    ),
    references=("ISO 5167-2: Orifice plates.", "Perry's Chemical Engineers' Handbook, 9th ed., Sec. 10 (Flow "
                                                "measurement).",),
)

# --- Bernoulli -----------------------------------------------------------------------


def _bernoulli_solve(key: str, v: Mapping[str, float]) -> float:
    def h(name: str) -> float:  # every head term but `name`'s, so that sum = 0 balances
        terms = {"P": ((v.get("P1", 0) - v.get("P2", 0)) / (v["rho"] * G)) if "rho" in v else 0,
                 "v": (v.get("v1", 0) ** 2 - v.get("v2", 0) ** 2) / (2 * G),
                 "z": v.get("z1", 0) - v.get("z2", 0), "pump": v.get("hp", 0), "loss": -v.get("hL", 0)}
        return sum(x for k, x in terms.items() if k != name)

    # Balance: (P1 - P2)/(rho g) + (v1^2 - v2^2)/(2g) + (z1 - z2) + hp - hL = 0
    if key in ("P1", "P2"):
        rest = h("P") * v["rho"] * G
        x = v["P2"] - rest if key == "P1" else v["P1"] + rest
        if x <= 0:
            raise CalcError("No answer: the pressure would be below zero absolute; check the inputs")
        return x
    if key in ("v1", "v2"):
        # v1^2 - v2^2 = -2g * (every other head term)
        sq = v["v2"] ** 2 - 2 * G * h("v") if key == "v1" else v["v1"] ** 2 + 2 * G * h("v")
        if sq < 0:
            raise CalcError("No answer: the energy available can't give that velocity; check the inputs")
        return math.sqrt(sq)
    if key in ("z1", "z2"):
        return v["z2"] - h("z") if key == "z1" else v["z1"] + h("z")
    if key == "hp":
        return -h("pump")
    if key == "hL":
        return h("loss")
    rest = (v["v1"] ** 2 - v["v2"] ** 2) / (2 * G) + v["z1"] - v["z2"] + v["hp"] - v["hL"]  # rho
    if rest == 0 or (v["P2"] - v["P1"]) / rest <= 0:
        raise CalcError("No density fits these inputs: the pressure change and the other head terms don't balance")
    return (v["P2"] - v["P1"]) / (G * rest)


def _bernoulli_extras(v: Mapping[str, float]) -> dict[str, str]:
    rg = v["rho"] * G
    return {
        "Total head at 1, P/ρg + v²/2g + z": head(v["P1"] / rg + v["v1"] ** 2 / (2 * G) + v["z1"]),
        "Total head at 2": head(v["P2"] / rg + v["v2"] ** 2 / (2 * G) + v["z2"]),
        "Pressure change P₂ − P₁": pressure(v["P2"] - v["P1"]),
        "Pump power to the liquid (per m³/h)": f"{g(rg * v['hp'] / 3600 / 1000)} kW",
    }


VEL_UNITS = ("m/s", "ft/s", "cm/s")
BERNOULLI = ExplicitFormula(
    id="bernoulli",
    name="Bernoulli / energy balance",
    category=CATEGORY,
    equation="P₁/ρg + v₁²/2g + z₁ + h_p = P₂/ρg + v₂²/2g + z₂ + h_L",
    description="Mechanical energy balance on a liquid between two points: pressure, velocity and elevation heads, "
                "plus pump head added and friction losses. Solve for any one term.",
    variables=(
        Variable("P1", "Pressure at point 1", "P₁", "Pa", "kPa", P_UNITS),
        Variable("v1", "Velocity at point 1", "v₁", "m/s", "m/s", VEL_UNITS, positive=False),
        Variable("z1", "Elevation of point 1", "z₁", "m", "m", HEAD_UNITS, positive=False),
        Variable("P2", "Pressure at point 2", "P₂", "Pa", "kPa", P_UNITS),
        Variable("v2", "Velocity at point 2", "v₂", "m/s", "m/s", VEL_UNITS, positive=False),
        Variable("z2", "Elevation of point 2", "z₂", "m", "m", HEAD_UNITS, positive=False),
        Variable("hp", "Pump head added between 1 and 2", "h_p", "m", "m", HEAD_UNITS, positive=False,
                 default=(0.0, "m")),
        Variable("hL", "Friction loss between 1 and 2", "h_L", "m", "m", HEAD_UNITS, positive=False,
                 default=(0.0, "m")),
        RHO,
    ),
    solve_fn=_bernoulli_solve,
    extras=_bernoulli_extras,
    conditions=(P_ATM,),
    conditions_label=ATM_LABEL,
    notes=(GAUGE_NOTE + " Use the same basis at both points.",
           "Velocity at a large tank's surface ≈ 0. Friction loss h_L: Pressure drop calculator (Darcy)."),
    definitions={
        "P1": "Static pressure at point 1.",
        "v1": "Mean velocity at point 1 (0 at the surface of a large tank).",
        "z1": "Height of point 1 above any reference level (the same one for z₂).",
        "P2": "Static pressure at point 2.",
        "v2": "Mean velocity at point 2 (e.g. the jet leaving a nozzle).",
        "z2": "Height of point 2 above the same reference.",
        "hp": "Head added by a pump between the points (0 if none). Pump power = ρ·g·Q·h_p / η.",
        "hL": "Head lost to friction and fittings between the points (0 for the ideal Bernoulli equation).",
        "rho": RHO_DEF,
        "g": "Standard gravity g = 9.80665 m/s².",
        "P_atm": P_ATM_DEF,
    },
    assumptions=(
        "Steady, incompressible flow along a streamline (or between two cross-sections with mean velocities; for "
        "laminar pipe flow the kinetic term is 2·v²/2g, turbulent ≈ 1·v²/2g).",
        "No heat added; all friction lumped into h_L.",
    ),
    references=("Perry's Chemical Engineers' Handbook, 9th ed., Sec. 6 (mechanical energy balance).",),
)
