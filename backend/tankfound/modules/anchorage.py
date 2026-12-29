"""Module F (part) - API 650 anchorage ratio J and individual anchor force.

All quantities are carried in N and m inside this module so the units of J
cannot mix (the reference workbook mixed N/m and kN/m and read the 196 N/m cap
as 1.96 kN/m, inflating wa tenfold).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..core import clauses as C
from ..core.result import CalcStep, CheckResult


@dataclass(frozen=True)
class JResult:
    J: float
    wa_N_m: float
    classification: str
    steps: list[CalcStep]


def annulus_resistance(ta_mm: float, Fy_MPa: float, H_m: float, D_m: float, Ge: float) -> CalcStep:
    """wa = 99 ta sqrt(Fy H Ge) <= 201.1 H D Ge  [N/m]."""
    for v, n in ((ta_mm, "ta"), (Fy_MPa, "Fy"), (H_m, "H"), (D_m, "D"), (Ge, "Ge")):
        if v <= 0:
            raise ValueError(f"{n} must be > 0")
    wa = 99.0 * ta_mm * math.sqrt(Fy_MPa * H_m * Ge)
    cap = 201.1 * H_m * D_m * Ge
    return CalcStep("Annulus resisting force", "wa", "min(99 ta sqrt(Fy H Ge), 201.1 H D Ge)",
                    f"min(99 x {ta_mm} x sqrt({Fy_MPa} x {H_m} x {Ge:.4f}), 201.1 x {H_m} x {D_m} x {Ge:.4f})"
                    f" = min({wa:.0f}, {cap:.0f})",
                    min(wa, cap), "N/m", C.API650_E_WA)


def anchorage_ratio(Mrw_kNm: float, D_m: float, wt_N_m: float, Av: float, wa_N_m: float,
                    wint_N_m: float) -> JResult:
    """J = Mrw / (D^2 [wt(1 - 0.4Av) + wa - 0.4 wint]).

    Mrw is converted to N.m here; wt, wa, wint must already be N/m.
    wint is the uplift from *design internal pressure*, never from a geometric
    thickness.
    """
    if wt_N_m < 1000:
        raise ValueError("wt looks like kN/m; pass N/m")
    Mrw = Mrw_kNm * 1000.0
    denom = D_m ** 2 * (wt_N_m * (1.0 - 0.4 * Av) + wa_N_m - 0.4 * wint_N_m)
    if denom <= 0:
        raise ArithmeticError("Non-positive resisting term in J")
    J = Mrw / denom
    if J <= 0.785:
        cls = "No calculated uplift; tank self-anchored"
    elif J <= 1.54:
        cls = "Uplift; self-anchored if shell compression satisfied"
    else:
        cls = "Not stable; mechanical anchorage required"
    step = CalcStep("Anchorage ratio", "J", "Mrw / (D^2 [wt(1-0.4Av) + wa - 0.4 wint])",
                    f"{Mrw:.3e} / ({D_m}^2 x [{wt_N_m:.0f} x (1 - 0.4 x {Av}) + {wa_N_m:.0f} - 0.4 x {wint_N_m:.0f}])",
                    J, "-", C.API650_E_J, note=cls)
    return JResult(J, wa_N_m, cls, [step])


def max_anchor_tension(M_kNm: float, n_anchors: int, D_m: float, resisting_weight_kN: float) -> CalcStep:
    """Peak bolt tension: T = 4M/(N D) - W/N, D the tank diameter (API 650 E.6.2.1.2: PAB = (1.273 Mrw/D^2 -
    wt(1 - 0.4Av)) pi D / nA, which is the same expression with W = wt(1 - 0.4Av) pi D; and 5.12 Table 5.21b
    with 4M/D for wind). Not total uplift / N: the extreme bolt carries the bending peak."""
    if n_anchors < 4 or D_m <= 0:
        raise ValueError("Need >= 4 anchors and a positive tank diameter")
    T = 4.0 * M_kNm / (n_anchors * D_m) - resisting_weight_kN / n_anchors
    return CalcStep("Peak anchor tension", "Tb", "max(0, 4 M / (N D) - W / N)",
                    f"max(0, 4 x {M_kNm:.0f} / ({n_anchors} x {D_m}) - {resisting_weight_kN:.0f} / {n_anchors})",
                    max(T, 0.0), "kN", C.API650_E_ANCH,
                    note="weight exceeds the overturning pull: no anchor tension" if T <= 0 else "")


def anchorage_requirement_check(J: JResult, anchors_provided: int) -> CheckResult:
    """J > 1.54 requires mechanical anchorage. Encoded as: J <= 1.54 OR anchors > 0."""
    limit = 1.54 if anchors_provided == 0 else math.inf
    return CheckResult("ANCH-J", "Anchorage ratio J vs self-anchored limit", J.J, limit, "<=", "-",
                       C.API650_E_J, "Seismic (E.6.2.1)", steps=J.steps,
                       corrective_actions=[] if J.J <= 1.54 else
                       ["Provide mechanical anchorage designed per E.6.2.1.2"])
