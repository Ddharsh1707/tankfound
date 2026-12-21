"""Pile groups and the concrete members that sit on them.

Pile capacities are never computed here: the safe compression, tension and
lateral capacities come from the geotechnical report / pile load tests (IS 2911)
and are compared with the loads the piles receive.

Pile loads: rigid cap, P_i = W/n + M x_i / sum(x^2)   (statics).
Ring of n piles at diameter Dp: sum(x^2) = n Dp^2 / 8, x_max = Dp/2  ->  W/n + 4M/(n Dp).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# IS 456:2000 Table 20, tau_c,max (N/mm2). Clause IS456.40.2.3 stays unverified until checked.
_TAU_MAX = {15: 2.5, 20: 2.8, 25: 3.1, 30: 3.5, 35: 3.7, 40: 4.0}


def tau_c_max(fck: float) -> float:
    g = max(k for k in _TAU_MAX if k <= max(15, min(fck, 40)))
    return _TAU_MAX[g]


@dataclass(frozen=True)
class Layout:
    positions: list[tuple[float, float]]
    n: int
    sum_x2: float      # about a diameter, m2
    x_max: float       # m


def ring_layout(Dp: float, n: int) -> Layout:
    if n < 3:
        raise ValueError("A ring needs at least 3 piles")
    pos = [(Dp / 2 * math.cos(2 * math.pi * i / n), Dp / 2 * math.sin(2 * math.pi * i / n)) for i in range(n)]
    return Layout(pos, n, n * Dp * Dp / 8.0, Dp / 2.0)


def grid_layout(Rr: float, s: float, edge: float) -> Layout:
    """Square grid of spacing s centred on the raft, piles no closer than `edge` to the raft edge."""
    if s <= 0 or edge < 0:
        raise ValueError("Pile spacing must be > 0 and edge distance >= 0")
    rmax = Rr - edge
    if rmax <= 0:
        raise ValueError("Edge distance leaves no room for piles")
    k = int(math.floor(rmax / s))
    pos = [(i * s, j * s) for i in range(-k, k + 1) for j in range(-k, k + 1)
           if math.hypot(i * s, j * s) <= rmax + 1e-9]
    sx2 = sum(x * x for x, _ in pos)
    xm = max(abs(x) for x, _ in pos)
    if xm == 0:
        raise ValueError("Grid gives a single pile; reduce the spacing")
    return Layout(pos, len(pos), sx2, xm)


def pile_loads(W: float, M: float, lay: Layout) -> tuple[float, float]:
    """(max, min) pile load, kN (compression positive)."""
    d = M * lay.x_max / lay.sum_x2
    return W / lay.n + d, W / lay.n - d


def punching(Vu_kN: float, d_mm: float, dp_mm: float, fck: float) -> tuple[float, float, float]:
    """Circular pile under a slab: b0 = pi (dp + d) at d/2 from the face; ks = 1 for a circle.
    Returns (b0 mm, tau_v MPa, tau_c' MPa)."""
    b0 = math.pi * (dp_mm + d_mm)
    tv = Vu_kN * 1000.0 / (b0 * d_mm)
    return b0, tv, 0.25 * math.sqrt(fck)


@dataclass(frozen=True)
class FlatSlab:
    c_eq: float
    Ln: float
    M0: float
    neg_cs: float     # column-strip negative moment per metre (top), kNm/m
    pos_cs: float     # column-strip positive moment per metre (bottom), kNm/m


def flat_slab_interior(w_kPa: float, s: float, dp: float) -> FlatSlab:
    """Interior panel of a square pile grid treated as a flat slab (direct design method)."""
    c_eq = math.sqrt(math.pi / 4.0) * dp            # equal-area square
    Ln = max(s - c_eq, 0.65 * s)
    M0 = w_kPa * s * Ln * Ln / 8.0                   # W = w l2 Ln, M0 = W Ln / 8
    strip = 0.5 * s                                  # column strip: 0.25 l2 each side
    return FlatSlab(c_eq, Ln, M0, 0.75 * 0.65 * M0 / strip, 0.60 * 0.35 * M0 / strip)


def ring_beam(w_kN_m: float, L: float) -> tuple[float, float]:
    """Closed ring of equal spans under uniform load: by symmetry every span is fixed-ended.
    Returns (support moment wL^2/12, span moment wL^2/24). Curvature torsion is neglected."""
    return w_kN_m * L * L / 12.0, w_kN_m * L * L / 24.0
