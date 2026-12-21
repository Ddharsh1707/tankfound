"""Module B - API 650 Annex E seismic quantities.

All formulas below are as cited in the design review (from memory of API 650
13th ed.); their clauses are registered as UNVERIFIED until checked against the
licensed edition. Units are SI: m, kN, kg/m3, MPa, mm.

Design-spectrum values (Ai, Ac) depend on the adopted seismic basis (API Annex
E vs IS 1893 Part 1/2 mapping, S0 = Z or Z/2, Q, site class). Those choices are
open questions in the review, so Ai and Ac are *inputs* here, not invented.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..core import clauses as C
from ..core.result import CalcStep


@dataclass(frozen=True)
class LiquidMasses:
    Wi: float
    Wc: float
    Xi: float
    Xc: float
    steps: list[CalcStep]


def effective_masses(D: float, H: float, Wp: float) -> LiquidMasses:
    """Impulsive/convective weights and heights (E.6.1.1, E.6.1.2.1)."""
    if D <= 0 or H <= 0 or Wp <= 0:
        raise ValueError("D, H and Wp must be > 0")
    r = D / H
    if r >= 1.333:
        Wi = math.tanh(0.866 * r) / (0.866 * r) * Wp
        Xi = 0.375 * H
        fi, fx = "tanh(0.866 D/H)/(0.866 D/H) * Wp", "0.375 H"
    else:
        Wi = (1.0 - 0.218 * r) * Wp
        Xi = (0.5 - 0.094 * r) * H
        fi, fx = "(1 - 0.218 D/H) * Wp", "(0.5 - 0.094 D/H) H"
    Wc = 0.230 * r * math.tanh(3.67 * H / D) * Wp
    k = 3.67 * H / D
    # Correct bracketing: Xc = [1 - (cosh(k) - 1)/(k sinh(k))] * H   (workbook had 1 - ratio*H)
    Xc = (1.0 - (math.cosh(k) - 1.0) / (k * math.sinh(k))) * H
    if not 0 < Xc < H:
        raise ArithmeticError(f"Xc = {Xc} outside (0, H): formula error")
    steps = [
        CalcStep("Impulsive weight", "Wi", fi, f"D/H = {r:.4f}, Wp = {Wp:.1f}", Wi, "kN", C.API650_E_MASS),
        CalcStep("Convective weight", "Wc", "0.230 (D/H) tanh(3.67 H/D) Wp",
                 f"0.230 x {r:.4f} x tanh({k:.4f}) x {Wp:.1f}", Wc, "kN", C.API650_E_MASS),
        CalcStep("Impulsive height", "Xi", fx, f"H = {H}", Xi, "m", C.API650_E_HEIGHT),
        CalcStep("Convective height", "Xc", "[1 - (cosh(3.67H/D) - 1)/((3.67H/D) sinh(3.67H/D))] H",
                 f"[1 - ({math.cosh(k):.4f} - 1)/({k:.4f} x {math.sinh(k):.4f})] x {H}",
                 Xc, "m", C.API650_E_HEIGHT),
    ]
    return LiquidMasses(Wi, Wc, Xi, Xc, steps)


def impulsive_period(Ci: float, H: float, D: float, tu_mm: float, rho_kg_m3: float,
                     E_MPa: float) -> CalcStep:
    """Ti = (1/sqrt(2000)) (Ci H / sqrt(tu/D)) (sqrt(rho)/sqrt(E)), E.4.5.1.

    tu is the equivalent uniform thickness of the *shell* (bottom course for the
    reference case, 20 mm), not the bottom plate; rho in kg/m3; E in MPa.
    Ci is read from API Fig. E-1 by the engineer.
    """
    for v, n in ((Ci, "Ci"), (H, "H"), (D, "D"), (tu_mm, "tu"), (rho_kg_m3, "rho"), (E_MPa, "E")):
        if v <= 0:
            raise ValueError(f"{n} must be > 0")
    if rho_kg_m3 < 100:
        raise ValueError("rho must be in kg/m3 (got a value that looks like kN/m3 or SG)")
    if E_MPa > 1e6:
        raise ValueError("E must be in MPa (got a value that looks like kN/m2 or Pa)")
    Ti = (1.0 / math.sqrt(2000.0)) * (Ci * H / math.sqrt(tu_mm / D)) * (math.sqrt(rho_kg_m3) / math.sqrt(E_MPa))
    return CalcStep("Impulsive period", "Ti", "(1/sqrt(2000)) (Ci H / sqrt(tu/D)) (sqrt(rho)/sqrt(E))",
                    f"(1/44.72) x ({Ci} x {H} / sqrt({tu_mm}/{D})) x (sqrt({rho_kg_m3})/sqrt({E_MPa}))",
                    Ti, "s", C.API650_E_TI)


def convective_period(D: float, H: float) -> CalcStep:
    Ks = 0.578 / math.sqrt(math.tanh(3.68 * H / D))
    Tc = 1.8 * Ks * math.sqrt(D)
    return CalcStep("Convective period", "Tc", "1.8 Ks sqrt(D), Ks = 0.578/sqrt(tanh(3.68 H/D))",
                    f"1.8 x {Ks:.4f} x sqrt({D})", Tc, "s", C.API650_E_TC)


def ringwall_moment(Ai: float, Ac: float, Wi: float, Xi: float, Ws: float, Xs: float,
                    Wr: float, Xr: float, Wc: float, Xc: float) -> CalcStep:
    """Mrw = sqrt([Ai(Wi Xi + Ws Xs + Wr Xr)]^2 + [Ac Wc Xc]^2), kNm."""
    imp = Ai * (Wi * Xi + Ws * Xs + Wr * Xr)
    con = Ac * Wc * Xc
    M = math.hypot(imp, con)
    return CalcStep("Ringwall overturning moment", "Mrw",
                    "sqrt([Ai(Wi Xi + Ws Xs + Wr Xr)]^2 + [Ac Wc Xc]^2)",
                    f"sqrt({imp:.0f}^2 + {con:.0f}^2)", M, "kNm", C.API650_E_MRW)


def base_shear(Ai: float, Ac: float, Ws: float, Wr: float, Wf: float, Wi: float, Wc: float) -> CalcStep:
    """V = sqrt(Vi^2 + Vc^2); Vi = Ai(Ws+Wr+Wf+Wi); Vc = Ac Wc.

    The convective term is (Ac Wc)^2, not (Ac Wc Xc)^2/100 as in the workbook.
    """
    Vi = Ai * (Ws + Wr + Wf + Wi)
    Vc = Ac * Wc
    return CalcStep("Seismic base shear", "V", "sqrt([Ai(Ws+Wr+Wf+Wi)]^2 + [Ac Wc]^2)",
                    f"sqrt({Vi:.0f}^2 + {Vc:.0f}^2)", math.hypot(Vi, Vc), "kN", C.API650_E_V)


def slab_heights(D: float, H: float) -> tuple[CalcStep, CalcStep]:
    """Xis, Xcs for the slab (Ms) moment, including bottom pressure (E.6.1.2.2)."""
    r = D / H
    if r >= 1.333:
        a = 0.866 * r
        Xis = 0.375 * (1.0 + 1.333 * (a / math.tanh(a) - 1.0)) * H
        fi = "0.375 [1 + 1.333 (0.866 D/H / tanh(0.866 D/H) - 1)] H"
    else:
        Xis = (0.500 + 0.060 * r) * H
        fi = "(0.500 + 0.060 D/H) H"
    k = 3.67 * H / D
    Xcs = (1.0 - (math.cosh(k) - 1.937) / (k * math.sinh(k))) * H
    return (CalcStep("Impulsive height for slab moment", "Xis", fi, f"D/H = {r:.4f}, H = {H}", Xis, "m",
                     C.API650_E_HEIGHT),
            CalcStep("Convective height for slab moment", "Xcs",
                     "[1 - (cosh(3.67H/D) - 1.937)/((3.67H/D) sinh(3.67H/D))] H",
                     f"k = {k:.4f}, H = {H}", Xcs, "m", C.API650_E_HEIGHT))


def slab_moment(Ai: float, Ac: float, Wi: float, Xis: float, Ws: float, Xs: float, Wr: float, Xr: float,
                Wc: float, Xcs: float) -> CalcStep:
    imp = Ai * (Wi * Xis + Ws * Xs + Wr * Xr)
    con = Ac * Wc * Xcs
    return CalcStep("Slab overturning moment", "Ms", "sqrt([Ai(Wi Xis + Ws Xs + Wr Xr)]^2 + [Ac Wc Xcs]^2)",
                    f"sqrt({imp:.0f}^2 + {con:.0f}^2)", math.hypot(imp, con), "kNm", C.API650_E_MRW)


def sliding_resistance(mu: float, Ws: float, Wr: float, Wf: float, Wp: float, Av: float) -> CalcStep:
    """Vs = mu (Ws + Wr + Wf + Wp)(1 - 0.4 Av)  (E.7.6, as cited)."""
    Vs = mu * (Ws + Wr + Wf + Wp) * (1.0 - 0.4 * Av)
    return CalcStep("Sliding resistance", "Vs", "mu (Ws + Wr + Wf + Wp)(1 - 0.4 Av)",
                    f"{mu} x ({Ws:.0f} + {Wr:.0f} + {Wf:.0f} + {Wp:.0f}) x (1 - 0.4 x {Av})", Vs, "kN",
                    C.API650_E_SLIDE)
