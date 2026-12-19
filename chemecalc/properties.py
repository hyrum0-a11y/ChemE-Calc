"""Thermophysical properties of pure fluids (and air) via CoolProp.

Water uses the IAPWS-95 reference equation of state with the IAPWS viscosity and
conductivity models, so it covers liquid water, steam and supercritical states.
Other fluids use CoolProp's reference-quality equations of state. A property a
fluid has no model for (e.g. viscosity of acetone) comes back as None.

States can be given three ways:
  - "tp":    temperature and pressure (single phase)
  - "sat_t": saturated liquid or vapour at a temperature
  - "sat_p": saturated liquid or vapour at a pressure
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from functools import lru_cache
from typing import Mapping

import pint

from chemecalc.solver import CalcError
from chemecalc.units import Q_, ureg

# Shown first in the picker, with friendlier names. Every other CoolProp fluid follows.
COMMON: dict[str, str] = {
    "Water": "Water / steam",
    "Air": "Air (dry)",
    "Nitrogen": "Nitrogen",
    "Oxygen": "Oxygen",
    "CarbonDioxide": "Carbon dioxide",
    "Ammonia": "Ammonia",
    "Hydrogen": "Hydrogen",
    "Helium": "Helium",
    "Argon": "Argon",
    "Methane": "Methane",
    "Ethane": "Ethane",
    "n-Propane": "Propane",
    "n-Butane": "n-Butane",
    "Ethylene": "Ethylene",
    "Propylene": "Propylene",
    "n-Hexane": "n-Hexane",
    "n-Heptane": "n-Heptane",
    "n-Octane": "n-Octane",
    "Methanol": "Methanol",
    "Ethanol": "Ethanol",
    "Acetone": "Acetone",
    "Benzene": "Benzene",
    "Toluene": "Toluene",
    "CarbonMonoxide": "Carbon monoxide",
    "SulfurDioxide": "Sulfur dioxide",
    "HydrogenSulfide": "Hydrogen sulfide",
    "R134a": "R-134a",
}


@dataclass(frozen=True)
class Prop:
    key: str
    name: str
    symbol: str
    si_unit: str
    units: tuple[str, ...]  # suggested display units, first = default


T_UNITS = ("degC", "K", "degF", "degR")
P_UNITS = ("kPa", "Pa", "MPa", "bar", "atm", "psi")

PROPERTIES: tuple[Prop, ...] = (
    # The state itself (useful for saturated states, and to send T, P to calculators)
    Prop("temperature", "Temperature", "T", "K", T_UNITS),
    Prop("pressure", "Pressure (absolute)", "P", "Pa", P_UNITS),
    Prop("density", "Density", "ρ", "kg/m**3", ("kg/m**3", "g/cm**3", "lbm/ft**3")),
    Prop("viscosity", "Dynamic viscosity", "μ", "Pa*s", ("mPa*s", "Pa*s", "cP", "lbm/(ft*s)")),
    Prop("kinematic_viscosity", "Kinematic viscosity", "ν", "m**2/s", ("cSt", "m**2/s", "ft**2/s")),
    Prop("conductivity", "Thermal conductivity", "k", "W/(m*K)", ("W/(m*K)", "Btu/(hr*ft*degR)")),
    Prop("cp", "Heat capacity (const. P)", "Cp", "J/(kg*K)", ("kJ/(kg*K)", "J/(kg*K)", "Btu/(lbm*degR)")),
    Prop("cv", "Heat capacity (const. V)", "Cv", "J/(kg*K)", ("kJ/(kg*K)", "J/(kg*K)", "Btu/(lbm*degR)")),
    Prop("prandtl", "Prandtl number", "Pr", "dimensionless", ("dimensionless",)),
    Prop("enthalpy", "Specific enthalpy", "h", "J/kg", ("kJ/kg", "J/kg", "Btu/lbm")),
    Prop("entropy", "Specific entropy", "s", "J/(kg*K)", ("kJ/(kg*K)", "J/(kg*K)", "Btu/(lbm*degR)")),
    Prop("speed_of_sound", "Speed of sound", "c", "m/s", ("m/s", "ft/s")),
    Prop("surface_tension", "Surface tension (saturated)", "σ", "N/m", ("mN/m", "N/m", "dyn/cm")),
    Prop("z", "Compressibility factor", "Z", "dimensionless", ("dimensionless",)),
    Prop("molar_mass", "Molar mass", "M", "kg/mol", ("g/mol", "kg/mol")),
    Prop("t_sat", "Saturation temperature at P", "Tsat", "K", ("degC", "K", "degF")),
    Prop("p_sat", "Vapour pressure at T", "Psat", "Pa", ("kPa", "Pa", "bar", "atm", "psi")),
    Prop("t_crit", "Critical temperature", "Tc", "K", ("degC", "K", "degF")),
    Prop("p_crit", "Critical pressure", "Pc", "Pa", ("MPa", "bar", "atm", "psi")),
)
PROPS = {p.key: p for p in PROPERTIES}

# "Definitions & assumptions" tab of the Properties view
DEFINITIONS: dict[str, str] = {
    "temperature": "State temperature (entered, or the saturation temperature for a saturated state).",
    "pressure": "State pressure, absolute (entered, or the vapour pressure for a saturated state).",
    "density": "Mass per unit volume.",
    "viscosity": "Dynamic (absolute) viscosity: shear stress / shear rate.",
    "kinematic_viscosity": "ν = μ / ρ. 1 cSt = 1 mm²/s.",
    "conductivity": "Thermal conductivity: heat flux per temperature gradient.",
    "cp": "Specific heat capacity at constant pressure, ∂h/∂T at constant P.",
    "cv": "Specific heat capacity at constant volume, ∂u/∂T at constant V.",
    "prandtl": "Pr = Cp·μ / k: momentum vs thermal diffusivity.",
    "enthalpy": "Specific enthalpy relative to the model's reference state. Only differences are meaningful, and "
                "only within the same fluid.",
    "entropy": "Specific entropy relative to the model's reference state. Only differences are meaningful.",
    "speed_of_sound": "Thermodynamic speed of sound.",
    "surface_tension": "Liquid–vapour surface tension. Only defined for saturated states.",
    "z": "Compressibility factor Z = P / (ρ_molar·R·T). Z = 1 for an ideal gas, so Z shows how far the ideal gas "
         "law is off.",
    "molar_mass": "Mass per mole of the fluid.",
    "t_sat": "Boiling (saturation) temperature at the state pressure. Blank above the critical pressure.",
    "p_sat": "Vapour (saturation) pressure at the state temperature. Blank above the critical temperature.",
    "t_crit": "Critical temperature: above it there is no distinct liquid and vapour.",
    "p_crit": "Critical pressure.",
}

ASSUMPTIONS: tuple[str, ...] = (
    "Pure fluids only, from CoolProp's Helmholtz-energy equations of state (HEOS). Water uses IAPWS-95 with the "
    "IAPWS viscosity and conductivity formulations.",
    "Pure fluids here; solutions in water (caustic, brine, acids, salts) use the separate models listed under "
    "\"Solutions in water\". Gas mixtures (wet or chlorine-laden gases) are not covered. Air is treated as a "
    "pseudo-pure fluid (dry air).",
    "Liquid, vapour and supercritical states only. Solids (such as ice) are rejected.",
    "\"Temperature + pressure\" gives a single-phase state. Exactly on the saturation line, choose a saturated "
    "state instead to pick liquid or vapour.",
    "Values outside a model's valid range are extrapolated, and the page warns you. Transport properties "
    "(viscosity, conductivity) are usually less accurate than density or heat capacity.",
    "\"—\" means CoolProp has no model for that property of that fluid (e.g. acetone viscosity).",
    "Pressures are absolute.",
)

REFERENCES: tuple[str, ...] = (
    "Bell, Wronski, Quoilin & Lemort, \"Pure and Pseudo-pure Fluid Thermophysical Property Evaluation and the "
    "Open-Source Thermophysical Property Library CoolProp\", Ind. Eng. Chem. Res. 53 (2014) 2498–2508.",
    "Wagner & Pruß, IAPWS-95 formulation for water, J. Phys. Chem. Ref. Data 31 (2002) 387.",
)

# CoolProp output keys for properties that are a straight lookup at the state
_COOLPROP_KEYS = {
    "density": "Dmass", "viscosity": "V", "conductivity": "L", "cp": "Cpmass", "cv": "Cvmass",
    "prandtl": "Prandtl", "enthalpy": "Hmass", "entropy": "Smass", "speed_of_sound": "A", "z": "Z",
}

_PHASES = {0: "liquid", 1: "supercritical", 2: "supercritical gas", 3: "supercritical liquid",
           5: "gas", 6: "two-phase", 8: "unknown"}


_LOCK = threading.Lock()  # CoolProp's high-level API keeps shared caches; serialise calls


def _cp():
    import CoolProp.CoolProp as CP  # imported lazily: it loads every fluid (~65 MB)

    return CP


@lru_cache(maxsize=1)
def substances() -> list[dict]:
    names = sorted(_cp().get_global_param_string("FluidsList").split(","), key=str.lower)
    names = [n for n in names if n not in COMMON]
    common = [n for n in COMMON if n in set(_cp().get_global_param_string("FluidsList").split(","))]
    return [{"id": n, "name": COMMON[n], "common": True} for n in common] + \
           [{"id": n, "name": n, "common": False} for n in names]


def _si(value: float, unit: str, dimension: str, label: str) -> float:
    try:
        q = Q_(float(value), unit)
    except (pint.errors.UndefinedUnitError, pint.errors.DefinitionSyntaxError, AttributeError, TypeError,
            ValueError) as e:
        raise CalcError(f"{label}: unknown unit '{unit}'") from e
    if q.dimensionality != ureg(dimension).dimensionality:
        raise CalcError(f"{label}: '{unit}' is not a unit of {dimension}")
    m = q.to(dimension).magnitude
    if m <= 0:
        raise CalcError(f"{label} must be greater than zero (absolute)")
    return m


def lookup(*args, **kwargs) -> dict:
    """Properties of `substance` at a state. See ``_lookup`` for arguments."""
    with _LOCK:
        return _lookup(*args, **kwargs)


def _lookup(
    substance: str,
    mode: str = "tp",
    T: tuple[float, str] | None = None,
    P: tuple[float, str] | None = None,
    phase: str = "liquid",
    units: Mapping[str, str] | None = None,
) -> dict:
    """Properties of `substance` at a state. `units` picks display units per property key."""
    if substance not in {s["id"] for s in substances()}:
        raise CalcError(f"Unknown substance '{substance}'")
    if mode not in {"tp", "sat_t", "sat_p"}:
        raise CalcError("mode must be 'tp', 'sat_t' or 'sat_p'")
    if mode != "tp" and phase not in {"liquid", "vapor"}:
        raise CalcError("phase must be 'liquid' or 'vapor'")
    need_t, need_p = mode in {"tp", "sat_t"}, mode in {"tp", "sat_p"}
    if need_t and T is None:
        raise CalcError("Missing input: Temperature")
    if need_p and P is None:
        raise CalcError("Missing input: Pressure")

    CP = _cp()
    state = CP.AbstractState("HEOS", substance)
    try:
        t_si = _si(*T, "K", "Temperature") if need_t else None
        p_si = _si(*P, "Pa", "Pressure") if need_p else None
        q = 0.0 if phase == "liquid" else 1.0
        if mode == "tp":
            state.update(CP.PT_INPUTS, p_si, t_si)
        elif mode == "sat_t":
            state.update(CP.QT_INPUTS, q, t_si)
        else:
            state.update(CP.PQ_INPUTS, p_si, q)
    except CalcError:
        raise
    except ValueError as e:
        raise CalcError(_explain(str(e), substance)) from None

    T_out, P_out = state.T(), state.p()
    si: dict[str, float | None] = {"temperature": T_out, "pressure": P_out}
    for key, cp_key in _COOLPROP_KEYS.items():
        si[key] = _try(lambda k=cp_key: state.keyed_output(CP.get_parameter_index(k)))
    si["kinematic_viscosity"] = si["viscosity"] / si["density"] if si["viscosity"] and si["density"] else None
    si["molar_mass"] = _try(state.molar_mass)
    si["surface_tension"] = _try(state.surface_tension) if mode != "tp" else None
    si["t_crit"] = _try(state.T_critical)
    si["p_crit"] = _try(state.p_critical)
    si["t_sat"] = _try(lambda: CP.PropsSI("T", "P", P_out, "Q", 0, substance)) if P_out < (si["p_crit"] or 0) else None
    si["p_sat"] = _try(lambda: CP.PropsSI("P", "T", T_out, "Q", 0, substance)) if T_out < (si["t_crit"] or 0) else None

    if mode == "tp":
        phase_name = _PHASES.get(state.phase(), "unknown")
    else:
        phase_name = "saturated liquid" if phase == "liquid" else "saturated vapor"

    warnings = []
    t_max, p_max = _try(state.Tmax), _try(state.pmax)
    if t_max and T_out > t_max * 1.0001:
        warnings.append(f"Above the model's maximum temperature ({t_max:.0f} K): values are extrapolated.")
    if p_max and P_out > p_max * 1.0001:
        warnings.append(f"Above the model's maximum pressure ({p_max / 1e6:.0f} MPa): values are extrapolated.")

    units = dict(units or {})
    out = {}
    for p in PROPERTIES:
        out[p.key] = _present(p, si.get(p.key), units.get(p.key))
    return {
        "substance": substance,
        "mode": mode,
        "phase": phase_name,
        "T": {"value": T_out, "unit": "K"},
        "P": {"value": P_out, "unit": "Pa"},
        "properties": out,
        "warnings": warnings,
        "source": f"CoolProp {CP.get_global_param_string('version')} (HEOS)",
    }


def _try(fn) -> float | None:
    try:
        v = float(fn())
    except (ValueError, RuntimeError):
        return None
    return v if v == v and abs(v) != float("inf") else None  # drop NaN / inf


def _present(p: Prop, si_value: float | None, unit: str | None) -> dict:
    unit = unit or p.units[0]
    d = {"name": p.name, "symbol": p.symbol, "units": list(p.units), "si_unit": p.si_unit, "si_value": si_value,
         "unit": unit, "value": None}
    if si_value is None:
        return d
    try:
        d["value"] = float(Q_(si_value, p.si_unit).to(unit).magnitude)
    except (pint.errors.DimensionalityError, pint.errors.UndefinedUnitError, AttributeError) as e:
        raise CalcError(f"Can't express {p.name} in '{unit}'") from e
    return d


def _explain(msg: str, substance: str) -> str:
    low = msg.lower()
    if "tmelt" in low or "melting" in low:
        return f"{substance} is solid there; only liquid, gas and supercritical states are covered."
    if "saturation" in low or "two-phase" in low or "critical" in low or "triple" in low:
        return f"{substance}: no saturated state there (must be between the triple and critical points)."
    if "out of range" in low or "temperature" in low or "pressure" in low or "outside" in low:
        return f"{substance}: that state is outside the range of the property model."
    return f"{substance}: CoolProp couldn't solve that state ({msg.splitlines()[0][:160]})"
