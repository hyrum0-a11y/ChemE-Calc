import pytest

from chemecalc import solutions as S
from chemecalc.errors import CalcError
from chemecalc.flow import velocity


def props(solute, conc, unit="percent", t=20.0, P=None):
    r = S.lookup(solute, (conc, unit), (t, "degC"), P)
    return r, {k: v["si_value"] for k, v in r["properties"].items()}


# Handbook values (CRC / Perry's / OxyChem caustic handbook) at 20 degC unless noted.
@pytest.mark.parametrize("solute,w,t,rho,tol", [
    ("NaOH", 32, 20, 1349.0, 0.004),
    ("NaOH", 50, 20, 1525.3, 0.008),   # edge of Laliberté's fit
    ("NaCl", 26, 20, 1197.2, 0.002),
    ("NaCl", 10, 20, 1070.7, 0.002),
    ("HCl", 32, 20, 1159.3, 0.003),
    ("H2SO4", 50, 20, 1395.1, 0.003),
    ("KOH", 30, 20, 1288.0, 0.004),
])
def test_density_against_handbooks(solute, w, t, rho, tol):
    _, p = props(solute, w, t=t)
    assert p["density"] == pytest.approx(rho, rel=tol)


def test_viscosity_and_heat_capacity():
    _, brine = props("NaCl", 26)
    assert brine["viscosity"] == pytest.approx(1.93e-3, rel=0.05)  # saturated brine about 1.9 cP
    _, c50 = props("NaOH", 50, t=20)
    assert 70e-3 < c50["viscosity"] < 90e-3  # 50 % caustic about 78-82 cP at 20 degC
    # NaOH cp from Olsson agrees with Laliberté inside both ranges
    _, c30 = props("NaOH", 30, t=40)
    s = S.SOLUTES["NaOH"]
    assert c30["cp"] == pytest.approx(S.cp_laliberte(s, 0.30, 40, 4179), rel=0.01)


def test_boiling_points():
    _, c50 = props("NaOH", 50)
    assert 140 < c50["t_sat"] - 273.15 < 148  # 50 % caustic boils near 143-146 degC at 1 atm
    _, brine = props("NaCl", 26)
    assert 107 < brine["t_sat"] - 273.15 < 109
    r, acid = props("HCl", 10)
    assert acid["t_sat"] is None  # no boiling model for the others


def test_concentration_units_round_trip():
    r, _ = props("NaCl", 300, "g/L", t=25)
    assert float(r["composition"]["g/L"]) == pytest.approx(300, rel=1e-3)
    w = r["w"]
    r2, _ = props("NaCl", float(r["composition"]["mol/kg water"]), "mol/kg", t=25)
    assert r2["w"] == pytest.approx(w, rel=1e-3)
    r3, _ = props("NaCl", float(r["composition"]["mol/L"]), "mol/L", t=25)
    assert r3["w"] == pytest.approx(w, rel=1e-3)


def test_out_of_range_warns_or_blanks():
    r, p = props("HCl", 32)
    assert p["cp"] is None and any("Heat capacity" in x and "not shown" in x for x in r["warnings"])
    r, p = props("H2SO4", 98)
    assert p["density"] is None and p["conductivity"] is None
    r, p = props("NaCl", 26, t=150)
    assert p["density"] is not None and any("extrapolated" in x for x in r["warnings"])


def test_bad_inputs():
    with pytest.raises(CalcError):
        S.lookup("Unobtainium", (10, "percent"), (20, "degC"))
    with pytest.raises(CalcError):
        S.lookup("NaOH", (-1, "percent"), (20, "degC"))
    with pytest.raises(CalcError):
        S.lookup("NaOH", (5000, "g/L"), (20, "degC"))


def test_solution_api(client):
    assert any(x["id"] == "NaOH" for x in client.get("/api/solutions").json()["solutes"])
    r = client.post("/api/solution", json={"solute": "NaOH", "conc": {"value": 32, "unit": "percent"},
                                           "T": {"value": 60, "unit": "degC"}, "units": {"viscosity": "cP"}})
    assert r.status_code == 200, r.text
    assert r.json()["properties"]["viscosity"]["unit"] == "cP"
    assert client.post("/api/solution", json={"solute": "X", "conc": {"value": 1, "unit": "percent"},
                                              "T": {"value": 20, "unit": "degC"}}).status_code == 422


def test_velocity_from_flow(client):
    assert velocity((10, "m**3/h"), (50, "mm")) == pytest.approx(1.41471, rel=1e-5)
    assert velocity((100, "gal/min"), (3, "in"), unit="ft/s") == pytest.approx(4.5389, rel=1e-4)
    assert velocity((5000, "kg/h"), (2, "in"), (998, "kg/m**3")) == pytest.approx(0.68663, rel=1e-4)
    with pytest.raises(CalcError):
        velocity((5000, "kg/h"), (2, "in"))  # mass flow without density
    with pytest.raises(CalcError):
        velocity((5, "kg"), (2, "in"))
    r = client.post("/api/velocity", json={"flow": {"value": 10, "unit": "m**3/h"}, "D": {"value": 50, "unit": "mm"}})
    assert r.json()["value"] == pytest.approx(1.41471, rel=1e-5)
    assert client.post("/api/velocity", json={"flow": {"value": 1, "unit": "kg/h"},
                                              "D": {"value": 1, "unit": "in"}}).status_code == 422


def test_calculators_expose_helpers(client):
    calcs = {c["id"]: c for c in client.get("/api/calculators").json()}
    v = next(x for x in calcs["reynolds"]["variables"] if x["key"] == "v")
    assert v["flow"] == {"D": "D", "rho": "rho"}
    eps = next(x for x in calcs["pressure_drop"]["variables"] if x["key"] == "eps")
    assert any(ch["value"] == 0.045 and ch["unit"] == "mm" for ch in eps["choices"])
    cph = next(x for x in calcs["hx_entu"]["variables"] if x["key"] == "cph")
    assert cph["property"] == "cp"


def test_flow_from_velocity(client):
    from chemecalc.flow import flow_rate
    assert flow_rate((1.41471, "m/s"), (50, "mm"), "m**3/h") == pytest.approx(10, rel=1e-4)
    assert flow_rate((0.68663, "m/s"), (2, "in"), "kg/h", (998, "kg/m**3")) == pytest.approx(5000, rel=1e-4)
    with pytest.raises(CalcError):
        flow_rate((1, "m/s"), (2, "in"), "kg/h")
    r = client.post("/api/flow", json={"v": {"value": 1.41471, "unit": "m/s"}, "D": {"value": 50, "unit": "mm"},
                                       "unit": "m**3/h"})
    assert r.json()["value"] == pytest.approx(10, rel=1e-4)
