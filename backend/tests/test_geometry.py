"""3D geometry consistency: the model must match the dimensions the checks use."""
import json
import math
from pathlib import Path

import pytest

from tankfound.design.geometry import geometry
from tankfound.design.run import Acc, DesignInput, FieldValue, ringwall, validate_inputs

def _client():
    from fastapi.testclient import TestClient
    from tankfound.api.main import app
    return TestClient(app)


PRESET = json.loads((Path(__file__).parents[1] / "tankfound/design/presets/112_TT_CR_019CD.json").read_text())


def preset() -> DesignInput:
    return DesignInput(**json.loads(json.dumps(PRESET)))


def ring(g, name):
    return next(r for r in g["rings"] if r["name"] == name)


def test_footing_and_wall_match_engine_layout():
    inp = preset()
    g = geometry(inp)
    rw = ringwall(Acc(inp, validate_inputs(inp)))
    R = 27 / 2
    f, w = ring(g, "footing"), ring(g, "ringwall")
    assert f["r_out"] - f["r_in"] == pytest.approx(rw["b"])
    assert f["y1"] - f["y0"] == pytest.approx(rw["Dft"])
    assert f["y0"] == pytest.approx(-rw["Df"])
    assert w["r_out"] - w["r_in"] == pytest.approx(rw["t"])
    assert (w["r_in"] + w["r_out"]) / 2 == pytest.approx(R)              # shell on wall centreline
    assert w["r_in"] - f["r_in"] == pytest.approx(rw["inner"])            # inner projection
    assert f["r_out"] - w["r_out"] == pytest.approx(rw["outer"])          # outer projection
    assert w["y0"] == pytest.approx(f["y1"])


def test_shell_sits_on_wall_and_courses_stack_to_H():
    g = geometry(preset())
    c = g["shell"]["courses"]
    assert c[0]["y0"] == pytest.approx(ring(g, "ringwall")["y1"])
    assert c[-1]["y1"] - c[0]["y0"] == pytest.approx(20.0)
    assert [x["t_mm"] for x in c] == [20, 18, 16, 14, 12, 10, 8, 8]
    assert g["shell"]["r"] == pytest.approx(13.5)


@pytest.mark.parametrize("key,val", [("D", 30.0), ("footing_b", 3.0), ("wall_t", 0.8), ("Df", 1.5)])
def test_model_changes_with_inputs(key, val):
    a, b = preset(), preset()
    b.values[key] = FieldValue(value=val)
    if key == "D":
        b.values["bottom_plate_dia"] = FieldValue(value=30.04)
    ga, gb = geometry(a), geometry(b)
    assert ga["rings"] != gb["rings"]
    if key == "footing_b":
        assert ring(gb, "footing")["r_out"] - ring(gb, "footing")["r_in"] == pytest.approx(3.0)


def test_anchor_positions_follow_count_and_bolt_circle():
    inp = preset()
    inp.values["n_anchors"] = FieldValue(value=40)
    inp.values["bolt_circle"] = FieldValue(value=28.0)
    a = geometry(inp)["anchors"]
    assert a["n"] == 40 and len(a["positions"]) == 40
    for x, z in a["positions"]:
        assert math.hypot(x, z) == pytest.approx(14.0)
    angles = sorted(math.atan2(z, x) for x, z in a["positions"])
    gaps = [b - a_ for a_, b in zip(angles, angles[1:])]
    assert max(gaps) == pytest.approx(min(gaps))                          # evenly spaced


def test_hoop_bars_count_matches_input():
    inp = preset()
    inp.values["hoop_bar_count"] = FieldValue(value=40)
    assert len(geometry(inp)["rebar"]["hoops"]) == 40


def test_ground_layers_and_gwt():
    g = geometry(preset())
    L = g["ground"]["layers"]
    assert L[0]["kind"] == "fill" and L[0]["y1"] == 0.0 and L[0]["y0"] == pytest.approx(-1.0)   # soil above founding level
    assert L[1]["y1"] == pytest.approx(-1.0) and L[1]["y0"] == pytest.approx(-4.5)
    assert L[2]["y1"] == pytest.approx(L[1]["y0"])
    assert g["ground"]["gwt_y"] == pytest.approx(0.0)


def test_missing_input_reported_not_invented():
    inp = preset()
    inp.values["roof_type"] = FieldValue(value=None)
    g = geometry(inp)
    assert g["roof"] is None and any(m["part"] == "roof" for m in g["missing"])


def test_geometry_endpoint():
    r = _client().post("/design/geometry", json=PRESET)
    assert r.status_code == 200 and r.json()["anchors"]["n"] == 32
