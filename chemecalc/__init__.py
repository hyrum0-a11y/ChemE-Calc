"""ChemE-Calc formula engine.

Everything here is plain Python with no web dependencies, so the same
formulas power the web API, the Table (spreadsheet) tab and Python scripts
(``solve`` for one case, ``solve_table`` for many).
"""

from chemecalc.registry import CALCULATORS, get_calculator
from chemecalc.solver import CalcError, Result, solve
from chemecalc.table import solve_table

__all__ = ["CALCULATORS", "CalcError", "Result", "get_calculator", "solve", "solve_table"]
