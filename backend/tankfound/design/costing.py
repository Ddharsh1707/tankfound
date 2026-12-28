"""Cost rates, suggested rates with their sources, and plain-language cost explanations.

The suggested rates are copied from the CPWD Delhi Schedule of Rates 2023 (DSR 2023, Vol. I,
basic rates for Delhi, April 2023, GST extra). They are a starting point only: every rate is
shown with its source and can be replaced by the user's own rates. Rates that DSR 2023 does
not give for this work (anchor bolt assemblies, ground improvement) or that depend on a
choice the user makes (pile diameter) have no suggestion; the user enters them.
"""
from __future__ import annotations

from typing import Optional

DSR = "CPWD DSR 2023 (Delhi, Apr 2023, GST extra)"

# key -> (label, unit, quantity line it prices)
RATES = {
    "rate_excavation": ("Excavation", "₹/m³", "Excavation"),
    "rate_backfill": ("Backfill to ground level", "₹/m³", "Backfill to FGL"),
    "rate_pcc": ("PCC blinding", "₹/m³", "PCC below footing"),
    "rate_rcc": ("Reinforced concrete", "₹/m³", "RCC total"),
    "rate_steel": ("Reinforcement steel", "₹/t", "Reinforcement total"),
    "rate_anchor": ("Anchor bolt assembly (bolt, nuts, plate, sleeve)", "₹ each", "Anchor bolts"),
    "rate_pile": ("Bored cast-in-situ pile", "₹/m", "Piles"),
    "rate_improve": ("Ground improvement (treated volume)", "₹/m³", "Ground improvement"),
}

RCC_BY_FCK = {25.0: (9504.75, "item 5.33.1.1, design-mix M25 up to plinth"),
              30.0: (9655.70, "item 5.33.1.2, design-mix M30 up to plinth")}


def suggested(fck: Optional[float]) -> dict[str, dict]:
    """Suggested rate for each cost item: value (or None), source and what it covers."""
    rcc = RCC_BY_FCK.get(float(fck or 30.0))
    out = {
        "rate_excavation": {"value": 260.30, "source": f"{DSR} item 2.8.1, excavation in foundation, all kinds of soil",
                            "note": "Add for rock, dewatering or lead beyond 50 m."},
        "rate_backfill": {"value": 196.00, "source": f"{DSR} item 2.25, filling with excavated earth",
                          "note": "Imported fill costs more (DSR 2.25(a) ₹700.50 per m3 with 5 km lead)."},
        "rate_pcc": {"value": 6812.00, "source": f"{DSR} item 4.1.8, cement concrete 1:4:8",
                     "note": "Includes concrete only."},
        "rate_rcc": ({"value": rcc[0], "source": f"{DSR} {rcc[1]}",
                      "note": "Concrete only: formwork is extra (DSR sub-head 5.9). Add it to this rate for a full RCC rate."}
                     if rcc else {"value": None, "source": "",
                                  "note": "DSR 2023 rate for this concrete grade not stored here: enter your rate."}),
        "rate_steel": {"value": 107850.0, "source": f"{DSR} item 5.22.6, TMT Fe500D reinforcement up to plinth "
                                                    "(₹107.85 per kg)", "note": "Cut, bent, placed and tied."},
        "rate_anchor": {"value": None, "source": "",
                        "note": "Not in DSR 2023: enter the fabricator's rate for one complete anchor bolt assembly."},
        "rate_pile": {"value": None, "source": "",
                      "note": "DSR 2023 sub-head 20 prices bored piles per metre by diameter (about ₹2,300 to ₹24,400 "
                              "per m): enter the rate for your pile diameter."},
        "rate_improve": {"value": None, "source": "",
                         "note": "Not in DSR 2023: enter the specialist contractor's rate for the chosen method "
                                 "(stone columns, vibro-compaction, replacement) per m3 of treated ground."},
    }
    for k, v in out.items():
        v.update(label=RATES[k][0], unit=RATES[k][1])
    return out


