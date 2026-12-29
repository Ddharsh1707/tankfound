"""Additional tests from section 17/18 of the spec: weights, seismic, units,
status integrity, input validation and dependency propagation."""
import json
import math
from pathlib import Path

import pytest

from tankfound.core import clauses as C
from tankfound.core.inputs import Param, ParamSet, Source, Units, Verification, Approval, detect_conflicts
from tankfound.core.result import CheckResult, Status
from tankfound.modules import anchorage as an
from tankfound.modules import footing as f
from tankfound.modules import ringwall_loads as rl
from tankfound.modules import seismic as s
from tankfound.modules import weights as w

G = json.loads((Path(__file__).parent / "golden" / "acetic_acid_112_TT_CR_019CD.json").read_text())
I, T = G["inputs"], G["targets"]


# ---------------- weights
def test_bottom_plate_weight_uses_diameter():
    v = w.bottom_plate_weight(I["bottom_plate_dia_m"], I["bottom_plate_t_mm"], I["steel_gamma_kN_m3"]).value
    assert v == pytest.approx(T["bottom_plate_kN"]["value"], abs=T["bottom_plate_kN"]["tol"])


def test_shell_cg_stacked_bottom_up_and_all_courses_counted():
    courses = [w.ShellCourse(1, 2.5, 20), w.ShellCourse(2, 2.5, 16), w.ShellCourse(3, 2.5, 12),
               w.ShellCourse(4, 2.5, 8)]
    r = w.shell_weights(27, courses, 78.5)
    assert r.total_height_m == pytest.approx(10.0)
    assert len(r.courses) == 4
    assert r.total_weight_kN == pytest.approx(sum(c.weight_kN for c in r.courses))
    # thick course at the bottom => CG below mid-height
    assert r.cg_m < 5.0
    assert r.courses[0].bottom_elev_m == 0.0


def test_shell_courses_out_of_order_rejected():
    with pytest.raises(ValueError):
        w.shell_weights(27, [w.ShellCourse(2, 2.5, 16), w.ShellCourse(1, 2.5, 20)], 78.5)


def test_corroded_shell_lighter():
    cs = [w.ShellCourse(1, 2.5, 20, 3)]
    assert w.shell_weights(27, cs, 78.5, corroded=True).total_weight_kN < w.shell_weights(27, cs, 78.5).total_weight_kN


# ---------------- units
def test_liquid_unit_weight_conversion():
    g = Units.density_to_unit_weight(I["rho_kg_m3"])
    assert g == pytest.approx(T["gamma_L_kN_m3"]["value"], abs=T["gamma_L_kN_m3"]["tol"])
    assert g != pytest.approx(10.2, abs=0.05)  # workbook 1020/100


# ---------------- seismic
def test_convective_height():
    Wp = w.product_weight(27, 18, 10.0062).value
    m = s.effective_masses(27, 18, Wp)
    assert m.Xc == pytest.approx(T["Xc_m"]["value"], abs=T["Xc_m"]["tol"])
    assert 0 < m.Xc < 18


def test_impulsive_period():
    Ti = s.impulsive_period(6.0, 18, 27, I["bottom_course_t_mm"], I["rho_kg_m3"], I["E_MPa"]).value
    assert Ti == pytest.approx(T["Ti_s"]["value"], abs=T["Ti_s"]["tol"])


@pytest.mark.parametrize("rho,E", [(10.2, 200000), (1020, 2e8)])
def test_impulsive_period_unit_traps(rho, E):
    with pytest.raises(ValueError):
        s.impulsive_period(6.0, 18, 27, 20, rho, E)


def test_base_shear_convective_term_is_Ac_Wc():
    v = s.base_shear(Ai=0.1, Ac=0.066, Ws=1000, Wr=200, Wf=276, Wi=68389, Wc=35048).value
    assert v == pytest.approx(math.hypot(0.1 * (1000 + 200 + 276 + 68389), 0.066 * 35048))


def test_masses_sum_less_than_total():
    m = s.effective_masses(27, 18, 100000)
    assert m.Wi + m.Wc < 100000 * 1.05


# ---------------- anchors
def test_peak_anchor_tension_not_average():
    M, N, dbc, W = 50000.0, 32, 27.6, 2000.0
    peak = an.max_anchor_tension(M, N, dbc, W).value
    naive = (4 * M / dbc - W) / N  # uplift spread evenly: same here, so compare other naive form
    total_over_n = (M / (dbc / 2) - W) / N
    assert peak == pytest.approx(4 * M / (N * dbc) - W / N)
    assert peak > total_over_n


def test_changed_anchor_count_updates_force():
    a = an.max_anchor_tension(50000, 32, 27.6, 2000).value
    b = an.max_anchor_tension(50000, 40, 27.6, 2000).value
    assert b < a


