# Fan-array airflow coupling (M4 first slice)

**Status:** implemented reduced-order software model; no measured MI50 system curve or physical fan-array validation is available.

Reference implementation: analysis/fan_array/airflow.py  
Tests: tests/test_fan_array_airflow.py  
Parent dynamics contract: FAN_ARRAY_MODEL_CONTRACTS.md  
Legacy screening solver: analysis/fan_operating_point.py

## Scope

This layer connects each fan's current operating RPM to its own P-Q curve. It does not collapse an unequal-speed or mixed-model array into one equivalent fan. Each fan contributes a separate pressure-flow curve; the array solver finds the common static pressure and individual flow contributions.

The model is quasi-steady. Advance the independent fan plants to a virtual time, attach explicit RPM evidence to each snapshot, then solve one airflow operating point. It does not model air-column inertia or pressure transients between snapshots. The Python result's total CFM can be passed to the optional user-calibrated thermal boundary map described in [`THERMAL_AIRFLOW_COUPLING.md`](THERMAL_AIRFLOW_COUPLING.md); the Advanced browser thermal panel now exposes an optional Rth-versus-total-CFM calibration map. It does not infer the map or supply MI50 calibration values; the user must provide the measured or explicitly hypothetical table and reapply it after any new airflow solve.

## Browser workbench

The same common-plenum equations are ported to `site/js/fan_array_airflow.js` and exposed in an Advanced-only workbench. Four branches can select separate catalog P-Q curves. Each branch displays an explicit operating RPM, evidence classification, source, and operating conditions. The curve reference RPM and source SHA-256 are inherited from the selected catalog entry; any different operating RPM is scaled with the declared affinity-law model.

The browser airflow solver is intentionally independent of the synthetic transient fan plant and virtual controller. The RPM values are supplied directly by the user with evidence records; they are not read from the demo fan's tach trace. This prevents a generic 1200 RPM synthetic fan response from being silently paired with an unrelated manufacturer fan curve.

The system input can be the quadratic one-point screening approximation or a user-entered tabulated system curve. The result table reports every fan's individual flow at the common pressure, its speed ratio, and the source/RPM evidence used. The pressure residual is shown explicitly. The default quadratic point remains hypothetical.

The shared input/output vector in `tests/fixtures/fan_array_airflow_v1_parity.json` is consumed by a Python test and Node test. It checks an unequal-speed, mixed-P-Q two-fan array against the Python reference result. Separate browser tests cover equal four-fan sharing, tabulated system data, evidence checks and no-extrapolation failures.

## Explicit speed-scaling model

A supplied P-Q curve is valid at its stated reference speed. When the current operating speed differs, the first implementation applies the fan affinity laws under a similarity assumption:

\[
Q_i(n) = Q_{i,0}\frac{n}{n_0}
\]

\[
\Delta p_i(Q;n) =
\left(\frac{n}{n_0}\right)^2
\Delta p_{i,0}\left(Q\frac{n_0}{n}\right)
\]

Here n0 is the reference speed, n is the per-fan operating RPM, and the subscript 0 denotes a point on the supplied reference P-Q curve. This is an explicitly named derived model, not a manufacturer or measured curve at the new RPM. It assumes unchanged fan geometry and sufficiently similar operating conditions. Its validity envelope has not been physically characterized for this project.

The input must carry separate ParameterEvidence records for reference RPM and operating RPM. The snapshot adapter verifies that the operating-speed evidence value equals the snapshot RPM; it does not invent its classification or uncertainty. PWM is not used as a substitute for RPM.

## Common-plenum solve

All fan inlets are assumed to see the same inlet static pressure and all outlets the same discharge static pressure. At a trial common pressure p, each fan's strictly decreasing P-Q curve is inverted to obtain Qi(p):

\[
Q_{\mathrm{total}}(p)=\sum_i Q_i(p)
\]

The solver finds the pressure satisfying:

\[
p = \Delta p_{\mathrm{system}}(Q_{\mathrm{total}}(p))
\]

The output retains each fan's ID, model ID, curve source, reference and operating RPM evidence, speed ratio, and individual flow. A common pressure result is not a claim that every fan has equal flow.

Strictly decreasing fan pressure is required by the pressure-to-flow inverse. The input curve domain is validated and never extrapolated. The system curve is likewise range-checked. The original identical-fan solve_operating_point() implementation remains unchanged; tests compare its equal-speed/equal-curve cases against this solver.

## Deliberate limits

The first slice supports only positive-RPM, non-faulted fans in a common-plenum, parallel arrangement. It rejects stopped or faulted snapshots. Treating a stopped fan as zero delivered flow would ignore its passive blockage and possible reverse flow, so it is not silently done.

Not modelled:

- individual inlet/outlet branch pressure losses;
- different fan locations or local inlet obstruction;
- duct transitions, leakage, bypass, recirculation, or outlet interaction;
- stall/backflow through an inactive fan;
- pressure/flow transient dynamics;
- fan-to-fan aerodynamic interaction or nonuniform shroud flow;
- coupled uncertainty propagation from fan curves, RPM, and system resistance.

The quadratic system reference remains a screening approximation. The repository's MI50 system-curve CSV remains header-only; a synthetic example or user-supplied hypothetical resistance must not be presented as a measured MI50 curve.

## Verification and fidelity

The tests use synthetic P-Q curves and synthetic RPM evidence. They verify the single-fan result and identical equal-speed parallel case against the existing solver, individual flow under unequal RPM, affinity scaling, tabulated system curves, and fail-closed handling for invalid domains, short system curves, stopped/faulted fans, and reverse-flow cases.

Model fidelity is reduced_order_common_plenum_affinity_law. Passing software tests does not establish the affinity-law model's accuracy for any particular fan, validate a physical shroud, or provide GPU/HBM/VRM temperature predictions.
