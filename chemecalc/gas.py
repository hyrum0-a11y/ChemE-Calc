"""Gas volumes at standard and actual conditions: real-gas Z (CoolProp) and water saturation.

Used by the electrolysis calculators to turn a molar amount or rate of a product gas
into volumes. Standard volumes are dry and use the real gas's own Z at that state.
Actual volumes use the operating temperature and absolute pressure, optionally with
water vapour added (gas saturated over water or over depleted brine).
"""

from __future__ import annotations

from dataclasses import dataclass

from chemecalc.errors import CalcError

R = 8.314462618  # J/(mol K)
M_H2O = 0.018015  # kg/mol

# Standard reference states. Both are named on every result so there's no doubt which applies.
NORMAL = (273.15, 101325.0)  # 0 degC, 1 atm: "normal" m3 (Nm3)
SCF = (288.705556, 101325.0)  # 60 degF, 14.696 psia: US standard cubic feet (SCF)

FT3 = 0.3048 ** 3

# Water activity of the liquid the gas leaves. Depleted anolyte (~200 g/L NaCl, about 3.7 mol/kg)
# has a_w = exp(-2 m M_w phi) with osmotic coefficient phi ~ 1.09 (Robinson & Stokes) -> 0.865.
WATER_ACTIVITY = {"water": 1.0, "brine": 0.865}

COOLPROP_NAME = {"Cl₂": "Chlorine", "H₂": "Hydrogen", "O₂": "Oxygen"}


def _coolprop(fn):
    from chemecalc import properties  # lazy: properties imports the solver, and CoolProp is heavy

    with properties._LOCK:
        return fn(properties._cp())


def z_factor(gas: str, T: float, P: float) -> float:
    """Compressibility Z of a pure gas at T (K) and P (Pa) from CoolProp's reference EOS."""
    name = COOLPROP_NAME[gas]

    def calc(CP):
        try:
            phase = CP.PhaseSI("T", T, "P", P, name)
            z = CP.PropsSI("Z", "T", T, "P", P, name)
        except ValueError as e:
            raise CalcError(f"{gas}: no property data at {T:.2f} K, {P:.0f} Pa ({e})") from None
        if phase not in ("gas", "supercritical_gas", "supercritical"):
            raise CalcError(f"{gas} is {phase.replace('_', ' ')} at {T - 273.15:.4g} °C and "
                            f"{P / 1000:.4g} kPa abs, not a gas: no gas volume")
        return z

    return _coolprop(calc)


def water_vapour_pressure(T: float) -> float:
    """Vapour pressure of pure water at T (K), IAPWS-95 via CoolProp."""
    if not 273.16 <= T < 647.096:
        raise CalcError("Wet gas needs an operating temperature between 0.01 °C and 374 °C")
    return _coolprop(lambda CP: CP.PropsSI("P", "T", T, "Q", 0, "Water"))


@dataclass
class Actual:
    volume: float  # m3 (or m3/s) of the gas as it flows, water vapour included if wet
    z: float  # Z of the dry gas at its partial pressure
    water_mol: float  # mol (or mol/s) of water vapour carried
    y_water: float  # mole fraction of water in the wet gas


def standard_volume(gas: str, n: float, state: tuple[float, float]) -> tuple[float, float]:
    """Dry volume of n mol at a standard state, real gas. Returns (volume m3, Z)."""
    T, P = state
    z = z_factor(gas, T, P)
    return n * z * R * T / P, z


def actual_volume(gas: str, n: float, T: float, P: float, wet: str = "dry") -> Actual:
    """Volume of n mol of dry gas at T (K) and absolute P (Pa), plus water vapour if `wet`.

    Wet gas (Dalton): water partial pressure p_w = a_w * Psat(T); the product gas fills the
    volume at P - p_w, so V = n Z(T, P - p_w) R T / (P - p_w).
    """
    p_w = 0.0
    if wet != "dry":
        p_w = WATER_ACTIVITY[wet] * water_vapour_pressure(T)
        if p_w >= P:
            raise CalcError(f"Water would boil at {T - 273.15:.4g} °C and {P / 1000:.4g} kPa abs "
                            f"(vapour pressure {p_w / 1000:.4g} kPa): raise the pressure or lower the temperature")
    p_gas = P - p_w
    z = z_factor(gas, T, p_gas)
    return Actual(volume=n * z * R * T / p_gas, z=z, water_mol=n * p_w / p_gas, y_water=p_w / P)
