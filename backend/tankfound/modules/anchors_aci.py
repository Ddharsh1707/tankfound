"""Anchor concrete capacity in tension, ACI 318-19 Chapter 17 (cast-in headed anchors).

SI units: N, mm, MPa. f'c (cylinder) is taken as 0.8 fck (cube) unless given.
Clauses are UNVERIFIED until checked against the licensed code. The ringwall is
treated as a continuous member with two free edges (inner and outer faces);
anchors share the breakout length along the wall by their spacing.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..core import clauses as C
from ..core.result import CalcStep


@dataclass(frozen=True)
class AnchorConcrete:
    breakout: float        # phi * Ncb (N), seismic factor applied if requested
    reinforcement: float   # 0.75 * As * fy (N), 0 if none
    pullout: float         # phi * Np (N)
    blowout: float         # phi * Nsb (N), inf if not applicable
    steps: list[CalcStep]


def capacity(hef_mm: float, ca_in_mm: float, ca_out_mm: float, s_mm: float, fck: float, Abrg_mm2: float,
             cracked: bool, seismic: bool, As_reinf_mm2: float, fy: float) -> AnchorConcrete:
    if min(hef_mm, s_mm, fck, Abrg_mm2) <= 0 or min(ca_in_mm, ca_out_mm) <= 0:
        raise ValueError("Anchor geometry must be positive and the anchor must lie inside the wall")
    fc = 0.8 * fck
    lam, kc = 1.0, 10.0
    sq = math.sqrt(fc)
    Nb = kc * lam * sq * hef_mm ** 1.5
    w = min(ca_in_mm, 1.5 * hef_mm) + min(ca_out_mm, 1.5 * hef_mm)
    L = min(s_mm, 3.0 * hef_mm)
    ANc, ANco = w * L, 9.0 * hef_mm ** 2
    ca_min = min(ca_in_mm, ca_out_mm)
    psi_ed = 1.0 if ca_min >= 1.5 * hef_mm else 0.7 + 0.3 * ca_min / (1.5 * hef_mm)
    psi_c = 1.0 if cracked else 1.25
    Ncb = ANc / ANco * psi_ed * psi_c * 1.0 * Nb
    sf = 0.75 if seismic else 1.0
    phi_cb = 0.70 * sf * Ncb
    Np = 8.0 * Abrg_mm2 * fc * (1.0 if cracked else 1.4)
    phi_np = 0.70 * sf * Np
    if ca_min < 0.4 * hef_mm:
        Nsb = 13.0 * ca_min * math.sqrt(Abrg_mm2) * lam * sq
        phi_sb = 0.70 * sf * Nsb
    else:
        Nsb, phi_sb = math.inf, math.inf
    reinf = 0.75 * As_reinf_mm2 * fy
    steps = [
        CalcStep("Concrete cylinder strength", "f'c", "0.8 fck (cube to cylinder)", f"0.8 x {fck}", fc, "MPa",
                 C.ACI_17_GEN),
        CalcStep("Basic breakout strength", "Nb", "kc lambda sqrt(f'c) hef^1.5, kc = 10",
                 f"10 x {sq:.2f} x {hef_mm:.0f}^1.5", Nb / 1000, "kN", C.ACI_17_NB),
        CalcStep("Projected breakout area", "ANc", "(min(ca,in,1.5hef) + min(ca,out,1.5hef)) x min(s, 3hef)",
                 f"{w:.0f} x {L:.0f}", ANc / 1e6, "m2", C.ACI_17_NB),
        CalcStep("Reference area", "ANco", "9 hef^2", f"9 x {hef_mm:.0f}^2", ANco / 1e6, "m2", C.ACI_17_NB),
        CalcStep("Edge factor", "psi_ed,N", "0.7 + 0.3 ca,min/(1.5 hef) (<= 1)", f"ca,min = {ca_min:.0f}", psi_ed,
                 "-", C.ACI_17_NB),
        CalcStep("Breakout strength", "phi Ncb", "phi (ANc/ANco) psi_ed psi_c Nb" + (" x 0.75 (seismic)" if seismic else ""),
                 f"0.70 x {sf} x {ANc / ANco:.3f} x {psi_ed:.3f} x {psi_c} x {Nb / 1000:.0f}", phi_cb / 1000, "kN",
                 C.ACI_17_NB),
        CalcStep("Anchor reinforcement strength", "phi As fy", "0.75 As fy (bars within 0.5 hef of the anchor)",
                 f"0.75 x {As_reinf_mm2:.0f} x {fy}", reinf / 1000, "kN", C.ACI_17_REINF),
        CalcStep("Pull-out strength", "phi Np", "phi 8 Abrg f'c psi_c,P" + (" x 0.75" if seismic else ""),
                 f"0.70 x {sf} x 8 x {Abrg_mm2:.0f} x {fc:.1f}", phi_np / 1000, "kN", C.ACI_17_PULL),
    ]
    if math.isfinite(phi_sb):
        steps.append(CalcStep("Side-face blowout", "phi Nsb", "phi 13 ca1 sqrt(Abrg) lambda sqrt(f'c)",
                              f"0.70 x {sf} x 13 x {ca_min:.0f} x sqrt({Abrg_mm2:.0f}) x {sq:.2f}", phi_sb / 1000,
                              "kN", C.ACI_17_SB))
    return AnchorConcrete(phi_cb, reinf, phi_np, phi_sb, steps)
