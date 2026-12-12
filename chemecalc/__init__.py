"""ChemE-Calc formula engine.

Everything here is plain Python with no web dependencies, so the same
formulas can power the web API, spreadsheet tables and a Python API later.
"""

from chemecalc.registry import CALCULATORS, get_calculator
from chemecalc.solver import CalcError, Result, solve

__all__ = ["CALCULATORS", "CalcError", "Result", "get_calculator", "solve"]
