"""Caustic multiple-effect evaporator and the NaOH-water correlations behind it.

Checked against McCabe, Smith & Harriott, Unit Operations, Example 16.2 and the NaOH
enthalpy-concentration and Duhring charts (Figs. 16.7-16.8), plus balances closing exactly.
"""

import CoolProp.CoolProp as CP
import pytest

from chemecalc import CalcError, naoh, solve
from chemecalc.formulas.evaporator import design

BTU_LB = 2.326  # kJ/kg per Btu/lb
LBH = 0.45359237 / 3600  # kg/s per lb/h
PSI = 6894.757
U_US = "Btu/(hour*ft**2*delta_degF)"

PLANT = {"W": (100, "short_ton/day"), "xF": (32, "percent"), "xP": (50, "percent"),
         "n_eff": (0, "3"), "feed": (0, "backward"), "P_steam": (150, "psig"), "P_atm": (14.696, "psia"),
         "P_last": (2, "psia"), "T_feed": (185, "degF"), "U": (350, U_US)}


def f_to_c(f):
    return (f - 32) / 1.8


def p_water(T):
    return CP.PropsSI("P", "T", T + 273.15, "Q", 0, "Water")


def h_water(T):
    return CP.PropsSI("H", "T", T + 273.15, "Q", 0, "Water") / 1000


# --- NaOH-water correlations ------------------------------------------------------------

def test_pure_water_limit_matches_steam_tables():
    for T in (25, 60, 100, 150):
        p_iapws = CP.PropsSI("P", "T", T + 273.15, "Q", 0, "Water")
        assert naoh.vapour_pressure(0.0, T) == pytest.approx(p_iapws, rel=0.01)  # Olsson as published
        assert naoh.vapour_pressure(0.0, T, p_water) == pytest.approx(p_iapws, rel=1e-12)
        assert naoh.vapour_pressure(0.5, T, p_water) / p_iapws == pytest.approx(naoh.water_activity(0.5, T))
        assert naoh.enthalpy(0.0, T, h_water(T)) == pytest.approx(h_water(T), abs=1e-9)


def test_enthalpy_matches_mccabe_chart():
    # McCabe Example 16.2 reads 55 Btu/lb (20 %, 100 F) and 221 Btu/lb (50 %, 197 F), water at 32 F = 0
    assert naoh.enthalpy(0.20, f_to_c(100), h_water(f_to_c(100))) / BTU_LB == pytest.approx(55, abs=3)
    assert naoh.enthalpy(0.50, f_to_c(197), h_water(f_to_c(197))) / BTU_LB == pytest.approx(221, abs=3)


def test_heat_of_dilution_is_included():
    # Mixing 50 % caustic with water at 25 C releases heat: the mix lies below the straight line
    h50, hw = naoh.enthalpy(0.5, 25, h_water(25)), h_water(25)
    assert naoh.enthalpy(0.32, 25, h_water(25)) < (0.32 / 0.5) * h50 + (1 - 0.32 / 0.5) * hw - 20


def test_boiling_point_elevation_matches_duhring():
    # McCabe: 50 % NaOH at 100 mmHg (water boils at 124.7 F) boils at 197 F; within the chart's reading
    assert naoh.boiling_point(0.5, 100 * 133.322387, p_water) * 1.8 + 32 == pytest.approx(197, abs=4)
    # 50 % at 1 atm boils near 143-146 C (O'Brien et al.; OxyChem caustic handbook)
    assert 141 < naoh.boiling_point(0.5, 101325, p_water) < 148
    assert naoh.boiling_point(0.32, 101325, p_water) == pytest.approx(119, abs=2)
    assert naoh.boiling_point(0.0, 101325, p_water) == pytest.approx(99.974, abs=1e-3)  # ITS-90


def test_range_flags():
    assert naoh.in_range(0.5, 150) and naoh.in_range(0.5, 150, for_enthalpy=True)
    assert not naoh.in_range(0.6, 40)
    with pytest.raises(CalcError):
        naoh.vapour_pressure(0.9, 100)


