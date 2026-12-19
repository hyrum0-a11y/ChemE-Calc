"""Heat transfer calculators, checked against hand calculations and against each other."""

import math

import pytest

from chemecalc import CALCULATORS, CalcError, solve
from chemecalc.formulas.heat_exchangers import effectiveness, f_factor
from chemecalc.formulas.tube_side import friction_factor


def roundtrip(calc_id, full, extra=None, rel=1e-6):
    """Solve for each variable from the others and get its value back."""
    for key, (value, unit) in full.items():
        inputs = {k: x for k, x in full.items() if k != key} | (extra or {})
        r = solve(calc_id, key, inputs, unit)
        assert r.value == pytest.approx(value, rel=rel, abs=1e-9), (calc_id, key, extra)


# --- heat duty --------------------------------------------------------------------

def test_sensible_duty_and_units():
    r = solve("heat_duty", "Q", {"mdot": (3600, "kg/hr"), "cp": (4.18, "kJ/(kg*K)"), "dT": (10, "delta_degC")})
    assert r.unit == "kW" and r.value == pytest.approx(41.8)
    # 1 lb of water warmed 1 °F takes 1 Btu
    btu = solve("heat_duty", "Q", {"mdot": (1, "lb/hr"), "cp": (1, "Btu/(lb*delta_degF)"), "dT": (1, "delta_degF")},
                "Btu/hr")
    assert btu.value == pytest.approx(1, rel=1e-9)
    # ΔT in Δ°F: 18 Δ°F = 10 K
    r2 = solve("heat_duty", "dT", {"Q": (41.8, "kW"), "mdot": (1, "kg/s"), "cp": (4.18, "kJ/(kg*K)")}, "delta_degF")
    assert r2.value == pytest.approx(18)
    assert "TR" in r.extras["Heat duty"]
    roundtrip("heat_duty", {"Q": (2.5, "MMBtu/hr"), "mdot": (20000, "lb/hr"), "cp": (0.8, "Btu/(lb*delta_degF)"),
                            "dT": (156.25, "delta_degF")})


def test_latent_duty_steam_needed():
    calc = CALCULATORS["heat_duty_latent"]
    steam15 = next(p for p in calc.presets if p.id == "steam_15")
    r = solve("heat_duty_latent", "mdot", {"Q": (1000, "kW")} | dict(steam15.values), "kg/hr")
    assert r.value == pytest.approx(1000 / 2199.4 * 3600)
    roundtrip("heat_duty_latent", {"Q": (500, "kW"), "mdot": (0.5, "kg/s"), "lam": (1000, "kJ/kg")})


# --- LMTD -------------------------------------------------------------------------

BASE = {"Q": (500, "kW"), "U": (800, "W/(m**2*K)"), "Th_in": (150, "degC"), "Th_out": (90, "degC"),
        "Tc_in": (30, "degC"), "Tc_out": (100, "degC")}


def test_lmtd_counter_and_parallel_by_hand():
    lm_counter = (50 - 60) / math.log(50 / 60)
    r = solve("hx_lmtd", "A", BASE | {"arr": (0, "counter")})
    assert r.value == pytest.approx(500e3 / (800 * lm_counter))
    assert r.extras["F (LMTD correction)"].startswith("1.0000")
    with pytest.raises(CalcError, match="Co-current"):
        solve("hx_lmtd", "A", BASE | {"arr": (0, "parallel")})
    par = BASE | {"Tc_out": (80, "degC"), "arr": (0, "parallel")}
    lm_par = (120 - 10) / math.log(120 / 10)
    assert solve("hx_lmtd", "A", par).value == pytest.approx(500e3 / (800 * lm_par))


def test_f_factor_known_values():
    # R = 1, P = 0.5, one shell pass: F = √2·P/(1−P) / ln[(2 − P(2−√2))/(2 − P(2+√2))] = 0.80228
    assert f_factor(0.5, 1.0, 1) == pytest.approx(0.80228, abs=1e-5)
    # R ≠ 1 closed form (Bowman 1940), one shell
    p, r = 0.3, 2.0
    s = math.sqrt(r * r + 1)
    f = s * math.log((1 - p) / (1 - p * r)) / ((r - 1) * math.log((2 - p * (r + 1 - s)) / (2 - p * (r + 1 + s))))
    assert f_factor(p, r, 1) == pytest.approx(f, rel=1e-12)
    # more shells approach counter-flow
    assert f_factor(0.6, 0.8, 1) < f_factor(0.6, 0.8, 2) < f_factor(0.6, 0.8, 3) < 1


