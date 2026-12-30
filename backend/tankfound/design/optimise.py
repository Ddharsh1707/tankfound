"""Phase 8 - constrained optimisation of the ringwall design.

Only allowed design variables change, inside the engineer's limits
(meta.limits) and schema bounds. Soil data, vendor loads, materials and
acceptance criteria are frozen.

Method (deterministic, exhaustive on a grid, no gradient):
  for each wall thickness t and footing thickness D on a 0.05/0.1 m grid
      find the narrowest footing width b (outward growth) for which every
      geometry-governed check passes; cost rises with b, so the narrowest is best
      then size reinforcement and anchors for that geometry at least cost
      verify with a full run of every check
  rank all verified candidates by the objective
Checks governed by the ground (tank pad bearing, settlement, SBC basis,
sliding) cannot be fixed by these variables; they are reported separately.
"""
from __future__ import annotations

import math
from typing import Optional

from ..core.result import CheckResult, Status
from .run import DesignInput, FieldValue, quantities, run_checks, validate_inputs
from .schema import BAR_DIAS, FIELD_BY_KEY, SPACINGS
from .suggest import SUGGESTED_SOURCE, _limit, _val, allowed

GROUND = ("BRG-PAD", "SET-", "BRG-SBC", "SEIS-SLIDE", "WIND-SLIDE", "PILE-SET")
GEOMETRY = ("BRG-RW", "UPL-", "OVT-", "FTG-SHEAR", "RW-TENSION")

RATE_KEYS = {"RCC total": "rate_rcc", "PCC below footing": "rate_pcc", "Excavation": "rate_excavation",
             "Backfill to FGL": "rate_backfill", "Reinforcement total": "rate_steel", "Piles": "rate_pile",
             "Ground improvement": "rate_improve"}


def improved_volume(inp: DesignInput) -> Optional[float]:
    """Volume of treated ground (m3) when the design rests on improved ground: the improved zone of the
    geometry model (a cylinder 1 m beyond the outer edge of the foundation, down to the bottom of the
    compressible layers or D/3)."""
    fv = inp.values.get("sbc_basis")
    if fv is None or str(fv.value or "") != "improved":
        return None
    from .geometry import geometry
    try:
        im = (geometry(inp).get("ground") or {}).get("improved")
    except Exception:
        return None
    if not im:
        return None
    return math.pi * im["r"] ** 2 * (im["y1"] - im["y0"])


def _rc(inp: DesignInput) -> list[CheckResult]:
    """Checks the design variables control (ground checks skipped during the search)."""
    return run_checks(inp, skip=GROUND)


def _set(inp: DesignInput, changes: dict[str, float]) -> DesignInput:
    new = inp.model_copy(deep=True)
    for k, v in changes.items():
        new.values[k] = FieldValue(value=round(v, 6), verified=False, source=SUGGESTED_SOURCE)
    return new


def _by_id(checks: list[CheckResult]) -> dict[str, CheckResult]:
    return {c.check_id: c for c in checks}


# Safety reserve asked for by the user ("safest and affordable"): when set (e.g. 0.85 for a 15 % reserve), a check that
# passes but uses more than this share of its limit is treated as not good enough, so the search sizes every part with
# that reserve. None = the code limit itself (the normal design).
import contextvars
RESERVE_CAP: contextvars.ContextVar = contextvars.ContextVar("reserve_cap", default=None)
# strength, bearing and settlement checks take the reserve; uplift, overturning and sliding are already factors of
# safety on their own (fs_uplift, fs_overturning, mu) and keep their required values
RESERVE_PREFIXES = ("BRG-RW", "BRG-PAD", "RAFT", "FTG", "RW-", "ANCH-SEISMIC", "ANCH-WIND", "ANCH-CONC", "ANCH-PULL",
                    "ANCH-SHEAR", "ANCH-INT", "SET-", "PILE")


def over_reserve(c: CheckResult, cap: Optional[float] = None) -> bool:
    cap = RESERVE_CAP.get() if cap is None else cap
    if cap is None or c.status is not Status.PASS or not c.check_id.startswith(RESERVE_PREFIXES):
        return False
    u = c.utilisation
    return u is not None and u > cap + 1e-9


def blocking(c: CheckResult) -> bool:
    """FAIL, or a check that could not be evaluated because of an error. A check that is
    NOT_CHECKED only because it is not applicable or needs a field test does not block.
    With a safety reserve set, a pass that uses more than the reserved share of its limit also blocks."""
    if c.status is Status.FAIL or over_reserve(c):
        return True
    return c.status is Status.NOT_CHECKED and any(m.startswith("error:") for m in c.missing_inputs)