# --- Single effect: McCabe Example 16.2 ----------------------------------------------------

def mccabe(**over):
    inputs = {"W": (4000, "lb/h"), "xF": (20, "percent"), "xP": (50, "percent"), "n_eff": (0, "1"),
              "feed": (0, "forward"), "P_steam": (20, "psig"), "P_atm": (14.696, "psia"),
              "P_last": (100, "mmHg"), "T_feed": (100, "degF"), "U": (250, U_US)}
    return inputs | over


def test_mccabe_example_single_effect():
    # 20,000 lb/h of 20 % NaOH to 50 %, 20 psig steam, 100 mmHg, feed 100 F, U = 250.
    # Book: steam about 15,400 lb/h, economy 0.78, area 933 ft2 (its Duhring BPE is 3.5 F higher than here)
    r = solve("naoh_evaporator", "S", mccabe(), "lb/h")
    assert r.value == pytest.approx(15400, rel=0.01)
    assert r.extras["Steam economy"].startswith(("0.78", "0.779"))
    assert r.extras["Feed solution"].startswith("9072 kg/h · 20,000 lb/h")
    d = design(4000 * LBH, 0.2, 0.5, (20 + 14.696) * PSI, 100 * 133.322387, f_to_c(100), 1, "forward",
               [250 * 5.678263])
    assert d.area / 0.3048 ** 2 == pytest.approx(933, rel=0.08)
    assert d.effects[0].T * 1.8 + 32 == pytest.approx(197, abs=4)


# --- Multiple effects -------------------------------------------------------------------------

def balances(feed, n=3, U=None):
    P_s, P_n, T_F, W = 164.696 * PSI, 2 * PSI, f_to_c(185), 1.0
    d = design(W, 0.32, 0.5, P_s, P_n, T_F, n, feed, U)
    return d, P_s, T_F


@pytest.mark.parametrize("feed", ["backward", "forward"])
@pytest.mark.parametrize("n", [1, 2, 3])
def test_mass_and_energy_balances_close(feed, n):
    d, P_s, T_F = balances(feed, n)
    assert d.F == pytest.approx(1 / 0.32) and d.product == pytest.approx(1 / 0.5)
    assert d.evaporated == pytest.approx(d.F - d.product, rel=1e-12)
    last = d.effects[d.order[-1]]
    assert last.x == pytest.approx(0.5, rel=1e-9)
    # Overall: steam heat + feed enthalpy = product + condensates of effects 1..n-1 + last vapour
    lam = (CP.PropsSI("H", "P", P_s, "Q", 1, "Water") - CP.PropsSI("H", "P", P_s, "Q", 0, "Water")) / 1000
    h_in = d.S * lam + d.F * naoh.enthalpy(0.32, T_F, h_water(T_F))
    h_out = d.product * naoh.enthalpy(0.5, last.T, h_water(last.T))
    for e in d.effects:
        h_out += e.V * CP.PropsSI("H", "P", e.P, "Q", 0, "Water") / 1000
    h_out += d.condenser / 1000
    assert h_in == pytest.approx(h_out, rel=1e-6)
    # each effect's vapour pressure falls and its liquor boils above water by its BPE
    assert all(a.P > b.P for a, b in zip(d.effects, d.effects[1:]))
    assert all(e.bpe > 10 and e.dT > 0 for e in d.effects)
    assert d.effects[-1].P == pytest.approx(2 * PSI, rel=1e-6)


def test_equal_area_with_different_u():
    U = [1500.0, 2000.0, 2500.0]
    d, _, _ = balances("backward", 3, U)
    areas = [e.Q / (e.U * e.dT) for e in d.effects]
    assert max(areas) / min(areas) == pytest.approx(1, abs=1e-6)
    assert d.area == pytest.approx(areas[0], rel=1e-6)


def test_more_effects_save_steam():
    s = [balances("backward", n)[0].S for n in (1, 2, 3)]
    assert s[0] > s[1] > s[2]


