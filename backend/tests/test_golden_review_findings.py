"""Golden regression tests: critical findings C1-C9 of the design review of
MISPL-9003-C215-112-STR-CAL-003 (tank 112-TT-CR-019C&D).

Each test pins the *corrected* behaviour and, where useful, shows that the
workbook's error is not reproducible through the engine's API.
"""
import json
import math
from pathlib import Path

import pytest

from tankfound.core.inputs import Units
from tankfound.core.result import Status
from tankfound.modules import anchorage as an
from tankfound.modules import bearing as b
from tankfound.modules import footing as f
from tankfound.modules import ringwall_loads as rl
from tankfound.modules import settlement as st
from tankfound.modules import stability as sb

G = json.loads((Path(__file__).parent / "golden" / "acetic_acid_112_TT_CR_019CD.json").read_text())
I, T = G["inputs"], G["targets"]


def near(x, key):
    t = T[key]
    assert t["type"] == "verified"
    assert x == pytest.approx(t["value"], abs=t["tol"]), f"{key}: got {x}, want {t['value']} +/- {t['tol']}"


# ---------------------------------------------------------------- C1
class TestC1BearingCapacity:
    def test_factors_match_is6403_table_at_30deg(self):
        Nc, Nq, Ng = b.bearing_factors(30)
        assert (round(Nc, 2), round(Nq, 2), round(Ng, 2)) == (30.14, 18.40, 22.40)

    def test_overburden_is_gamma_Df_not_applied_pressure(self):
        r = b.is6403_strip(B=2.25, Df=1.0, gamma=18, c=0.43, phi_deg=6, mode="general")
        assert r.terms["q"] == pytest.approx(18.0)

    def test_ngamma_term_included(self):
        r = b.is6403_strip(B=2.25, Df=1.0, gamma=18, c=0.0, phi_deg=30, mode="general")
        dg = 1 + 0.1 * (1.0 / 2.25) * 3 ** 0.5          # IS 6403 5.1.2.2, N_phi = tan^2(60) = 3
        assert r.terms["gamma_term"] == pytest.approx(0.5 * 2.25 * 18 * 22.40 * dg, rel=1e-3)

    def test_adopted_sbc_not_supported_by_workbook_soil_parameters(self):
        # SBC Shear-4 parameters: phi = 6 deg, c = 0.43 kPa. With q = gamma Df the
        # shear-based net safe SBC is far below the 150 kPa adopted: FAIL, not ignored.
        r = b.is6403_strip(B=2.25, Df=1.0, gamma=18, c=0.43, phi_deg=6, mode="general")
        chk = b.sbc_consistency_check(I["sbc_net_kPa"], r)
        assert chk.status is Status.FAIL
        assert r.q_ns < 65.4  # workbook's 65.4 was inflated by q = 202 kPa

    def test_local_shear_reduces_capacity(self):
        g = b.is6403_strip(2.25, 1.0, 18, 10, 30, "general").q_nu
        l = b.is6403_strip(2.25, 1.0, 18, 10, 30, "local").q_nu
        assert l < g


# ---------------------------------------------------------------- C2
class TestC2GrossNet:
    def test_gross_allowable_uses_actual_Df_and_no_unstated_factor(self):
        ga = b.gross_allowable(I["sbc_net_kPa"], I["gamma_soil_kN_m3"], I["Df_m"])
        near(ga.value_kPa, "gross_allow_kPa")

    def test_unsourced_increase_factor_refused(self):
        with pytest.raises(ValueError):
            b.gross_allowable(150, 18, 4.5, increase_factor=1.25)  # workbook (150+18x4.5)x1.25

    def test_tank_pad_pressure_fails_against_gross_allowable(self):
        Wop = Units.tonne_to_kN(I["operating_t"])
        q = Wop / (math.pi / 4 * I["D_m"] ** 2)
        near(q, "pad_pressure_op_kPa")
        chk = b.bearing_check("BRG-PAD", b.Pressure(q, "gross"),
                              b.gross_allowable(150, 18, 1.0), "Operating")
        assert chk.status is Status.FAIL and chk.corrective_actions

    def test_gross_vs_net_comparison_raises(self):
        with pytest.raises(b.BasisMismatch):
            b.bearing_check("X", b.Pressure(200, "gross"), b.Pressure(150, "net"), "Op")


