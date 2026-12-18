"""Redox cell voltage (Nernst), checked against hand calculations."""

import math

import pytest

from chemecalc import CALCULATORS, CalcError, naoh, solve
from chemecalc.gas import water_vapour_pressure

F, R, T0 = 96485.33212, 8.314462618, 298.15
CALC = CALCULATORS["redox_cell"]
CHLOR_ALL = dict(CALC.presets[0].values)  # chlor-alkali, applied by default (with brine and caustic)
CHLOR = {k: v for k, v in CHLOR_ALL.items() if k not in ("c_NaCl", "w_NaOH")}  # standard activities


def preset(id_):
    return dict(next(p for p in CALC.presets if p.id == id_).values)


def test_chlor_alkali_standard_voltage_and_thermoneutral():
    r = solve("redox_cell", "E", CHLOR | {"T": (25, "degC")})
    assert r.unit == "V"
    assert r.value == pytest.approx(-0.8277 - 1.35827, abs=1e-9)  # −2.186 V
    assert r.extras["Cell type"].startswith("Electrolysis (non-spontaneous): needs at least 2.186 V")
    # ΔH = −nF(E° − T0·dE/dT), dE/dT = +0.412 mV/K -> 2.309 V
    assert r.extras["Thermoneutral voltage ΔH/nF"].startswith(f"{2.18597 + T0 * 0.412e-3:.4g} V")
    assert r.extras["ΔG of the reaction"].startswith(f"{2 * F * 2.18597 / 1000:.5g} kJ")


def test_chlor_alkali_hot_pressurised_by_hand():
    T = 363.15
    inputs = CHLOR | {"T": (90, "degC"), "Q": (0.5, "dimensionless"), "P_cat": (2, "bar"), "P_an": (1.5, "bar")}
    r = solve("redox_cell", "E", inputs)
    e_t = -2.18597 + 0.412e-3 * (T - T0) + 112.1 / (2 * F) * ((T - T0) - T * math.log(T / T0))
    e = e_t - R * T / (2 * F) * (math.log(0.5) + math.log(2) + math.log(1.5))
    assert r.value == pytest.approx(e, abs=1e-9)
    assert "ΔCp° -3.8" in r.extras["E°cell at 90 °C"] or "ΔCp° −3.8" in r.extras["E°cell at 90 °C"]
    assert r.extras["Gas pressure term"].startswith(f"{-R * T / (2 * F) * math.log(3) * 1000:+.4g} mV")


def test_gauge_and_wet_chlor_alkali():
    T = 363.15
    inputs = CHLOR | {"T": (90, "degC"), "P_cat": (9, "psig"), "P_an": (9, "psig"), "P_atm": (14.696, "psia"),
                      "wet": (0, "chloralkali")}
    r = solve("redox_cell", "E", inputs)
    P = (9 + 14.696) * 6894.757293168
    psat = water_vapour_pressure(T)
    p_an = P - 0.865 * psat
    p_cat = P - naoh.water_activity(0.32, 90) * psat
    dry = solve("redox_cell", "E", {k: v for k, v in inputs.items() if k != "wet"
                                    and not k.startswith("P_")}).value  # 1 bar (Q = 1)
    assert r.value == pytest.approx(dry - R * T / (2 * F) * math.log(p_an / 1e5 * p_cat / 1e5), abs=1e-6)
    assert "water vapour" in r.extras["Gas pressure term"]


def test_solves_every_variable():
    base = CHLOR | {"T": (90, "degC"), "Q": (0.3, "dimensionless"), "P_cat": (9, "psig"), "P_an": (8, "psig"),
                    "wet": (0, "chloralkali")}
    E = solve("redox_cell", "E", base).value
    for key in CALC.solvable:
        if key == "E":
            continue
        inputs = {k: v for k, v in (base | {"E": (E, "V")}).items() if k != key}
        r = solve("redox_cell", key, inputs, base[key][1])
        assert r.value == pytest.approx(base[key][0], rel=1e-7, abs=1e-9), key


def test_fuel_cell_pressure_raises_voltage_and_efficiency():
    fc = preset("fuel_cell")
    r1 = solve("redox_cell", "E", fc | {"T": (25, "degC")})
    assert r1.value == pytest.approx(1.229, abs=1e-12)
    assert r1.extras["Cell type"].startswith("Galvanic")
    assert r1.extras["Thermal voltage −ΔH/nF"].startswith("1.481 V; highest possible efficiency ΔG/ΔH = 83 %")
    r2 = solve("redox_cell", "E", fc | {"T": (25, "degC"), "P_cat": (2, "bar"), "P_an": (2, "bar")})
    # ν = −½ O₂, −1 H₂: E rises by (RT/2F)·1.5·ln 2
    assert r2.value - r1.value == pytest.approx(R * T0 / (2 * F) * 1.5 * math.log(2), rel=1e-9)


