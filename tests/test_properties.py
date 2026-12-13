import pytest

from chemecalc import CalcError
from chemecalc.properties import PROPERTIES, lookup, substances


def val(r, key):
    return r["properties"][key]["value"]


def test_substance_list():
    subs = substances()
    ids = [s["id"] for s in subs]
    assert ids[0] == "Water"
    assert {"Air", "Nitrogen", "CarbonDioxide", "Ammonia", "Ethanol", "n-Propane"} <= set(ids)
    assert len(ids) == len(set(ids)) > 100


# Reference values: IAPWS-95 / NIST Webbook steam tables
def test_liquid_water_25C_1atm():
    r = lookup("Water", "tp", T=(25, "degC"), P=(1, "atm"),
               units={"viscosity": "Pa*s", "cp": "kJ/(kg*K)", "density": "kg/m**3"})
    assert r["phase"] == "liquid"
    assert val(r, "density") == pytest.approx(997.05, abs=0.01)
    assert val(r, "viscosity") == pytest.approx(8.900e-4, rel=1e-3)
    assert val(r, "cp") == pytest.approx(4.1813, rel=1e-3)
    assert val(r, "conductivity") == pytest.approx(0.6065, rel=2e-3)
    assert val(r, "p_sat") == pytest.approx(3.1699, rel=1e-3)  # kPa
    assert val(r, "t_sat") == pytest.approx(99.97, abs=0.01)  # degC at 1 atm


def test_water_temperature_sweep_density():
    expected = {4: 999.97, 20: 998.21, 50: 988.03, 80: 971.79}  # kg/m3 at 1 atm
    for t, rho in expected.items():
        assert val(lookup("Water", T=(t, "degC"), P=(101.325, "kPa")), "density") == pytest.approx(rho, abs=0.02)


def test_superheated_steam_and_high_pressure():
    r = lookup("Water", "tp", T=(200, "degC"), P=(1, "bar"))
    assert r["phase"] == "gas"
    assert val(r, "enthalpy") == pytest.approx(2875.5, abs=1)  # kJ/kg
    r = lookup("Water", "tp", T=(100, "degC"), P=(10, "MPa"))
    assert r["phase"] == "liquid"  # compressed liquid
    r = lookup("Water", "tp", T=(400, "degC"), P=(30, "MPa"))
    assert "supercritical" in r["phase"]


def test_saturated_water():
    liq = lookup("Water", "sat_p", P=(1, "atm"), phase="liquid")
    vap = lookup("Water", "sat_p", P=(1, "atm"), phase="vapor")
    assert liq["T"]["value"] == pytest.approx(373.124, abs=0.01)
    assert val(liq, "enthalpy") == pytest.approx(419.1, abs=0.5)
    assert val(vap, "enthalpy") - val(liq, "enthalpy") == pytest.approx(2256.4, abs=1)  # latent heat
    assert val(liq, "surface_tension") == pytest.approx(58.9, abs=0.2)  # mN/m
    sat = lookup("Water", "sat_t", T=(212, "degF"), phase="vapor", units={"density": "lbm/ft**3"})
    assert sat["phase"] == "saturated vapor"
    assert val(sat, "density") == pytest.approx(0.0373, abs=2e-4)


def test_other_fluids():
    air = lookup("Air", T=(25, "degC"), P=(1, "atm"))
    assert val(air, "density") == pytest.approx(1.184, abs=0.002)
    assert val(air, "viscosity") == pytest.approx(0.01845, rel=5e-3)  # mPa*s
    etoh = lookup("Ethanol", T=(20, "degC"), P=(1, "atm"))
    assert etoh["phase"] == "liquid" and val(etoh, "density") == pytest.approx(789, abs=1)
    co2 = lookup("CarbonDioxide", T=(0, "degC"), P=(1, "atm"), units={"molar_mass": "g/mol"})
    assert val(co2, "molar_mass") == pytest.approx(44.01, abs=0.01)


def test_missing_model_gives_none_not_error():
    r = lookup("Acetone", T=(25, "degC"), P=(1, "atm"))
    assert r["properties"]["viscosity"]["value"] is None
    assert val(r, "density") == pytest.approx(784.7, abs=0.5)


def test_every_property_unit_is_valid():
    from chemecalc.units import ureg

    for p in PROPERTIES:
        for u in p.units:
            assert ureg(u).dimensionality == ureg(p.si_unit).dimensionality, (p.key, u)


@pytest.mark.parametrize("kwargs, msg", [
    ({"substance": "Unobtainium"}, "Unknown substance"),
    ({"substance": "Water", "P": (1, "atm")}, "Missing input: Temperature"),
    ({"substance": "Water", "T": (25, "degC"), "P": (1, "m")}, "not a unit"),
    ({"substance": "Water", "T": (-300, "degC"), "P": (1, "atm")}, "greater than zero"),
    ({"substance": "Water", "T": (-10, "degC"), "P": (1, "atm")}, "solid"),
    ({"substance": "Water", "mode": "sat_t", "T": (400, "degC")}, "no saturated state"),
    ({"substance": "Water", "mode": "sat_t", "T": (50, "degC"), "phase": "steam"}, "phase must be"),
])
def test_bad_input(kwargs, msg):
    with pytest.raises(CalcError, match=msg):
        lookup(**kwargs)


def test_extrapolation_warning():
    r = lookup("Water", T=(3000, "K"), P=(1, "atm"))
    assert any("extrapolated" in w for w in r["warnings"])
    assert lookup("Water", T=(25, "degC"), P=(1, "atm"))["warnings"] == []


def test_api(client):
    subs = client.get("/api/substances").json()
    assert subs["substances"][0]["id"] == "Water" and "degC" in subs["t_units"]
    r = client.post("/api/properties", json={
        "substance": "Water", "T": {"value": 25, "unit": "degC"}, "P": {"value": 1, "unit": "atm"},
        "units": {"density": "lbm/ft**3"}})
    assert r.status_code == 200
    assert r.json()["properties"]["density"]["value"] == pytest.approx(62.243, abs=0.01)
    bad = client.post("/api/properties", json={"substance": "Water", "mode": "sat_t", "T": {"value": 500, "unit": "degC"}})
    assert bad.status_code == 422
    calcs = {c["id"]: c for c in client.get("/api/calculators").json()}
    links = {v["key"]: v["property"] for v in calcs["reynolds"]["variables"]}
    assert links["rho"] == "density" and links["mu"] == "viscosity" and links["v"] is None


def test_state_is_returned_as_properties():
    r = lookup("Water", "sat_p", P=(1, "atm"), phase="liquid", units={"temperature": "degC", "pressure": "kPa"})
    assert val(r, "temperature") == pytest.approx(99.97, abs=0.01)
    assert val(r, "pressure") == pytest.approx(101.325, abs=1e-3)


def test_calculator_links_point_at_real_properties():
    from chemecalc import CALCULATORS
    from chemecalc.properties import PROPS
    from chemecalc.units import ureg

    linked = 0
    for calc in CALCULATORS.values():
        for v in calc.variables:
            if v.property:
                linked += 1
                p = PROPS[v.property]
                assert ureg(p.si_unit).dimensionality == ureg(v.dimension).dimensionality, (calc.id, v.key)
    assert linked >= 4  # Reynolds rho, mu; ideal gas P, T
