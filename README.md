# ChemE-Calc

Chemical engineering calculators with real unit handling, built for my own use
first and shareable later. One mobile-friendly website that installs on a phone
as an app (PWA), so a single codebase serves web and mobile.

## What it does today

- **Reynolds number** (Re = ρvD/μ): solve for any variable, shows laminar / transitional / turbulent.
- **Ideal gas law** (PV = nRT): solve for any variable, °C/°F/K/°R, kPa/atm/psi/bar, L/m³/ft³, mol/lbmol.

- **Electrolysis** (set up for chlor-alkali, Cl₂ from brine): Faraday's law, production
  rate (t/day from current × cells), specific energy (kWh/t) and current density. Pick a
  product (Cl₂, NaOH, H₂, O₂, Na, Cu, Al) to fill z and M; Cl₂ results also show NaOH, H₂,
  salt and water use, and gas volumes: standard (Nm³ at 0 °C/1 atm and SCF at 60 °F/14.696
  psia) and, with optional operating T and P (gauge or absolute), actual m³/h and ACFM, dry
  or water-saturated. Real-gas Z for Cl₂, H₂ and O₂ comes from CoolProp.
- **Cell voltage from reduction potentials** (in Electrolysis): E = E°cat − E°an corrected
  to your temperature (dE°/dT and optional ΔCp°) and gas pressures (gauge or absolute, dry
  or wet) with the Nernst equation; solve for E, either E°, T, Q, n or dE°/dT. Cell presets:
  chlor-alkali, O₂-depolarised cathode, HCl, alkaline and PEM water electrolysis, H₂–O₂ fuel
  cell, Daniell. Shows ΔG, decomposition voltage and the thermoneutral voltage. For
  chlor-alkali, brine (g/L NaCl) and caustic (wt % NaOH) strengths give the ion and water
  activities (Pitzer for NaCl; Hamer & Wu + Olsson enthalpies for strong NaOH, 0–100 °C).
- **Caustic (NaOH) multiple-effect evaporator** (in Electrolysis): e.g. membrane caustic
  32 → 50 %, 1–4 effects, forward or backward feed, equal area per effect. Gives live steam,
  economy, steam per ton NaOH, and per effect the pressure, boiling point and its elevation
  (BPE), concentration, evaporation, duty, ΔT and area. Liquor enthalpy includes the heat of
  dilution and boiling points follow the Dühring lines (Olsson et al. 1997 NaOH–water
  correlations); steam from IAPWS-95. Solve for steam, throughput or either concentration.
  Optional brine-heated stage between effect 3 and effect 2 (hot depleted brine as the heat
  source): its duty, boiling point, evaporation, area and the steam it saves.
- **Propulsion**: rocket thrust F = ṁ·vₑ + (Pₑ − Pₐ)·Aₑ (solve for any variable; shows
  kgf/lbf, Isp, pressure thrust, sea-level vs vacuum, nozzle expansion), and rocket
  acceleration in g (a = N·ṁ·c/m) with real-engine presets (Merlin 1D, F-1, RD-180, Raptor 2,
  RS-25, RL10, AJ10, Shuttle SRB, SPT-100, NSTAR), thrust-to-weight and net liftoff acceleration.
- **Heat transfer**: heat duty Q = ṁ·cp·ΔT and Q = ṁ·λ (steam and Cl₂ latent-heat presets);
  exchanger design Q = U·A·F·LMTD (counter, co-current, 1–3 shell passes with the exact F
  factor; solve for any temperature too); ε-NTU rating with outlet temperatures (incl.
  cross-flow); overall U from film, wall and fouling resistances (shows controlling
  resistance and capacity lost to fouling; tube-material presets incl. titanium and nickel);
  tube-side film coefficient (Gnielinski or Dittus-Boelter, loads ρ, μ, cp, k from a fluid);
  Darcy-Weisbach pressure drop with Colebrook friction factor.
- **Everyday calculators** (simple formulas, lots of units, solve for any variable):
  - Gases: combined gas law, partial pressure (Dalton), gas density and molar volume (gas
    presets, Z look-up), adiabatic compressor power and outlet temperature.
  - Fluid flow: pump power, pressure ↔ head, NPSH available (with NPSHr margin), control valve
    Cv/Kv (liquid), orifice or nozzle flow, Bernoulli / mechanical energy balance.
  - Solutions & mixing: dilution C₁V₁ = C₂V₂ and by weight %, concentration converter (wt %,
    mol/L, g/L, molality, mole fraction), mixing temperature of two streams, pH ↔ [H⁺]/[OH⁻].
  - Vapor pressure & humidity: Antoine equation (10 liquids incl. water, Cl₂, NH₃; any handbook
    constants), humidity ratio and dew/frost point.
  - Tanks: volume ↔ level for vertical and horizontal cylinders and spheres, fill time, gravity
    drain time.
  - Heat loss through a wall and from an insulated pipe; energy cost and material/steam cost.
  - Pressure inputs accept gauge units (psig, barg, kPag) wherever an atmospheric pressure box is shown.
- **Definitions & assumptions**: every calculator (and the Properties tab) has a second
  tab explaining each variable, when the formula is valid, and references.
