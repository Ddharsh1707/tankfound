"""The same principles in every foundation method, each with its own calculation."""
import json
from pathlib import Path

import pytest

from tankfound.design.run import DesignInput, FieldValue, run_checks, with_derived
from tankfound.modules import ringwall as rwm

P = Path(__file__).parents[1] / "tankfound/design/presets"


def load(name):
    return DesignInput.model_validate(json.loads((P / f"{name}.json").read_text()))


def by_id(inp):
    return {c.check_id: c for c in run_checks(inp)}


def test_hoop_soil_balanced_below_ground():
    full = rwm.hoop_tension(0.5, 90.0, 18.0, 2.2, 27.0)[0].value
    bal = rwm.hoop_tension(0.5, 90.0, 18.0, 2.2, 27.0, 0.5)[0].value
    assert full - bal == pytest.approx(0.5 * 18.0 * 0.5 ** 2 / 2)


@pytest.mark.parametrize("name", ["112_TT_CR_019CD_trial_ringwall", "112_TT_CR_019CD_trial_raft",
                                  "112_TT_CR_019CD_trial_piled_ringwall", "112_TT_CR_019CD_trial_piled_raft",
                                  "112_TT_CR_019CD_completed"])
def test_every_step_shows_numbers_and_a_reference(name):
    for c in run_checks(load(name)):
        for s in c.steps:
            assert str(s.substitution).strip() and s.clause is not None, (c.check_id, s.name)


def test_wind_takes_the_higher_of_is875_and_vendor():
    inp = load("112_TT_CR_019CD_trial_ringwall")
    inp.values["wind_moment"] = FieldValue(value=1.0, source="vendor")
    from tankfound.design.run import Acc, validate_inputs, wind_action, wind_calc
    a = Acc(inp, validate_inputs(inp))
    assert wind_action(a, "moment").value == pytest.approx(wind_calc(a)[4].value)      # IS 875 higher
    inp.values["wind_moment"] = FieldValue(value=1e6, source="vendor")
    a = Acc(inp, validate_inputs(inp))
    assert wind_action(a, "moment").value == pytest.approx(1e6)                        # vendor higher


def test_seismic_moment_takes_the_higher_of_computed_and_vendor():
    from tankfound.design.run import Acc, Mrw, validate_inputs
    inp = load("112_TT_CR_019CD_trial_raft")
    inp.values["seismic_moment_vendor"] = FieldValue(value=9e9, source="vendor")
    assert Mrw(Acc(inp, validate_inputs(inp))).value == pytest.approx(9e9)


@pytest.mark.parametrize("name", ["112_TT_CR_019CD_trial_ringwall", "112_TT_CR_019CD_trial_raft"])
def test_settlement_load_input_in_every_method(name):
    inp = load(name)
    s0 = by_id(inp)["SET-CENTRE"]
    inp.values["settle_load"] = FieldValue(value=50000.0, source="datasheet: normal liquid level")
    s1 = by_id(inp)["SET-CENTRE"]
    assert s1.steps[0].value == 50000.0 and s1.demand < s0.demand


def test_heights_for_the_plain_ringwall():
    inp = load("112_TT_CR_019CD_trial_ringwall")
    d = with_derived(inp)
    assert d.values["wall_h_above"].value + d.values["wall_h_below"].value == pytest.approx(d.values["wall_h"].value)
    inp.values["wall_h_above"] = FieldValue(value=1.6, source="user")
    inp.values["wall_h_below"] = FieldValue(value=1.2, source="user")
    d = with_derived(inp)
    assert d.values["wall_h"].value == pytest.approx(2.8) and d.values["Df"].value == pytest.approx(1.2)


def test_overturning_uses_buoyant_weights_below_the_water_table():
    inp = load("112_TT_CR_019CD_trial_raft")
    inp.values["gwt_depth"] = FieldValue(value=10.0, source="test")
    dry = by_id(inp)["OVT-ANCH"]
    inp.values["gwt_depth"] = FieldValue(value=0.0, source="test")
    wet = by_id(inp)["OVT-ANCH"]
    assert wet.demand != dry.demand or wet.capacity != dry.capacity


def test_vendor_uplift_governs_when_higher_in_every_method():
    import json
    from tankfound.design import quickstart as Q
    from tankfound.design.run import run_checks, DesignInput
    ans = {"city": "Mumbai", "D": "27", "H": "20", "HL": "18", "product": "Water", "uplift": "6747", "soil": "Dense coarse sand (compact, dry)", "gwt": "Deep (more than 5 m down)",
           "_overrides": json.dumps({"uplift_vendor": 9000})}
    r = Q.quickstart(ans)
    assert r["input"]["values"]["uplift_vendor"]["value"] == 9000
    seen = set()
    for o in r["advice"]["options"]:
        if "input" not in o:
            continue
        for c in run_checks(DesignInput.model_validate(o["input"])):
            for s in c.steps:
                if c.check_id.startswith("UPL") and s.symbol == "W_up":
                    assert s.value == 9000, (o["input"]["meta"]["method"], c.check_id)
                    seen.add(o["input"]["meta"]["method"])
    assert len(seen) >= 2, seen