# ---------------- status integrity
def test_status_is_computed_not_settable():
    with pytest.raises(TypeError):
        CheckResult("X", "x", 1, 2, "<=", "-", None, "c", status=Status.PASS)  # type: ignore[call-arg]


def test_status_is_pass_or_fail_on_numbers():
    assert CheckResult("X", "x", 1, 2, "<=", "-", C.IS456_FLEX, "c").status is Status.PASS
    assert CheckResult("X", "x", 3, 2, "<=", "-", C.IS456_FLEX, "c").status is Status.FAIL


def test_verified_clause_and_inputs_give_pass():
    r = CheckResult("X", "x", 1, 2, "<=", "-", C.STATICS, "c")
    assert r.status is Status.PASS


def test_fail_never_softened_by_unverified_inputs():
    r = CheckResult("X", "x", 3, 2, "<=", "-", C.IS456_FLEX, "c", unverified_inputs=["a"])
    assert r.status is Status.FAIL


def test_missing_input_not_checked():
    r = CheckResult("X", "x", None, 2, "<=", "-", C.STATICS, "c", missing_inputs=["phi"])
    assert r.status is Status.NOT_CHECKED


# ---------------- inputs
def test_zero_or_negative_dimension_rejected():
    with pytest.raises(ValueError):
        Param(name="D", value=0, unit="m", positive=True)
    with pytest.raises(ValueError):
        Param(name="D", value=-27, unit="m", positive=True)


def test_missing_and_unverified_tracked():
    ps = ParamSet({
        "D": Param(name="D", value=27, unit="m", verification=Verification.VERIFIED, approval=Approval.APPROVED),
        "rho": Param(name="rho", value=1020, unit="kg/m3"),
    })
    assert ps.get("D") == 27 and ps.get("rho") == 1020 and ps.get("phi") is None
    assert ps.unverified == ["rho"] and ps.missing == ["phi"]


def test_conflict_detected():
    msgs = detect_conflicts([
        Param(name="liquid_density", value=1020, unit="kg/m3", source=Source(document="Vendor MDS")),
        Param(name="liquid_density", value=1250, unit="kg/m3", source=Source(document="Previous calc")),
    ])
    assert len(msgs) == 1 and "CONFLICT" in msgs[0]


def test_conflict_param_unusable():
    p = Param(name="rho", value=1020, unit="kg/m3", verification=Verification.CONFLICT)
    ps = ParamSet({"rho": p})
    assert ps.get("rho") is None and "rho" in ps.missing


# ---------------- propagation
def test_changed_diameter_changes_dependents():
    a = s.effective_masses(27, 18, w.product_weight(27, 18, 10).value)
    b = s.effective_masses(30, 18, w.product_weight(30, 18, 10).value)
    assert b.Wi != a.Wi and b.Xc != a.Xc
    assert rl.moment_line_load(1e5, 30).value < rl.moment_line_load(1e5, 27).value


def test_changed_density_changes_liquid_weight():
    assert w.product_weight(27, 18, Units.density_to_unit_weight(1100)).value > \
        w.product_weight(27, 18, Units.density_to_unit_weight(1020)).value


def test_changed_footing_width_updates_pressure_and_design():
    p1, _ = rl.footing_pressure(rl.LineLoads(300), 2.25)
    p2, _ = rl.footing_pressure(rl.LineLoads(300), 3.0)
    assert p2.value_kPa < p1.value_kPa
    base = dict(thickness_m=0.5, wall_thickness_m=0.6, p_net_kPa=134.25, fck=25, fy=500,
                cover_mm=75, bar_dia_mm=12, spacing_mm=150)
    m1 = f.design_footing(f.FootingInput(width_m=2.25, **base))[0].steps[0].value
    m2 = f.design_footing(f.FootingInput(width_m=3.0, **base))[0].steps[0].value
    assert m2 > m1


def test_every_step_has_unit_and_formula():
    flex, sh = f.design_footing(f.FootingInput(2.25, 0.5, 0.6, 134.25, 25, 500, 75, 12, 150))
    for chk in (flex, sh):
        for st in chk.steps:
            assert st.unit and st.formula and st.substitution and st.clause is not None


def test_anchor_tension_uses_tank_diameter_api650_e6212():
    """PAB = (1.273 Mrw/D^2 - wt(1-0.4Av)) pi D / nA  ==  4 Mrw/(nA D) - W/nA with W = wt(1-0.4Av) pi D."""
    Mrw, n, D, wt, Av = 124571.0, 32, 27.0, 21.97, 0.07
    W = wt * (1 - 0.4 * Av) * math.pi * D
    pab = (1.273 * Mrw / D ** 2 - wt * (1 - 0.4 * Av)) * math.pi * D / n
    assert an.max_anchor_tension(Mrw, n, D, W).value == pytest.approx(pab, rel=2e-3)