OBJECTIVES = {
    "cost": "Lowest total cost (uses the rates)",
    "concrete": "Least concrete",
    "steel": "Least reinforcement steel",
    "excavation": "Least excavation",
}


NICE = {"RCC total": "reinforced concrete", "Reinforcement total": "reinforcement steel",
        "PCC below footing": "PCC blinding", "Backfill to FGL": "backfill", "Excavation": "excavation",
        "Piles": "piles", "Anchor bolts": "anchor bolts", "Ground improvement": "ground improvement"}


def _fmt(x: float) -> str:
    return f"₹{x:,.0f}"


def explain_option(o: dict, cheapest: Optional[float]) -> list[str]:
    """What will happen if this option is chosen, in plain words."""
    s = o.get("status")
    out: list[str] = []
    dims = o.get("dims") or {}
    if s == "safe":
        out.append("Built as sized below: every design check passes with these sizes on the present ground.")
    elif s == "tank":
        out.append("The foundation passes every check. The empty tank needs holding against sliding: anchor bolts "
                   "designed for shear, or a shear key.")
    elif s == "improve":
        im = o.get("improvement") or {}
        txt = f"The ground under the tank is improved first, to a net bearing capacity of {im.get('sbc_net', 0):.0f} kPa"
        if (im.get("settlement_factor") or 1) > 1:
            txt += f" and about {im['settlement_factor']:g} times stiffer"
        out.append(txt + ". The foundation type stays the same and is built on the improved ground.")
        out.append("A plate load test on the improved ground must prove the capacity before the foundation is cast.")
    elif s == "ground":
        out.append("The structure can be sized, but the present ground cannot carry the tank: this option needs "
                   "ground improvement or piles before it can be built.")
    elif s == "inputs":
        out.append("Cannot be sized yet: more input is needed (see the list).")
    else:
        out.append("No size within your limits passes every check.")
    if o.get("reserve_pct") is not None and o.get("governing"):
        out.append(f"Safety reserve {o['reserve_pct']:.1f}%: the check closest to its limit is {o['governing'].lower()}, "
                   f"at {100 - o['reserve_pct']:.1f}% of its limit.")
    b = o.get("breakdown") or {}
    tot = o.get("cost")
    if b and tot:
        big = max(b.items(), key=lambda kv: kv[1])
        out.append(f"Biggest cost item: {NICE.get(big[0], big[0].lower())}, {_fmt(big[1])} ({big[1] / tot * 100:.0f}% of the priced total).")
    if tot is not None and cheapest is not None and o.get("objective") == "cost":
        if abs(tot - cheapest) < 1:
            out.append("This is the lowest priced option that can be built.")
        else:
            out.append(f"{_fmt(tot - cheapest)} more than the lowest priced option ({(tot / cheapest - 1) * 100:.0f}% more).")
    vi = (o.get("quantities") or {}).get("Ground improvement")
    if vi:
        out.append(f"Ground improvement is priced on {vi:,.0f} m³ of treated ground: the area under the tank and 1 m beyond "
                   "the foundation, to the bottom of the weak layers (or a third of the tank diameter), as drawn in the "
                   "3D model. The specialist's design sets the real treated volume.")
    if o.get("unpriced"):
        out.append("Not priced (no rate given): " + ", ".join(NICE.get(u, u.lower()) for u in o["unpriced"])
                   + ". Enter the rates to compare this option fairly.")
    if dims:
        out.append(f"{len(dims)} measurement{'s' if len(dims) != 1 else ''} set by the search; you can change any of "
                   "them in Advanced.")
    return out


def price(inp) -> dict:
    """Cost of one design with its own rates, plus the quantities the other objectives use."""
    from .optimise import cost
    total, info = cost(inp, "cost")
    q = info.get("quantities") or cost(inp, "concrete")[1].get("quantities") or {}
    return {"total": total, "breakdown": info.get("breakdown") or {}, "unpriced": info.get("unpriced") or [],
            "missing": info.get("missing") or [], "quantities": q,
            "concrete": q.get("RCC total"), "steel": q.get("Reinforcement total"), "excavation": q.get("Excavation")}