def _fails(checks: list[CheckResult], prefixes: tuple[str, ...]) -> list[CheckResult]:
    # an empty prefix tuple means every check (str.startswith(()) is always False)
    return [c for c in checks if blocking(c) and (not prefixes or c.check_id.startswith(prefixes))]


def cost(inp: DesignInput, objective: str) -> tuple[Optional[float], dict]:
    q = quantities(inp, validate_inputs(inp))
    items = {l["item"]: l["quantity"] for l in q["lines"]}
    zeroed: dict[str, float] = {}
    while not items and objective == "concrete" and q["missing"] and set(q["missing"]) <= {"work_space", "lap_percent"}:
        # concrete volume does not depend on working space or laps: measure it with them at zero
        zeroed.update({k: 0.0 for k in q["missing"]})
        q = quantities(_set(inp, zeroed), validate_inputs(inp))
        items = {l["item"]: l["quantity"] for l in q["lines"] if l["item"].startswith(("RCC", "Piles"))}
    if not items:
        return None, {"missing": q["missing"]}
    n = _val(inp, "n_anchors") or 0
    vi = improved_volume(inp)
    if vi:
        items["Ground improvement"] = vi
    if objective == "cost":
        total, parts, unpriced = 0.0, {}, []
        for item, key in RATE_KEYS.items():
            if item not in items or not items[item]:
                continue
            r = _val(inp, key)
            if r is None:
                unpriced.append(item)
                continue
            parts[item] = items[item] * r
            total += parts[item]
        if n:
            ra = _val(inp, "rate_anchor")
            if ra is None:
                unpriced.append("Anchor bolts")
            else:
                parts["Anchor bolts"] = n * ra
                total += parts["Anchor bolts"]
        if not parts:
            return None, {"missing": [RATE_KEYS[i] for i in unpriced if i in RATE_KEYS] or ["rate_rcc"]}
        return total, {"breakdown": parts, "quantities": items, "unpriced": unpriced}
    key = {"concrete": "RCC total", "steel": "Reinforcement total", "excavation": "Excavation"}[objective]
    return items.get(key), {"quantities": items}


def _grid(lo: float, hi: float, step: float) -> list[float]:
    n = int(math.floor((hi - lo) / step + 1e-9))
    return [round(lo + i * step, 4) for i in range(n + 1)]


def _cheapest_mesh(need: float, dmax: float, smin: float) -> Optional[tuple[float, float]]:
    """Bar (dia, spacing) per metre with the least area >= need."""
    best = None
    for d in BAR_DIAS:
        if d > dmax + 1e-9:
            continue
        for s in SPACINGS:
            if s < smin - 1e-9:
                continue
            a = 1000.0 / s * math.pi * d * d / 4
            if a >= need - 1e-9 and (best is None or a < best[0] or (abs(a - best[0]) < 1e-6 and s > best[2])):
                best = (a, d, s)
    return (best[1], best[2]) if best else None


def embed_fit(inp: DesignInput) -> Optional[float]:
    """Deepest anchor embedment (0.1 m steps) that fits the concrete below the anchor less cover and 50 mm."""
    if (_val(inp, "n_anchors") or 0) <= 0:
        return None
    m = inp.meta.method
    if m in ("raft", "piled_raft"):
        depth = _val(inp, "raft_t")
    elif m in ("ringwall", "piled_ringwall"):
        depth = _val(inp, "wall_h")
    elif m == "ringwall_strip":
        wh, fd = _val(inp, "wall_h"), _val(inp, "footing_D")
        depth = None if None in (wh, fd) else wh + fd
    else:
        return None
    cov = _val(inp, "cover")
    if depth is None or cov is None:
        return None
    return math.floor((depth * 1000 - cov - 50) / 100 + 1e-9) / 10



def _anchors_needed(inp: DesignInput, ids_: tuple[str, ...]) -> Optional[int]:
    """Least anchor count (multiple of 4, at least 8) passing the given checks, None if none within the limit."""
    for n in range(8, int(_limit(inp, "n_anchors", "max", 160.0)) + 1, 4):
        r = _by_id(_rc(_set(inp, {"n_anchors": float(n)})))
        if all(r[k].numeric_pass is not False and not over_reserve(r[k]) for k in ids_ if k in r):
            return n
    return None