def test_water_electrolysis_and_units():
    r = solve("redox_cell", "E", preset("water_pem") | {"T": (176, "degF")}, "mV")  # 80 °C
    assert r.value == pytest.approx((-1.229 + 0.846e-3 * (353.15 - T0)
                                     + 31.8 / (2 * F) * (353.15 - T0 - 353.15 * math.log(353.15 / T0))) * 1000,
                                    rel=1e-6)
    alk = solve("redox_cell", "E", preset("water_alk") | {"T": (25, "degC")})
    assert alk.value == pytest.approx(-1.229, abs=1e-9)  # same overall reaction


def test_temperature_coefficient_alone_without_dcp():
    d = preset("daniell")
    assert d["dCp"] == (0, "J/mol/K")
    r = solve("redox_cell", "E", d | {"T": (50, "degC")})
    assert r.value == pytest.approx(0.3419 + 0.7618 + (0.011 - 0.119) * 1e-3 * 25, abs=1e-9)


def test_bad_inputs():
    with pytest.raises(CalcError, match="no gas moles"):
        solve("redox_cell", "E", preset("daniell") | {"T": (25, "degC"), "P_cat": (2, "bar")})
    with pytest.raises(CalcError, match="25 °C"):
        solve("redox_cell", "dEdT", {k: v for k, v in CHLOR.items() if k != "dEdT"}
              | {"T": (25, "degC"), "E": (-2.2, "V")})
    with pytest.raises(CalcError, match="boil"):
        solve("redox_cell", "E", CHLOR | {"T": (99, "degC"), "P_cat": (0, "psig"), "P_an": (-10, "psig"),
                                          "wet": (0, "water")})
    with pytest.raises(CalcError, match="greater than zero"):
        solve("redox_cell", "E", CHLOR | {"T": (25, "degC"), "Q": (0, "dimensionless")})


def test_brine_and_caustic_activities_by_hand():
    from chemecalc import brine

    T = 363.15
    assert CHLOR_ALL["c_NaCl"] == (200.0, "g/L") and CHLOR_ALL["w_NaOH"] == (32.0, "percent")
    r = solve("redox_cell", "E", CHLOR_ALL | {"T": (90, "degC")})
    plain = solve("redox_cell", "E", CHLOR | {"T": (90, "degC")}).value
    m_cl, m_oh = brine.nacl_molality(200), brine.naoh_molality(0.32)
    g_cl, _ = brine.nacl(m_cl, T)
    g_oh, aw = brine.naoh_gamma(m_oh, T), naoh.water_activity(0.32, 90)
    q = (g_oh * m_oh) ** 4 / ((g_cl * m_cl) ** 4 * aw ** 2)
    assert r.value == pytest.approx(plain - R * T / (2 * F) * math.log(q), abs=1e-9)
    assert -2.34 < r.value < -2.31  # about 160 mV beyond standard activities
    line = r.extras["Brine and caustic activities"]
    assert "Na⁺ crossing the membrane" in line and "a_w = 0.865" in line


def test_activity_models_against_published_values():
    from chemecalc import brine

    # Hamer & Wu 1972, NaCl at 25 °C (Pitzer reproduces within 0.4 %)
    for m, g in ((1.0, 0.657), (3.0, 0.714), (4.0, 0.783), (5.0, 0.874), (6.0, 0.986)):
        assert brine.nacl(m, T0)[0] == pytest.approx(g, rel=4e-3), m
    # NaOH at 25 °C goes through the Hamer & Wu table
    for m, g in ((2, 0.714), (10, 3.258), (12, 5.241)):
        assert brine.naoh_gamma(m, T0) == pytest.approx(g, rel=1e-9)
    assert brine.a_phi(T0) == pytest.approx(0.3915, rel=2e-3)
    # 200 g/L brine: 3.68 mol/kg, water activity 0.865 (Robinson & Stokes, as used for wet Cl₂)
    m = brine.nacl_molality(200)
    assert m == pytest.approx(3.68, abs=0.01)
    assert brine.nacl(m, T0)[1] == pytest.approx(0.865, abs=0.002)
    # strong caustic's γ± falls with temperature (large heat of dilution)
    assert brine.naoh_gamma(11.76, 363.15) < 0.5 * brine.naoh_gamma(11.76, T0)


def test_odc_and_strengths_outside_chlor_alkali():
    odc = preset("odc")
    assert "c_NaCl" in odc
    base = odc | {"T": (90, "degC")}
    E = solve("redox_cell", "E", base).value
    for key in ("E_cat", "E_an", "T"):
        inputs = {k: v for k, v in (base | {"E": (E, "V")}).items() if k != key}
        assert solve("redox_cell", key, inputs, base[key][1]).value == pytest.approx(base[key][0], abs=1e-7), key
    r = solve("redox_cell", "E", preset("water_alk") | {"T": (25, "degC"), "c_NaCl": (200, "g/L"),
                                                       "w_NaOH": (32, "percent")})
    assert r.value == pytest.approx(-1.229, abs=1e-9)
    assert r.extras["Brine and caustic activities"].startswith("Not used")
    with pytest.raises(CalcError, match="both"):
        solve("redox_cell", "E", CHLOR | {"T": (25, "degC"), "c_NaCl": (200, "g/L")})
    with pytest.raises(CalcError, match="0–100 °C"):
        solve("redox_cell", "E", CHLOR_ALL | {"T": (120, "degC")})
