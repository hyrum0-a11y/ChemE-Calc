"""Everyday calculators: hand-checked values, and every variable solved back from the others."""

import math

import pytest

from chemecalc import CALCULATORS, CalcError, solve

G = 9.80665

# One full, consistent case per calculator: the first variable is computed from the others,
# then every solvable variable is solved back from the rest.
CASES = {
    "combined_gas": {"P1": (100, "kPa"), "V1": (2, "m**3"), "T1": (20, "degC"), "P2": (5, "barg"),
                     "V2": (None, "L"), "T2": (80, "degC")},
    "partial_pressure": {"p": (None, "kPa"), "y": (21, "percent"), "P": (30, "psig")},
    "gas_density": {"rho": (None, "kg/m**3"), "P": (2, "barg"), "M": (70.906, "g/mol"), "T": (30, "degC"),
                    "Z": (0.98, "dimensionless")},
    "compression": {"W": (None, "kW"), "mdot": (3600, "kg/h"), "T1": (25, "degC"), "P1": (1, "atm"),
                    "P2": (50, "psig"), "k": (1.4, "dimensionless"), "M": (28.965, "g/mol"), "eta": (75, "percent")},
    "pump_power": {"P": (None, "kW"), "rho": (1.2, "g/cm**3"), "Q": (200, "gal/min"), "H": (120, "ft"),
                   "eta": (65, "percent")},
    "pressure_head": {"dp": (None, "psi"), "rho": (1520, "kg/m**3"), "h": (6, "m")},
    "npsh": {"NPSHa": (None, "m"), "Ps": (0, "psig"), "Pv": (12.35, "kPa"), "z": (-1.5, "m"), "hf": (0.6, "m"),
             "rho": (983, "kg/m**3")},
    "valve_cv": {"Cv": (None, "dimensionless"), "Q": (25, "m**3/h"), "dp": (0.8, "bar"), "rho": (1.2, "g/cm**3")},
    "orifice": {"Q": (None, "m**3/h"), "Cd": (0.61, "dimensionless"), "d": (25, "mm"), "dp": (50, "kPa"),
                "rho": (998, "kg/m**3"), "D_pipe": (52.5, "mm")},
    "bernoulli": {"P1": (200, "kPa"), "v1": (1.5, "m/s"), "z1": (2, "m"), "P2": (None, "kPa"), "v2": (3, "m/s"),
                  "z2": (12, "m"), "hp": (30, "m"), "hL": (4, "m"), "rho": (1100, "kg/m**3")},
    "dilution": {"C1": (12, "mol/L"), "V1": (None, "mL"), "C2": (0.5, "mol/L"), "V2": (2, "L")},
    "dilution_mass": {"w1": (50, "percent"), "m1": (1000, "kg"), "w2": (32, "percent"), "m2": (None, "kg")},
    "concentration": {"C": (None, "mol/L"), "w": (32, "percent"), "rho": (1349, "kg/m**3"), "M": (39.997, "g/mol")},
    "mixing_temperature": {"Tm": (None, "degC"), "m1": (1000, "kg/h"), "cp1": (4.18, "kJ/(kg*K)"), "T1": (90, "degC"),
                           "m2": (3000, "kg/h"), "cp2": (3.3, "kJ/(kg*K)"), "T2": (15, "degC")},
    "ph": {"pH": (None, "dimensionless"), "c": (0.003, "mol/L"), "ion": (0, "OH"), "T": (40, "degC")},
    "antoine": {"P": (None, "kPa"), "T": (64, "degC"), "A": (8.0906, "dimensionless"),
                "B": (1588.136, "dimensionless"), "C": (240.34, "dimensionless")},
    "humidity": {"T": (30, "degC"), "RH": (60, "percent"), "Tdp": (None, "degC")},
    "tank_vertical": {"V": (None, "gal"), "D": (3, "m"), "h": (2.2, "m")},
    "tank_horizontal": {"V": (None, "m**3"), "D": (2.5, "m"), "L": (6, "m"), "h": (0.8, "m")},
    "tank_sphere": {"V": (None, "m**3"), "D": (10, "m"), "h": (3, "m")},
    "fill_time": {"t": (None, "min"), "V": (10000, "gal"), "Q": (150, "gal/min")},
    "drain_time": {"t": (None, "min"), "D": (2, "m"), "d": (50, "mm"), "Cd": (0.61, "dimensionless"),
                   "h1": (3, "m"), "h2": (0.5, "m")},
    "wall_conduction": {"Q": (None, "kW"), "k": (0.04, "W/(m*K)"), "A": (20, "m**2"), "dT": (150, "delta_degC"),
                        "L": (100, "mm")},
    "pipe_insulation": {"Q": (None, "W"), "Ti": (180, "degC"), "Ta": (20, "degC"), "Do": (114.3, "mm"),
                        "t": (50, "mm"), "k": (0.045, "W/(m*K)"), "h": (10, "W/(m**2*K)"), "L": (30, "m")},
    "energy_cost": {"C": (None, "USD/hr"), "P": (250, "hp"), "price": (0.08, "USD/kWh")},
    "material_cost": {"C": (None, "USD/day"), "mdot": (20, "t/h"), "price": (12, "USD/klb")},
}


