"""Multiple-effect evaporator for caustic soda (NaOH), e.g. membrane-cell 32 % to 50 %.

Rigorous mass and energy balance per effect, equal heating area in every effect
(the usual design basis), solved by iteration:

- Liquor enthalpy from the NaOH-H2O enthalpy correlation of Olsson et al. (1997), which
  includes the heat of dilution (the enthalpy-concentration chart, not cp*dT).
- Boiling point from the same paper's vapour-pressure correlation (the Duhring lines), so
  each effect's liquor boils above water at that pressure (boiling point elevation, BPE).
- Water and steam from IAPWS-95 (CoolProp). Vapour leaving an effect is pure water,
  superheated by the BPE; it condenses at the saturation temperature of its pressure in
  the next effect and leaves as saturated condensate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from chemecalc import naoh
from chemecalc.errors import CalcError
from chemecalc.model import Condition, ExplicitFormula, Preset, Variable

MAX_EFFECTS = 4
FEEDS = {"backward": "Backward feed: liquor enters the last effect, 50 % leaves effect 1",
         "forward": "Forward feed: liquor enters effect 1 with the steam"}
EFFECTS = {str(n): f"{n} effect{'s' if n > 1 else ''}" for n in range(1, MAX_EFFECTS + 1)}
U_UNITS = ("Btu/(hour*ft**2*delta_degF)", "W/(m**2*K)", "kW/(m**2*K)")


@dataclass
class Effect:
    number: int  # 1 = the effect that takes live steam
    P: float  # vapour-space pressure, Pa abs
    T: float  # liquor boiling temperature, degC
    T_sat: float  # saturation temperature of water at P, degC (T - T_sat = BPE)
    T_heat: float  # condensing temperature of the heating steam or vapour, degC
    x: float  # NaOH mass fraction of the liquor leaving
    L: float  # liquor leaving, kg/s
    V: float  # water evaporated, kg/s
    Q: float  # heat duty, W
    U: float | None  # W/(m2 K)
    in_range: bool  # liquor state inside the correlations' fitted range

    @property
    def dT(self) -> float:
        return self.T_heat - self.T

    @property
    def bpe(self) -> float:
        return self.T - self.T_sat


@dataclass
class Design:
    S: float  # live steam, kg/s
    T_steam: float  # degC
    latent: float  # live steam latent heat, J/kg
    F: float  # feed solution, kg/s
    product: float  # product solution, kg/s
    effects: list[Effect]
    area: float | None  # heating area of each effect, m2 (None without U)
    order: list[int]  # liquor path, as effect indices
    condenser: float  # heat to the condenser, W

    @property
    def evaporated(self) -> float:
        return sum(e.V for e in self.effects)


class _Water:
    """IAPWS-95 water and steam (CoolProp HEOS). Enthalpies in kJ/kg, temperatures in degC."""

    def __init__(self, CP):
        self.CP = CP
        self.s = CP.AbstractState("HEOS", "Water")

    def _pq(self, P: float, q: float):
        try:
            self.s.update(self.CP.PQ_INPUTS, P, q)
        except ValueError as e:
            raise CalcError(f"Steam tables: no saturation state at {P / 1000:.4g} kPa ({e})") from None
        return self.s

    def t_sat(self, P: float) -> float:
        return self._pq(P, 0).T() - 273.15

    def h_liq_sat(self, P: float) -> float:
        return self._pq(P, 0).hmass() / 1000

    def h_vap_sat(self, P: float) -> float:
        return self._pq(P, 1).hmass() / 1000

    def p_sat(self, T: float) -> float:
        """Vapour pressure of pure water at T degC, Pa."""
        if not 0.01 <= T < 373.9:
            raise CalcError(f"Steam tables: no saturation pressure at {T:.4g} °C")
        self.s.update(self.CP.QT_INPUTS, 0, T + 273.15)
        return self.s.p()

    def h_liq(self, T: float) -> float:
        """Liquid water at T (saturated; the pressure effect on liquid enthalpy is negligible)."""
        self.s.update(self.CP.QT_INPUTS, 0, T + 273.15)
        return self.s.hmass() / 1000

    def h_vap(self, T: float, P: float) -> float:
        """Water vapour at T and P: superheated by the BPE, or saturated if T is at saturation."""
        if T - self.t_sat(P) < 1e-6:
            return self.h_vap_sat(P)
        self.s.update(self.CP.PT_INPUTS, P, T + 273.15)
        return self.s.hmass() / 1000


def _solve_linear(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting (systems here are at most 5 x 5)."""
    n = len(b)
    m = [row[:] + [bi] for row, bi in zip(a, b)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-12:
            raise CalcError("The heat balance has no solution for these inputs; check them")
        m[c], m[p] = m[p], m[c]
        for r in range(c + 1, n):
            f = m[r][c] / m[c][c]
            for k in range(c, n + 1):
                m[r][k] -= f * m[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))) / m[r][r]
    return x