def _wall_for_anchor_shear(inp: DesignInput, notes: list[str]) -> DesignInput:
    """When wind on the empty tank makes the anchors carry shear and concrete breakout toward the outer face governs
    (ACI 318 17.7.2), a thicker wall moves that face out (edge distance ca1 grows with t/2) and breakout rises with
    ca1^1.5. Thicken the wall in 50 mm steps until shear no longer needs more anchors than tension does."""
    m = inp.meta.method
    if m not in ("ringwall", "ringwall_strip", "piled_ringwall") or (_val(inp, "n_anchors") or 0) <= 0:
        return inp
    if not allowed(inp, "wall_t"):
        return inp
    r = _by_id(_rc(inp))
    sh = r.get("ANCH-SHEAR")
    if sh is None or sh.numeric_pass is not False:
        return inp
    n_t = (_anchors_needed(inp, ("ANCH-SEISMIC", "ANCH-WIND")) or 8) if allowed(inp, "n_anchors") \
        else int(_val(inp, "n_anchors"))
    t0 = _val(inp, "wall_t")
    hi = _limit(inp, "wall_t", "max", FIELD_BY_KEY["wall_t"].bounds[1])
    t = t0
    while t <= hi + 1e-9:
        cand = _set(inp, {"wall_t": round(t, 3), "n_anchors": float(n_t)})
        rr = _by_id(_rc(cand))
        if all(rr[k].numeric_pass is not False and not over_reserve(rr[k])
               for k in ("ANCH-SHEAR", "WIND-SLIDE") if k in rr):
            if t > t0 + 1e-9:
                notes.append(f"Ringwall thickened from {t0:.2f} m to {t:.2f} m so anchor shear (concrete breakout "
                             f"toward the outer face) does not need more anchors than tension")
            return _set(inp, {"wall_t": round(t, 3)})
        t += 0.05
    return inp

