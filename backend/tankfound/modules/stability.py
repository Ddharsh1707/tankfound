"""Modules G/J (part) - foundation weights, anchored-tank overturning, uplift.

Foundation weights are always computed from this tank's geometry (no
hard-coded kN/m from another job). The overturning ratio drives the result,
not a text note (C9).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..core import clauses as C
from ..core.result import CalcStep, CheckResult


@dataclass(frozen=True)
class RingwallGeometry:
    centre_diameter_m: float     # ringwall centreline diameter
    wall_thickness_m: float
    wall_height_m: float         # wall above top of footing
    footing_width_m: float
    footing_thickness_m: float
    inner_projection_m: float
    outer_projection_m: float
    soil_height_over_footing_m: float

    def __post_init__(self) -> None:
        for n in ("centre_diameter_m", "wall_thickness_m", "wall_height_m", "footing_width_m",
                  "footing_thickness_m"):
            if getattr(self, n) <= 0:
                raise ValueError(f"{n} must be > 0")
        if self.inner_projection_m < 0 or self.outer_projection_m < 0 or self.soil_height_over_footing_m < 0:
            raise ValueError("Projections and soil height must be >= 0")
        if not math.isclose(self.inner_projection_m + self.outer_projection_m + self.wall_thickness_m,
                            self.footing_width_m, abs_tol=1e-6):
            raise ValueError("inner + outer projection + wall thickness must equal footing width")

    @property
    def perimeter_m(self) -> float:
        return math.pi * self.centre_diameter_m


def foundation_weight_per_m(g: RingwallGeometry, gamma_c: float, gamma_soil: float,
                            buoyant: bool = False) -> dict:
    """Weights per metre of ringwall centreline (kN/m)."""
    gw = 9.81 if buoyant else 0.0
    wall = g.wall_thickness_m * g.wall_height_m * (gamma_c - gw)
    ftg = g.footing_width_m * g.footing_thickness_m * (gamma_c - gw)
    soil = (g.inner_projection_m + g.outer_projection_m) * g.soil_height_over_footing_m * (gamma_soil - gw)
    return {"wall": wall, "footing": ftg, "soil": soil, "total": wall + ftg + soil}


def overturning_anchored(D: float, Wp: float, Wf: float, WT: float, Wfd: float, Wg: float,
                         Ms: float, required: float = 2.0) -> CheckResult:
    """API 650 E.6.2.3 (as cited in review): 0.5 D (Wp + Wf + WT + Wfd + Wg) / Ms >= 2.0.

    Wp product, Wf bottom, WT shell+roof, Wfd foundation, Wg soil; all kN.
    Ms is the slab moment (kNm). Clause unverified until checked."""
    if Ms <= 0:
        raise ValueError("Ms must be > 0")
    resist = 0.5 * D * (Wp + Wf + WT + Wfd + Wg)
    ratio = resist / Ms
    step = CalcStep("Overturning stability ratio", "FS_ot", "0.5 D (Wp + Wf + WT + Wfd + Wg) / Ms",
                    f"0.5 x {D} x ({Wp:.0f} + {Wf:.0f} + {WT:.0f} + {Wfd:.0f} + {Wg:.0f}) / {Ms:.0f}",
                    ratio, "-", C.API650_E_OVT)
    return CheckResult("OVT-ANCH", "Anchored tank overturning stability", ratio, required, ">=", "-",
                       C.API650_E_OVT, "Seismic", steps=[step],
                       corrective_actions=[] if ratio >= required else
                       ["Increase foundation weight / footing width", "Check Ms basis with vendor"])


def global_uplift(uplift_kN: float, resisting_kN: float, required: float = 1.0,
                  label: str = "MDS uplift") -> CheckResult:
    """Resisting weight (kN) against uplift (kN), both forces, ratio >= required."""
    if uplift_kN <= 0:
        raise ValueError("Uplift must be > 0")
    r = resisting_kN / uplift_kN
    step = CalcStep("Uplift resistance ratio", "FS_up", "W_resist / U", f"{resisting_kN:.0f} / {uplift_kN:.0f}",
                    r, "-", C.STATICS)
    return CheckResult("UPL-GLOBAL", f"Global uplift ({label})", r, required, ">=", "-", C.STATICS,
                       "Empty tank / uplift", steps=[step])


def sliding(driving_kN: float, normal_kN: float, mu: float, required: float = 1.5,
            load_case: str = "Seismic") -> CheckResult:
    if driving_kN <= 0 or mu <= 0:
        raise ValueError("Driving force and mu must be > 0")
    fs = mu * normal_kN / driving_kN
    step = CalcStep("Sliding factor of safety", "FS_sl", "mu N / V", f"{mu} x {normal_kN:.0f} / {driving_kN:.0f}",
                    fs, "-", C.STATICS)
    return CheckResult("SLD", "Sliding", fs, required, ">=", "-", C.STATICS, load_case, steps=[step])
