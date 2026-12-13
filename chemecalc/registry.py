from chemecalc.formulas.electrolysis import CURRENT_DENSITY, FARADAY, PRODUCTION_RATE, SPECIFIC_ENERGY
from chemecalc.formulas.ideal_gas import IDEAL_GAS
from chemecalc.formulas.reynolds import REYNOLDS
from chemecalc.model import PowerLawFormula

CALCULATORS: dict[str, PowerLawFormula] = {f.id: f for f in (
    REYNOLDS, IDEAL_GAS, FARADAY, PRODUCTION_RATE, SPECIFIC_ENERGY, CURRENT_DENSITY)}


def get_calculator(calc_id: str) -> PowerLawFormula:
    try:
        return CALCULATORS[calc_id]
    except KeyError:
        raise KeyError(f"Unknown calculator '{calc_id}'") from None
