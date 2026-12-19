"""Electrolysis calculators, checked against hand calculations (F = 96485.332 C/mol)."""

import pytest

from chemecalc import CALCULATORS, solve

CL2 = {"M": (70.906, "g/mol"), "z": (2, "dimensionless")}
F = 96485.33212


def test_faraday_one_kiloamp_hour_of_chlorine():
    r = solve("faraday", "m", {"I": (1, "kA"), "t": (1, "h"), "eff": (100, "percent"), **CL2}, "kg")
    assert r.value == pytest.approx(1000 * 3600 / (2 * F) * 0.070906, rel=1e-9)  # 1.3228 kg
    assert r.value == pytest.approx(1.3228, abs=1e-4)
    # chlor-alkali balance per kg Cl2: 1.128 NaOH, 0.0284 H2, 1.648 NaCl, 0.508 H2O
    assert r.extras["NaOH (100 % basis)"] == "1.492 kg"
    assert r.extras["H₂"] == "0.03761 kg"
    assert r.extras["NaCl consumed"] == "2.181 kg"
    assert r.extras["H₂O consumed (reaction)"] == "0.6722 kg"
    # real Cl2 at 0 degC, 1 atm: Z = 0.983, so 0.411 Nm3 instead of the ideal 0.418
    assert r.extras["Cl₂ standard volume (dry)"].startswith("0.4111 Nm³ at 0 °C, 1 atm")


def test_faraday_solves_every_variable():
    base = {"m": (1, "t"), "I": (33.1567, "kA"), "t": (1, "day"), "eff": (95, "percent"), **CL2}
    for key in base:
        inputs = {k: v for k, v in base.items() if k != key}
        unit = base[key][1]
        r = solve("faraday", key, inputs, unit)
        assert r.value == pytest.approx(base[key][0], rel=1e-4), key


def test_current_for_one_tonne_per_day():
    # I = m z F / (M t eff) = 1e6 g * 2 * F / (70.906 g/mol * 86400 s * 0.95)
    r = solve("faraday", "I", {"m": (1, "t"), "t": (1, "day"), "eff": (95, "percent"), **CL2}, "kA")
    assert r.value == pytest.approx(1e6 * 2 * F / (70.906 * 86400 * 0.95) / 1000, rel=1e-9)  # 33.16 kA


def test_production_rate_cell_room():
    # 100 cells x 15 kA at 96 %
    r = solve("production_rate", "mdot", {"I": (15, "kA"), "N": (100, "dimensionless"), "eff": (96, "percent"), **CL2})
    assert r.unit == "t/day"
    assert r.value == pytest.approx(0.96 * 15000 * 100 / (2 * F) * 0.070906 * 86400 / 1000, rel=1e-9)  # 45.72
    assert r.extras["NaOH (100 % basis)"] == "51.58 t/day (metric) · 56.85 short ton/day"
    assert r.extras["Cl₂ standard flow (dry)"].startswith("591.9 Nm³/h at 0 °C, 1 atm · 369.3 SCFM at 60 °F")
    assert r.extras["Cl₂ actual flow"] == "Enter operating temperature and pressure below"
    n = solve("production_rate", "N", {"mdot": (45.716, "t/day"), "I": (15, "kA"), "eff": (96, "percent"), **CL2})
    assert n.value == pytest.approx(100, rel=1e-4)


def test_specific_energy():
    r = solve("specific_energy", "w", {"V": (3.0, "V"), "eff": (96, "percent"), **CL2})
    assert r.unit == "kWh/t"
    assert r.value == pytest.approx(2 * F * 3.0 / (0.070906 * 0.96) / 3600, rel=1e-9)  # 2362 kWh/t
    assert r.extras["Per ton NaOH co-product"] == "2,094 kWh/t (metric) · 1,900 kWh/short ton"
    v = solve("specific_energy", "V", {"w": (2362.4, "kWh/t"), "eff": (96, "percent"), **CL2})
    assert v.value == pytest.approx(3.0, rel=1e-4)


def test_current_density():
    assert solve("current_density", "A", {"I": (15, "kA"), "j": (5, "kA/m**2")}).value == pytest.approx(3.0)
    j = solve("current_density", "j", {"I": (1, "A"), "A": (1, "cm**2")}, "kA/m**2")
    assert j.value == pytest.approx(10.0)


def test_other_products_have_no_chlor_alkali_balance():
    o2 = solve("faraday", "m", {"I": (1, "kA"), "t": (1, "h"), "eff": (100, "percent"),
                                "M": (31.998, "g/mol"), "z": (4, "dimensionless")}, "kg")
    assert o2.value == pytest.approx(0.29847, rel=1e-4)
    assert "NaOH (100 % basis)" not in o2.extras and "O₂ standard volume (dry)" in o2.extras
    cu = solve("faraday", "m", {"I": (10, "A"), "t": (1, "h"), "eff": (100, "percent"),
                                "M": (63.546, "g/mol"), "z": (2, "dimensionless")}, "g")
    assert cu.value == pytest.approx(11.855, rel=1e-3)
    assert cu.extras == {}


def test_presets_and_units_are_valid():
    from chemecalc.units import ureg

    for calc in CALCULATORS.values():
        dims = {v.key: v.dimension for v in calc.variables} | {c.key: c.dimension for c in calc.conditions}
        choices = {c.key: c.units for c in calc.conditions if c.dimension is None}
        for p in calc.presets:  # a preset may also fill conditions (e.g. gas moles ν, Antoine units)
            for k, (val, unit) in p.values.items():
                if k in choices:
                    assert unit in choices[k], (calc.id, p.id, k)
                    continue
                assert dims.get(k), (calc.id, p.id, k)
                assert ureg(unit).dimensionality == ureg(dims[k]).dimensionality
    assert CALCULATORS["faraday"].presets[0].id == "cl2"


def test_bad_efficiency():
    from chemecalc import CalcError

    with pytest.raises(CalcError, match="greater than zero"):
        solve("faraday", "m", {"I": (1, "kA"), "t": (1, "h"), "eff": (0, "percent"), **CL2})


def test_short_tons():
    base = {"I": (15, "kA"), "N": (100, "dimensionless"), "eff": (96, "percent"), **CL2}
    metric = solve("production_rate", "mdot", base, "t/day").value
    short = solve("production_rate", "mdot", base, "short_ton/day")
    assert short.unit == "short_ton/day"
    assert short.value == pytest.approx(metric * 1000 / 907.18474, rel=1e-12)  # 50.39 short ton/day
    inputs = {k: v for k, v in base.items() if k != "N"} | {"mdot": (short.value, "short_ton/day")}
    n = solve("production_rate", "N", inputs)
    assert n.value == pytest.approx(100, rel=1e-9)
    # Faraday: 1 short ton of Cl2 per day needs 0.90718 times the current for 1 t/day
    i_t = solve("faraday", "I", {"m": (1, "t"), "t": (1, "day"), "eff": (95, "percent"), **CL2}).value
    i_st = solve("faraday", "I", {"m": (1, "short_ton"), "t": (1, "day"), "eff": (95, "percent"), **CL2}).value
    assert i_st / i_t == pytest.approx(0.90718474, rel=1e-12)
    w = solve("specific_energy", "w", {"V": (3.0, "V"), "eff": (96, "percent"), **CL2}, "kWh/short_ton")
    assert w.value == pytest.approx(2362.4 * 0.90718474, rel=1e-4)
