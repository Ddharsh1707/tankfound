"""Traceable engineering inputs.

Every input carries its unit, source document, revision, page and
verification/approval state. Physical dimensions are validated (> 0 where the
quantity is a size). Nothing is ever silently defaulted: a missing input is
``None`` and the checks that need it become NOT_CHECKED.
"""
from __future__ import annotations

import enum
from typing import Optional

from pydantic import BaseModel, Field, model_validator


class Verification(str, enum.Enum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    REJECTED = "rejected"
    CONFLICT = "conflict"


class Approval(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class Source(BaseModel):
    document: str
    revision: str = ""
    page: str = ""


class Param(BaseModel):
    """A single traceable input value."""

    name: str
    value: Optional[float]
    unit: str
    source: Optional[Source] = None
    verification: Verification = Verification.UNVERIFIED
    approval: Approval = Approval.PENDING
    positive: bool = False        # True for physical sizes: zero/negative rejected
    note: str = ""

    @model_validator(mode="after")
    def _check(self) -> "Param":
        if self.positive and self.value is not None and self.value <= 0:
            raise ValueError(f"{self.name} must be > 0 {self.unit}, got {self.value}")
        return self

    @property
    def usable(self) -> bool:
        return self.value is not None and self.verification not in (
            Verification.REJECTED, Verification.CONFLICT)

    @property
    def trusted(self) -> bool:
        """Verified by source AND approved by engineer."""
        return self.usable and self.verification == Verification.VERIFIED and \
            self.approval == Approval.APPROVED


class ParamSet:
    """Helper that resolves params and records which were unverified/missing."""

    def __init__(self, params: dict[str, Param]):
        self._p = params
        self.unverified: list[str] = []
        self.missing: list[str] = []

    def get(self, key: str) -> Optional[float]:
        p = self._p.get(key)
        if p is None or not p.usable:
            if key not in self.missing:
                self.missing.append(key)
            return None
        if not p.trusted and key not in self.unverified:
            self.unverified.append(key)
        return p.value


def detect_conflicts(candidates: list[Param], rel_tol: float = 0.01) -> list[str]:
    """Return messages for params with the same name whose values disagree.

    Example from the reference workbook: liquid density 1020 kg/m3 (MDS) vs SG
    1.25 used for Ge. Conflicting values must be resolved by an engineer.
    """
    by_name: dict[str, list[Param]] = {}
    for p in candidates:
        if p.value is not None:
            by_name.setdefault(p.name, []).append(p)
    msgs = []
    for name, ps in by_name.items():
        vals = [p.value for p in ps]
        lo, hi = min(vals), max(vals)
        ref = max(abs(lo), abs(hi), 1e-12)
        if (hi - lo) / ref > rel_tol:
            srcs = "; ".join(
                f"{p.source.document if p.source else '?'}: {p.value} {p.unit}" for p in ps)
            msgs.append(f"CONFLICT {name}: {srcs}")
    return msgs


class Units:
    """Explicit conversions. The engine works in kN, m, kPa, kNm internally."""

    G = 9.81  # m/s2

    @staticmethod
    def density_to_unit_weight(rho_kg_m3: float) -> float:
        """kg/m3 -> kN/m3.  1020 kg/m3 -> 10.006 kN/m3 (NOT 1020/100 = 10.2)."""
        return rho_kg_m3 * Units.G / 1000.0

    @staticmethod
    def tonne_to_kN(t: float) -> float:
        return t * Units.G

    @staticmethod
    def kN_per_m_to_N_per_m(w: float) -> float:
        return w * 1000.0

    @staticmethod
    def kNm_to_Nm(m: float) -> float:
        return m * 1000.0
