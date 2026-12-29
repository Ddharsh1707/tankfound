"""Values used: user changes flow through the calculation; every value carries its standard."""
from tankfound.design.quickstart import EXAMPLES, build, questions, rebuild
from tankfound.design.standards import CHOICES, SIGMA_CT, classify, root_area, tensile_area

EX = dict(next(iter(EXAMPLES.values())))


def test_overrides_recalculate_dependents():
    inp, table, _ = build({**EX, "_overrides": {"fck": 40, "anchor_fy": 640, "anchor_dia": 42, "D": 30, "mu": 0.5}})
    v = inp.values
    assert v["fck"].value == 40 and "changed by you" in v["fck"].source
    assert v["sigma_ct_allow"].value == SIGMA_CT[40.0]
    # API 650 5.12.2 / Table 5.21: 0.8 Fy on the root area, bolt Fy limited to 380 MPa
    assert abs(v["anchor_allow"].value - round(0.8 * 380 * root_area(42) / 1000, 1)) < 1e-9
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


def test_safety_reserve_sizes_every_check_below_the_cap():
    import json
    from pathlib import Path
    from tankfound.design.optimise import RESERVE_CAP, RESERVE_PREFIXES, optimise
    from tankfound.design.run import DesignInput, run_checks
    d = json.loads((Path(__file__).resolve().parents[1] / "tankfound/design/presets/112_TT_CR_019CD_workbook_rev00_improved.json").read_text())
    d["values"]["sbc_net"]["value"] = 400.0       # ground strong enough for a 15 % reserve on bearing
    inp = DesignInput.model_validate(d)
    base = optimise(inp, "concrete")
    tok = RESERVE_CAP.set(0.85)
    try:
        r = optimise(inp, "concrete")
    finally:
        RESERVE_CAP.reset(tok)
    assert r["feasible"] and base["feasible"]
    checks = run_checks(DesignInput.model_validate(r["input"]))
    for c in checks:
        if c.check_id.startswith(RESERVE_PREFIXES) and c.utilisation is not None and not c.check_id.startswith("SET-"):
            assert c.utilisation <= 0.85 + 1e-9, (c.check_id, c.utilisation)
    assert r["best_value"] >= base["best_value"] - 1e-9          # a reserve never costs less concrete
    assert RESERVE_CAP.get() is None


def test_coastal_wind_anchor_shear_thickens_wall_not_bolts():
    """Empty tank, coastal wind: concrete breakout toward the outer face governs anchor shear. The sizing thickens
    the ringwall (more edge distance) instead of adding bolts, and every check passes."""
    from tankfound.design.quickstart import quickstart
    from tankfound.design.run import DesignInput, run_checks
    ans = {"city": "Visakhapatnam", "coast": "Yes", "D": 18, "H": 14, "HL": 13, "product": "Diesel / HSD", "roof": "cone",
           "report": "Yes", "sbc": 250, "es": 60000, "soil": "Dense coarse sand (compact, dry)", "improve": "No",
           "gwt": "Deep (more than 5 m down)"}
    r = quickstart(ans, "cost")
    o = next(o for o in r["advice"]["options"] if o["method"] == "ringwall_strip")
    assert o["status"] == "safe"
    v = o["input"]["values"]
    assert v["n_anchors"]["value"] <= 60 and v["wall_t"]["value"] > 0.5
    assert not [c for c in run_checks(DesignInput.model_validate(o["input"])) if c.status.value == "FAIL"]
