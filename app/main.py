"""Web API + PWA host. Formulas live in the ``chemecalc`` package."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import db as database
from app.auth import (current_user, end_session, hash_password, optional_user, signup_allowed, start_session,
                      throttle, validate_credentials, verify_password)
from app.db import get_db
from app.export import calculations_csv
from app.models import Calculation, User
from chemecalc import CALCULATORS, CalcError, solve, solve_table
from chemecalc.table import MAX_ROWS
from chemecalc import properties as props
from chemecalc import flow as flowcalc
from chemecalc import solutions as sols
from chemecalc import gas_mixture as gas_mix

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    database.migrate()
    yield


app = FastAPI(title="ChemE-Calc", version="0.2.0", lifespan=lifespan)


@app.middleware("http")
async def revalidate_static(request: Request, call_next):
    """App files: browsers must check for a newer copy every time (cheap 304 via ETag), so a deploy
    shows up on the next open instead of after the browser's own guess at freshness."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


class InputValue(BaseModel):
    value: float
    unit: str = ""


class SolveRequest(BaseModel):
    solve_for: str
    inputs: dict[str, InputValue] = Field(default_factory=dict)
    output_unit: str | None = None


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/calculators")
def list_calculators() -> list[dict]:
    return [
        {
            "id": f.id,
            "name": f.name,
            "category": f.category,
            "equation": f.equation,
            "description": f.description,
            "notes": list(f.notes),
            "definitions": dict(f.definitions),
            "assumptions": list(f.assumptions),
            "references": list(f.references),
            "variables": [
                {
                    "key": v.key,
                    "name": v.name,
                    "symbol": v.symbol,
                    "default_unit": v.default_unit,
                    "units": list(v.units),
                    "property": v.property,
                    "flow": {"D": v.flow[0], "rho": v.flow[1]} if v.flow else None,
                    "choices": [{"label": lab, "value": val, "unit": u} for lab, val, u in v.choices],
                    "default": {"value": v.default[0], "unit": v.default[1]} if v.default else None,
                }
                for v in f.variables
            ],
            "conditions": [
                {"key": c.key, "name": c.name, "symbol": c.symbol, "kind": "choice" if c.dimension is None else "quantity",
                 "units": list(c.units), "labels": dict(c.labels),
                 "default": {"value": c.default[0], "unit": c.default[1]} if c.default else None}
                for c in f.conditions
            ],
            "presets": [{"id": p.id, "name": p.name, "values": {k: {"value": val, "unit": u} for k, (val, u) in p.values.items()}}
                        for p in f.presets],
            "preset_label": f.preset_label,
            "preset_custom": f.preset_custom,
            "conditions_label": f.conditions_label,
            "solvable": list(f.solvable) if f.solvable is not None else None,
        }
        for f in CALCULATORS.values()
    ]


@app.post("/api/calculators/{calc_id}/solve")
def solve_endpoint(calc_id: str, req: SolveRequest) -> dict:
    return _run(calc_id, req.solve_for, req.inputs, req.output_unit).__dict__


def _run(calc_id: str, solve_for: str, inputs: dict[str, InputValue], output_unit: str | None):
    if calc_id not in CALCULATORS:
        raise HTTPException(404, f"Unknown calculator '{calc_id}'")
    try:
        return solve(calc_id, solve_for, {k: (v.value, v.unit) for k, v in inputs.items()}, output_unit)
    except CalcError as e:
        raise HTTPException(422, str(e)) from None


class TableRequest(BaseModel):
    solve_for: str
    rows: list[dict[str, InputValue]] = Field(default_factory=list, max_length=MAX_ROWS)
    output_unit: str | None = None


