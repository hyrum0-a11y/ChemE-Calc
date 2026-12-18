"""Activities in chlor-alkali electrolytes: NaCl brine (anolyte) and NaOH caustic (catholyte).

NaCl: Pitzer equations with the temperature-dependent NaCl parameters of PHREEQC's
pitzer.dat (Appelo 2015, fitted to 0-200 degC, to saturation). Matches Hamer & Wu (1972) at
25 degC within 0.4 % up to 6 mol/kg.

NaOH: mean activity coefficient at 25 degC from Hamer & Wu (1972), 0.5-20 mol/kg, then
corrected to T. Up to 6 mol/kg the correction is Pitzer's (Pitzer & Mayorga 1973 parameters
with their temperature derivatives, as in pitzer.dat). Above 6 mol/kg, where Pitzer's NaOH
fit isn't valid, the extra change from 6 mol/kg to m comes from the Gibbs-Helmholtz equation
with partial molar enthalpies from Olsson et al. (1997) (chemecalc.naoh). Water activity over
caustic is Olsson's vapour-pressure ratio.

Molality m is mol per kg of water; T in K.
"""

from __future__ import annotations

import math

from chemecalc import naoh
from chemecalc.errors import CalcError

R = 8.314462618
TR = 298.15
M_NACL, M_NAOH, M_W = 0.058443, 0.039997, 0.018015  # kg/mol
T_MIN, T_MAX = 273.15, 373.15  # range of the NaOH temperature correction (linear Pitzer derivatives)

# Pitzer parameters, PHREEQC form: P = a0 + a1(1/T - 1/TR) + a2 ln(T/TR) + a3(T - TR) + a4(T² - TR²)
# + a5(1/T² - 1/TR²). (beta0, beta1, Cphi)
NACL = ((7.534e-2, 9598.4, 35.48, -5.8731e-2, 1.798e-5, -5e5),
        (0.2769, 1.377e4, 46.8, -6.9512e-2, 2e-5, -7.4823e5),
        (1.48e-3, -120.5, -0.2081, 0, 1.166e-7, 11121))
NAOH = ((0.0864, 0, 0, 7.00e-4, 0, 0), (0.253, 0, 0, 1.34e-4, 0, 0), (0.0044, 0, 0, -18.94e-5, 0, 0))
NACL_M_MAX = 6.15  # saturation at 25 degC
NAOH_PITZER_MAX = 6.0

# Hamer & Wu (1972), NaOH at 25 degC: molality -> gamma±.
NAOH_HW = ((0.5, 0.685), (1, 0.674), (2, 0.714), (3, 0.794), (4, 0.911), (5, 1.076), (6, 1.302), (7, 1.609),
           (8, 2.018), (9, 2.559), (10, 3.258), (12, 5.241), (13, 6.556), (14, 8.083), (15, 9.796),
           (16, 11.65), (18, 15.57), (20, 19.41))


def _par(a: tuple[float, ...], T: float) -> float:
    return (a[0] + a[1] * (1 / T - 1 / TR) + a[2] * math.log(T / TR) + a[3] * (T - TR)
            + a[4] * (T * T - TR * TR) + a[5] * (1 / T ** 2 - 1 / TR ** 2))


def a_phi(T: float) -> float:
    """Debye-Hückel osmotic coefficient constant (kg/mol)^½: water density from Kell (1975),
    dielectric constant from Malmberg & Maryott (1956). 0.3921 at 25 degC."""
    t = T - 273.15
    rho = ((999.83952 + 16.945176 * t - 7.9870401e-3 * t ** 2 - 46.170461e-6 * t ** 3 + 105.56302e-9 * t ** 4
            - 280.54253e-12 * t ** 5) / (1 + 16.879850e-3 * t))
    eps = 87.740 - 0.40008 * t + 9.398e-4 * t ** 2 - 1.410e-6 * t ** 3
    NA, e, e0, k = 6.02214076e23, 1.602176634e-19, 8.8541878128e-12, 1.380649e-23
    return math.sqrt(2 * math.pi * NA * rho) / 3 * (e * e / (4 * math.pi * e0 * eps * k * T)) ** 1.5


def _pitzer(m: float, T: float, params) -> tuple[float, float]:
    """(ln gamma±, osmotic coefficient phi) of a 1:1 salt, b = 1.2, alpha = 2."""
    b0, b1, c = (_par(p, T) for p in params)
    A, s = a_phi(T), math.sqrt(m)
    f = -A * (s / (1 + 1.2 * s) + 2 / 1.2 * math.log(1 + 1.2 * s))
    B = 2 * b0 + b1 / (2 * m) * (1 - (1 + 2 * s - 2 * m) * math.exp(-2 * s))
    ln_g = f + m * B + 1.5 * m * m * c
    phi = 1 - A * s / (1 + 1.2 * s) + m * (b0 + b1 * math.exp(-2 * s)) + m * m * c
    return ln_g, phi


