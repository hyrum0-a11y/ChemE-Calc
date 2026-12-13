from chemecalc.model import PowerLawFormula, Variable

IDEAL_GAS = PowerLawFormula(
    id="ideal_gas",
    name="Ideal gas law",
    category="Gases",
    equation="P·V = n·R·T",
    description="Relates pressure, volume, amount and temperature of an ideal gas.",
    variables=(
        Variable("P", "Pressure (absolute)", "P", "Pa", "kPa", ("Pa", "kPa", "MPa", "bar", "atm", "psi", "mmHg"),
                 property="pressure"),
        Variable("V", "Volume", "V", "m**3", "m**3", ("m**3", "L", "mL", "ft**3", "gal")),
        Variable("n", "Amount of substance", "n", "mol", "mol", ("mol", "kmol", "lb_mol")),
        Variable("T", "Temperature", "T", "K", "K", ("K", "degC", "degF", "degR"),
                 property="temperature"),
    ),
    # R = P * V / (n * T)
    exponents={"P": 1, "V": 1, "n": -1, "T": -1},
    constant="molar_gas_constant",
    notes=("Use absolute pressure, not gauge.", "R = 8.314462618 J/(mol·K)."),
)
