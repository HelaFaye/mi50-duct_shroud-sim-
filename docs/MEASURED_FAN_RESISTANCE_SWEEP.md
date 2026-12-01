# Measured-fan parametric system-resistance sensitivity

_Status: deterministic Python/browser screening and the 1,152-case example report are implemented and CI-verified; all system-resistance values remain explicit hypothetical inputs. No MI50 system curve is measured._

## Purpose

The separate Python tool, analysis/measured_fan_sensitivity.py, evaluates raw measured fan curves over a caller-selected family of quadratic system-resistance scenarios. It is distinct from M3's affinity-law sensitivity engine and M2 uncertainty propagation.

This permits comparison of the four imported Noctua Cybenetics datasets without inventing an MI50 cooler pressure-drop curve. It answers conditional questions such as how a measured fan table behaves as the assumed system resistance increases or decreases. It does not identify which resistance scenario represents an MI50.

## Inputs and scenario definition

Each dataset is supplied as a separate ID=PATH pair:

| Dataset ID | Fan | Cybenetics report | Raw records |
|---|---|---:|---:|
| nf_a12x25 | NF-A12x25 | 25FN4A | 80 |
| nf_a12x25_hs | NF-A12x25 HS | 25FN125A | 80 |
| nf_a12x25_g2 | NF-A12x25 G2 | 25FN195A | 80 |
| nf_a14x25_g2 | NF-A14x25 G2 | 25FN140A | 72 |

The caller explicitly supplies measured PWM settings, identical parallel-fan counts, a base quadratic reference pressure and total reference flow, positive resistance multipliers including 1.0, and a baseline PWM/fan count present in the scenario grid.

For base pressure p_ref at reference total flow Q_ref:

\[
K_0 = \frac{p_\mathrm{ref}}{Q_\mathrm{ref}^2}.
\]

Each scenario uses:

\[
K_s = m_s K_0,\qquad \Delta p_s(Q)=K_s Q^2.
\]

Only the coefficient changes; the reference flow and curve family remain fixed. This is an explicit screening assumption, not evidence that a geometric change scales the system curve uniformly.

An illustrative grid is 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4. These are dimensionless scenario choices, **not a confidence interval, probable range, tolerance, or measured bracket**. The example uses 2 mmH₂O at 50 CFM only to remain comparable with the editor's existing hypothetical reference.

## Reproducible four-dataset example

Run from the repository root:

~~~bash
mkdir -p results
python3 -m analysis.measured_fan_sensitivity \
  --dataset nf_a12x25=data/fan_curves/noctua_nf_a12x25_cybenetics_25FN4A_raw.csv \
  --dataset nf_a12x25_hs=data/fan_curves/noctua_nf_a12x25_hs_cybenetics_25FN125A_raw.csv \
  --dataset nf_a12x25_g2=data/fan_curves/noctua_nf_a12x25_g2_cybenetics_25FN195A_raw.csv \
  --dataset nf_a14x25_g2=data/fan_curves/noctua_nf_a14x25_g2_cybenetics_25FN140A_raw.csv \
  --pwms 20,30,40,50,60,70,80,90,100 \
  --fan-counts 1,2,3,4 \
  --system-resistance-multipliers 0.25,0.5,0.75,1,1.5,2,3,4 \
  --system-pressure-mmh2o 2.0 \
  --system-reference-flow-cfm 50 \
  --baseline-pwm 100 \
  --baseline-fan-count 2 \
  --output results/measured_fan_resistance_screening.json
~~~

This grid contains 1,152 scenarios (4 datasets × 9 PWM settings × 4 fan counts × 8 multipliers). It deliberately omits the stalled NF-A12x25 10% table from the common grid. The raw source remains unchanged, and the measured-curve loader continues to reject that setting when explicitly requested.

## Executed default-grid result

The default 1,152-case grid was generated successfully by report workflow [46606563253](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46606563253). The complete JSON, including raw-source SHA-256 values and every scenario row, is available as the [`measured-fan-resistance-screening` Actions artifact](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46606563253/artifacts/15466011900) (artifact ID `15466011900`, 226,231 bytes, expires 2026-12-31).

The run used the documented hypothetical 2 mmH₂O at 50 CFM base reference, measured PWM settings 20–100% in 10-point steps, fan counts 1–4, resistance multipliers 0.25, 0.5, 0.75, 1, 1.5, 2, 3, and 4, and a per-dataset baseline of 100% PWM / two fans / multiplier 1.0.

| Dataset | Baseline total flow | Grid total-flow span | Change vs own baseline | Unique | Multiple | No root | Coincident | Errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| NF-A12x25 (25FN4A) | 44.232 CFM | 2.99–88.46 CFM | −93.2% to +100.0% | 288 | 0 | 0 | 0 | 0 |
| NF-A12x25 HS (25FN125A) | 50.159 CFM | 5.21–100.32 CFM | −89.6% to +100.0% | 288 | 0 | 0 | 0 | 0 |
| NF-A12x25 G2 (25FN195A) | 47.508 CFM | 4.16–95.02 CFM | −91.2% to +100.0% | 288 | 0 | 0 | 0 | 0 |
| NF-A14x25 G2 (25FN140A) | 44.454 CFM | 3.25–88.91 CFM | −92.7% to +100.0% | 288 | 0 | 0 | 0 | 0 |