def design(W: float, xF: float, xP: float, P_steam: float, P_last: float, T_feed: float, n: int = 3,
           feed: str = "backward", U: list[float] | None = None) -> Design:
    """Equal-area design of an n-effect NaOH evaporator.

    W: NaOH throughput, kg/s (100 % basis). xF, xP: feed and product mass fractions.
    P_steam: saturated live steam, Pa abs. P_last: last effect's vapour space, Pa abs.
    T_feed: degC. U: overall coefficient per effect, W/(m2 K); None = equal U, no areas.
    """
    if not 0 < xF < xP:
        raise CalcError("Product concentration must be higher than the feed's")
    if xP > naoh.X_MAX:
        raise CalcError(f"Product concentration above {naoh.X_MAX * 100:.0f} % is outside the NaOH correlations")
    if not 1 <= n <= MAX_EFFECTS:
        raise CalcError(f"Number of effects must be 1 to {MAX_EFFECTS}")
    if feed not in FEEDS:
        raise CalcError("Feed arrangement must be forward or backward")
    if P_last >= P_steam:
        raise CalcError("The last effect's pressure must be below the steam pressure")
    from chemecalc import properties  # lazy: CoolProp is heavy

    with properties._LOCK:
        return _design(properties._cp(), W, xF, xP, P_steam, P_last, T_feed, n, feed, U)