def test_backward_feed_path():
    d, _, _ = balances("backward")
    assert d.order == [2, 1, 0]
    assert d.effects[0].x == pytest.approx(0.5) and d.effects[2].x < d.effects[1].x < 0.5
    f, _, _ = balances("forward")
    assert f.order == [0, 1, 2] and f.effects[2].x == pytest.approx(0.5)


def test_plant_case_and_text():
    r = solve("naoh_evaporator", "S", PLANT, "lb/h")
    # 100 short ton/day NaOH (100 %), 32 -> 50 %, triple effect: roughly 0.8-0.9 t steam per t NaOH
    assert 0.75 < r.si_value / (100 * 907.18474 / 86400) < 0.95
    assert r.extras["Liquor path"] == "effect 3 → effect 2 → effect 1 → product"
    assert "Effect 1 (steam)" in r.extras and "Effect 3" in r.extras
    assert "short ton/day" in r.extras["Product solution"]
    assert "Caution" not in r.extras
    assert r.extras["Heating area, each effect"].endswith("ft²)")


def test_solves_each_solvable_variable():
    s = solve("naoh_evaporator", "S", PLANT, "kg/h")
    base = {k: v for k, v in PLANT.items()} | {"S": (s.value, "kg/h")}
    for key, unit, want in (("W", "short_ton/day", 100), ("xF", "percent", 32), ("xP", "percent", 50)):
        inputs = {k: v for k, v in base.items() if k != key}
        assert solve("naoh_evaporator", key, inputs, unit).value == pytest.approx(want, rel=1e-5), key


def test_without_u_gives_no_area():
    r = solve("naoh_evaporator", "S", {k: v for k, v in PLANT.items() if k != "U"})
    assert "Heating area, each effect" not in r.extras


def test_errors():
    with pytest.raises(CalcError, match="driving force"):
        solve("naoh_evaporator", "S", PLANT | {"n_eff": (0, "4")})
    with pytest.raises(CalcError, match="higher than the feed"):
        solve("naoh_evaporator", "S", PLANT | {"xP": (30, "percent")})
    with pytest.raises(CalcError, match="live steam pressure"):
        solve("naoh_evaporator", "S", {k: v for k, v in PLANT.items() if k != "P_steam"})
    with pytest.raises(CalcError, match="below the steam pressure"):
        solve("naoh_evaporator", "S", PLANT | {"P_last": (200, "psia")})
    with pytest.raises(CalcError, match="Choose|choose"):
        solve("naoh_evaporator", "S", PLANT | {"n_eff": (0, "7")})


def test_api_lists_solvable_and_legend(client):
    c = next(x for x in client.get("/api/calculators").json() if x["id"] == "naoh_evaporator")
    assert c["solvable"] == ["S", "W", "xF", "xP"]
    assert c["conditions_label"] == "Evaporator conditions"
    assert c["category"] == "Electrolysis"
    r = client.post("/api/calculators/naoh_evaporator/solve", json={
        "solve_for": "S", "inputs": {k: {"value": v, "unit": u} for k, (v, u) in PLANT.items()},
        "output_unit": "lb/h"})
    assert r.status_code == 200, r.text
    assert r.json()["unit"] == "lb/h"


# --- Brine-heated stage between effect 3 and effect 2 ------------------------------------------

BRINE = {"m_brine": (70, "t/h"), "T_brine_in": (190, "degF"), "T_brine_out": (180, "degF"),
         "cp_brine": (3.45, "kJ/(kg*K)"), "U_brine": (250, U_US)}


def brine_design(feed="backward", P=None):
    from chemecalc.formulas.evaporator import Brine
    b = Brine(flow=70000 / 3600, T_in=f_to_c(190), T_out=f_to_c(180), cp=3450.0, U=1420.0, P=P)
    P_s, P_n, T_F = 164.696 * PSI, 2 * PSI, f_to_c(185)
    W = 100 * 907.18474 / 86400
    return design(W, 0.32, 0.5, P_s, P_n, T_F, 3, feed, [1987.0] * 3, b), P_s, T_F, W


