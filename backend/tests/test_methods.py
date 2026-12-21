"""Foundation methods beyond the ringwall with strip footing: theory checks, full runs, optimiser."""
import json
import math
from pathlib import Path

import pytest

from tankfound.core.quad import quad
from tankfound.design.optimise import optimise
from tankfound.design.run import DesignInput, FieldValue, run_checks, run_design
from tankfound.design.schema import FIELDS, METHODS
from tankfound.design.suggest import suggest
from tankfound.modules import piles as pl
from tankfound.modules import plate, plate_fe

PRESETS = Path(__file__).parents[1] / "tankfound/design/presets"
BASE = json.loads((PRESETS / "112_TT_CR_019CD_completed.json").read_text())

# Values a test engineer would type; pile capacities and ks are test numbers, not project data.
EXTRA = {
    "ringwall": {"wall_t": 1.2, "wall_h": 2.2, "Df": 1.0},
    "raft": {"raft_proj": 0.6, "raft_t": 0.6, "raft_Df": 0.6, "raft_model": "flexible (Winkler)", "ks": 15000,
             "nu_c": 0.2, "raft_bot_dia": 16, "raft_bot_spacing": 150, "raft_top_dia": 16, "raft_top_spacing": 150,
             "anchor_embedment": 0.4},
    "piled_ringwall": {"wall_t": 1.0, "wall_h": 1.5, "Df": 1.0, "pile_dia": 0.6, "pile_length": 20, "n_piles": 60,
                       "pile_comp": 1500, "pile_tension": 300, "pile_lateral": 100, "pile_increase": 1.0,
                       "pile_settlement": 10, "beam_bot_n": 8, "beam_bot_dia": 20, "beam_top_n": 8, "beam_top_dia": 20,
                       "stirrup_dia": 10, "stirrup_legs": 4, "stirrup_spacing": 150, "rate_pile": 12000,
                       "anchor_embedment": 1.3},
    "piled_raft": {"raft_proj": 1.0, "raft_t": 0.8, "raft_Df": 0.8, "raft_bot_dia": 16, "raft_bot_spacing": 150,
                   "raft_top_dia": 16, "raft_top_spacing": 150, "pile_dia": 0.6, "pile_length": 20, "pile_spacing": 2.4,
                   "pile_edge": 0.9, "pile_comp": 1500, "pile_tension": 300, "pile_lateral": 100, "pile_increase": 1.0,
                   "pile_settlement": 10, "rate_pile": 12000, "anchor_embedment": 0.6},
    "other": {},
}


def make(method: str, drop: tuple[str, ...] = ()) -> DesignInput:
    d = json.loads(json.dumps(BASE))
    d["meta"]["method"] = method
    for k, v in EXTRA[method].items():
        d["values"][k] = {"value": v, "verified": False, "source": "test"}
    for k in drop:
        d["values"].pop(k, None)
    return DesignInput.model_validate(d)


# ------------------------------------------------------------------ theory
def test_rigid_plate_matches_simply_supported_closed_form():
    w, a, nu = 10.0, 5.0, 0.2
    L = plate.PlateLoads(a, a, w, -w * a / 2, 0.0, nu)          # upward edge ring = simple support
    assert plate.moments(L, 1e-6)[0] == pytest.approx((3 + nu) * w * a * a / 16, rel=1e-9)


def test_rigid_plate_closed_forms_match_numerical_integration():
    q = plate.balanced_q(13.5, 14.5, 180, 120)
    L = plate.PlateLoads(13.5, 14.5, 180, 120, q, 0.2)
    F = lambda r: plate._FGH(L, r)[0]
    G = lambda r: plate._FGH(L, r)[1]
    for r in (5.0, 14.0):
        g = quad(lambda s: F(s) / s, 1e-9, min(r, 13.5)) + (quad(lambda s: F(s) / s, 13.5, r) if r > 13.5 else 0)
        h = quad(lambda s: s * G(s), 0, min(r, 13.5)) + (quad(lambda s: s * G(s), 13.5, r) if r > 13.5 else 0)
        assert g == pytest.approx(G(r), rel=1e-6)
        assert h == pytest.approx(plate._FGH(L, r)[2], rel=1e-6)
    assert plate._FGH(L, 14.5)[0] == pytest.approx(0.0, abs=1e-6)     # equilibrium
    assert plate.moments(L, 14.5)[0] == pytest.approx(0.0, abs=1e-6)  # free edge


