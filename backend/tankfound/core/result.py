"""Calculation step and check-result records.

Every engineering number the engine produces is wrapped in a ``CalcStep`` that
carries its formula, the substituted values, the unit and the clause it comes
from. Every check is a ``CheckResult`` whose status is *computed* from a numeric
comparison. There is no code path that lets a caller set PASS/FAIL directly.
"""
from __future__ import annotations

import enum
import operator
from dataclasses import dataclass, field
from typing import Callable, Optional

from .clauses import Clause, is_verified as clause_verified


class Status(str, enum.Enum):
    PASS = "PASS"              # numeric check passes
    FAIL = "FAIL"              # numeric check fails
    NOT_CHECKED = "NOT_CHECKED"  # mandatory input missing


_COMPARATORS: dict[str, Callable[[float, float], bool]] = {
    "<=": operator.le,
    "<": operator.lt,
    ">=": operator.ge,
    ">": operator.gt,
}


@dataclass(frozen=True)
class CalcStep:
    """One traceable line of a calculation."""

    name: str
    symbol: str
    formula: str
    substitution: str
    value: float
    unit: str
    clause: Optional[Clause] = None
    note: str = ""

    def __post_init__(self) -> None:
        # long floats in the printed substitution (e.g. 427.5135289529169) are shown to 4 significant decimals;
        # the value itself is untouched
        import re
        object.__setattr__(self, "substitution", re.sub(r"(-?\d+\.\d{5,})", lambda m: f"{float(m.group(1)):.4g}"
                                   if abs(float(m.group(1))) < 1 else f"{float(m.group(1)):.2f}", self.substitution))


@dataclass
class CheckResult:
    """Outcome of a single engineering check.

    ``status`` is derived in ``__post_init__`` from ``demand``, ``capacity`` and
    ``comparator``. It cannot be passed in.
    """

    check_id: str
    name: str
    demand: Optional[float]
    capacity: Optional[float]
    comparator: str            # demand <comparator> capacity must hold for PASS
    unit: str
    clause: Optional[Clause]
    load_case: str
    steps: list[CalcStep] = field(default_factory=list)
    unverified_inputs: list[str] = field(default_factory=list)
    missing_inputs: list[str] = field(default_factory=list)
    corrective_actions: list[str] = field(default_factory=list)
    status: Status = field(init=False)
    numeric_pass: Optional[bool] = field(init=False)

    def __post_init__(self) -> None:
        if self.comparator not in _COMPARATORS:
            raise ValueError(f"Unknown comparator {self.comparator!r}")
        if self.missing_inputs or self.demand is None or self.capacity is None:
            self.numeric_pass = None
            self.status = Status.NOT_CHECKED
            return
        self.numeric_pass = bool(_COMPARATORS[self.comparator](self.demand, self.capacity))
        # status follows the numbers only: PASS or FAIL (NOT_CHECKED when inputs are missing)
        self.status = Status.PASS if self.numeric_pass else Status.FAIL

    @property
    def difference(self) -> Optional[float]:
        if self.demand is None or self.capacity is None:
            return None
        return self.capacity - self.demand if self.comparator in ("<=", "<") else self.demand - self.capacity

    @property
    def utilisation(self) -> Optional[float]:
        """demand/capacity for '<=' checks, capacity/demand for '>=' checks."""
        if self.demand is None or self.capacity is None:
            return None
        if self.comparator in ("<=", "<"):
            return self.demand / self.capacity if self.capacity else float("inf")
        return self.capacity / self.demand if self.demand else float("inf")

    def to_dict(self) -> dict:
        return {
            "check_id": self.check_id,
            "name": self.name,
            "status": self.status.value,
            "demand": self.demand,
            "capacity": self.capacity,
            "comparator": self.comparator,
            "difference": self.difference,
            "utilisation": self.utilisation,
            "unit": self.unit,
            "load_case": self.load_case,
            "clause": ({**self.clause.to_dict(), "verified": clause_verified(self.clause)}
                       if self.clause else None),
            "unverified_inputs": self.unverified_inputs,
            "missing_inputs": self.missing_inputs,
            "corrective_actions": self.corrective_actions,
            "steps": [
                {
                    "name": s.name, "symbol": s.symbol, "formula": s.formula,
                    "substitution": s.substitution, "value": s.value, "unit": s.unit,
                    "clause": s.clause.to_dict() if s.clause else None, "note": s.note,
                }
                for s in self.steps
            ],
        }