# --- NaCl brine ---------------------------------------------------------------------

def nacl_molality(c_gpl: float) -> float:
    """mol/kg water from g/L of solution, with the density of NaCl solutions at about 20-25 degC:
    rho = 997.0 + 707 w + 270 w² kg/m3 (w = mass fraction; within 0.2 % of CRC tables to 26 %)."""
    if c_gpl <= 0:
        raise CalcError("Brine NaCl concentration must be greater than zero")
    lo, hi = 0.0, 0.40
    for _ in range(100):  # c = rho(w)·w is increasing in w
        w = (lo + hi) / 2
        if (997.0 + 707 * w + 270 * w * w) * w < c_gpl:
            lo = w
        else:
            hi = w
    return w / (1 - w) / M_NACL


def nacl(m: float, T: float) -> tuple[float, float]:
    """(gamma±, water activity) of NaCl brine at molality m and T."""
    if m > NACL_M_MAX * 1.01:
        raise CalcError(f"Brine at {m:.3g} mol/kg is above NaCl saturation (about 6.1 mol/kg, 305 g/L)")
    if not 273.15 <= T <= 473.15:
        raise CalcError("Brine activities need 0–200 °C")
    ln_g, phi = _pitzer(m, T, NACL)
    return math.exp(ln_g), math.exp(-2 * m * M_W * phi)


# --- NaOH caustic -------------------------------------------------------------------

def _pchip(xs, ys, x: float) -> float:
    """Monotone piecewise-cubic (Fritsch-Carlson) interpolation."""
    n = len(xs)
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    s = [0.0] * n
    s[0], s[-1] = d[0], d[-1]
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            s[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    i = max(0, min(n - 2, next((k for k in range(n - 1) if x <= xs[k + 1]), n - 2)))
    t = (x - xs[i]) / h[i]
    h00, h10, h01, h11 = 2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t, -2 * t ** 3 + 3 * t ** 2, t ** 3 - t ** 2
    return h00 * ys[i] + h10 * h[i] * s[i] + h01 * ys[i + 1] + h11 * h[i] * s[i + 1]


_HW_M = tuple(m for m, _ in NAOH_HW)
_HW_LN = tuple(math.log(g) for _, g in NAOH_HW)


def naoh_molality(w: float) -> float:
    return w / (1 - w) / M_NAOH


def _h2(m: float, T: float) -> float:
    """Partial molar enthalpy of NaOH (J/mol, Olsson's reference) at molality m and T (K)."""
    def H(mm):  # enthalpy of (1 kg water + mm mol NaOH), kJ
        return (1 + mm * M_NAOH) * naoh.enthalpy_olsson(mm * M_NAOH / (1 + mm * M_NAOH), T - 273.15)
    d = 1e-3
    return (H(m + d) - H(m - d)) / (2 * d) * 1000


# 8-point Gauss-Legendre nodes and weights on [-1, 1]
_GL = ((-0.9602898565, 0.1012285363), (-0.7966664774, 0.2223810345), (-0.5255324099, 0.3137066459),
       (-0.1834346425, 0.3626837834), (0.1834346425, 0.3626837834), (0.5255324099, 0.3137066459),
       (0.7966664774, 0.2223810345), (0.9602898565, 0.1012285363))


def _olsson_shift(m: float, T: float) -> float:
    """ln gamma±(m, T) - ln gamma±(m, TR) minus the same for 6 mol/kg, by Gibbs-Helmholtz:
    d ln gamma± / dT = -L2 / (2 R T²); the infinite-dilution enthalpy cancels in the difference."""
    a, b = TR, T
    total = 0.0
    for x, wgt in _GL:
        t = (a + b) / 2 + (b - a) / 2 * x
        total += wgt * (_h2(m, t) - _h2(NAOH_PITZER_MAX, t)) / t ** 2
    return -total * (b - a) / 2 / (2 * R)


def naoh_gamma(m: float, T: float) -> float:
    """gamma± of NaOH at molality m (0.5-20 mol/kg) and T (0-100 degC)."""
    if not _HW_M[0] <= m <= _HW_M[-1]:
        raise CalcError("Caustic activities need 2–44 wt % NaOH (0.5–20 mol/kg)")
    if not T_MIN <= T <= T_MAX:
        raise CalcError("Caustic activities need 0–100 °C")
    mp = min(m, NAOH_PITZER_MAX)
    shift = _pitzer(mp, T, NAOH)[0] - _pitzer(mp, TR, NAOH)[0]
    if m > NAOH_PITZER_MAX:
        shift += _olsson_shift(m, T)
    return math.exp(_pchip(_HW_M, _HW_LN, m) + shift)


def naoh_water_activity(w: float, T: float) -> float:
    return naoh.water_activity(w, T - 273.15)
