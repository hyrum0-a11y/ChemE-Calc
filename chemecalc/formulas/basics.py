"""Everyday basics: conduction through a wall, heat loss from an insulated pipe, energy and
material costs, and pH ↔ [H⁺]/[OH⁻].
"""

from __future__ import annotations

import math
from typing import Mapping

from chemecalc.errors import CalcError
from chemecalc.formulas.common import (DT_UNITS, H_UNITS, K_UNITS, L_UNITS, MDOT_UNITS, POWER_UNITS, T_UNITS, FT,
                                       g, power, temp)
from chemecalc.model import Condition, ExplicitFormula, PowerLawFormula, Variable
from chemecalc.numeric import find_roots

BTU_HR = 0.29307107017222  # W

# --- Conduction through a flat wall --------------------------------------------------

INSULATION_K = (("Polyurethane / PIR foam", 0.025, "W/(m*K)"), ("Fibreglass", 0.038, "W/(m*K)"),
                ("Mineral (rock) wool", 0.040, "W/(m*K)"), ("Cellular glass", 0.050, "W/(m*K)"),
                ("Calcium silicate", 0.060, "W/(m*K)"), ("Firebrick (insulating)", 0.25, "W/(m*K)"),
                ("Concrete", 1.4, "W/(m*K)"), ("Glass", 1.0, "W/(m*K)"), ("Carbon steel", 50, "W/(m*K)"),
                ("Stainless steel", 16, "W/(m*K)"), ("Titanium", 22, "W/(m*K)"), ("Nickel", 70, "W/(m*K)"))
A_UNITS = ("m**2", "ft**2", "cm**2")

WALL = PowerLawFormula(
    id="wall_conduction",
    name="Heat loss through a wall (conduction)",
    category="Heat transfer",
    equation="Q = k·A·ΔT / L",
    description="Steady heat flow through a flat layer (wall, tank side, insulation board) from the temperature "
                "difference across it, or the thickness for a heat loss.",
    variables=(
        Variable("Q", "Heat flow", "Q", "W", "kW", POWER_UNITS[:3] + ("Btu/hr",)),
        Variable("k", "Thermal conductivity", "k", "W/(m*K)", "W/(m*K)", K_UNITS, choices=INSULATION_K),
        Variable("A", "Area", "A", "m**2", "m**2", A_UNITS),
        Variable("dT", "Temperature difference across the layer", "ΔT", "K", "delta_degC", DT_UNITS),
        Variable("L", "Thickness", "L", "m", "mm", L_UNITS),
    ),
    exponents={"k": 1, "A": 1, "dT": 1, "L": -1, "Q": -1},
    extras=lambda v: {"Heat flux Q/A": f"{g(v['Q'] / v['A'])} W/m² · {g(v['Q'] / v['A'] / BTU_HR * FT ** 2)} Btu/(h·ft²)",
                      "Thermal resistance L/k (R-value)": f"{g(v['L'] / v['k'])} m²·K/W · "
                                                          f"R-{g(v['L'] / v['k'] * 5.678263)} (h·ft²·°F/Btu)",
                      "Heat flow": power(v["Q"])},
    definitions={
        "Q": "Rate of heat conducted through the layer.",
        "k": "Thermal conductivity of the material at its mean temperature (\"Typical values\" lists common ones).",
        "A": "Area normal to the heat flow.",
        "dT": "Temperature difference between the two faces of the layer.",
        "L": "Thickness of the layer in the direction of heat flow.",
    },
    assumptions=(
        "Steady one-dimensional conduction through a flat, uniform layer with constant k.",
        "Face temperatures known. If you know the air or fluid temperatures instead, the surface films add "
        "resistance 1/h on each side: R_total = 1/h₁ + L/k + 1/h₂ (see U from resistances).",
        "For a pipe or other curved wall thicker than about a tenth of its radius, use Pipe insulation heat loss.",
    ),
    references=("Incropera et al., Fundamentals of Heat and Mass Transfer, 7th ed., ch. 3.",),
)

