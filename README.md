# ChemE-Calc

Chemical engineering calculators with real unit handling, built for my own use
first and shareable later. One mobile-friendly website that installs on a phone
as an app (PWA), so a single codebase serves web and mobile.

## What it does today

- **Reynolds number** (Re = ρvD/μ): solve for any variable, shows laminar / transitional / turbulent.
- **Ideal gas law** (PV = nRT): solve for any variable, °C/°F/K/°R, kPa/atm/psi/bar, L/m³/ft³, mol/lbmol.

Mix units freely (e.g. density in lbm/ft³ with diameter in cm); everything is
converted through [pint](https://pint.readthedocs.io/).

## Roadmap

1. **PWA calculators** (done)
2. **Deploy** at https://cheme.hyrumjones.com in Docker on Linode; merging to `main` auto-deploys within ~2 minutes (see CLAUDE.md, "Deploy steps")
3. Accounts + shared database (save and share calculations)
4. Spreadsheet-style tables and a Python API using the same formulas

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload     # http://localhost:8000
pytest
```

Or with Docker:

```bash
cp .env.example .env && docker compose up --build   # http://localhost:8200 (same as the server)
```

## Layout

| Path | What |
| --- | --- |
| `chemecalc/` | Formula engine, pure Python, no web code. Reused by the API now, and by spreadsheets / Python API later. |
| `app/main.py` | FastAPI: `GET /api/calculators`, `POST /api/calculators/{id}/solve`, serves the PWA. |
| `app/static/` | The PWA: plain HTML/CSS/JS, manifest, service worker, icons. No build step. |
| `tests/` | pytest suite, run by CI on every PR. |
| `docker-compose.yml`, `deploy/` | Server deploy: compose file, auto-deploy timer, one-time `setup.sh`. |