# ---------------------------------------------------------------- C3
class TestC3Settlement:
    R = I["D_m"] / 2

    def test_stress_uses_tank_radius_not_footing_width(self):
        ds = st.stress_centre(206, self.R, 3.5)
        near(ds, "delta_sigma_3p5m_kPa")
        workbook = 206 * (2.25 / (2.25 + 3.5)) ** 2  # (B/(B+z))^2 with B = footing width
        assert workbook == pytest.approx(31.5, abs=0.5)
        assert ds > 6 * workbook

    def test_numerical_integration_matches_closed_form(self):
        for z in (1.0, 3.5, 10.0, 30.0):
            assert st.stress_at(100, self.R, 1e-6, z) == pytest.approx(st.stress_centre(100, self.R, z), rel=1e-4)

    def test_edge_stress_near_half_at_shallow_depth(self):
        assert st.stress_at(100, self.R, self.R, 0.2) == pytest.approx(50, abs=1.5)

    def _clay(self):
        return [st.SoilLayer("clay", I["clay_H_m"], 18.0, compressible=True, Cc=I["Cc"], e0=I["e0"])]

    def test_consolidation_estimate_band_and_edge_limit_fails(self):
        q_net = 206 - 18 * 1.0
        r = st.consolidation(q_net, I["D_m"], self._clay(), found_depth_m=1.0)
        band = T["consolidation_centre_mm"]
        assert band["min"] <= r.centre_mm <= band["max"], r.centre_mm
        eb = T["consolidation_edge_mm"]
        assert eb["min"] <= r.edge_mm <= eb["max"], r.edge_mm
        checks = st.settlement_checks(r.centre_mm, r.edge_mm, I["D_m"], I["limits"], r.steps)
        edge = next(c for c in checks if c.check_id == "SET-EDGE")
        assert edge.status is Status.FAIL

    def test_settlement_status_follows_numbers(self):
        checks = st.settlement_checks(10, 5, 27, I["limits"], [])
        assert all(c.status is (Status.PASS if c.numeric_pass else Status.FAIL) for c in checks)

    def test_immediate_upper_bound_estimate(self):
        c, e = st.immediate_flexible_circle(188, I["D_m"], I["Es_kPa"], 0.3)
        assert T["immediate_centre_mm"]["min"] <= c.value <= T["immediate_centre_mm"]["max"]
        assert e.value == pytest.approx(2 / math.pi * c.value)

    def test_poisson_ratio_validated_independently(self):
        with pytest.raises(ValueError):
            st.SoilLayer("x", 1, 18, nu=0.5)


# ---------------------------------------------------------------- C4 / C5 / C6
def _ftg(cover=75, p=134.25):
    return f.FootingInput(width_m=2.25, thickness_m=0.5, wall_thickness_m=0.6, p_net_kPa=p,
                          fck=25, fy=500, cover_mm=cover, bar_dia_mm=12, spacing_mm=150)


class TestC4C5C6Footing:
    def test_c4_bar_area_from_spacing(self):
        near(f.bar_area_per_m(12, 150), "T12_150_mm2")

    def test_c5_moment_is_pL2_over_2(self):
        flex, _ = f.design_footing(_ftg())
        M = next(s for s in flex.steps if s.symbol == "M").value
        Mu = next(s for s in flex.steps if s.symbol == "Mu").value
        near(M, "footing_M_kNm_m")
        near(Mu, "footing_Mu_kNm_m")
        assert M != pytest.approx(134.25 * 0.825, rel=0.01)  # workbook p x L

    def test_c4_steel_requirement_governed_by_minimum_and_passes(self):
        flex, _ = f.design_footing(_ftg())
        near(flex.demand, "footing_Ast_need_mm2")
        assert flex.numeric_pass is True

    def test_c6_shear_against_tau_c_at_d_from_face(self):
        _, sh = f.design_footing(_ftg())
        near(sh.demand, "footing_tau_v_MPa")
        assert sh.capacity == pytest.approx(T["footing_tau_c_MPa"]["value"], abs=T["footing_tau_c_MPa"]["tol"])
        assert sh.capacity < 1.0  # never tau_c,max (3.1-4.0 MPa)
        assert sh.numeric_pass is True

    def test_c6_failing_shear_is_reported(self):
        _, sh = f.design_footing(_ftg(p=400))
        assert sh.status is Status.FAIL