def _split(case, calc):
    keys = {v.key for v in CALCULATORS[calc].variables}
    unknown = next(k for k, (val, _) in case.items() if val is None)
    inputs = {k: x for k, x in case.items() if k != unknown}
    return unknown, inputs, keys


@pytest.mark.parametrize("calc", CASES)
def test_every_variable_solves_back(calc):
    unknown, inputs, keys = _split(CASES[calc], calc)
    first = solve(calc, unknown, inputs, CASES[calc][unknown][1])
    full = inputs | {unknown: (first.value, first.unit)}
    solvable = CALCULATORS[calc].solvable or keys
    for key in solvable:
        rest = {k: x for k, x in full.items() if k != key}
        r = solve(calc, key, rest, full[key][1])
        assert r.value == pytest.approx(full[key][0], rel=1e-6, abs=1e-9), (calc, key)


def test_every_new_calculator_has_a_case():
    new = {"combined_gas", "partial_pressure", "gas_density", "compression", "pump_power", "pressure_head", "npsh",
           "valve_cv", "orifice", "bernoulli", "dilution", "dilution_mass", "concentration", "mixing_temperature",
           "ph", "antoine", "humidity", "tank_vertical", "tank_horizontal", "tank_sphere", "fill_time", "drain_time",
           "wall_conduction", "pipe_insulation", "energy_cost", "material_cost"}
    assert new <= set(CALCULATORS) and new == set(CASES)


# --- Hand checks ---------------------------------------------------------------------

def test_combined_gas_and_gauge_pressure():
    r = solve("combined_gas", "V2", {"P1": (100, "kPa"), "V1": (1, "m**3"), "T1": (300, "K"), "P2": (200, "kPa"),
                                     "T2": (600, "K")})
    assert r.value == pytest.approx(1.0)
    # 0 psig -> 14.696 psig doubles the absolute pressure at P_atm = 14.696 psia
    r = solve("combined_gas", "V2", {"P1": (0, "psig"), "V1": (1, "m**3"), "T1": (20, "degC"), "P2": (14.696, "psig"),
                                     "T2": (20, "degC"), "P_atm": (14.696, "psia")})
    assert r.value == pytest.approx(0.5)
    # result in a gauge unit subtracts the atmosphere again
    r = solve("combined_gas", "P2", {"P1": (0, "psig"), "V1": (2, "m**3"), "T1": (20, "degC"), "V2": (1, "m**3"),
                                     "T2": (20, "degC")}, "psig")
    assert r.value == pytest.approx(101325 / 6894.757293168361, rel=1e-9)
    with pytest.raises(CalcError, match="greater than zero"):
        solve("combined_gas", "V2", {"P1": (-20, "psig"), "V1": (1, "m**3"), "T1": (20, "degC"),
                                     "P2": (1, "atm"), "T2": (20, "degC")})


