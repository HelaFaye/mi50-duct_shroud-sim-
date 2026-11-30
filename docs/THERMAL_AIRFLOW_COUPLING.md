# User-calibrated airflow-to-thermal boundary coupling

**Status:** Python reference coupling is implemented as a data-driven resistance map. It does not calculate a convection coefficient from fan speed or geometry, and it contains no default MI50 air-side calibration.

Implementation:
- \`analysis/thermal/airflow_coupling.py\` — validates a user-calibrated effective thermal resistance versus total airflow curve, derives flow evidence from a common-plenum operating point, and updates one thermal boundary link.
- \`analysis/thermal/model.py\` — supports runtime updates of an individual boundary-link resistance without resetting node temperatures; \`reset()\` restores the configured value.
- \`site/js/thermal.js\` — mirrors the runtime boundary-resistance setter and uses the updated value in transient and steady calculations. The current browser UI does not yet expose the map editor.
- \`schemas/airflow-thermal-resistance-v1.schema.json\` — input contract.
- \`schemas/airflow-thermal-resistance-output-v1.schema.json\` — applied-map result contract.
- \`tests/test_thermal_airflow_coupling.py\` — synthetic interpolation, provenance, no-extrapolation, state-update and schema tests.

## Model contract

The airflow side supplies a \`FanArrayAirflowOperatingPoint\` from \`solve_fan_array_airflow()\`. Its total flow is wrapped as \`ParameterEvidence\` with unit CFM and classification \`derived\`. The source and operating conditions retain the common-plenum model fidelity, system model/source, and fan curve references. This value is explicitly **not** relabelled as a measured airflow result.

For each thermal boundary link, the user supplies a separate calibration curve:

| Input | Unit | Constraint |
|---|---|---|
| Total airflow | CFM | Non-negative, strictly increasing across the map |
| Effective thermal boundary resistance | K/W | Positive |
| Calibration point provenance | — | Source, conditions and classification required |

The map is specific to the component/surface/air path represented by that boundary. If two component nodes share the same ambient reservoir, each boundary link may use its own calibration curve and is selected by its configured boundary index. The index refers to the order of the boundary links in the thermal network input.

For an airflow value \(Q\) bracketed by calibration points \((Q_0,R_0)\) and \((Q_1,R_1)\), the first implementation uses linear interpolation:

\[
R_{\mathrm{th}}(Q)=R_0+
\frac{Q-Q_0}{Q_1-Q_0}(R_1-R_0)
\]

The selected thermal boundary resistance is updated in place; component temperatures and virtual time are preserved. A subsequent implicit-Euler step or steady-state solve uses the new resistance. Reset restores the original resistance specified in the network configuration.

## Evidence and failure behavior

- Exact calibration points preserve their supplied resistance evidence classification and optional standard uncertainty.
- Interpolated resistance is classified as \`derived\`; its source names the curve and bracketing point sources.
- Calibration-point standard uncertainty is not propagated. The application result explicitly reports \`not_propagated\`; no uncertainty value is invented.
- Airflow outside the supplied map range is rejected. There is no extrapolation, nearest-point clamping, or silent use of a quadratic resistance.
- Non-increasing airflow points, invalid units, non-positive resistance, missing provenance, unknown boundary indices, and non-finite values are rejected.

The returned application record contains the flow evidence, selected thermal boundary, derived/measured resistance evidence, bracket and interpolation fraction, curve source, model fidelity, physical-validation status and uncertainty-propagation status.

## Deliberate limits

This is an **empirical calibration interface**, not a heat-transfer correlation. It does not infer \(h\), \(UA\), fin efficiency, Reynolds number, Nusselt number, pressure-to-flow conversion, or a thermal resistance from geometry. It does not model local velocity distributions, recirculation, bypass, per-fin flow, or fan-to-fan aerodynamic interaction. A total-CFM map is only applicable when the calibration represents the same relevant airflow arrangement.

No MI50 GPU/HBM/VRM heat split or thermal resistance map is bundled. A hypothetical map produces a hypothetical/derived result, not physical validation. The common-plenum solver itself is reduced-order and inherits its affinity-law and common-pressure assumptions. A physically useful MI50 prediction still requires measured component heat loads, measured or justified thermal capacitances, boundary temperatures, and airflow-indexed thermal calibration for the relevant heatsink/shroud geometry.

The Python coupling layer is the reference implementation. The browser Advanced panel exposes the same optional user-calibrated map and passes the most recent common-plenum result into the selected boundary link. The applied map is invalidated for use when a newer airflow result is calculated; the user must explicitly reapply it. The browser does not bundle a default calibration.
