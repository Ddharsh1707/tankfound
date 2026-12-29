"""Wind (IS 875-3), ringwall hoop/tension/vertical steel, quantities."""
import math

import pytest

from tankfound.modules import quantities as q
from tankfound.modules import ringwall as rw
from tankfound.modules import wind as w


def test_wind_speed_and_pressure():
    vz = w.design_wind_speed(44, 1.0, 1.05, 1.0, 1.0).value
    assert vz == pytest.approx(46.2)
    pz, pd = w.design_pressure(vz, 0.9, 1.0, 0.9)
    assert pz.value == pytest.approx(0.6 * 46.2 ** 2)
    assert pd.value == pytest.approx(0.81 * pz.value)


def test_pd_floor_of_0p7_pz():
    pz, pd = w.design_pressure(40, 0.5, 0.8, 0.9)
    assert pd.value == pytest.approx(0.7 * pz.value) and "floor" in pd.note


def test_wind_force_and_moment():
    F, M = w.tank_wind_load(1000, 0.7, 27, 20)
    assert F.value == pytest.approx(0.7 * 1000 * 27 * 20 / 1000)
    assert M.value == pytest.approx(F.value * 10)


@pytest.mark.parametrize("bad", [0, -1])
def test_wind_rejects_nonpositive(bad):
    with pytest.raises(ValueError):
        w.design_wind_speed(bad, 1, 1, 1, 1)


def test_hoop_tension_hand_calc():
    F, T = rw.hoop_tension(0.5, 180.0, 18.0, 1.7, 27.0)
    assert F.value == pytest.approx(0.5 * (180 * 1.7 + 18 * 1.7 ** 2 / 2))
    assert T.value == pytest.approx(F.value * 13.5)


def test_hoop_steel_and_tension_stress():
    req = rw.hoop_steel_required(3000, 500)
    assert req.value == pytest.approx(3000e3 / 435)
    m, s = rw.direct_tension_stress(2000, 0.6, 1.7, 4000, 25)
    assert m.value == pytest.approx(280 / (3 * 8.5))          # IS 456 B-1.3(d), M25 sigma_cbc 8.5
    assert s.value == pytest.approx(2000e3 / (0.6 * 1.7e6 + (280 / 25.5 - 1) * 4000))


def test_more_steel_reduces_tension_stress_only_slightly():
    a = rw.direct_tension_stress(2000, 0.6, 1.7, 4000, 25)[1].value
    b = rw.direct_tension_stress(2000, 0.6, 1.7, 8000, 25)[1].value
    c = rw.direct_tension_stress(2000, 0.9, 1.7, 4000, 25)[1].value
    assert b < a and (a - b) / a < 0.05 and c < 0.7 * a


def test_lateral_coefficient_range():
    with pytest.raises(ValueError):
        rw.hoop_tension(1.5, 100, 18, 1.7, 27)


def test_vertical_min_steel():
    prov, mn = rw.vertical_steel(12, 200, 0.6)
    assert prov.value == pytest.approx(2 * 5 * math.pi * 36)
    assert mn.value == pytest.approx(720)


def test_quantities_ring_volumes_use_component_centroid():
    # footing centred on wall: footing ring length = wall ring length
    r = q.take_off(27, 2.25, 0.5, 0.6, 1.7, 0.825, 1.0, 0.5, 0.1, 0.1, 0.6, 75,
                   (12, 150), (10, 200), (16, 20), (12, 200), 5)
    items = {l["item"]: l["quantity"] for l in r.lines}
    assert items["RCC footing"] == pytest.approx(2.25 * 0.5 * math.pi * 27)
    assert items["RCC ringwall"] == pytest.approx(0.6 * 1.7 * math.pi * 27)
    # hoop steel: 20 bars x ring length x 1.05 lap x kg/m of T16
    assert r.steel_kg_by_dia[16] == pytest.approx(20 * math.pi * 27 * 1.05 * q.bar_kg_per_m(16))


def test_quantities_outward_footing_uses_larger_ring():
    sym = q.take_off(27, 2.25, 0.5, 0.6, 1.7, 0.825, 1.0, 0.5, 0.1, 0.1, 0.6, 75, (12, 150), None, None, None, 0)
    out = q.take_off(27, 3.25, 0.5, 0.6, 1.7, 0.825, 1.0, 0.5, 0.1, 0.1, 0.6, 75, (12, 150), None, None, None, 0)
    v = lambda r: {l["item"]: l["quantity"] for l in r.lines}["RCC footing"]
    assert v(out) > v(sym) * 3.25 / 2.25
