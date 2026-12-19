import pytest
from fastapi.testclient import TestClient

from app.main import app
from chemecalc import CalcError
from chemecalc.gas_mixture import mixture_z

pytest.importorskip("CoolProp")


def test_pair_with_coolprop_parameters_uses_mixture_model():
    r = mixture_z("Nitrogen", "Oxygen", 0.79, 300.0, 1e6)
    assert "CoolProp mixture" in r["method"]
    assert r["z"] == pytest.approx(0.9974, abs=5e-4)
    assert r["z_virial"] == pytest.approx(r["z"], abs=2e-3)  # the virial estimate agrees at modest pressure


def test_wet_chlorine_falls_back_to_virial():
    # No fitted Cl2-H2O parameters in CoolProp: virial estimate
    r = mixture_z("Chlorine", "Water", 0.8, 350.0, 163e3)
    assert r["method"].startswith("Virial")
    assert 0.98 < r["z"] < 0.99
    assert r["warnings"] == []  # 32.6 kPa water partial pressure < 41.7 kPa vapour pressure at 350 K


def test_virial_close_to_pure_gas_eos():
    import CoolProp.CoolProp as CP
    r = mixture_z("Chlorine", "Water", 0.999999, 350.0, 163e3)
    assert r["z"] == pytest.approx(CP.PropsSI("Z", "T", 350, "P", 163e3, "Chlorine"), abs=1e-3)


def test_pure_end_uses_pure_eos():
    r = mixture_z("Chlorine", "Water", 1.0, 300.0, 5e5)
    assert "pure gas" in r["method"]


def test_condensing_water_warns():
    r = mixture_z("Chlorine", "Water", 0.5, 330.0, 163e3)  # 81.5 kPa water vs ~17 kPa vapour pressure
    assert any("condenses" in w for w in r["warnings"])


def test_bad_inputs():
    with pytest.raises(CalcError):
        mixture_z("Chlorine", "Water", 1.5, 300.0, 1e5)
    with pytest.raises(CalcError):
        mixture_z("Unobtainium", "Water", 0.5, 300.0, 1e5)


def test_api():
    c = TestClient(app)
    r = c.post("/api/gas-mixture", json={"gas1": "Chlorine", "gas2": "Water", "y1": 80,
                                         "T": {"value": 170, "unit": "degF"}, "P": {"value": 23.7, "unit": "psi"}})
    assert r.status_code == 200
    body = r.json()
    assert 0.97 < body["properties"]["z"]["value"] < 1
    assert body["mixture"] is True
    bad = c.post("/api/gas-mixture", json={"gas1": "Chlorine", "gas2": "Water", "y1": 80,
                                           "T": {"value": 170, "unit": "m"}, "P": {"value": 1, "unit": "atm"}})
    assert bad.status_code == 422
