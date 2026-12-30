"""Suggested values for failed checks.

Only fields marked ``design_variable`` in the schema may change. Soil data,
vendor loads, material properties and acceptance criteria are never touched.
Every candidate value is evaluated by re-running the real checks, so a
suggestion is only offered if the engine itself confirms it.

Where no design variable can fix a failure (tank pad bearing, settlement, SBC
consistency, sliding), the engine reports the *target* the ground or input
would have to reach, for the engineer to act on.
"""
from __future__ import annotations

import math
from typing import Iterator, Optional

from ..core.inputs import Units
from ..core.result import CheckResult, Status
from .run import Acc, DesignInput, FieldValue, Missing, check_plan, run_checks, settlement, validate_inputs, _run_one
from .schema import BAR_DIAS, FIELD_BY_KEY, SPACINGS

VARIABLES_FOR = [
    ("BRG-RW", ["footing_b"]),
    ("FTG-FLEX", ["spacing", "bar_dia", "footing_D"]),
    ("FTG-SHEAR", ["footing_D"]),
    ("OVT-ANCH", ["footing_b", "footing_D"]),
    ("UPL-", ["footing_b", "footing_D"]),
    ("WIND-OT", ["footing_b", "footing_D"]),
    ("ANCH-CONC", ["vert_spacing", "vert_bar_dia", "anchor_embedment"]),
    ("ANCH-PULL", ["anchor_abrg"]),
    ("ANCH-SHEAR", ["anchor_dia", "n_anchors", "wall_t"]),
    ("ANCH-INT", ["anchor_dia", "n_anchors"]),
    ("WIND-SLIDE", ["footing_b", "footing_D"]),
    ("ANCH-SEISMIC", ["anchor_dia", "n_anchors"]),
    ("ANCH-WIND", ["anchor_dia", "n_anchors"]),
    ("ANCH-J", ["n_anchors"]),
    ("RW-HOOP", ["hoop_bar_count", "hoop_bar_dia"]),
    ("RW-RING", ["dist_spacing", "dist_bar_dia"]),
    ("RW-TENSION", ["wall_t", "hoop_bar_count"]),
    ("RW-VERT", ["vert_spacing", "vert_bar_dia"]),
    ("RW-HORZ", ["hoop_bar_count", "hoop_bar_dia"]),
]

METHOD_VARIABLES = {
    "ringwall": [
        ("BRG-RW", ["wall_t"]), ("OVT-ANCH", ["wall_t"]), ("UPL-GLOBAL", ["wall_t"]),
    ],
    "raft": [
        ("RAFT-BRG", ["raft_proj"]), ("RAFT-ECC", ["raft_proj"]),
        ("RAFT-FLEX-BOT", ["raft_bot_spacing", "raft_bot_dia", "raft_t"]),
        ("RAFT-FLEX-TOP", ["raft_top_spacing", "raft_top_dia", "raft_t"]),
        ("RAFT-SHEAR", ["raft_t"]), ("UPL-GLOBAL", ["raft_t", "raft_proj"]), ("OVT-ANCH", ["raft_proj"]),
        ("ANCH-CONC", []),
    ],
    "piled_ringwall": [
        ("PILE-", ["n_piles"]), ("UPL-GLOBAL", ["n_piles"]),
        ("RB-FLEX-SUPPORT", ["beam_top_n", "beam_top_dia", "n_piles"]),
        ("RB-FLEX-SPAN", ["beam_bot_n", "beam_bot_dia", "n_piles"]),
        ("RB-SHEAR-MAX", ["n_piles", "wall_t"]), ("RB-SHEAR", ["stirrup_spacing", "n_piles"]),
        ("RW-TENSION", ["wall_t", "hoop_bar_count"]),
    ],
    "piled_raft": [
        ("PILE-SET", []), ("PILE-", ["pile_spacing"]), ("UPL-GLOBAL", ["raft_t", "pile_spacing"]),
        ("RAFT-PUNCH", ["raft_t", "pile_spacing"]),
        ("RAFT-FLAT-TOP", ["raft_top_spacing", "raft_top_dia", "raft_t"]),
        ("RAFT-FLAT-BOT", ["raft_bot_spacing", "raft_bot_dia", "raft_t"]),
        ("ANCH-CONC", []),
    ],
    "other": [],
}