def _design(CP, W, xF, xP, P_steam, P_last, T_feed, n, feed, U) -> Design:
    w = _Water(CP)
    T_s = w.t_sat(P_steam)
    latent = w.h_vap_sat(P_steam) - w.h_liq_sat(P_steam)  # kJ/kg
    F, prod = W / xF, W / xP
    V_tot = F - prod
    order = list(range(n)) if feed == "forward" else list(range(n - 1, -1, -1))
    U = list(U) if U else None
    u = U or [1.0] * n
    V = [V_tot / n] * n
    share = [1.0 / n] * n  # fraction of the total temperature drop taken by each effect

    def concentrations(V):
        x, L = [0.0] * n, F
        for i in order:
            L -= V[i]
            if L <= prod * 0.999 and i != order[-1] or L <= 0:
                raise CalcError("An intermediate effect would evaporate past the product concentration; "
                                "check the inputs")
            x[i] = min(W / L, naoh.X_MAX)
        return x

    def profile(D, x):
        """Temperatures with total temperature drop D (K): returns (T, P, T_heat) per effect."""
        T, P, T_heat = [0.0] * n, [0.0] * n, [0.0] * n
        th = T_s
        for i in range(n):
            T_heat[i] = th
            T[i] = th - share[i] * D
            if T[i] < 1.0 or T[i] > 370.0:
                return None
            P[i] = naoh.vapour_pressure(x[i], T[i], w.p_sat)
            if P[i] < 700.0:  # near water's triple point: below any real condenser
                return None
            th = w.t_sat(P[i])
        return T, P, T_heat

    def last_pressure(D, x):
        p = profile(D, x)
        return 0.0 if p is None else p[1][-1]

    for _ in range(200):
        x = concentrations(V)
        if last_pressure(0.0, x) <= P_last:
            bp = naoh.boiling_point(x[order[-1]], P_last, w.p_sat)
            raise CalcError(f"Not enough temperature driving force: steam condenses at {T_s:.4g} °C, but with "
                            f"boiling point elevation the liquor needs more than that across {n} effect"
                            f"{'s' if n > 1 else ''} (product boils at {bp:.4g} °C at the last-effect pressure "
                            "alone). Use higher steam pressure, a lower last-effect pressure or fewer effects.")
        lo, hi = 0.0, T_s
        for _ in range(60):  # bisection: the last pressure falls as the total drop grows
            mid = 0.5 * (lo + hi)
            if last_pressure(mid, x) > P_last:
                lo = mid
            else:
                hi = mid
        T, P, T_heat = profile(0.5 * (lo + hi), x)

        # Enthalpies at this temperature profile (kJ/kg)
        h_out = [naoh.enthalpy(x[i], T[i], w.h_liq(T[i])) for i in range(n)]
        h_v = [w.h_vap(T[i], P[i]) for i in range(n)]
        h_c = [w.h_liq_sat(P[i]) for i in range(n)]
        h_feed = naoh.enthalpy(xF, T_feed, w.h_liq(T_feed))

        # Unknowns [S, V_0..V_{n-1}]: one energy balance per effect plus total evaporation.
        a = [[0.0] * (n + 1) for _ in range(n + 1)]
        b = [0.0] * (n + 1)
        for pos, i in enumerate(order):
            h_in = h_feed if pos == 0 else h_out[order[pos - 1]]
            row = a[i]
            if i == 0:
                row[0] += latent
            else:
                row[i] += h_v[i - 1] - h_c[i - 1]  # vapour from the previous effect condenses here
            for j in order[:pos]:  # liquor in = F - sum(V upstream); liquor out = that - V_i
                row[j + 1] += h_out[i] - h_in
            row[i + 1] += h_out[i] - h_v[i]
            b[i] = -F * (h_in - h_out[i])
        a[n] = [0.0] + [1.0] * n
        b[n] = V_tot
        sol = _solve_linear(a, b)
        S, V_new = sol[0], sol[1:]

        Q = [S * latent if i == 0 else V_new[i - 1] * (h_v[i - 1] - h_c[i - 1]) for i in range(n)]
        if S <= 0 or min(Q) <= 0:
            raise CalcError("These inputs give an effect no heat to boil with (e.g. feed much hotter than the "
                            "effects); check them")
        load = [Q[i] / u[i] for i in range(n)]  # equal area: each effect's drop is proportional to Q/U
        new_share = [q / sum(load) for q in load]
        change = max(max(abs(a_ - b_) for a_, b_ in zip(V_new, V)) / V_tot,
                     max(abs(a_ - b_) for a_, b_ in zip(new_share, share)))
        V, share = V_new, new_share
        if change < 1e-10:
            break
    else:
        raise CalcError("The evaporator balance did not converge; check the inputs")
    if min(V) <= 0:
        raise CalcError("An effect would condense instead of evaporate with these inputs; check the feed "
                        "temperature and pressures")

    x = concentrations(V)
    L, Lx = [0.0] * n, F
    for i in order:
        Lx -= V[i]
        L[i] = Lx
    effects = [
        Effect(number=i + 1, P=P[i], T=T[i], T_sat=w.t_sat(P[i]), T_heat=T_heat[i], x=x[i], L=L[i], V=V[i],
               Q=Q[i] * 1000, U=U[i] if U else None,
               in_range=naoh.in_range(x[i], T[i]) and naoh.in_range(x[i], T[i], for_enthalpy=True))
        for i in range(n)
    ]
    area = None
    if U:
        areas = [e.Q / (e.U * e.dT) for e in effects]
        area = sum(areas) / n
    condenser = V[-1] * (h_v[-1] - h_c[-1]) * 1000
    return Design(S=S, T_steam=T_s, latent=latent * 1000, F=F, product=prod, effects=effects, area=area,
                  order=order, condenser=condenser)