# --- Insulated pipe heat loss --------------------------------------------------------


def _pipe_r(v: Mapping[str, float], t: float | None = None) -> tuple[float, float]:
    """(insulation resistance, surface film resistance) per the whole length, K/W."""
    r1 = v["Do"] / 2
    r2 = r1 + (v["t"] if t is None else t)
    return math.log(r2 / r1) / (2 * math.pi * v["k"] * v["L"]), 1 / (v["h"] * 2 * math.pi * r2 * v["L"])


def _pipe_solve(key: str, v: Mapping[str, float]) -> float:
    if key == "Q":
        if v["Ti"] <= v["Ta"]:
            raise CalcError("Pipe temperature must be above ambient for a heat loss (for a cold pipe, swap them)")
        return (v["Ti"] - v["Ta"]) / sum(_pipe_r(v))
    if key in ("Ti", "Ta"):
        dt = v["Q"] * sum(_pipe_r(v))
        return v["Ta"] + dt if key == "Ti" else v["Ti"] - dt
    dt = v["Ti"] - v["Ta"]
    if dt <= 0:
        raise CalcError("Pipe temperature must be above ambient for a heat loss (for a cold pipe, swap them)")
    r1 = v["Do"] / 2
    if key == "L":
        return v["Q"] * sum(_pipe_r(v | {"L": 1.0})) / dt  # Q = dT·L / R'  (R' = resistance of 1 m)
    if key == "t":
        roots = find_roots(lambda t: v["Q"] * sum(_pipe_r(v, t)) / dt - 1, 1e-5, 10.0, log=True)
        if not roots:
            raise CalcError("No insulation thickness gives that heat loss; check the inputs")
        return roots[-1]  # thicker solution: past the critical radius more insulation lowers the loss
    r2 = r1 + v["t"]
    total = dt / v["Q"]
    if key == "k":
        rest = total - 1 / (v["h"] * 2 * math.pi * r2 * v["L"])
        if rest <= 0:
            raise CalcError("The outside film alone gives less heat loss than that: no insulation k fits")
        return math.log(r2 / r1) / (2 * math.pi * v["L"] * rest)
    rest = total - math.log(r2 / r1) / (2 * math.pi * v["k"] * v["L"])  # h
    if rest <= 0:
        raise CalcError("The insulation alone gives less heat loss than that: no surface coefficient fits")
    return 1 / (2 * math.pi * r2 * v["L"] * rest)


def _pipe_extras(v: Mapping[str, float]) -> dict[str, str]:
    r_ins, r_film = _pipe_r(v)
    ts = v["Ta"] + v["Q"] * r_film
    bare = (v["Ti"] - v["Ta"]) * v["h"] * math.pi * v["Do"] * v["L"]
    rc = v["k"] / v["h"]
    out = {
        "Heat loss per length": f"{g(v['Q'] / v['L'])} W/m · {g(v['Q'] / v['L'] / BTU_HR * FT)} Btu/(h·ft)",
        "Insulation surface temperature": temp(ts) + (" (hot to touch: above 60 °C)" if ts > 333.15 else ""),
        "Bare pipe loss (same h), saving": f"{power(bare)}; insulation saves {g((1 - v['Q'] / bare) * 100)} %",
        "Heat loss per year (8,760 h)": f"{g(v['Q'] * 8.76)} kWh · {g(v['Q'] * 8760 * 3600 / 1.055056e9)} MMBtu",
    }
    if v["Do"] / 2 + v["t"] < rc:
        out["Note"] = (f"Outer radius is below the critical radius k/h = {g(rc * 1000)} mm: here adding insulation "
                       "increases the heat loss")
    return out


