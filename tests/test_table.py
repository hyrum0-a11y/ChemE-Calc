import csv
import io

import pytest

from chemecalc import CalcError, solve_table
from tests.test_calculations import GAS, signed_in

WATER = {"rho": 998, "D": 0.05, "mu": 1.0e-3}
UNITS = {"rho": "kg/m**3", "v": "m/s", "D": "m", "mu": "Pa*s"}


def test_python_api_rows_common_and_units():
    rows = solve_table("reynolds", "Re", [{"v": 0.5}, {"v": (100, "cm/s")}, {"v": 2.0, "D": (10, "cm")}],
                       units=UNITS, common=WATER)
    assert [round(r["value"]) for r in rows] == [24950, 49900, 199600]
    assert "regime" in rows[0]["extras"]


def test_bad_row_does_not_stop_table():
    rows = solve_table("ideal_gas", "V", [
        {"P": (1, "atm"), "n": 1, "T": (273.15, "K")},
        {"P": (1, "atm"), "n": 1},                       # missing T
        {"P": (1, "furlong"), "n": 1, "T": (300, "K")},  # bad unit
        {"P": (1, "atm"), "n": -1, "T": (300, "K")},     # not positive
    ], units={"n": "mol"}, output_unit="L")
    assert abs(rows[0]["value"] - 22.414) < 1e-3 and rows[0]["unit"] == "L"
    assert [("error" in r) for r in rows] == [False, True, True, True]
    assert "Temperature" in rows[1]["error"]


def test_unknown_calculator_or_variable():
    with pytest.raises(CalcError):
        solve_table("nope", "x", [])
    assert "error" in solve_table("ideal_gas", "zz", [{"P": 1}])[0]


def test_table_endpoint(client):
    r = client.post("/api/calculators/ideal_gas/table", json={
        "solve_for": "V", "output_unit": "L",
        "rows": [{"P": {"value": 1, "unit": "atm"}, "n": {"value": 1, "unit": "mol"}, "T": {"value": t, "unit": "degC"}}
                 for t in (0, 25)] + [{"P": {"value": 1, "unit": "atm"}}]})
    assert r.status_code == 200, r.text
    res = r.json()["results"]
    assert abs(res[0]["value"] - 22.414) < 1e-3 and abs(res[1]["value"] - 24.465) < 1e-3
    assert "error" in res[2]
    assert client.post("/api/calculators/nope/table", json={"solve_for": "V", "rows": []}).status_code == 404


def test_table_endpoint_row_limit(client):
    rows = [{"P": {"value": 1, "unit": "atm"}}] * 1001
    assert client.post("/api/calculators/ideal_gas/table", json={"solve_for": "V", "rows": rows}).status_code == 422


def _csv(resp):
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment" in resp.headers["content-disposition"]
    text = resp.content.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def test_csv_export(client):
    assert client.get("/api/calculations.csv").status_code == 401
    c = signed_in()
    c.post("/api/calculations", json=GAS)
    c.post("/api/calculations", json={**GAS, "name": "warm", "inputs": {**GAS["inputs"], "T": {"value": 25, "unit": "degC"}}})
    c.post("/api/calculations", json={
        "calculator": "reynolds", "name": "pipe", "solve_for": "Re", "notes": "line 1, \"quoted\"",
        "inputs": {k: {"value": v, "unit": UNITS[k]} for k, v in {**WATER, "v": 2}.items()}})

    rows = _csv(c.get("/api/calculations.csv?calculator=ideal_gas"))
    assert [r["Name"] for r in rows] == ["warm", "Molar volume at STP"]
    v_col = next(k for k in rows[0] if k.startswith("V · ") and not k.endswith("unit"))
    assert abs(float(rows[1][v_col]) - 22.414) < 1e-3 and rows[1]["V unit"] == "L"
    assert rows[0]["T unit"] == "degC"
    assert rows[0]["Solved for"] == v_col

    every = _csv(c.get("/api/calculations.csv"))
    assert len(every) == 3
    pipe = next(r for r in every if r["Name"] == "pipe")
    assert pipe["Notes"] == 'line 1, "quoted"' and "Regime" in pipe
    assert pipe["Calculator"] != "reynolds"  # display name, not the id


def test_csv_export_only_own(client, monkeypatch):
    monkeypatch.setenv("ALLOW_SIGNUP", "true")
    a = signed_in("rum")
    a.post("/api/calculations", json=GAS)
    b = signed_in("other")
    assert _csv(b.get("/api/calculations.csv")) == []
