"""FastAPI surface (Phase 2-3 scope): health, clause registry, footing and
bearing endpoints. Each response returns full CheckResult records."""
from __future__ import annotations
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

import json
import os
from pathlib import Path

from fastapi.middleware.cors import CORSMiddleware

from ..core import clauses as C
from ..design import run as design_run
from ..design import schema as design_schema
from ..design import suggest as design_suggest
from ..modules import bearing as b
from ..modules import footing as f

app = FastAPI(title="tankfound engine", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(","),
                   allow_methods=["*"], allow_headers=["*"])

PRESETS = Path(__file__).resolve().parent.parent / "design" / "presets"


@app.get("/design/schema")
def design_schema_ep() -> dict:
    return design_schema.schema_dict()


@app.get("/design/presets")
def design_presets() -> list[dict]:
    return [{"key": p.stem, **json.loads(p.read_text())} for p in sorted(PRESETS.glob("*.json"))]


@app.post("/design/run")
def design_run_ep(inp: design_run.DesignInput) -> dict:
    return design_run.run_design(inp)


@app.post("/design/geometry")
def design_geometry_ep(inp: design_run.DesignInput) -> dict:
    from ..design.geometry import geometry
    return geometry(inp)


@app.post("/design/optimise")
def design_optimise_ep(inp: design_run.DesignInput, objective: str = "cost") -> dict:
    from ..design.optimise import optimise
    if objective not in ("cost", "concrete", "steel", "excavation"):
        raise HTTPException(422, "objective must be cost, concrete, steel or excavation")
    r = optimise(inp, objective)
    return r


class SiteRequest(BaseModel):
    params: dict
    D: Optional[float] = None
    HL: Optional[float] = None
    H: Optional[float] = None


@app.post("/design/price")
def design_price(inp: DesignInput) -> dict:
    from ..design.costing import price
    return price(inp)


@app.post("/design/improvement-guide")
def design_improvement_guide(body: dict) -> dict:
    from ..design.improvement import guide
    return guide(DesignInput.model_validate(body["input"]), body.get("improvement") or {})


@app.post("/design/rebuild")
def design_rebuild(body: dict) -> dict:
    from ..design.quickstart import rebuild
    return rebuild(body["answers"], body.get("overrides") or {})


@app.post("/design/redesign")
def design_redesign(body: dict) -> dict:
    from ..design.quickstart import redesign
    return redesign(body["answers"], body.get("overrides") or {}, None, body.get("reserve"))


@app.post("/design/site")
def design_site_ep(req: SiteRequest) -> dict:
    from ..design.site import site_defaults
    try:
        return site_defaults(req.params, req.D, req.HL, req.H)
    except (KeyError, ValueError) as e:
        raise HTTPException(422, f"site data incomplete: {e}")


@app.post("/design/advise")
def design_advise_ep(inp: design_run.DesignInput, top_above_fgl: Optional[float] = None, objective: str = "cost") -> dict:
    from ..design.advisor import advise
    return advise(inp, top_above_fgl, objective)


@app.post("/documents/read")
async def read_document_ep(file: UploadFile = File(...)) -> dict:
    from ..docread import read_document
    return read_document(file.filename or "document", await file.read())


@app.post("/design/quickstart")
def design_quickstart_ep(answers: dict, objective: str = "cost") -> dict:
    from ..design.quickstart import quickstart
    return quickstart(answers, objective)


@app.post("/design/report.pdf")
def design_report_pdf(inp: design_run.DesignInput) -> Response:
    from ..report.pdf import build_report
    name = (inp.meta.tank_id or "tank").replace("&", "").replace(" ", "_")
    return Response(build_report(inp), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}_foundation_calculation.pdf"'})


@app.post("/design/drawing.dxf")
def design_drawing_dxf(inp: design_run.DesignInput) -> Response:
    from ..report.cad import build_dxf
    name = (inp.meta.tank_id or "tank").replace("&", "").replace(" ", "_")
    return Response(build_dxf(inp), media_type="application/dxf",
                    headers={"Content-Disposition": f'attachment; filename="{name}_foundation_drawings.dxf"'})


