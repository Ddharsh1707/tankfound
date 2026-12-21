"""Module G (part) - ringwall line loads and footing soil pressure per load case.

The seismic and wind bearing cases add the line load from the overturning
moment, 1.273 M / D^2 (kN/m), to the vertical line load. Base SHEAR is never
used as a vertical load (C7).
"""
from __future__ import annotations

from dataclasses import dataclass

from ..core import clauses as C
from ..core.result import CalcStep
from .bearing import Pressure


def moment_line_load(M_kNm: float, D_m: float, label: str = "Mrw") -> CalcStep:
    """Peak line load at the shell from overturning: 4M/(pi D^2) = 1.273 M/D^2."""
    if D_m <= 0:
        raise ValueError("D must be > 0")
    w = 1.273 * M_kNm / D_m ** 2
    return CalcStep(f"Line load from {label}", "w_M", "1.273 M / D^2", f"1.273 x {M_kNm:.0f} / {D_m}^2",
                    w, "kN/m", C.STATICS)


@dataclass(frozen=True)
class LineLoads:
    shell_roof_kN_m: float     # DL of shell + roof per m of circumference
    liquid_on_footing_kN_m: float = 0.0   # product + bottom plate bearing on inner projection
    footing_self_kN_m: float = 0.0        # ringwall + footing concrete + soil on it, kN/m


def footing_pressure(loads: LineLoads, footing_width_m: float, M_overturn_kNm: float = 0.0,
                     D_m: float | None = None, M_per_m_kNm_m: float = 0.0,
                     include_self_weight: bool = True) -> tuple[Pressure, list[CalcStep]]:
    """Gross pressure under the strip: P/b + 6 m/b^2, with
    P = shell/roof DL + liquid on footing + footing self weight + 1.273 M/D^2.
    ``M_per_m_kNm_m`` is any moment per metre about the strip centreline."""
    if footing_width_m <= 0:
        raise ValueError("Footing width must be > 0")
    steps = []
    P = loads.shell_roof_kN_m + loads.liquid_on_footing_kN_m
    if include_self_weight:
        P += loads.footing_self_kN_m
    if M_overturn_kNm:
        if D_m is None:
            raise ValueError("D required with overturning moment")
        s = moment_line_load(M_overturn_kNm, D_m)
        steps.append(s)
        P += s.value
    b = footing_width_m
    q = P / b + 6.0 * abs(M_per_m_kNm_m) / b ** 2
    steps.append(CalcStep("Footing pressure", "q", "P/b + 6 m/b^2",
                          f"{P:.1f}/{b} + 6 x {abs(M_per_m_kNm_m):.1f}/{b}^2", q, "kPa", C.STATICS))
    return Pressure(q, "gross" if include_self_weight else "net", "footing pressure"), steps
