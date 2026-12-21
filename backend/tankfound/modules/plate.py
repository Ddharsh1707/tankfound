"""Circular raft as a free axisymmetric Kirchhoff plate (rigid-raft contact pressure).

Loads (all axisymmetric):
  w  uniform downward load on r < R      (liquid head + bottom plate), kPa
  P  downward ring load at r = R         (shell + roof per metre of circumference), kN/m
  q  uniform upward soil reaction on r < Rr (rigid method: q = total / area), kPa
The raft's own weight is carried by its own share of the reaction and causes no moment.
Equilibrium is required: w R^2/2 + P R = q Rr^2/2.

With F(r) = integral_0^r p s ds, G = integral F/s ds, H = integral s G ds (all closed form)
the plate equation gives
  Mr = -[G - (1-nu) H/r^2 + c (1+nu)/2]
  Mt = -[nu G + (1-nu) H/r^2 + c (1+nu)/2]
with c fixed by the free edge Mr(Rr) = 0, and radial shear Q = F/r.
Positive moment = tension at the bottom face. Checked in tests against the simply supported
plate under uniform load, Mr(0) = (3 + nu) w a^2 / 16.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class PlateLoads:
    R: float      # shell radius, m
    Rr: float     # raft radius, m
    w: float      # kPa down on r < R
    P: float      # kN/m down at r = R
    q: float      # kPa up on r < Rr
    nu: float

    def __post_init__(self) -> None:
        if not 0 < self.R <= self.Rr:
            raise ValueError("Raft radius must be at least the shell radius")
        if not 0 <= self.nu < 0.5:
            raise ValueError("Poisson's ratio must be in [0, 0.5)")


def balanced_q(R: float, Rr: float, w: float, P: float) -> float:
    """Uniform reaction that balances w on r < R and P at R."""
    return (w * R * R / 2.0 + P * R) * 2.0 / (Rr * Rr)


def _FGH(L: PlateLoads, r: float) -> tuple[float, float, float]:
    R, w, P, q = L.R, L.w, L.P, L.q
    if r <= R:
        return (w - q) * r * r / 2, (w - q) * r * r / 4, (w - q) * r ** 4 / 16
    A = w * R * R / 2 + P * R
    F = A - q * r * r / 2
    G = (w - q) * R * R / 4 + A * math.log(r / R) - q * (r * r - R * R) / 4
    H = ((w - q) * R ** 4 / 16 + (w - q) * R * R / 4 * (r * r - R * R) / 2
         + A * (r * r / 2 * math.log(r / R) - (r * r - R * R) / 4)
         - q / 4 * ((r ** 4 - R ** 4) / 4 - R * R * (r * r - R * R) / 2))
    return F, G, H


def _c(L: PlateLoads) -> float:
    _, G, H = _FGH(L, L.Rr)
    return -2.0 * (G - (1 - L.nu) * H / L.Rr ** 2) / (1 + L.nu)


def moments(L: PlateLoads, r: float) -> tuple[float, float, float]:
    """(Mr, Mt, Q) at radius r, kNm/m and kN/m."""
    c = _c(L)
    r = max(r, 1e-9)
    F, G, H = _FGH(L, r)
    k = c * (1 + L.nu) / 2
    Mr = -(G - (1 - L.nu) * H / r ** 2 + k)
    Mt = -(L.nu * G + (1 - L.nu) * H / r ** 2 + k)
    return Mr, Mt, F / r


@dataclass(frozen=True)
class Envelope:
    m_pos: float      # largest sagging moment (bottom tension), kNm/m
    r_pos: float
    m_neg: float      # largest hogging moment magnitude (top tension), kNm/m
    r_neg: float


def envelope(L: PlateLoads, n: int = 600) -> Envelope:
    rs = [L.Rr * i / n for i in range(1, n + 1)] + [L.R]
    pos, rp, neg, rn = 0.0, 0.0, 0.0, 0.0
    for r in rs:
        Mr, Mt, _ = moments(L, r)
        for m in (Mr, Mt):
            if m > pos:
                pos, rp = m, r
            if -m > neg:
                neg, rn = -m, r
    return Envelope(pos, rp, neg, rn)