def test_partial_pressure_of_oxygen_in_air():
    r = solve("partial_pressure", "p", {"y": (20.95, "percent"), "P": (1, "atm")}, "kPa")
    assert r.value == pytest.approx(0.2095 * 101.325)


def test_air_density_at_normal_conditions():
    r = solve("gas_density", "rho", {"P": (1, "atm"), "M": (28.965, "g/mol"), "T": (0, "degC")})
    assert r.value == pytest.approx(101325 * 0.028965 / (8.314462618 * 273.15))
    assert r.extras["Molar volume Vm = Z·R·T/P"].startswith("22.41 L/mol")


def test_compression_power_and_outlet_temperature():
    inputs = {"mdot": (1, "kg/s"), "T1": (293.15, "K"), "P1": (100, "kPa"), "P2": (300, "kPa"),
              "k": (1.4, "dimensionless"), "M": (28.965, "g/mol"), "eta": (100, "percent")}
    r = solve("compression", "W", inputs, "W")
    assert r.value == pytest.approx(3.5 * 8.314462618 / 0.028965 * 293.15 * (3 ** (0.4 / 1.4) - 1))
    t2 = 293.15 * 3 ** (0.4 / 1.4)
    assert r.extras["Outlet temperature, actual"].startswith(f"{t2 - 273.15:.4g} °C")
    with pytest.raises(CalcError, match="above inlet"):
        solve("compression", "W", inputs | {"P2": (50, "kPa")})


def test_pump_power():
    r = solve("pump_power", "P", {"rho": (1000, "kg/m**3"), "Q": (100, "m**3/h"), "H": (50, "m"),
                                  "eta": (70, "percent")})
    assert r.value == pytest.approx(1000 * G * 100 / 3600 * 50 / 0.7 / 1000)
    # efficiency left out -> 70 % default
    r2 = solve("pump_power", "P", {"rho": (1000, "kg/m**3"), "Q": (100, "m**3/h"), "H": (50, "m")})
    assert r2.value == pytest.approx(r.value)


def test_pressure_head_of_water():
    assert solve("pressure_head", "dp", {"rho": (1000, "kg/m**3"), "h": (10, "m")}).value == pytest.approx(98.0665)


def test_npsh_available_and_margin():
    inputs = {"Ps": (101.325, "kPa"), "Pv": (2.339, "kPa"), "z": (2, "m"), "hf": (0.5, "m"), "rho": (998.2, "kg/m**3")}
    r = solve("npsh", "NPSHa", inputs | {"NPSHr": (3, "m")})
    assert r.value == pytest.approx((101325 - 2339) / (998.2 * G) + 1.5)
    assert "OK" in r.extras["Margin NPSHa − NPSHr"]
    assert "cavitation" in solve("npsh", "NPSHa", inputs | {"NPSHr": (11, "m")}).extras["Margin NPSHa − NPSHr"]


def test_valve_cv_definition():
    base = {"Cv": (10, "dimensionless"), "rho": (999.0, "kg/m**3")}
    assert solve("valve_cv", "Q", base | {"dp": (1, "psi")}, "gal/min").value == pytest.approx(10)
    assert solve("valve_cv", "Q", base | {"dp": (4, "psi")}, "gal/min").value == pytest.approx(20)
    r = solve("valve_cv", "Cv", {"Q": (1, "m**3/h"), "dp": (1, "bar"), "rho": (999.0, "kg/m**3")})
    assert r.value == pytest.approx(1.156, rel=1e-3)  # Kv = 1 -> Cv = 1.156


def test_orifice_with_and_without_pipe():
    d, dp, rho = 0.025, 50e3, 998
    ideal = 0.61 * math.pi / 4 * d ** 2 * math.sqrt(2 * dp / rho)
    base = {"Cd": (0.61, "dimensionless"), "d": (25, "mm"), "dp": (50, "kPa"), "rho": (998, "kg/m**3")}
    assert solve("orifice", "Q", base, "m**3/s").value == pytest.approx(ideal)
    r = solve("orifice", "Q", base | {"D_pipe": (50, "mm")}, "m**3/s")
    assert r.value == pytest.approx(ideal / math.sqrt(1 - 0.5 ** 4))
    with pytest.raises(CalcError, match="smaller than the pipe"):
        solve("orifice", "Q", base | {"D_pipe": (20, "mm")})