def variables_for(method: str, check_id: str) -> list[str]:
    """Design variables that can fix a check, for the selected foundation method."""
    for p, v in METHOD_VARIABLES.get(method, []):
        if check_id.startswith(p):
            return v
    if check_id.startswith(("PILE-", "RAFT-", "RB-")):
        return []
    return next((v for p, v in VARIABLES_FOR if check_id.startswith(p)), [])


SUGGESTED_SOURCE = "Suggested by design engine"


def _val(inp: DesignInput, k: str) -> Optional[float]:
    fv = inp.values.get(k)
    if fv is None or fv.value in (None, ""):
        return None
    try:
        return float(fv.value)
    except ValueError:
        return None


def _set(inp: DesignInput, changes: dict[str, float]) -> DesignInput:
    new = inp.model_copy(deep=True)
    for k, v in changes.items():
        new.values[k] = FieldValue(value=round(v, 6), verified=False, source=SUGGESTED_SOURCE)
    return new


def _limit(inp: DesignInput, var: str, which: str, default: Optional[float]) -> Optional[float]:
    x = inp.meta.limits.get(var, {}).get(which)
    try:
        return default if x in (None, "") else float(x)
    except (TypeError, ValueError):
        return default


# Variables the app never changes unless the engineer unlocks them in the search limits: the anchor bolt count is
# a company standard (standards.STANDARD_ANCHORS).
LOCKED_BY_DEFAULT = {"n_anchors"}


def allowed(inp: DesignInput, var: str) -> bool:
    return bool(inp.meta.limits.get(var, {}).get("allowed", var not in LOCKED_BY_DEFAULT))


def _candidates(inp: DesignInput, var: str) -> Iterator[dict[str, float]]:
    """Yield change-sets for a design variable, smallest change first, inside
    the engineer's limits (meta.limits) and the schema bounds."""
    cur = _val(inp, var)
    if cur is None or not allowed(inp, var):
        return
    fd = FIELD_BY_KEY[var]
    hi_schema = fd.bounds[1] if fd.bounds else math.inf
    hi = min(hi_schema, _limit(inp, var, "max", hi_schema))
    if var == "footing_b":
        # Widen OUTWARD only: the inner projection carries the liquid head through the pad fill,
        # so widening inward adds load about as fast as it adds area.
        n = 1
        while cur + n * fd.step <= hi + 1e-9:
            yield {"footing_b": cur + n * fd.step}
            n += 1
    elif var == "footing_D":
        wall_h = _val(inp, "wall_h")
        if wall_h is None:
            return
        n = 1
        while cur + n * fd.step <= hi + 1e-9:
            d = n * fd.step
            if wall_h - d <= 0.1:
                return
            # founding level and top of concrete stay fixed: the wall shortens (the soil cover follows the geometry)
            yield {"footing_D": round(cur + d, 4), "wall_h": round(wall_h - d, 4)}
            n += 1
    elif var in ("spacing", "vert_spacing", "raft_bot_spacing", "raft_top_spacing", "stirrup_spacing"):
        lo = _limit(inp, var, "min", 75.0 if var == "spacing" else 100.0)
        for s in SPACINGS:
            if lo - 1e-9 <= s < cur - 1e-9:
                yield {var: s}
    elif var in ("bar_dia", "hoop_bar_dia", "vert_bar_dia", "raft_bot_dia", "raft_top_dia", "beam_bot_dia",
                 "beam_top_dia"):
        for dia in BAR_DIAS:
            if cur + 1e-9 < dia <= _limit(inp, var, "max", 32.0) + 1e-9:
                yield {var: dia}
    elif var in ("hoop_bar_count", "beam_bot_n", "beam_top_n"):
        if var == "hoop_bar_count" and _val(inp, "hoop_bar_dia") is not None:
            hi = min(hi, _max_hoop_bars(inp, float(_val(inp, "hoop_bar_dia"))))
        n = int(cur) + 2
        while n <= hi + 1e-9:
            yield {var: float(n)}
            n += 2
    elif var == "pile_spacing":
        lo = max(fd.bounds[0], _limit(inp, var, "min", fd.bounds[0]))
        n = 1
        while cur - n * fd.step >= lo - 1e-9:
            yield {var: round(cur - n * fd.step, 4)}
            n += 1
    elif var == "n_piles":
        n = int(cur) + 4
        while n <= hi + 1e-9:
            yield {var: float(n)}
            n += 4
    elif var == "wall_t" and inp.meta.method != "ringwall_strip":
        n = 1
        while cur + n * fd.step <= hi + 1e-9:
            yield {"wall_t": cur + n * fd.step}
            n += 1
    elif var in ("anchor_embedment", "anchor_abrg", "raft_t", "raft_proj"):
        n = 1
        while cur + n * fd.step <= hi + 1e-9:
            yield {var: cur + n * fd.step}
            n += 1
    elif var == "wall_t":
        inner, b = _val(inp, "inner_proj"), _val(inp, "footing_b")
        if inner is None or b is None:
            return
        n = 1
        while cur + n * fd.step <= hi + 1e-9:
            d = n * fd.step
            # wall stays centred under the shell: half the increase comes off each projection
            if inner - d / 2 < 0 or b - (cur + d) - (inner - d / 2) < 0:
                return
            yield {"wall_t": cur + d, "inner_proj": inner - d / 2}
            n += 1
    elif var == "anchor_dia":
        from .standards import BOLT_SIZES
        for d in BOLT_SIZES:
            if cur + 1e-9 < d <= hi + 1e-9:
                yield {"anchor_dia": d}
    elif var == "n_anchors":
        start = int(cur) + 4 if cur > 0 else 8
        for n in range(start - start % 4, int(hi) + 1, 4):
            if n > cur:
                yield {"n_anchors": float(n)}


