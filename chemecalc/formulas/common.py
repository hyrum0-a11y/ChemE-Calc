"""Unit lists, conditions and number formatting shared by the everyday calculators."""

from __future__ import annotations

from chemecalc.model import Condition

G = 9.80665  # m/s2, standard gravity
R = 8.314462618  # J/(mol K)
P_STD = 101325.0  # Pa
PSI = 6894.757293168361  # Pa
FT = 0.3048  # m
GAL = 0.003785411784  # m3, US gallon
LB = 0.45359237  # kg

P_UNITS = ("kPa", "bar", "psia", "atm", "MPa", "Pa", "mmHg", "psig", "barg", "kPag")  # gauge ones add P_atm
DP_UNITS = ("kPa", "psi", "bar", "Pa", "mbar", "inH2O", "mmHg", "MPa")
T_UNITS = ("degC", "degF", "K", "degR")
DT_UNITS = ("delta_degC", "delta_degF", "K")
V_UNITS = ("m**3", "L", "gal", "ft**3", "oil_barrel", "mL", "imperial_gallon")
Q_UNITS = ("m**3/h", "gal/min", "L/s", "L/min", "m**3/s", "ft**3/min", "oil_barrel/day")
MDOT_UNITS = ("kg/h", "kg/s", "t/h", "lb/h", "lb/s", "t/day", "short_ton/day")
MASS_UNITS = ("kg", "t", "lb", "g", "short_ton")
L_UNITS = ("m", "mm", "cm", "in", "ft")
HEAD_UNITS = ("m", "ft", "in", "mm")
RHO_UNITS = ("kg/m**3", "g/cm**3", "lbm/ft**3", "lbm/gal")
POWER_UNITS = ("kW", "hp", "W", "MW", "Btu/hr", "MMBtu/hr")
FRACTION_UNITS = ("percent", "dimensionless", "ppm")
M_UNITS = ("g/mol", "kg/kmol", "lb/lb_mol", "kg/mol")
K_UNITS = ("W/(m*K)", "Btu/(hr*ft*delta_degF)", "Btu*in/(hr*ft**2*delta_degF)")
H_UNITS = ("W/(m**2*K)", "Btu/(hr*ft**2*delta_degF)")
CP_UNITS = ("kJ/(kg*K)", "J/(kg*K)", "Btu/(lb*delta_degF)", "kcal/(kg*K)")

P_ATM = Condition("P_atm", "Local atmospheric pressure (used for gauge)", "Pₐₜₘ", "Pa",
                  ("psia", "kPa", "bar", "mmHg"), default=(14.696, "psia"))
P_ATM_DEF = ("Local atmospheric (barometric) pressure, added to gauge readings (psig, kPag, barg). 14.696 psia "
             "(101.325 kPa) at sea level; about 12.2 psia at 1,500 m (5,000 ft).")
GAUGE_NOTE = "Pressures may be gauge (psig, kPag, barg) or absolute: gauge readings get Pₐₜₘ added."


def g(x: float) -> str:
    """4 significant figures, thousands separators for big numbers."""
    return f"{x:.4g}" if abs(x) < 1000 else f"{x:,.0f}"


def temp(t: float) -> str:
    return f"{g(t - 273.15)} °C · {g((t - 273.15) * 1.8 + 32)} °F · {g(t)} K"


def pressure(p: float) -> str:
    return f"{g(p / 1000)} kPa · {g(p / PSI)} psi · {g(p / 1e5)} bar"


def power(w: float) -> str:
    return f"{g(w / 1000)} kW · {g(w / 745.69987158227)} hp · {g(w / 0.29307107017222)} Btu/h"


def volume(v: float) -> str:
    return f"{g(v)} m³ · {g(v * 1000)} L · {g(v / GAL)} US gal · {g(v / 0.158987294928)} bbl (42 gal)"


def head(h: float) -> str:
    return f"{g(h)} m ({g(h / FT)} ft)"
