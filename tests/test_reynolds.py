import pytest

from chemecalc import CalcError, solve

WATER = {"rho": (998.2, "kg/m**3"), "v": (2.0, "m/s"), "D": (0.05, "m"), "mu": (1.002, "mPa*s")}
RE = 998.2 * 2.0 * 0.05 / 1.002e-3


def test_solve_re():
    r = solve("reynolds", "Re", WATER)
    assert r.value == pytest.approx(RE)
    assert r.extras["regime"] == "turbulent"


@pytest.mark.parametrize("key", ["rho", "v", "D", "mu"])
def test_round_trip_every_variable(key):
    inputs = {k: v for k, v in WATER.items() if k != key}
    inputs["Re"] = (RE, "")
    value, unit = WATER[key]
    r = solve("reynolds", key, inputs, unit)
    assert r.value == pytest.approx(value)


def test_mixed_imperial_units():
    # Same water flow in US units should give the same Re.
    r = solve(
        "reynolds",
        "Re",
        {"rho": (62.316, "lbm/ft**3"), "v": (6.5617, "ft/s"), "D": (1.9685, "in"), "mu": (1.002, "cP")},
    )
    assert r.value == pytest.approx(RE, rel=1e-3)


@pytest.mark.parametrize("re,regime", [(1000, "laminar"), (3000, "transitional"), (10000, "turbulent")])
def test_regimes(re, regime):
    r = solve("reynolds", "v", {"Re": (re, ""), "rho": (1000, "kg/m**3"), "D": (0.1, "m"), "mu": (1, "cP")})
    assert r.extras["regime"] == regime


def test_wrong_dimension_rejected():
    bad = dict(WATER, D=(5, "kg"))
    with pytest.raises(CalcError, match="not a unit"):
        solve("reynolds", "Re", bad)


def test_unknown_unit_rejected():
    with pytest.raises(CalcError, match="unknown unit"):
        solve("reynolds", "Re", dict(WATER, v=(1, "furlongs_per_blarg")))


def test_non_positive_rejected():
    with pytest.raises(CalcError, match="greater than zero"):
        solve("reynolds", "Re", dict(WATER, mu=(0, "Pa*s")))


def test_missing_input():
    inputs = {k: v for k, v in WATER.items() if k != "D"}
    with pytest.raises(CalcError, match="Missing input"):
        solve("reynolds", "Re", inputs)
