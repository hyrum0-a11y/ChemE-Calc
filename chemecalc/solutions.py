"""Properties of aqueous solutions (caustic soda, brine, acids, salts) at a concentration and temperature.

- Density, viscosity and heat capacity: Laliberté's models, one set of fitted parameters per
  solute (Laliberté & Cooper 2004; Laliberté 2007, 2009), on Laliberté's own pure-water
  functions for density and viscosity, and IAPWS-95 (CoolProp) for water's heat capacity.
- NaOH heat capacity and boiling point: Olsson et al. (1997) via ``chemecalc.naoh``, which
  reaches 75 wt % (Laliberté's NaOH heat capacity stops at 30 %).
- NaCl boiling point: Pitzer water activity via ``chemecalc.brine``.
- Thermal conductivity: an estimate, water's IAPWS value scaled by ion contributions
  (Riedel-type, k/k_w = 1 − Σ αᵢcᵢ), only for solutes whose ions have a coefficient.

Outside a model's fitted range the value is extrapolated and a warning says so.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Mapping

import pint

from chemecalc import brine, naoh
from chemecalc.errors import CalcError
from chemecalc.units import Q_, ureg

M_W = 18.01528  # g/mol, water


@dataclass(frozen=True)
class Fit:
    params: tuple[float, ...]
    t_min: float  # degC
    t_max: float
    w_max: float  # mass fraction


@dataclass(frozen=True)
class Solute:
    id: str
    name: str
    formula: str
    M: float  # g/mol
    density: Fit
    viscosity: Fit
    cp: Fit
    ions: Mapping[str, int] = field(default_factory=dict)  # ion -> count per formula unit


# Laliberté (2009) parameter tables: density c0..c4, viscosity v1..v6, heat capacity a1..a6,
# each with its fitted temperature range (degC) and highest mass fraction.
SOLUTES: dict[str, Solute] = {s.id: s for s in (
    Solute("NaOH", "Caustic soda (sodium hydroxide)", "NaOH", 40.00,
           Fit((319.020509469838, 528.592358475315, -0.102197896602724, 0.000350420706415566, 765.970470238438), 4, 120, 0.503),
           Fit((448.457566713375, 0.00871452408983102, -431.97212334697, 0.0160144202049452, 104.011738670148, 4.64493684488816), 12.5, 70, 0.56),
           Fit((-0.922780764834469, -0.0412353462450485, 1.8722524604359, -5.94223565147303, 3.13007617842649, 0.141040805508813), 4, 120, 0.303),
           {"Na+": 1, "OH-": 1}),
    Solute("NaCl", "Brine (sodium chloride)", "NaCl", 58.44,
           Fit((-0.00324112223655149, 0.0636354335906616, 1.01371399467365, 0.0145951015210159, 3317.34854426537), 0, 140, 0.266),
           Fit((16.221788633396, 1.32293086770011, 1.48485985010431, 0.00746912559657377, 30.7802007540575, 2.05826852322558), 5, 154, 0.264),
           Fit((-0.0693559668993322, -0.0782134167486952, 3.84798479408635, -11.2762109247072, 8.73187698542672, 1.81245930472755), 1.5, 120, 0.261),
           {"Na+": 1, "Cl-": 1}),
    Solute("KOH", "Caustic potash (potassium hydroxide)", "KOH", 56.11,
           Fit((821.119043254761, 1043.20173374381, 0.112873330222752, 0.00124023636407386, 539.630388368877), 4, 95, 0.519),
           Fit((57.4198157197363, 3.80481406171296, 2.62270093659636, 0.0103144776487057, 5202.71048053244, 10.9425874221815), -14.1, 40, 0.519),
           Fit((-0.612709529812129, -0.0454225316920391, 1.87598005977999, -5.62731016809735, 2.42547035549534, 1.24500822569176), 4, 120, 0.465),
           {"K+": 1, "OH-": 1}),
    Solute("HCl", "Hydrochloric acid", "HCl", 36.46,
           Fit((0.000283872260482906, 0.00394946957169882, 2.85020047681807, -0.0157747012568046, -3766.20868665006), 5, 98.8, 0.376),
           Fit((10.3259686042518, 1.71378270014506, 1.48613181961032, 0.00127907449231391, 23.7644188926256, 2.1827423115052), 10, 42.5, 0.36),
           Fit((-1.44373411119912, -0.0162261453471477, 0.760145624626369, -0.251793704529807, -0.0853885966315174, -0.37397241015546), 5, 130, 0.065),
           {"H+": 1, "Cl-": 1}),
    Solute("H2SO4", "Sulfuric acid", "H₂SO₄", 98.08,
           Fit((70.8395152347122, 142.352693909248, 0.68779459618793, 0.00649299683206703, 1667.23864629522), -11.15, 75, 0.782),
           Fit((7.77699477516578, 1.23443056779035, 1.91643392633129, 0.00563631536944214, 46.0065393457232, 2.83071965329322), -10, 75, 0.782),
           Fit((18891038.7238843, 0.228318384101275, -17.3865700455266, -2.46930192859515, 1.54426652828424, 1.57364239776992), -20, 55, 0.939),
           {"H+": 2, "SO4--": 1}),
    Solute("KCl", "Potassium chloride", "KCl", 74.55,
           Fit((-0.855928945959145, 6.04073571306402, 2.81787416217166, 0.0253924645877338, 2681.61723465886), 5, 125, 0.264),
           Fit((6.48805967116487, 1.31753131265255, -0.777820552977139, 0.0927156022360008, -1.30020256174307, 2.08120731758225), 5, 150, 0.306),
           Fit((-1.63952917771592, -0.00779461704655488, 0.328422657249137, -3.76872441235535, 0.34049805034805, -0.147984783420473), 5, 140, 0.258),
           {"K+": 1, "Cl-": 1}),
    Solute("Na2SO4", "Sodium sulfate", "Na₂SO₄", 142.04,
           Fit((0.00000445025449497252, 0.00000912086519621226, 0.0840358370073922, 0.00465767525381795, 4349.50513887423), 0, 125, 0.325),
           Fit((26.519030558821, 1.57461388862123, 3.49662845657778, 0.0103879555384097, 106.225284686677, 2.97377111982723), 15, 150, 0.331),
           Fit((-0.128940059850601, -0.0791007850273286, 3.222049067173, -15.6934250748885, 5.80544717183583, 1.18362567114092), 25, 140.38, 0.211),
           {"Na+": 2, "SO4--": 1}),
    Solute("Na2CO3", "Soda ash (sodium carbonate)", "Na₂CO₃", 105.99,
           Fit((0.000000545486543455015, 0.000000172154929405038, -0.0825850207323492, 0.00168822949783412, 4705.39822185746), 0, 100.14, 0.209),
           Fit((27.6831996816743, 1.56324040665499, 6.80529471973068, 0.0150777050822261, 22452.3440720574, 28.2362397327323), 20, 90, 0.309),
           Fit((-0.536815212401109, -0.0271669313221761, 1.26345022968517, -9.17050072414969, 5.6555023849342, 0.828013458429348), 25, 25, 0.209)),
    Solute("CaCl2", "Calcium chloride", "CaCl₂", 110.98,
           Fit((-9.72893747074295, 14.7005352975276, 4.19033341468332, 0.0397403624277021, 2708.12778894614), 15, 126.7, 0.513),
           Fit((32.0143699446531, 0.788104085857794, -1.14120453890547, 0.00270010693201763, 776516.746907194, 5.83888130672249), 0, 100, 0.513),
           Fit((-1.3892271378464, -0.0142491341618564, 0.578247429749066, -0.785339471977917, 4.39895341629224, 1.12685593623411), 25, 100, 0.418)),
    Solute("NaClO3", "Sodium chlorate", "NaClO₃", 106.44,
           Fit((1689.74194323263, 2306.80721665048, 0.823135861678897, 0.00287341278943238, 336.486976255836), 25, 35, 0.501),
           Fit((9.09437644760694, 1.75632134796021, 0.782937562657701, 0.0203946989954193, 1.68826923569265, 3.93246286237429), 25, 65, 0.583),
           Fit((-0.0860013115375719, -0.0271669313221761, 1.26345022968517, 2.72578911190464, 3.28247603057711, 0.671651229112885), 25, 25, 0.272)),
)}

# Ion coefficients αᵢ (L/mol) at 25 degC for k/k_w = 1 − Σ αᵢcᵢ (Riedel-type, values as compiled
# from Horvath's handbook in the DWSIM documentation). Negative raises conductivity.
ION_ALPHA = {"Na+": 0.0044, "K+": -0.010, "H+": -0.030, "Cl-": 0.0053, "OH-": -0.016, "SO4--": -0.003}

CONC_UNITS = ("percent", "g/L", "mol/L", "mol/kg")
CONC_LABELS = {"percent": "wt %", "g/L": "g/L (solute per litre of solution)", "mol/L": "mol/L (molarity)",
               "mol/kg": "mol/kg water (molality)"}


# --- Laliberté's model ------------------------------------------------------------------

def rho_water(t: float) -> float:
    """kg/m3, Laliberté & Cooper (2004) pure water, t in degC."""
    return ((((((-2.8054253E-10 * t + 1.0556302E-7) * t - 4.6170461E-5) * t - 0.0079870401) * t
              + 16.945176) * t + 999.83952) / (1.0 + 0.01687985 * t))


def mu_water(t: float) -> float:
    """Pa·s, Laliberté (2007) pure water, t in degC."""
    return (t + 246.0) / ((0.05594 * t + 5.2842) * t + 137.37) * 1e-3


def density(s: Solute, w: float, t: float) -> float:
    """kg/m3 at mass fraction w and t degC: 1/ρ = w_w/ρ_w + w/ρ_app."""
    c0, c1, c2, c3, c4 = s.density.params
    ww = 1.0 - w
    if w == 0:
        return rho_water(t)
    rho_app = (c0 * w + c1) * math.exp(1e-6 * (t + c4) ** 2) / (w + c2 + c3 * t)
    return 1.0 / (ww / rho_water(t) + w / rho_app)


def viscosity(s: Solute, w: float, t: float) -> float:
    """Pa·s: ln μ = w_w ln μ_w + w ln μ_i."""
    v1, v2, v3, v4, v5, v6 = s.viscosity.params
    if w == 0:
        return mu_water(t)
    mu_i = math.exp((v1 * w ** v2 + v3) / (v4 * t + 1.0)) / (v5 * w ** v6 + 1.0) * 1e-3
    return math.exp((1.0 - w) * math.log(mu_water(t)) + w * math.log(mu_i))


def cp_laliberte(s: Solute, w: float, t: float, cp_w: float) -> float:
    """J/(kg·K): cp = w_w·cp_w + w·cp_i (cp_w in J/(kg·K))."""
    a1, a2, a3, a4, a5, a6 = s.cp.params
    alpha = a2 * t + a3 * math.exp(0.01 * t) + a4 * w
    cp_i = (a1 * math.exp(alpha) + a5 * w ** a6) * 1000.0
    return (1.0 - w) * cp_w + w * cp_i


# --- Water (IAPWS-95 via CoolProp) ---------------------------------------------------------

class _Water:
    def __init__(self, CP):
        self.CP = CP
        self.s = CP.AbstractState("HEOS", "Water")

    def liquid(self, T: float, P: float):
        """Liquid water at T (K), at P or just above its vapour pressure if P is below it."""
        p = P
        if T < 647.0:
            self.s.update(self.CP.QT_INPUTS, 0, T)
            p = max(P, self.s.p() * 1.001)
        self.s.update(self.CP.PT_INPUTS, p, T)
        return self.s

    def p_sat(self, t: float) -> float:
        if not 0.01 <= t < 373.9:
            raise CalcError(f"Steam tables: no saturation pressure at {t:.4g} °C")
        self.s.update(self.CP.QT_INPUTS, 0, t + 273.15)
        return self.s.p()

    def h_liq(self, t: float) -> float:
        self.s.update(self.CP.QT_INPUTS, 0, t + 273.15)
        return self.s.hmass() / 1000


# --- Concentration ------------------------------------------------------------------------

def mass_fraction(s: Solute, value: float, unit: str, t: float) -> float:
    """Solute mass fraction from wt %, g/L or mol/L of solution, or mol/kg of water."""
    if value < 0:
        raise CalcError("Concentration can't be negative")
    if unit in ("percent", "wt%", "%"):
        w = value / 100.0
    elif unit == "mol/kg":
        w = value * s.M / (1000.0 + value * s.M)
    elif unit in ("g/L", "mol/L"):
        c = value if unit == "g/L" else value * s.M  # kg solute per m3 of solution
        lo, hi = 0.0, 0.99
        if c >= density(s, hi, t) * hi:
            raise CalcError(f"{value:g} {unit} is more {s.formula} than a solution can hold")
        for _ in range(80):  # ρ(w)·w rises with w
            w = 0.5 * (lo + hi)
            if density(s, w, t) * w < c:
                lo = w
            else:
                hi = w
        w = 0.5 * (lo + hi)
    else:
        raise CalcError(f"Concentration unit must be one of {', '.join(CONC_UNITS)}")
    if not 0 <= w < 1:
        raise CalcError("Concentration must be below 100 wt %")
    return w


# --- Lookup ---------------------------------------------------------------------------------

def solutes() -> list[dict]:
    return [{"id": s.id, "name": s.name, "formula": s.formula, "M": s.M,
             "w_max": max(s.density.w_max, naoh.X_MAX if s.id == "NaOH" else 0)} for s in SOLUTES.values()]


def lookup(solute: str, conc: tuple[float, str], T: tuple[float, str], P: tuple[float, str] | None = None,
           units: Mapping[str, str] | None = None) -> dict:
    from chemecalc import properties  # lazy: CoolProp is heavy

    with properties._LOCK:
        return _lookup(properties, solute, conc, T, P, units)


def _lookup(props, solute, conc, T, P, units) -> dict:
    s = SOLUTES.get(solute)
    if s is None:
        raise CalcError(f"Unknown solution '{solute}'")
    T_K = props._si(*T, "K", "Temperature")
    P_Pa = props._si(*P, "Pa", "Pressure") if P else 101325.0
    t = T_K - 273.15
    w = mass_fraction(s, float(conc[0]), conc[1], t)
    water = _Water(props._cp())
    warnings: list[str] = []

    def ok(name: str, fit: Fit) -> bool:
        """Warn outside the fitted range; give up (None) when far outside, where fits run wild."""
        if w <= fit.w_max * 1.001 and fit.t_min - 0.01 <= t <= fit.t_max + 0.01:
            return True
        far = w > min(fit.w_max * 1.25, fit.w_max + 0.05) + 0.001 or t < fit.t_min - 25 or t > fit.t_max + 25
        warnings.append(f"{name}: {'not shown, too far' if far else 'extrapolated,'} outside the fitted range "
                        f"(to {fit.w_max * 100:.0f} wt %, {fit.t_min:g}–{fit.t_max:g} °C).")
        return not far

    rho = density(s, w, t) if ok("Density", s.density) else None
    mu = viscosity(s, w, t) if ok("Viscosity", s.viscosity) else None
    rho_c = rho if rho is not None else density(s, w, t)  # for composition, even when not shown

    wl = water.liquid(T_K, P_Pa)
    cp_w, k_w = wl.cpmass(), wl.conductivity()
    if s.id == "NaOH" and w <= naoh.X_MAX:
        # Olsson enthalpy on the steam-table water reference; cp = dh/dT (central difference)
        dt = 0.05
        h = lambda tt: naoh.enthalpy(w, tt, water.h_liq(tt))  # noqa: E731
        cp = (h(t + dt) - h(t - dt)) / (2 * dt) * 1000.0
        if not naoh.in_range(w, t, for_enthalpy=True):
            warnings.append("Heat capacity: outside the Olsson et al. range; extrapolated.")
    else:
        cp = cp_laliberte(s, w, t, cp_w) if ok("Heat capacity", s.cp) else None

    molality = w / (1.0 - w) / s.M * 1000.0 if w < 1 else float("inf")
    molarity = rho_c * w / s.M  # mol/L (kg/m3 / g/mol = mol/L)
    k = None
    if s.ions and all(i in ION_ALPHA for i in s.ions) and molarity <= 20 and rho is not None:
        k = k_w * min(1.5, max(0.5, 1.0 - sum(ION_ALPHA[i] * n * molarity for i, n in s.ions.items())))
        if molarity > 5:
            warnings.append("Thermal conductivity: rough above about 5 mol/L (ion-contribution estimate).")

    t_boil = p_vap = None
    try:
        if s.id == "NaOH" and w <= naoh.X_MAX:
            t_boil = naoh.boiling_point(w, P_Pa, water.p_sat) + 273.15
            p_vap = naoh.vapour_pressure(w, t, water.p_sat) if 0.01 <= t < 373.9 else None
        elif s.id == "NaCl":
            m = molality
            aw = lambda tt: brine.nacl(m, tt + 273.15)[1]  # noqa: E731
            if 0.01 <= t < 200:
                p_vap = aw(t) * water.p_sat(t)
            lo, hi = 0.5, 199.5
            if aw(lo) * water.p_sat(lo) < P_Pa < aw(hi) * water.p_sat(hi):
                for _ in range(60):
                    mid = 0.5 * (lo + hi)
                    if aw(mid) * water.p_sat(mid) < P_Pa:
                        lo = mid
                    else:
                        hi = mid
                t_boil = 0.5 * (lo + hi) + 273.15
    except CalcError as e:
        warnings.append(str(e))
    t_boil_w = None
    try:
        water.s.update(water.CP.PQ_INPUTS, P_Pa, 0)
        t_boil_w = water.s.T()
    except ValueError:
        pass

    si = {"temperature": T_K, "pressure": P_Pa, "density": rho, "viscosity": mu, "kinematic_viscosity": mu / rho if mu and rho else None,
          "conductivity": k, "cp": cp, "prandtl": cp * mu / k if k and cp and mu else None, "t_sat": t_boil, "p_sat": p_vap}
    units = dict(units or {})
    out = {key: props._present(props.PROPS[key], si.get(key), units.get(key)) for key in si}
    out["t_sat"]["name"] = "Boiling point at P"
    out["p_sat"]["name"] = "Vapour pressure (water) at T"
    sg = rho_c / rho_water(15.556)  # vs water at 60 degF
    composition = {
        "wt %": f"{w * 100:.4g}",
        "g/L": f"{rho_c * w:.4g}",
        "mol/L": f"{molarity:.4g}",
        "mol/kg water": f"{molality:.4g}",
        "Specific gravity (vs water at 60 °F)": f"{sg:.4f}",
        "°Baumé (heavy)": f"{145 - 145 / sg:.2f}",
        "°Twaddell": f"{200 * (sg - 1):.1f}",
    }
    if t_boil and t_boil_w:
        composition["Boiling point elevation"] = f"{t_boil - t_boil_w:.2f} K"
    return {
        "solute": s.id, "name": s.name, "w": w,
        "T": {"value": T_K, "unit": "K"}, "P": {"value": P_Pa, "unit": "Pa"},
        "phase": f"solution at {t:.4g} °C",
        "properties": out, "composition": composition, "warnings": warnings,
        "source": "Laliberté (2009) models" + ("; Olsson et al. (1997) for NaOH cp and boiling" if s.id == "NaOH"
                                               else "; Pitzer brine activity for boiling" if s.id == "NaCl" else ""),
    }


ASSUMPTIONS: tuple[str, ...] = (
    "One solute in water. Density, viscosity and heat capacity use Laliberté's fitted models; each has its own "
    "temperature and concentration range, and the page warns when you are outside it.",
    "Caustic soda (NaOH): heat capacity and boiling point from Olsson et al. (1997), to 75 wt %, consistent "
    "with the caustic evaporator. Laliberté's NaOH viscosity covers 12.5–70 °C, density to 50 wt %.",
    "Brine (NaCl): boiling point and water vapour pressure from Pitzer water activity (0–200 °C, to saturation).",
    "Boiling point is shown only for NaOH and NaCl. Pressure only affects the boiling point (liquids are "
    "treated as incompressible).",
    "Thermal conductivity is an estimate: water's IAPWS value times 1 − Σ αᵢcᵢ over the ions (about ±10 % "
    "up to a few mol/L, rougher above). Shown only for solutes whose ions have a coefficient.",
    "Specific gravity is against water at 60 °F (15.56 °C); Baumé = 145 − 145/SG, Twaddell = 200·(SG − 1).",
)

REFERENCES: tuple[str, ...] = (
    "Laliberté & Cooper, \"Model for calculating the density of aqueous electrolyte solutions\", J. Chem. Eng. "
    "Data 49 (2004) 1141–1151.",
    "Laliberté, \"Model for calculating the viscosity of aqueous solutions\", J. Chem. Eng. Data 52 (2007) 321–335.",
    "Laliberté, \"A model for calculating the heat capacity of aqueous solutions, with updated density and "
    "viscosity data\", J. Chem. Eng. Data 54 (2009) 1725–1760 (parameter tables used here).",
    "Olsson, Jernqvist & Aly, \"Thermophysical properties of aqueous NaOH–H₂O solutions at high "
    "concentrations\", Int. J. Thermophys. 18 (1997) 779–793.",
    "Horvath, Handbook of Aqueous Electrolyte Solutions (1985): ion coefficients for thermal conductivity.",
)
