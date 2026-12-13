"""Building blocks for describing a formula."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Mapping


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
class Preset:
    """Named set of input values, e.g. a product's z and M for Faraday's law."""

    id: str
    name: str
    values: Mapping[str, tuple[float, str]]  # variable key -> (value, unit)


# Extra results shown with a solution: gets every variable's value in its `dimension`
# unit (inputs and the solved one) and returns {label: text}.
ExtrasFn = Callable[[Mapping[str, float]], dict[str, str]]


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
    category: str = "General"  # groups calculators in the picker
    constant: str = "1"  # a pint expression, e.g. "molar_gas_constant"
    notes: tuple[str, ...] = field(default_factory=tuple)
    presets: tuple[Preset, ...] = field(default_factory=tuple)  # first one is applied by default
    # "Definitions & assumptions" tab: what each variable means, when the formula is valid
    definitions: Mapping[str, str] = field(default_factory=dict)  # variable key (or constant) -> text
    assumptions: tuple[str, ...] = field(default_factory=tuple)
    references: tuple[str, ...] = field(default_factory=tuple)
    extras: ExtrasFn | None = field(default=None, compare=False)

    def var(self, key: str) -> Variable:
        for v in self.variables:
            if v.key == key:
                return v
        raise KeyError(key)
