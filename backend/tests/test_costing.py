"""Lowest-cost search: rates, partial pricing, improvement volume, ranking and explanations."""
import io
import json
from pathlib import Path

from pypdf import PdfReader

from tankfound.design.costing import price, suggested
from tankfound.design.optimise import cost, improved_volume
from tankfound.design.quickstart import EXAMPLES, build, questions
from tankfound.design.run import DesignInput
from tankfound.report.pdf import build_report

P = Path(__file__).resolve().parents[1] / "tankfound/design/presets"
RATES = {"rate_rcc": 9655.70, "rate_steel": 107850.0, "rate_pcc": 6812.0, "rate_excavation": 260.30,
         "rate_backfill": 196.0}


def _improved(extra=None):
    d = json.loads((P / "112_TT_CR_019CD_workbook_rev00_improved.json").read_text())
    for k, v in {**RATES, **(extra or {})}.items():
        d["values"][k] = {"value": v, "verified": False, "source": "test"}
    return DesignInput.model_validate(d)


def test_suggested_rates_have_sources_or_none():
    s = suggested(30.0)
    assert s["rate_rcc"]["value"] == 9655.70 and "5.33.1.2" in s["rate_rcc"]["source"]
    assert s["rate_steel"]["value"] == 107850.0 and "5.22.6" in s["rate_steel"]["source"]
    for k in ("rate_anchor", "rate_pile", "rate_improve"):
        assert s[k]["value"] is None and s[k]["note"]
    assert suggested(40.0)["rate_rcc"]["value"] is None          # no stored rate: nothing invented


def test_cost_is_sum_of_quantity_times_rate():
    inp = _improved({"rate_improve": 1500.0, "rate_anchor": 20000.0})
    total, info = cost(inp, "cost")
    q, b = info["quantities"], info["breakdown"]
    assert abs(b["RCC total"] - q["RCC total"] * 9655.70) < 1e-6
    assert abs(b["Ground improvement"] - q["Ground improvement"] * 1500.0) < 1e-6
    assert abs(b["Anchor bolts"] - inp.values["n_anchors"].value * 20000.0) < 1e-6
    assert abs(total - sum(b.values())) < 1e-6 and info["unpriced"] == []


def test_missing_rates_are_reported_not_invented():
    total, info = cost(_improved(), "cost")
    assert set(info["unpriced"]) == {"Ground improvement", "Anchor bolts"}
    assert "Ground improvement" not in info["breakdown"]
    assert improved_volume(_improved()) > 0


def test_price_and_report_cost_table():
    pr = price(_improved())
    assert pr["total"] > 0 and pr["concrete"] > 0
    text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(build_report(_improved()))).pages)
    assert "Cost estimate" in text and "Not priced" in text


def test_quickstart_puts_suggested_rates_and_user_rates():
    ex = dict(next(iter(EXAMPLES.values())))
    inp, table, _ = build(ex)
    assert inp.values["rate_rcc"].value == 9655.70 and "suggested" in inp.values["rate_rcc"].source
    assert "rate_anchor" not in inp.values
    inp, _, _ = build({**ex, "rate_rcc": "12000", "rate_anchor": "18000"})
    assert inp.values["rate_rcc"].value == 12000 and "your rate" in inp.values["rate_rcc"].source
    assert inp.values["rate_anchor"].value == 18000
    items = {i["key"]: i for i in questions()["items"]}
    assert items["objective"]["default"].startswith("Lowest") and items["rate_rcc"]["group"] == "rates"


def test_improvement_guide_exact_numbers():
    from tankfound.design.improvement import guide
    d = json.loads((P / "112_TT_CR_019CD_workbook_rev00_improved.json").read_text())
    g = guide(DesignInput.model_validate(d), {"sbc_net": 290, "sbc_now": 160, "settlement_factor": 7,
                                              "settlement_centre": 150, "settlement_edge": 40, "settlement_diff": 27})
    rows = {r["item"]: r for r in g["compare"]}
    assert rows["Net safe bearing capacity of the ground"]["short"] == 130
    sc = rows["Settlement at the tank centre"]
    assert sc["now"] > sc["needed"] >= sc["after"] and not sc["ok_now"]
    z = g["zone"]
    assert abs(z["volume"] - 3.141592653589793 * z["radius"] ** 2 * z["thickness"]) < 1
    assert z["thickness"] == 3.5 and z["beyond_edge"] == 1.0
    es = next(r for r in g["soil"] if r["item"] == "Soil modulus Es")
    assert abs(es["needed"] / es["now"] - 7) < 1e-6
    assert all(m.get("quantities") for m in g["methods"])
    assert "31.10 m diameter" in next(s["text"] for s in g["steps"] if s["title"] == "Treat the whole footprint")


def test_report_has_ground_improvement_section_and_model_measurements():
    from tankfound.design.geometry import geometry
    d = json.loads((P / "112_TT_CR_019CD_workbook_rev00_improved.json").read_text())
    d["meta"]["improvement"] = {"sbc_net": 290, "sbc_now": 160, "settlement_factor": 7, "settlement_centre": 150,
                                "settlement_edge": 40, "settlement_diff": 27}
    inp = DesignInput.model_validate(d)
    text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(build_report(inp))).pages)
    assert "26. Ground improvement" in text and "D6. Zone to treat" in text and "2,659 m3" in text
    g = geometry(inp)
    labels = [x["label"] for x in g["dims"]]
    for want in ("Inner projection", "Bolt circle dia", "Embedment 500 mm", "Treated depth 3.50 m", "Clear bottom cover"):
        assert any(l.startswith(want) for l in labels), want
    assert {x["group"] for x in g["dims"]} >= {"tank", "foundation", "anchors", "rebar", "ground"}
    names = " ".join(m["name"] for m in g["level_marks"])
    assert "Top of ringwall" in names and "Bottom of treated zone" in names
    assert any(n["text"].startswith("Course 1:") for n in g["notes"])
