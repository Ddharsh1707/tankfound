"""Quick start: city -> code values, defaults carry their source, safe option is found."""
import pytest

from tankfound.design.quickstart import CITIES, build, k2_at, quickstart, seismic, shell_courses


def test_city_tables():
    pick = lambda k: (CITIES[k]["zone"], CITIES[k]["vb"])
    assert pick("Mumbai") == ("III", 44)                         # IS 1893-1:2016 list; IS 875-3 Annex A (Amd 2)
    assert pick("Delhi") == ("IV", 50) and pick("Bhuj") == ("V", 50) and pick("Bengaluru") == ("II", 33)
    assert pick("Vadodara") == ("III", 39) and pick("Bhopal") == ("II", 47)
    assert all(v.get("state") for v in CITIES.values())


def test_seismic_design_level_and_project_workbook():
    # API 650 E.4.3: Sp is the design-level peak ground acceleration; IS 1893-1:2016 6.4.2: design = Z/2
    s = seismic(0.16, "D", 1.5, 27, 18, anchored=False)
    assert s["Sp"] == pytest.approx(0.08) and s["Fa"] == pytest.approx(1.6)
    assert s["Ai"] == pytest.approx(2.5 * 1.6 * 0.08 * 1.5 / 3.5, abs=1e-4)
    # workbook CAL-003 rev 00 took the MCE value Z = 0.16 itself as Sp (Ai 0.2537): reproduced with Sp = 0.16
    w = seismic(0.32, "D", 1.5, 27, 18, anchored=False)
    assert w["Fa"] == pytest.approx(1.48) and w["Fv"] == pytest.approx(2.0)
    assert w["Ai"] == pytest.approx(0.2537, abs=1e-4)


def test_k2_and_shell():
    assert k2_at(2, 10) == pytest.approx(1.00) and k2_at(2, 20) == pytest.approx(1.07)
    assert k2_at(3, 25) == pytest.approx((1.01 + 1.06) / 2)
    t = [r["thickness_mm"] for r in shell_courses(27, 20, 18, 1.0, "IS 2062 E250")]
    assert t[0] > t[-1] and min(t) >= 6.0                       # API 650 5.6.1.1: 15 <= D < 36 m -> 6 mm


def test_every_default_has_a_source_and_no_value_is_missing():
    inp, table, notes = build({"city": "Mumbai", "D": 15, "H": 12, "product": "Diesel / HSD",
                               "soil": "Medium sand", "gwt": "Deep (more than 5 m down)"})
    assert all(v.source.startswith("Quick start: ") for v in inp.values.values())
    assert all(row["basis"] for row in table)
    vals = {k: v.value for k, v in inp.values.items()}
    assert vals["Vb"] == 44 and vals["sbc_net"] == 245 and vals["sbc_basis"].startswith("presumptive")
    assert vals["seismic_bearing_increase"] == 1.25                # IS 1893-1:2016 Table 1, medium soil
    assert any("presumptive" in n for n in notes)


def test_unlisted_city_needs_zone_and_wind():
    with pytest.raises(ValueError):
        build({"city": "", "D": 15, "H": 12, "soil": "Medium sand"})
    inp, _, _ = build({"city": "", "zone": "IV", "vb": "47", "D": 15, "H": 12, "soil": "Medium sand"})
    assert inp.values["Vb"].value == 47.0


def test_report_values_win_over_presumptive():
    inp, _, _ = build({"city": "Pune", "D": 15, "H": 12, "report": "Yes", "sbc": "300", "es": "40000",
                       "site": "Stiff soil (N 15-50)"})
    assert inp.values["sbc_net"].value == 300 and inp.values["Es"].value == 40000


def test_quickstart_finds_a_foundation():
    r = quickstart({"city": "Mumbai", "D": 15, "H": 12, "product": "Diesel / HSD",
                    "soil": "Dense coarse sand (compact, dry)", "gwt": "Deep (more than 5 m down)"})
    assert r["ok"]
    best = r["advice"]["options"][0]
    assert best["status"] in ("safe", "tank", "improve")
    if best["status"] == "improve":                     # dense sand: bearing is enough, only settlement needs work
        assert best["improvement"]["sbc_net"] == 440.0
    assert r["chosen_input"]["meta"]["method"] in ("ringwall", "ringwall_strip")


