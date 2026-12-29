"""Calculation in sheet format: same numbers and statuses as the engine, issued values compared for the reference."""
import json

import pytest
from pypdf import PdfReader
import io

from tankfound.design import quickstart as q
from tankfound.design.calcsheet import build
from tankfound.design.run import DesignInput, run_checks, with_derived
from tankfound.report.calcsheet_pdf import build_calcsheet_pdf


@pytest.fixture(scope="module")
def issued() -> DesignInput:
    ans = [v for k, v in q.EXAMPLES.items() if "calculation and drawing" in k][0]
    inp, _, _ = q.build(ans)
    g = q._given_option(inp, ans["_given"])
    return DesignInput.model_validate(g["input"])


def _line(r, key):
    for s in r["sections"]:
        for l in s["lines"]:
            if l["key"] == key:
                return l["value"]
    raise KeyError(key)


def test_issued_example_carries_its_own_data(issued):
    assert issued.meta.reference == "issued-rev00"
    assert issued.meta.tank_id == "112-TT-CR-019C&D"
    assert len(issued.shell_courses.rows) == 14
    assert float(issued.values["roof_weight"].value) == pytest.approx(392.9)


def test_lines_are_the_corrected_values(issued):
    r = build(issued)
    assert _line(r, "Xs") == pytest.approx(8.03, abs=0.01)          # heights from the base, all 14 courses
    assert _line(r, "Xc") == pytest.approx(11.82, abs=0.01)
    assert _line(r, "Ti") == pytest.approx(0.204, abs=0.002)        # shell bottom course, consistent units
    assert _line(r, "Tc") == pytest.approx(5.45, abs=0.01)
    assert _line(r, "Xi") == pytest.approx(6.75)
    w = 1.273 * _line(r, "Mrw") / 27.0 ** 2
    assert _line(r, "w_E") == pytest.approx(w)


def test_statuses_are_the_engines(issued):
    r = build(issued)
    eng = {c.check_id: c.status.value for c in run_checks(with_derived(issued))}
    for s in r["sections"]:
        for c in s["checks"]:
            if c["id"] in eng:
                assert c["status"] == eng[c["id"]], c["id"]
    assert r["counts"]["FAIL"] == len(r["failing"])


def test_comparison_lists_issued_values_and_reasons(issued):
    r = build(issued)
    rows = {x["key"]: x for x in r["comparison"]}
    assert rows["Xs"]["issued"] == 15.93 and not rows["Xs"]["same"] and rows["Xs"]["why"]
    assert rows["Wi"]["same"] and rows["Xi"]["same"] and rows["Fw"]["same"]
    assert rows["As_ftg"]["ours"] == pytest.approx(754.0, abs=1)   # T12 @ 150


def test_no_comparison_for_other_designs(issued):
    d = issued.model_copy(deep=True)
    d.meta.reference = ""
    assert build(d)["comparison"] == []


def test_pdf_has_header_and_page_count(issued):
    b = build_calcsheet_pdf(issued)
    rd = PdfReader(io.BytesIO(b))
    n = len(rd.pages)
    t0 = rd.pages[0].extract_text()
    assert f"Page 1 of {n}" in t0 and "112-TT-CR-019C&D" in t0
    assert "Issued calculation compared" in t0


def test_other_methods_refused(issued):
    d = issued.model_copy(deep=True)
    d.meta.method = "raft"
    with pytest.raises(ValueError):
        build(d)
