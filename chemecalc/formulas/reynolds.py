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
        Variable("v", "Velocity", "v", "m/s", "m/s", ("m/s", "cm/s", "ft/s", "km/h", "mph")),
        Variable("D", "Characteristic length (pipe diameter)", "D", "m", "m", ("m", "cm", "mm", "in", "ft")),
        Variable("mu", "Dynamic viscosity", "μ", "Pa*s", "Pa*s", ("Pa*s", "mPa*s", "cP", "P", "lbm/(ft*s)"),
                 property="viscosity"),
    ),
    # 1 = rho * v * D / (mu * Re)
    exponents={"rho": 1, "v": 1, "D": 1, "mu": -1, "Re": -1},
    notes=("Pipe-flow regimes: laminar < 2300, transitional 2300–4000, turbulent > 4000.",),
    extras=lambda v: {"regime": flow_regime(v["Re"])},
)


def flow_regime(re: float) -> str:
    if re < 2300:
        return "laminar"
    if re <= 4000:
        return "transitional"
    return "turbulent"