def test_old_names_and_unlisted_towns():
    inp, _, _ = build({"city": "Bangalore", "D": 12, "H": 10, "soil": "Medium sand"})
    assert inp.values["Vb"].value == 33.0                         # alias of Bengaluru
    with pytest.raises(ValueError):                              # Ambala: IS 1893 lists it, IS 875 Annex A does not
        build({"city": "Ambala", "D": 12, "H": 10, "soil": "Medium sand"})
    inp, _, _ = build({"city": "Ambala", "vb": "47", "D": 12, "H": 10, "soil": "Medium sand"})
    assert inp.values["Vb"].value == 47.0


def test_ringwall_kept_with_ground_improvement_on_workbook_ground():
    import json
    from pathlib import Path
    from tankfound.design.advisor import advise
    from tankfound.design.run import DesignInput
    p = Path(__file__).parents[1] / "tankfound/design/presets/112_TT_CR_019CD_workbook_rev00_filled.json"
    a = advise(DesignInput.model_validate(json.loads(p.read_text())), None, "concrete")
    rw = next(o for o in a["options"] if o["method"] == "ringwall_strip")
    assert rw["status"] == "improve" and rw["improvement"]["sbc_net"] > 150
    assert rw["input"]["meta"]["method"] == "ringwall_strip"
    assert a["recommendation"].startswith("Keep the")


def test_ground_improvement_targets_cover_settlement():
    import json
    from pathlib import Path
    from tankfound.design.run import DesignInput, run_checks
    p = Path(__file__).parents[1] / "tankfound/design/presets/112_TT_CR_019CD_workbook_rev00_improved.json"
    inp = DesignInput.model_validate(json.loads(p.read_text()))
    assert inp.meta.method == "ringwall_strip" and inp.values["sbc_basis"].value == "improved"
    res = {c.check_id: c.status.value for c in run_checks(inp)}
    assert all(res[k] == "PASS" for k in res if k.startswith(("SET-", "BRG-RW", "BRG-PAD", "FTG-", "RW-")))
    assert "settlement improvement factor" in inp.soil_layers.source


def test_anchor_shear_takes_over_when_friction_is_short():
    import json
    from pathlib import Path
    from tankfound.design.run import DesignInput, run_checks
    p = Path(__file__).parents[1] / "tankfound/design/presets/112_TT_CR_019CD_workbook_rev00_improved.json"
    res = {c.check_id: c for c in run_checks(DesignInput.model_validate(json.loads(p.read_text())))}
    ws = res["WIND-SLIDE"]
    assert "anchors in shear" in ws.name and ws.unit == "kN"            # friction FS 1.25 < 1.5: anchors carry it
    assert res["ANCH-SHEAR"].status.value == "PASS" and res["ANCH-INT"].status.value == "PASS"
    names = [s.name for s in res["ANCH-SHEAR"].steps]
    assert "Breakout strength in shear" in names and "Pryout strength" in names and "Steel strength in shear" in names


def test_aci_shear_formulas():
    import math
    from tankfound.modules.anchors_aci import shear_capacity
    c = shear_capacity(48, 1473.15, 250, 410, 800, 250, 1300, 2000, 30, True, 300e3)
    assert c.steel == pytest.approx(0.65 * 0.6 * 1473.15 * 410)
    vb = min(0.6 * (384 / 48) ** 0.2 * math.sqrt(48) * math.sqrt(24) * 250 ** 1.5, 3.7 * math.sqrt(24) * 250 ** 1.5)
    assert c.breakout == pytest.approx(0.70 * (750 * 375) / (4.5 * 250 ** 2) * vb)
    assert c.pryout == pytest.approx(0.70 * 2 * 300e3)


def test_screening_flags_liquefaction_and_clay():
    inp, _, _ = build({"city": "Kolkata", "D": 15, "H": 12, "soil": "Fine / silty or loose sand"})
    from tankfound.design.run import screening, run_checks
    sc = {x["id"]: x for x in screening(inp)}
    assert sc["SITE-LIQ"]["needed"]                                   # zone III, sand, water at ground level
    assert any(c.check_id == "SITE-LIQ" and c.status.value == "NOT_CHECKED" for c in run_checks(inp))
    inp, _, _ = build({"city": "Bengaluru", "D": 15, "H": 12, "soil": "Medium clay (indented by thumbnail)"})
    sc = {x["id"]: x for x in screening(inp)}
    assert not sc["SITE-LIQ"]["needed"] and sc["SITE-CONSOL"]["needed"]
