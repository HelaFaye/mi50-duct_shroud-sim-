# Web, advanced workbench, and companion application

**Status:** product and deployment architecture  
**Current implementation:** simplified-by-default GitHub Pages UI with an opt-in advanced workbench  
**Companion applications:** planned; no desktop or mobile binaries are available yet

## 1. Product experience

The repository should expose two browser experiences and one companion-app family.

### Simple mode — default for GitHub Pages visitors

The default page should make sense to a visitor who is not an aerodynamicist or thermal engineer. It should expose only the choices needed for an initial shroud configuration:

- fan frame size;
- fan count (the current editor supports one through four);
- fan-row orientation;
- fan model selection;
- 3D preview and STL export;
- a small number of first-pass airflow results.

The result labels must say **estimate** or **screening result**. The bulk-air temperature-rise figure must explain that it is not GPU junction, HBM, VRM, or heatsink temperature. The initial resistance and card dimensions remain visibly identified as hypothetical, estimated, or unmeasured. Do not expose high-confidence styling or safe-operating claims for uncalibrated inputs.

Do not show the advanced parameter matrix, arbitrary curve entry, detailed solver assumptions, sensitivity/uncertainty controls, or acoustic calculation forms by default.

### Advanced browser workbench — explicit opt-in

The advanced entry point should be a conspicuous **hazard-stripe** control, labelled “Advanced workbench” and visibly distinct from ordinary navigation. It is an opt-in switch, not a hidden Easter egg. It should:

- use a high-contrast yellow/black diagonal stripe treatment;
- be keyboard accessible and expose its state to assistive technology;
- switch between the simple page and advanced browser workbench without losing current parameters;
- remember the visitor's choice locally, while a fresh browser profile always starts in simple mode;
- state that advanced controls may expose hypothetical/unvalidated assumptions.

The advanced browser workbench can offer the capabilities that are still suitable for client-side computation:

- full parametric shroud dimensions and validation;
- fan-curve and system-curve selection/input;
- reduced-order airflow and bulk-air energy-balance calculations;
- simple acoustic SPL budgeting;
- small sensitivity sweeps and bounded deterministic calculations when a faithful browser implementation exists;
- local JSON preset import/export, STL/SCAD export, URL-fragment state sharing, and lightweight visualizations.

A capability belongs in the browser only when its computational cost, memory footprint, browser APIs, and correctness can be bounded and tested across supported browsers. Heavy computations should not freeze the UI; use Web Workers or transferable data where useful. Browser-only features must degrade cleanly when an API is unavailable.

### Desktop/mobile companion — planned

The companion application is the supported route for capabilities that require native operating-system access, reliable device connectivity, background operation, or heavyweight local compute.

The app should reuse the browser frontend and the same versioned schemas for parameters, fan characterization, presets, simulation inputs, acoustic recordings, and result provenance. Do not fork the model mathematics between browser and app without parity tests.

## 2. Platform capability boundary

GitHub Pages is static hosting: it serves HTML, CSS, JavaScript, and assets. It does not run a project-controlled Python service, native binary, database, or long-running simulation process. Client-side JavaScript can still execute models locally and can use supported browser APIs, but it cannot turn Pages into a native device-control service.