def size_reinforcement(inp: DesignInput) -> tuple[DesignInput, list[str]]:
    """Least-steel bar choices and least anchors for the current geometry."""
    notes: list[str] = []
    cur = _wall_for_anchor_shear(inp, notes)
    ids = _by_id(_rc(cur))
    ch: dict[str, float] = {}
    f = ids.get("FTG-FLEX")
    if f and f.demand is not None and allowed(cur, "spacing") and allowed(cur, "bar_dia"):
        m = _cheapest_mesh(f.demand / (RESERVE_CAP.get() or 1.0), _limit(cur, "bar_dia", "max", 32.0), _limit(cur, "spacing", "min", 75.0))
        if m:
            ch.update({"bar_dia": m[0], "spacing": m[1]})
        else:
            notes.append("No footing mesh within limits carries the moment")
    h = ids.get("RW-HOOP")
    if h and h.demand is not None and allowed(cur, "hoop_bar_count"):
        best = None
        # constructability: hoop bars on each face between 100 and 300 mm apart over the wall height
        clear = (_val(cur, "wall_h") or 0) - 2 * (_val(cur, "cover") or 0) / 1000
        n_max_face = int(clear / 0.100) + 1 if clear > 0 else 2
        n_min_face = max(2, math.ceil(clear / 0.300) + 1) if clear > 0 else 2
        for d in BAR_DIAS:
            if d > _limit(cur, "hoop_bar_dia", "max", 32.0) + 1e-9 or (not allowed(cur, "hoop_bar_dia") and d != _val(cur, "hoop_bar_dia")):
                continue
            a = math.pi * d * d / 4
            per_face = max(n_min_face, math.ceil(h.demand / (RESERVE_CAP.get() or 1.0) / a / 2))
            n = 2 * per_face
            if per_face <= n_max_face and n <= _limit(cur, "hoop_bar_count", "max", 400.0) and (best is None or n * a < best[0]):
                best = (n * a, d, n)
        if best:
            ch.update({"hoop_bar_dia": best[1], "hoop_bar_count": float(best[2])})
        else:
            notes.append("No hoop arrangement within limits")
    v = ids.get("RW-VERT")
    if v and v.demand is not None and allowed(cur, "vert_spacing"):
        m = _cheapest_mesh(v.demand / (RESERVE_CAP.get() or 1.0) / 2, _limit(cur, "vert_bar_dia", "max", 25.0), _limit(cur, "vert_spacing", "min", 100.0))
        if m:
            ch.update({"vert_bar_dia": m[0], "vert_spacing": m[1]})
    # ring bending (RW-RING): circumferential bars at the footing bottom, least steel across the footing width,
    # spacing within IS 456 26.3.3(b) min(3d, 300 mm) and a clear gap of at least one bar diameter
    rr = ids.get("RW-RING")
    if rr and rr.demand is not None and allowed(cur, "dist_spacing") and allowed(cur, "dist_bar_dia") \
            and any(st.symbol == "As,prov" and "footing" in st.name for st in rr.steps):
        b = (_val(cur, "footing_b") or 0) * 1000
        Dmm = (_val(cur, "footing_D") or 0) * 1000
        cov = _val(cur, "cover") or 50.0
        need = rr.demand / (RESERVE_CAP.get() or 1.0)
        best = None
        for d in BAR_DIAS:
            if d > _limit(cur, "dist_bar_dia", "max", 32.0) + 1e-9:
                continue
            for sp in (300.0, 250.0, 200.0, 175.0, 150.0, 125.0, 100.0, 75.0):
                if sp < _limit(cur, "dist_spacing", "min", 75.0) - 1e-9 or sp > min(3 * (Dmm - cov - d / 2), 300.0) + 1e-9 \
                        or sp - d < d:
                    continue
                n = math.floor(max(b - 2 * cov - d, 0) / sp) + 1
                area = n * math.pi * d * d / 4
                if area >= need and (best is None or area < best[0] - 1e-6):
                    best = (area, d, sp)
        if best:
            ch.update({"dist_bar_dia": best[1], "dist_spacing": best[2]})
        else:
            notes.append("No footing circumferential bars within limits carry the ring bending; centre the footing "
                         "under the load or deepen the ring")
    # anchors: least count (multiple of 4) meeting steel tension in both cases and, when friction cannot hold the
    # empty tank (coastal wind), anchor shear, tension + shear interaction and wind sliding. The bolt size is the
    # vendor's and is not changed.
    ANCH_IDS = ("ANCH-SEISMIC", "ANCH-WIND", "ANCH-SHEAR", "WIND-SLIDE")
    if (_val(cur, "n_anchors") or 0) > 0 and not allowed(cur, "n_anchors"):
        # the count is the standard: size the bolt (standard metric sizes) when the engineer allowed it, tension
        # first, then shear and wind sliding if a larger bolt helps them
        if cur.meta.limits.get("anchor_dia", {}).get("allowed") is True:
            from .standards import BOLT_SIZES
            cur2 = _set(cur, ch)
            n_std = int(_val(cur, "n_anchors"))
            d0 = _val(cur, "anchor_dia") or 0.0
            lo = _limit(cur, "anchor_dia", "min", 24.0)
            hi = _limit(cur, "anchor_dia", "max", 64.0)
            sizes = [d for d in BOLT_SIZES if lo - 1e-9 <= d <= hi + 1e-9 and d >= d0 - 1e-9] or [d0]

            def first(ids_):
                for d in sizes:
                    r = _by_id(_rc(_set(cur2, {"anchor_dia": d})))
                    if all(r[k].numeric_pass is not False and not over_reserve(r[k]) for k in ids_ if k in r):
                        return d
                return None
            dt = first(("ANCH-SEISMIC", "ANCH-WIND"))
            if dt is None:
                notes.append(f"Anchor tension cannot pass with the standard {n_std} bolts up to M{hi:g} (E250 bolts): "
                             "a higher bolt grade from the tank vendor, or unlocking the bolt count, is needed")
                dt = sizes[-1]
            ds = first(ANCH_IDS)
            d = ds if ds is not None and ds > dt else dt
            if ds is None:
                notes.append(f"Anchor shear / wind sliding cannot pass with the standard {n_std} bolts up to "
                             f"M{hi:g}: anchor reinforcement round the bolts or shear lugs are needed")
            if abs(d - d0) > 1e-9:
                ch["anchor_dia"] = d
                notes.append(f"Anchor bolts kept at the standard {n_std}; bolt size M{d0:g} -> M{d:g} "
                             "(confirm with the tank vendor)")
        else:
            notes.append("Anchor bolt count and size are fixed; anchor checks are reported as they are")
    if (_val(cur, "n_anchors") or 0) > 0 and allowed(cur, "n_anchors"):
        cur2 = _set(cur, ch)
        for n in range(8, int(_limit(cur, "n_anchors", "max", 160.0)) + 1, 4):
            t = _set(cur2, {"n_anchors": float(n)})
            r = _by_id(_rc(t))
            if all(r[k].numeric_pass is not False and not over_reserve(r[k]) for k in ANCH_IDS if k in r):
                ch["n_anchors"] = float(n)
                break
        else:
            notes.append("Anchor tension/shear cannot pass within the anchor-count limit; a larger bolt from the "
                         "tank vendor is needed")
    cur = _set(cur, ch) if ch else cur
    # anchor concrete: more bars next to anchors, then embedment; pull-out: larger plate
    conc_seq = ("anchor_embedment", "raft_proj") if inp.meta.method in ("raft", "piled_raft") else \
        ("vert_spacing", "vert_bar_dia", "anchor_embedment")
    for cid, seq in (("ANCH-CONC", conc_seq), ("ANCH-PULL", ("anchor_abrg",))):
        for _ in range(40):
            r = _by_id(_rc(cur)).get(cid)
            if r is None or (r.numeric_pass is not False and not over_reserve(r)):
                break
            moved = False
            for var in seq:
                if not allowed(cur, var):
                    continue
                x = _val(cur, var)
                if x is None:
                    continue
                if var == "vert_spacing":
                    smaller = [s for s in SPACINGS if s < x - 1e-9 and s >= _limit(cur, var, "min", 100.0) - 1e-9]
                    if smaller:
                        cur = _set(cur, {var: max(smaller)}); moved = True; break
                elif var == "vert_bar_dia":
                    bigger = [d for d in BAR_DIAS if d > x + 1e-9 and d <= _limit(cur, var, "max", 25.0) + 1e-9]
                    if bigger:
                        cur = _set(cur, {var: min(bigger)}); moved = True; break
                else:
                    fd = FIELD_BY_KEY[var]
                    hi = min(fd.bounds[1], _limit(cur, var, "max", fd.bounds[1]))
                    if var == "anchor_embedment" and embed_fit(cur) is not None:
                        hi = min(hi, embed_fit(cur))
                    if x + fd.step <= hi + 1e-9:
                        cur = _set(cur, {var: x + fd.step}); moved = True; break
            if not moved:
                notes.append(f"{cid} cannot pass within limits")
                break
    # tension + shear interaction depends on the anchor reinforcement sized above: add anchors (or, with the count
    # fixed, a larger standard bolt) only if it still fails
    if (_val(cur, "n_anchors") or 0) > 0 and not allowed(cur, "n_anchors") \
            and cur.meta.limits.get("anchor_dia", {}).get("allowed") is True:
        from .standards import BOLT_SIZES
        for d in BOLT_SIZES:
            r = _by_id(_rc(cur)).get("ANCH-INT")
            if r is None or (r.numeric_pass is not False and not over_reserve(r)):
                break
            if d > (_val(cur, "anchor_dia") or 0) + 1e-9 and d <= _limit(cur, "anchor_dia", "max", 64.0) + 1e-9:
                cur = _set(cur, {"anchor_dia": d})
    if (_val(cur, "n_anchors") or 0) > 0 and allowed(cur, "n_anchors"):
        for _ in range(40):
            r = _by_id(_rc(cur)).get("ANCH-INT")
            if r is None or (r.numeric_pass is not False and not over_reserve(r)):
                break
            n = (_val(cur, "n_anchors") or 0) + 4
            if n > _limit(cur, "n_anchors", "max", 160.0) + 1e-9:
                notes.append("ANCH-INT cannot pass within the anchor-count limit")
                break
            cur = _set(cur, {"n_anchors": float(n)})
    return cur, notes


