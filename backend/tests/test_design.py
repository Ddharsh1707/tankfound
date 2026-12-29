"""Full design run, explanations and suggestions."""
import json
from pathlib import Path

import pytest

from tankfound.core import clauses as C
from tankfound.design.run import DesignInput, FieldValue, run_checks, run_design
from tankfound.design.schema import FIELD_BY_KEY, FIELDS
from tankfound.design.suggest import auto_design, suggest

def _client():
    from fastapi.testclient import TestClient
    from tankfound.api.main import app
    return TestClient(app)


PRESET = json.loads((Path(__file__).parents[1] / "tankfound/design/presets/112_TT_CR_019CD.json").read_text())

# Fields the suggestion engine may change: design variables plus geometry that follows from them
ALLOWED_TO_CHANGE = {f.key for f in FIELDS if f.design_variable} | {"inner_proj", "wall_h", "soil_over_footing"}
PROTECTED = {f.key for f in FIELDS} - ALLOWED_TO_CHANGE


def preset() -> DesignInput:
    return DesignInput(**json.loads(json.dumps(PRESET)))


def by_id(result) -> dict:
    return {c["check_id"]: c for c in result["checks"]}


def test_preset_runs_every_check_with_numbers_or_reason():
    r = run_design(preset())
    for c in r["checks"]:
        assert c["status"] in ("PASS", "FAIL", "REVIEW", "NOT_CHECKED")
        if c["status"] == "NOT_CHECKED":
            assert c["missing_inputs"], c["check_id"]
        else:
            assert c["demand"] is not None and c["capacity"] is not None and c["steps"]


def test_every_fail_is_explained_with_numbers_and_cause():
    r = run_design(preset())
    fails = [c for c in r["checks"] if c["status"] == "FAIL"]
    assert fails
    for c in fails:
        e = c["explanation"]
        assert e["headline"].startswith("FAIL.") and "short by" in e["headline"]
        assert e["why"], c["check_id"]


def test_status_follows_numbers_only():
    r = run_design(preset())
    assert set(r["summary"]["counts"]) == {"PASS", "FAIL", "NOT_CHECKED"}
    for c in r["checks"]:
        if c["status"] != "NOT_CHECKED":
            assert c["status"] == ("PASS" if c["demand"] is not None and c["utilisation"] is not None
                                   and c["utilisation"] <= 1 + 1e-9 else c["status"])
            assert c["status"] in ("PASS", "FAIL")


def test_missing_input_gives_not_checked_naming_it():
    inp = preset()
    inp.values["wind_moment"] = FieldValue(value=None)
    inp.values["Vb"] = FieldValue(value=None)
    c = by_id(run_design(inp))["ANCH-WIND"]
    assert c["status"] == "NOT_CHECKED"
    assert any("wind_moment" in m for m in c["missing_inputs"]) and any("Vb" in m for m in c["missing_inputs"])


def test_wind_uses_vendor_moment_when_given_else_is875():
    inp = preset()
    c = by_id(run_design(inp))["ANCH-WIND"]
    assert "IS 875" in c["steps"][0]["note"]
    inp.values["wind_moment"] = FieldValue(value=12345)
    c = by_id(run_design(inp))["ANCH-WIND"]
    assert c["steps"][0]["value"] == 12345 and "vendor" in c["steps"][0]["note"]


def test_ringwall_checks_and_suggestions():
    ids = by_id(run_design(preset()))
    assert ids["RW-HOOP"]["status"] == "FAIL" and ids["RW-TENSION"]["status"] == "FAIL"
    items = {i["check_id"]: i for i in suggest(preset())}
    hoop = {o["variable"]: o for o in items["RW-HOOP"]["options"]}
    assert hoop["hoop_bar_count"]["to"] > 20 and hoop["hoop_bar_dia"]["to"] > 16
    wall = items["RW-TENSION"]["options"][0]
    assert wall["variable"] == "wall_t" and wall["to"] > 0.6
    # wall stays centred: inner projection reduced by half the thickening
    assert wall["changes"]["inner_proj"] == pytest.approx(0.825 - (wall["to"] - 0.6) / 2)


def test_quantities_reported():
    q = run_design(preset())["quantities"]
    items = {l["item"]: l["quantity"] for l in q["lines"]}
    assert items["RCC total"] == pytest.approx(items["RCC footing"] + items["RCC ringwall"])
    assert items["Reinforcement total"] > 0 and not q["missing"]


def test_negative_dimension_rejected_and_not_used():
    inp = preset()
    inp.values["footing_b"] = FieldValue(value=-2.25)
    r = run_design(inp)
    assert "footing_b" in r["input_errors"]
    assert by_id(r)["BRG-RW-OPERATING"]["status"] == "NOT_CHECKED"