| Capability | GitHub Pages simple mode | Advanced browser workbench | Desktop app | Mobile companion |
|---|---|---|---|---|
| 3D shroud preview and STL export | Yes | Yes | Yes | View/configure; export subject to platform testing |
| Basic airflow and bulk-air estimate | Yes | Yes | Yes | View results |
| Full curve editing and small deterministic sweeps | No | Yes | Yes | Limited editing/view |
| Local JSON import/export and presets | Yes | Yes | Yes | Yes, via app storage/share |
| Frequency analysis of uploaded WAV recordings | Not in simple mode | Suitable for bounded client-side analysis | Yes, including larger recordings | Limited recording/inspection |
| Reliable USB CDC fan-hub connection | No guarantee | Browser/API-dependent only | Primary supported path | Platform-specific; Android USB host may be possible, iOS needs separate validation |
| Persistent telemetry collection/background monitoring | No | No reliable background service | Yes | Yes, subject to OS background limits |
| Host GPU sensor integration (ROCm/NVML/vendor APIs) | No | No | Yes, through a local native helper | Via desktop/host relay or supported network telemetry |
| OpenFOAM RANS / CHT workloads | No | No | Primary supported path, with solver installed or provisioned | No local heavy CFD target |
| Transient CFD / FW-H aeroacoustics | No | No | Primary supported path | Submit/view jobs on a desktop or remote compute node |
| Large BEM/FEM meshes and batch uncertainty studies | No | Not a target | Yes, bounded by host resources | View/monitor only |

### Browser API caveats

- Web Serial is a secure-context API with limited browser availability and user-permission requirements. It is useful as an optional convenience path on supported desktop browsers, not as the only device-control implementation.
- WebUSB and WebHID have different device-class and browser-support constraints; test actual ESP32 USB descriptors and supported operating systems before choosing one.
- A static site can perform client-side numerical work, including Web Worker/WASM workloads, but it cannot host native OpenFOAM processes or keep a dependable background USB control loop alive after the page is closed.
- Local file import/export and browser storage are user-mediated/browser-origin scoped. They are not equivalent to unrestricted native filesystem access.

## 3. Companion application recommendation

**Evaluate Tauri 2 as the shared desktop/mobile shell.** It supports a web frontend with a Rust backend and targets Windows, macOS, Linux, Android, and iOS. This fits the existing static JavaScript frontend better than rewriting the UI immediately.

Recommended division:

### Shared frontend

Reuse the site components and pure JavaScript modules for:

- geometry parameters, preview, and exports;
- fan data presentation and source provenance;
- charts and simulation result presentation;
- advanced mode and simple mode;
- configuration and measurement workflows.

Keep the frontend independent of Tauri-specific APIs. Add a small capability adapter (browser, desktop, Android, iOS) rather than embedding native calls throughout existing modules.

### Desktop native backend

The desktop application should provide:

- USB CDC/serial device discovery and permission-aware connection management;
- framed protocol parser, telemetry logging, and command/response validation;
- host sensor adapters (ROCm SMI, NVML, OS sensors) with explicit source metadata;
- native file access for large datasets and simulation case directories;
- process/job orchestration for Python analysis and locally installed OpenFOAM;
- background monitoring, safe disconnect handling, logs, and crash/fault reporting;
- optional authenticated network connection to remote simulation machines.

The first desktop target should be Linux because the current engineering environment and OpenFOAM workflow are Linux-oriented. Add Windows and macOS after packaging and solver deployment are tested. A Tauri shell does not itself make OpenFOAM portable: solver installation, libraries, MPI, meshing dependencies, and supported execution environments need their own provisioned/versioned strategy.

### Mobile companion

Mobile should initially be a **monitor/configure/diagnose client**, not a miniature CFD workstation:

- discover and pair with a hub/router over the supported local network protocol;
- display RPM, duty, temperature, clock-lock, phase-error, and fault telemetry;
- adjust safe operating targets and curves with explicit confirmation and range validation;
- collect limited logs, show alerts, and expose standalone/fail-safe status;
- connect to a desktop simulation host to inspect or submit jobs.

Android USB host/OTG may be supported through native integration after testing real hardware. iOS USB CDC access and background behavior must be treated as separate feasibility work; network-based hub/router control is the default cross-platform mobile path until proven otherwise.

## 4. Shared engine and data contracts

The app must not introduce a second source of truth for physical models. Keep the solver interfaces and versioned input/output contracts in shared modules.