MESH_FOR = {"RAFT-FLEX-BOT": ("raft_bot_dia", "raft_bot_spacing"), "RAFT-FLAT-BOT": ("raft_bot_dia", "raft_bot_spacing"),
            "RAFT-FLEX-TOP": ("raft_top_dia", "raft_top_spacing"), "RAFT-FLAT-TOP": ("raft_top_dia", "raft_top_spacing")}
BARS_FOR = {"RB-FLEX-SUPPORT": ("beam_top_dia", "beam_top_n"), "RB-FLEX-SPAN": ("beam_bot_dia", "beam_bot_n")}


GEOMETRY_M = ("BRG-RW", "RAFT-BRG", "RAFT-ECC", "RAFT-SHEAR", "RAFT-PUNCH", "PILE-COMP", "PILE-TENSION", "PILE-LAT",
              "UPL-", "OVT-", "RB-SHEAR-MAX", "RW-TENSION")


def size_method_steel_meshes(inp: DesignInput) -> tuple[DesignInput, list[str]]:
    """Least steel for raft meshes, ring-beam bars and stirrups, then hoops, verticals and anchors."""
    cur, notes = inp, []
    fit = embed_fit(cur)
    hef = _val(cur, "anchor_embedment")
    if allowed(cur, "anchor_embedment") and fit is not None and hef is not None and hef > fit \
            and fit >= FIELD_BY_KEY["anchor_embedment"].bounds[0]:
        cur = _set(cur, {"anchor_embedment": fit})
    for _ in range(2):          # demand depends slightly on the bar size (effective depth): two passes
        ids = _by_id(_rc(cur))
        ch: dict[str, float] = {}
        for cid, (dk, sk) in MESH_FOR.items():
            c = ids.get(cid)
            if c is None or c.demand is None or c.unit != "mm2/m" or not (allowed(cur, dk) and allowed(cur, sk)):
                continue
            m = _cheapest_mesh(c.demand / (RESERVE_CAP.get() or 1.0), _limit(cur, dk, "max", 32.0), _limit(cur, sk, "min", 100.0))
            if m:
                ch.update({dk: m[0], sk: m[1]})
            else:
                notes.append(f"No mesh within limits for {cid}")
        for cid, (dk, nk) in BARS_FOR.items():
            c = ids.get(cid)
            if c is None or c.demand is None or c.unit != "mm2" or not allowed(cur, nk):
                continue
            best = None
            for d in BAR_DIAS:
                if d < 12 or d > _limit(cur, dk, "max", 32.0) + 1e-9 or (not allowed(cur, dk) and d != _val(cur, dk)):
                    continue
                a = math.pi * d * d / 4
                n = max(2, 2 * math.ceil(c.demand / (RESERVE_CAP.get() or 1.0) / a / 2))
                if n <= _limit(cur, nk, "max", 60.0) and (best is None or n * a < best[0]):
                    best = (n * a, d, n)
            if best:
                ch.update({dk: best[1], nk: float(best[2])})
        c = ids.get("RB-SHEAR")
        if c is not None and c.demand is not None and allowed(cur, "stirrup_spacing"):
            legs, sd = _val(cur, "stirrup_legs"), _val(cur, "stirrup_dia")
            if legs and sd:
                ok = [s for s in SPACINGS if s >= _limit(cur, "stirrup_spacing", "min", 100.0) - 1e-9
                      and legs * math.pi * sd * sd / 4 / s >= c.demand / (RESERVE_CAP.get() or 1.0) - 1e-12 and s <= 300]
                if ok:
                    ch["stirrup_spacing"] = max(ok)
        cur = _set(cur, ch) if ch else cur
    return cur, notes


