# MI50 system-resistance measurement protocol

_Status: measurement protocol and capture templates prepared; no MI50 system-curve measurements have been recorded._

## 1. Purpose and model contract

The system curve supplied to the operating-point solver is the pressure drop required to move **total volumetric flow** through the passive airflow path associated with one exact cooler/shroud configuration.

For this project, that path may include the inlet transition, fan mounting plate/openings, shroud, seals, both MI50 fin fields, and the outlet. Record exactly which components are included. Do not assume the black heatsink and silver vapor-chamber fin field have identical flow resistance.

The production fan's pressure rise is a separate input from its fan P–Q curve. Do not include that fan pressure rise in the system pressure-drop measurement. An external blower/flow bench is preferred because it can drive the passive assembly independently of the fan being evaluated. A production fan may be used as a flow source only when the pressure measurement isolates the passive system drop and the method is fully documented.

The solver interprets system pressure as a non-negative, non-decreasing static-pressure drop versus total flow. Its input CSV remains:

~~~csv
flow_cfm,static_pressure_mmh2o
~~~

The included solver template remains header-only until actual measurements have been reduced and qualified.

## 2. Freeze the physical configuration

Assign a unique specimen ID and configuration ID to every run. Keep MI50 16 GB and 32 GB specimens, board/cooler revisions, and modified assemblies separate unless physical equivalence has been demonstrated.

Record at minimum:

- card SKU/memory capacity, board vendor/revision, specimen identity, and cooler identity;
- assembled/deshrouded state and the exact cooler/fin assembly fitted;
- shroud preset or CAD source, geometry/export SHA-256, fan plate/opening count, opening dimensions/spacing, orientation, and transitions;
- seals, gaskets, bypass paths, leakage checks, and any intentional openings;
- airflow direction and a component-by-component list of what is inside the measured system boundary.

Do not silently reuse a curve after changing shroud geometry, inlet area, fan opening layout, seals, cooler assembly, or outlet restriction. Create a new configuration ID or explicitly justify equivalence.

## 3. Define pressure and flow reference conditions before testing

### Pressure

Measure differential **static** pressure across the passive system, with the upstream and downstream planes explicitly identified. Define the sign convention as:

**Δp_system = p_static,upstream − p_static,downstream**

A positive value is a pressure loss in the flow direction. Preserve the instrument's native signed reading in the raw log; never apply an absolute value to make a result positive.

Document the pressure-tap locations, tap orientation/geometry, tubing, instrument range and resolution, calibration record, zero checks, and any velocity-pressure correction. Do not substitute a pitot velocity-pressure reading for static pressure.

The pressure quantity and reference planes must be compatible with the fan curve used in the solver. The Noctua Cybenetics provenance record identifies the Long Win LW-9266 apparatus and a static-pressure basis, but the repository does not establish every fan-test pressure plane or correction needed to prove compatibility with a future MI50 fixture. Keep fan-curve reference compatibility as **unverified** until the report method and the MI50 fixture are compared. A matching unit label is not sufficient evidence.

### Flow

Measure total flow through the full passive assembly. Record the flow instrument, native unit, calibration, range, resolution, and uncertainty. State whether the reported flow is actual volumetric flow at test conditions or standardized/corrected flow. Record ambient temperature, barometric pressure, and relative humidity where available, plus the reference conditions and correction method for any standardized flow.

The fan and system flow coordinates must use the same volumetric-flow basis. Do not convert actual to standard CFM, or vice versa, without recording the reference conditions and calculation. Do not infer an unreported correction from a fan report.

### Units

Keep native readings in the raw measurement log. The solver input uses CFM and mmH₂O. For a pressure reading in Pa, use the documented conversion:

**mmH2O = Pa / 9.80665**

Record the conversion in the run metadata and derived-data notes. Do not round the raw values in the capture log. Cybenetics mmAq values are treated as nominally equivalent to mmH₂O by the existing measured-fan path; that convention does not remove the need to document the system instrument's pressure unit and conversion.

## 4. Test setup and acquisition

Use an external flow bench or other independently controlled source to drive air through the passive assembly. Arrange the fixture so that the auxiliary blower's own pressure rise and unrelated fixture losses are not included in the differential pressure attributed to the MI50 system. Use flow conditioning and suitable plenums/taps where needed to obtain representative measurements; document the actual arrangement rather than assuming ideal flow.

Keep the MI50 specimen unpowered for passive resistance characterization. Do not run a GPU load outside known safe operating limits to obtain airflow data. The test fixture must prevent bypass leakage around the assembly and must not deform or obstruct the fin fields.

Before the sweep:

1. Photograph the full rig and both pressure-tap locations.
2. Verify the flow direction, seals, tap labels, instrument ranges, and calibration records.
3. Record pressure zero before the sweep and repeat the zero check after the sweep (and during it if drift is suspected).
4. Record the instrument warm-up/stabilization procedure and how steady state is judged.
5. Record the test source and control method. Do not treat its control setting as a measurement of flow.

