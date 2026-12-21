"""Pure-Python quadrature: closed forms, and agreement with scipy where available."""
import math

import pytest

from tankfound.core.quad import dblquad, quad
from tankfound.modules import settlement as st


def test_quad_basic():
    assert quad(math.sin, 0, math.pi) == pytest.approx(2.0, rel=1e-12)
    assert quad(lambda x: x ** 7, 0, 2) == pytest.approx(2 ** 8 / 8, rel=1e-12)
    assert quad(lambda x: 1 / math.sqrt(x), 1e-12, 1) == pytest.approx(2.0, rel=1e-4)


def test_dblquad_disk_area():
    assert dblquad(lambda t, s: s, 0, 3, 0, 2 * math.pi) == pytest.approx(math.pi * 9, rel=1e-12)


@pytest.mark.parametrize("r,z", [(0.5, 3.5), (13.5, 0.2), (13.5, 3.5), (20, 5), (6.75, 1.0)])
def test_stress_matches_scipy(r, z):
    scipy = pytest.importorskip("scipy.integrate")
    q, R = 100.0, 13.5

    def f(theta, s):
        d2 = s * s + r * r - 2 * s * r * math.cos(theta)
        return 3 * z ** 3 * s / (2 * math.pi * (d2 + z * z) ** 2.5)

    ref = q * scipy.dblquad(f, 0, R, 0, 2 * math.pi, epsabs=1e-9, epsrel=1e-7)[0]
    assert st.stress_at(q, R, r, z) == pytest.approx(ref, rel=1e-5, abs=1e-6)