def test_bernoulli_torricelli_jet():
    r = solve("bernoulli", "v2", {"P1": (0, "psig"), "v1": (0, "m/s"), "z1": (5, "m"), "P2": (0, "psig"),
                                  "z2": (0, "m"), "rho": (1000, "kg/m**3")})
    assert r.value == pytest.approx(math.sqrt(2 * G * 5))
    with pytest.raises(CalcError, match="velocity"):
        solve("bernoulli", "v2", {"P1": (0, "psig"), "v1": (0, "m/s"), "z1": (0, "m"), "P2": (0, "psig"),
                                  "z2": (5, "m"), "rho": (1000, "kg/m**3")})


def test_dilutions():
    assert solve("dilution", "V1", {"C1": (12, "mol/L"), "C2": (1, "mol/L"), "V2": (1, "L")}, "mL").value == \
        pytest.approx(1000 / 12)
    r = solve("dilution_mass", "m2", {"w1": (50, "percent"), "m1": (100, "kg"), "w2": (32, "percent")})
    assert r.value == pytest.approx(156.25)
    assert r.extras["Water (solvent) to add m₂ − m₁"].startswith("56.25 kg")
    r = solve("dilution_mass", "m2", {"w1": (32, "percent"), "m1": (100, "kg"), "w2": (50, "percent")})
    assert r.extras["Water to evaporate (remove) m₂ − m₁"].startswith("36 kg")


def test_caustic_concentration():
    r = solve("concentration", "C", {"w": (32, "percent"), "rho": (1349, "kg/m**3"), "M": (39.997, "g/mol")})
    assert r.value == pytest.approx(0.32 * 1349 / 39.997)
    assert r.extras["Mass concentration w·ρ"].startswith("431.7 g/L")
    m = 0.32 / (0.68 * 0.039997)
    assert r.extras["Molality (per kg water)"] == f"{m:.4g} mol/kg"


def test_mixing_temperature():
    water = {"cp1": (4.18, "kJ/(kg*K)"), "cp2": (4.18, "kJ/(kg*K)")}
    r = solve("mixing_temperature", "Tm", water | {"m1": (1, "kg/s"), "T1": (20, "degC"), "m2": (1, "kg/s"),
                                                   "T2": (80, "degC")})
    assert r.value == pytest.approx(50)
    with pytest.raises(CalcError, match="between"):
        solve("mixing_temperature", "m2", water | {"m1": (1, "kg/s"), "T1": (20, "degC"), "T2": (80, "degC"),
                                                   "Tm": (90, "degC")})


def test_ph():
    assert solve("ph", "pH", {"c": (0.01, "mol/L"), "ion": (0, "H")}).value == pytest.approx(2)
    r = solve("ph", "pH", {"c": (0.01, "mol/L"), "ion": (0, "OH"), "T": (25, "degC")})
    assert r.value == pytest.approx(13.9947 - 2, abs=1e-3)
    assert r.extras["Same as a strong acid / base of"].startswith("0.4 g/L NaOH")
    assert solve("ph", "c", {"pH": (-0.5, "dimensionless")}, "mol/L").value == pytest.approx(10 ** 0.5)


def test_antoine_water_boils_at_100c_and_bases_agree():
    water = dict(CALCULATORS["antoine"].presets[0].values)
    r = solve("antoine", "T", water | {"P": (1, "atm")}, "degC")
    assert r.value == pytest.approx(100, abs=0.1)
    a, b, c = (water[k][0] for k in "ABC")
    bar_k = {"A": (a - math.log10(750.061683), "dimensionless"), "B": (b, "dimensionless"),
             "C": (c - 273.15, "dimensionless"), "basis": (0, "bar_K")}
    assert solve("antoine", "P", bar_k | {"T": (60, "degC")}).value == \
        pytest.approx(solve("antoine", "P", water | {"T": (60, "degC")}).value, rel=1e-6)


