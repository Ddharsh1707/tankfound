"""Module C - wind on the tank shell, IS 875 Part 3.

k2 (terrain/height), Cf (force coefficient) and the 2015 factors Kd, Ka, Kc
are read from the code tables by the engineer and entered as inputs; no table
values are embedded here. Clauses stay UNVERIFIED until checked.
"""
from __future__ import annotations

from ..core import clauses as C
from ..core.result import CalcStep


def design_wind_speed(Vb: float, k1: float, k2: float, k3: float, k4: float) -> CalcStep:
    for v, n in ((Vb, "Vb"), (k1, "k1"), (k2, "k2"), (k3, "k3"), (k4, "k4")):
        if v <= 0:
            raise ValueError(f"{n} must be > 0")
    Vz = Vb * k1 * k2 * k3 * k4
    return CalcStep("Design wind speed", "Vz", "Vb k1 k2 k3 k4", f"{Vb} x {k1} x {k2} x {k3} x {k4}",
                    Vz, "m/s", C.IS875_VZ)


def design_pressure(Vz: float, Kd: float, Ka: float, Kc: float) -> tuple[CalcStep, CalcStep]:
    """pz = 0.6 Vz^2 (N/m2); pd = Kd Ka Kc pz, not less than 0.7 pz."""
    pz = 0.6 * Vz ** 2
    pd_raw = Kd * Ka * Kc * pz
    pd = max(pd_raw, 0.7 * pz)
    return (CalcStep("Wind pressure", "pz", "0.6 Vz^2", f"0.6 x {Vz:.2f}^2", pz, "N/m2", C.IS875_PZ),
            CalcStep("Design wind pressure", "pd", "max(Kd Ka Kc pz, 0.7 pz)",
                     f"max({Kd} x {Ka} x {Kc} x {pz:.0f}, 0.7 x {pz:.0f})", pd, "N/m2", C.IS875_PZ,
                     note="0.7 pz floor governs" if pd > pd_raw else ""))


def tank_wind_load(pd_N_m2: float, Cf: float, D: float, H: float) -> tuple[CalcStep, CalcStep]:
    """Uniform pressure over the projected shell area D x H (pd taken at the top: conservative).
    F = Cf pd D H;  Mw = F H / 2."""
    if Cf <= 0 or D <= 0 or H <= 0:
        raise ValueError("Cf, D, H must be > 0")
    F = Cf * pd_N_m2 * D * H / 1000.0
    M = F * H / 2.0
    return (CalcStep("Wind force on shell", "Fw", "Cf pd D H", f"{Cf} x {pd_N_m2:.0f} x {D} x {H} / 1000",
                     F, "kN", C.IS875_F),
            CalcStep("Wind overturning moment at base", "Mw", "Fw H / 2", f"{F:.1f} x {H} / 2", M, "kNm",
                     C.STATICS))