def test_brine_stage_sits_between_effect_3_and_2():
    d, *_ = brine_design()
    b = d.brine
    assert (b.after, b.before) == (3, 2)
    assert d.effects[2].x < b.x < d.effects[1].x  # liquor gets stronger: effect 3 -> brine stage -> effect 2
    assert b.L == pytest.approx(d.effects[2].L - b.V)
    assert b.Q == pytest.approx(70000 / 3600 * 3450 * 10 / 1.8)
    assert b.P == pytest.approx(2 * PSI)  # shares the last effect's condenser by default
    assert b.T < f_to_c(180) and b.bpe > 15
    assert b.area == pytest.approx(b.Q / (1420 * b.lmtd))
    low, *_ = brine_design(P=1.5 * PSI)  # its own, lower pressure: boils colder, bigger LMTD
    assert low.brine.P == pytest.approx(1.5 * PSI) and low.brine.T < b.T and low.brine.area < b.area


def test_brine_stage_balances_close():
    d, P_s, T_F, W = brine_design()
    b = d.brine
    assert d.evaporated == pytest.approx(d.F - d.product, rel=1e-12)
    lam = (CP.PropsSI("H", "P", P_s, "Q", 1, "Water") - CP.PropsSI("H", "P", P_s, "Q", 0, "Water")) / 1000
    h_in = d.S * lam + b.Q / 1000 + d.F * naoh.enthalpy(0.32, T_F, h_water(T_F))
    last = d.effects[0]
    h_out = d.product * naoh.enthalpy(0.5, last.T, h_water(last.T)) + d.condenser / 1000
    for e in d.effects:
        h_out += e.V * CP.PropsSI("H", "P", e.P, "Q", 0, "Water") / 1000
    h_out += b.V * CP.PropsSI("H", "P", b.P, "Q", 0, "Water") / 1000
    assert h_in == pytest.approx(h_out, rel=1e-6)
    # the stage's own balance: brine heat + liquor in = liquor out + its superheated vapour
    e3 = d.effects[2]
    h_v = CP.PropsSI("H", "T", b.T + 273.15, "P", b.P, "Water") / 1000
    lhs = b.Q / 1000 + e3.L * naoh.enthalpy(e3.x, e3.T, h_water(e3.T))
    rhs = b.L * naoh.enthalpy(b.x, b.T, h_water(b.T)) + b.V * h_v
    assert lhs == pytest.approx(rhs, rel=1e-6)


def test_brine_stage_saves_steam_and_reports_it():
    r = solve("naoh_evaporator", "S", PLANT | BRINE, "kg/h")
    r0 = solve("naoh_evaporator", "S", PLANT, "kg/h")
    assert r.value < r0.value
    assert r.extras["Liquor path"] == "effect 3 → brine-heated stage → effect 2 → effect 1 → product"
    assert "Brine-heated stage (between effect 3 and effect 2)" in r.extras
    assert r.extras["Steam saved by the brine stage"].endswith(f"of {r0.value:.4g} kg/h without it")
    assert "Condenser duty (last effect's vapour + brine stage's)" in r.extras


def test_brine_stage_solves_throughput_and_concentration():
    s = solve("naoh_evaporator", "S", PLANT | BRINE, "kg/h").value
    for key, unit, want in (("W", "short_ton/day", 100), ("xP", "percent", 50)):
        inputs = {k: v for k, v in (PLANT | BRINE | {"S": (s, "kg/h")}).items() if k != key}
        assert solve("naoh_evaporator", key, inputs, unit).value == pytest.approx(want, rel=1e-5), key


def test_brine_stage_errors():
    with pytest.raises(CalcError, match="can't heat it"):  # brine leaves colder than the caustic boils
        solve("naoh_evaporator", "S", PLANT | BRINE | {"T_brine_out": (160, "degF")})
    with pytest.raises(CalcError, match="colder than it enters"):
        solve("naoh_evaporator", "S", PLANT | BRINE | {"T_brine_out": (200, "degF")})
    with pytest.raises(CalcError, match="brine"):  # far too much brine heat for 1 ton/day
        solve("naoh_evaporator", "S", PLANT | BRINE | {"W": (1, "short_ton/day")})