- **Fluid properties**: density, viscosity, Cp, k, enthalpy, saturation T/P and more
  for water/steam (IAPWS-95) and 130+ other fluids (air, N₂, CO₂, NH₃, hydrocarbons,
  alcohols, refrigerants...) at any temperature and pressure, or saturated. Tick
  properties and "Send" them to an equation (e.g. ρ, μ → Reynolds; T, P → ideal
  gas), or use "Load ρ, μ from a fluid" inside the Reynolds calculator. The fluid
  name and state travel with the values (and are saved with the calculation).
  "Compare" shows two fluids or states side by side. Data from
  [CoolProp](http://www.coolprop.org/).
- **Accounts + saved calculations**: sign in, tap Save, and see your saved
  calculations on any device (web or installed phone app). Open one to load it
  back into the calculator, or rename / delete it.

- **Solutions in water** (Properties tab, "Solution in water"): caustic soda (NaOH), brine
  (NaCl), KOH, HCl, H₂SO₄, KCl, Na₂SO₄, Na₂CO₃, CaCl₂, NaClO₃ at a concentration (wt %, g/L,
  mol/L, mol/kg) and temperature: density, viscosity, heat capacity, estimated thermal
  conductivity, Prandtl, specific gravity / °Bé / °Tw, and for NaOH and NaCl the boiling point
  and its elevation. Laliberté's models; Olsson et al. for NaOH heat capacity and boiling.
- **Input helpers** in the calculators: "Look up" beside every fluid-property input (ρ, μ, cp,
  k) fills it from a pure fluid or a solution at your T and P, and can fill the others at the
  same time; "Typical values" for pipe roughness; velocities (Reynolds, pressure drop, tube-side h)
  can be entered as a volume or mass flow instead (Velocity / Volume flow / Mass flow switch),
  turned into v with the pipe diameter (and ρ).
- **Table** (spreadsheet): pick a calculator and what to solve for, then a row per case.
  Type or paste columns straight from Excel or Google Sheets, fill a column with an evenly
  spaced series (e.g. current 100 → 200 kA in 11 steps), or load your saved runs. Each
  column has a unit; a cell can carry its own (`25 psig`). Results and every calculated
  extra appear per row; change "Solve for" to back-solve the same cases. Download as CSV.
  The table is kept in the browser between visits.
- **CSV export** of saved calculations: one file per calculator, or everything at once
  (Saved tab). A value and a unit column per variable, plus every calculated extra.

### From Python

The formula engine is a plain Python package, so scripts and notebooks use the same formulas:

```python
from chemecalc import solve, solve_table

solve("ideal_gas", "V", {"P": (1, "atm"), "n": (1, "mol"), "T": (0, "degC")}, "L").value  # 22.41

rows = solve_table("production_rate", "mdot",
                   [{"I": i} for i in (100, 150, 200)],          # kA (the column default below)
                   units={"I": "kA", "mdot": "short_ton/day"},
                   common={"N": 40, "M": 70.906, "z": 2, "eff": 95})
[round(r["value"], 1) for r in rows]   # [133.0, 199.5, 266.0]; a bad row gives {"error": ...}
# pandas: pd.DataFrame([{**r["extras"], "mdot": r["value"]} for r in rows])
```

Mix units freely (e.g. density in lbm/ft³ with diameter in cm); everything is
converted through [pint](https://pint.readthedocs.io/).

## Roadmap

1. **PWA calculators** (done)
2. **Deploy** at https://cheme.hyrumjones.com in Docker on Linode; merging to `main` auto-deploys within ~2 minutes (see CLAUDE.md, "Deploy steps")
3. **Accounts + shared database** (done): sign-in and saved calculations in one SQLite database on the server
4. **Spreadsheet + Python** (first version): Table tab, CSV export, `chemecalc.solve_table` for scripts

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
COOKIE_SECURE=false uvicorn app.main:app --reload   # http://localhost:8000, DB in ./cheme.db
pytest
```

Or with Docker:

```bash
cp .env.example .env && docker compose up --build   # http://localhost:8200 (same as the server)
```

## Layout

| Path | What |
| --- | --- |
| `chemecalc/` | Formula engine, pure Python, no web code. Reused by the API, the Table tab and Python scripts (`solve`, `solve_table`). |
| `chemecalc/properties.py` | Fluid property lookup (CoolProp), unit-aware, no web code. |
| `chemecalc/solutions.py` | Aqueous solution properties (Laliberté models; NaOH and NaCl boiling points). |
| `chemecalc/flow.py` | Velocity from a volumetric or mass flow and pipe diameter. |
| `chemecalc/naoh.py` | NaOH–water vapour pressure, boiling point and enthalpy (Olsson et al. 1997). |
| `app/main.py` | FastAPI: `GET /api/calculators`, `POST /api/calculators/{id}/solve`, `GET /api/substances`, `POST /api/properties`, `/api/auth/*`, `POST /api/calculators/{id}/table` (many rows), `GET /api/solutions`, `POST /api/solution`, `POST /api/velocity`, `/api/auth/*`, `/api/calculations` (saved), `GET /api/calculations.csv`, serves the PWA. |
| `app/db.py`, `app/models.py`, `app/migrations/` | SQLAlchemy database (SQLite file) and Alembic migrations, applied at startup. |
| `app/auth.py` | Accounts: scrypt password hashes, session cookie, sign-up rules. |
| `app/static/` | The PWA: plain HTML/CSS/JS, manifest, service worker, icons. No build step. |
| `tests/` | pytest suite, run by CI on every PR. |
| `docker-compose.yml`, `deploy/` | Server deploy: compose file, auto-deploy timer, one-time `setup.sh`. |
