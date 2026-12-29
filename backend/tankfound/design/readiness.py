"""Design readiness: is this design based on project data and fully checked?

READY TO BUILD only when every one of these holds:
  * every check PASSES and nothing is left to confirm (site screening included);
  * no input is an estimate, a presumptive value or an ASSUMED placeholder;
  * the items outside this calculation are confirmed by the user (bar detailing, tank vendor items, review).
Otherwise the badge says what is open. The badge follows the data; it is not a certificate."""
from __future__ import annotations

from typing import Any

from .run import DesignInput

CONFIRMATIONS = [
    ("soil_report", "Soil values come from the project soil investigation report for this site"),
    ("vendor_data", "Tank weights, loads and dimensions match the tank vendor's data sheet"),
    ("vendor_items", "Tank vendor has designed the shell, anchor chairs and sloshing freeboard"),
    ("detailing", "Bar detailing (laps, development lengths, bending schedule) and drawings are prepared"),
    ("review", "The calculation and drawings are reviewed by the responsible engineer"),
]
FLAGS = (("ESTIMATE", "estimated"), ("presumptive", "presumptive (no soil report)"), ("ASSUMED", "an assumed placeholder"),
         ("estimate:", "estimated"))


def readiness(inp: DesignInput, checks: list[dict]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    fails = [c for c in checks if c["status"] == "FAIL"]
    ncs = [c for c in checks if c["status"] == "NOT_CHECKED"]
    items.append({"key": "checks", "ok": not fails, "item": "All design checks pass",
                  "detail": "all pass" if not fails else "; ".join(c["name"] for c in fails[:6])})
    items.append({"key": "confirm", "ok": not ncs, "item": "Nothing left to confirm (site screening included)",
                  "detail": "none" if not ncs else "; ".join(c["name"] for c in ncs[:6])})
    from .schema import FIELD_BY_KEY
    est = []
    for k, fv in inp.values.items():
        src = fv.source or ""
        lab = FIELD_BY_KEY[k].label if k in FIELD_BY_KEY else k
        why = next((w for flag, w in FLAGS if flag.lower() in src.lower()), None)
        if why is None and ("Tank weights are estimates" in src or "estimate: shell by" in src):
            why = "estimated"
        if why:
            est.append(f"{lab} is {why}")
    if "presumptive" in str((inp.values.get("sbc_basis") or {}).value if inp.values.get("sbc_basis") else ""):
        est.append("SBC basis is presumptive")
    est = sorted(set(est))
    items.append({"key": "data", "ok": not est, "item": "All inputs are project data (no estimates or presumptive values)",
                  "detail": "all project data" if not est else "; ".join(est[:8]) + (" …" if len(est) > 8 else "")})
    conf = inp.meta.confirmations or {}
    for key, text in CONFIRMATIONS:
        items.append({"key": key, "ok": bool(conf.get(key)), "item": text, "detail": "confirmed" if conf.get(key) else
                      "not yet confirmed", "user": True})
    auto_ok = all(i["ok"] for i in items if not i.get("user"))
    all_ok = all(i["ok"] for i in items)
    if all_ok:
        level, badge = "ready", "READY TO BUILD"
        note = "Every check passes, all inputs are project data and every item outside the calculation is confirmed."
    elif auto_ok:
        level, badge = "confirm", "DESIGN COMPLETE: CONFIRM ITEMS"
        note = "The calculation is complete on project data. Confirm the remaining items to reach READY TO BUILD."
    elif not fails and not est:
        level, badge = "open", "OPEN ITEMS"
        note = "No check fails, but some checks still need data before the design can be relied on."
    elif fails:
        level, badge = "fail", "NOT READY: CHECKS FAIL"
        note = "Some checks fail. Change the measurements (Advanced) or the inputs until every check passes."
    else:
        level, badge = "estimate", "ESTIMATE ONLY"
        note = "The design uses estimated or presumptive inputs. Replace them with project data before building."
    return {"level": level, "badge": badge, "note": note, "items": items,
            "open": sum(1 for i in items if not i["ok"])}
