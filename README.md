# tankfound

Deterministic engineering engine for above-ground welded steel storage tank foundations
(API 650 Annex B/E, IS 456, IS 6403, IS 8009, IS 875-3, IS 1893, IS 3370).

> Software test PASS ≠ engineering design PASS. Every code clause in this engine is marked
> unverified until checked against the licensed edition. Output requires review and approval by
> qualified structural and geotechnical engineers.

## Run

```bash
cd backend
pip install -e ".[dev]"
pytest -q                       # 62 passed, 1 skipped
uvicorn tankfound.api.main:app  # http://127.0.0.1:8000/docs
```

## Layout

- `backend/tankfound/core`: check results, clause registry, traceable inputs
- `backend/tankfound/modules`: calculation modules (weights, seismic, anchorage, bearing,
  settlement, footing, ringwall loads, stability)
- `backend/tests/golden`: reference case 112-TT-CR-019C&D
- `supabase/migrations`: database schema
- `docs/IMPLEMENTATION_PLAN.md`: architecture, status and remaining phases
