"""Readiness badge, drawings, bar schedule and report pages."""
import io
import json
from pathlib import Path

from openpyxl import load_workbook
from pypdf import PdfReader

from tankfound.design.geometry import geometry
from tankfound.design.readiness import CONFIRMATIONS
from tankfound.design.run import DesignInput, run_design
from tankfound.report import drawings as DW
from tankfound.report.excel import build_workbook
from tankfound.report.pdf import build_report

P = Path(__file__).resolve().parents[1] / "tankfound/design/presets"


def _load(name):
    return DesignInput.model_validate(json.loads((P / f"{name}.json").read_text()))


def _set(inp, k, v):
    d = inp.model_dump()
    d["values"][k] = {"value": v, "verified": False, "source": "test"}
    return DesignInput.model_validate(d)


def test_improved_open_then_ready():
    inp = _load("112_TT_CR_019CD_workbook_rev00_improved")
    r = run_design(inp)["readiness"]
    assert r["level"] == "open" and r["badge"] == "OPEN ITEMS" and r["open"] > 0
    inp = _set(_set(inp, "plt_sbc", 300.0), "liq_fs", 1.3)
    d = inp.model_dump()
    d["meta"]["confirmations"] = {c[0]: True for c in CONFIRMATIONS}
    r = run_design(DesignInput.model_validate(d))["readiness"]
    assert r["level"] == "ready" and r["badge"] == "READY TO BUILD" and r["open"] == 0


def test_low_plate_load_test_fails():
    inp = _set(_load("112_TT_CR_019CD_workbook_rev00_improved"), "plt_sbc", 200.0)
    res = run_design(inp)
    assert res["readiness"]["level"] == "fail"
    assert any(c["status"] == "FAIL" and c["check_id"].startswith("BRG-SBC-SUPPORT") for c in res["checks"])


def test_changed_measurement_changes_result():
    inp = _load("112_TT_CR_019CD_workbook_rev00_improved")
    a = run_design(inp)
    b = run_design(_set(inp, "footing_b", 1.2))
    assert [c["status"] for c in a["checks"]] != [c["status"] for c in b["checks"]]


def test_drawings_and_schedule():
    for name in ("112_TT_CR_019CD_workbook_rev00_improved", "112_TT_CR_019CD_trial_raft"):
        g = geometry(_load(name))
        for f in (DW.section, DW.plan, DW.anchor_detail, DW.soil_profile):
            assert f(g).width > 0
        sch = DW.rebar_schedule(g)
        assert sch and all(r[4] > 0 and abs(r[5] - r[4] * 0.00617 * float(r[2][1:]) ** 2) < 1e-6 for r in sch)


def test_reports_carry_badge_and_drawings():
    inp = _load("112_TT_CR_019CD_workbook_rev00_improved")
    text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(build_report(inp))).pages)
    for s in ("OPEN ITEMS", "Design readiness", "D1. Cross-section", "D5. Reinforcement schedule"):
        assert s in text
    wb = load_workbook(io.BytesIO(build_workbook(inp)))
    assert "Readiness" in wb.sheetnames and "Bar schedule" in wb.sheetnames
    assert wb["Readiness"]["A2"].value == "OPEN ITEMS"