@app.post("/api/calculators/{calc_id}/table")
def table_endpoint(calc_id: str, req: TableRequest) -> dict:
    """Solve many cases (the Table tab). A bad row gets {"error"} and the rest still solve."""
    if calc_id not in CALCULATORS:
        raise HTTPException(404, f"Unknown calculator '{calc_id}'")
    try:
        results = solve_table(calc_id, req.solve_for,
                              [{k: (v.value, v.unit) for k, v in row.items()} for row in req.rows],
                              output_unit=req.output_unit)
    except CalcError as e:
        raise HTTPException(422, str(e)) from None
    return {"results": results}


# --- Fluid properties ------------------------------------------------------------


class PropertyRequest(BaseModel):
    substance: str
    mode: str = "tp"  # "tp" | "sat_t" | "sat_p"
    T: InputValue | None = None
    P: InputValue | None = None
    phase: str = "liquid"  # for saturated states: "liquid" | "vapor"
    units: dict[str, str] = Field(default_factory=dict)  # display unit per property key


@app.get("/api/substances")
def list_substances() -> dict:
    return {
        "substances": props.substances(),
        "properties": [{"key": p.key, "name": p.name, "symbol": p.symbol, "units": list(p.units),
                        "si_unit": p.si_unit, "definition": props.DEFINITIONS.get(p.key, "")}
                       for p in props.PROPERTIES],
        "assumptions": list(props.ASSUMPTIONS),
        "references": list(props.REFERENCES),
        "t_units": list(props.T_UNITS),
        "p_units": list(props.P_UNITS),
    }


@app.post("/api/properties")
def property_lookup(req: PropertyRequest) -> dict:
    try:
        return props.lookup(
            req.substance, req.mode,
            T=(req.T.value, req.T.unit or "K") if req.T else None,
            P=(req.P.value, req.P.unit or "Pa") if req.P else None,
            phase=req.phase, units=req.units,
        )
    except CalcError as e:
        raise HTTPException(422, str(e)) from None


class GasMixtureRequest(BaseModel):
    gas1: str = Field(max_length=64)
    gas2: str = Field(max_length=64)
    y1: float  # mol % of gas1
    T: InputValue
    P: InputValue  # absolute


@app.post("/api/gas-mixture")
def gas_mixture(req: GasMixtureRequest) -> dict:
    """Compressibility factor of a two-gas mixture, in the same shape as /api/properties."""
    try:
        T = props._si(req.T.value, req.T.unit or "K", "K", "Temperature")
        P = props._si(req.P.value, req.P.unit or "Pa", "Pa", "Pressure")
        r = gas_mix.mixture_z(req.gas1, req.gas2, req.y1 / 100, T, P)
    except CalcError as e:
        raise HTTPException(422, str(e)) from None
    return {"mixture": True, "phase": "gas mixture", "T": {"value": T, "unit": "K"}, "P": {"value": P, "unit": "Pa"},
            "properties": {"z": {"value": r["z"], "unit": "dimensionless"}},
            "warnings": r["warnings"], "source": r["method"], "z_virial": r["z_virial"]}


class VelocityRequest(BaseModel):
    flow: InputValue
    D: InputValue
    rho: InputValue | None = None
    unit: str = "m/s"


@app.get("/api/flow-units")
def flow_units() -> dict:
    return {"volume": list(flowcalc.VOLUME_FLOW_UNITS), "mass": list(flowcalc.MASS_FLOW_UNITS)}


@app.post("/api/velocity")
def velocity_from_flow(req: VelocityRequest) -> dict:
    try:
        v = flowcalc.velocity((req.flow.value, req.flow.unit), (req.D.value, req.D.unit),
                              (req.rho.value, req.rho.unit) if req.rho else None, req.unit)
    except CalcError as e:
        raise HTTPException(422, str(e)) from None
    return {"value": v, "unit": req.unit}


class FlowRequest(BaseModel):
    v: InputValue
    D: InputValue
    rho: InputValue | None = None
    unit: str = "m**3/h"


