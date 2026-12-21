"""Module E - settlement under the full circular tank load.

Stress at depth uses Boussinesq for a uniformly loaded circle of the *tank*
radius (never the footing width). Layered soils are split into sublayers and
each compressible layer contributes its own consolidation settlement.

Results from this module are classed as estimates: checks can reach REVIEW at
best until the geotech engineer accepts the soil profile and moduli.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from scipy import integrate

from ..core import clauses as C
from ..core.result import CalcStep, CheckResult


def stress_centre(q: float, R: float, z: float) -> float:
    """Closed form under the centre: q [1 - (1/(1+(R/z)^2))^1.5]."""
    if z <= 0:
        return q
    return q * (1.0 - (1.0 / (1.0 + (R / z) ** 2)) ** 1.5)


def stress_at(q: float, R: float, r: float, z: float) -> float:
    """Vertical stress at radial offset r, depth z, by integrating Boussinesq
    point loads over the disk. Validated against ``stress_centre``."""
    if z <= 0:
        return q if r < R else (q / 2.0 if math.isclose(r, R) else 0.0)
    if r == 0:
        return stress_centre(q, R, z)

    def f(theta: float, s: float) -> float:
        d2 = s * s + r * r - 2.0 * s * r * math.cos(theta)
        return 3.0 * z ** 3 * s / (2.0 * math.pi * (d2 + z * z) ** 2.5)

    val, _ = integrate.dblquad(f, 0.0, R, 0.0, 2.0 * math.pi, epsabs=1e-9, epsrel=1e-7)
    return q * val


@dataclass(frozen=True)
class SoilLayer:
    name: str
    thickness_m: float
    gamma_kN_m3: float
    gamma_sat_kN_m3: Optional[float] = None
    compressible: bool = False
    Cc: Optional[float] = None
    Cr: Optional[float] = None
    e0: Optional[float] = None
    sigma_p_kPa: Optional[float] = None   # preconsolidation; None => normally consolidated
    Es_kPa: Optional[float] = None
    nu: Optional[float] = None

    def __post_init__(self) -> None:
        if self.thickness_m <= 0 or self.gamma_kN_m3 <= 0:
            raise ValueError(f"Layer {self.name}: thickness and unit weight must be > 0")
        if self.compressible and (self.Cc is None or self.e0 is None):
            raise ValueError(f"Layer {self.name}: compressible layer needs Cc and e0")
        if self.nu is not None and not 0 <= self.nu < 0.5:
            raise ValueError(f"Layer {self.name}: Poisson's ratio must be in [0, 0.5)")


@dataclass
class SettlementResult:
    centre_mm: float
    edge_mm: float
    per_layer: list[dict] = field(default_factory=list)
    steps: list[CalcStep] = field(default_factory=list)


def consolidation(q_net: float, D: float, layers: list[SoilLayer], found_depth_m: float,
                  gwt_depth_m: Optional[float] = None, sublayer_m: float = 0.5) -> SettlementResult:
    """1-D primary consolidation at centre and edge, summed over sublayers.

    ``layers`` start at founding level. ``found_depth_m`` and the layers' unit
    weights set the initial effective stress; below ``gwt_depth_m`` (from
    ground level) submerged weight is used.
    """
    if q_net <= 0 or D <= 0:
        raise ValueError("q_net and D must be > 0")
    R = D / 2.0
    gw = 9.81
    # Effective stress at founding level uses the first layer's gamma for the
    # soil above it (documented simplification; supply a top layer if different).
    g0 = layers[0].gamma_kN_m3
    sig0_top = g0 * found_depth_m if gwt_depth_m is None or gwt_depth_m >= found_depth_m else \
        g0 * gwt_depth_m + (g0 - gw) * (found_depth_m - gwt_depth_m)

    total_c = total_e = 0.0
    per = []
    z_top = 0.0
    sig_top = sig0_top
    for L in layers:
        n = max(1, math.ceil(L.thickness_m / sublayer_m))
        h = L.thickness_m / n
        sc_c = sc_e = 0.0
        for i in range(n):
            zm = z_top + (i + 0.5) * h
            depth_gl = found_depth_m + zm
            submerged = gwt_depth_m is not None and depth_gl > gwt_depth_m
            g_eff = (L.gamma_sat_kN_m3 or L.gamma_kN_m3) - gw if submerged else L.gamma_kN_m3
            sig0 = sig_top + g_eff * (i + 0.5) * h
            if L.compressible:
                for r, acc in ((0.0, "c"), (R, "e")):
                    ds = stress_at(q_net, R, r, zm)
                    s = _cons(L, sig0, ds, h)
                    if acc == "c":
                        sc_c += s
                    else:
                        sc_e += s
        # advance effective stress to bottom of layer
        depth_mid = found_depth_m + z_top + L.thickness_m / 2
        sub = gwt_depth_m is not None and depth_mid > gwt_depth_m
        sig_top += ((L.gamma_sat_kN_m3 or L.gamma_kN_m3) - gw if sub else L.gamma_kN_m3) * L.thickness_m
        z_top += L.thickness_m
        total_c += sc_c
        total_e += sc_e
        per.append({"layer": L.name, "centre_mm": sc_c * 1000, "edge_mm": sc_e * 1000})
    steps = [CalcStep("Consolidation settlement (centre)", "Sc", "sum Cc h/(1+e0) log10((s0+ds)/s0)",
                      f"{len(layers)} layers, Boussinesq ds under circle R = {R} m",
                      total_c * 1000, "mm", C.IS8009_CONS),
             CalcStep("Consolidation settlement (edge)", "Se", "same, ds at r = R",
                      "", total_e * 1000, "mm", C.IS8009_CONS)]
    return SettlementResult(total_c * 1000, total_e * 1000, per, steps)


def _cons(L: SoilLayer, sig0: float, ds: float, h: float) -> float:
    if sig0 <= 0:
        raise ArithmeticError("Non-positive initial effective stress")
    sig1 = sig0 + ds
    e0 = L.e0
    if L.sigma_p_kPa is None or L.sigma_p_kPa <= sig0:
        return L.Cc * h / (1 + e0) * math.log10(sig1 / sig0)
    if L.Cr is None:
        raise ValueError(f"Layer {L.name}: overconsolidated layer needs Cr")
    if sig1 <= L.sigma_p_kPa:
        return L.Cr * h / (1 + e0) * math.log10(sig1 / sig0)
    return (L.Cr * math.log10(L.sigma_p_kPa / sig0) + L.Cc * math.log10(sig1 / L.sigma_p_kPa)) * h / (1 + e0)


def immediate_flexible_circle(q_net: float, D: float, Es_kPa: float, nu: float) -> tuple[CalcStep, CalcStep]:
    """Flexible circle on a homogeneous elastic half-space (upper bound for layered soil).
    Centre: q D (1-nu^2)/Es.  Edge: (2/pi) x centre."""
    if Es_kPa <= 0 or not 0 <= nu < 0.5:
        raise ValueError("Es must be > 0 and nu in [0, 0.5)")
    s_c = q_net * D * (1 - nu ** 2) / Es_kPa * 1000.0
    s_e = 2.0 / math.pi * s_c
    return (CalcStep("Immediate settlement (centre)", "Si,c", "q D (1-nu^2)/Es",
                     f"{q_net:.1f} x {D} x (1-{nu}^2) / {Es_kPa}", s_c, "mm", C.IS8009_IMM,
                     note="Half-space upper bound; layered analysis will give less"),
            CalcStep("Immediate settlement (edge)", "Si,e", "(2/pi) Si,c", f"0.637 x {s_c:.1f}",
                     s_e, "mm", C.IS8009_IMM))


def settlement_checks(centre_mm: float, edge_mm: float, D: float, limits: dict,
                      steps: list[CalcStep]) -> list[CheckResult]:
    """Checks against project (tender) limits. Settlement is an estimate: results
    are tagged so they cannot reach PASS without geotech acceptance."""
    tag = ["settlement method/soil profile: estimate pending geotech acceptance"]
    out = []
    if "centre_mm" in limits:
        out.append(CheckResult("SET-CENTRE", "Centre settlement", centre_mm, limits["centre_mm"], "<=", "mm",
                               C.PROJECT_SPEC, "Operating (long term)", steps=steps, unverified_inputs=tag,
                               corrective_actions=["Ground improvement", "Preloading", "Deep foundations"]
                               if centre_mm > limits["centre_mm"] else []))
    if "edge_mm" in limits:
        out.append(CheckResult("SET-EDGE", "Edge settlement", edge_mm, limits["edge_mm"], "<=", "mm",
                               C.PROJECT_SPEC, "Operating (long term)", steps=steps, unverified_inputs=tag,
                               corrective_actions=["Ground improvement", "Preloading", "Stiffer foundation"]
                               if edge_mm > limits["edge_mm"] else []))
    if "differential_ratio" in limits:
        diff = centre_mm - edge_mm
        cap = D * 1000.0 * limits["differential_ratio"]
        out.append(CheckResult("SET-DIFF", "Centre-to-edge differential settlement", diff, cap, "<=", "mm",
                               C.PROJECT_SPEC, "Operating (long term)", steps=steps, unverified_inputs=tag))
    return out


# ---------------------------------------------------------------- layered elastic settlement
def disp_centre(q: float, a: float, z: float, E: float, nu: float) -> float:
    """Vertical displacement (m) on the axis of a flexible uniformly loaded circle
    (radius a) at depth z in a homogeneous half-space (Poulos & Davis closed form).
    z = 0 gives 2 q a (1 - nu^2)/E."""
    x = z / a
    root = math.sqrt(1.0 + x * x)
    return 2.0 * q * a * (1.0 - nu ** 2) / E * (root - x) * (1.0 + x / (2.0 * (1.0 - nu) * root))


def disp_at(q: float, a: float, r: float, z: float, E: float, nu: float) -> float:
    """Vertical displacement (m) at radius r, depth z by integrating the Boussinesq
    point-load displacement w = P (1+nu)/(2 pi E R) [2(1-nu) + z^2/R^2] over the disk."""
    if r == 0:
        return disp_centre(q, a, z, E, nu)
    zz = max(z, 1e-3 * a)

    def f(theta: float, s: float) -> float:
        R = math.sqrt(s * s + r * r - 2.0 * s * r * math.cos(theta) + zz * zz)
        return s * (1.0 + nu) / (2.0 * math.pi * E * R) * (2.0 * (1.0 - nu) + zz * zz / (R * R))

    val, _ = integrate.dblquad(f, 0.0, a, 0.0, 2.0 * math.pi, epsabs=1e-12, epsrel=1e-6)
    return q * val


def immediate_layered(q_net: float, D: float, layers: list[tuple[float, float, float]]) -> tuple[float, float]:
    """Steinbrenner-type layered sum: each layer (thickness, Es, nu) contributes
    w(top) - w(bottom) computed in a half-space with that layer's modulus.
    Material below the last layer is taken as rigid. Returns (centre_mm, edge_mm)."""
    a = D / 2.0
    z = 0.0
    sc = se = 0.0
    for h, E, nu in layers:
        if h <= 0 or E <= 0 or not 0 <= nu < 0.5:
            raise ValueError("Each layer needs thickness > 0, Es > 0 and 0 <= nu < 0.5")
        sc += disp_at(q_net, a, 0.0, z, E, nu) - disp_at(q_net, a, 0.0, z + h, E, nu)
        se += disp_at(q_net, a, a, z, E, nu) - disp_at(q_net, a, a, z + h, E, nu)
        z += h
    return sc * 1000.0, se * 1000.0
