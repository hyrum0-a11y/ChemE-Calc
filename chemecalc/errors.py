"""Errors shared by the engine (kept apart so any module can import it without cycles)."""


class CalcError(ValueError):
    """Bad input: unknown variable, wrong units, non-physical value, ..."""