@pytest.mark.parametrize("arr", ["counter", "parallel", "shell1", "shell2", "shell3"])
def test_lmtd_agrees_with_entu(arr):
    """ε-NTU outlet temperatures fed into Q = U·A·F·LMTD must give the same Q."""
    ua, ch, cc, thi, tci = 13e3, 8.4e3, 12.54e3, 363.15, 293.15
    cmin, cmax = min(ch, cc), max(ch, cc)
    q = effectiveness(arr, ua / cmin, cmin / cmax) * cmin * (thi - tci)
    temps = {"Th_in": (thi, "K"), "Th_out": (thi - q / ch, "K"), "Tc_in": (tci, "K"), "Tc_out": (tci + q / cc, "K")}
    r = solve("hx_lmtd", "Q", temps | {"U": (ua, "W/(m**2*K)"), "A": (1, "m**2"), "arr": (0, arr)}, "W")
    assert r.value == pytest.approx(q, rel=1e-9)


@pytest.mark.parametrize("arr", ["counter", "shell1", "shell2"])
def test_lmtd_solves_every_variable(arr):
    a = solve("hx_lmtd", "A", BASE | {"arr": (0, arr)}).value
    roundtrip("hx_lmtd", BASE | {"A": (a, "m**2")}, {"arr": (0, arr)})


def test_lmtd_condensing_side_and_units():
    cond = {"Q": (1, "MMBtu/hr"), "U": (150, "Btu/(hr*ft**2*delta_degF)"), "Th_in": (250, "degF"),
            "Th_out": (250, "degF"), "Tc_in": (60, "degF"), "Tc_out": (180, "degF")}
    lm = (190 - 70) / math.log(190 / 70)  # °F
    for arr in ("counter", "parallel", "shell1"):
        r = solve("hx_lmtd", "A", cond | {"arr": (0, arr)}, "ft**2")
        assert r.value == pytest.approx(1e6 / (150 * lm), rel=1e-6), arr
    roundtrip("hx_lmtd", cond | {"A": (1e6 / (150 * lm), "ft**2")}, {"arr": (0, "shell2")})


def test_lmtd_rejects_impossible_temperatures():
    with pytest.raises(CalcError, match="more shell passes"):  # big cross: 1 shell can't do it
        solve("hx_lmtd", "A", BASE | {"Th_out": (60, "degC"), "Tc_out": (120, "degC"), "arr": (0, "shell1")})
    assert solve("hx_lmtd", "A", BASE | {"Th_out": (60, "degC"), "Tc_out": (120, "degC"), "arr": (0, "counter")})
    with pytest.raises(CalcError, match="must cool"):
        solve("hx_lmtd", "A", BASE | {"Th_out": (160, "degC")})
    with pytest.raises(CalcError, match="hotter"):
        solve("hx_lmtd", "A", BASE | {"Tc_out": (155, "degC")})


# --- ε-NTU ------------------------------------------------------------------------

NTU_IN = {"U": (800, "W/(m**2*K)"), "A": (20, "m**2"), "mh": (2, "kg/s"), "cph": (4.2, "kJ/(kg*K)"),
          "Th_in": (90, "degC"), "mc": (3, "kg/s"), "cpc": (4.18, "kJ/(kg*K)"), "Tc_in": (20, "degC")}


def test_effectiveness_limits():
    assert effectiveness("counter", 2.0, 1.0) == pytest.approx(2 / 3)
    assert effectiveness("parallel", 50, 1.0) == pytest.approx(0.5)
    for arr in ("counter", "parallel", "shell1", "shell2", "cross_unmixed", "cross_cmax_mixed", "cross_cmin_mixed"):
        assert effectiveness(arr, 1.5, 1e-12) == pytest.approx(1 - math.exp(-1.5)), arr
        assert effectiveness(arr, 1.5, 0.5) <= effectiveness("counter", 1.5, 0.5) + 1e-12, arr
    # Cmin mixed, by hand: 1 − exp(−(1 − e^{−Cr·N})/Cr)
    assert effectiveness("cross_cmin_mixed", 1, 0.5) == pytest.approx(1 - math.exp(-(1 - math.exp(-0.5)) / 0.5))