@app.post("/design/drawing.zip")
def design_drawing_zip(inp: design_run.DesignInput) -> Response:
    from ..report.cad import build_dxf_zip
    name = (inp.meta.tank_id or "tank").replace("&", "").replace(" ", "_")
    return Response(build_dxf_zip(inp), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}_foundation_drawings.zip"'})


@app.post("/design/drawing.pdf")
def design_drawing_pdf(inp: design_run.DesignInput) -> Response:
    """The drawing sheets (plan, anchor bolts, sections) as A3 PDF pages."""
    from ..report.sheetset import build_sheet_pdf, supported
    if not supported(inp):
        raise HTTPException(status_code=422, detail="Drawing sheets are made for ringwall foundations; use the DXF.")
    name = (inp.meta.tank_id or "tank").replace("&", "").replace(" ", "_")
    return Response(build_sheet_pdf(inp), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}_foundation_drawings.pdf"'})


class ExplainNote(BaseModel):
    input: design_run.DesignInput
    cause: str
    text: str


@app.post("/design/explain-note")
def design_explain_note(body: ExplainNote) -> dict:
    """Read an engineer's explanation for a failing cause; when it gives a usable value, return the changed design."""
    from ..design.explanation import apply
    return apply(body.input, body.cause, body.text)


@app.post("/design/calcsheet")
def design_calcsheet(inp: design_run.DesignInput) -> dict:
    """The calculation in sheet format as data, with calculator checks and failure causes."""
    from ..design.calcsheet import build
    try:
        return build(inp)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/design/calcsheet.pdf")
def design_calcsheet_pdf(inp: design_run.DesignInput) -> Response:
    """The calculation in sheet format (A.1 basic data ... 9.4 bearing capacity), with the issued values beside
    it for a reference design."""
    from ..report.calcsheet_pdf import build_calcsheet_pdf
    if inp.meta.method != "ringwall_strip":
        raise HTTPException(status_code=422, detail="The calculation sheet format is made for a ringwall with footing.")
    name = (inp.meta.tank_id or "tank").replace("&", "").replace(" ", "_")
    return Response(build_calcsheet_pdf(inp), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}_calculation_sheets.pdf"'})


@app.post("/design/report.xlsx")
def design_report_xlsx(inp: design_run.DesignInput) -> Response:
    from ..report.excel import build_workbook
    name = (inp.meta.tank_id or "tank").replace("&", "").replace(" ", "_")
    return Response(build_workbook(inp),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}_foundation_calculation.xlsx"'})


@app.post("/runs")
def save_run(inp: design_run.DesignInput, note: str = "") -> dict:
    from ..store import get_store
    rec = get_store().save(inp, note)
    return {k: rec[k] for k in ("id", "created_at", "input_snapshot_sha256", "summary")}


@app.get("/runs")
def list_runs() -> list[dict]:
    from ..store import get_store
    return get_store().list()


@app.get("/runs/{run_id}")
def get_run(run_id: str) -> dict:
    from ..store import get_store
    r = get_store().get(run_id)
    if r is None:
        raise HTTPException(404, "run not found")
    return r


@app.post("/documents/extract")
async def extract_ep(file: UploadFile = File(...), current: str = Form("{}")) -> dict:
    from ..extract import ExtractionUnavailable, extract
    data = await file.read()
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(413, "PDF larger than 25 MB")
    try:
        return extract(data, file.filename or "document.pdf", json.loads(current or "{}"))
    except ExtractionUnavailable as e:
        raise HTTPException(503, str(e)) from e


@app.post("/design/suggest")
def design_suggest_ep(inp: design_run.DesignInput) -> list[dict]:
    return design_suggest.suggest(inp)


@app.post("/design/auto")
def design_auto_ep(inp: design_run.DesignInput) -> dict:
    return design_suggest.auto_design(inp)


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
