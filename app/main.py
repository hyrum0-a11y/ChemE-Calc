"""Web API + PWA host. Formulas live in the ``chemecalc`` package."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from chemecalc import CALCULATORS, CalcError, solve

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="ChemE-Calc", version="0.1.0")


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
            "equation": f.equation,
            "description": f.description,
            "notes": list(f.notes),
            "variables": [
                {
                    "key": v.key,
                    "name": v.name,
                    "symbol": v.symbol,
                    "default_unit": v.default_unit,
                    "units": list(v.units),
                }
                for v in f.variables
            ],
        }
        for f in CALCULATORS.values()
    ]


@app.post("/api/calculators/{calc_id}/solve")
def solve_endpoint(calc_id: str, req: SolveRequest) -> dict:
    if calc_id not in CALCULATORS:
        raise HTTPException(404, f"Unknown calculator '{calc_id}'")
    try:
        r = solve(
            calc_id,
            req.solve_for,
            {k: (v.value, v.unit) for k, v in req.inputs.items()},
            req.output_unit,
        )
    except CalcError as e:
        raise HTTPException(422, str(e)) from None
    return r.__dict__


# Service worker must be served from the root so it can control the whole app.
@app.get("/sw.js", include_in_schema=False)
def service_worker() -> FileResponse:
    return FileResponse(STATIC / "sw.js", media_type="application/javascript")


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
