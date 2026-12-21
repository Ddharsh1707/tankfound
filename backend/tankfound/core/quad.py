"""Adaptive Gauss-Kronrod (G7-K15) quadrature in pure Python.

Replaces scipy.integrate so the engine has no compiled dependencies and gives the
same numbers on the server and in the browser (Pyodide). Accuracy is checked in
tests against closed-form solutions and against scipy where scipy is installed.
"""
from __future__ import annotations

import math
from typing import Callable

_XGK = (0.991455371120812639206854697526329, 0.949107912342758524526189684047851,
        0.864864423359769072789712788640926, 0.741531185599394439863864773280788,
        0.586087235467691130294144845693013, 0.405845151377397166906606412076961,
        0.207784955007898467600689403773245, 0.0)
_WGK = (0.022935322010529224963732008058970, 0.063092092629978553290700663189204,
        0.104790010322250183839876322541518, 0.140653259715525918745189590510238,
        0.169004726639267902826583426598550, 0.190350578064785409913256402421014,
        0.204432940075298892414161999234649, 0.209482141084727828012999174891714)
_WG = (0.129484966168869693270611432679082, 0.279705391489276667901467771423780,
       0.381830050505118944950369775488975, 0.417959183673469387755102040816327)


def _gk15(f: Callable[[float], float], a: float, b: float) -> tuple[float, float]:
    c, h = 0.5 * (a + b), 0.5 * (b - a)
    fc = f(c)
    k = fc * _WGK[7]
    g = fc * _WG[3]
    for j in range(7):
        x = h * _XGK[j]
        s = f(c - x) + f(c + x)
        k += _WGK[j] * s
        if j % 2 == 1:
            g += _WG[j // 2] * s
    return k * h, abs((k - g) * h)


def quad(f: Callable[[float], float], a: float, b: float, epsabs: float = 1e-10, epsrel: float = 1e-8,
         limit: int = 400) -> float:
    """Globally adaptive: always split the interval with the largest error estimate."""
    if a == b:
        return 0.0
    val, err = _gk15(f, a, b)
    parts = [(err, a, b, val)]
    total, total_err = val, err
    n = 1
    while total_err > max(epsabs, epsrel * abs(total)) and n < limit:
        parts.sort(key=lambda t: t[0])
        e, lo, hi, v = parts.pop()
        mid = 0.5 * (lo + hi)
        v1, e1 = _gk15(f, lo, mid)
        v2, e2 = _gk15(f, mid, hi)
        parts += [(e1, lo, mid, v1), (e2, mid, hi, v2)]
        total += v1 + v2 - v
        total_err += e1 + e2 - e
        n += 1
    return math.fsum(p[3] for p in parts)


def dblquad(func: Callable[[float, float], float], a: float, b: float, c: float, d: float,
            epsabs: float = 1e-10, epsrel: float = 1e-8) -> float:
    """Integral over x in [a, b] and y in [c, d] of func(y, x) (scipy's argument order)."""
    inner = lambda x: quad(lambda y: func(y, x), c, d, epsabs * 0.1, epsrel * 0.1)
    return quad(inner, a, b, epsabs, epsrel)
