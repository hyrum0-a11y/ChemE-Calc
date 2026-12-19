from chemecalc.model import PowerLawFormula, Variable

REYNOLDS = PowerLawFormula(
    id="reynolds",
    name="Reynolds number",
    category="Fluid flow",
    equation="Re = ρ·v·D / μ",
    description="Ratio of inertial to viscous forces; predicts laminar vs turbulent flow.",
    variables=(
        Variable("Re", "Reynolds number", "Re", "dimensionless", "dimensionless", ("dimensionless",)),
        Variable("rho", "Density", "ρ", "kg/m**3", "kg/m**3", ("kg/m**3", "g/cm**3", "lbm/ft**3"),
                 property="density"),
        Variable("v", "Velocity", "v", "m/s", "m/s", ("m/s", "cm/s", "ft/s", "km/h", "mph"),
                 flow=("D", "rho")),
        Variable("D", "Characteristic length (pipe diameter)", "D", "m", "m", ("m", "cm", "mm", "in", "ft")),
        Variable("mu", "Dynamic viscosity", "μ", "Pa*s", "Pa*s", ("Pa*s", "mPa*s", "cP", "P", "lbm/(ft*s)"),
                 property="viscosity"),
    ),
    # 1 = rho * v * D / (mu * Re)
    exponents={"rho": 1, "v": 1, "D": 1, "mu": -1, "Re": -1},
    notes=("Pipe-flow regimes: laminar < 2300, transitional 2300–4000, turbulent > 4000.",),
    extras=lambda v: {"regime": flow_regime(v["Re"])},
    definitions={
        "Re": "Reynolds number: ratio of inertial to viscous forces. Dimensionless.",
        "rho": "Fluid density at the flow temperature and pressure.",
        "v": "Mean (bulk) velocity = volumetric flow / flow area, not the centreline velocity.",
        "D": "Characteristic length. Circular pipe: inside diameter. Other ducts: hydraulic diameter "
             "D_h = 4 × flow area / wetted perimeter (annulus: D_outer − D_inner).",
        "mu": "Dynamic (absolute) viscosity at the flow temperature. Kinematic viscosity ν = μ/ρ.",
    },
    assumptions=(
        "Newtonian fluid (viscosity independent of shear rate). Not valid as-is for slurries, polymer melts or other "
        "non-Newtonian fluids.",
        "Properties evaluated at the bulk (mean) fluid temperature.",
        "Single-phase, steady flow. Incompressible behaviour assumed for gases (Mach < 0.3).",
        "Regime limits 2300 / 4000 apply to flow inside circular pipes only. Other geometries differ: flat plate "
        "Re_x ≈ 5 × 10⁵; stirred tanks use Re = ρND²/μ (laminar < 10, turbulent > 10⁴).",
        "Transition is not sharp: it depends on pipe roughness, inlet conditions and disturbances.",
    ),
    references=("Perry's Chemical Engineers' Handbook, Sec. 6 (Fluid and Particle Dynamics).",),
)


def flow_regime(re: float) -> str:
    if re < 2300:
        return "laminar"
    if re <= 4000:
        return "transitional"
    return "turbulent"
