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
    ao, ai = 13.8, 13.2                                            # CAL-003 A.4: R = M / (pi beta^2 a^2)
    al = ai / ao
    beta = 2 / 3 * (1 - al ** 3) / (1 - al ** 2)
    assert _line(r, "w_E") == pytest.approx(_line(r, "Mrw") / (3.141592653589793 * beta ** 2 * ao ** 2))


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


def test_calculator_lines_are_computed(issued):
    r = build(issued)
    a = {x["item"]: x for x in r["arith"]}
    assert a["Footing steel T12 @ 150"]["value"] == pytest.approx(754.0)
    assert a["Footing cantilever moment"]["value"] == pytest.approx(47.889, abs=1e-3)
    assert a["Shell weight, all 14 courses"]["value"] == pytest.approx(1569.84, abs=0.01)
    assert a["Ringwall concrete tension"]["value"] == pytest.approx(3.409, abs=1e-3)
    assert a["Footing shear"]["value"] is None and a["Footing shear"]["result"]


def test_every_failure_has_one_cause(issued):
    r = build(issued)
    ids = [i for w in r["why"] for i in w["ids"]]
    assert len(ids) == len(set(ids)) == r["counts"]["FAIL"]
    kinds = {w["title"]: w["kind"] for w in r["why"]}
    assert kinds == {}
    d = issued.model_copy(deep=True)
    d.values.pop("settle_load")                                   # vendor operating weight for the settlement
    assert {w["title"]: w["kind"] for w in build(d)["why"]} == {"Settlement": "input"}


def test_only_the_checks_of_the_issued_calculation(issued):
    """CAL-003 checks only: no anchor concrete, ring bending, IS 3370 tension or site screening."""
    ids = {c.check_id for c in run_checks(with_derived(issued))}
    assert not any(i.startswith(("ANCH-", "SITE-", "OVT-")) for i in ids)
    assert "RW-RING" not in ids and "UPL-GLOBAL" not in ids
    for i in ("SEIS-SLIDE", "SEIS-SLIDE-EMPTY", "WIND-OT", "WIND-SLIDE", "BRG-RW-DL", "BRG-RW-EL", "BRG-RW-WL",
              "FTG-FLEX", "FTG-SHEAR", "RW-HOOP", "RW-HOOP-MIN", "RW-HOOP-456", "RW-TENSION", "UPL-CBR",
              "BRG-PAD-HYDROTEST", "BRG-RW-TOTAL", "SET-EDGE", "BRG-SBC-SUPPORT", "SET-IMM-EDGE"):
        assert i in ids, i


def test_issued_method_with_corrected_arithmetic(issued):
    c = {x.check_id: x for x in run_checks(with_derived(issued))}
    assert c["FTG-FLEX"].capacity == pytest.approx(754.0, abs=1)            # T12 @ 150
    assert c["RW-TENSION"].capacity == pytest.approx(0.7 * 35 ** 0.5)       # 0.7 sqrt(fck), as in A.7.4
    assert c["BRG-RW-EL"].capacity == pytest.approx(150 * 1.25)             # IS 1893 Table 1 increase
    assert c["BRG-PAD-HYDROTEST"].capacity == pytest.approx(288.75)        # (150 + 18 x 4.5) x 1.25, A.9
    assert c["BRG-SBC-SUPPORT"].status.value == "PASS"
    assert {k for k, v in c.items() if v.status.value == "FAIL"} == set()   # settlement load 90,420 kN from A.9.1
    assert c["SET-EDGE"].demand == pytest.approx(35.23, abs=0.05)


def test_trying_the_option_removes_only_that_failure(issued):
    issued = issued.model_copy(deep=True)
    issued.values.pop("settle_load")
    r0 = build(issued)
    r = explain(issued, "Settlement", "soil report gives Cc 0.09, e0 0.70")
    assert r["accepted"]
    r1 = build(DesignInput.model_validate(r["input"]))
    assert r1["counts"]["FAIL"] == r0["counts"]["FAIL"] - 1
    assert all("SET-EDGE" not in w["ids"] for w in r1["why"])


