"""Reports, optimiser, saved runs and document extraction through the API."""
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from tankfound import extract as ex
from tankfound.api.main import app

PRESETS = Path(__file__).parents[1] / "tankfound/design/presets"
DONE = json.loads((PRESETS / "112_TT_CR_019CD_completed.json").read_text())
client = TestClient(app)


def test_pdf_and_excel_endpoints():
    r = client.post("/design/report.pdf", json=DONE)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert len(PdfReader(io.BytesIO(r.content)).pages) > 10
    x = client.post("/design/report.xlsx", json=DONE)
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_optimise_endpoint_rejects_unknown_objective():
    assert client.post("/design/optimise?objective=beauty", json=DONE).status_code == 422


def test_saved_run_is_reproducible(tmp_path, monkeypatch):
    monkeypatch.setenv("TANKFOUND_DATA", str(tmp_path))
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    saved = client.post("/runs?note=test", json=DONE).json()
    listing = client.get("/runs").json()
    assert listing[0]["id"] == saved["id"]
    rec = client.get(f"/runs/{saved['id']}").json()
    rerun = client.post("/design/run", json=rec["input_snapshot"]).json()
    assert [(c["check_id"], c["status"]) for c in rerun["checks"]] == [(c["check_id"], c["status"]) for c in rec["checks"]]
    assert client.get("/runs/not-a-run").status_code == 404


def _pdf(lines):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for l in lines:
        c.drawString(50, y, l)
        y -= 20
    c.showPage()
    c.save()
    return buf.getvalue()


def test_extraction_returns_unverified_values_with_page_and_conflicts():
    pdf = _pdf(["Tank diameter 27 m", "Liquid density 1250 kg/m3"])
    fake = lambda prompt: json.dumps([
        {"key": "D", "value": 27, "unit": "m", "page": 1, "quote": "Tank diameter 27 m", "note": ""},
        {"key": "rho", "value": 1250, "unit": "kg/m3", "page": 1, "quote": "Liquid density 1250 kg/m3", "note": ""},
        {"key": "made_up_key", "value": 5, "unit": "", "page": 1, "quote": "", "note": ""},
    ])
    out = ex.extract(pdf, "MDS.pdf", {"rho": 1020, "D": 27}, call=fake)
    items = {i["key"]: i for i in out["items"]}
    assert set(items) == {"D", "rho"}                       # unknown keys dropped
    assert all(i["verified"] is False for i in items.values())
    assert items["rho"]["conflict"] is True and items["D"]["conflict"] is False
    assert "MDS.pdf p.1" in items["rho"]["source"]


def test_extraction_prompt_forbids_calculation():
    p = ex.build_prompt(["x"])
    assert "Do not calculate" in p and "Return ONLY a JSON array" in p


def test_extraction_endpoint_without_key_is_503(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = client.post("/documents/extract", files={"file": ("a.pdf", _pdf(["Tank diameter 27 m"]), "application/pdf")})
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]
