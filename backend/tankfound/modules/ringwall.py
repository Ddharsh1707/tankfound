"""Module H - ringwall hoop tension, hoop steel, direct tension, vertical steel.

Lateral pressure on the inner face of the ringwall comes from the fill inside
the ring plus the liquid (or hydrotest water) acting as a surcharge on that
fill:  p(z) = K (q + gamma_fill z),  q = gamma_L HL.
Resultant per metre height band h:  F = K (q h + gamma_fill h^2 / 2)   [kN/m]
Hoop tension:  T = F D / 2   [kN]
"""
from __future__ import annotations

import math

from ..core import clauses as C
from ..core.result import CalcStep


def hoop_tension(K: float, q_kPa: float, gamma_fill: float, h: float, D: float, h_below: float = 0.0) -> list[CalcStep]:
    """Hoop tension from the liquid surcharge q over the wall height h and the fill inside. Below ground the soil
    outside the wall (depth h_below) presses back with the same pressure diagram, so only the fill above ground
    is unbalanced: F = K (q h + gamma (h^2 - h_below^2) / 2)."""
    if not 0 < K <= 1.0:
        raise ValueError("Lateral pressure coefficient K must be in (0, 1]")
    if h <= 0 or D <= 0 or gamma_fill <= 0 or q_kPa < 0:
        raise ValueError("Invalid ringwall geometry or loads")
    hb = min(max(h_below, 0.0), h)
    F = K * (q_kPa * h + gamma_fill * (h ** 2 - hb ** 2) / 2.0)
    T = F * D / 2.0
    if hb > 0:
        st = CalcStep("Lateral force on ringwall (fill inside, soil outside below ground)", "F",
                      "K (q h + gamma (h^2 - h_below^2) / 2)",
                      f"{K} x ({q_kPa:.1f} x {h} + {gamma_fill} x ({h}^2 - {hb:g}^2) / 2)", F, "kN/m", C.STATICS,
                      note=f"below ground ({hb:g} m) the soil outside balances the fill inside")
    else:
        st = CalcStep("Lateral force on ringwall", "F", "K (q h + gamma h^2 / 2)",
                      f"{K} x ({q_kPa:.1f} x {h} + {gamma_fill} x {h}^2 / 2)", F, "kN/m", C.STATICS)
    return [st, CalcStep("Hoop tension", "T", "F D / 2", f"{F:.1f} x {D} / 2", T, "kN", C.STATICS)]


def hoop_steel_required(Tu_kN: float, fy: float) -> CalcStep:
    As = Tu_kN * 1000.0 / (0.87 * fy)
    return CalcStep("Hoop steel required", "As,req", "Tu / (0.87 fy)", f"{Tu_kN:.0f}e3 / (0.87 x {fy})",
                    As, "mm2", C.IS456_TENSION)


def bars_area(n: float, dia: float) -> CalcStep:
    if n <= 0 or dia <= 0:
        raise ValueError("Bar count and diameter must be > 0")
    return CalcStep("Hoop steel provided", "As,prov", "n pi phi^2 / 4", f"{n:.0f} x pi x {dia}^2 / 4",
                    n * math.pi * dia ** 2 / 4.0, "mm2", C.STATICS)


def direct_tension_stress(T_kN: float, t: float, h: float, As_mm2: float, fck: float) -> list[CalcStep]:
    """Service direct tensile stress on the uncracked transformed section (IS 3370-2 4.5.1):
    sigma = T / (Ac + (m - 1) As), modular ratio m = 280 / (3 sigma_cbc) as IS 456 B-1.3(d)."""
    from ..design.standards import SIGMA_CBC
    g = max(k for k in SIGMA_CBC if k <= max(15.0, min(fck, 50.0)))
    scbc = SIGMA_CBC[g]
    m = 280.0 / (3.0 * scbc)
    Ac = t * h * 1e6
    s = T_kN * 1000.0 / (Ac + (m - 1.0) * As_mm2)
    return [CalcStep("Modular ratio", "m", "280 / (3 sigma_cbc), IS 456 B-1.3(d)", f"280 / (3 x {scbc:g})", m, "-",
                     C.IS456_EC),
            CalcStep("Direct tensile stress in concrete", "sigma_ct", "T / (Ac + (m-1) As)",
                     f"{T_kN:.0f}e3 / ({Ac:.0f} + {m - 1:.2f} x {As_mm2:.0f})", s, "MPa", C.IS3370_TENSION)]


def vertical_steel(dia: float, spacing: float, t: float) -> tuple[CalcStep, CalcStep]:
    """Both faces: As = 2 x (1000/s) x pi phi^2/4 per metre; minimum 0.12% of t x 1000."""
    As = 2.0 * 1000.0 / spacing * math.pi * dia ** 2 / 4.0
    Amin = 0.0012 * t * 1000.0 * 1000.0
    return (CalcStep("Vertical steel provided (both faces)", "Asv,prov", "2 (1000/s) pi phi^2/4",
                     f"2 x (1000/{spacing}) x pi x {dia}^2/4", As, "mm2/m", C.STATICS),
            CalcStep("Minimum vertical steel", "Asv,min", "0.12% t x 1000", f"0.0012 x {t * 1000:.0f} x 1000",
                     Amin, "mm2/m", C.IS456_WALL_MIN))