Acquire enough stable points to cover the flow domain relevant to the intended fan configurations. Include repeated observations and, where practicable, both increasing- and decreasing-flow sweeps to reveal repeatability, drift, or hysteresis. There is no project-approved universal point count: coverage must be justified against the intended operating range and observed curve shape. Record every acquired observation in acquisition order, including rejected or unsettled observations, with its status explained.

At every point, record total flow, signed differential static pressure, timestamp, sweep direction, repeat index, ambient conditions, and whether steady state was achieved. Preserve zero-check readings separately or identify them unambiguously; do not disguise them as ordinary flow points.

## 5. Raw log, metadata, and solver-curve reduction

Use both templates:

- **data/system_curves/mi50_system_curve_run_metadata_template.json** for specimen, configuration, measurement-plane, instrument, calibration, environment, and flow-basis metadata.
- **data/system_curves/mi50_system_curve_measurement_log_template.csv** for every raw point/repeat in original acquisition order.

Do not overwrite raw logs. Copy the templates to run-specific filenames and retain the originals unchanged.

The reduced solver curve is a separate derived artifact:

1. Review the raw run for invalid, unsettled, out-of-range, or instrument-fault observations. Keep them in the raw log and explain exclusions.
2. Group legitimate repeat observations by the intended flow condition. Document the repeat aggregation method and retain all source observations. Do not average unrelated flow conditions together.
3. Convert the accepted flow and pressure readings to CFM and mmH₂O using the declared basis and conversions.
4. Order the **derived** points by increasing flow, while preserving the raw log's acquisition order. The solver requires strictly increasing flow coordinates.
5. Add the exact (0, 0) system anchor required by the solver as a model convention. Preserve any actual zero-flow instrument readings in the raw log as zero checks; do not present the model anchor as an independent measured point.
6. Check that pressure is non-negative and non-decreasing with flow, with a positive pressure drop at the final point. The solver will reject a system table that violates its contract.

Do not sort, clip, smooth, isotonic-regress, or otherwise repair the raw data. If repeat-aggregated data still contain pressure reversals, investigate zero drift, flow uncertainty, tap placement, fixture behavior, leakage, and repeatability. Do not force the data through the existing monotonic system-curve validator. A different system-curve model or solver contract would require a separate reviewed change with the raw data retained.

The derived file should use a configuration-specific name, for example **data/system_curves/mi50_system_curve_<configuration-id>.csv**. Record its SHA-256, the raw-log SHA-256, metadata filename/hash, exclusions, aggregation, conversions, anchor treatment, and reviewer decision in the run metadata.

## 6. Shroud-loss handling

For the measured-fan browser solver, the separate shroud-loss coefficient must remain **K = 0**; the measured-fan v1 path explicitly rejects nonzero K.

For a system curve that includes the shroud and cooler, this is also the correct accounting boundary: the measured curve already contains those passive losses. Adding the same shroud loss again would double-count it. Do not set K to zero because the loss is known to be zero; set it to zero because the measured system curve already accounts for the included geometry.

If a future run intentionally measures only part of the passive path and relies on a separate analytical shroud-loss term, that is a different measurement boundary and must be separately reviewed. The current measured-fan browser path does not support combining that partial measured curve with nonzero K.

## 7. Uncertainty and M2 boundary

Record calibration certificates, instrument resolution, calibration dates, stated uncertainty, coverage factor, validity range, zero drift, repeatability, environmental conditions, and any known shared effects. Keep apparatus-level uncertainty distinct from pointwise uncertainty and from repeatability.

Do not copy the Cybenetics ±0.6727 Pa apparatus statement into the MI50 system data. It belongs to those fan-test reports and is not an uncertainty specification for a different flow bench.

Do not create an M2 system-curve sidecar from guessed distributions or by treating every point's instrument uncertainty as independent. First evaluate the system test's uncertainty sources, common calibration effects, point-to-point correlations, flow/pressure coupling, corrections, and dependencies with any fan source. Then follow the accepted UNCERTAINTY_MODEL_SPEC.md contract. Until this is done, the deterministic curve may be used only with its uncertainty limitations stated.

## 8. Acceptance gate for a measured MI50 system curve

A candidate curve is ready for solver use only when all of the following are true:

- specimen and configuration IDs are unambiguous and the tested air path matches the intended modeled configuration;
- upstream/downstream static-pressure planes, sign convention, flow basis, and fan-curve compatibility are documented;
- instrument IDs, calibration records, ranges, resolutions, zero checks, ambient conditions, and uncertainty statements are retained;
- raw data and acquisition order are preserved, with repeat observations and exclusions explained;
- the derived table has a documented reduction path, source hashes, exact solver anchor, increasing flow, non-decreasing pressure, and sufficient flow-domain coverage;
- the solver accepts it without extrapolation, clipping, smoothing, or hidden repair;
- the result is labelled as a measured passive-system curve for the identified specimen/configuration, not as a universal MI50 curve.

A curve passing this gate is still not a complete thermal or acoustic validation. Installed fan interaction, flow maldistribution, bypass, recirculation, transient behavior, and component temperatures remain separate questions.