- Pure Python remains the initial home for fan-array dynamics, controls, spectral processing, uncertainty/sensitivity, and orchestration.
- OpenFOAM and acoustic solvers remain external, pinned execution tools with recorded versions and run manifests.
- Rust/Tauri provides the native boundary: device I/O, filesystem, process lifecycle, permissions, and OS integration.
- JavaScript provides the browser/UI layer and only the subset of numerical models explicitly maintained with parity tests.
- Use JSON/CSV plus documented binary measurement formats as interchange. Record schema version, source hashes, software version, units, coordinate conventions, calibration metadata, and model-fidelity labels.

Do not copy large CFD meshes or recordings into browser localStorage. Use native file paths and a job workspace in the desktop app; use explicit file selection in the browser.

## 5. Safety and control boundary

The website is a design and analysis tool, not the safety controller. It must never imply that leaving a browser tab open is required to keep a GPU cool.

- Actual fan control and fail-safe operation belong on the embedded hub firmware.
- Local hub curves and stall/overtemperature fail-safe behavior must continue if the website, phone, desktop app, Wi-Fi, router, or host GPU service disconnects.
- The desktop/mobile app sends bounded setpoints and configuration; hubs enforce limits and autonomous fallback.
- Any firmware update, array-wide control change, or phase mode that has not passed characterization requires explicit user action and status feedback.
- Never use an acoustic optimization objective to reduce airflow below a separately enforced thermal/safety constraint.

## 6. Current implementation state

The static site now has:

- a simplified quick-configuration experience as the default;
- a hazard-striped advanced-workbench toggle;
- quick fan size/count/row and fan-model selectors;
- a first-pass airflow and ideal bulk-air temperature-rise summary;
- the full parameter editor, detailed airflow/system controls, and first-order acoustic budget behind advanced mode;
- a desktop-only USB serial monitor panel behind the advanced mode toggle.

The Tauri 2 / Rust desktop shell is scaffolded under `apps/desktop/`. Its initial native backend can enumerate serial ports, connect read-only, stream raw RX chunks to the UI, and write timestamped JSONL capture files under the app data directory. There is no serial transmit command, decoded firmware telemetry protocol, fan-control command, or firmware updater. The app has not yet been hardware-tested or packaged for distribution.

The desktop app reuses the existing `site/` frontend. The native backend uses the Rust `serialport` crate and Tauri commands/events. See [`apps/desktop/README.md`](../apps/desktop/README.md).

The browser implementation does **not** include real frequency-resolved acoustic simulation, reliable native USB access, or OpenFOAM integration. The desktop app does not yet include GPU sensor adapters or local simulation-job orchestration. Mobile is still a planned monitor/configure client; this desktop scaffold is not yet a validated mobile application.

## 7. Acceptance checklist

- [ ] New browser profile opens in simple mode.
- [ ] Advanced toggle is keyboard accessible, screen-reader labelled, visibly hazard-striped, and preserves current settings.
- [ ] Returning from advanced to simple mode does not discard values.
- [ ] Browser refresh restores local mode choice and preset state without making advanced mode the default for new visitors.
- [ ] Simple result labels and caveats remain visible on desktop and mobile widths.
- [ ] Missing Web Serial/WebUSB/WebHID APIs do not break the site.
- [ ] Browser numerical code has deterministic tests and parity tests against the Python reference.
- [ ] Desktop USB disconnect, app crash, host suspend, and hub loss do not compromise embedded fail-safe cooling.
- [ ] Desktop simulation jobs record solver versions, inputs, hashes, and output fidelity.
- [ ] Mobile features are explicitly limited to tested OS capabilities; no unvalidated direct-USB or background claims.

## 8. References

- GitHub Pages is static HTML/CSS/JavaScript hosting: https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages
- Web Serial API availability and secure-context constraints: https://developer.mozilla.org/en-US/docs/Web/API/Web_Serial_API
- Tauri 2 overview: https://v2.tauri.app/start/
- Tauri 2 architecture and native backend boundary: https://v2.tauri.app/concept/architecture/
