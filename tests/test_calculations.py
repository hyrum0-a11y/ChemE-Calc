from fastapi.testclient import TestClient

from app import db as database
from app.main import app

GAS = {
    "calculator": "ideal_gas",
    "name": "Molar volume at STP",
    "solve_for": "V",
    "inputs": {"P": {"value": 1, "unit": "atm"}, "n": {"value": 1, "unit": "mol"}, "T": {"value": 273.15, "unit": "K"}},
    "output_unit": "L",
}


def signed_in(username="rum"):
    c = TestClient(app, base_url="https://testserver")
    c.__enter__()
    r = c.post("/api/auth/signup", json={"username": username, "password": "correct horse"})
    assert r.status_code == 201, r.text
    return c


def test_needs_sign_in(client):
    assert client.get("/api/calculations").status_code == 401
    assert client.post("/api/calculations", json=GAS).status_code == 401


def test_save_list_get_update_delete():
    c = signed_in()
    r = c.post("/api/calculations", json=GAS)
    assert r.status_code == 201
    saved = r.json()
    assert abs(saved["result"]["value"] - 22.414) < 1e-3
    assert saved["result"]["unit"] == "L"
    assert saved["inputs"]["P"] == {"value": 1, "unit": "atm"}

    assert [x["id"] for x in c.get("/api/calculations").json()] == [saved["id"]]
    assert c.get("/api/calculations?calculator=reynolds").json() == []
    assert c.get(f"/api/calculations/{saved['id']}").json()["name"] == "Molar volume at STP"

    p = c.patch(f"/api/calculations/{saved['id']}", json={"name": "STP", "notes": "textbook check"})
    assert p.json()["name"] == "STP" and p.json()["notes"] == "textbook check"

    assert c.delete(f"/api/calculations/{saved['id']}").status_code == 204
    assert c.get(f"/api/calculations/{saved['id']}").status_code == 404


def test_result_is_recomputed_server_side():
    c = signed_in()
    body = dict(GAS, inputs={**GAS["inputs"], "V": {"value": 999, "unit": "L"}})  # bogus target value ignored
    saved = c.post("/api/calculations", json=body).json()
    assert "V" not in saved["inputs"]
    assert abs(saved["result"]["value"] - 22.414) < 1e-3


def test_reynolds_regime_saved():
    c = signed_in()
    saved = c.post("/api/calculations", json={
        "calculator": "reynolds", "name": "pipe", "solve_for": "Re",
        "inputs": {"rho": {"value": 1000, "unit": "kg/m**3"}, "v": {"value": 2, "unit": "m/s"},
                   "D": {"value": 0.05, "unit": "m"}, "mu": {"value": 0.001, "unit": "Pa*s"}},
    }).json()
    assert abs(saved["result"]["value"] - 1e5) < 1e-6
    assert saved["result"]["extras"]["regime"] == "turbulent"


def test_bad_input_not_saved():
    c = signed_in()
    assert c.post("/api/calculations", json=dict(GAS, calculator="nope")).status_code == 404
    bad = dict(GAS, inputs={"P": {"value": 1, "unit": "atm"}})
    assert c.post("/api/calculations", json=bad).status_code == 422
    assert c.get("/api/calculations").json() == []


def test_users_only_see_their_own(monkeypatch):
    a = signed_in("rum")
    saved = a.post("/api/calculations", json=GAS).json()
    monkeypatch.setenv("ALLOW_SIGNUP", "true")
    b = signed_in("friend")
    assert b.get("/api/calculations").json() == []
    assert b.get(f"/api/calculations/{saved['id']}").status_code == 404
    assert b.patch(f"/api/calculations/{saved['id']}", json={"name": "x"}).status_code == 404
    assert b.delete(f"/api/calculations/{saved['id']}").status_code == 404


def test_data_survives_restart(tmp_path):
    """Same DB file, new engine (like a container rebuild with the volume kept)."""
    c = signed_in()
    c.post("/api/calculations", json=GAS)
    database.configure(f"sqlite:///{tmp_path / 'test.db'}")
    database.migrate()  # re-running migrations is a no-op
    c2 = TestClient(app, base_url="https://testserver")
    c2.post("/api/auth/login", json={"username": "rum", "password": "correct horse"})
    assert len(c2.get("/api/calculations").json()) == 1


