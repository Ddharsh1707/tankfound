"""Safe-option advisor: questions, comparison of every method, fixes with values."""
import json
from pathlib import Path

from tankfound.design.advisor import advise, questions
from tankfound.design.run import DesignInput, FieldValue
from tankfound.design.schema import FIELD_BY_KEY

PRESETS = Path(__file__).parents[1] / "tankfound/design/presets"


def load(name: str, **extra) -> DesignInput:
    i = DesignInput.model_validate(json.loads((PRESETS / f"{name}.json").read_text()))
    for k, v in extra.items():
        i.values[k] = FieldValue(value=v, source="test")
    return i


def test_questions_use_real_fields():
    for g in questions():
        for it in g["items"]:
            assert it["key"] == "top_above_fgl" or it["key"] in FIELD_BY_KEY


def test_missing_core_answers_stop_the_comparison():
    i = load("112_TT_CR_019CD_completed")
    i.values["sbc_net"] = FieldValue(value=None)
    r = advise(i)
    assert r["ready"] is False and "sbc_net" in r["missing"]


def test_rev_b_recommends_the_ringwall_and_skips_piles_without_pile_data():
    i = load("112_TT_CR_019CD_completed", nu_c=0.2)
    r = advise(i)
    first = r["options"][0]
    assert first["status"] == "safe" and first["method"] == "ringwall_strip"
    assert r["recommendation"].startswith("RCC ringwall with strip footing")
    piled = {o["method"]: o for o in r["options"]}
    assert piled["piled_raft"]["status"] == "inputs" and "pile_comp" in piled["piled_raft"]["missing"]
    # the soil, loads and criteria of every proposed design are the engineer's own
    for o in r["options"]:
        if o.get("input"):
            for k in ("sbc_net", "Es", "operating_t", "limit_diff", "Ai"):
                assert o["input"]["values"][k]["value"] == i.values[k].value


def test_weak_ground_reports_ground_and_lists_fixes_with_values():
    i = load("112_TT_CR_019CD_workbook_rev00", anchor_allow=220, anchor_embedment=1.5, anchor_abrg=15000,
             concrete_condition="cracked", lf_anchor=1.0, nu_c=0.2)
    r = advise(i)
    assert not any(o["status"] == "safe" for o in r["options"])
    strip = next(o for o in r["options"] if o["method"] == "ringwall_strip")
    assert strip["status"] == "improve"                                         # same foundation, improved ground
    assert strip["improvement"]["sbc_net"] >= 190
    assert any("net SBC of at least" in c for c in strip["conditions"])         # ground target stated
    assert not [f for f in strip["fixes"] if f["check_id"].startswith(("BRG-", "FTG-", "RW-"))]  # sized structure passes
