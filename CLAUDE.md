# CLAUDE.md

Guidance for Claude sessions working on ChemE-Calc. Read this first.

## Goal

A chemical engineering calculator for Rum's own use, later shareable. One
mobile-friendly PWA (web + phone from one codebase). Formulas must handle units
and solve for any variable.

## Plan (roadmap)

1. **PWA calculators**: Reynolds number + ideal gas law. (done in first PR)
2. **Deploy**: Docker on Rum's Linode, secrets in a server-side `.env`, served at a
   subdomain of hyrumjones.com. Merging to `main` auto-deploys via GitHub Actions.
3. **Accounts + shared DB**: login, saved calculations, one DB shared by web and phone.
   Plan: PostgreSQL + SQLAlchemy/Alembic, in docker compose alongside the app.
4. **Spreadsheet + Python**: spreadsheet-style tables and a Python API/package that
   reuse `chemecalc` formulas directly.

## Rules of the method

- Every change: new branch → code + tests → PR. CI re-runs tests. Rum reviews and merges.
- Never push to `main` directly. Never hand-edit the server; change the repo and let deploy run.
- Secrets only in the server `.env` (never committed). `.env` is gitignored.
- Keep README.md and this file current when the plan or deploy steps change.

## Architecture

- `chemecalc/`: pure-Python formula engine (pint for units). No web imports here, so
  steps 3–4 can reuse it.
  - `model.py`: `Variable` and `PowerLawFormula` (constant = Π xᵢ^aᵢ, solvable for any xᵢ).
  - `formulas/*.py`: one file per formula. Register new ones in `registry.py`.
  - `solver.py`: `solve(calc_id, solve_for, inputs, output_unit)`; raises `CalcError` on bad input.
  - `units.py`: the single shared pint `ureg`; add engineering unit aliases here.
- `app/main.py`: FastAPI JSON API + serves `app/static/` (the PWA) at `/`.
- `app/static/`: vanilla JS, no build step. Bump `VERSION` in `sw.js` when static files change.
- Calculations run server-side, so the PWA needs a connection (the shell loads offline).

### Adding a calculator

1. Add `chemecalc/formulas/<name>.py` defining a `PowerLawFormula` (or a new formula
   class with its own solve if it isn't a power law).
2. Register it in `chemecalc/registry.py`. The UI picks it up automatically.
3. Add `tests/test_<name>.py` covering solve-for-each-variable and unit conversions.

## Commands

```bash
pip install -r requirements-dev.txt
pytest -q                          # tests
uvicorn app.main:app --reload      # dev server on :8000
docker build -t cheme-calc .       # image (CI builds and smoke-tests it)
```

## Deploy steps

Not set up yet (roadmap step 2). Intended shape: GitHub Actions on push to `main`
builds the image, then SSHes to the Linode and runs `docker compose pull && up -d`
with the server's `.env`. Fill in exact steps here when step 2 lands.