# --- Calculator ---------------------------------------------------------------------

def _inputs(v: Mapping[str, object]) -> dict:
    need = {"P_steam": "live steam pressure", "P_last": "last-effect pressure", "T_feed": "feed temperature"}
    for k, label in need.items():
        if k not in v:
            raise CalcError(f"Enter the {label} under Operating conditions")
    n = int(v.get("n_eff", "3"))
    U_all = v.get("U")
    U = None
    if U_all is not None or any(f"U{i}" in v for i in range(1, n + 1)):
        U = [float(v.get(f"U{i}", U_all) or 0) for i in range(1, n + 1)]
        if min(U) <= 0:
            raise CalcError("Enter U for every effect (or the common U)")
    return dict(P_steam=v["P_steam"], P_last=v["P_last"], T_feed=v["T_feed"] - 273.15, n=n,
                feed=v.get("feed", "backward"), U=U)


def _bisect(f, lo: float, hi: float, what: str) -> float:
    """Root of f in (lo, hi). f may raise CalcError where the evaporator is infeasible, so scan a
    grid for a bracket between feasible points first, then bisect."""
    def g(x):
        try:
            return f(x)
        except CalcError:
            return None

    pts = [lo + (hi - lo) * k / 16 for k in range(17)]
    vals = [g(x) for x in pts]
    for (a, fa), (b, fb) in zip(zip(pts, vals), zip(pts[1:], vals[1:])):
        if fa is not None and fb is not None and fa * fb <= 0:
            break
    else:
        raise CalcError(f"No {what} between {lo * 100:.3g} and {hi * 100:.3g} % fits this steam rate and "
                        "these conditions")
    for _ in range(60):
        mid = 0.5 * (a + b)
        fm = g(mid)
        if fm is None:
            raise CalcError(f"No {what} fits these inputs")
        if fm * fa > 0:
            a, fa = mid, fm
        else:
            b = mid
        if b - a < 1e-8:
            break
    return 0.5 * (a + b)


def _solve(key: str, v: Mapping[str, float]) -> float:
    kw = _inputs(v)
    if key == "S":
        return design(v["W"], v["xF"], v["xP"], **kw).S
    if key == "W":  # flows scale with throughput at fixed pressures and concentrations
        return v["S"] / design(1.0, v["xF"], v["xP"], **kw).S
    for k in ("xF", "xP"):
        if k != key and not 0 < v[k] < 1:
            raise CalcError("Concentrations are mass fractions between 0 and 100 %")
    if key == "xP":
        f = lambda xP: design(v["W"], v["xF"], xP, **kw).S - v["S"]  # noqa: E731
        return _bisect(f, v["xF"], naoh.X_MAX, "product concentration")
    if key == "xF":
        f = lambda xF: design(v["W"], xF, v["xP"], **kw).S - v["S"]  # noqa: E731
        return _bisect(f, 0.01, v["xP"], "feed concentration")
    raise CalcError(f"Can't solve for {key}")


# --- Result text ---------------------------------------------------------------------

LB = 0.45359237
SHORT_TON = 2000 * LB
BTU = 1055.05585262


def _g(x: float) -> str:
    return f"{x:.4g}" if abs(x) < 1e4 else f"{x:,.0f}"


def _rate(kg_s: float) -> str:
    return (f"{_g(kg_s * 3600)} kg/h · {_g(kg_s * 3600 / LB)} lb/h · {_g(kg_s * 86400 / 1000)} t/day (metric) · "
            f"{_g(kg_s * 86400 / SHORT_TON)} short ton/day")


def _t(c: float) -> str:
    return f"{c:.4g} °C ({c * 1.8 + 32:.4g} °F)"


