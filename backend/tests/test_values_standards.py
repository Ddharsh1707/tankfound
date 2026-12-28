"""Values used: user changes flow through the calculation; every value carries its standard."""
from tankfound.design.quickstart import EXAMPLES, build, questions, rebuild
from tankfound.design.standards import CHOICES, SIGMA_CT, classify, tensile_area

EX = dict(next(iter(EXAMPLES.values())))


def test_overrides_recalculate_dependents():
    inp, table, _ = build({**EX, "_overrides": {"fck": 40, "anchor_fy": 640, "anchor_dia": 42, "D": 30, "mu": 0.5}})
    v = inp.values
    assert v["fck"].value == 40 and "changed by you" in v["fck"].source
    assert v["sigma_ct_allow"].value == SIGMA_CT[40.0]
    assert abs(v["anchor_allow"].value - round(0.8 * 640 * tensile_area(42) / 1000, 1)) < 1e-9
    assert v["D"].value == 30 and v["bolt_circle"].value == 30.3 and v["limit_diff"].value == 30.0
    assert v["mu"].value == 0.5


def test_bad_anchor_size_is_refused():
    r = rebuild(EX, {"anchor_dia": 50})
    assert not r["ok"] and "standard metric size" in r["message"]


def test_every_value_has_a_standard_tag():
    _, table, _ = build(EX)
    kinds = {r["standard"]["kind"] for r in table}
    assert kinds <= {"user", "indian", "international", "project", "assumption"}
    by = {r["key"]: r["standard"] for r in table}
    assert by["fck"]["kind"] == "indian" and by["fy"]["kind"] == "indian" and by["E_steel"]["kind"] == "indian"
    assert by["Ai"]["kind"] == "international" and "IS 1893 (Part 2)" in by["Ai"]["note"]
    assert by["concrete_condition"]["code"] == "ACI 318"
    assert by["D"]["kind"] == "user"
    assert classify("x", "typical")["kind"] == "assumption"


def test_choices_are_offered():
    q = questions()
    assert q["standard_choices"] == CHOICES
    _, table, _ = build(EX)
    by = {r["key"]: r for r in table}
    assert by["anchor_fy"]["choice"] == "anchor" and by["fck"]["choice"] == "fck"
    assert any(c["values"] == {"anchor_fy": 640.0, "anchor_fu": 800.0} for c in CHOICES["anchor"])