def test_increase_factor_without_source_rejected():
    inp = preset()
    inp.values["seismic_bearing_increase"] = FieldValue(value=1.3, source="")
    r = run_design(inp)
    assert "seismic_bearing_increase" in r["input_errors"]
    assert by_id(r)["BRG-RW-SEISMIC"]["status"] == "NOT_CHECKED"


def test_shell_courses_must_match_shell_height():
    inp = preset()
    inp.shell_courses.rows = inp.shell_courses.rows[:-1]
    c = by_id(run_design(inp))["SEIS-SLIDE"]
    assert c["status"] == "NOT_CHECKED" and "sum to" in c["missing_inputs"][0]


def test_unsupported_method_runs_no_checks():
    inp = preset()
    inp.meta.method = "not_a_method"
    r = run_design(inp)
    assert r["method_supported"] is False and r["checks"][0]["status"] == "NOT_CHECKED"


def test_unanchored_tank_checks_J():
    inp = preset()
    inp.values["n_anchors"] = FieldValue(value=0)
    ids = by_id(run_design(inp))
    assert "ANCH-J" in ids and "ANCH-SEISMIC" not in ids
    assert ids["ANCH-J"]["status"] == "FAIL"


def test_groundwater_reduces_uplift_resistance():
    deep, wet = preset(), preset()
    deep.values["gwt_depth"] = FieldValue(value=20)
    wet.values["gwt_depth"] = FieldValue(value=0)
    assert by_id(run_design(deep))["UPL-GLOBAL"]["demand"] > by_id(run_design(wet))["UPL-GLOBAL"]["demand"]


def test_footing_width_change_updates_pressure():
    a, b = preset(), preset()
    b.values["footing_b"] = FieldValue(value=3.0)
    assert by_id(run_design(b))["BRG-RW-OPERATING"]["demand"] < by_id(run_design(a))["BRG-RW-OPERATING"]["demand"]


def test_density_change_updates_loads():
    a, b = preset(), preset()
    b.values["rho"] = FieldValue(value=1250)
    assert by_id(run_design(b))["BRG-RW-OPERATING"]["demand"] > by_id(run_design(a))["BRG-RW-OPERATING"]["demand"]


# ------------------------------------------------------------------ suggestions
def test_suggestions_only_touch_design_variables_and_actually_pass():
    inp = preset()
    for item in suggest(inp):
        for opt in item["options"]:
            assert set(opt["changes"]) <= ALLOWED_TO_CHANGE
            trial = inp.model_copy(deep=True)
            for k, v in opt["changes"].items():
                trial.values[k] = FieldValue(value=v)
            after = {c.check_id: c for c in run_checks(trial)}[item["check_id"]]
            assert after.numeric_pass is True, (item["check_id"], opt)


def test_suggested_values_marked_unverified_for_engineer_approval():
    out = auto_design(preset())
    for k in out["changes"]:
        assert out["input"]["values"][k]["verified"] is False
        assert "Suggested by design engine" in out["input"]["values"][k]["source"]


def test_auto_design_never_changes_protected_inputs():
    out = auto_design(preset())
    assert set(out["changes"]) <= ALLOWED_TO_CHANGE
    for k in PROTECTED:
        assert out["input"]["values"].get(k) == PRESET["values"].get(k), k


def test_ground_governed_failures_give_targets_not_fake_fixes():
    items = {i["check_id"]: i for i in suggest(preset())}
    pad = items["BRG-PAD-OPERATING"]
    assert pad["no_design_variable"] and not pad["options"]
    assert "190 kPa" in pad["targets"][0]
    assert any("Consolidation" in t or "reduction" in t for t in items["SET-CENTRE"]["targets"])


def test_auto_design_reports_remaining_failures_and_recommendation():
    out = auto_design(preset())
    ids = {f["check_id"] for f in out["remaining_failures"]}
    assert {"BRG-PAD-OPERATING", "SET-CENTRE"} <= ids
    assert any("not feasible" in r for r in out["recommendations"])


def test_flexure_suggestion_least_steel_that_passes():
    """The first option is the bar size and spacing with the least steel that passes, verified by every check."""
    import math
    from tankfound.design.run import run_checks as rc
    from tankfound.design.suggest import _set
    inp = preset()
    inp.values["spacing"].value, inp.values["bar_dia"].value = 300.0, 10.0      # make the footing steel fail
    items = {i["check_id"]: i for i in suggest(inp)}
    opts = items["FTG-FLEX"]["options"]
    first = opts[0]
    assert not first["new_failures"]
    after = {c.check_id: c for c in rc(_set(inp, first["changes"]))}
    assert after["FTG-FLEX"].status.value == "PASS"
    area = lambda ch: 1000 / ch["spacing"] * math.pi * ch["bar_dia"] ** 2 / 4
    for o in opts[1:]:
        ch = {"bar_dia": o["changes"].get("bar_dia", inp.values["bar_dia"].value),
              "spacing": o["changes"].get("spacing", inp.values["spacing"].value)}
        f = {"bar_dia": first["changes"].get("bar_dia", inp.values["bar_dia"].value),
             "spacing": first["changes"].get("spacing", inp.values["spacing"].value)}
        if "footing_D" not in o["changes"]:
            assert area(ch) >= area(f) - 1e-6


