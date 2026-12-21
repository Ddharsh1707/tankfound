# tankfound

Design and checking of foundations for above-ground welded steel storage tanks
(API 650 Annex B/E, IS 456, IS 6403, IS 8009, IS 875-3, IS 1893, IS 3370).

The engineer enters every design value with its source, chooses the foundation method, sets what the
design search may change, and runs all checks. Every failed check is explained from its numbers, and
the software suggests values that pass. It finds each suggestion by rerunning the real checks, and only
changes approved design variables. Where no footing dimension can fix a failure (tank pad bearing,
settlement), it states the target the ground must reach instead.

> Software test PASS ≠ engineering design PASS. Every code clause is marked unverified until an engineer
> checks it against the licensed edition, so checks reach REVIEW, never PASS, until then. Final design needs
> review and approval by qualified structural and geotechnical engineers.

## Run locally

```bash
# 1. calculation engine (Python 3.11+)
cd backend
pip install -e ".[dev]"
pytest -q                                  # 111 passed, 1 skipped
uvicorn tankfound.api.main:app --port 8000

# 2. web app (Node 22), in a second terminal
cd frontend
npm ci
npm run dev                                # http://localhost:3000
```

Set `NEXT_PUBLIC_API_URL` if the engine is not on `http://127.0.0.1:8000`.

## How to use it

1. **Project & method**: project details, foundation method, which design variables the search may change
   and their limits, and free-text instructions (saved with every run).
2. **Design inputs**: every value with unit, source and a *Verified* tick. Empty fields are never filled in;
   checks that need them show as *Not checked*. Shell courses and soil layers are editable tables.
3. **Checks & suggestions**: FAIL / REVIEW / NOT CHECKED / PASS counts, data-consistency warnings, and every
   check with demand vs limit, utilisation, the reason, calculation steps and code clause. Failed checks show
   suggested values with *Apply and recheck*. *Run design search* applies the smallest passing changes within
   your limits and reports what still fails and why.

Applied suggestions are marked unverified with the source "Suggested by design engine; engineer to approve".

4. **3D model**: the tank and foundation drawn from the engine's own geometry (`/design/geometry`), so the
   model uses exactly the dimensions the checks use. Orbit, zoom and pan; 3D, front, top and ringwall-detail
   views; section through the centre with solid cut faces and hoop bars; dimension labels; levels table;
   show/hide shell, roof, liquid, foundation, reinforcement, anchors, soil layers and water table. The model
   updates as inputs are typed, and parts whose checks fail turn red after a run.

## Methods

| Method | Status |
|---|---|
| RCC ringwall with strip footing | Full check set |
| Ringwall only, raft, piled ringwall, piled raft, other | Planned; selectable, no automatic checks yet |

## Checks (ringwall with strip footing)

SBC vs IS 6403 shear capacity · ringwall footing bearing (operating, hydrotest, seismic, with eccentricity) ·
tank pad bearing (operating, hydrotest) · footing flexure and one-way shear (governing of static/seismic) ·
peak anchor tension (seismic; wind with tank empty) or anchorage ratio J if unanchored · seismic sliding ·
wind sliding (tank empty) · ringwall hoop steel · ringwall concrete direct tension (IS 3370) · ringwall minimum
vertical steel · overturning (E.6.2.3) · global uplift with buoyancy · settlement centre, edge, differential.

Wind moment and shear: the vendor values are used when given; otherwise they are computed to IS 875-3 from
Vb, k1–k4, Kd, Ka, Kc and Cf (entered from the code tables by the engineer). A warning appears if the two
differ by more than 10%.

Quantities: RCC (footing, ringwall), PCC, excavation, backfill, and reinforcement by bar diameter.

Not built yet (listed as *Not checked*): anchor concrete breakout / pull-out. It needs the anchor design
standard to be chosen (ACI 318 Ch. 17, EN 1992-4 or a project specification).

## Layout

- `backend/tankfound/core`: check results, clause registry, traceable inputs
- `backend/tankfound/modules`: calculation modules
- `backend/tankfound/design`: input schema, design runner, explanations, suggestions, example preset
- `backend/tests`: unit, golden (review C1–C9), design and API tests
- `frontend`: Next.js web app
- `supabase/migrations`: database schema
- `docs/IMPLEMENTATION_PLAN.md`: architecture, status and remaining phases