def _check_only(inp: DesignInput, check_id: str) -> Optional[CheckResult]:
    errors = validate_inputs(inp)
    for cid, name, fn in check_plan(inp):
        if cid == check_id:
            return _run_one(inp, errors, cid, name, fn)
    return None


def _search(inp: DesignInput, check_id: str, var: str) -> Optional[dict]:
    for changes in _candidates(inp, var):
        trial = _set(inp, changes)
        r = _check_only(trial, check_id)
        if r is None:
            return None
        if r.numeric_pass:
            return {
                "variable": var, "label": FIELD_BY_KEY[var].label, "unit": FIELD_BY_KEY[var].unit,
                "from": _val(inp, var), "to": changes[var], "changes": changes,
                "check_after": {"demand": r.demand, "capacity": r.capacity, "utilisation": r.utilisation},
            }
    return None


def _round_up(x: float, step: float) -> float:
    return math.ceil(x / step) * step


def _targets(inp: DesignInput, c: CheckResult) -> list[str]:
    """What the ground / inputs would need, where no design variable helps."""
    errs = validate_inputs(inp)
    a = Acc(inp, errs)
    out = []
    try:
        if c.check_id.startswith("BRG-RW"):
            inc = 1.0
            if "SEISMIC" in c.check_id:
                inc = a.v("seismic_bearing_increase")
            elif "HYDRO" in c.check_id:
                inc = a.v("hydro_bearing_increase")
            need = (c.demand - a.v("gamma_soil") * a.v("Df")) / inc
            out.append(f"With the current footing, the soil under the ringwall would need a net allowable bearing of "
                       f"at least {_round_up(need, 5):.0f} kPa (now {a.v('sbc_net'):.0f} kPa).")
        elif c.check_id.startswith("BRG-PAD"):
            D = a.v("D")
            W = Units.tonne_to_kN(a.v("operating_t" if "OPERATING" in c.check_id else "hydrotest_t"))
            inc = a.v("hydro_bearing_increase") if "HYDRO" in c.check_id else 1.0
            need = (W / (math.pi / 4 * D ** 2) - a.v("gamma_soil") * a.v("pad_Df")) / inc
            out.append(f"Ground under the tank pad needs a net allowable bearing of at least "
                       f"{_round_up(need, 5):.0f} kPa (now {a.v('sbc_net'):.0f} kPa). Specify this as the target "
                       f"for ground improvement, or carry the tank on piles.")
        elif c.check_id.startswith("SET"):
            s = settlement(a)
            key = {"SET-CENTRE": ("centre", "limit_centre"), "SET-EDGE": ("edge", "limit_edge")}.get(c.check_id)
            if key:
                val, lim = s[key[0]], a.v(key[1])
                out.append(f"Predicted {key[0]} settlement {val:.0f} mm must come down to {lim:.0f} mm: a reduction "
                           f"of {val - lim:.0f} mm ({val / lim:.1f} times the limit). Immediate part {s['imm_c' if key[0] == 'centre' else 'imm_e']:.0f} mm, "
                           f"consolidation part {s['cons_c' if key[0] == 'centre' else 'cons_e']:.0f} mm.")
                if s["imm_c"] > 0:
                    need_E = a.v("Es") * (s["imm_c"] / max(lim - (s["cons_c"] if key[0] == "centre" else s["cons_e"]), 1e-6))
                    if lim > (s["cons_c"] if key[0] == "centre" else s["cons_e"]):
                        out.append(f"If consolidation were unchanged, the improved ground would need an equivalent "
                                   f"modulus of about {_round_up(need_E / 1000, 1):.0f} MPa (now {a.v('Es') / 1000:.0f} MPa).")
                    else:
                        out.append("Consolidation alone exceeds the limit: the compressible layer has to be "
                                   "treated (preloading with drains, replacement or piles).")
            else:
                out.append(f"Differential settlement {c.demand:.0f} mm must come down to {c.capacity:.0f} mm.")
        elif c.check_id == "BRG-SBC-SUPPORT":
            from ..modules import bearing as brg
            target = a.v("sbc_net")
            phi_need = None
            for i in range(0, 451):
                phi = i / 10
                r = brg.is6403_strip(a.v("footing_b"), a.v("Df"), a.v("gamma_soil"), a.v("cohesion"), phi,
                                     a.v("shear_mode"), a.v("fs_bearing"))
                if r.q_ns >= target:
                    phi_need = phi
                    break
            if phi_need is not None:
                out.append(f"With c = {a.v('cohesion')} kPa, the founding soil would need phi >= {phi_need:.1f} deg "
                           f"to support {target:.0f} kPa (stated phi = {a.v('phi')} deg). Confirm the governing "
                           f"parameters or the improved-ground SBC with the geotechnical engineer.")
            out.append(f"With the stated soil parameters the supported net SBC is {c.capacity:.0f} kPa.")
        elif c.check_id == "WIND-SLIDE":
            out.append(f"With the tank empty, friction gives a factor of {c.demand:.2f} against {c.capacity:.2f} "
                       f"required. Resist wind shear with anchors designed for shear or with shear keys; "
                       f"do not raise mu without test data.")
        elif c.check_id == "SEIS-SLIDE":
            mu_need = a.v("mu") * c.demand / c.capacity
            out.append(f"Friction alone would need mu >= {mu_need:.2f} (stated {a.v('mu')}). Do not raise mu "
                       f"without test data; provide shear keys or anchors designed for shear.")
    except (Missing, ValueError, ArithmeticError, TypeError, KeyError):
        pass
    return out


