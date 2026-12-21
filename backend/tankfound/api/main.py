"""FastAPI surface (Phase 2-3 scope): health, clause registry, footing and
bearing endpoints. Each response returns full CheckResult records."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from ..core import clauses as C
from ..modules import bearing as b
from ..modules import footing as f

app = FastAPI(title="tankfound engine", version="0.1.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/clauses")
def clauses() -> list[dict]:
    return [c.to_dict() for c in C.all_clauses()]


class FootingReq(BaseModel):
    width_m: float = Field(gt=0)
    thickness_m: float = Field(gt=0)
    wall_thickness_m: float = Field(gt=0)
    p_net_kPa: float
    fck: float = Field(gt=0)
    fy: float = Field(gt=0)
    cover_mm: float = Field(gt=0)
    bar_dia_mm: float = Field(gt=0)
    spacing_mm: float = Field(gt=0)
    load_factor: float = Field(default=1.5, gt=0)


@app.post("/calc/footing")
def calc_footing(req: FootingReq) -> list[dict]:
    try:
        return [r.to_dict() for r in f.design_footing(f.FootingInput(**req.model_dump()))]
    except (ValueError, ArithmeticError) as e:
        raise HTTPException(422, str(e)) from e


class BearingReq(BaseModel):
    B: float = Field(gt=0)
    Df: float = Field(ge=0)
    gamma: float = Field(gt=0)
    c: float = Field(ge=0)
    phi_deg: float = Field(ge=0, lt=50)
    mode: str
    FS: float = Field(default=2.5, gt=0)
    adopted_net_sbc: float | None = None


@app.post("/calc/bearing")
def calc_bearing(req: BearingReq) -> dict:
    try:
        r = b.is6403_strip(req.B, req.Df, req.gamma, req.c, req.phi_deg, req.mode, req.FS)  # type: ignore[arg-type]
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    out = {"q_nu": r.q_nu, "q_ns": r.q_ns, "q_gross_safe": r.q_gross_safe, "terms": r.terms}
    if req.adopted_net_sbc is not None:
        out["sbc_support_check"] = b.sbc_consistency_check(req.adopted_net_sbc, r).to_dict()
    return out
