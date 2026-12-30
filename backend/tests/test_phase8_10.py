"""Optimiser, anchor concrete (ACI 318), layered settlement, reports, reproducibility."""
import io
import json
import math
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from tankfound.design.optimise import blocking, optimise
from tankfound.design.run import DesignInput, FieldValue, run_checks, run_design
from tankfound.design.schema import FIELDS
from tankfound.modules import anchors_aci as aci
from tankfound.modules import footing as ftg
from tankfound.modules import settlement as st
from tankfound.report.excel import build_workbook
from tankfound.report.pdf import build_report, input_hash

PRESETS = Path(__file__).parents[1] / "tankfound/design/presets"
BASE = json.loads((PRESETS / "112_TT_CR_019CD.json").read_text())
DONE = PRESETS / "112_TT_CR_019CD_completed.json"
DESIGN_VARS = {f.key for f in FIELDS if f.design_variable} | {"inner_proj", "wall_h", "soil_over_footing"}


def base() -> DesignInput:
    return DesignInput(**json.loads(json.dumps(BASE)))


def pdf_text(pdf: bytes) -> str:
    return " ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages).replace("\n", " ")


# ---------------------------------------------------------------- false-pass regression
def test_too_shallow_footing_is_fail_not_not_checked():
    f = ftg.FootingInput(width_m=3.85, thickness_m=0.3, wall_thickness_m=0.6, p_net_kPa=250, fck=25, fy=500,
                         cover_mm=75, bar_dia_mm=12, spacing_mm=150, outer_projection_m=2.425, inner_projection_m=0.825)
    flex, _ = ftg.design_footing(f)
    assert flex.status.value == "FAIL" and flex.demand > flex.capacity


def test_mu_limit_formula():
    xr = 700 / (1100 + 0.87 * 500)
    assert ftg.mu_limit(25, 500, 1000, 400) == pytest.approx(0.36 * 25 * 1000 * xr * 400 * (400 - 0.42 * xr * 400) / 1e6)


# ---------------------------------------------------------------- completed design and optimiser
@pytest.fixture(scope="module")
def completed() -> DesignInput:
    return DesignInput(**json.loads(DONE.read_text()))


def test_completed_design_has_no_fail_and_no_errors(completed):
    checks = run_checks(completed)
    assert not [c.check_id for c in checks if blocking(c)]
    assert all(c.status.value in ("PASS", "NOT_CHECKED") for c in checks)


def test_completed_design_only_changed_design_variables_and_ground_targets(completed):
    for k, fv in completed.values.items():
        b = BASE["values"].get(k)
        if b is None or b["value"] == fv.value:
            continue
        assert k in DESIGN_VARS or k in ("sbc_net", "sbc_basis"), k


def test_optimiser_on_natural_ground_reports_infeasible():
    d = json.loads(json.dumps(BASE))
    d["meta"]["limits"] = {"footing_b": {"max": 3.0}, "footing_D": {"max": 0.6}, "wall_t": {"max": 0.7}}
    r = optimise(DesignInput(**d))
    assert r["feasible"] is False and any(g["check_id"].startswith("SET") for g in r["ground_failures"])


def test_optimiser_respects_limits_and_locks(completed):
    d = completed.model_dump()
    d["meta"]["limits"] = {"footing_b": {"max": 2.8}, "footing_D": {"max": 0.9}, "wall_t": {"max": 1.0},
                           "n_anchors": {"allowed": False}}
    r = optimise(DesignInput(**d))
    assert r["feasible"]
    v = r["input"]["values"]
    assert v["footing_b"]["value"] <= 2.8 + 1e-9 and v["footing_D"]["value"] <= 0.9 + 1e-9
    assert v["n_anchors"]["value"] == d["values"]["n_anchors"]["value"]
    assert not [c.check_id for c in run_checks(DesignInput(**r["input"])) if blocking(c)]


