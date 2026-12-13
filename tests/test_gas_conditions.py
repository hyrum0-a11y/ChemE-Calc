"""Gas volumes at standard and operating conditions (electrolysis calculators)."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from chemecalc import CalcError, gas, solve
from chemecalc.solver import _conditions
from chemecalc.formulas.electrolysis import CONDITIONS

F = 96485.33212
R = 8.314462618
CL2 = {"M": (70.906, "g/mol"), "z": (2, "dimensionless")}
ROOM = {"I": (15, "kA"), "N": (100, "dimensionless"), "eff": (96, "percent"), **CL2}  # 100 cells x 15 kA
N_CL2 = 0.96 * 15000 * 100 / (2 * F)  # mol/s
PSI = 6894.757293168
T_100F = (100 - 32) / 1.8 + 273.15
P_9PSIG = 9 * PSI + 101325


def _num(text: str) -> float:
    return float(text.split()[0].replace(",", ""))


def test_cl2_compressibility_matches_handbook_density():
    # Normal density of Cl2 is 3.214 kg/m3 (0 degC, 1 atm); ideal gas would give 3.164.
    z = gas.z_factor("Cl₂", 273.15, 101325)
    assert z == pytest.approx(0.983, abs=0.002)
    assert 0.070906 * 101325 / (z * R * 273.15) == pytest.approx(3.214, rel=0.003)
    # Virial check (Pitzer-Abbott, Tc 416.9 K, Pc 79.91 bar, w 0.069) at 9 psig, 100 F: Z ~ 0.982
    tr, pr = T_100F / 416.9, P_9PSIG / 79.91e5
    b = 0.083 - 0.422 / tr ** 1.6 + 0.069 * (0.139 - 0.172 / tr ** 4.2)
    assert gas.z_factor("Cl₂", T_100F, P_9PSIG) == pytest.approx(1 + b * pr / tr, abs=0.002)


def test_standard_flow_states_are_named_and_real():
    r = solve("production_rate", "mdot", ROOM)
    line = r.extras["Cl₂ standard flow (dry)"]
    z_n = gas.z_factor("Cl₂", 273.15, 101325)
    z_s = gas.z_factor("Cl₂", gas.SCF[0], 101325)
    assert _num(line) == pytest.approx(N_CL2 * z_n * R * 273.15 / 101325 * 3600, rel=1e-3)
    scfm = N_CL2 * z_s * R * gas.SCF[0] / 101325 / 0.3048 ** 3 * 60
    assert _num(line.split("· ")[1]) == pytest.approx(scfm, rel=1e-3)
    assert "0 °C, 1 atm" in line and "60 °F, 14.696 psia" in line


def test_actual_flow_at_9_psig_and_100_F():
    r = solve("production_rate", "mdot", {**ROOM, "T_op": (100, "degF"), "P_op": (9, "psig")})
    z = gas.z_factor("Cl₂", T_100F, P_9PSIG)
    m3h = N_CL2 * z * R * T_100F / P_9PSIG * 3600
    line = r.extras["Cl₂ actual flow"]
    assert _num(line) == pytest.approx(m3h, rel=1e-3)
    assert _num(line.split("· ")[1]) == pytest.approx(m3h / 0.3048 ** 3 / 60, rel=1e-3)  # ACFM
    assert "23.7 psia" in line and "dry" in line
    # about 0.71 x the normal volume, as estimated by hand
    assert _num(line) / _num(r.extras["Cl₂ standard flow (dry)"]) == pytest.approx(0.706, abs=0.002)
    assert r.extras["Cl₂ compressibility Z"].startswith("0.982")


def test_gauge_equals_absolute_and_uses_local_atmosphere():
    a = solve("production_rate", "mdot", {**ROOM, "T_op": (100, "degF"), "P_op": (9, "psig")})
    b = solve("production_rate", "mdot", {**ROOM, "T_op": (100, "degF"), "P_op": (23.696, "psia")})
    assert _num(a.extras["Cl₂ actual flow"]) == pytest.approx(_num(b.extras["Cl₂ actual flow"]), rel=1e-4)
    assert _conditions(CONDITIONS, {"P_op": (9, "psig")})["P_op"] == pytest.approx(P_9PSIG)
    assert _conditions(CONDITIONS, {"P_op": (1, "barg")})["P_op"] == pytest.approx(201325)
    # at altitude (12.2 psia) the same gauge reading is a lower absolute pressure
    alt = _conditions(CONDITIONS, {"P_op": (9, "psig"), "P_atm": (12.2, "psia")})
    assert alt["P_op"] == pytest.approx(21.2 * PSI)
    with pytest.raises(CalcError, match="greater than zero"):
        _conditions(CONDITIONS, {"P_op": (-20, "psig")})
    with pytest.raises(CalcError, match="choose one of"):
        _conditions(CONDITIONS, {"wet": (0, "soggy")})


def test_wet_gas_adds_water_vapour():
    psat = gas.water_vapour_pressure(T_100F)
    assert psat == pytest.approx(6550, rel=0.003)  # steam tables: 0.9505 psia at 100 F
    for wet, aw in (("water", 1.0), ("brine", 0.865)):
        r = solve("production_rate", "mdot", {**ROOM, "T_op": (100, "degF"), "P_op": (9, "psig"), "wet": (0, wet)})
        pw = aw * psat
        pg = P_9PSIG - pw
        z = gas.z_factor("Cl₂", T_100F, pg)
        assert _num(r.extras["Cl₂ actual flow"]) == pytest.approx(N_CL2 * z * R * T_100F / pg * 3600, rel=1e-3)
        water = r.extras["Water vapour carried"]
        assert _num(water) == pytest.approx(pw / P_9PSIG * 100, rel=2e-3)
        assert _num(water.split("· ")[1]) == pytest.approx(N_CL2 * pw / pg * 0.018015 * 3600, rel=2e-3)
    # hot cell gas (185 F) is about 30 % water vapour
    hot = solve("production_rate", "mdot", {**ROOM, "T_op": (185, "degF"), "P_op": (9, "psig"), "wet": (0, "water")})
    assert 33 < _num(hot.extras["Water vapour carried"]) < 36


def test_impossible_states_keep_the_main_result():
    boil = solve("production_rate", "mdot", {**ROOM, "T_op": (120, "degC"), "P_op": (0, "psig"), "wet": (0, "water")})
    assert boil.value == pytest.approx(45.72, rel=1e-3)
    assert boil.extras["Cl₂ actual flow"].startswith("Water would boil")
    liquid = solve("production_rate", "mdot", {**ROOM, "T_op": (0, "degC"), "P_op": (10, "bar")})
    assert "not a gas" in liquid.extras["Cl₂ actual flow"]


def test_faraday_amount_gives_volumes_not_flows():
    r = solve("faraday", "m", {"I": (1, "kA"), "t": (1, "h"), "eff": (100, "percent"), **CL2,
                               "T_op": (25, "degC"), "P_op": (1, "atm")})
    assert "Nm³ at" in r.extras["Cl₂ standard volume (dry)"]
    assert " ACF at 25 °C" in r.extras["Cl₂ actual volume"]


def test_h2_uses_its_own_z():
    r = solve("production_rate", "mdot", {"I": (15, "kA"), "N": (100, "dimensionless"), "eff": (96, "percent"),
                                          "M": (2.01588, "g/mol"), "z": (2, "dimensionless")})
    assert "Z = 1.0006" in r.extras["H₂ standard flow (dry)"]


def test_api_lists_conditions_and_saves_them():
    c = TestClient(app, base_url="https://testserver")
    calcs = {x["id"]: x for x in c.get("/api/calculators").json()}
    conds = {x["key"]: x for x in calcs["production_rate"]["conditions"]}
    assert set(conds) == {"T_op", "P_op", "P_atm", "wet"}
    assert conds["P_atm"]["default"] == {"value": 14.696, "unit": "psia"}
    assert conds["wet"]["kind"] == "choice" and "brine" in conds["wet"]["labels"]
    assert "psig" in conds["P_op"]["units"]
    body = {"solve_for": "mdot", "inputs": {k: {"value": v[0], "unit": v[1]} for k, v in ROOM.items()}}
    body["inputs"] |= {"T_op": {"value": 100, "unit": "degF"}, "P_op": {"value": 9, "unit": "psig"}}
    r = c.post("/api/calculators/production_rate/solve", json=body)
    assert r.status_code == 200 and "23.7 psia" in r.json()["extras"]["Cl₂ actual flow"]
    bad = c.post("/api/calculators/production_rate/solve", json={**body, "inputs": {**body["inputs"],
                                                                                   "P_op": {"value": 9, "unit": "kg"}}})
    assert bad.status_code == 422