@app.post("/api/flow")
def flow_from_velocity(req: FlowRequest) -> dict:
    try:
        q = flowcalc.flow_rate((req.v.value, req.v.unit), (req.D.value, req.D.unit), req.unit,
                               (req.rho.value, req.rho.unit) if req.rho else None)
    except CalcError as e:
        raise HTTPException(422, str(e)) from None
    return {"value": q, "unit": req.unit}


class SolutionRequest(BaseModel):
    solute: str
    conc: InputValue
    T: InputValue
    P: InputValue | None = None
    units: dict[str, str] = Field(default_factory=dict)


@app.get("/api/solutions")
def list_solutions() -> dict:
    return {"solutes": sols.solutes(), "conc_units": list(sols.CONC_UNITS), "conc_labels": sols.CONC_LABELS,
            "assumptions": list(sols.ASSUMPTIONS), "references": list(sols.REFERENCES)}


@app.post("/api/solution")
def solution_lookup(req: SolutionRequest) -> dict:
    try:
        return sols.lookup(req.solute, (req.conc.value, req.conc.unit or "percent"),
                           (req.T.value, req.T.unit or "K"), (req.P.value, req.P.unit or "Pa") if req.P else None,
                           units=req.units)
    except CalcError as e:
        raise HTTPException(422, str(e)) from None


# --- Accounts -----------------------------------------------------------------


