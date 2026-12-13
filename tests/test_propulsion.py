"""Propulsion calculators, checked against hand calculations (g0 = 9.80665 m/s2)."""

import pytest

from chemecalc import CALCULATORS, CalcError, solve

G0 = 9.80665
THRUST_IN = {"F": (1802.60925, "kN"), "mdot": (514.49, "kg/s"), "ve": (4200, "m/s"), "Pe": (15, "kPa"),
             "Pa": (101.325, "kPa"), "Ae": (4.15, "m**2")}


def test_thrust_momentum_plus_pressure():
    inputs = {k: v for k, v in THRUST_IN.items() if k != "F"}
    r = solve("rocket_thrust", "F", inputs)
    assert r.unit == "kN"
    assert r.value == pytest.approx((514.49 * 4200 + (15e3 - 101325) * 4.15) / 1000, rel=1e-12)
    assert r.extras["Specific impulse Isp = c/g₀"] == f"{r.si_value / 514.49 / G0:.4g} s (from vₑ alone: 428.3 s)"
    assert r.extras["Nozzle"].startswith("Over-expanded")
    assert "may separate" in r.extras["Nozzle"]  # 15 < 0.4 * 101.3 kPa
    # same engine in vacuum: momentum + Pe*Ae
    assert r.extras["Same engine at sea level / in vacuum"].endswith(
        f"/ {(514.49 * 4200 + 15e3 * 4.15) / 1000:.4g} kN · {(514.49 * 4200 + 15e3 * 4.15) / G0:,.0f} kgf · "
        f"{(514.49 * 4200 + 15e3 * 4.15) / 4.4482216152605:,.0f} lbf")


def test_thrust_solves_every_variable():
    for key in THRUST_IN:
        inputs = {k: v for k, v in THRUST_IN.items() if k != key}
        r = solve("rocket_thrust", key, inputs, THRUST_IN[key][1])
        assert r.value == pytest.approx(THRUST_IN[key][0], rel=1e-9), key


def test_thrust_in_vacuum_and_force_units():
    r = solve("rocket_thrust", "F", {"mdot": (10, "kg/s"), "ve": (3000, "m/s"), "Pe": (50, "kPa"),
                                     "Pa": (0, "kPa"), "Ae": (0.2, "m**2")}, "lbf")
    assert r.value == pytest.approx((30000 + 10000) / 4.4482216152605, rel=1e-9)
    assert r.extras["Nozzle"].startswith("Under-expanded")
    kgf = solve("rocket_thrust", "F", {"mdot": (10, "kg/s"), "ve": (3000, "m/s"), "Pe": (1, "atm"),
                                       "Pa": (1, "atm"), "Ae": (0.2, "m**2")}, "kgf")
    assert kgf.value == pytest.approx(30000 / G0, rel=1e-12)
    assert kgf.extras["Nozzle"].startswith("Ideally expanded")


def test_thrust_rejects_impossible_inputs():
    base = {"mdot": (10, "kg/s"), "ve": (3000, "m/s"), "Pa": (101.325, "kPa"), "Ae": (0.2, "m**2")}
    with pytest.raises(CalcError, match="below zero"):
        solve("rocket_thrust", "F", base | {"Pe": (-5, "kPa")})
    with pytest.raises(CalcError, match="Pₑ = Pₐ"):
        solve("rocket_thrust", "Ae", {k: v for k, v in base.items() if k != "Ae"}
              | {"F": (30, "kN"), "Pe": (101.325, "kPa")})
    with pytest.raises(CalcError, match="positive"):  # pressure thrust alone exceeds F -> negative mdot
        solve("rocket_thrust", "mdot", {k: v for k, v in base.items() if k != "mdot"}
              | {"F": (1, "kN"), "Pe": (500, "kPa")})


def test_falcon9_liftoff_acceleration_in_g():
    calc = CALCULATORS["rocket_accel"]
    f9 = calc.presets[0]
    r = solve("rocket_accel", "a", dict(f9.values))
    assert r.unit == "g_0"
    # 9 x 845 kN / (549 t x g0) = 1.4125 g
    assert r.value == pytest.approx(9 * 845e3 / (549e3 * G0), rel=1e-4)
    assert r.extras["Thrust-to-weight ratio at sea level"].startswith("1.413 (> 1")
    assert r.extras["Net vertical acceleration at liftoff (a − g₀)"].startswith("0.4125 g")
    assert r.extras["Specific impulse Isp = c/g₀"].startswith("282 s")


def test_acceleration_solves_every_variable():
    base = {"a": (2.5, "g_0"), "m": (120, "t"), "N": (3, "dimensionless"), "mdot": (250, "kg/s"),
            "c": (3000, "m/s")}
    base["a"] = (3 * 250 * 3000 / 120e3 / G0, "g_0")
    for key in base:
        inputs = {k: v for k, v in base.items() if k != key}
        r = solve("rocket_accel", key, inputs, base[key][1])
        assert r.value == pytest.approx(base[key][0], rel=1e-9), key


def test_isp_unit_and_weak_thruster():
    # NSTAR: 92 mN on a 500 kg probe -> 1.876e-5 g
    nstar = next(p for p in CALCULATORS["rocket_accel"].presets if p.id == "nstar")
    r = solve("rocket_accel", "a", dict(nstar.values) | {"m": (500, "kg")}, "m/s**2")
    assert r.value == pytest.approx(0.092 / 500, rel=1e-4)
    assert r.extras["Thrust-to-weight ratio at sea level"].endswith("can't lift its own weight at sea level)")
    assert r.extras["Net vertical acceleration at liftoff (a − g₀)"].startswith("None")
    c = solve("rocket_accel", "c", {"a": (1, "g_0"), "m": (1, "kg"), "N": (1, "dimensionless"),
                                    "mdot": (1, "kg/s")}, "s_Isp")
    assert c.value == pytest.approx(1.0, rel=1e-12)  # a 1 kg rocket hovering on 1 kg/s needs Isp = 1 s


def test_engine_presets_reproduce_published_thrust():
    expected = {"merlin_sl": 845e3, "rs25_vac": 2279e3, "rl10_vac": 110.093e3, "spt100": 0.080}
    for p in CALCULATORS["rocket_accel"].presets:
        if p.id in expected:
            r = solve("rocket_accel", "a", dict(p.values) | {"m": (1, "kg")}, "m/s**2")
            assert r.value == pytest.approx(expected[p.id], rel=1e-4), p.id
