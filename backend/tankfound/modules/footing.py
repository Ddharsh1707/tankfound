"""Module I - strip footing of the ringwall (inverted T), IS 456 limit state.

Fixes encoded from the review:
 C4 steel area provided = (1000/s) x bar area per metre, never a bar count typed in.
 C5 cantilever moment = p L^2 / 2 with net upward pressure.
 C6 shear checked as tau_v vs tau_c (Table 19) at d from the face, pt on 1000 x d.
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass

from ..core import clauses as C
from ..core.result import CalcStep, CheckResult

# IS 456:2000 Table 19, tau_c (N/mm2) vs pt (%). Transcribed for verification;
# clause IS456.40.2 stays UNVERIFIED until checked against the licensed copy.
_PT = [0.15, 0.25, 0.50, 0.75, 1.00, 1.25, 1.50, 1.75, 2.00, 2.25, 2.50, 2.75, 3.00]
_TAU_C = {
    20: [0.28, 0.36, 0.48, 0.56, 0.62, 0.67, 0.72, 0.75, 0.79, 0.81, 0.82, 0.82, 0.82],
    25: [0.29, 0.36, 0.49, 0.57, 0.64, 0.70, 0.74, 0.78, 0.82, 0.85, 0.88, 0.90, 0.92],
    30: [0.29, 0.37, 0.50, 0.59, 0.66, 0.71, 0.76, 0.80, 0.84, 0.88, 0.91, 0.94, 0.96],
    35: [0.29, 0.37, 0.50, 0.59, 0.67, 0.73, 0.78, 0.82, 0.86, 0.90, 0.93, 0.96, 0.99],
    40: [0.30, 0.38, 0.51, 0.60, 0.68, 0.74, 0.79, 0.84, 0.88, 0.92, 0.95, 0.98, 1.01],
}


def tau_c(pt_percent: float, fck: float) -> float:
    grade = max(g for g in _TAU_C if g <= max(20, min(fck, 40)))
    row = _TAU_C[grade]
    pt = min(max(pt_percent, _PT[0]), _PT[-1])
    i = bisect.bisect_left(_PT, pt)
    if _PT[i] == pt:
        return row[i]
    x0, x1, y0, y1 = _PT[i - 1], _PT[i], row[i - 1], row[i]
    return y0 + (y1 - y0) * (pt - x0) / (x1 - x0)


def bar_area_per_m(dia_mm: float, spacing_mm: float) -> float:
    if dia_mm <= 0 or spacing_mm <= 0:
        raise ValueError("Bar diameter and spacing must be > 0")
    return 1000.0 / spacing_mm * math.pi * dia_mm ** 2 / 4.0


def ast_required(Mu_kNm: float, fck: float, fy: float, b_mm: float, d_mm: float) -> float:
    """IS 456 G-1.1(b): Ast = 0.5 fck/fy [1 - sqrt(1 - 4.6 Mu/(fck b d^2))] b d."""
    Mu = Mu_kNm * 1e6
    k = 4.6 * Mu / (fck * b_mm * d_mm ** 2)
    if k >= 1.0:
        raise ArithmeticError("Section over-reinforced: increase depth")
    return 0.5 * fck / fy * (1.0 - math.sqrt(1.0 - k)) * b_mm * d_mm


@dataclass(frozen=True)
class FootingInput:
    width_m: float
    thickness_m: float
    wall_thickness_m: float
    p_net_kPa: float          # net upward soil pressure (gross minus footing + soil weight)
    fck: float
    fy: float
    cover_mm: float
    bar_dia_mm: float
    spacing_mm: float
    load_factor: float = 1.5
    inner_projection_m: float | None = None
    outer_projection_m: float | None = None

    def __post_init__(self) -> None:
        for n in ("width_m", "thickness_m", "wall_thickness_m", "fck", "fy", "cover_mm",
                  "bar_dia_mm", "spacing_mm", "load_factor"):
            if getattr(self, n) <= 0:
                raise ValueError(f"{n} must be > 0")
        if self.wall_thickness_m >= self.width_m:
            raise ValueError("Wall thickness must be less than footing width")

    @property
    def cantilever_m(self) -> float:
        projs = [p for p in (self.inner_projection_m, self.outer_projection_m) if p is not None]
        return max(projs) if projs else (self.width_m - self.wall_thickness_m) / 2.0

    @property
    def d_mm(self) -> float:
        return self.thickness_m * 1000.0 - self.cover_mm - self.bar_dia_mm / 2.0


def mu_limit(fck: float, fy: float, b_mm: float, d_mm: float) -> float:
    """IS 456 38.1: Mu,lim = 0.36 fck b xu,max (d - 0.42 xu,max), xu,max/d = 700/(1100 + 0.87 fy). kNm."""
    xr = 700.0 / (1100.0 + 0.87 * fy)
    xu = xr * d_mm
    return 0.36 * fck * b_mm * xu * (d_mm - 0.42 * xu) / 1e6


def design_footing(f: FootingInput, load_case: str = "Operating") -> list[CheckResult]:
    L = f.cantilever_m
    d = f.d_mm
    if d <= 0:
        raise ValueError("Effective depth is not positive: footing thinner than cover + bar")
    M = f.p_net_kPa * L ** 2 / 2.0
    Mu = f.load_factor * M
    s_M = CalcStep("Cantilever moment (service)", "M", "p L^2 / 2", f"{f.p_net_kPa:.1f} x {L:.3f}^2 / 2",
                   M, "kNm/m", C.STATICS)
    s_Mu = CalcStep("Factored moment", "Mu", "gamma_f M", f"{f.load_factor} x {M:.2f}", Mu, "kNm/m", C.STATICS)
    Mlim = mu_limit(f.fck, f.fy, 1000.0, d)
    if Mu > Mlim:
        # section too shallow for a singly reinforced design: report as a FAIL, never as 'not checked'
        s_lim = CalcStep("Limiting moment", "Mu,lim", "0.36 fck b xu,max (d - 0.42 xu,max)",
                         f"fck = {f.fck}, fy = {f.fy}, d = {d:.0f}", Mlim, "kNm/m", C.IS456_FLEX)
        flex = CheckResult("FTG-FLEX", "Footing flexure: section depth", Mu, Mlim, "<=", "kNm/m", C.IS456_FLEX,
                           load_case, steps=[s_M, s_Mu, s_lim],
                           corrective_actions=["Increase footing thickness", "Reduce the cantilever"])
        Vu = f.load_factor * f.p_net_kPa * max(L - d / 1000.0, 0.0)
        tv = Vu * 1000.0 / (1000.0 * d)
        tc = tau_c(0.15, f.fck)
        shear = CheckResult("FTG-SHEAR", "Footing one-way shear (tau_v <= tau_c)", tv, tc, "<=", "MPa", C.IS456_SHEAR,
                            load_case, steps=[CalcStep("Nominal shear stress", "tau_v", "Vu / (b d)",
                                                       f"{Vu:.1f}e3 / (1000 x {d:.0f})", tv, "MPa", C.IS456_SHEAR)],
                            corrective_actions=["Increase footing thickness"] if tv > tc else [])
        return [flex, shear]
    Ast_req = ast_required(Mu, f.fck, f.fy, 1000.0, d)
    Ast_min = 0.0012 * 1000.0 * f.thickness_m * 1000.0
    Ast_need = max(Ast_req, Ast_min)
    Ast_prov = bar_area_per_m(f.bar_dia_mm, f.spacing_mm)
    steps_f = [s_M, s_Mu,
               CalcStep("Effective depth", "d", "D - cover - phi/2",
                        f"{f.thickness_m * 1000} - {f.cover_mm} - {f.bar_dia_mm}/2", d, "mm", C.STATICS),
               CalcStep("Steel required (flexure)", "Ast,req",
                        "0.5 fck/fy [1 - sqrt(1 - 4.6 Mu/(fck b d^2))] b d",
                        f"fck = {f.fck}, fy = {f.fy}, Mu = {Mu:.2f}, d = {d:.0f}", Ast_req, "mm2/m", C.IS456_FLEX),
               CalcStep("Minimum steel", "Ast,min", "0.12% b D", f"0.0012 x 1000 x {f.thickness_m * 1000}",
                        Ast_min, "mm2/m", C.IS456_MINST),
               CalcStep("Steel provided", "Ast,prov", "(1000/s) pi phi^2/4",
                        f"(1000/{f.spacing_mm}) x pi x {f.bar_dia_mm}^2/4", Ast_prov, "mm2/m", C.STATICS)]
    flex = CheckResult("FTG-FLEX", "Footing bottom steel", Ast_need, Ast_prov, "<=", "mm2/m",
                       C.IS456_FLEX, load_case, steps=steps_f,
                       corrective_actions=[] if Ast_prov >= Ast_need else
                       ["Reduce bar spacing", "Increase bar diameter", "Increase footing thickness"])

    # One-way shear at d from the face
    x = max(L - d / 1000.0, 0.0)
    Vu = f.load_factor * f.p_net_kPa * x
    tv = Vu * 1000.0 / (1000.0 * d)
    pt = 100.0 * Ast_prov / (1000.0 * d)
    tc = tau_c(pt, f.fck)
    steps_v = [CalcStep("Shear at d from face", "Vu", "gamma_f p (L - d)",
                        f"{f.load_factor} x {f.p_net_kPa} x ({L:.3f} - {d / 1000:.3f})", Vu, "kN/m",
                        C.IS456_SHEAR_SECTION),
               CalcStep("Nominal shear stress", "tau_v", "Vu / (b d)", f"{Vu:.1f}e3 / (1000 x {d:.0f})",
                        tv, "MPa", C.IS456_SHEAR),
               CalcStep("Steel ratio", "pt", "100 Ast / (b d)", f"100 x {Ast_prov:.0f} / (1000 x {d:.0f})",
                        pt, "%", C.IS456_SHEAR),
               CalcStep("Concrete shear strength", "tau_c", "IS 456 Table 19", f"pt = {pt:.3f}%, M{f.fck:.0f}",
                        tc, "MPa", C.IS456_SHEAR)]
    shear = CheckResult("FTG-SHEAR", "Footing one-way shear (tau_v <= tau_c)", tv, tc, "<=", "MPa",
                        C.IS456_SHEAR, load_case, steps=steps_v,
                        corrective_actions=[] if tv <= tc else
                        ["Increase footing thickness", "Increase tension steel (raises tau_c)"])
    return [flex, shear]