def test_entu_outlets_by_hand():
    r = solve("hx_entu", "Q", NTU_IN | {"arr": (0, "counter")})
    ch, cc = 2 * 4200, 3 * 4180
    ntu, cr = 16000 / ch, ch / cc
    e = math.exp(-ntu * (1 - cr))
    q = (1 - e) / (1 - cr * e) * ch * 70
    assert r.value == pytest.approx(q / 1000)
    assert r.extras["Hot outlet T_h,out"].startswith(f"{90 - q / ch:.4g} °C")
    assert r.extras["Cold outlet T_c,out"].startswith(f"{20 + q / cc:.4g} °C")
    assert "C_min is the hot stream" in r.extras["C_r = C_min/C_max"]


@pytest.mark.parametrize("arr", ["counter", "parallel", "shell1", "shell2", "cross_unmixed", "cross_cmax_mixed",
                                 "cross_cmin_mixed"])
def test_entu_solves_every_variable(arr):
    q = solve("hx_entu", "Q", NTU_IN | {"arr": (0, arr)}).value
    roundtrip("hx_entu", NTU_IN | {"Q": (q, "kW")}, {"arr": (0, arr)})


def test_entu_duty_beyond_reach():
    inputs = {k: x for k, x in NTU_IN.items() if k != "A"} | {"Q": (400, "kW"), "arr": (0, "parallel")}
    with pytest.raises(CalcError, match="tops out"):
        solve("hx_entu", "A", inputs)


# --- overall U --------------------------------------------------------------------

U_IN = {"ho": (5000, "W/(m**2*K)"), "hi": (3000, "W/(m**2*K)"), "Rfo": (0.0002, "m**2*K/W"),
        "Rfi": (0.00035, "m**2*K/W"), "kw": (21, "W/(m*K)"), "Do": (19.05, "mm"), "Di": (15.75, "mm")}


def test_overall_u_by_hand():
    do, di = 0.01905, 0.01575
    inv = 1 / 5000 + 0.0002 + do * math.log(do / di) / 42 + 0.00035 * do / di + do / (di * 3000)
    r = solve("hx_overall_u", "U", U_IN)
    assert r.value == pytest.approx(1 / inv)
    clean = inv - 0.0002 - 0.00035 * do / di
    assert r.extras["U clean (no fouling)"].startswith(f"{1 / clean:.4g} W")
    assert r.extras["Controlling resistance"].startswith("Inside fouling")
    btu = solve("hx_overall_u", "U", U_IN, "Btu/(hr*ft**2*delta_degF)")
    assert btu.value == pytest.approx(1 / inv / 5.678263, rel=1e-6)


def test_overall_u_solves_every_variable():
    u = solve("hx_overall_u", "U", U_IN).value
    roundtrip("hx_overall_u", U_IN | {"U": (u, "W/(m**2*K)")})


def test_overall_u_fouling_backed_out_and_errors():
    clean = {k: x for k, x in U_IN.items()} | {"Rfo": (0, "m**2*K/W"), "Rfi": (0, "m**2*K/W")}
    u = solve("hx_overall_u", "U", clean).value
    r = solve("hx_overall_u", "Rfo", {k: x for k, x in clean.items() if k != "Rfo"} | {"U": (u, "W/(m**2*K)")})
    assert r.value == pytest.approx(0, abs=1e-12)
    with pytest.raises(CalcError, match="more than 1/U"):
        solve("hx_overall_u", "hi", {k: x for k, x in U_IN.items() if k != "hi"} | {"U": (5000, "W/(m**2*K)")})
    with pytest.raises(CalcError, match="smaller"):
        solve("hx_overall_u", "U", U_IN | {"Di": (20, "mm")})


# --- film coefficient -------------------------------------------------------------

WATER = {"v": (1.5, "m/s"), "D": (15.75, "mm"), "rho": (997, "kg/m**3"), "mu": (0.89, "cP"),
         "cp": (4.18, "kJ/(kg*K)"), "k": (0.607, "W/(m*K)")}