PIPE = ExplicitFormula(
    id="pipe_insulation",
    name="Heat loss from an insulated pipe",
    category="Heat transfer",
    equation="Q = (T_i − T_a) / [ln(r₂/r₁)/(2π·k·L) + 1/(h·2π·r₂·L)]",
    description="Heat lost from a hot pipe through its insulation and the outside air film, the insulation "
                "surface temperature, or the insulation thickness for a target loss.",
    variables=(
        Variable("Q", "Heat loss", "Q", "W", "W", POWER_UNITS[:3] + ("Btu/hr",)),
        Variable("Ti", "Pipe (fluid) temperature", "Tᵢ", "K", "degC", T_UNITS),
        Variable("Ta", "Ambient air temperature", "Tₐ", "K", "degC", T_UNITS),
        Variable("Do", "Pipe outside diameter", "D₀", "m", "mm", L_UNITS),
        Variable("t", "Insulation thickness", "t", "m", "mm", L_UNITS),
        Variable("k", "Insulation thermal conductivity", "k", "W/(m*K)", "W/(m*K)", K_UNITS,
                 choices=INSULATION_K[:5]),
        Variable("h", "Outside surface coefficient (convection + radiation)", "h", "W/(m**2*K)", "W/(m**2*K)",
                 H_UNITS, default=(10.0, "W/(m**2*K)"),
                 choices=(("Still air, indoors", 10, "W/(m**2*K)"), ("Outdoors, light wind", 20, "W/(m**2*K)"),
                          ("Outdoors, strong wind", 35, "W/(m**2*K)"))),
        Variable("L", "Pipe length", "L", "m", "m", ("m", "ft")),
    ),
    solve_fn=_pipe_solve,
    solvable=("Q", "Ti", "Ta", "t", "k", "h", "L"),
    extras=_pipe_extras,
    notes=("Nominal pipe OD: 1\" = 33.4 mm, 2\" = 60.3 mm, 3\" = 88.9 mm, 4\" = 114.3 mm, 6\" = 168.3 mm, "
           "8\" = 219.1 mm.",),
    definitions={
        "Q": "Heat lost from the length L of pipe.",
        "Ti": "Temperature of the pipe wall, taken as the fluid temperature (the inside film and steel wall are "
              "small resistances next to the insulation).",
        "Ta": "Temperature of the surrounding air.",
        "Do": "Outside diameter of the bare pipe (r₁ = D₀/2).",
        "t": "Insulation thickness (r₂ = r₁ + t).",
        "k": "Thermal conductivity of the insulation at its mean temperature (rises with temperature, e.g. mineral "
             "wool about 0.035 at 25 °C and 0.06 at 200 °C).",
        "h": "Combined convection and radiation coefficient at the outer surface: about 10 W/(m²·K) indoors in still "
             "air, higher outdoors in wind.",
        "L": "Length of pipe.",
    },
    assumptions=(
        "Steady radial conduction, constant k; pipe wall at the fluid temperature.",
        "Jacketing (aluminium, steel) has a lower emissivity than bare insulation, so h is a little lower.",
        "No heat tracing, supports or flanges (fittings add the equivalent of about 0.5–1.5 m of pipe each).",
    ),
    references=("ASTM C680, Heat Loss and Surface Temperatures of Insulated Pipe.",
                "Incropera et al., Fundamentals of Heat and Mass Transfer, 7th ed., §3.3.",),
)

# --- Costs ---------------------------------------------------------------------------

HOURS = Condition("hours", "Operating hours per year", "", "hr", ("hr",), default=(8760.0, "hr"))
HOURS_DEF = "Hours a year the equipment runs, for the yearly cost: 8,760 = all year; 8,000 is common for a plant."
RATE_UNITS = ("USD/hr", "USD/day")


def _cost_extras(v: Mapping[str, float]) -> dict[str, str]:
    c = v["C"]  # USD/s
    hours = v.get("hours", 8760.0) * 3600  # s per year
    return {"Cost": f"${g(c * 3600)}/h · ${g(c * 86400)}/day · ${g(c * hours / 12)}/month · ${g(c * hours)}/year"}