def size_method_steel(inp: DesignInput) -> tuple[DesignInput, list[str]]:
    """Least steel for raft meshes, ring-beam bars and stirrups, then hoops, verticals and anchors."""
    cur, notes = inp, []
    fit = embed_fit(cur)
    hef = _val(cur, "anchor_embedment")
    if allowed(cur, "anchor_embedment") and fit is not None and hef is not None and hef > fit \
            and fit >= FIELD_BY_KEY["anchor_embedment"].bounds[0]:
        cur = _set(cur, {"anchor_embedment": fit})
    for _ in range(2):          # demand depends slightly on the bar size (effective depth): two passes
        ids = _by_id(_rc(cur))
        ch: dict[str, float] = {}
        for cid, (dk, sk) in MESH_FOR.items():
            c = ids.get(cid)
            if c is None or c.demand is None or c.unit != "mm2/m" or not (allowed(cur, dk) and allowed(cur, sk)):
                continue
            m = _cheapest_mesh(c.demand / (RESERVE_CAP.get() or 1.0), _limit(cur, dk, "max", 32.0), _limit(cur, sk, "min", 100.0))
            if m:
                ch.update({dk: m[0], sk: m[1]})
            else:
                notes.append(f"No mesh within limits for {cid}")
        for cid, (dk, nk) in BARS_FOR.items():
            c = ids.get(cid)
            if c is None or c.demand is None or c.unit != "mm2" or not allowed(cur, nk):
                continue
            best = None
            for d in BAR_DIAS:
                if d < 12 or d > _limit(cur, dk, "max", 32.0) + 1e-9 or (not allowed(cur, dk) and d != _val(cur, dk)):
                    continue
                a = math.pi * d * d / 4
                n = max(2, 2 * math.ceil(c.demand / (RESERVE_CAP.get() or 1.0) / a / 2))
                if n <= _limit(cur, nk, "max", 60.0) and (best is None or n * a < best[0]):
                    best = (n * a, d, n)
            if best:
                ch.update({dk: best[1], nk: float(best[2])})
        c = ids.get("RB-SHEAR")
        if c is not None and c.demand is not None and allowed(cur, "stirrup_spacing"):
            legs, sd = _val(cur, "stirrup_legs"), _val(cur, "stirrup_dia")
            if legs and sd:
                ok = [s for s in SPACINGS if s >= _limit(cur, "stirrup_spacing", "min", 100.0) - 1e-9
                      and legs * math.pi * sd * sd / 4 / s >= c.demand / (RESERVE_CAP.get() or 1.0) - 1e-12 and s <= 300]
                if ok:
                    ch["stirrup_spacing"] = max(ok)
        cur = _set(cur, ch) if ch else cur
    before = _val(cur, "raft_proj")
    cur, more = size_reinforcement(cur)
    if _val(cur, "raft_proj") != before:      # anchors widened the raft: re-size the meshes once more
        cur, again = size_method_steel_meshes(cur)
        notes += again
    return cur, notes + more