# ---------------------------------------------------------------- C7
class TestC7SeismicPressure:
    def test_moment_line_load(self):
        near(rl.moment_line_load(126756, 27).value, "Mrw_line_load_kN_m")

    def test_seismic_pressure_uses_moment_not_shear(self):
        loads = rl.LineLoads(shell_roof_kN_m=157.0)  # back-calculated DL+LL, see fixture
        p, steps = rl.footing_pressure(loads, 2.25, M_overturn_kNm=126756, D_m=27, include_self_weight=False)
        near(p.value_kPa, "seismic_pressure_kPa")
        allow = 1.3 * 150
        near(allow, "seismic_allow_kPa")
        assert any(s.symbol == "w_M" for s in steps)

    def test_moment_without_diameter_rejected(self):
        with pytest.raises(ValueError):
            rl.footing_pressure(rl.LineLoads(100), 2.25, M_overturn_kNm=1000)


# ---------------------------------------------------------------- C8
class TestC8AnchorageRatio:
    def test_wa_formula_in_N_per_m(self):
        s = an.annulus_resistance(ta_mm=8, Fy_MPa=250, H_m=18, D_m=27, Ge=1.0)
        assert s.unit == "N/m"
        assert s.value == pytest.approx(99 * 8 * math.sqrt(250 * 18), rel=1e-9)

    def test_wa_capped(self):
        s = an.annulus_resistance(ta_mm=50, Fy_MPa=500, H_m=1, D_m=1, Ge=1.0)
        assert s.value == pytest.approx(201.1)

    def test_kN_per_m_input_rejected(self):
        with pytest.raises(ValueError):
            an.anchorage_ratio(126756, 27, wt_N_m=20.5, Av=0.1, wa_N_m=43900, wint_N_m=0)

    def test_J_dimensionless_and_classified(self):
        r = an.anchorage_ratio(126756, 27, wt_N_m=20500, Av=0.0, wa_N_m=43900, wint_N_m=0)
        assert r.J == pytest.approx(126756e3 / (27 ** 2 * (20500 + 43900)))
        assert "anchorage required" in r.classification

    @pytest.mark.skip(reason="Golden J = 2.7 needs ta, Fy, Ge, wt, Av from the original workbook")
    def test_J_golden(self):
        pass


# ---------------------------------------------------------------- C9
class TestC9Overturning:
    def test_ratio_below_required_is_fail_regardless_of_text(self):
        Ms = 100000.0
        D = 27.0
        resist = 0.75 * Ms / (0.5 * D)
        chk = sb.overturning_anchored(D, Wp=0, Wf=0, WT=resist, Wfd=0, Wg=0, Ms=Ms)
        assert chk.demand == pytest.approx(0.75)
        assert chk.status is Status.FAIL

    def test_foundation_weight_derived_from_geometry(self):
        g1 = sb.RingwallGeometry(27.0, 0.6, 1.7, 2.25, 0.5, 0.825, 0.825, 1.7)
        g2 = sb.RingwallGeometry(39.0, 0.6, 1.7, 2.25, 0.5, 0.825, 0.825, 1.7)
        w = sb.foundation_weight_per_m(g1, 25, 18)
        assert w["wall"] == pytest.approx(0.6 * 1.7 * 25)
        assert w["footing"] == pytest.approx(2.25 * 0.5 * 25)
        assert g2.perimeter_m / g1.perimeter_m == pytest.approx(39 / 27)

    def test_inconsistent_footing_geometry_rejected(self):
        with pytest.raises(ValueError):
            sb.RingwallGeometry(27.0, 0.6, 1.7, 2.25, 0.5, 0.5, 0.5, 1.7)
