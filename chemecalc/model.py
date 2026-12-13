"""Building blocks for describing a formula."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Variable:
    key: str
    name: str
    symbol: str
    dimension: str  # a unit string whose dimensionality inputs must match
    default_unit: str
    units: tuple[str, ...]  # suggested units shown in the UI; any compatible unit works
    positive: bool = True  # value must be > 0 (in absolute terms, e.g. Kelvin)
    property: str | None = None  # key in chemecalc.properties.PROPS this can be loaded from


@dataclass(frozen=True)
class PowerLawFormula:
    """A formula of the form  constant = prod(var_i ** exponent_i).

    Any variable can be solved for in closed form, which covers many ChemE
    relations (Reynolds, ideal gas, Prandtl, Nusselt correlations, ...).
    """

    id: str
    name: str
    equation: str
    description: str
    variables: tuple[Variable, ...]
    exponents: dict[str, float]
    constant: str = "1"  # a pint expression, e.g. "molar_gas_constant"
    notes: tuple[str, ...] = field(default_factory=tuple)

    def var(self, key: str) -> Variable:
        for v in self.variables:
            if v.key == key:
                return v
        raise KeyError(key)