def test_antoine_presets_match_coolprop():
    import CoolProp.CoolProp as CP

    names = {"water": "Water", "chlorine": "Chlorine", "ammonia": "Ammonia", "ethanol": "Ethanol"}
    for p in CALCULATORS["antoine"].presets:
        if p.id in names:
            t = {"water": 50, "chlorine": 0, "ammonia": 0, "ethanol": 50}[p.id]
            r = solve("antoine", "P", dict(p.values) | {"T": (t, "degC")}, "Pa")
            assert r.value == pytest.approx(CP.PropsSI("P", "T", t + 273.15, "Q", 0, names[p.id]), rel=0.005), p.id


def test_humidity_dew_point():
    r = solve("humidity", "Tdp", {"T": (25, "degC"), "RH": (50, "percent")}, "degC")
    assert r.value == pytest.approx(13.86, abs=0.05)
    assert r.extras["Humidity ratio (per dry air)"].startswith("9.8")
    frost = solve("humidity", "Tdp", {"T": (0, "degC"), "RH": (30, "percent")})
    assert "frost" in frost.extras["Dew point"]
    with pytest.raises(CalcError, match="above the temperature"):
        solve("humidity", "RH", {"T": (10, "degC"), "Tdp": (20, "degC")})


def test_tank_volumes():
    assert solve("tank_vertical", "V", {"D": (2, "m"), "h": (1, "m")}).value == pytest.approx(math.pi)
    r = solve("tank_horizontal", "V", {"D": (2, "m"), "L": (5, "m"), "h": (1, "m"), "rho": (1000, "kg/m**3")})
    assert r.value == pytest.approx(math.pi * 5 / 2)
    assert r.extras["Percent full"] == "50 %"
    assert solve("tank_sphere", "V", {"D": (2, "m"), "h": (1, "m")}).value == pytest.approx(math.pi * 8 / 12)
    with pytest.raises(CalcError, match="above the top"):
        solve("tank_sphere", "V", {"D": (2, "m"), "h": (3, "m")})
    with pytest.raises(CalcError, match="more than the tank"):
        solve("tank_horizontal", "h", {"D": (2, "m"), "L": (5, "m"), "V": (100, "m**3")})


def test_fill_and_drain_times():
    assert solve("fill_time", "t", {"V": (10, "m**3"), "Q": (5, "m**3/h")}).value == pytest.approx(120)
    r = solve("drain_time", "t", {"D": (1, "m"), "d": (50, "mm"), "Cd": (0.61, "dimensionless"), "h1": (1, "m")}, "s")
    assert r.value == pytest.approx(400 / 0.61 * math.sqrt(2 / G))


def test_heat_loss():
    assert solve("wall_conduction", "Q", {"k": (0.04, "W/(m*K)"), "A": (1, "m**2"), "dT": (100, "delta_degC"),
                                          "L": (0.1, "m")}, "W").value == pytest.approx(40)
    r1, r2 = 0.1143 / 2, 0.1143 / 2 + 0.05
    q = 160 / (math.log(r2 / r1) / (2 * math.pi * 0.045) + 1 / (10 * 2 * math.pi * r2))
    r = solve("pipe_insulation", "Q", {k: x for k, x in CASES["pipe_insulation"].items() if k not in ("Q", "L")}
              | {"L": (1, "m")})
    assert r.value == pytest.approx(q)
    assert "saves" in r.extras["Bare pipe loss (same h), saving"]


def test_costs():
    r = solve("energy_cost", "C", {"P": (100, "kW"), "price": (0.1, "USD/kWh")})
    assert r.value == pytest.approx(10)
    assert r.extras["Cost"].endswith("$87,600/year")
    r = solve("energy_cost", "C", {"P": (100, "kW"), "price": (10, "cent/kWh"), "hours": (8000, "hr")})
    assert r.extras["Cost"].endswith("$80,000/year")
    r = solve("material_cost", "C", {"mdot": (1, "t/h"), "price": (500, "USD/t")})
    assert r.value == pytest.approx(500)