METHOD_GRID = {
    # (outer variable, its start, step), (inner variable, start, step, direction); the inner loop stops at the
    # first passing value because cost rises along it
    "ringwall": (("wall_t", 0.3, 0.1), None),
    "raft": (("raft_t", 0.3, 0.1), ("raft_proj", 0.3, 0.1, +1)),
    "piled_ringwall": (("wall_t", 0.4, 0.1), ("n_piles", 8, 4, +1)),
    "piled_raft": (("raft_t", 0.4, 0.1), ("pile_spacing", None, 0.1, -1)),
}


def optimise_method(inp: DesignInput, objective: str) -> dict:
    m = inp.meta.method
    if m not in METHOD_GRID:
        return {"feasible": False, "objective": objective,
                "message": "The optimiser has no design variables for an engineer-defined method."}
    (ov, olo, ostep), inner = METHOD_GRID[m]

    def values(var: str, lo: Optional[float], step: float, direction: int = +1) -> list[float]:
        cur = _val(inp, var)
        if cur is None:
            return []
        if not allowed(inp, var):
            return [cur]
        fd = FIELD_BY_KEY[var]
        hi = min(fd.bounds[1], _limit(inp, var, "max", fd.bounds[1]))
        lo2 = max(fd.bounds[0], _limit(inp, var, "min", fd.bounds[0]) if lo is None else lo)
        if direction < 0:
            hi = min(fd.bounds[1], _limit(inp, var, "max", fd.bounds[1]))
            return list(reversed(_grid(lo2, hi, step)))
        return _grid(lo2, hi, step) if hi >= lo2 else [cur]

    outer_vals = values(ov, olo, ostep)
    inner_vals = values(inner[0], inner[1], inner[2], inner[3]) if inner else [None]
    if not outer_vals or (inner and not inner_vals):
        return {"feasible": False, "objective": objective, "message": "Foundation geometry inputs are incomplete"}
    candidates, ground_fails, explored = [], None, 0
    worse_in_a_row = 0
    for x in outer_vals:
        if worse_in_a_row >= 2:
            break                        # cost has risen for two outer steps in a row: thicker / more is dearer
        best_before = min((c["objective_value"] for c in candidates), default=None)
        found_here = None
        for y in inner_vals:
            ch = {ov: x}
            if inner:
                ch[inner[0]] = y
            trial = _set(inp, ch)
            explored += 1
            checks = run_checks(trial) if ground_fails is None else _rc(trial)
            if ground_fails is None:
                ground_fails = [{"check_id": c.check_id, "name": c.name} for c in _fails(checks, GROUND)]
            if _fails(checks, GEOMETRY_M):
                continue                 # steel cannot fix this; the next (larger) value may
            sized, notes = size_method_steel(trial)
            final = _rc(sized)
            bad = [c for c in _fails(final, ()) if not c.check_id.startswith(GROUND)]
            if not bad:
                c, info = cost(sized, objective)
                if c is not None:
                    candidates.append({"objective_value": c, "input": sized, "info": info, "notes": notes,
                                       "vars": ch})
                    found_here = c
                break
        if found_here is not None and best_before is not None:
            worse_in_a_row = worse_in_a_row + 1 if found_here > best_before else 0
    if not candidates:
        return {"feasible": False, "objective": objective, "explored": explored,
                "message": "No combination of the allowed design variables within your limits passes every "
                           "check that the foundation controls.",
                "ground_failures": ground_fails or []}
    candidates.sort(key=lambda c: c["objective_value"])
    best = candidates[0]
    final = run_checks(best["input"])
    changes = {k: {"from": _val(inp, k), "to": _val(best["input"], k)} for k in best["input"].values
               if _val(inp, k) != _val(best["input"], k)}
    return {
        "feasible": True, "objective": objective, "explored": explored, "candidates": len(candidates),
        "best_value": best["objective_value"], "baseline_value": cost(inp, objective)[0], "changes": changes,
        "breakdown": best["info"].get("breakdown"), "quantities": best["info"].get("quantities"),
        "unpriced": best["info"].get("unpriced") or [],
        "notes": best["notes"], "input": best["input"].model_dump(),
        "ranking": [{**c["vars"], "value": c["objective_value"]} for c in candidates[:10]],
        "ground_failures": [{"check_id": c.check_id, "name": c.name} for c in _fails(final, GROUND)],
        "all_other_checks_pass": not [c for c in _fails(final, ()) if not c.check_id.startswith(GROUND)],
    }