ENERGY_COST = PowerLawFormula(
    id="energy_cost",
    name="Energy cost",
    category="Costs",
    equation="Cost = P × price",
    description="Running cost of a motor, heater or steam load from its power and the energy price, per hour, day, "
                "month and year. Solve for the price that gives a cost, or the power.",
    variables=(
        Variable("C", "Cost rate", "C", "USD/s", "USD/hr", RATE_UNITS),
        Variable("P", "Power or energy use", "P", "W", "kW", POWER_UNITS + ("GJ/hr",)),
        Variable("price", "Energy price", "price", "USD/J", "USD/kWh",
                 ("USD/kWh", "cent/kWh", "USD/MWh", "USD/MMBtu", "USD/GJ", "USD/therm")),
    ),
    exponents={"C": 1, "P": -1, "price": -1},
    extras=lambda v: _cost_extras(v) | {"Energy per year": f"{g(v['P'] * v.get('hours', 8760.0) * 3600 / 3.6e9)} MWh · "
                                                         f"{g(v['P'] * v.get('hours', 8760.0) * 3600 / 1.055056e9)} MMBtu"},
    conditions=(HOURS,),
    conditions_label="Running time",
    notes=("Electric motor input power ≈ shaft power ÷ motor efficiency (about 0.9–0.96).",
           "Steam: 1,000 lb/h of saturated steam condensing gives about 1 MMBtu/h (2,256 kJ/kg at 1 atm)."),
    definitions={
        "C": "Money spent per unit time while running.",
        "P": "Power drawn (electric) or heat supplied (fuel, steam). Use input power, not output.",
        "price": "Price per unit of energy: electricity $/kWh; natural gas $/MMBtu or $/therm (1 therm = 0.1 MMBtu); "
                 "$/GJ.",
        "hours": HOURS_DEF,
    },
    assumptions=("Constant load while running; demand charges and taxes not included.",),
)

MATERIAL_COST = PowerLawFormula(
    id="material_cost",
    name="Material or steam cost",
    category="Costs",
    equation="Cost = ṁ × price",
    description="Cost of a stream of raw material, product, steam or cooling water from its mass flow and unit "
                "price, per hour, day, month and year.",
    variables=(
        Variable("C", "Cost rate", "C", "USD/s", "USD/hr", RATE_UNITS),
        Variable("mdot", "Mass flow", "ṁ", "kg/s", "kg/h", MDOT_UNITS),
        Variable("price", "Unit price", "price", "USD/kg", "USD/t",
                 ("USD/t", "USD/short_ton", "USD/kg", "USD/lb", "USD/klb", "cent/lb")),
    ),
    exponents={"C": 1, "mdot": -1, "price": -1},
    extras=lambda v: _cost_extras(v) | {"Amount per year": f"{g(v['mdot'] * v.get('hours', 8760.0) * 3600 / 1000)} t · "
                                                           f"{g(v['mdot'] * v.get('hours', 8760.0) * 3600 / 907.18474)} short tons"},
    conditions=(HOURS,),
    conditions_label="Running time",
    notes=("Steam is often priced per 1,000 lb (klb). Water: 1 m³ ≈ 1 t.",),
    definitions={
        "C": "Money spent (or earned) per unit time.",
        "mdot": "Mass flow of the material.",
        "price": "Price per unit mass: $/t (metric tonne), $/short ton (2,000 lb), $/lb, $/klb (1,000 lb).",
        "hours": HOURS_DEF,
    },
    assumptions=("Constant flow while running.",),
)

# --- pH --------------------------------------------------------------------------------


def pkw(T: float) -> float:
    """pKw of water at T (K), Harned & Owen fit (0–60 °C): 14.00 at 25 °C."""
    return 4470.99 / T - 6.0875 + 0.01706 * T