def _dt(k: float) -> str:
    return f"{k:.3g} K ({k * 1.8:.3g} °F)"


def _p(P: float) -> str:
    return f"{P / 1000:.4g} kPa abs · {P / 6894.757:.4g} psia · {P / 133.322387:.4g} mmHg abs"


def _duty(W: float) -> str:
    return f"{_g(W / 1e6)} MW · {_g(W / BTU * 3600 / 1e6)} MMBtu/h"


def _extras(v: Mapping[str, float]) -> dict[str, str]:
    kw = _inputs(v)
    d = design(v["W"], v["xF"], v["xP"], **kw)
    W = v["W"]
    out = {
        "Steam economy": f"{d.evaporated / d.S:.3f} kg water evaporated per kg steam",
        "Steam per tonne NaOH (100 %)": f"{d.S / W:.3f} t/t (kg/kg) · {d.S / W * 2000:.4g} lb per short ton",
        "Water evaporated": _rate(d.evaporated),
        "Feed solution": f"{_rate(d.F)} at {v['xF'] * 100:.4g} %",
        "Product solution": f"{_rate(d.product)} at {v['xP'] * 100:.4g} %",
        "Live steam": f"condenses at {_t(d.T_steam)}, latent heat {d.latent / 1000:.4g} kJ/kg "
                      f"({d.latent / BTU * LB:.4g} Btu/lb)",
    }
    if d.area is not None:
        out["Heating area, each effect"] = (f"{_g(d.area)} m² ({_g(d.area / 0.3048 ** 2)} ft²)\ntotal "
                                            f"{_g(d.area * len(d.effects))} m² ({_g(d.area * len(d.effects) / 0.3048 ** 2)} ft²)")
    out["Total available ΔT"] = (f"{_dt(d.T_steam - d.effects[-1].T_sat)} steam to condenser\nBPE takes "
                                 f"{_dt(sum(e.bpe for e in d.effects))}\n{_dt(sum(e.dT for e in d.effects))} drives heat transfer")
    for e in d.effects:
        out[f"Effect {e.number}" + (" (steam)" if e.number == 1 else "")] = "\n".join((
            _p(e.P),
            f"liquor boils at {_t(e.T)}, BPE {_dt(e.bpe)}",
            f"leaves at {e.x * 100:.4g} % ({_g(e.L * 3600)} kg/h, {_g(e.L * 3600 / LB)} lb/h)",
            f"evaporates {_g(e.V * 3600)} kg/h ({_g(e.V * 3600 / LB)} lb/h)",
            f"duty {_duty(e.Q)}",
            f"ΔT {_dt(e.dT)}, heated by steam condensing at {_t(e.T_heat)}"
            + (f", U {_g(e.U)} W/m²K ({_g(e.U / 5.678263)} Btu/h·ft²·°F)" if e.U else ""),
        ))
    out["Liquor path"] = " → ".join(f"effect {i + 1}" for i in d.order) + " → product"
    out["Condenser duty (last effect's vapour)"] = _duty(d.condenser)
    bad = [e.number for e in d.effects if not e.in_range]
    if bad:
        out["Caution"] = (f"Effect {', '.join(map(str, bad))}: concentration and temperature are outside the range "
                          "the NaOH correlations were fitted to (Olsson et al. 1997); treat as an extrapolation")
    return out


PRESSURE_ABS = ("psia", "kPa", "mmHg", "bar", "inHg")