# Checks fixed by a bar size together with a spacing (or a count): searched as pairs, least steel first
PAIRS = {
    "FTG-FLEX": ("bar_dia", "spacing", "footing"),
    "RW-VERT": ("vert_bar_dia", "vert_spacing", "wall"),
    "RW-RING": ("dist_bar_dia", "dist_spacing", "footing"),
    "ANCH-CONC": ("vert_bar_dia", "vert_spacing", "wall"),
    "RAFT-FLEX-BOT": ("raft_bot_dia", "raft_bot_spacing", "raft"),
    "RAFT-FLEX-TOP": ("raft_top_dia", "raft_top_spacing", "raft"),
    "RAFT-FLAT-BOT": ("raft_bot_dia", "raft_bot_spacing", "raft"),
    "RAFT-FLAT-TOP": ("raft_top_dia", "raft_top_spacing", "raft"),
}
COUNT_PAIRS = {"RW-HOOP": ("hoop_bar_dia", "hoop_bar_count")}


def _max_spacing(inp: DesignInput, member: str, dia: float) -> float:
    """IS 456 detailing limit on bar spacing: slabs and footings 26.3.3(b)(1) min(3d, 300 mm); walls 32.5 min(3t, 450 mm)."""
    cover = _val(inp, "cover") or 50.0
    if member == "wall":
        t = _val(inp, "wall_t")
        return min(3 * t * 1000, 450.0) if t else 450.0
    D = _val(inp, "footing_D" if member == "footing" else "raft_t")
    return min(3 * (D * 1000 - cover - dia / 2), 300.0) if D else 300.0