# ---------------------------------------------------------------- ACI 318 anchors
def test_aci_breakout_pullout_blowout_hand_calc():
    r = aci.capacity(1500, 450, 150, 1072, 25, 15000, True, False, 0, 500)
    fc = 20.0
    Nb = 10 * math.sqrt(fc) * 1500 ** 1.5
    ANc = (450 + 150) * 1072
    psi = 0.7 + 0.3 * 150 / 2250
    assert r.breakout == pytest.approx(0.70 * ANc / (9 * 1500 ** 2) * psi * Nb)
    assert r.pullout == pytest.approx(0.70 * 8 * 15000 * fc)
    assert r.blowout == pytest.approx(0.70 * 13 * 150 * math.sqrt(15000) * math.sqrt(fc))


def test_aci_seismic_reduction_and_reinforcement():
    a = aci.capacity(1500, 450, 150, 1072, 25, 15000, True, False, 2000, 500)
    b = aci.capacity(1500, 450, 150, 1072, 25, 15000, True, True, 2000, 500)
    assert b.breakout == pytest.approx(0.75 * a.breakout)
    assert a.reinforcement == pytest.approx(0.75 * 2000 * 500)


def test_anchor_outside_wall_is_an_error_that_blocks():
    inp = base()
    inp.meta.method = "ringwall"           # bolts are checked on the plain ringwall (not in the CAL-003 set)
    inp.values["bolt_circle"] = FieldValue(value=28.5)
    c = {c.check_id: c for c in run_checks(inp)}["ANCH-CONC"]
    assert c.status.value == "NOT_CHECKED" and "not inside the ringwall" in c.missing_inputs[0]
    assert blocking(c)


# ---------------------------------------------------------------- layered settlement
@pytest.mark.parametrize("z", [0.0, 3.5, 13.5, 40.0])
def test_closed_form_centre_displacement_matches_integration(z):
    assert st.disp_centre(188, 13.5, z, 20000, 0.3) == pytest.approx(
        st.disp_at(188, 13.5, 1e-4, max(z, 1e-3), 20000, 0.3), rel=2e-3)


def test_edge_surface_is_two_over_pi_of_centre():
    assert st.disp_at(100, 10, 10, 0, 20000, 0.3) == pytest.approx(
        2 / math.pi * st.disp_centre(100, 10, 0, 20000, 0.3), rel=2e-3)


def test_layered_stiff_layer_reduces_settlement():
    soft = st.immediate_layered(188, 27, [(3.5, 20000, 0.3), (10, 20000, 0.3)])
    stiff = st.immediate_layered(188, 27, [(3.5, 20000, 0.3), (10, 60000, 0.3)])
    assert stiff[0] < soft[0] and stiff[1] < soft[1]


# ---------------------------------------------------------------- reports and reproducibility
def test_pdf_has_all_sections_and_every_check(completed):
    text = pdf_text(build_report(completed))
    for n in range(1, 26):
        assert f"{n}. " in text
    for c in run_design(completed)["checks"]:
        assert c["name"][:30] in text


def test_every_fail_appears_in_pdf():
    inp = base()
    fails = [c for c in run_design(inp)["checks"] if c["status"] == "FAIL"]
    text = pdf_text(build_report(inp))
    assert fails
    for c in fails:
        assert c["name"][:30] in text
    assert text.count("FAIL") >= len(fails)


def test_excel_workbook(completed):
    wb = load_workbook(io.BytesIO(build_workbook(completed)))
    assert wb.sheetnames == ["Readiness", "Inputs", "Checks", "Calculation steps", "Bar schedule", "Quantities"]
    assert wb["Checks"].max_row - 1 == len(run_design(completed)["checks"])


def test_same_input_same_hash_and_results(completed):
    again = DesignInput(**json.loads(json.dumps(completed.model_dump())))
    assert input_hash(again) == input_hash(completed)
    a, b = run_design(completed), run_design(again)
    assert [(c["check_id"], c["demand"], c["status"]) for c in a["checks"]] == \
           [(c["check_id"], c["demand"], c["status"]) for c in b["checks"]]


def test_hash_ignores_json_number_formatting(completed):
    """A design sent through JavaScript (4.0 -> 4) keeps its fingerprint."""
    js = json.loads(json.dumps(completed.model_dump()).replace(".0,", ",").replace(".0}", "}"))
    assert input_hash(DesignInput(**js)) == input_hash(completed)
