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
   (done) SQLite file in a Docker volume + SQLAlchemy/Alembic. Chosen over a Postgres
   container to fit the 200 MB memory cap on a 1 GB Linode; switch later by setting
   `DATABASE_URL` (models and migrations are portable).
   Electrolysis batch 2 (on hold, Rum's call): Tafel, cell-voltage breakdown,
   reversible/thermoneutral voltage, efficiencies, heat generation.
4. **Spreadsheet + Python**: spreadsheet-style tables and a Python API/package that
   reuse `chemecalc` formulas directly. First version: Table tab (row per case, one
   calculator), CSV export of saved calcs, `chemecalc.solve_table`. Not done: cell formulas
   that reference other cells or chain calculators, Python cells in the app.

## Rules of the method

- Every change: new branch → code + tests → PR. CI re-runs tests. Rum reviews and merges.
- Never push to `main` directly. Never hand-edit the server; change the repo and let deploy run.
- Secrets only in the server `.env` (never committed). `.env` is gitignored.
- Keep README.md and this file current when the plan or deploy steps change.

## Architecture

- `chemecalc/`: pure-Python formula engine (pint for units). No web imports here, so
  steps 3–4 can reuse it.
  - `model.py`: `Variable`, `Formula` (shared fields) and two kinds: `PowerLawFormula` (constant = Π xᵢ^aᵢ,
    solvable for any xᵢ) and `ExplicitFormula` (a hand-written `solve_fn` per variable, for sums such as
    rocket thrust F = ṁ·vₑ + (Pₑ − Pₐ)·Aₑ). `preset_label`/`preset_custom` name the preset picker.
    An `ExplicitFormula`'s `solve_fn` also gets the conditions given (e.g. heat exchanger flow
    arrangement); `conditions_label` titles their box. Without a closed form, solve with
    `numeric.find_root`/`find_roots` on a relative residual (computed/target − 1).
  - `formulas/*.py`: one file per formula (or family, e.g. `electrolysis.py`). Register new
    ones in `registry.py`. Optional per formula: `category` (groups the picker), `presets`
    (named input sets, first applied by default, e.g. product z and M), and `extras`
    (function of all values in SI → extra result lines, e.g. Reynolds regime, chlor-alkali
    co-products). Every formula must also give `definitions` (one per variable, plus
    constants), `assumptions` and ideally `references`: the UI's "Definitions &
    assumptions" tab shows them and a test fails if a variable has no definition. Optional
    `conditions` (`Condition`: quantity or choice, never solved for) feed `extras` only, e.g.
    operating T/P for actual gas volume; gauge units (psig, kPag, barg) get `P_atm` added.
    `Variable.default` (value, unit) is used when that input is left out and prefilled in the UI (Z = 1 in
    the gas law, so old saves and Python calls still work).
    `solvable` limits the "Solve for" list (None = every variable), e.g. the evaporator.
    A preset may also fill quantity conditions (e.g. gas moles ν in `redox.py`); `Condition(positive=False)`
    allows zero or negative values.
  - Everyday calculators: `formulas/gases.py`, `pumps.py`, `mixing.py` (incl. pH in `basics.py`), `vapor.py`,
    `tanks.py`, `basics.py`; shared unit lists, `P_ATM` condition and number formatting in `formulas/common.py`.
    Money is a pint unit (`USD`, `cent`; `$/kWh × kW = $/h`).
  - `solver.py`: `solve(calc_id, solve_for, inputs, output_unit)`; raises `CalcError` on bad input.
    Gauge units (psig, barg, kPag) work on any pressure variable and as output unit, using the
    `P_atm` condition if the formula has one, else 1 atm.
  - `table.py`: `solve_table(calc_id, solve_for, rows, units=, common=, output_unit=)`: many cases;
    a bad row gets `{"error"}` instead of raising. Backs `POST /api/calculators/{id}/table` and Python use.
  - `naoh.py`: NaOH–water vapour pressure / boiling point / enthalpy (Olsson et al. 1997), pinned
    to the steam tables at the pure-water end. Used by `formulas/evaporator.py` (multiple-effect
    caustic evaporator: iterative equal-area design, `design()` returns per-effect results;
    optional `Brine` stage heated by depleted brine after the first effect on the liquor path).
  - `brine.py`: chlor-alkali electrolyte activities for `formulas/redox.py`: NaCl γ± and a_w (Pitzer,
    PHREEQC pitzer.dat parameters), NaOH γ± (Hamer & Wu 25 °C table, T-corrected by Pitzer ≤ 6 m and
    Gibbs–Helmholtz with `naoh.py` enthalpies above).
  - `gas.py`: real-gas Z (CoolProp) and water saturation for standard/actual gas volumes.
  - `gas_mixture.py`: Z of a two-gas mixture: CoolProp's mixture model when it has the pair's binary parameters
    and the state is gas, else the virial estimate (Pitzer–Abbott B, Prausnitz combining rules); warns when a
    component would condense. `POST /api/gas-mixture`; the ideal gas Z "Look up" offers it as "Gas mixture".
  - `errors.py`: `CalcError` (re-exported by `solver`), kept apart to avoid import cycles.
  - `units.py`: the single shared pint `ureg`; add engineering unit aliases here (e.g. `s_Isp`,
    seconds of specific impulse as a velocity; `g_0` is pint's standard gravity).
  - `properties.py`: `lookup(substance, mode, T, P, phase, units)` via CoolProp (HEOS;
    water = IAPWS-95). Modes `tp`, `sat_t`, `sat_p`. Missing models return `None`, not an
    error. CoolProp is imported lazily and calls are serialised with a lock. It adds
    ~65 MB RAM, hence `mem_limit: 300m`.
  - `solutions.py`: aqueous solutions (NaOH, NaCl, KOH, HCl, H2SO4, …): Laliberté density/viscosity/cp
    parameter tables (warn outside the fitted range, blank when far outside), NaOH cp + boiling from
    `naoh.py`, NaCl boiling from `brine.py`, thermal conductivity as an ion-contribution estimate.
    Same result shape as `properties.lookup` (plus `composition`). `POST /api/solution`.
  - `flow.py`: velocity from Q or ṁ (+ρ) and D. `POST /api/velocity`.
  - A `Variable` with `property="density"` (a key in `properties.PROPS`) is a target of
    the Properties tab's "Send ticked values to" picker, and gets a "Look up" button in its
    calculator (pure fluid or solution; except `temperature`/`pressure`, the state itself).
    `Variable.flow=("D", "rho")` gives a velocity a Velocity / Volume flow / Mass flow switch
    (remembered per device; the flow is turned into v before each solve, `POST /api/velocity` and `/api/flow`); `Variable.choices`
    (label, value, unit) adds "Typical values" (e.g. pipe roughness).
- `app/main.py`: FastAPI JSON API + serves `app/static/` (the PWA) at `/`.
- `app/db.py`: engine from `DATABASE_URL` (default `sqlite:///cheme.db`; the image sets
  `sqlite:////data/cheme.db`). `migrate()` runs Alembic to head at startup.
- `app/models.py`: `User`, `LoginSession`, `Calculation`. A saved calculation keeps its
  inputs as entered (`{key: {value, unit}}`) plus the server-computed result, so step 4
  can re-run it or lay it out as a table row. `fluid` (JSON, nullable) records the fluid
  state that loaded some inputs (substance, phase, T, P, which inputs, edited flag). Schema change = edit models, then
  `alembic -c alembic.ini revision --autogenerate -m "..."`, check the file, commit it.
- `app/auth.py`: scrypt hashes (stdlib), random session token in an HttpOnly, Secure,
  SameSite=Lax cookie (only its sha256 is stored). First account is admin and always
  allowed; more sign-ups only with `ALLOW_SIGNUP=true` in the server `.env`. Failed
  logins throttled per username (in memory). `COOKIE_SECURE=false` for plain-http dev.
- `app/static/`: vanilla JS, no build step. Bump `VERSION` in `sw.js` when static files change.
  Layout: phones stack everything; at ≥960px `.split` puts inputs left and a sticky result panel
  right (calculators) or state inputs left and the property table right (Properties). Saved
  calculations: one comparison table per calculator, a column per save (newest left, with Open /
  ✎ rename / ✕ delete), a row per variable incl. the result (shaded where solved; ● marks rows
  that differ), then a "Calculated" section with every `extras` line. Scrolls sideways; row labels stick. Groups start collapsed. A blank save name
  becomes the local date and time. The server refuses (409) a save whose calculator, unknown,
  inputs and result unit match one the user already has; the name doesn't count.
- Table tab (`showTable` in `app.js`): one calculator, a row per case, unit per column (a cell may
  carry its own, "25 psig"); paste TSV from Excel, Fill series, Load saved, client-side CSV. Stored
  per calculator in `localStorage` (`cheme-grid:<id>`). Changing "Solve for" writes the old results
  into their column first, so it back-solves the same cases.
- `app/export.py`: `GET /api/calculations.csv[?calculator=]`, UTF-8 with BOM (for Excel), a value and
  a unit column per variable (the solved one holds the result), then extras.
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
  public), `mem_limit: 300m`, `restart: unless-stopped`, reads `.env`.
- Host Caddy (`/etc/caddy/Caddyfile`) has `cheme.hyrumjones.com { reverse_proxy
  127.0.0.1:8200 }` and handles HTTPS. Never add a Caddy container.
- Data: named volume `cheme-calc_cheme-data` at `/data` (SQLite `cheme.db`). It survives
  rebuilds and image prunes. Never run `docker compose down -v` (deletes it).
  Backup: `cd /root/cheme-calc && docker compose exec web python -m app.backup /data/backup.db && docker compose cp web:/data/backup.db ~/cheme-backup-$(date +%F).db`
- Settings: `/root/cheme-calc/.env`, mode 600, git-ignored. Only `ALLOW_SIGNUP` so far
  (optional, default off); list new ones in `.env.example` (names only). The owner enters secret values themselves;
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
