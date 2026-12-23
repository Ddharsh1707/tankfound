# Back test of the tank foundation engine

Run with `python3 scripts/backtest.py` (results in `out/backtest.json`) and `pytest` in `backend/`.

| Test | What was checked | Result |
|---|---|---|
| Arithmetic of every step (presets) | 9 designs, every step whose numbers are plain arithmetic re-evaluated | 463 steps, 0 mismatches |
| Arithmetic of every step (sweep) | 1368 designs: 76 code-listed towns x 6 tank sizes x 3 methods, all soil types and products | 76,300 steps, 0 mismatches, 0 crashes |
| PASS / FAIL against its own numbers | demand vs capacity with the stated comparator; every NOT_CHECKED gives a reason | 28,906 verdicts, 0 wrong |
| Independent code formulas | recomputed by hand from the code text | 15 / 15 agree |
| Physical trends | stronger soil, heavier tank, more wind, higher Ai, thicker wall, stiffer soil, more anchors, wider footing all move the result the right way | all correct |
| Advisor end to end | 6 sites from Bengaluru (zone II) to Bhuj (zone V), sand to soft clay; recommended designs have no failing check | all correct |
| Seismic zone map vs IS 1893 list | each listed town predicted without its own entry | 88 same, 9 higher (safer), 1 lower (Cuddalore) |
| Document reader | project workbook CAL-003 rev 00 | 15 of 15 values correct |
| Unit tests | backend pytest (golden review findings C1-C9, modules, methods, advisor, quick start, reports) | 186 passed |
| Browser engine | same tests in the Pyodide browser environment | 163 passed |

## Independent formulas

| Formula | Engine | By hand |
|---|---|---|
| API 650 Fa (class D, Ss 0.40) | 1.48 | 1.48 |
| API 650 Fv (class D, S1 0.20) | 2 | 2 |
| API 650 Ai = 2.5 Q Fa So I/Rwi | 0.253714 | 0.253714 |
| Ai against project workbook (0.2537) | 0.2537 | 0.2537 |
| API 650 Tc = 1.8 Ks sqrt(D) | 5.44622 | 5.44622 |
| API 650 Ac | 0.0606852 | 0.0606852 |
| IS 875 k2 TC2 at 25 m | 1.095 | 1.095 |
| IS 875 k2 TC1 at 12 m | 1.066 | 1.066 |
| API 650 bottom course thickness (rounded up) | 15 | 15 |
| M48 tensile stress area | 1473.15 | 1473.15 |
| ACI 318 phi Vcb (s >= 3 ca1) | 65930.6 | 65930.6 |
| ACI 318 phi Vsa = 0.65 x 0.6 Ase futa | 235533 | 235533 |
| IS 1893 Z zone IV | 0.24 | 0.24 |
| IS 1904 medium clay SBC | 245 | 245 |
| Wind force on shell (reference design) | 499.33 | 499.33 |

## Advisor cases

| Site | Recommended | Status | Checks (pass / fail / to confirm) | Time |
|---|---|---|---|---|
| Mumbai D15 Dense coarse sand (compact, dry) | RCC ringwall without separate footing | improve | 21 / 0 / 1 | 6 s |
| Chennai D20 Soft clay (moderate thumb pressure) | RCC ringwall with strip footing (inverted T) | improve | 23 / 0 / 2 | 40 s |
| Bhuj D30 Compact gravel / sand and gravel | RCC ringwall with strip footing (inverted T) | safe | 23 / 0 / 1 | 20 s |
| Bengaluru D10 Hard / stiff clay (dry, in deep bed) | RCC ringwall without separate footing | safe | 21 / 0 / 2 | 2 s |
| Guwahati D25 Medium sand | RCC ringwall with strip footing (inverted T) | ground | - / - / - | 27 s |
| Dahej (Bharuch) D27 report | RCC ringwall with strip footing (inverted T) | improve | 23 / 0 / 2 | 56 s |

## Fixed during this back test

- Ring beam moments over and between piles: the shown working left out the /12 and /24 (the result was right).
- Peak anchor tension: the working now shows max(0, ...) when the tank weight exceeds the pull.
- Factored anchor tension and raft moments: the working printed too few digits for small values.

## Known limits

- Wind speed for towns outside IS 875 Annex A is an estimate from listed towns within 300 km and is flagged for confirmation on IS 875 Fig. 1 (leave-one-out test: the estimate was too low for Bhuj, Kolkata and Guwahati).
- Seismic zone from the digitised map was lower than the code list for Cuddalore; listed towns always use the list and towns within 50 km of a listed town take the higher zone.
