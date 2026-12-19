from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)  # no DB needed for these


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


def test_list_calculators():
    ids = {c["id"] for c in client.get("/api/calculators").json()}
    assert {"reynolds", "ideal_gas"} <= ids


def test_solve_endpoint():
    res = client.post(
        "/api/calculators/ideal_gas/solve",
        json={
            "solve_for": "V",
            "inputs": {"P": {"value": 1, "unit": "atm"}, "n": {"value": 1, "unit": "mol"}, "T": {"value": 273.15, "unit": "K"}},
            "output_unit": "L",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert abs(body["value"] - 22.414) < 1e-3
    assert body["unit"] == "L"


def test_solve_endpoint_errors():
    assert client.post("/api/calculators/nope/solve", json={"solve_for": "x"}).status_code == 404
    res = client.post("/api/calculators/reynolds/solve", json={"solve_for": "Re", "inputs": {}})
    assert res.status_code == 422
    assert "Missing input" in res.json()["detail"]


def test_pwa_files_served():
    assert "ChemE-Calc" in client.get("/").text
    assert client.get("/manifest.webmanifest").status_code == 200
    sw = client.get("/sw.js")
    assert sw.status_code == 200 and "javascript" in sw.headers["content-type"]
    assert client.get("/icons/icon-512.png").status_code == 200


def test_every_suggested_unit_is_valid():
    from chemecalc import CALCULATORS
    from chemecalc.solver import GAUGE
    from chemecalc.units import ureg

    for calc in CALCULATORS.values():
        for v in calc.variables:
            assert v.default_unit in v.units
            for u in v.units:
                assert ureg(GAUGE.get(u, u)).dimensionality == ureg(v.dimension).dimensionality, (calc.id, v.key, u)


def test_every_calculator_documents_its_variables():
    for c in client.get("/api/calculators").json():
        assert c["assumptions"], c["id"]
        for v in c["variables"]:
            assert c["definitions"].get(v["key"]), (c["id"], v["key"])
        for x in c["conditions"]:
            assert c["definitions"].get(x["key"]), (c["id"], x["key"])


def test_every_property_is_defined():
    from chemecalc.properties import DEFINITIONS, PROPERTIES

    assert {p.key for p in PROPERTIES} == set(DEFINITIONS)


def test_app_files_revalidate(client):
    for path in ("/", "/app.js", "/sw.js"):
        assert client.get(path).headers.get("cache-control") == "no-cache"
    assert "cache-control" not in client.get("/api/health").headers
