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
    definitions={
        "P": "Absolute pressure (gauge pressure + atmospheric pressure).",
        "V": "Total volume occupied by the gas.",
        "n": "Amount of gas in moles (for a mixture, the total moles of all components).",
        "T": "Absolute temperature (°C and °F inputs are converted to K).",
        "R": "Universal gas constant, 8.314462618 J/(mol·K) (exact, SI 2019).",
    },
    assumptions=(
        "Molecules have negligible volume and no intermolecular forces, so the compressibility factor Z = PV/(nRT) = 1.",
        "Good (error within about 1–2 %) for permanent gases such as air, N₂, O₂, H₂, He, Ar near ambient temperature "
        "up to roughly 10 bar.",
        "Poor near saturation, at high pressure (reduced pressure P/Pc not ≪ 1), at low reduced temperature, and for "
        "condensable vapours such as steam near its boiling point, CO₂ near ambient, NH₃ or Cl₂ under pressure.",
        "Check with the Properties tab: its compressibility factor Z shows how far a real gas is from ideal. "
        "For a real gas, PV = Z·nRT.",
        "Gas phase only; no condensation or chemical reaction.",
    ),
    references=("Smith, Van Ness & Abbott, Introduction to Chemical Engineering Thermodynamics, Ch. 3.",),
)