# ------------------------------------------------------------------ verification gate
def test_verification_flags_do_not_change_status():
    inp = preset()
    before = {c.check_id: c.status for c in run_checks(inp)}
    for fv in inp.values.values():
        fv.verified = True
    after = {c.check_id: c.status for c in run_checks(inp)}
    assert before == after


# ------------------------------------------------------------------ API


def test_api_schema_and_presets():
    s = _client().get("/design/schema").json()
    assert {g["key"] for g in s["groups"]} >= {"tank", "geotech", "foundation"}
    assert any(m["key"] == "ringwall_strip" and m["supported"] for m in s["methods"])
    assert _client().get("/design/presets").json()[0]["meta"]["tank_id"] == "112-TT-CR-019C&D"


def test_api_run_suggest_auto():
    body = PRESET | {"meta": PRESET["meta"] | {"method_notes": "Prefer ringwall; ground improvement acceptable"}}
    r = _client().post("/design/run", json=body).json()
    assert r["meta"]["method_notes"].startswith("Prefer")
    assert _client().post("/design/suggest", json=body).status_code == 200
    assert "remaining_failures" in _client().post("/design/auto", json=body).json()


# ------------------------------------------------------------------ engineer's search limits
def test_search_respects_engineer_max():
    inp = preset()
    inp.meta.limits = {"footing_b": {"allowed": True, "max": 3.5}}
    for item in suggest(inp):
        for o in item["options"]:
            if o["variable"] == "footing_b":
                assert o["to"] <= 3.5 + 1e-9
    out = auto_design(inp)
    assert (out["input"]["values"]["footing_b"]["value"] or 0) <= 3.5 + 1e-9


def test_locked_variable_never_changed():
    inp = preset()
    inp.meta.limits = {"n_anchors": {"allowed": False}}
    items = {i["check_id"]: i for i in suggest(inp)}
    assert not items["ANCH-SEISMIC"]["options"]
    assert "Locked by you" in items["ANCH-SEISMIC"]["message"]
    assert "n_anchors" not in auto_design(inp)["changes"]


def test_soil_over_footing_follows_geometry():
    """Soil over the outer projection is FGL down to the footing top, whatever value was stored."""
    import json
    from pathlib import Path
    from tankfound.design.run import Acc, DesignInput, ringwall
    d = json.loads((Path(__file__).resolve().parents[1] / "tankfound/design/presets/112_TT_CR_019CD_workbook_rev00_improved.json").read_text())
    d["values"]["footing_D"]["value"] = 0.5
    d["values"]["soil_over_footing"]["value"] = 0.4      # stale value from a 0.6 m footing
    rw = ringwall(Acc(DesignInput.model_validate(d), {}))
    assert rw["hs"] == pytest.approx(d["values"]["Df"]["value"] - 0.5)


def test_ring_action_uniform_pressure_and_ring_bending():
    """Closed ringwall: soil pressure P/b; the eccentric couple m = P e is carried as ring bending M = m R."""
    import json
    from pathlib import Path
    from tankfound.design.run import Acc, DesignInput, ringwall, strip_eccentric_moment, strip_pressure
    d = json.loads((Path(__file__).resolve().parents[1] / "tankfound/design/presets/112_TT_CR_019CD_workbook_rev00_improved.json").read_text())
    inp = DesignInput.model_validate(d)
    a = Acc(inp, {})
    q, qmin, P, _ = strip_pressure(a, "operating")
    rw = ringwall(a)
    assert q == pytest.approx(P / rw["b"]) and qmin == q
    P2, e, m, _ = strip_eccentric_moment(a, "operating")
    assert P2 == pytest.approx(P) and m == pytest.approx(P * e)
    ring = {c.check_id: c for c in run_checks(inp)}["RW-RING"]
    M = next(s for s in ring.steps if s.symbol == "M").value
    R = d["values"]["D"]["value"] / 2 + (rw["b"] / 2 - rw["xw"])
    P3, e3, m3, _ = strip_eccentric_moment(a, ring.load_case.lower())
    assert M == pytest.approx(abs(m3) * R)
    d["values"]["rw_pressure"] = {"value": "eccentric (free strip)", "source": "test"}
    q2, _, _, _ = strip_pressure(Acc(DesignInput.model_validate(d), {}), "operating")
    assert q2 > q       # free strip puts the load on the inner edge
