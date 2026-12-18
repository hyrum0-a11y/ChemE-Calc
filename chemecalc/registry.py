from chemecalc.formulas.electrolysis import CURRENT_DENSITY, FARADAY, PRODUCTION_RATE, SPECIFIC_ENERGY
from chemecalc.formulas.evaporator import EVAPORATOR
from chemecalc.formulas.heat_exchangers import DUTY_LATENT, DUTY_SENSIBLE, ENTU, LMTD, U_RES
from chemecalc.formulas.ideal_gas import IDEAL_GAS
from chemecalc.formulas.propulsion import ACCEL, THRUST
from chemecalc.formulas.redox import REDOX
from chemecalc.formulas.reynolds import REYNOLDS
from chemecalc.formulas.tube_side import DARCY, FILM
from chemecalc.model import Formula

CALCULATORS: dict[str, Formula] = {f.id: f for f in (
    REYNOLDS, IDEAL_GAS, FARADAY, PRODUCTION_RATE, SPECIFIC_ENERGY, CURRENT_DENSITY, REDOX, EVAPORATOR,
    THRUST, ACCEL, DUTY_SENSIBLE, DUTY_LATENT, LMTD, ENTU, U_RES, FILM, DARCY)}


def get_calculator(calc_id: str) -> Formula:
    try:
        return CALCULATORS[calc_id]
    except KeyError:
        raise KeyError(f"Unknown calculator '{calc_id}'") from None
