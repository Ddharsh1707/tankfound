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


@dataclass(frozen=True)
class AnchorShear:
    steel: float           # phi * Vsa (N)
    breakout: float        # phi * Vcb (N)
    pryout: float          # phi * Vcp (N)
    steel_tension: float   # phi * Nsa (N)
    steps: list


def shear_capacity(da_mm: float, Ase_mm2: float, fya: float, futa_in: float, hef_mm: float, ca1_mm: float,
                   s_mm: float, ha_mm: float, fck: float, cracked: bool, Ncb_N: float) -> AnchorShear:
    """ACI 318-19 Chapter 17 (SI) strengths of one cast-in headed anchor in a row parallel to the edge.

    Steel 17.7.1 (Vsa = 0.6 Ase futa), concrete breakout 17.7.2 (shear toward the nearest free edge, no edge
    perpendicular to it in a continuous ring), pryout 17.7.3 (Vcp = kcp Ncp), steel in tension 17.6.1."""
    if min(da_mm, Ase_mm2, fya, futa_in, hef_mm, ca1_mm, s_mm, ha_mm, fck) <= 0:
        raise ValueError("Anchor shear inputs must be > 0")
    fc = 0.8 * fck
    sq = math.sqrt(fc)
    futa = min(futa_in, 1.9 * fya, 860.0)
    Vsa = 0.6 * Ase_mm2 * futa
    Nsa = Ase_mm2 * futa
    le = min(hef_mm, 8.0 * da_mm)
    Vb = min(0.6 * (le / da_mm) ** 0.2 * math.sqrt(da_mm) * sq * ca1_mm ** 1.5, 3.7 * sq * ca1_mm ** 1.5)
    width = min(s_mm, 3.0 * ca1_mm)
    height = min(1.5 * ca1_mm, ha_mm)
    AVc, AVco = width * height, 4.5 * ca1_mm ** 2
    psi_h = max(1.0, math.sqrt(1.5 * ca1_mm / ha_mm))
    psi_c = 1.0 if cracked else 1.4
    Vcb = AVc / AVco * 1.0 * psi_c * psi_h * Vb
    kcp = 2.0 if hef_mm >= 65 else 1.0
    Vcp = kcp * Ncb_N
    phi_s, phi_c = 0.65, 0.70
    steps = [
        CalcStep("Anchor steel strength used", "futa", "min(fu, 1.9 fy, 860 MPa)", f"min({futa_in:.0f}, {1.9 * fya:.0f}, 860)",
                 futa, "MPa", C.ACI_17_STEEL),
        CalcStep("Steel strength in shear", "phi Vsa", "0.65 x 0.6 Ase,V futa", f"0.65 x 0.6 x {Ase_mm2:.0f} x {futa:.0f}",
                 phi_s * Vsa / 1000, "kN", C.ACI_17_STEEL),
        CalcStep("Basic shear breakout strength", "Vb", "min(0.6 (le/da)^0.2 sqrt(da) sqrt(f'c) ca1^1.5, 3.7 sqrt(f'c) ca1^1.5)",
                 f"le = {le:.0f}, da = {da_mm:.0f}, f'c = {fc:.1f}, ca1 = {ca1_mm:.0f}", Vb / 1000, "kN", C.ACI_17_VB),
        CalcStep("Projected area ratio", "AVc/AVco", "min(s, 3 ca1) min(1.5 ca1, ha) / (4.5 ca1^2)",
                 f"{width:.0f} x {height:.0f} / {AVco:.0f}", AVc / AVco, "-", C.ACI_17_VB),
        CalcStep("Breakout strength in shear", "phi Vcb", "0.70 (AVc/AVco) psi_ed,V psi_c,V psi_h,V Vb",
                 f"0.70 x {AVc / AVco:.3f} x 1.0 x {psi_c} x {psi_h:.3f} x {Vb / 1000:.1f}", phi_c * Vcb / 1000, "kN",
                 C.ACI_17_VB),
        CalcStep("Pryout strength", "phi Vcp", "0.70 kcp Ncb", f"0.70 x {kcp:.0f} x {Ncb_N / 1000:.1f}",
                 phi_c * Vcp / 1000, "kN", C.ACI_17_PRY),
    ]
    return AnchorShear(phi_s * Vsa, phi_c * Vcb, phi_c * Vcp, 0.75 * Nsa, steps)