def test_winkler_raft_uniform_load_gives_uniform_settlement_and_no_moment():
    E = 5000 * 5 * 1000
    r = plate_fe.solve(plate_fe.WinklerRaft(14.5, 14.5, 0.6, E, 0.2, 20000, 100.0, 0.0))
    assert min(r.w) == pytest.approx(100 / 20000, rel=1e-6) and max(r.w) == pytest.approx(100 / 20000, rel=1e-6)
    assert r.m_pos < 1e-3 and r.m_neg < 1e-3


def test_winkler_raft_ring_load_matches_hetenyi_beam():
    E = 5000 * 5 * 1000
    m = plate_fe.WinklerRaft(50, 100, 0.6, E, 0.2, 20000, 0.0, 100.0)
    r = plate_fe.solve(m)
    beta = (20000 / (4 * m.D)) ** 0.25
    assert r.m_pos == pytest.approx(100 / (4 * beta), rel=0.01)                   # P / 4 beta under the load
    assert r.m_neg == pytest.approx(100 / (4 * beta) * math.exp(-math.pi / 2), rel=0.05)  # first hogging peak
    assert r.shear_at(50.01) == pytest.approx(50.0, rel=0.03)                     # P/2 each side
    assert r.shear_at(99.99) == pytest.approx(0.0, abs=1e-3)                      # free edge


def test_pile_layouts_and_member_formulas():
    ring = pl.ring_layout(27.0, 60)
    assert ring.sum_x2 == pytest.approx(sum(x * x for x, _ in ring.positions), rel=1e-9)
    nmax, nmin = pl.pile_loads(6000.0, 9000.0, ring)
    assert nmax == pytest.approx(100 + 4 * 9000 / (60 * 27), rel=1e-9)
    grid = pl.grid_layout(14.0, 2.0, 1.0)
    assert all(math.hypot(x, y) <= 13.0 + 1e-9 for x, y in grid.positions)
    assert sum(x for x, _ in grid.positions) == pytest.approx(0.0, abs=1e-9)
    fs = pl.flat_slab_interior(100.0, 3.0, 0.6)
    assert fs.Ln == pytest.approx(3.0 - math.sqrt(math.pi / 4) * 0.6)
    assert fs.M0 == pytest.approx(100 * 3.0 * fs.Ln ** 2 / 8)
    b0, tv, tc = pl.punching(1000.0, 700.0, 600.0, 25.0)
    assert b0 == pytest.approx(math.pi * 1300) and tc == pytest.approx(1.25)
    assert pl.ring_beam(100.0, 2.0) == pytest.approx((100 * 4 / 12, 100 * 4 / 24))
    assert pl.tau_c_max(25) == 3.1 and pl.tau_c_max(60) == 4.0


# ------------------------------------------------------------------ full runs
def test_every_method_has_checks():
    assert all(m.supported for m in METHODS)
    keys = {m.key for m in METHODS}
    for f in FIELDS:
        assert set(f.methods) <= keys, f.key


@pytest.mark.parametrize("method", ["ringwall", "raft", "piled_ringwall", "piled_raft"])
def test_methods_run_without_errors(method):
    r = run_design(make(method))
    errs = [(c["check_id"], c["missing_inputs"]) for c in r["checks"]
            if any(m.startswith("error:") for m in c["missing_inputs"])]
    assert errs == []
    ids = {c["check_id"] for c in r["checks"]}
    assert not any(i.startswith("FTG-") for i in ids)       # no strip footing in these methods
    assert r["quantities"]["lines"], r["quantities"]
    for c in r["checks"]:
        if c["status"] != "NOT_CHECKED":
            assert c["explanation"]["headline"]