def test_strip_soil_split_at_ground_level(issued):
    """Below ground the soil sits on both projections to the same height and balances; the pad fill above ground
    is part of the tank pad (A.9), not of the strip check."""
    c = {x.check_id: x for x in run_checks(with_derived(issued))}["BRG-RW-EL"]
    names = [s.name for s in c.steps]
    assert any("soil (inner), below ground" in n for n in names) and any("soil (outer), below ground" in n for n in names)
    assert any("Tank pad fill" in n and "not in this check" in n for n in names)
    assert c.status.value == "PASS"


# ------------------------------------------------------------------ engineer's explanations
from tankfound.design.explanation import apply as explain


def test_approval_alone_is_not_accepted_and_says_what_happens(issued):
    r = explain(issued, "Settlement", "All calculations are verified and approved by our engineers")
    assert not r["accepted"] and r["input"] is None
    assert "approval" in r["reply"] and "tilts" in r["consequence"] and r["forms"]


def test_value_with_basis_is_accepted_recorded_and_rechecked(issued):
    issued = issued.model_copy(deep=True)
    issued.values.pop("settle_load")
    r = explain(issued, "Settlement", "Soil report gives Cc 0.06, e0 0.70 for the layer")
    assert r["accepted"] and {c["key"]: c["to"] for c in r["changes"]} == {"cc_layer": 0.06, "e0_layer": 0.7}
    d = DesignInput.model_validate(r["input"])
    assert "Engineer's explanation" in d.values["cc_layer"].source
    assert d.meta.explanations[-1]["cause"] == "Settlement"
    assert all(x["status"] == "PASS" for x in r["after"])
    r = explain(issued, "Settlement", "Soil report gives Es = 60 MPa")
    assert r["accepted"] and r["changes"][0]["key"] == "Es" and r["changes"][0]["to"] == 60000.0


def test_accepted_but_not_enough_still_fails_with_consequence(issued):
    issued = issued.model_copy(deep=True)
    issued.values.pop("settle_load")
    r = explain(issued, "Settlement", "soil report gives Es = 25 MPa")
    assert r["accepted"] and any(x["status"] == "FAIL" for x in r["after"])
    assert "still fails" in r["reply"] and r["consequence"]


def test_units_and_ranges(issued):
    r = explain(issued, "Tank pad bearing", "plate load test after improvement gave 20 t/m2")
    assert r["changes"][0]["to"] == pytest.approx(196.2)
    r = explain(issued, "Settlement", "Es = 5000 MPa")
    assert not r["accepted"] and r["notes"]


def test_explanation_printed_in_pdf(issued):
    d = DesignInput.model_validate(explain(issued, "Global uplift", "design water table 3 m below FGL")["input"])
    t = "".join(p.extract_text() for p in PdfReader(io.BytesIO(build_calcsheet_pdf(d))).pages[:3])
    assert "Engineer's explanations used in this design" in t and "design water table 3 m" in t


def test_heights_above_and_below_ground(issued):
    from tankfound.design.run import FieldValue
    d = with_derived(issued)
    assert d.values["wall_h_above"].value == pytest.approx(1.7) and d.values["wall_h_below"].value == pytest.approx(0.5)
    e = issued.model_copy(deep=True)
    e.values["wall_h_above"] = FieldValue(value=1.5, source="user")
    e.values["wall_h_below"] = FieldValue(value=0.7, source="user")
    d = with_derived(e)
    assert d.values["wall_h"].value == pytest.approx(2.2) and d.values["Df"].value == pytest.approx(1.2)
    pad = {c.check_id: c for c in run_checks(e)}["BRG-PAD-OPERATING"]
    assert "18.0 x 1.50 + 18.0 x 0.70" in pad.steps[2].substitution