def optimise(inp: DesignInput, objective: str = "cost", t_step: float = 0.1, d_step: float = 0.1,
             b_step: float = 0.05) -> dict:
    if objective == "cost" and cost(inp, "cost")[0] is None:
        objective = "concrete"
    if inp.meta.method != "ringwall_strip":
        return optimise_method(inp, objective)
    t0, D0, b0 = _val(inp, "wall_t"), _val(inp, "footing_D"), _val(inp, "footing_b")
    inner0, wh0, hs0 = _val(inp, "inner_proj"), _val(inp, "wall_h"), _val(inp, "soil_over_footing")
    if None in (t0, D0, b0, inner0, wh0, hs0):
        return {"feasible": False, "message": "Foundation geometry inputs are incomplete", "objective": objective}

    def rng(var: str, cur: float, lo: float, step: float) -> list[float]:
        if not allowed(inp, var):
            return [cur]
        fd = FIELD_BY_KEY[var]
        hi = min(fd.bounds[1], _limit(inp, var, "max", fd.bounds[1]))
        lo = max(lo, fd.bounds[0], _limit(inp, var, "min", lo))
        return _grid(lo, hi, step) if hi >= lo else [cur]

    t_vals = rng("wall_t", t0, 0.3, t_step)
    d_vals = rng("footing_D", D0, 0.3, d_step)
    b_hi = min(FIELD_BY_KEY["footing_b"].bounds[1], _limit(inp, "footing_b", "max", 8.0)) if allowed(inp, "footing_b") else b0
    candidates, ground_fails, explored = [], None, 0
    for t in t_vals:
        inner = inner0 - (t - t0) / 2
        if inner < 0:
            continue
        for D in d_vals:
            wall_h = wh0 + (D0 - D)          # top of wall and founding level fixed
            if wall_h <= 0.2:
                continue
            soil = max(hs0 + (D0 - D), 0.0)
            b_lo = t + inner                 # zero outer projection
            b_vals = _grid(round(math.ceil(b_lo / b_step) * b_step, 4), b_hi, b_step) if allowed(inp, "footing_b") else [b0]
            for b in b_vals:
                if b < t + inner - 1e-9:
                    continue
                trial = _set(inp, {"wall_t": t, "inner_proj": inner, "footing_D": D, "wall_h": wall_h,
                                   "soil_over_footing": soil, "footing_b": b})
                explored += 1
                checks = run_checks(trial)
                if ground_fails is None:
                    ground_fails = [{"check_id": c.check_id, "name": c.name} for c in _fails(checks, GROUND)]
                if _fails(checks, GEOMETRY):
                    continue                 # wider footing may still help
                sized, notes = size_reinforcement(trial)
                final = run_checks(sized)
                bad = [c for c in _fails(final, ()) if not c.check_id.startswith(GROUND)]
                if not bad:
                    c, info = cost(sized, objective)
                    if c is not None:
                        candidates.append({"objective_value": c, "input": sized, "info": info, "notes": notes,
                                           "t": t, "D": D, "b": b})
                break                        # narrowest passing b for this (t, D) found (or rebar can't fix it)
    if not candidates:
        return {"feasible": False, "objective": objective, "explored": explored,
                "message": "No combination of the allowed design variables within your limits passes every "
                           "check that the foundation dimensions control.",
                "ground_failures": ground_fails or []}
    candidates.sort(key=lambda c: c["objective_value"])
    best = candidates[0]
    final = run_checks(best["input"])
    changes = {k: {"from": _val(inp, k), "to": _val(best["input"], k)} for k in best["input"].values
               if _val(inp, k) != _val(best["input"], k)}
    base_cost, _ = cost(inp, objective)
    return {
        "feasible": True, "objective": objective, "explored": explored, "candidates": len(candidates),
        "best_value": best["objective_value"], "baseline_value": base_cost, "changes": changes,
        "breakdown": best["info"].get("breakdown"), "quantities": best["info"].get("quantities"),
        "unpriced": best["info"].get("unpriced") or [],
        "notes": best["notes"], "input": best["input"].model_dump(),
        "ranking": [{"wall_t": c["t"], "footing_D": c["D"], "footing_b": c["b"],
                     "value": c["objective_value"]} for c in candidates[:10]],
        "ground_failures": [{"check_id": c.check_id, "name": c.name} for c in _fails(final, GROUND)],
        "all_other_checks_pass": not [c for c in _fails(final, ()) if not c.check_id.startswith(GROUND)],
    }