def test_wall_only_ringwall_needs_no_footing_inputs():
    i = make("ringwall", drop=("footing_b", "footing_D", "inner_proj", "soil_over_footing", "bar_dia", "spacing"))
    r = run_design(i)
    missing = {m for c in r["checks"] for m in c["missing_inputs"]}
    assert not any(k in m for m in missing for k in ("footing_b", "footing_D", "inner_proj"))
    brg = next(c for c in r["checks"] if c["check_id"] == "BRG-RW-OPERATING")
    assert brg["demand"] is not None


def test_raft_models_differ_and_rigid_is_more_conservative():
    flex = {c.check_id: c for c in run_checks(make("raft"))}
    i = make("raft")
    i.values["raft_model"] = FieldValue(value="rigid (IS 2950)", verified=False, source="test")
    rigid = {c.check_id: c for c in run_checks(i)}
    assert rigid["RAFT-FLEX-BOT"].demand > flex["RAFT-FLEX-BOT"].demand


def test_raft_without_ks_is_not_checked_not_defaulted():
    i = make("raft")
    i.values["ks"] = FieldValue(value=None, verified=False, source="")
    c = {x.check_id: x for x in run_checks(i)}
    assert c["RAFT-FLEX-BOT"].status.value == "NOT_CHECKED" and "ks" in c["RAFT-FLEX-BOT"].missing_inputs


def test_pile_capacity_is_never_defaulted():
    i = make("piled_raft")
    i.values["pile_comp"] = FieldValue(value=None, verified=False, source="")
    c = {x.check_id: x for x in run_checks(i)}
    assert c["PILE-COMP-OPERATING"].status.value == "NOT_CHECKED"
    assert "pile_comp" in c["PILE-COMP-OPERATING"].missing_inputs


def test_pile_increase_needs_a_source():
    i = make("piled_ringwall")
    i.values["pile_increase"] = FieldValue(value=1.25, verified=False, source="")
    c = {x.check_id: x for x in run_checks(i)}
    assert c["PILE-COMP-SEISMIC"].status.value == "NOT_CHECKED"


def test_other_method_is_never_feasible():
    r = run_design(make("other"))
    ids = [c["check_id"] for c in r["checks"]]
    assert "FOUNDATION" in ids and "ANCH-CONC" not in ids
    assert r["summary"]["engineering_feasible"] is False


def test_suggestions_use_method_variables():
    i = make("piled_raft")
    out = {s["check_id"]: s for s in suggest(i)}
    assert out["PILE-LAT"]["options"][0]["variable"] == "pile_spacing"


@pytest.mark.parametrize("method", ["raft", "piled_raft", "piled_ringwall"])
def test_optimiser_finds_a_design_that_passes_every_controllable_check(method):
    r = optimise(make(method))
    assert r["feasible"], r
    final = run_checks(DesignInput.model_validate(r["input"]))
    ground = ("BRG-PAD", "SET-", "BRG-SBC", "SEIS-SLIDE", "WIND-SLIDE", "PILE-SET")
    bad = [c.check_id for c in final if c.status.value == "FAIL" and not c.check_id.startswith(ground)]
    assert bad == []
    # soil, vendor loads, pile capacities and criteria are never changed
    for k in ("sbc_net", "pile_comp", "pile_tension", "pile_lateral", "operating_t", "limit_diff", "ks"):
        if k in r["input"]["values"]:
            assert r["input"]["values"][k]["value"] == make(method).values[k].value


def test_trial_presets_load_and_report_missing_geotech_values():
    for p in PRESETS.glob("112_TT_CR_019CD_trial_*.json"):
        i = DesignInput.model_validate(json.loads(p.read_text()))
        r = run_design(i)
        assert r["checks"], p.name
        nc = [c for c in r["checks"] if c["status"] == "NOT_CHECKED"]
        if i.meta.method.startswith("piled"):
            assert any("pile_comp" in c["missing_inputs"] for c in nc)
