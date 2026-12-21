"""Circular raft on a Winkler foundation: axisymmetric Kirchhoff plate, finite elements.

  D (d2w/dr2 + nu/r dw/dr) bending, contact pressure k w (compression only is NOT enforced:
  if any point lifts off, the result reports it and the check must be reviewed).

Elements: two-node Hermite cubic (w, dw/dr) on radial segments, stiffness from the bending
energy  pi int D (kr^2 + kt^2 + 2 nu kr kt) r dr  with kr = w'', kt = w'/r, Winkler term
2 pi int k w^2 r dr, 4-point Gauss. Symmetry: dw/dr = 0 at r = 0; free edge needs no
constraint. Sign: w downward, positive moment = tension at the bottom face.

Validated in tests: uniform load gives w = p/k with zero moment; a ring load far from the
centre and edge gives Mr = P/(4 beta) (beam on elastic foundation, Hetenyi), beta = (k/4D)^0.25.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

_G = [(-0.8611363115940526, 0.3478548451374538), (-0.3399810435848563, 0.6521451548625461),
      (0.3399810435848563, 0.6521451548625461), (0.8611363115940526, 0.3478548451374538)]


def _shape(xi: float, h: float):
    N = (1 - 3 * xi ** 2 + 2 * xi ** 3, h * (xi - 2 * xi ** 2 + xi ** 3), 3 * xi ** 2 - 2 * xi ** 3,
         h * (-xi ** 2 + xi ** 3))
    dN = ((-6 * xi + 6 * xi ** 2) / h, 1 - 4 * xi + 3 * xi ** 2, (6 * xi - 6 * xi ** 2) / h, -2 * xi + 3 * xi ** 2)
    d2N = ((-6 + 12 * xi) / h ** 2, (-4 + 6 * xi) / h, (6 - 12 * xi) / h ** 2, (-2 + 6 * xi) / h)
    return N, dN, d2N


@dataclass(frozen=True)
class WinklerRaft:
    R: float          # shell radius (ring load and edge of w), m
    Rr: float         # raft radius, m
    t: float          # raft thickness, m
    E: float          # concrete modulus, kPa
    nu: float
    k: float          # modulus of subgrade reaction, kN/m3
    w: float          # kPa downward on r < R (liquid, bottom plate)
    P: float          # kN/m downward at r = R
    self_kPa: float = 0.0  # raft self weight, kPa over r < Rr (adds to settlement and contact pressure only)

    @property
    def D(self) -> float:
        return self.E * self.t ** 3 / (12 * (1 - self.nu ** 2))


@dataclass(frozen=True)
class Result:
    r: list[float]
    w: list[float]           # m
    Mr: list[float]
    Mt: list[float]
    m_pos: float
    r_pos: float
    m_neg: float
    r_neg: float
    q_max: float             # max contact pressure k w, kPa
    q_min: float
    beta: float

    def shear_at(self, r: float) -> float:
        """Radial shear (kN/m) from equilibrium of the plate inside radius r."""
        return self._Q(r)

    _Q = None  # set after construction


def _mesh(R: float, Rr: float) -> list[float]:
    pts = set()
    def seg(a: float, b: float, h: float):
        n = max(1, math.ceil((b - a) / h - 1e-9))
        for i in range(n + 1):
            pts.add(round(a + (b - a) * i / n, 9))
    band = 4.0
    lo, hi = max(0.0, R - band), min(Rr, R + band)
    seg(0.0, lo, 0.25)
    seg(lo, R, 0.05)
    if Rr > R:
        seg(R, hi, 0.05)
        seg(hi, Rr, 0.1)
    return sorted(pts)


def _solve_banded(K: list[list[float]], f: list[float], bw: int) -> list[float]:
    n = len(f)
    A = [row[:] for row in K]
    b = f[:]
    for i in range(n):
        piv = A[i][i]
        if piv <= 0:
            raise ArithmeticError("Raft stiffness matrix not positive definite")
        for j in range(i + 1, min(n, i + bw + 1)):
            m = A[j][i] / piv
            if m == 0.0:
                continue
            for c in range(i, min(n, i + bw + 1)):
                A[j][c] -= m * A[i][c]
            b[j] -= m * b[i]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        s = b[i] - sum(A[i][c] * x[c] for c in range(i + 1, min(n, i + bw + 1)))
        x[i] = s / A[i][i]
    return x


def solve(m: WinklerRaft) -> Result:
    if not 0 < m.R <= m.Rr or m.t <= 0 or m.k <= 0 or m.E <= 0:
        raise ValueError("Raft model needs 0 < R <= Rr and positive t, E, k")
    nodes = _mesh(m.R, m.Rr)
    nn = len(nodes)
    ndof = 2 * nn
    bw = 3
    K = [[0.0] * ndof for _ in range(ndof)]
    f = [0.0] * ndof
    D = m.D
    for e in range(nn - 1):
        r1, r2 = nodes[e], nodes[e + 1]
        h = r2 - r1
        idx = [2 * e, 2 * e + 1, 2 * e + 2, 2 * e + 3]
        pe = m.w if r2 <= m.R + 1e-9 else 0.0
        for g, wg in _G:
            xi = 0.5 * (g + 1)
            r = r1 + xi * h
            jac = 0.5 * h * wg * 2 * math.pi * r
            N, dN, d2N = _shape(xi, h)
            kr, kt = d2N, [x / r for x in dN]
            for a in range(4):
                f[idx[a]] += pe * N[a] * jac
                for b_ in range(4):
                    bend = D * (kr[a] * kr[b_] + kt[a] * kt[b_] + m.nu * (kr[a] * kt[b_] + kt[a] * kr[b_]))
                    K[idx[a]][idx[b_]] += (bend + m.k * N[a] * N[b_]) * jac
    iR = min(range(nn), key=lambda i: abs(nodes[i] - m.R))
    f[2 * iR] += m.P * 2 * math.pi * m.R
    # symmetry: slope zero at the centre
    K[1] = [0.0] * ndof
    for i in range(ndof):
        K[i][1] = 0.0
    K[1][1] = 1.0
    f[1] = 0.0
    u = _solve_banded(K, f, bw)
    # moments at element mid-points and ends
    rs, ws, Mrs, Mts = [], [], [], []
    for e in range(nn - 1):
        r1, r2 = nodes[e], nodes[e + 1]
        h = r2 - r1
        ue = u[2 * e: 2 * e + 4]
        for xi in (0.0, 0.5, 1.0):
            r = max(r1 + xi * h, 1e-6)
            N, dN, d2N = _shape(xi, h)
            w = sum(N[a] * ue[a] for a in range(4))
            w1 = sum(dN[a] * ue[a] for a in range(4))
            w2 = sum(d2N[a] * ue[a] for a in range(4))
            if r < 1e-3:
                w1r = w2          # limit w'/r -> w'' at the centre
            else:
                w1r = w1 / r
            rs.append(r)
            ws.append(w)
            Mrs.append(-D * (w2 + m.nu * w1r))
            Mts.append(-D * (w1r + m.nu * w2))
    pos = max(range(len(rs)), key=lambda i: max(Mrs[i], Mts[i]))
    neg = min(range(len(rs)), key=lambda i: min(Mrs[i], Mts[i]))
    wn = [u[2 * i] for i in range(nn)]
    beta = (m.k / (4 * D)) ** 0.25
    res = Result(rs, ws, Mrs, Mts, max(Mrs[pos], Mts[pos], 0.0), rs[pos],
                 max(-min(Mrs[neg], Mts[neg]), 0.0), rs[neg],
                 m.k * max(wn) + m.self_kPa, m.k * min(wn) + m.self_kPa, beta)

    def seg_force(e: int, upto: float) -> float:
        """Net downward force (applied minus soil) on element e from its start to radius `upto`."""
        r1, r2 = nodes[e], nodes[e + 1]
        h, he = r2 - r1, upto - r1
        ue = u[2 * e: 2 * e + 4]
        pe = m.w if r2 <= m.R + 1e-9 else 0.0
        tot = 0.0
        for g, wg in _G:
            rr = r1 + 0.5 * (g + 1) * he
            N, _, _ = _shape((rr - r1) / h, h)
            wv = N[0] * ue[0] + N[1] * ue[1] + N[2] * ue[2] + N[3] * ue[3]
            tot += (pe - m.k * wv) * 0.5 * he * wg * 2 * math.pi * rr
        return tot

    cum = [0.0]
    for e in range(nn - 1):
        cum.append(cum[-1] + seg_force(e, nodes[e + 1]))

    def Q(r: float) -> float:
        """Radial shear: net downward force inside r (applied minus soil reaction) per unit circumference."""
        import bisect
        e = min(max(bisect.bisect_right(nodes, r) - 1, 0), nn - 2)
        tot = cum[e] + seg_force(e, min(r, nodes[e + 1]))
        if r > m.R:
            tot += m.P * 2 * math.pi * m.R
        return tot / (2 * math.pi * r)

    object.__setattr__(res, "_Q", Q)
    return res
