"""Building blocks for describing a formula."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping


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
    # (diameter key, density key): the UI lets you enter a volumetric or mass flow instead of this velocity
    flow: tuple[str, str] | None = None
    choices: tuple[tuple[str, float, str], ...] = ()  # typical values to pick from: (label, value, unit)
    # (value, unit) used when the input is left out, e.g. Z = 1 in the gas law; the UI prefills it
    default: tuple[float, str] | None = None


@dataclass(frozen=True)
class Preset:
    """Named set of input values, e.g. a product's z and M for Faraday's law."""

    id: str
    name: str
    values: Mapping[str, tuple[float, str]]  # variable key -> (value, unit)


@dataclass(frozen=True)
class Condition:
    """Optional input that is never solved for but refines the extra results, e.g. the
    operating temperature and pressure a gas volume is reported at.

    A quantity condition has a `dimension`; a choice condition has `dimension=None` and
    its options' ids in `units` (the chosen id travels as the input's unit).
    """

    key: str
    name: str
    symbol: str
    dimension: str | None
    units: tuple[str, ...]  # suggested units (first = default), or the choice ids
    default: tuple[float, str] | None = None  # prefilled value and unit; None = left blank
    labels: Mapping[str, str] = field(default_factory=dict)  # choice id -> label shown
    positive: bool = True  # quantity must be > 0 (False e.g. for a signed coefficient)


# Extra results shown with a solution: gets every variable's value in its `dimension`
# unit (inputs and the solved one) and returns {label: text}. Conditions given are in the
# mapping too: quantities in their `dimension` unit (pressures absolute), choices as their id.
ExtrasFn = Callable[[Mapping[str, Any]], dict[str, str]]


@dataclass(frozen=True, kw_only=True)
class Formula:
    """What every calculator has: its variables and the text the UI shows."""

    id: str
    name: str
    equation: str
    description: str
    variables: tuple[Variable, ...]
    category: str = "General"  # groups calculators in the picker
    notes: tuple[str, ...] = field(default_factory=tuple)
    presets: tuple[Preset, ...] = field(default_factory=tuple)  # first one is applied by default
    preset_label: str = "Product"  # label of the preset picker
    preset_custom: str = "Custom (enter z and M)"  # its "no preset" option
    # "Definitions & assumptions" tab: what each variable means, when the formula is valid
    definitions: Mapping[str, str] = field(default_factory=dict)  # variable key (or constant) -> text
    assumptions: tuple[str, ...] = field(default_factory=tuple)
    references: tuple[str, ...] = field(default_factory=tuple)
    extras: ExtrasFn | None = field(default=None, compare=False)
    conditions: tuple[Condition, ...] = field(default_factory=tuple)  # optional; feed `extras` (and an
    # ExplicitFormula's solve_fn), never solved for
    conditions_label: str = "Operating conditions (for actual gas volume)"  # heading of the conditions box
    solvable: tuple[str, ...] | None = None  # variables offered in "Solve for"; None = all

    def var(self, key: str) -> Variable:
        for v in self.variables:
            if v.key == key:
                return v
        raise KeyError(key)


@dataclass(frozen=True, kw_only=True)
class PowerLawFormula(Formula):
    """A formula of the form  constant = prod(var_i ** exponent_i).

    Any variable can be solved for in closed form, which covers many ChemE
    relations (Reynolds, ideal gas, Prandtl, Nusselt correlations, ...).
    """

    exponents: dict[str, float]
    constant: str = "1"  # a pint expression, e.g. "molar_gas_constant"


# Solves an ExplicitFormula: (solve_for, known values in each variable's `dimension`
# unit, plus any conditions given, as for extras) -> the unknown in its `dimension` unit.
# Raises CalcError for inputs with no answer.
SolveFn = Callable[[str, Mapping[str, float]], float]


@dataclass(frozen=True, kw_only=True)
class ExplicitFormula(Formula):
    """A formula that isn't a power law (e.g. a sum), with a hand-written solve for each
    variable, e.g. rocket thrust F = mdot*ve + (Pe - Pa)*Ae."""

    solve_fn: SolveFn = field(compare=False)
