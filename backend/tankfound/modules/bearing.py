"""Module D - IS 6403 bearing capacity, with explicit gross/net bookkeeping.

Two rules enforced in code:
1. Overburden q at founding level is gamma * Df. Applied pressure can never be
   used as q (reference workbook, C1).
2. A pressure is tagged 'gross' or 'net'. Comparing a gross pressure with a net
   capacity raises an error (C2). Any increase factor on capacity must carry a
   documented source, otherwise it is refused.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Optional

from ..core import clauses as C
from ..core.result import CalcStep, CheckResult

Basis = Literal["gross", "net"]


@dataclass(frozen=True)
class Pressure:
    value_kPa: float
    basis: Basis
    label: str = ""


class BasisMismatch(ValueError):
    pass


def bearing_factors(phi_deg: float) -> tuple[float, float, float]:
    """(Nc, Nq, Ngamma). Nq = e^(pi tan phi) tan^2(45+phi/2); Nc = (Nq-1)cot phi;
    Ngamma = 2(Nq+1) tan phi.  phi = 0: Nc = 5.14, Nq = 1, Ngamma = 0.
    Expected to match IS 6403 Table 1 (phi = 30: 30.14 / 18.40 / 22.40)."""
    if not 0 <= phi_deg < 50:
        raise ValueError("phi must be in [0, 50) degrees")
    if phi_deg == 0:
        return 5.14, 1.0, 0.0
    p = math.radians(phi_deg)
    Nq = math.exp(math.pi * math.tan(p)) * math.tan(math.pi / 4 + p / 2) ** 2
    Nc = (Nq - 1.0) / math.tan(p)
    Ng = 2.0 * (Nq + 1.0) * math.tan(p)
    return Nc, Nq, Ng


@dataclass(frozen=True)
class BearingResult:
    q_nu: float           # net ultimate, kPa
    q_ns: float           # net safe, kPa
    q_gross_safe: float   # gross safe = q_ns + gamma Df, kPa
    terms: dict
    steps: list[CalcStep]


def is6403_strip(B: float, Df: float, gamma: float, c: float, phi_deg: float,
                 mode: Literal["general", "local"], FS: float = 2.5,
                 water_factor: float = 1.0, gamma_above: Optional[float] = None,
                 shape: tuple[float, float, float] = (1.0, 1.0, 1.0)) -> BearingResult:
    """Net ultimate bearing capacity of a strip footing (shape factors = 1).

    q_nu = c Nc + q (Nq - 1) + 0.5 B gamma Ngamma W'
    with q = gamma_above * Df. Local shear: c' = 2c/3, tan phi' = 2/3 tan phi.
    Depth factors (IS 6403 5.1.2.2): dc = 1 + 0.2 (Df/B) sqrt(N_phi); dq = d_gamma = 1 for phi < 10 deg, else
    1 + 0.1 (Df/B) sqrt(N_phi), N_phi = tan^2(45 + phi/2). Inclination factors are 1 (vertical load).
    """
    if B <= 0 or Df < 0 or gamma <= 0 or FS <= 0:
        raise ValueError("B, gamma, FS must be > 0 and Df >= 0")
    if not 0.5 <= water_factor <= 1.0:
        raise ValueError("Water-table factor W' must be in [0.5, 1.0]")
    ga = gamma if gamma_above is None else gamma_above
    if mode == "local":
        c_use = 2.0 * c / 3.0
        phi_use = math.degrees(math.atan(2.0 / 3.0 * math.tan(math.radians(phi_deg))))
    elif mode == "general":
        c_use, phi_use = c, phi_deg
    else:
        raise ValueError("mode must be 'general' or 'local'")
    Nc, Nq, Ng = bearing_factors(phi_use)
    q = ga * Df
    sc, sq, sg = shape
    nphi = math.tan(math.radians(45.0 + phi_use / 2.0)) ** 2
    dc = 1.0 + 0.2 * (Df / B) * math.sqrt(nphi)
    dq = dg = 1.0 if phi_use < 10.0 else 1.0 + 0.1 * (Df / B) * math.sqrt(nphi)
    t_c = c_use * Nc * sc * dc
    t_q = q * (Nq - 1.0) * sq * dq
    t_g = 0.5 * B * gamma * Ng * water_factor * sg * dg
    q_nu = t_c + t_q + t_g
    q_ns = q_nu / FS
    steps = [
        CalcStep("Bearing factors", "Nc, Nq, Ng", "IS 6403 Table 1",
                 f"phi = {phi_use:.2f} deg ({mode} shear)", Nq, "-", C.IS6403_FACTORS,
                 note=f"Nc = {Nc:.2f}, Nq = {Nq:.2f}, Ngamma = {Ng:.2f}"),
        CalcStep("Overburden at founding level", "q", "gamma * Df", f"{ga} x {Df}", q, "kPa", C.IS6403_BC),
        CalcStep("Depth factors", "dc, dq = dg", "1 + 0.2 (Df/B) sqrt(N_phi); 1 (phi < 10) or 1 + 0.1 (Df/B) sqrt(N_phi)",
                 f"Df/B = {Df / B:.3f}, N_phi = {nphi:.3f}", dc, "-", C.IS6403_BC, note=f"dc = {dc:.3f}, dq = dg = {dq:.3f}"),
        CalcStep("Net ultimate bearing capacity", "q_nu",
                 "c Nc dc + q(Nq-1) dq + 0.5 B gamma Ngamma dg W'" if shape == (1.0, 1.0, 1.0) else
                 "c Nc sc dc + q(Nq-1) sq dq + 0.5 B gamma Ngamma sg dg W'  (circle: sc 1.3, sq 1.2, sg 0.6)",
                 f"{t_c:.1f} + {t_q:.1f} + {t_g:.1f}", q_nu, "kPa", C.IS6403_BC if shape == (1.0, 1.0, 1.0) else C.IS6403_SHAPE),
        CalcStep("Net safe bearing capacity", "q_ns", "q_nu / FS", f"{q_nu:.1f} / {FS}", q_ns, "kPa", C.IS6403_BC),
        CalcStep("Gross safe bearing capacity", "q_gs", "q_ns + gamma Df", f"{q_ns:.1f} + {q:.1f}",
                 q_ns + q, "kPa", C.IS6403_BC),
    ]
    return BearingResult(q_nu, q_ns, q_ns + q,
                         {"Nc": Nc, "Nq": Nq, "Ngamma": Ng, "q": q, "c_term": t_c, "q_term": t_q,
                          "gamma_term": t_g, "phi_used": phi_use, "c_used": c_use}, steps)


def gross_allowable(net_allowable_kPa: float, gamma: float, Df: float,
                    increase_factor: float = 1.0, increase_source: str = "") -> Pressure:
    """Gross allowable = factor x net allowable + gamma Df.

    An increase factor other than 1.0 (e.g. for transient seismic/wind or
    hydrotest) is refused unless ``increase_source`` documents it.
    """
    if increase_factor != 1.0 and not increase_source.strip():
        raise ValueError("Capacity increase factor needs a documented source (spec clause, geotech report)")
    return Pressure(increase_factor * net_allowable_kPa + gamma * Df, "gross",
                    f"gross allowable (x{increase_factor})")


def bearing_check(check_id: str, applied: Pressure, allowable: Pressure, load_case: str,
                  steps: Optional[list[CalcStep]] = None, unverified: Optional[list[str]] = None) -> CheckResult:
    if applied.basis != allowable.basis:
        raise BasisMismatch(f"Cannot compare {applied.basis} pressure with {allowable.basis} capacity")
    actions = []
    if applied.value_kPa > allowable.value_kPa:
        actions = ["Increase footing width", "Ground improvement (stone columns, DSM)",
                   "Replace unsuitable soil", "Consider pile-supported foundation",
                   "Confirm improved-ground SBC with geotechnical engineer"]
    return CheckResult(check_id, f"Bearing pressure ({applied.basis})", applied.value_kPa,
                       allowable.value_kPa, "<=", "kPa", C.IS6403_BC, load_case,
                       steps=steps or [], unverified_inputs=unverified or [], corrective_actions=actions)


def sbc_consistency_check(adopted_net_sbc: float, computed: BearingResult) -> CheckResult:
    """The adopted design SBC must be supported by the shear-capacity calc (C1)."""
    return CheckResult("BRG-SBC-SUPPORT", "Adopted SBC supported by IS 6403 shear capacity",
                       adopted_net_sbc, computed.q_ns, "<=", "kPa", C.IS6403_BC,
                       "Soil parameters", steps=computed.steps,
                       corrective_actions=[] if adopted_net_sbc <= computed.q_ns else
                       ["Agree one set of soil parameters with the geotech engineer",
                        "Obtain improved-ground SBC with its basis"])