CONDITIONS = (
    Condition("n_eff", "Number of effects", "N", None, tuple(EFFECTS), default=(0, "3"), labels=EFFECTS),
    Condition("feed", "Feed arrangement", "", None, tuple(FEEDS), default=(0, "backward"), labels=FEEDS),
    Condition("P_steam", "Live steam pressure (saturated)", "Pₛ", "Pa",
              ("psig", "psia", "barg", "bar", "kPag", "kPa"), default=(150, "psig")),
    Condition("P_atm", "Local atmospheric pressure (used for gauge)", "Pₐₜₘ", "Pa", ("psia", "kPa", "bar", "mmHg"),
              default=(14.696, "psia")),
    Condition("P_last", "Last-effect vapour pressure (absolute)", "Pₙ", "Pa", PRESSURE_ABS, default=(2, "psia")),
    Condition("T_feed", "Feed temperature", "T_F", "K", ("degF", "degC", "K"), default=(185, "degF")),
    Condition("U", "Overall U, every effect", "U", "W/(m**2*K)", U_UNITS, default=(350, U_UNITS[0])),
) + tuple(
    Condition(f"U{i}", f"U of effect {i} (overrides U)", f"U{i}", "W/(m**2*K)", U_UNITS)
    for i in range(1, MAX_EFFECTS + 1)
)

CONC_UNITS = ("percent", "dimensionless")

