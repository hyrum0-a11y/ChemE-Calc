"""Root finding for ExplicitFormula solves that have no closed form."""

from __future__ import annotations

import math
from typing import Callable

from chemecalc.errors import CalcError

Residual = Callable[[float], "float | None"]  # None = no valid state at this x


def _eval(f: Residual, x: float) -> float | None:
    try:
        r = f(x)
    except (ValueError, ZeroDivisionError, OverflowError, CalcError):
        return None
    return r if r is not None and math.isfinite(r) else None


def find_roots(f: Residual, lo: float, hi: float, *, log: bool = False, n: int = 3000) -> list[float]:
    """Every root of f in (lo, hi), smallest first, found by scanning n points for a sign
    change and bisecting. A root right at the edge of where f is valid (e.g. a condensing
    side with T_in = T_out) counts too.

    f should be a relative residual (computed / target - 1), so a jump in f (e.g. at the
    laminar-turbulent switch) is caught and not returned as a root.
    """
    if log:
        a, b = math.log(lo), math.log(hi)
        xs = [math.exp(a + (b - a) * (i + 0.5) / n) for i in range(n)]
    else:
        xs = [lo + (hi - lo) * (i + 0.5) / n for i in range(n)]
    roots = []
    prev_x, prev_r = None, None
    for x in xs:
        r = _eval(f, x)
        if r is None:
            if prev_r is not None:  # left the valid region: is its edge a root?
                edge = _edge(f, prev_x, x)
                if edge is not None:
                    roots.append(edge)
        elif r == 0:
            roots.append(x)
        elif prev_x is not None and prev_r is None:  # entered the valid region
            edge = _edge(f, x, prev_x)
            if edge is not None:
                roots.append(edge)
        elif prev_r is not None and (prev_r < 0) != (r < 0):
            root = _bisect(f, prev_x, x, prev_r)
            if root is not None:
                roots.append(root)
        prev_x, prev_r = x, r
    return roots


def find_root(f: Residual, lo: float, hi: float, *, log: bool = False, n: int = 3000,
              what: str = "value", prefer: str = "last") -> float:
    """One root of f in (lo, hi): the "first" (smallest x) or "last" if there are several."""
    roots = find_roots(f, lo, hi, log=log, n=n)
    if not roots:
        raise CalcError(f"No {what} fits these inputs; check them")
    return roots[0] if prefer == "first" else roots[-1]


def _edge(f: Residual, good: float, bad: float) -> float | None:
    """The edge of the valid region between `good` and `bad`, if f is ~0 there."""
    for _ in range(200):
        m = 0.5 * (good + bad)
        if _eval(f, m) is None:
            bad = m
        else:
            good = m
        if abs(bad - good) <= 1e-15 * max(abs(good), abs(bad)):
            break
    r = _eval(f, good)
    return good if r is not None and abs(r) < 1e-9 else None


def _bisect(f: Residual, a: float, b: float, fa: float) -> float | None:
    for _ in range(200):
        m = 0.5 * (a + b)
        fm = _eval(f, m)
        if fm is None:
            return None
        if fm == 0:
            return m
        if (fm < 0) == (fa < 0):
            a, fa = m, fm
        else:
            b = m
        if abs(b - a) <= 1e-13 * max(abs(a), abs(b)):
            break
    x = 0.5 * (a + b)
    r = _eval(f, x)
    return x if r is not None and abs(r) < 1e-6 else None  # else a jump, not a root
