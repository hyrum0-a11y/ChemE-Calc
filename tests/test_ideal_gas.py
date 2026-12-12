import pytest

from chemecalc import CalcError, solve

R = 8.314462618


def test_molar_volume_at_stp():
    r = solve("ideal_gas", "V", {"P": (1, "atm"), "n": (1, "mol"), "T": (0, "degC")}, "L")
    assert r.value == pytest.approx(22.414, rel=1e-4)


@pytest.mark.parametrize(
    "key,expected",
    [("P", 101.325), ("V", 0.0224139695), ("n", 1.0), ("T", 273.15)],
)
def test_solve_each_variable(key, expected):
    known = {"P": (101.325, "kPa"), "V": (0.0224139695, "m**3"), "n": (1, "mol"), "T": (273.15, "K")}
    inputs = {k: v for k, v in known.items() if k != key}
    r = solve("ideal_gas", key, inputs)
    assert r.value == pytest.approx(expected, rel=1e-6)


def test_temperature_output_in_celsius_and_fahrenheit():
    inputs = {"P": (1, "atm"), "V": (22.41396954, "L"), "n": (1, "mol")}
    assert solve("ideal_gas", "T", inputs, "degC").value == pytest.approx(0, abs=1e-4)
    assert solve("ideal_gas", "T", inputs, "degF").value == pytest.approx(32, abs=1e-3)


def test_negative_celsius_is_fine():
    r = solve("ideal_gas", "P", {"V": (1, "m**3"), "n": (1, "mol"), "T": (-40, "degC")}, "Pa")
    assert r.value == pytest.approx(R * 233.15)


def test_imperial():
    # 1 lb-mol at 60 degF and 14.696 psi occupies ~379.5 ft^3
    r = solve("ideal_gas", "V", {"P": (14.696, "psi"), "n": (1, "lb_mol"), "T": (60, "degF")}, "ft**3")
    assert r.value == pytest.approx(379.5, rel=1e-3)


def test_below_absolute_zero_rejected():
    with pytest.raises(CalcError, match="greater than zero"):
        solve("ideal_gas", "P", {"V": (1, "m**3"), "n": (1, "mol"), "T": (-300, "degC")})


def test_bad_output_unit():
    with pytest.raises(CalcError, match="Can't express"):
        solve("ideal_gas", "P", {"V": (1, "m**3"), "n": (1, "mol"), "T": (300, "K")}, "m")


def test_unknown_calculator_and_variable():
    with pytest.raises(CalcError):
        solve("nope", "P", {})
    with pytest.raises(CalcError):
        solve("ideal_gas", "Z", {})
