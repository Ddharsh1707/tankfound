"""Module A - tank self-weights and centres of gravity.

Shell courses are always stacked bottom-up from the course list order
(course 1 = bottom course). The reference workbook placed course 1 at the top,
giving Xs = 15.93 m instead of 7.39 m, and dropped the last course from the
totals. Both are made impossible here: elevations are derived, never typed,
and totals are sums over the full list.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..core import clauses as C
from ..core.result import CalcStep


@dataclass(frozen=True)
class ShellCourse:
    number: int
    height_m: float
    thickness_mm: float
    corrosion_allowance_mm: float = 0.0

    def __post_init__(self) -> None:
        if self.height_m <= 0 or self.thickness_mm <= 0:
            raise ValueError(f"Course {self.number}: height and thickness must be > 0")
        if self.corrosion_allowance_mm < 0 or self.corrosion_allowance_mm >= self.thickness_mm:
            raise ValueError(f"Course {self.number}: corrosion allowance out of range")


@dataclass(frozen=True)
class CourseResult:
    number: int
    bottom_elev_m: float
    height_m: float
    thickness_mm: float
    weight_kN: float
    cg_elev_m: float


@dataclass(frozen=True)
class ShellResult:
    courses: list[CourseResult]
    total_height_m: float
    total_weight_kN: float
    cg_m: float                 # Xs, height of shell CG above bottom of shell
    steps: list[CalcStep]


def shell_weights(diameter_m: float, courses: list[ShellCourse], steel_unit_weight_kN_m3: float,
                  corroded: bool = False) -> ShellResult:
    """Weight and CG of the shell.

    Course weight = pi * D * h * t * gamma_s, with D the nominal (inside)
    diameter. ``corroded`` removes the corrosion allowance from t.
    """
    if diameter_m <= 0 or steel_unit_weight_kN_m3 <= 0:
        raise ValueError("Diameter and steel unit weight must be > 0")
    if not courses:
        raise ValueError("At least one shell course is required")
    numbers = [c.number for c in courses]
    if numbers != sorted(numbers) or len(set(numbers)) != len(numbers):
        raise ValueError("Courses must be listed bottom-up with unique ascending numbers")

    out: list[CourseResult] = []
    z = 0.0
    for c in courses:
        t = (c.thickness_mm - (c.corrosion_allowance_mm if corroded else 0.0)) / 1000.0
        w = math.pi * diameter_m * c.height_m * t * steel_unit_weight_kN_m3
        out.append(CourseResult(c.number, z, c.height_m, t * 1000.0, w, z + c.height_m / 2.0))
        z += c.height_m
    W = sum(r.weight_kN for r in out)
    xs = sum(r.weight_kN * r.cg_elev_m for r in out) / W
    steps = [
        CalcStep("Total shell weight", "Ws", "sum(pi*D*h_i*t_i*gamma_s)",
                 f"{len(out)} courses, D = {diameter_m} m, gamma_s = {steel_unit_weight_kN_m3}",
                 W, "kN", C.STATICS),
        CalcStep("Shell centre of gravity", "Xs", "sum(W_i*z_i)/sum(W_i), courses stacked bottom-up",
                 f"{sum(r.weight_kN * r.cg_elev_m for r in out):.1f} / {W:.1f}", xs, "m", C.STATICS),
    ]
    return ShellResult(out, z, W, xs, steps)


def bottom_plate_weight(plate_diameter_m: float, thickness_mm: float,
                        steel_unit_weight_kN_m3: float) -> CalcStep:
    """Bottom plate weight from its *diameter* (pi/4 D^2), never (D-1) as radius.

    Reference: pi/4 x 27.04^2 x 0.006 x 80 = 276 kN (workbook had 495 kN).
    """
    if plate_diameter_m <= 0 or thickness_mm <= 0:
        raise ValueError("Bottom plate diameter and thickness must be > 0")
    area = math.pi / 4.0 * plate_diameter_m ** 2
    w = area * thickness_mm / 1000.0 * steel_unit_weight_kN_m3
    return CalcStep("Bottom plate weight", "Wf", "pi/4 * Dp^2 * tb * gamma_s",
                    f"pi/4 x {plate_diameter_m}^2 x {thickness_mm / 1000} x {steel_unit_weight_kN_m3}",
                    w, "kN", C.STATICS)


def product_weight(diameter_m: float, liquid_height_m: float, unit_weight_kN_m3: float) -> CalcStep:
    if diameter_m <= 0 or liquid_height_m < 0 or unit_weight_kN_m3 <= 0:
        raise ValueError("Invalid product geometry")
    w = math.pi / 4.0 * diameter_m ** 2 * liquid_height_m * unit_weight_kN_m3
    return CalcStep("Product weight", "Wp", "pi/4 * D^2 * HL * gamma_L",
                    f"pi/4 x {diameter_m}^2 x {liquid_height_m} x {unit_weight_kN_m3:.3f}",
                    w, "kN", C.STATICS)
