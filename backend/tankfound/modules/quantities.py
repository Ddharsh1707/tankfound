"""Module K - quantity take-off for a ringwall with strip footing.

Ring volumes use each component's own centroid diameter (Pappus), not the
shell diameter. Steel is reported by bar diameter at 7850 kg/m3, with a lap
allowance applied to continuous (circumferential) bars only.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

STEEL_KG_M3 = 7850.0


def bar_kg_per_m(dia_mm: float) -> float:
    return math.pi * (dia_mm / 1000.0) ** 2 / 4.0 * STEEL_KG_M3


@dataclass
class Quantities:
    lines: list[dict] = field(default_factory=list)
    steel_kg_by_dia: dict[float, float] = field(default_factory=lambda: defaultdict(float))

    def add(self, item: str, qty: float, unit: str, basis: str) -> None:
        self.lines.append({"item": item, "quantity": qty, "unit": unit, "basis": basis})

    def steel(self, dia: float, length_m: float) -> None:
        self.steel_kg_by_dia[dia] += length_m * bar_kg_per_m(dia)


def ring_length(D_shell: float, x_from_inner: float, xw: float) -> float:
    """Circumference at a point x from the footing's inner edge (xw = wall centreline)."""
    return math.pi * (D_shell + 2.0 * (x_from_inner - xw))


def take_off(D: float, b: float, Dft: float, t: float, hw: float, inner: float, Df: float, hs: float,
             pcc_t: float, pcc_offset: float, work_space: float, cover_mm: float,
             ftg_bar: tuple[float, float] | None, dist_bar: tuple[float, float] | None,
             hoop_bar: tuple[float, float] | None, vert_bar: tuple[float, float] | None,
             lap_percent: float) -> Quantities:
    q = Quantities()
    xw = inner + t / 2.0
    outer = b - t - inner
    L_ftg = ring_length(D, b / 2.0, xw)
    L_wall = ring_length(D, xw, xw)
    V_ftg = b * Dft * L_ftg
    V_wall = t * hw * L_wall
    if V_ftg > 0:
        q.add("RCC footing", V_ftg, "m3", f"{b} x {Dft} x pi x {L_ftg / math.pi:.3f}")
    q.add("RCC ringwall", V_wall, "m3", f"{t} x {hw} x pi x {L_wall / math.pi:.3f}")
    q.add("RCC total", V_ftg + V_wall, "m3", "footing + ringwall" if V_ftg > 0 else "ringwall")
    w_pcc = b + 2.0 * pcc_offset
    V_pcc = w_pcc * pcc_t * L_ftg
    q.add("PCC below footing", V_pcc, "m3", f"({b} + 2 x {pcc_offset}) x {pcc_t} x ring length")
    w_exc = w_pcc + 2.0 * work_space
    d_exc = Df + pcc_t
    V_exc = w_exc * d_exc * L_ftg
    q.add("Excavation", V_exc, "m3", f"({w_pcc:.2f} + 2 x {work_space}) x ({Df} + {pcc_t}) x ring length")
    below_fgl_wall = max(0.0, min(hw, Df - Dft)) * t * L_wall
    V_back = V_exc - V_pcc - V_ftg - below_fgl_wall
    q.add("Backfill to FGL", max(V_back, 0.0), "m3", "excavation - PCC - concrete below FGL")
    lap = 1.0 + lap_percent / 100.0
    c = cover_mm / 1000.0
    # footing transverse bottom bars: one bar across the width every spacing along the ring
    if ftg_bar:
        dia, s = ftg_bar
        n = L_ftg / (s / 1000.0)
        q.steel(dia, n * (b - 2 * c))
    if dist_bar:
        dia, s = dist_bar
        n_rings = max(2, math.floor((b - 2 * c) / (s / 1000.0)) + 1)
        q.steel(dia, n_rings * L_ftg * lap)
    if hoop_bar:
        dia, count = hoop_bar
        q.steel(dia, count * L_wall * lap)
    if vert_bar:
        dia, s = vert_bar
        n = 2.0 * L_wall / (s / 1000.0)
        q.steel(dia, n * (hw + Dft - 2 * c))
    total = sum(q.steel_kg_by_dia.values())
    for d in sorted(q.steel_kg_by_dia):
        q.add(f"Reinforcement T{d:.0f}", q.steel_kg_by_dia[d] / 1000.0, "t", "bar length x 7850 kg/m3")
    q.add("Reinforcement total", total / 1000.0, "t", f"{total / (V_ftg + V_wall):.0f} kg/m3 of RCC")
    return q
