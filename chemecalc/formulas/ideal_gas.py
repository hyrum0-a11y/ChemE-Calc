from chemecalc.model import PowerLawFormula, Variable

IDEAL_GAS = PowerLawFormula(
    id="ideal_gas",
    name="Ideal gas law",
    category="Gases",
    equation="P·V = Z·n·R·T",
    description="Relates pressure, volume, amount and temperature of a gas. Z = 1 is the ideal gas; enter or look up Z "
                "for a real gas.",
    variables=(
        Variable("P", "Pressure (absolute)", "P", "Pa", "kPa", ("Pa", "kPa", "MPa", "bar", "atm", "psi", "mmHg"),
                 property="pressure"),
        Variable("V", "Volume", "V", "m**3", "m**3", ("m**3", "L", "mL", "ft**3", "gal")),
        Variable("n", "Amount of substance", "n", "mol", "mol", ("mol", "kmol", "lb_mol")),
        Variable("T", "Temperature", "T", "K", "K", ("K", "degC", "degF", "degR"),
                 property="temperature"),
        Variable("Z", "Compressibility factor", "Z", "dimensionless", "dimensionless", ("dimensionless",),
                 property="z", default=(1.0, "dimensionless")),
    ),
    # R = P * V / (Z * n * T)
    exponents={"P": 1, "V": 1, "n": -1, "T": -1, "Z": -1},
    constant="molar_gas_constant",
    notes=("Use absolute pressure, not gauge.", "R = 8.314462618 J/(mol·K)."),
    definitions={
        "P": "Absolute pressure (gauge pressure + atmospheric pressure).",
        "V": "Total volume occupied by the gas.",
        "n": "Amount of gas in moles (for a mixture, the total moles of all components).",
        "T": "Absolute temperature (°C and °F inputs are converted to K).",
        "Z": "Compressibility factor Z = PV/(nRT) of the gas at its T and P: 1 for an ideal gas (the default), below 1 "
             "where attractions dominate (most gases at moderate pressure), above 1 at high pressure. \"Look up\" gets Z "
             "for a pure gas from CoolProp at the T and P entered here. Solving for Z gives the real-gas Z from measured "
             "P, V, n and T.",
        "R": "Universal gas constant, 8.314462618 J/(mol·K) (exact, SI 2019).",
    },
    assumptions=(
        "With Z = 1 (the default): molecules have negligible volume and no intermolecular forces.",
        "Good (error within about 1–2 %) for permanent gases such as air, N₂, O₂, H₂, He, Ar near ambient temperature "
        "up to roughly 10 bar.",
        "Poor near saturation, at high pressure (reduced pressure P/Pc not ≪ 1), at low reduced temperature, and for "
        "condensable vapours such as steam near its boiling point, CO₂ near ambient, NH₃ or Cl₂ under pressure.",
        "For a real gas, enter Z or use \"Look up\" (pure fluids, CoolProp equation of state; air as a pseudo-pure "
        "fluid). Z is taken as fixed: when solving for P or T, Z depends on the answer, so press \"Look up\" again (it starts "
        "from the last result) and use the new Z (one or two passes are usually enough).",
        "Two-gas mixtures (\"Gas mixture\" in Look up, e.g. wet Cl₂): CoolProp's mixture model where it has fitted "
        "binary parameters for the pair (e.g. N₂/O₂, CO₂/CH₄), otherwise a virial estimate Z = 1 + B·P/(RT) with "
        "Pitzer–Abbott B and Prausnitz combining rules (kᵢⱼ = 0): good to about 1 % while Z stays above about 0.85; "
        "less accurate for strongly polar pairs such as water with ammonia. It warns when a component's partial "
        "pressure is above its vapour pressure (it would condense).",
        "Gas phase only; no condensation or chemical reaction.",
    ),
    references=("Smith, Van Ness & Abbott, Introduction to Chemical Engineering Thermodynamics, Ch. 3.",),
)
