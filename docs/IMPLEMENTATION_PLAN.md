# tankfound: implementation plan

Industrial above-ground storage tank foundation design platform.
Status as of 21 Dec 2026: Phases 1–4 core delivered; Phases 5–10 planned.

## 1. Phase 1 findings: existing codebase

None of the user's 62 GitHub repositories contains a tank foundation application, so
nothing existing needs to be preserved. The project starts fresh with the stack the
brief recommends:

| Layer | Choice | Status |
|---|---|---|
| Calculation engine | Python 3.11+, NumPy/SciPy, Pydantic | **Built (core)** |
| API | FastAPI | **Built (minimal)** |
| Database | Supabase / PostgreSQL | **Schema written**, not deployed |
| Frontend | Next.js, TypeScript, Tailwind, shadcn/ui, RHF + Zod | Phase 7–9 |
| 3D | Three.js, React Three Fiber, Drei | Phase 7 |
| Reports | ReportLab PDF, openpyxl Excel | Phase 9 |
| AI | Claude API + RAG over approved docs (extraction and explanation only) | Phase 9 |
| Deploy | AWS Amplify (web), Lambda/ECS (engine), CloudWatch | Phase 10 |
| CI | GitHub Actions: golden tests gate deployment | **Workflow written** |

The AWS, Supabase and Git state you asked about in the brief: none of it exists yet.

## 2. Design rules built into the engine

1. **Status is computed, never set.** `CheckResult.status` is derived from `demand`, `capacity` and a
   comparator. The constructor does not accept a status.
2. **Four states.** `FAIL` whenever the numbers fail; `NOT_CHECKED` when an input is missing;
   `REVIEW` when the numbers pass but an input or clause is unverified; `PASS` only when the
   numbers pass and everything behind them is verified. Unverified inputs never soften a FAIL.
3. **Clause registry.** Every formula points at a `Clause` with standard, edition and reference.
   All code clauses start `verified=False` because the review quoted them from memory and no
   licensed standards were supplied. Until an engineer verifies a clause, every check that
   depends on it is capped at REVIEW.
4. **Traceable inputs.** `Param` carries value, unit, source document, revision, page,
   verification and approval. Zero or negative physical sizes are rejected. Values marked
   `conflict` or `rejected` are unusable. `detect_conflicts` flags disagreeing sources (e.g.
   density 1020 vs SG 1.25).
5. **Gross/net bookkeeping.** Pressures are tagged `gross` or `net`; comparing across bases raises
   `BasisMismatch`. A capacity increase factor without a documented source is refused.
6. **Unit traps.** Inputs that look like the wrong unit (density in kN/m³, E in kN/m², wt in kN/m)
   raise errors instead of producing a number.
7. **Every number is a `CalcStep`.** Name, symbol, formula, substitution, value, unit, clause.
   The PDF report (Phase 9) is a rendering of these, so it cannot disagree with the engine.

## 3. What has been built (Phases 2–4)

```
backend/tankfound/
  core/result.py        CheckResult, CalcStep, Status
  core/clauses.py       clause registry with verification state
  core/inputs.py        Param, ParamSet, conflict detection, unit conversions
  modules/weights.py    shell courses (bottom-up CG), bottom plate, product weight
  modules/seismic.py    API 650 Annex E: Wi, Wc, Xi, Xc, Ti, Tc, Mrw, V
  modules/anchorage.py  wa, J (all N, m), peak anchor tension
  modules/bearing.py    IS 6403 factors, general/local shear, gross/net, SBC-support check
  modules/settlement.py Boussinesq circle (closed form + numerical), layered consolidation,
                        immediate settlement, checks vs tender limits
  modules/footing.py    IS 456 flexure, min steel, bar area from spacing, one-way shear at d
  modules/ringwall_loads.py  1.273 M/D² line load, P/b + 6m/b² pressure
  modules/stability.py  foundation weights from geometry, E.6.2.3 overturning, uplift, sliding
  api/main.py           /health, /clauses, /calc/footing, /calc/bearing
supabase/migrations/0001_init.sql   23 tables incl. provenance, immutable runs, RLS on
.github/workflows/engineering-tests.yml
```

Tests: **62 passed, 1 skipped**.

## 4. Golden test case: 112-TT-CR-019C&D (MISPL-9003-C215-112-STR-CAL-003)

