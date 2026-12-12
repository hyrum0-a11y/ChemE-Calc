# CLAUDE.md

Guidance for Claude sessions working on ChemE-Calc. Read this first.

## Goal

A chemical engineering calculator for Rum's own use, later shareable. One
mobile-friendly PWA (web + phone from one codebase). Formulas must handle units
and solve for any variable.

## Plan (roadmap)

1. **PWA calculators**: Reynolds number + ideal gas law. (done in first PR)
2. **Deploy**: Docker on Rum's Linode at cheme.hyrumjones.com, secrets in a server-side
   `.env`. Merging to `main` auto-deploys (server-side timer pulls `main`).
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

**Live at https://cheme.hyrumjones.com** (once the one-time setup below has run).
Merging to `main` deploys automatically within about 2 minutes. To undo a bad
change, revert its PR on GitHub; the revert deploys the same way.

This repo is public, so server details (address, login, other sites) are kept out of
it. They are in the private `hyrum0-a11y/us-law-changes` CLAUDE.md, "The Linode
server": same host, same Caddy, same rules (ask before any server change, never
hand-edit, check the other sites afterwards).

### How it works

- The server only reads from GitHub; nothing on GitHub can reach the server, and no
  GitHub secrets are needed.
- A systemd timer (`cheme-autodeploy.timer`, every 2 minutes) runs
  `/usr/local/sbin/cheme-autodeploy` (copy in `deploy/`). If `origin/main` has a new
  commit it fast-forwards `/root/cheme-calc`, runs `docker compose up -d --build`,
  prunes old images, then checks `http://localhost:8200/api/health`.
- A failed build leaves the old container running. A build that starts but fails the
  health check stays running, and the deploy log says `Health check: HTTP …`.
- If anyone edits files in `/root/cheme-calc` on the server, the fast-forward fails and
  nothing deploys until they're put back.
- `docker-compose.yml`: container `cheme-calc-web-1`, `127.0.0.1:8200` only (not
  public), `mem_limit: 200m`, `restart: unless-stopped`, reads `.env`.
- Host Caddy (`/etc/caddy/Caddyfile`) has `cheme.hyrumjones.com { reverse_proxy
  127.0.0.1:8200 }` and handles HTTPS. Never add a Caddy container.
- Secrets: `/root/cheme-calc/.env`, mode 600, git-ignored. None needed yet; list
  new ones in `.env.example` (names only). The owner enters secret values themselves;
  never ask for them in chat, print them, or `cat` the file.
- CI runs the same `docker compose up --build` and health check, so only merge PRs
  whose checks pass.
- Files in `deploy/` are reference copies; editing them changes nothing on the
  server until someone reinstalls them (needs the owner's approval).

### One-time setup (already done once the site answers)

On the server, as root (the owner runs this; cloud sessions can't reach the server):

```sh
git clone https://github.com/hyrum0-a11y/cheme-calc /root/cheme-calc; sh /root/cheme-calc/deploy/setup.sh
```

`deploy/setup.sh` is safe to re-run. It creates `.env`, stops if port 8200 is taken,
starts the app, adds the Caddy block (backup, `caddy validate`, restore on failure,
then reload), installs and enables the timer, and checks every site.

### Checking a deploy (on the server)

- Deploy log: `journalctl -u cheme-autodeploy --no-pager -n 30`
- Timer: `systemctl list-timers cheme-autodeploy.timer --no-pager`
- App: `cd /root/cheme-calc && docker compose ps && docker compose logs --tail 100`
- From anywhere: `curl -s https://cheme.hyrumjones.com/api/health`
- Deploy now: `systemctl start cheme-autodeploy.service`. Turn off:
  `systemctl disable --now cheme-autodeploy.timer`.