def test_backup(tmp_path, monkeypatch):
    import sqlite3

    from app import backup

    c = signed_in()
    c.post("/api/calculations", json=GAS)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    backup.main(str(tmp_path / "copy.db"))
    with sqlite3.connect(tmp_path / "copy.db") as con:
        assert con.execute("select count(*) from calculations").fetchone()[0] == 1


def test_fluid_source_saved():
    c = signed_in()
    fluid = {"substance": "Water", "name": "Water / steam", "mode": "tp", "phase": "liquid",
             "T": {"value": 25, "unit": "degC"}, "P": {"value": 1, "unit": "atm"}, "inputs": ["rho", "mu"]}
    body = {"calculator": "reynolds", "name": "pipe", "solve_for": "Re", "fluid": fluid,
            "inputs": {"rho": {"value": 997.048, "unit": "kg/m**3"}, "v": {"value": 2, "unit": "m/s"},
                       "D": {"value": 0.05, "unit": "m"}, "mu": {"value": 0.890022, "unit": "mPa*s"}}}
    saved = c.post("/api/calculations", json=body).json()
    assert saved["fluid"]["substance"] == "Water" and saved["fluid"]["inputs"] == ["rho", "mu"]
    assert saved["fluid"]["edited"] is False
    assert c.get(f"/api/calculations/{saved['id']}").json()["fluid"]["T"] == {"value": 25, "unit": "degC"}
    assert c.post("/api/calculations", json=GAS).json()["fluid"] is None


def test_migration_keeps_existing_rows(tmp_path):
    """Upgrading a database made before the fluid column keeps its calculations."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    url = f"sqlite:///{tmp_path / 'old.db'}"
    database.configure(url)
    cfg = Config()
    cfg.set_main_option("script_location", str(database.MIGRATIONS))
    with database.engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0001")
        conn.execute(text("insert into users (username, password_hash, is_admin, created_at) "
                          "values ('old', 'x', 1, '2026-12-13')"))
        conn.execute(text("insert into calculations (user_id, name, notes, calculator, solve_for, inputs, "
                          "output_unit, result_value, result_unit, result_extras, created_at, updated_at) values "
                          "(1, 'old calc', '', 'ideal_gas', 'V', '{}', 'L', 22.4, 'L', '{}', '2026-12-13', '2026-12-13')"))
    database.migrate()
    with database.engine.connect() as conn:
        assert conn.execute(text("select name, fluid from calculations")).one() == ("old calc", None)


def test_duplicate_not_saved():
    c = signed_in()
    assert c.post("/api/calculations", json=GAS).status_code == 201
    # Same inputs under another name is still a duplicate.
    r = c.post("/api/calculations", json={**GAS, "name": "Other name"})
    assert r.status_code == 409
    assert "Molar volume at STP" in r.json()["detail"]
    # Different input value, unit, result unit or unknown: not a duplicate.
    changed_t = {**GAS, "inputs": {**GAS["inputs"], "T": {"value": 298.15, "unit": "K"}}}
    changed_unit = {**GAS, "inputs": {**GAS["inputs"], "P": {"value": 1, "unit": "bar"}}}
    assert c.post("/api/calculations", json=changed_t).status_code == 201
    assert c.post("/api/calculations", json=changed_unit).status_code == 201
    assert c.post("/api/calculations", json={**GAS, "output_unit": "m**3"}).status_code == 201
    assert len(c.get("/api/calculations").json()) == 4


def test_duplicate_check_is_per_user(monkeypatch):
    monkeypatch.setenv("ALLOW_SIGNUP", "true")
    a = signed_in("rum")
    b = signed_in("guest")
    assert a.post("/api/calculations", json=GAS).status_code == 201
    assert b.post("/api/calculations", json=GAS).status_code == 201


def test_blank_name_gets_a_timestamp():
    c = signed_in()
    r = c.post("/api/calculations", json={**GAS, "name": ""})
    assert r.status_code == 201
    assert r.json()["name"].endswith("UTC")