| Finding | Regression test | Engine result | Review target | State |
|---|---|---|---|---|
| C1 bearing parameters, Nγ | q = γDf; Nγ term present; φ=30° factors 30.14/18.40/22.40; adopted 150 kPa vs shear calc | FAIL flagged | not supported | ✅ |
| C2 gross/net | gross allowable = 150 + 18×1.0 | 168 kPa | 168 | ✅ |
| | tank pad pressure (operating) | 205 kPa → FAIL | 198–206 | ✅ |
| | unsourced ×1.25 refused; gross vs net raises | — | — | ✅ |
| C3 settlement | Δσ at 3.5 m under 27 m circle | 203 kPa | ≈200 | ✅ |
| | consolidation centre (estimate) | 163 mm | 130–180 | ✅ band |
| | consolidation edge (estimate) | 110 mm → FAIL vs 40 | ≈80 | ⚠ see §6 |
| | immediate centre, half-space (estimate) | 231 mm | ≤ ≈230 | ✅ band |
| C4 steel area | T12 @ 150 | 754 mm²/m | 754 | ✅ |
| C5 moment | p L²/2; Mu | 45.7; 68.5 kNm/m | 45.7; 68.5 | ✅ |
| C6 shear | τv at d vs τc | 0.195 vs 0.31 MPa | 0.20 vs ≈0.29 | ✅ (cover 75 assumed) |
| C7 seismic pressure | 1.273 Mrw/D²; (157 + 221)/2.25 | 221 kN/m; 168 kPa | 221; 168 vs 195 | ✅ (157 kN/m back-calculated) |
| C8 J | wa in N/m, cap, unit traps, J formula | — | J ≈ 2.7 | ⏸ golden needs workbook |
| C9 overturning | ratio 0.75 → FAIL; weights from geometry | FAIL | FAIL | ✅ |
| Extra | bottom plate | 275.6 kN | 276 | ✅ |
| | Xc | 11.82 m | 11.82 | ✅ |
| | Ti (Ci = 6.0 from Fig. E-1) | 0.200 s | 0.20 | ✅ |
| | γL | 10.006 kN/m³ | 10.0 | ✅ |
| Pending | Xs 7.39, Ac 0.066, Mrw 126,756, V 18,292, J 2.7, uplift 1.24 | — | — | ⏸ need workbook inputs |

Estimates are tested as bands, never as exact values, as the brief requires.

## 5. Remaining phases

| Phase | Scope | Exit criteria |
|---|---|---|
| 4b | Load the original workbook; close the pending golden values (Xs, Ac, Mrw, V, J, uplift); wire a full `run_project()` orchestrator over load combinations | All golden targets numeric, none skipped |
| 5 | Wind (IS 875-3 Vz, pz, k1–k4, Kd/Ka/Kc), empty-tank overturning & uplift (API 5.11), seismic sliding, combined load-case matrix | Wind empty-tank test, sliding tests |
| 6 | Anchor steel, concrete breakout/pullout (standard to be named by user), ringwall hoop tension (IS 3370 direct tension), vertical steel, buoyancy with design GWT, quantities (Module K) | Ringwall hoop, breakout, buoyancy, quantity tests |
| 7 | Next.js app: project wizard, input forms with provenance, dashboard (green/red/yellow/grey); R3F parametric model driven from the same JSON the engine reads | 3D geometry consistency tests (model dims = engine dims) |
| 8 | Constrained optimisation (SciPy `minimize`/SLSQP + discrete bar/footing search) over **approved design variables only**; soil, vendor loads and code limits are frozen | Optimiser never changes a frozen parameter (property test) |
| 9 | PDF/Excel report rendered from `CalcStep`s; Claude-based extraction with page refs, engineer confirm/reject, conflict highlighting; RAG over approved docs | Every FAIL appears in the PDF; extraction never feeds unverified values |
| 10 | Supabase deploy + RLS policies, auth roles, AWS deploy, CloudWatch, security review | CI gate green; reproducibility test from saved snapshot |

## 6. Open items for the engineers

1. **Licensed standards.** All code clauses are unverified. Verify each entry in
   `core/clauses.py` (and IS 456 Table 19 values in `footing.py`) against the adopted editions,
   then mark verified. Until then the dashboard can show REVIEW or FAIL, never PASS, for code checks.
2. **Original workbook** (`.xlsx`) is needed to close six pending golden values.
3. **Footing cover** (75 mm assumed to reproduce τv = 0.20) and **DL + LL line load** on the
   ringwall (157 kN/m back-calculated) need confirming from the workbook.
4. **Edge consolidation.** The engine's Boussinesq + layered method gives about 110 mm. The review's
   rough figure is about 80 mm. Both are far above the 40 mm limit; the geotech engineer should set the
   soil profile and accepted method.
5. All open questions in the review (governing φ, GWT level, design density, Annex E basis,
   site class, k4, Es source, Mrw vs vendor 53.5 MNm, anchor pull-out standard) still stand and
   map to inputs that are currently `unverified`.

Software tests passing ≠ engineering design pass. Final design requires review and approval by
qualified structural and geotechnical engineers.
