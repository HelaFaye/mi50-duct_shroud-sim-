# Reduced-order lumped thermal network

**Status:** generic thermal RC network solver implemented; no MI50 thermal parameter set or physical thermal validation is supplied.

Implementation:
- `analysis/thermal/model.py` — Python reference implementation of evidence-tagged node/link/boundary types and transient/steady solvers, including per-link runtime boundary-resistance updates.
- `site/js/thermal.js` — browser port using the same snake_case JSON input contract and output fidelity labels.
- Advanced-only workbench in `site/index.html` and `site/js/app.js` — load a user-supplied network JSON, solve steady state, advance virtual time, and inspect node temperatures and energy flows.
- `tests/fixtures/thermal_network_v1_parity.json` — shared synthetic transient/steady output vector consumed by Python and Node.
- `tests/test_thermal_network.py` and `site/tests/thermal.test.mjs` — numerical, energy-balance, Python/JavaScript parity, validation and UI-contract tests.
- `schemas/thermal-network-v1.schema.json` — input network contract.
- `schemas/thermal-network-output-v1.schema.json` — result contract.
- `schemas/model-output-fidelity-v1.schema.json` — generic output fidelity and physical-validation record.

## Model

Each thermal node represents one lumped temperature state \(T_i\), heat capacity \(C_i\) in J/K, and applied heat input \(P_i\) in W. Internal thermal resistors connect nodes; boundary resistors connect nodes to fixed-temperature reservoirs.

The transient energy equation is:

\[
C_i \frac{dT_i}{dt} =
P_i +
\sum_j \frac{T_j-T_i}{R_{ij}} +
\sum_b \frac{T_b-T_i}{R_{ib}}
\]

where \(R_{ij}\) and \(R_{ib}\) are explicit thermal resistances in K/W. A boundary reservoir may represent ambient air, an inlet/outlet air node, a coolant, or a fixture. A boundary's temperature is a supplied evidence record, not inferred by the solver.

The transient implementation uses backward (implicit) Euler. For each step, it assembles and solves the coupled linear network:

\[
\left(\frac{C}{\Delta t}+G\right)T_{k+1}
=
\frac{C}{\Delta t}T_k+P+G_bT_b
\]

The steady-state solver removes the storage term and solves the corresponding linear conductance system. A steady-state solve rejects any connected component that has no path to a fixed-temperature boundary. A transient solve permits an unanchored component; it stores or redistributes energy without inventing a cooling path.

The result includes per-node temperatures and storage rates, signed heat flow through every internal and boundary resistance, total input/rejected/stored power, maximum node temperature, and the energy-balance residual:

\[
\epsilon_E =
\sum_i P_i
-
\sum_b Q_{b,\mathrm{out}}
-
\sum_i C_i\frac{T_{i,k+1}-T_{i,k}}{\Delta t}
\]

Positive boundary heat flow means heat leaves the modelled node and enters the reservoir. A negative value means the reservoir heats the node. Internal link flows are reported positive from `node_a` to `node_b`; those flows cancel in the total network balance.

## Evidence and inputs

Every numerical parameter is a `ParameterEvidence` record with a value, unit, classification, source and operating conditions. Optional standard uncertainty is not invented or propagated by this first implementation.

| Quantity | Required unit |
|---|---|
| Node thermal capacitance | J/K |
| Node initial temperature | degC |
| Node heat input | W |
| Internal/boundary thermal resistance | K/W |
| Boundary reservoir temperature | degC |

A negative heat input is permitted when explicitly supplied to represent heat extraction. Thermal capacitance and all resistances must be positive. Celsius is used for reported absolute temperatures; only temperature differences enter the linear resistance equations.

## Python/browser parity

The Python and browser implementations consume the same versioned JSON model structure and evidence record fields. The shared fixture exercises a two-node internal resistance, two paths to a common ambient reservoir, one implicit-Euler step, and a changed-input steady-state solve. Node and Python tests compare node temperatures, internal/boundary heat flows, stored heat and energy residual.

The Advanced browser panel deliberately starts with an empty model editor. Users must paste a network that conforms to the input schema; there is no bundled MI50 thermal preset. The browser implementation is a same-contract port for simulation convenience, not a separate source of thermal parameters.

## Airflow-indexed boundary resistance

The Python reference also supports a separate, data-driven coupling layer described in [`THERMAL_AIRFLOW_COUPLING.md`](THERMAL_AIRFLOW_COUPLING.md). A common-plenum total-flow result may select/interpolate a user-supplied effective boundary-resistance-versus-CFM map. The link requires its own calibration points, refuses out-of-range flow, and never infers convection from CFM. Interpolated resistance is marked derived; calibration uncertainty is not propagated in this first version. The browser thermal module mirrors the runtime per-boundary resistance setter, but the Advanced browser UI does not yet expose the map editor.

## Deliberate limits

This is a small, linear, lumped-parameter network. It assumes constant thermal resistances and capacitances over a solve. It does not calculate those parameters from geometry, materials, contact pressure, TIM thickness, fin efficiency, or fan airflow. It does not implement nonlinear radiation, temperature-dependent properties, phase change, spatial conduction fields, or CFD conjugate heat transfer. The dense linear solver is intended for small component networks, not a large spatial mesh.

**No default MI50 heat split or GPU/HBM/VRM thermal resistance/capacitance is included.** A generic node may be named GPU package, HBM, VRM, heatsink, shroud, or air, but naming a node does not establish its physical boundary or temperature. Those values require measurement, a documented derivation, or explicit hypothetical classification.

The fan-array airflow solver currently predicts a quasi-steady common-plenum flow/pressure operating point. It does not derive a surface heat-transfer coefficient. A user may connect a separately supplied air temperature and thermal resistance to a boundary, but the thermal solver does not claim that the air-side conductance follows from CFM. That coupling requires its own geometry/correlation/measurement evidence.

The model fidelity is `reduced_order_lumped_thermal_network`; physical validation status is always `not_physically_validated` for this implementation. Software tests verify matrix assembly, energy balance and deterministic execution only. They do not establish MI50 component temperatures or safe operating limits.
