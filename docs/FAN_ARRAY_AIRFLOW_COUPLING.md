# Fan-array airflow coupling (M4 first slice)

**Status:** implemented reduced-order software model; no measured MI50 system curve or physical fan-array validation is available.

Reference implementation: analysis/fan_array/airflow.py  
Tests: tests/test_fan_array_airflow.py  
Parent dynamics contract: FAN_ARRAY_MODEL_CONTRACTS.md  
Legacy screening solver: analysis/fan_operating_point.py

## Scope

This layer connects each fan's current operating RPM to its own P-Q curve. It does not collapse an unequal-speed or mixed-model array into one equivalent fan. Each fan contributes a separate pressure-flow curve; the array solver finds the common static pressure and individual flow contributions.

The model is quasi-steady. Advance the independent fan plants to a virtual time, attach explicit RPM evidence to each snapshot, then solve one airflow operating point. It does not model air-column inertia or pressure transients between snapshots.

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
