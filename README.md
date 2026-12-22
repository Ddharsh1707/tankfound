# tankfound

Design and checking of foundations for above-ground welded steel storage tanks
(API 650 Annex B/E, IS 456, IS 6403, IS 8009, IS 875-3, IS 1893, IS 3370).

The engineer enters every design value with its source, chooses the foundation method, sets what the
design search may change, and runs all checks. Every failed check is explained from its numbers, and
the software suggests values that pass. It finds each suggestion by rerunning the real checks, and only
changes allowed design variables. Where no footing dimension can fix a failure (tank pad bearing,
settlement), it states the target the ground must reach instead.

> Check status is PASS / FAIL on the numbers (NOT CHECKED when an input is missing). Values marked ASSUMED
> in the source column are placeholders to be replaced with project data.

## Run locally

```bash
# 1. calculation engine (Python 3.11+)
cd backend
pip install -e ".[dev]"
pytest -q                                  # 136 passed, 1 skipped
uvicorn tankfound.api.main:app --port 8000

# 2. web app (Node 22), in a second terminal
cd frontend
npm ci
npm run dev                                # http://localhost:3000
```

Set `NEXT_PUBLIC_API_URL` if the engine is not on `http://127.0.0.1:8000`.

## How to use it

0. **Safe option advisor** (top of step 1): answer the key questions (tank and loads, seismic and wind, soil,
   piles if possible, levels and materials, criteria). The advisor tries every foundation method, sizes each with
   the optimiser, reruns every check and ranks the safe options by cost. For the others it lists every fix with the
   value to use, or the value the ground has to reach. *Use this design* loads the chosen option.
1. **Project & method**: project details, foundation method, which design variables the search may change
   and their limits, and free-text instructions (saved with every run).
2. **Design inputs**: every value with unit and source. Empty fields are never filled in;
   checks that need them show as *Not checked*. Shell courses and soil layers are editable tables.
3. **Checks & suggestions**: FAIL / NOT CHECKED / PASS counts, data-consistency warnings, and every
   check with demand vs limit, utilisation, the reason, calculation steps and code clause. Failed checks show
   suggested values with *Apply and recheck*. *Run design search* applies the smallest passing changes within
   your limits and reports what still fails and why.

Applied suggestions carry the source "Suggested by design engine".

4. **3D model**: the tank and foundation drawn from the engine's own geometry (`/design/geometry`), so the
   model uses exactly the dimensions the checks use. Orbit, zoom and pan; 3D, front, top and ringwall-detail
   views; section through the centre with solid cut faces and hoop bars; dimension labels; levels table;
   show/hide shell, roof, liquid, foundation, reinforcement, anchors, soil layers and water table. The model
   updates as inputs are typed, and parts whose checks fail turn red after a run.

5. **Optimise**: least cost (with unit rates), least concrete, steel or excavation. Exhaustive search over wall
   thickness, footing thickness and width inside your limits; bars and anchors sized at least steel for each
   geometry; every candidate re-checked in full. A design is accepted only if every check produced a number and
   none fails.
6. **Reports**: PDF calculation report (24 sections: inputs with sources, every formula with substitution,
   cross-section drawn from the engine geometry, PASS/FAIL summary, optimisation history, outstanding issues,
   assumptions, input SHA-256 for reproducibility) and an Excel workbook.
7. **Revisions**: *Save revision* stores the exact inputs, fingerprint and results (local folder, or Supabase
   when `SUPABASE_URL` / `SUPABASE_SERVICE_KEY` are set); *Save file* / *Open file* for project JSON.
8. **Import from documents**: upload a PDF (MDS, GA, soil report); Claude proposes values with page and quote,
   conflicts with existing values are flagged, and nothing is used until accepted. Needs `ANTHROPIC_API_KEY`.

## Completed design: 112-TT-CR-019C&D

`python -m scripts.completed_design OUT_DIR` (from `backend/`) reproduces the completed design: it shows the
natural ground is infeasible, scans ground-improvement targets, optimises the ringwall, compares a cracked-section
alternative, saves the preset `112_TT_CR_019CD_completed.json` and writes the PDF and Excel reports.

## Deploy

**Recommended: static site on AWS (engine runs in the browser).** See `deploy/aws/DEPLOY_AWS.md`:
Amplify connected to GitHub (`amplify.yml`, every push deploys), Amplify drag-and-drop zip, one-command S3 + CloudFront (`deploy/aws/deploy.sh`), or automatic deploys
from GitHub with an OIDC role. Build the site with `cd frontend && npm run build:hosted`.

Server stack (needed only for AI document import and server-side revisions):

- Engine: `backend/Dockerfile` (FastAPI/uvicorn; AWS App Runner or ECS Fargate, logs to CloudWatch).
  Environment: see `backend/.env.example`.
- Web (server mode): build the Next.js app in `frontend/` (`npm run build`) on any Node host; set `NEXT_PUBLIC_API_URL`. The repo's `amplify.yml` builds the static browser-engine site instead.
- Database: `supabase/migrations/0001_init.sql`, `0002_saved_runs.sql`.
- CI: `.github/workflows/engineering-tests.yml` runs the golden tests, the full suite, the web build and an image
  build + health smoke test.

## Methods

| Method | Checks |
|---|---|
| RCC ringwall with strip footing | Full check set (below) |
| RCC ringwall without footing | Bearing under the wall (IS 6403), tank pad bearing, hoop / direct tension / vertical steel, anchors (ACI 318 Ch. 17), sliding, overturning, uplift, settlement |
| RCC raft | Rigid-method bearing (P/A + Ms/Z) and kern eccentricity; plate bending as an axisymmetric Winkler plate (finite elements, needs ks) or a rigid free plate (closed form); shear at d from the shell; anchors in the raft; overturning, uplift, settlement of the raft |
| Piled ringwall | Pile compression (operating, hydrotest, seismic), tension, lateral; ringwall as a closed continuous beam between piles (top / bottom steel, stirrups, shear limit); hoop steel; tank pad bearing and soil settlement inside the ring; differential settlement soil vs piles |
| Piled raft | Pile loads on a square grid (rigid cap), punching over piles (IS 456 31.6), flat-slab bending between piles (IS 456 direct design method); piles carry the full load |
| Other | Tank-level checks only (anchor steel, sliding); foundation checks are the engineer's |

Pile capacities, the pile load-test settlement and the subgrade modulus ks are always the engineer's inputs
from the geotechnical report; nothing is assumed in their place. The theory modules are tested against closed
forms: simply supported plate (3 + nu) w a^2 / 16, beam on elastic foundation P / 4 beta (Hetenyi), and
numerical integration of the plate equations.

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

Anchor concrete: ACI 318-19 Ch. 17 (breakout with ringwall edge effects, or anchor reinforcement per
17.5.2.1; pull-out; side-face blowout; 0.75 seismic factor). Chosen by default because no standard was named;
confirm or replace for the project.

## Layout

- `backend/tankfound/core`: check results, clause registry, traceable inputs
- `backend/tankfound/modules`: calculation modules
- `backend/tankfound/design`: input schema, design runner, explanations, suggestions, example preset
- `backend/tests`: unit, golden (review C1–C9), design and API tests
- `frontend`: Next.js web app
- `supabase/migrations`: database schema
- `docs/IMPLEMENTATION_PLAN.md`: architecture, status and remaining phases