All **1,152/1,152 scenarios** had exactly one isolated mathematical intersection. That is a result for this chosen input grid only; it does not establish how a physical MI50 behaves outside these assumptions. The baseline and flow-span values must not be read as measured airflow limits, probable ranges, uncertainty intervals, or evidence that the fan products are directly interchangeable. The Cybenetics/MI50 fixture pressure-reference compatibility remains unverified.

The matching regression workflow [46606563307](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46606563307) passed Python 3.10/3.12/3.14, 193 Python tests, browser-entry syntax validation, and 23 Node browser tests on each matrix job.

## Baselines and comparisons

Each fan dataset receives its own baseline: the selected PWM, fan count, and resistance multiplier 1.0. This avoids treating products with different frame sizes and source test envelopes as interchangeable.

Relative changes are emitted only when both baseline and scenario each have exactly one isolated mathematical intersection. For no-root, multiple-root, coincident, or solver-error cases, relative comparisons are unavailable with an explicit reason. The tool never selects one root to manufacture a relative comparison.

Each scenario retains the measured solver's status, full common flow domain, all roots, interpolated point-level RPM/current/power, and array electrical estimates. Array current and power remain per-fan telemetry multiplied by fan count; they are not multi-fan measurements. No affinity-law RPM scaling is applied. The mathematical intersection assumes compatible static-pressure measurement bases and reference planes; the Cybenetics static-pressure label alone does not establish compatibility with a future MI50 fixture.

## Browser editor and automated report artifact

When a measured Noctua fan curve is selected in the browser editor, the M8 panel appears below the normal operating-point results. It evaluates **all four** embedded Cybenetics datasets, independently of which measured fan is selected for the single operating-point display.

The panel exposes the PWM list, parallel fan counts, resistance multipliers, base quadratic reference pressure/flow, and per-dataset baseline PWM/fan count. Its initial values reproduce the 1,152-scenario example above. It summarizes each dataset's baseline flow, grid-wide total-flow span, relative change from that dataset's own baseline, and intersection-status counts; the complete report can be exported as JSON. The flow span covers only scenarios with exactly one isolated mathematical intersection and describes this hypothetical scenario grid, not a physical MI50 operating envelope. Input changes invalidate the previous downloadable report until the sweep is run again.

The browser implementation is in `site/js/measured_fan_sensitivity.js`; it calls the existing measured-fan segment solver and does not alter the normal editor solver path. Browser regression tests include the complete 1,152-case default grid across all four raw datasets, plus checks that each dataset's displayed baseline airflow, grid-wide flow span, and baseline-relative flow range match the expected report values. CI [46607656026](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46607656026) passed all 24 Node tests and 193 Python tests on Python 3.10, 3.12, and 3.14.

The dedicated workflow `.github/workflows/measured-fan-screening.yml` runs the same Python CLI grid on pushes affecting this workstream and on manual dispatch. It creates the full JSON under `results/`, writes a per-dataset summary to the workflow run summary, and uploads the JSON as the `measured-fan-resistance-screening` artifact for 30 days. The generated result is an artifact rather than a checked-in simulation claim; its source hashes and complete scenario rows remain in the JSON report.

## M9 browser resistance-response visualization

The M9 view selects one dataset, actual measured PWM setting, and parallel-fan count from the M8 scenario report. It plots total airflow and estimated array electrical power separately against the system-resistance multiplier. The multiplier axis is logarithmic because the inputs represent multiplicative changes from a shared hypothetical base reference.

The response selector is implemented in `site/js/measured_fan_response.js`; SVG rendering is in `site/js/measured_fan_response_chart.js`. The view consumes M8 report rows and does not alter the measured-fan solver. Regression CI [46636628214](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46636628214) passed Python 3.10/3.12/3.14 with 193 Python tests and all 27 browser-module tests in each matrix job.

Only rows with status `unique_intersection`, exactly one mathematical intersection, and exactly one root record provide numeric chart values. A multiple-root scenario is not reduced to its first root. No-root, coincident, solver-error, and missing-scenario rows remain visible in the detail table and create gaps in the response lines.

Array electrical power remains a per-fan telemetry interpolation multiplied by fan count. It is an estimate, not a direct multi-fan measurement. The plotted resistance values remain hypothetical; this chart does not establish the MI50 pressure-drop curve, compatibility of pressure reference planes, installed airflow, or thermal performance.
## Interpretation limits

- **No MI50 resistance is inferred.** The reference and multipliers are hypothetical scenario inputs.
- **No fan curve is repaired.** Source ordering, signed terminal pressure, local pressure reversals, and source hashes are retained.
- **No extrapolation is allowed.** Operating points outside the measured common fan-flow domain are not invented.
- **Pressure-reference compatibility remains an assumption.** The fan and hypothetical system curves are mathematically compared as compatible static-pressure ordinates; no MI50 fixture pressure-plane equivalence has been demonstrated.
- **Multiple roots remain multiple mathematical intersections.** They are not proof of multiple stable physical states.
- **No uncertainty is synthesized.** Resistance multipliers are deterministic scenario choices, not random variables or uncertainty bounds. Cybenetics apparatus uncertainty is not converted into pointwise distributions.
- **No thermal conclusion is generated.** This module does not calculate GPU, HBM, VRM, or heatsink temperatures.
- **No separate shroud K is added.** The quadratic scenario represents the total assumed system resistance for this analysis.

All outputs must remain labelled **conditional screening under hypothetical system resistance**, not measured MI50 airflow, validated cooling performance, or uncertainty coverage.