def _ph_solve(key: str, v: Mapping[str, float]) -> float:
    ion = v.get("ion", "H")
    T = v.get("T", 298.15)
    if key == "pH":
        c = v["c"] / 1000  # mol/m3 -> mol/L
        return -math.log10(c) if ion == "H" else pkw(T) + math.log10(c)
    p = -v["pH"] if ion == "H" else v["pH"] - pkw(T)
    return 10 ** p * 1000  # mol/L -> mol/m3


def _ph_extras(v: Mapping[str, float]) -> dict[str, str]:
    T = v.get("T", 298.15)
    k = pkw(T)
    ph = v["pH"]
    h, oh = 10 ** -ph, 10 ** (ph - k)
    out = {
        "[H⁺]": f"{h:.4g} mol/L",
        "[OH⁻]": f"{oh:.4g} mol/L",
        "pOH = pKw − pH": g(k - ph),
        "pKw at this temperature (neutral pH = pKw/2)": f"{k:.3f} (neutral pH {k / 2:.2f})",
        "Same as a strong acid / base of": (f"{g(h * 36.461)} g/L HCl ({g(h * 36.461 / 10)} wt %, dilute)" if ph < k / 2
                                            else f"{g(oh * 39.997)} g/L NaOH ({g(oh * 39.997 / 10)} wt %, dilute)"),
    }
    if not 273.15 <= T <= 333.15:
        out["Note"] = "pKw fit is for 0–60 °C; outside that it's an extrapolation"
    if h > 0.1 or oh > 0.1:
        out["Activity"] = "Above about 0.1 mol/L, activity differs from concentration: real pH can differ by 0.1–1"
    return out


PH = ExplicitFormula(
    id="ph",
    name="pH ↔ [H⁺] / [OH⁻]",
    category="Solutions & mixing",
    equation="pH = −log₁₀[H⁺],   pH + pOH = pKw",
    description="pH from the hydrogen or hydroxide ion concentration (e.g. a dilute strong acid or caustic), or "
                "the concentration for a pH, with pKw at the temperature.",
    variables=(
        Variable("pH", "pH", "pH", "dimensionless", "dimensionless", ("dimensionless",), positive=False),
        Variable("c", "Ion concentration", "c", "mol/m**3", "mol/L", ("mol/L", "mmol/L", "mol/m**3")),
    ),
    solve_fn=_ph_solve,
    extras=_ph_extras,
    conditions=(
        Condition("ion", "Concentration is of", "", None, ("H", "OH"), default=(0, "H"),
                  labels={"H": "H⁺ (acid: = strong acid molarity)", "OH": "OH⁻ (base: = NaOH or KOH molarity)"}),
        Condition("T", "Temperature", "T", "K", ("degC", "degF", "K"), default=(25.0, "degC")),
    ),
    conditions_label="Ion and temperature",
    definitions={
        "pH": "−log₁₀ of the hydrogen-ion concentration in mol/L (strictly, of its activity).",
        "c": "Concentration of H⁺ or OH⁻ (pick which below). A fully dissociated strong acid such as HCl gives "
             "[H⁺] = its molarity (H₂SO₄ about twice); NaOH or KOH gives [OH⁻] = its molarity.",
        "ion": "Which ion the concentration is of.",
        "T": "Water temperature: sets pKw (14.00 at 25 °C, 13.02 at 60 °C), so neutral pH is 7 only at 25 °C.",
    },
    assumptions=(
        "Ideal solution: activity = concentration. Fine below about 0.01–0.1 mol/L; strong acids and caustic above "
        "that read differently on a pH meter.",
        "Ignores water's own ions, so not for very dilute solutions near pH 7 (below about 10⁻⁶ mol/L).",
        "Weak acids and bases (acetic acid, ammonia, carbonate) are only partly dissociated: [H⁺] is less than their "
        "molarity.",
    ),
    references=("Harned & Owen, The Physical Chemistry of Electrolytic Solutions, 3rd ed. (pKw fit).",
                "Harris, Quantitative Chemical Analysis, ch. 6.",),
)