def _pair_candidates(inp: DesignInput, dk: str, sk: str, member: str) -> list[dict[str, float]]:
    d0, s0 = _val(inp, dk), _val(inp, sk)
    if d0 is None or s0 is None or not (allowed(inp, dk) or allowed(inp, sk)):
        return []
    area0 = 1000.0 / s0 * math.pi * d0 ** 2 / 4
    dias = [d for d in BAR_DIAS if d <= _limit(inp, dk, "max", 32.0) + 1e-9] if allowed(inp, dk) else [d0]
    lo = _limit(inp, sk, "min", 75.0 if sk == "spacing" else 100.0)
    out = []
    for d in dias:
        sps = [s_ for s_ in SPACINGS if s_ >= lo - 1e-9] if allowed(inp, sk) else [s0]
        for s_ in sps:
            if s_ > _max_spacing(inp, member, d) + 1e-9 or s_ - d < d:     # IS 456 26.3.2: clear gap >= bar size
                continue
            a = 1000.0 / s_ * math.pi * d ** 2 / 4
            if a > area0 + 1e-6:
                out.append((a, -s_, {dk: d, sk: s_}))
    return [c for _, _, c in sorted(out, key=lambda t: (t[0], t[1]))]


def _max_hoop_bars(inp: DesignInput, dia: float) -> float:
    """Most hoop bars (both faces) that fit the wall height with the IS 456 26.3.2 clear gap max(bar dia, 25 mm)."""
    h = _val(inp, "wall_h")
    if h is None:
        return math.inf
    per_face = int(h * 1000.0 // (dia + max(dia, 25.0)))
    return float(2 * max(per_face, 1))


def _count_candidates(inp: DesignInput, dk: str, nk: str) -> list[dict[str, float]]:
    d0, n0 = _val(inp, dk), _val(inp, nk)
    if d0 is None or n0 is None:
        return []
    area0 = n0 * math.pi * d0 ** 2 / 4
    hi = _limit(inp, nk, "max", FIELD_BY_KEY[nk].bounds[1] if FIELD_BY_KEY[nk].bounds else 200)
    dias = [d for d in BAR_DIAS if d <= _limit(inp, dk, "max", 32.0) + 1e-9] if allowed(inp, dk) else [d0]
    out = []
    for d in dias:
        top = min(hi, _max_hoop_bars(inp, d)) if nk == "hoop_bar_count" else hi
        for n in range(2, int(top) + 1, 2) if allowed(inp, nk) else [int(n0)]:
            a = n * math.pi * d ** 2 / 4
            if a > area0 + 1e-6:
                out.append((a, n, {dk: d, nk: float(n)}))
    return [c for _, _, c in sorted(out, key=lambda t: (t[0], t[1]))]


def _bars(d: float, s: float) -> str:
    return f"T{d:g} @ {s:g} mm"


def _pair_search(inp: DesignInput, check_id: str) -> Optional[dict]:
    """Least steel (bar size with spacing, or with count) that makes the check pass, within the detailing limits."""
    pair = next((v for k, v in PAIRS.items() if check_id.startswith(k)), None)
    cnt = next((v for k, v in COUNT_PAIRS.items() if check_id.startswith(k)), None)
    if pair:
        dk, sk, member = pair
        cands = _pair_candidates(inp, dk, sk, member)
        fmt_ = lambda c: _bars(c[dk], c[sk])
        label = FIELD_BY_KEY[dk].label.split("(")[0].strip() + " and spacing"
    elif cnt:
        dk, sk = cnt
        cands = _count_candidates(inp, dk, sk)
        fmt_ = lambda c: f"{c[sk]:g} x T{c[dk]:g}"
        label = "Hoop bar size and number"
    else:
        return None
    for ch in cands[:80]:
        r = _check_only(_set(inp, ch), check_id)
        if r is not None and r.numeric_pass:
            ch = {k: v for k, v in ch.items() if _val(inp, k) is None or abs(_val(inp, k) - v) > 1e-9} or ch
            if len(ch) == 1:          # only one of the pair changes: the single-variable search gives the same fix
                return None
            return {"variable": f"{dk}+{sk}", "label": label, "unit": "",
                    "from": fmt_({dk: _val(inp, dk), sk: _val(inp, sk)}), "to": fmt_({**{dk: _val(inp, dk), sk: _val(inp, sk)}, **ch}),
                    "changes": ch,
                    "check_after": {"demand": r.demand, "capacity": r.capacity, "utilisation": r.utilisation}}
    return None


def _finish(inp: DesignInput, opt: dict, base_fails: set[str], check_id: str) -> dict:
    """Run every check with the change: what still fails, and which checks it newly breaks."""
    after = run_checks(_set(inp, opt["changes"]))
    fails = [c.check_id for c in after if c.status is Status.FAIL]
    opt["still_failing"] = fails
    opt["new_failures"] = [f for f in fails if f not in base_fails]
    opt["fixes_this"] = check_id not in fails
    opt["all_pass"] = not fails
    fr, to = opt["from"], opt["to"]
    u = f" {opt['unit']}" if opt.get("unit") and opt["unit"] != "-" else ""
    opt["text"] = (f"{opt['label']}: {fr:g}{u} -> {to:g}{u}" if isinstance(fr, (int, float)) and isinstance(to, (int, float))
                   else f"{opt['label']}: {fr} -> {to}")
    extra = [f"{FIELD_BY_KEY[k].label} {v:g}" for k, v in opt["changes"].items()
             if k not in opt["variable"].split("+") and k in FIELD_BY_KEY]
    if extra:
        opt["text"] += " (with " + ", ".join(extra) + ")"
    if opt["variable"] == "anchor_dia":
        opt["text"] += "; anchor count kept at the standard; confirm the bolt size with the tank vendor"
    return opt


def suggest(inp: DesignInput) -> list[dict]:
    out = []
    base = run_checks(inp)
    base_fails = {c.check_id for c in base if c.status is Status.FAIL}
    for c in base:
        if c.status is not Status.FAIL:
            continue
        variables = variables_for(inp.meta.method, c.check_id)
        options = [o for o in [_pair_search(inp, c.check_id)] + [_search(inp, c.check_id, v) for v in variables] if o]
        seen, uniq = set(), []
        for o in options:
            key = tuple(sorted(o["changes"].items()))
            if key not in seen:
                seen.add(key)
                uniq.append(_finish(inp, o, base_fails, c.check_id))
        # no new failure first; then the pair (least steel) before single changes
        options = sorted(uniq, key=lambda o: (bool(o["new_failures"]), not o["fixes_this"]))
        out.append({"check_id": c.check_id, "name": c.name, "options": options, "targets": _targets(inp, c),
                    "no_design_variable": not variables,
                    "blocked": [v for v in variables if not allowed(inp, v)],
                    "message": "" if options or not variables else
                    "No value within your design-search limits makes this check pass."
                    + (" Locked by you: " + ", ".join(FIELD_BY_KEY[v].label for v in variables if not allowed(inp, v)) + "."
                       if any(not allowed(inp, v) for v in variables) else "")})
    return out


def auto_design(inp: DesignInput, max_rounds: int = 12) -> dict:
    """Apply the smallest passing change for each failed check, repeat until
    nothing more can be fixed. Returns the changed inputs and what still fails."""
    cur = inp
    history = []
    for _ in range(max_rounds):
        changed = False
        for item in suggest(cur):
            if item["options"]:
                opt = item["options"][0]
                cur = _set(cur, opt["changes"])
                history.append({"check_id": item["check_id"], "variable": opt["variable"],
                                "from": opt["from"], "to": opt["to"]})
                changed = True
                break
        if not changed:
            break
    final = run_checks(cur)
    diff = {k: {"from": _val(inp, k), "to": _val(cur, k)} for k in cur.values
            if _val(inp, k) != _val(cur, k)}
    remaining = [c for c in final if c.status is Status.FAIL or
                 (c.status is Status.NOT_CHECKED and any(m.startswith("error:") for m in c.missing_inputs))]
    rec = []
    ground = [c.check_id for c in remaining if c.check_id.startswith(("BRG-PAD", "SET", "BRG-SBC", "BRG-RW"))]
    if ground and inp.meta.method in ("ringwall_strip", "ringwall"):
        rec.append("The remaining failures are governed by the ground, not by the ringwall dimensions. A ringwall on "
                   "the existing ground is not feasible. Options: improve the ground to the targets shown for each "
                   "check and rerun with the improved-ground parameters, or select a piled ringwall / piled raft.")
    capped = [FIELD_BY_KEY[k].label for k, lim in inp.meta.limits.items()
              if k in FIELD_BY_KEY and lim.get("max") not in (None, "") and _val(cur, k) is not None
              and abs(_val(cur, k) - float(lim["max"])) < 1e-6]
    if capped:
        rec.append("Reached your limit for: " + ", ".join(capped) + ". Relax the limit or change the method.")
    wide = diff.get("footing_b")
    if wide and wide["to"] and wide["to"] > 4.0:
        rec.append(f"The footing width reached {wide['to']:.2f} m. Check constructability; a raft or ground "
                   "improvement is usually more economical than a very wide strip.")
    return {"changes": diff, "history": history, "input": cur.model_dump(), "recommendations": rec,
            "remaining_failures": [{"check_id": c.check_id, "name": c.name} for c in remaining]}
