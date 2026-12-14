"""Aqueous sodium hydroxide (NaOH-H2O): vapour pressure, boiling point and enthalpy.

Correlations of Olsson, Jernqvist & Aly, "Thermophysical properties of aqueous NaOH-H2O
solutions at high concentrations", Int. J. Thermophysics 18 (1997) 779-793, fitted to
the data behind the Wilson/McCabe NaOH charts. They reproduce McCabe's enthalpy-
concentration chart (20 % at 100 F: 56 vs 55 Btu/lb; 50 % at 197 F: 221 vs 221 Btu/lb)
and its Duhring lines to within about 2 C.

x is the NaOH mass fraction (kg NaOH / kg solution), T in degC, P in Pa, h in kJ/kg.
`enthalpy` pins the pure-water end to the steam tables (IAPWS-95, liquid water at the
triple point = 0), so solution and steam enthalpies share one water reference. The NaOH
reference cancels in any balance because NaOH is conserved.
"""

from __future__ import annotations

import math
from typing import Callable

from chemecalc.errors import CalcError

# Vapour pressure: ln(P/kPa) = (a1 + a2*T) / (T - a3), each a polynomial in ln(1 - x).
_K = (-113.93947, 209.82305, 494.77153, 6860.8330, 2676.6433, -21740.328, -34750.872, -20122.157, -4102.9890)
_L = (16.240074, -11.864008, -223.47305, -1650.3997, -5997.3118, -12318.744, -15303.153, -11707.480,
      -5364.9554, -1338.5412, -137.96889)
_M = (-226.80157, 293.17155, 5081.8791, 36752.126, 131262.00, 259399.54, 301696.22, 208617.90, 81774.024,
      15648.526, 906.29769)

# Enthalpy: h = c1 + c2*T + c3*T^2 + c4*T^3, c1 rational and c2..c4 polynomials in xi = 1 - x.
_HK = (1288.4485, -0.49649131, -4387.8908, -4.0915144, 4938.2298, 7.2887292, -1841.1890, -3.0202651)
_HL = (2.3087919, -9.0004252, 167.59914, -1051.6368, 3394.3378, -6115.0986, 6220.8249, -3348.8098, 743.87432)
_HM = (0.02302860, -0.37866056, 2.4529593, -8.2693542, 15.728833, -16.944427, 9.6254192, -2.2410628)
_HN = (-8.5131313e-5, 136.52823e-5, -875.68741e-5, 2920.0398e-5, -5488.2983e-5, 5841.8034e-5, -3278.7483e-5,
       754.45993e-5)

X_MAX = 0.75  # highest NaOH mass fraction accepted (the correlations reach about 0.78)

# Validated ranges (Olsson et al. 1997): above T_low degC, x may be up to x_max.
_P_RANGE = ((150, 0.80), (70, 0.70), (60, 0.647), (20, 0.50), (0, 0.418))
_H_RANGE = ((93, 0.78), (82, 0.76), (71, 0.72), (60, 0.70), (48, 0.66), (37, 0.60), (26, 0.56), (15, 0.46),
            (10, 0.42), (4, 0.32), (0, 0.22))


def _poly(c: tuple[float, ...], z: float) -> float:
    return sum(ci * z ** i for i, ci in enumerate(c))


def _check_x(x: float) -> None:
    if not 0 <= x <= X_MAX:
        raise CalcError(f"NaOH concentration {x * 100:.4g} wt % is outside 0–{X_MAX * 100:.0f} %")


def _p_olsson(x: float, T: float) -> float:
    lx = math.log(1.0 - x)
    a1, a2, a3 = _poly(_K, lx), _poly(_L, lx), _poly(_M, lx)
    return math.exp((a1 + a2 * T) / (T - a3)) * 1000.0


def water_activity(x: float, T: float) -> float:
    """Water activity p/p_water of a solution of mass fraction x at T degC (Olsson's own ratio)."""
    _check_x(x)
    return _p_olsson(x, T) / _p_olsson(0.0, T)


def vapour_pressure(x: float, T: float, p_water: Callable[[float], float] | None = None) -> float:
    """Water vapour pressure (Pa) over a solution of mass fraction x at T degC.

    With p_water (pure water's vapour pressure in Pa as a function of T in degC, e.g. IAPWS-95),
    returns water_activity * p_water(T): the pure-water end is then exactly the steam tables
    (Olsson's own is off by up to 0.7 % between 25 and 150 degC). Without it, Olsson as published.
    """
    _check_x(x)
    if p_water is None:
        return _p_olsson(x, T)
    return water_activity(x, T) * p_water(T)


def boiling_point(x: float, P: float, p_water: Callable[[float], float] | None = None) -> float:
    """Boiling temperature (degC) of a solution of mass fraction x at absolute pressure P (Pa)."""
    lo, hi = 0.01, 350.0
    if not vapour_pressure(x, lo, p_water) < P < vapour_pressure(x, hi, p_water):
        raise CalcError(f"No boiling point for {x * 100:.4g} % NaOH at {P / 1000:.4g} kPa")
    for _ in range(60):  # bisection: vapour pressure rises monotonically with T
        mid = 0.5 * (lo + hi)
        if vapour_pressure(x, mid, p_water) < P:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def enthalpy_olsson(x: float, T: float) -> float:
    """Olsson et al. enthalpy (kJ/kg of solution) at mass fraction x and T degC, as published."""
    _check_x(x)
    xi = 1.0 - x
    c1 = ((_HK[0] + _HK[2] * xi + _HK[4] * xi ** 2 + _HK[6] * xi ** 3)
          / (1 + _HK[1] * xi + _HK[3] * xi ** 2 + _HK[5] * xi ** 3 + _HK[7] * xi ** 4))
    return c1 + _poly(_HL, xi) * T + _poly(_HM, xi) * T ** 2 + _poly(_HN, xi) * T ** 3


def enthalpy(x: float, T: float, h_water: float) -> float:
    """Solution enthalpy (kJ/kg) with the water reference of the steam tables.

    h_water is liquid water's IAPWS-95 enthalpy at T (kJ/kg). Olsson's pure-water end is off
    the steam tables by -3.5 kJ/kg at 0 degC to +4 kJ/kg at 150 degC; this moves the water
    share (1 - x) onto the steam-table value and keeps Olsson's heat of mixing unchanged.
    """
    return enthalpy_olsson(x, T) + (1.0 - x) * (h_water - enthalpy_olsson(0.0, T))


def in_range(x: float, T: float, for_enthalpy: bool = False) -> bool:
    """Whether (x, T) is inside the range the correlation was fitted to (0-200 degC)."""
    if not 0 <= T <= 204:
        return False
    for t_low, x_max in (_H_RANGE if for_enthalpy else _P_RANGE):
        if T >= t_low:
            return x <= x_max
    return False