class Credentials(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


def _user_json(u: User) -> dict:
    return {"id": u.id, "username": u.username, "is_admin": u.is_admin}


@app.get("/api/auth/me")
def me(user: User | None = Depends(optional_user), db: Session = Depends(get_db)) -> dict:
    return {"user": _user_json(user) if user else None, "signup_open": signup_allowed(db)}


@app.post("/api/auth/signup", status_code=201)
def signup(body: Credentials, response: Response, db: Session = Depends(get_db)) -> dict:
    if not signup_allowed(db):
        raise HTTPException(403, "Sign-up is closed. Ask the site owner for an account.")
    username = body.username.strip()
    validate_credentials(username, body.password)
    if db.scalar(select(User).where(func.lower(User.username) == username.lower())):
        raise HTTPException(409, "That username is taken")
    first = db.scalar(select(func.count()).select_from(User)) == 0
    user = User(username=username, password_hash=hash_password(body.password), is_admin=first)
    db.add(user)
    db.commit()
    start_session(db, user, response)
    return {"user": _user_json(user)}


@app.post("/api/auth/login")
def login(body: Credentials, response: Response, db: Session = Depends(get_db)) -> dict:
    key = "user:" + body.username.strip().lower()
    throttle.check(key)
    user = db.scalar(select(User).where(func.lower(User.username) == body.username.strip().lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        throttle.fail(key)
        raise HTTPException(401, "Wrong username or password")
    start_session(db, user, response)
    return {"user": _user_json(user)}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    end_session(db, request, response)
    return {"ok": True}


@app.post("/api/auth/password")
def change_password(body: PasswordChange, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(401, "Current password is wrong")
    validate_credentials(user.username, body.new_password)
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return {"ok": True}


# --- Saved calculations ---------------------------------------------------------


class FluidSource(BaseModel):
    """The fluid state some inputs were loaded from (shown with the calculation)."""

    substance: str = Field(max_length=64)
    name: str = Field(default="", max_length=100)
    mode: str = Field(default="tp", max_length=10)
    phase: str = Field(default="", max_length=40)
    T: InputValue | None = None
    P: InputValue | None = None
    inputs: list[str] = Field(default_factory=list, max_length=20)  # calculator keys filled from it
    edited: bool = False  # a filled input was changed by hand afterwards


class CalculationIn(SolveRequest):
    calculator: str
    name: str = Field(default="", max_length=200)  # blank: the app sends the local date and time
    notes: str = Field(default="", max_length=5000)
    fluid: FluidSource | None = None


class CalculationPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=5000)


def _calc_json(c: Calculation) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "notes": c.notes,
        "calculator": c.calculator,
        "solve_for": c.solve_for,
        "inputs": c.inputs,
        "output_unit": c.output_unit,
        "result": {"value": c.result_value, "unit": c.result_unit, "extras": c.result_extras},
        "fluid": c.fluid,
        "created_at": _iso(c.created_at),
        "updated_at": _iso(c.updated_at),
    }


def _iso(dt: datetime) -> str:
    return dt.isoformat() + ("" if dt.tzinfo else "Z")


def _own(db: Session, user: User, calc_id: int) -> Calculation:
    c = db.get(Calculation, calc_id)
    if c is None or c.user_id != user.id:
        raise HTTPException(404, "Saved calculation not found")
    return c


@app.get("/api/calculations")
def list_calculations(calculator: str | None = None, user: User = Depends(current_user),
                      db: Session = Depends(get_db)) -> list[dict]:
    q = select(Calculation).where(Calculation.user_id == user.id)
    if calculator:
        q = q.where(Calculation.calculator == calculator)
    return [_calc_json(c) for c in db.scalars(q.order_by(Calculation.updated_at.desc(), Calculation.id.desc()))]


@app.get("/api/calculations.csv")
def export_calculations(calculator: str | None = None, user: User = Depends(current_user),
                        db: Session = Depends(get_db)) -> Response:
    q = select(Calculation).where(Calculation.user_id == user.id)
    if calculator:
        q = q.where(Calculation.calculator == calculator)
    items = db.scalars(q.order_by(Calculation.calculator, Calculation.updated_at.desc(), Calculation.id.desc()))
    name = f"cheme-calc-{calculator if calculator in CALCULATORS else 'saved'}-{datetime.now(timezone.utc):%Y-%m-%d}.csv"
    return PlainTextResponse(calculations_csv(items), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/api/calculations", status_code=201)
def save_calculation(body: CalculationIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    # Re-solve on the server so the stored result always matches the stored inputs.
    r = _run(body.calculator, body.solve_for, body.inputs, body.output_unit)
    inputs = {k: {"value": v.value, "unit": v.unit} for k, v in body.inputs.items() if k != body.solve_for}
    # Same calculator, unknown, inputs and result unit as one already saved = duplicate (name doesn't count).
    same = db.scalars(select(Calculation).where(
        Calculation.user_id == user.id, Calculation.calculator == body.calculator,
        Calculation.solve_for == body.solve_for, Calculation.output_unit == r.unit))
    dup = next((x for x in same if x.inputs == inputs), None)
    if dup is not None:
        raise HTTPException(409, f"Already saved as “{dup.name}”.")
    c = Calculation(
        user_id=user.id,
        name=body.name.strip() or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        notes=body.notes,
        calculator=body.calculator,
        solve_for=body.solve_for,
        inputs=inputs,
        output_unit=r.unit,
        result_value=r.value,
        result_unit=r.unit,
        result_extras=r.extras,
        fluid=body.fluid.model_dump() if body.fluid else None,
    )
    db.add(c)
    db.commit()
    return _calc_json(c)


@app.get("/api/calculations/{calc_id}")
def get_calculation(calc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return _calc_json(_own(db, user, calc_id))


@app.patch("/api/calculations/{calc_id}")
def update_calculation(calc_id: int, body: CalculationPatch, user: User = Depends(current_user),
                       db: Session = Depends(get_db)) -> dict:
    c = _own(db, user, calc_id)
    if body.name is not None:
        c.name = body.name.strip() or c.name
    if body.notes is not None:
        c.notes = body.notes
    db.commit()
    return _calc_json(c)


@app.delete("/api/calculations/{calc_id}", status_code=204)
def delete_calculation(calc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    db.delete(_own(db, user, calc_id))
    db.commit()
    return Response(status_code=204)


# Service worker must be served from the root so it can control the whole app.
@app.get("/sw.js", include_in_schema=False)
def service_worker() -> FileResponse:
    return FileResponse(STATIC / "sw.js", media_type="application/javascript")


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