EVAPORATOR = ExplicitFormula(
    id="naoh_evaporator",
    name="Caustic (NaOH) multiple-effect evaporator",
    category="Electrolysis",
    equation="Σ effects: S·λₛ + F·h_F = Σ V·H_V + P·h_P,  W = F·x_F = P·x_P",
    description="Steam use, economy, per-effect pressures, temperatures, boiling point elevation, duty and "
                "area for concentrating caustic soda in 1–4 effects, forward or backward feed. Liquor enthalpy "
                "includes the heat of dilution; vapour is pure water, superheated by the BPE.",
    variables=(
        Variable("S", "Live steam", "S", "kg/s", "kg/h", ("kg/h", "lb/h", "t/h", "t/day", "short_ton/day")),
        Variable("W", "NaOH throughput (100 % basis)", "W", "kg/s", "t/day",
                 ("t/day", "short_ton/day", "kg/h", "lb/h")),
        Variable("xF", "Feed concentration (NaOH)", "x_F", "dimensionless", "percent", CONC_UNITS),
        Variable("xP", "Product concentration (NaOH)", "x_P", "dimensionless", "percent", CONC_UNITS),
    ),
    solve_fn=_solve,
    extras=_extras,
    conditions=CONDITIONS,
    conditions_legend="Evaporator conditions",
    presets=(Preset("membrane", "Membrane caustic 32 → 50 %",
                    {"xF": (32, "percent"), "xP": (50, "percent"), "W": (100, "short_ton/day")}),),
    preset_label="Duty",
    preset_custom="Custom (enter concentrations)",
    notes=("Membrane cells make about 32 % NaOH; the 50 % product is the commercial grade. With backward feed the "
           "strong, viscous caustic is in the hottest effect, which keeps U up.",
           "Every effect gets the same heating area (the usual design basis); the pressures in between follow from it.",
           "Typical U for caustic falling-film effects: about 250–500 Btu/h·ft²·°F (1,400–2,800 W/m²K), lowest in "
           "the strongest effect. Enter per-effect U to override."),
    definitions={
        "S": "Live (prime) steam to effect 1, saturated at its pressure, leaving as saturated condensate.",
        "W": "NaOH throughput on a 100 % basis: mass of NaOH in the feed (equal to that in the product). For a "
             "cell room this is the caustic production rate (Electrolysis production rate, NaOH preset).",
        "xF": "NaOH mass fraction of the feed liquor (32 % from membrane cells).",
        "xP": "NaOH mass fraction of the product leaving the evaporator (50 % commercial grade).",
        "n_eff": "Number of effects (evaporator bodies) in series on the vapour side. Effect 1 takes live steam; "
                 "each effect's vapour heats the next; the last effect's vapour goes to the condenser.",
        "feed": "Liquor path. Backward (countercurrent): feed enters the last, coldest effect and is pumped toward "
                "effect 1, so the product leaves the hottest effect. Forward: liquor flows with the steam, 1 → N.",
        "P_steam": "Pressure of the saturated live steam to effect 1. Gauge units (psig, barg, kPag) add the local "
                   "atmospheric pressure.",
        "P_atm": "Local atmospheric pressure, added to gauge readings. 14.696 psia at sea level.",
        "P_last": "Absolute pressure in the vapour space of the last effect, set by the condenser and vacuum system. "
                  "A vacuum gauge reading in inHg vacuum is 29.92 − reading = inHg abs.",
        "T_feed": "Temperature of the feed liquor entering the evaporator (membrane-cell catholyte leaves at about "
                  "85–90 °C).",
        "U": "Overall heat-transfer coefficient, the same in every effect unless overridden. Gives the area; its "
             "ratios between effects also shift the pressures (equal-area design).",
        "U1": "Optional U for effect 1 (the steam effect).",
        "U2": "Optional U for effect 2.",
        "U3": "Optional U for effect 3.",
        "U4": "Optional U for effect 4.",
        "BPE": "Boiling point elevation: liquor boiling temperature minus that of pure water at the same pressure. "
               "50 % NaOH boils about 40–45 °C (70–80 °F) above water.",
        "economy": "Steam economy: kg water evaporated per kg live steam.",
    },
    assumptions=(
        "Steady state, no heat losses, no entrainment: vapour is pure water.",
        "Equal heating area in every effect. The pressures in between follow from that, from U, and from the "
        "steam and last-effect pressures.",
        "Liquor leaves each effect at its boiling point at the vapour-space pressure, perfectly mixed. Boiling point "
        "from the NaOH–water vapour-pressure correlation of Olsson et al. (the Dühring lines), taken as water activity × the steam-table vapour pressure so pure water boils exactly as in the steam tables. The hydrostatic head "
        "in tall or forced-circulation bodies, which raises the boiling point further, is not included.",
        "Liquor enthalpy from the NaOH–water enthalpy correlation of Olsson et al., which includes the heat of "
        "dilution (as the enthalpy–concentration chart in McCabe or Perry's). cp·ΔT alone would miss it. Its water "
        "end is pinned to the steam tables so the two share one reference.",
        "Water and steam from IAPWS-95 (CoolProp). Vapour leaves each effect superheated by the BPE (its enthalpy at "
        "the liquor temperature and vapour-space pressure). It gives up that superheat plus its latent heat in the "
        "next effect, condensing at the saturation temperature, and leaves as saturated condensate.",
        "Temperature driving force in each effect: condensing temperature of the heating steam minus the liquor "
        "boiling temperature. Pressure drop in vapour lines and demisters is neglected.",
        "Condensate is not flashed to later effects and the feed is not preheated by condensate or vapour. Plants "
        "that do this get somewhat better economy than shown.",
        "Pure NaOH–water. Membrane caustic carries a few tens of ppm NaCl, which is negligible. Diaphragm-cell liquor "
        "(about 11 % NaOH with 15 % NaCl, which crystallises out) is not covered.",
        "Correlations fitted for 0–200 °C and up to about 70 % NaOH (80 % above 150 °C). Results flag any effect "
        "outside that range.",
    ),
    references=(
        "Olsson, Jernqvist & Aly, \"Thermophysical properties of aqueous NaOH–H₂O solutions at high "
        "concentrations\", Int. J. Thermophysics 18 (1997) 779–793: vapour pressure and enthalpy correlations.",
        "McCabe, Smith & Harriott, Unit Operations of Chemical Engineering, 7th ed., Ch. 16: Dühring and "
        "enthalpy–concentration charts for NaOH, multiple-effect calculation (Example 16.2 used as a check).",
        "Perry's Chemical Engineers' Handbook, 9th ed., Sec. 11 (evaporators).",
        "Wagner & Pruß, J. Phys. Chem. Ref. Data 31 (2002) 387: IAPWS-95 (via CoolProp).",
        "O'Brien, Bommaraju & Hine, Handbook of Chlor-Alkali Technology (Springer, 2005), Ch. 9: caustic evaporation.",
    ),
    solvable=("S", "W", "xF", "xP"),
)
