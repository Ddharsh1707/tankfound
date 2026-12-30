"""Company standard: 32 anchor bolts. The app never changes the count; it may size the bolt instead.

The ringwall with footing is checked as the issued calculation does (bolts are the vendor's and are not designed),
so the bolt sizing is tested on the raft, which still checks the bolts."""
import json

import pytest

from tankfound.design import quickstart as q
from tankfound.design.optimise import size_reinforcement
from tankfound.design.run import DesignInput, FieldValue, run_checks, with_derived
from tankfound.design.standards import STANDARD_ANCHORS
from tankfound.design.suggest import allowed, suggest


def _qs(**ch):
    base = [v for k, v in q.EXAMPLES.items() if "workbook" in k][0]
    a = {k: v for k, v in base.items() if k != "_given"}
    for k in ("empty_t", "operating_t", "hydrotest_t"):
        a.pop(k, None)
    a.update(ch)
    r = q.quickstart(a, "cost")
    o = next((o for o in r["advice"]["options"] if o["method"] == "raft" and o.get("input")), None)
    if o is not None:
        return DesignInput.model_validate(o["input"])
    d = DesignInput.model_validate(r["chosen_input"] or r["input"])
    d.meta.method = "ringwall"
    return d


def test_quick_start_uses_32_locked():
    d = _qs()
    assert STANDARD_ANCHORS == 32
    assert d.values["n_anchors"].value == 32.0 and not allowed(d, "n_anchors")


def test_count_locked_by_default_even_without_limits():
    d = _qs()
    d.meta.limits = {}
    assert not allowed(d, "n_anchors")


def test_more_tension_sizes_the_bolt_not_the_count():
    d = _qs(zone="IV")
    assert d.values["n_anchors"].value == 32.0
    assert d.values["anchor_dia"].value > 48.0
    assert all(c.status.value != "FAIL" for c in run_checks(with_derived(d)) if c.check_id.startswith("ANCH-"))


def test_fixes_never_change_the_count():
    d = _qs(zone="V")
    for it in suggest(d):
        for o in it["options"]:
            assert "n_anchors" not in o["changes"]


def test_when_no_size_is_enough_it_says_so():
    d = _qs(zone="V")
    _, notes = size_reinforcement(d)
    assert any("higher bolt grade" in n for n in notes)


def test_api_spacing_check():
    d = _qs()
    d.values["bolt_circle"] = FieldValue(value=40.3, source="test")
    c = [x for x in run_checks(with_derived(d)) if x.check_id == "ANCH-SPACE"][0]
    assert c.status.value == "FAIL" and c.demand == pytest.approx(3.956, abs=1e-3)
    assert "43 anchors" in c.corrective_actions[0]