def test_film_dittus_boelter_and_gnielinski_by_hand():
    re = 997 * 1.5 * 0.01575 / 0.89e-3
    pr = 4180 * 0.89e-3 / 0.607
    db = solve("hx_film_tube", "h", WATER | {"corr": (0, "db_heat")})
    assert db.value == pytest.approx(0.023 * re ** 0.8 * pr ** 0.4 * 0.607 / 0.01575)
    cool = solve("hx_film_tube", "h", WATER | {"corr": (0, "db_cool")})
    assert cool.value == pytest.approx(0.023 * re ** 0.8 * pr ** 0.3 * 0.607 / 0.01575)
    f = (0.790 * math.log(re) - 1.64) ** -2
    nu = (f / 8) * (re - 1000) * pr / (1 + 12.7 * math.sqrt(f / 8) * (pr ** (2 / 3) - 1))
    g = solve("hx_film_tube", "h", WATER | {"corr": (0, "gnielinski")})
    assert g.value == pytest.approx(nu * 0.607 / 0.01575)
    assert g.extras["Re"] == f"{re:,.0f} (turbulent)"
    assert "Check" not in g.extras
    # default correlation is Gnielinski
    assert solve("hx_film_tube", "h", WATER).value == pytest.approx(g.value)


def test_film_laminar_and_warnings():
    slow = WATER | {"v": (0.05, "m/s")}
    r = solve("hx_film_tube", "h", slow)
    assert r.value == pytest.approx(3.66 * 0.607 / 0.01575)
    assert "Laminar" in r.extras["Check"]
    db = solve("hx_film_tube", "h", WATER | {"v": (0.5, "m/s"), "corr": (0, "db_heat")})
    assert "Gnielinski" in db.extras["Check"]


@pytest.mark.parametrize("corr", ["gnielinski", "db_heat"])
def test_film_solves_every_variable(corr):
    h = solve("hx_film_tube", "h", WATER | {"corr": (0, corr)}).value
    roundtrip("hx_film_tube", WATER | {"h": (h, "W/(m**2*K)")}, {"corr": (0, corr)})


# --- pressure drop ----------------------------------------------------------------

PIPE = {"L": (12, "m"), "v": (1.5, "m/s"), "D": (15.75, "mm"), "rho": (997, "kg/m**3"), "mu": (0.89, "cP"),
        "eps": (0.045, "mm")}


def test_friction_factor_values():
    assert friction_factor(1000, 0) == pytest.approx(0.064)
    # Colebrook, smooth, Re = 1e5: 0.01799 (Moody chart / exact solution)
    assert friction_factor(1e5, 0) == pytest.approx(0.017990, abs=2e-5)
    # fully rough: 1/√f = −2 log10(ε/3.7D)
    assert friction_factor(1e12, 0.01) == pytest.approx((-2 * math.log10(0.01 / 3.7)) ** -2, rel=1e-4)
    f = friction_factor(5e4, 0.001)
    assert 1 / math.sqrt(f) == pytest.approx(-2 * math.log10(0.001 / 3.7 + 2.51 / (5e4 * math.sqrt(f))), rel=1e-12)


def test_pressure_drop_laminar_is_hagen_poiseuille():
    oil = PIPE | {"mu": (100, "cP"), "v": (0.5, "m/s")}
    r = solve("pressure_drop", "dP", oil, "Pa")
    assert r.value == pytest.approx(32 * 0.1 * 12 * 0.5 / 0.01575 ** 2)
    assert "laminar" in r.extras["Re"]


def test_pressure_drop_solves_every_variable():
    dp = solve("pressure_drop", "dP", PIPE).value
    roundtrip("pressure_drop", PIPE | {"dP": (dp, "kPa")})


def test_pressure_drop_roughness_errors():
    smooth = solve("pressure_drop", "dP", PIPE | {"eps": (0, "mm")}).value
    with pytest.raises(CalcError, match="smooth pipe"):
        solve("pressure_drop", "eps", {k: x for k, x in PIPE.items() if k != "eps"} | {"dP": (smooth * 0.9, "kPa")})
    with pytest.raises(CalcError, match="negative"):
        solve("pressure_drop", "dP", PIPE | {"eps": (-1, "mm")})


def test_heat_transfer_section_in_api():
    from fastapi.testclient import TestClient

    from app.main import app

    calcs = {c["id"]: c for c in TestClient(app).get("/api/calculators").json()}
    ht = [c for c in calcs.values() if c["category"] == "Heat transfer"]
    assert len(ht) == 9  # incl. wall conduction and pipe insulation
    assert calcs["hx_lmtd"]["conditions_label"] == "Exchanger"
    assert [v["property"] for v in calcs["hx_film_tube"]["variables"] if v["property"]] == [
        "density", "viscosity", "cp", "conductivity"]
