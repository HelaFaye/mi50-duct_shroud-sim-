# AGENTS.md

These shared rules apply throughout this repository. More-specific nested AGENTS.md files add or specialize rules for their subtree. Follow the repository's CONTRIBUTING, security, build, and test documentation too.

## 1. Understand the actual repository state
- Read this file, README, relevant architecture/design docs, contribution/build/test instructions, and the source involved. Trace call paths, data flow, ownership, and external contracts before editing.
- Inspect active branch, tracking/upstream refs, recent commits, status, staged/unstaged diffs, untracked/generated files, remotes, and submodules. Do not assume the default branch is active.
- Preserve user/other contributors' work. Never reset, clean, force-checkout, force-push, or overwrite changes for convenience. Fetching is not permission to merge or rebase.
- Verify actual source revisions, dependency pins, target architecture, board/device/game revision, and runtime configuration. Treat old notes, names, summaries, and third-party claims as leads, not proof.

## 2. Make small, evidence-led changes
- Prefer the smallest fix for a demonstrated problem. Follow existing architecture, APIs, naming, formatting, resource, timing, and compatibility constraints; avoid speculative abstractions and unrelated cleanup.
- Do not invent measurements, pinouts, register meanings, protocol behavior, supported versions, or performance results. Label facts, measurements, derived values, estimates, hypotheses, and plans distinctly.
- Before changing APIs, wire/file formats, binary layouts, persistent data, or cross-repository contracts, identify consumers and compatibility/migration consequences.
- Add focused regression coverage for confirmed bugs. Keep unrelated refactors separate.

## 3. Plans, progress, and handoffs
- For substantial work, read the existing plan, progress/status log, decisions, and handoff first. Continue the existing record; do not create competing documents.
- Update plans when scope, priority, dependencies, or sequence change. Update progress as evidence arrives. At the end of each work session/turn that advances the project, update the relevant progress and handoff.
- Record date, changes/rationale, exact files/commits, commands and CI run links, observed results, unresolved questions, and what remains unverified.
- A handoff must work without chat history: branch/ref and commit, worktree caveats, authoritative docs, verified facts, failed/blocked checks, artifacts/logs, risks, and ordered next steps.
- Do not create tracking docs for trivial edits. Keep README, roadmap, issues, plan, progress, and handoff status consistent.

## 4. Verify the actual target
- Identify target architecture, OS, toolchain, SDK/framework, board/device revision, runtime, and configuration. Run narrow tests first, then broader affected build/integration checks.
- Inspect output and exit status. Run applicable format, lint, static analysis, sanitizer, unit/integration, packaging, generated-file, and diff/whitespace checks.
- Use the most accurate emulator for the actual target/peripherals; prioritize fidelity over raw speed, then optimize runtime. Prefer running the real target firmware/software image over host-only approximations when supported.
- For ESP32 firmware, use qemu_esp32 for ESP32-S3/C5 checks when its SoC/board/peripheral models cover the path. Preserve chip differences; one variant's model does not prove another.
- For GBA behavior, use mGBA or another validated GBA emulator. For other non-x86 targets, select an emulator that models that actual architecture/peripherals.
- A host build, x86 CI, mock, simulator, emulator, static analysis, or ERC/DRC pass proves only what that method covers. Use physical hardware for electrical, analog, RF, thermal, acoustic, mechanical, sensor, or timing claims not faithfully modeled.
- Report exactly what passed, failed, was skipped, and remains unverified. Compilation alone does not prove runtime, compatibility, safety, or performance.

## 5. Integrate CI into existing workflows
- Before adding a workflow, inspect .github/workflows, triggers, jobs, matrices, permissions, and reusable workflows.
- When an existing workflow has the right trigger and purpose, add the check as a step, job, matrix entry, or reusable-workflow call. Do not duplicate triggers or repeat setup/build/test work in a separate workflow.
- Add a separate workflow only for a genuinely distinct trigger, permission boundary, schedule, runtime/isolation need, or lifecycle that materially benefits from separation; document why.
- Add deterministic regression tests and CI for reproducible defects. Use fixtures/mocks for external services/hardware; routine CI must not depend on live endpoints or destructive device operations.
- For non-x86 targets, use an appropriate emulator, cross-toolchain, container, or correctly configured self-hosted runner. Keep hardware and long performance runs separate from fast regression gates.
- Verify the workflow on the actual PR/branch head and inspect logs/artifacts. A workflow file or queued job is not a passing test.

## 6. Review upstream and dependencies regularly
Applies to forks and to copied/vendored code, submodules, patches, generated code, and material dependencies.
- At least monthly while an integration is active, and before releases/major integration work, check authoritative upstream commits, supported branches, tags/releases, changelogs, compatibility notes, security advisories, and fixes for known local issues.
- When touching an upstream-derived component, check again; compare the exact local pin/vendor/submodule revision with the relevant upstream revision. Verify the real source repository and fork parent.
- Record date, upstream repository and exact refs/versions inspected, relevant changes, and whether adopted/deferred/rejected with reason. Use existing dependency/plan/progress/handoff docs; add a tracker only when useful.
- Do not blindly merge or update to latest. Preserve local adaptations and patch provenance; review diffs and API/ABI changes; adopt focused, reversible updates. Explain intentional pins and unvalidated newer versions.
- After updates, run relevant upstream tests and this repository's integration/regression checks. Recheck licensing, attribution, and security.
- Contribute generally useful fixes to the owning upstream project when appropriate. Record issues/PRs/commits and local backports; avoid unexplained private divergence.

## 7. Provenance, safety, terminal and Git discipline
- Retain provenance for technical claims: source/path/commit, datasheet revision/page, firmware/model hash, tool version, setup, reproducible command, units, and uncertainty.
- Separate raw observations from interpretation. Preserve negative results and contradictions; resolve or label them unresolved.
- Do not commit credentials, private keys, proprietary firmware/BIOS, copyrighted ROMs/assets, private device data, or excluded generated files. Prefer synthetic fixtures and documented local inputs.
- Default physical/destructive operations to read-only/simulation. Require explicit authorization for flashing, writes, calibration, high-current or irreversible actions; record target, operation, safe state, and recovery path.
- Prefer short sequential terminal commands with visible output. Avoid opaque multi-step shell chains; do not use `set -e`, `exec`, or `exit` to conceal/bundle failures. Verify command paths, capitalization, options, branch names, and tool versions. Never force-push shared history.
- Review the final diff, status, generated files, and test results before reporting.

## 8. Keep AGENTS.md current as the project evolves
- Treat this file as a living set of operational instructions, not a one-time policy snapshot. When work reveals a durable project-specific rule, corrected path or command, new build/test entry point, changed dependency/upstream relationship, emulator limitation, hardware constraint, recurring failure, security boundary, or useful workflow preference, assess whether AGENTS.md should be updated.
- Update the narrowest applicable AGENTS.md in the same workstream/session once the change is verified. Put subtree-specific rules in the relevant nested file; put repository-wide rules at the root. Do not duplicate a rule across files when inheritance already covers it.
- Keep instructions evidence-based and actionable. Prefer a concise rule and a pointer to the authoritative design/procedure document over copying large explanations or volatile status into AGENTS.md.
- Remove or revise obsolete, contradicted, overly broad, or disproven instructions when new evidence supersedes them. Check the rest of the file and relevant nested guidance for conflicts before editing.
- Do not add one-off task notes, guesses, personal commentary, or temporary debugging steps. Record transient findings in progress/handoff docs instead.
- Verify referenced files, commands, workflow names, branch names, and dependency versions against the current tree before recording them. At the end of substantial work, include any AGENTS.md maintenance in the diff review and handoff/progress note.

## Project-specific rules

This is an evidence-driven MI50 cooling research snapshot containing fan/system operating-point analysis, manually digitized fan data, photogrammetry tools, reference-source records, a static site, and tests. The repository status document explicitly lists CAD/CFD deliverables that are absent.

- Read `docs/REPOSITORY_STATUS.md`, source/provenance files, model assumptions, and tests before editing. Treat the checked-in tree as authoritative; do not recreate missing CAD/CFD files as empty placeholders or claim the browser page is an integrated CAD editor.
- Never invent fan curve points, dimensions, tolerances, pressure losses, or uncertainty values. Preserve source URLs, PDF/file hashes, digitization notes, measurement units, and confidence/provenance labels.
- Enforce the solver's no-extrapolation and physical-root/segment constraints. Add tests for invalid, boundary, and out-of-domain inputs. Clearly distinguish measured, manufacturer-published, digitized, hypothetical, and derived data.
- Run `python3 -m unittest discover -s tests -v` and `git diff --check`; extend the existing `.github/workflows/tests.yml` workflow for the deterministic test suite and data validation instead of adding a duplicate workflow. Check that generated outputs and SHA manifests are consistent.
- A fan/system solver result or ideal bulk-air calculation is not a thermal prediction for GPU junction, HBM, VRM, or a real enclosure. Photogrammetry scale fits do not establish geometry accuracy without scale references and residual reporting. Treat CFD as unvalidated until the mesh, boundary conditions, solver, and convergence evidence exist.
- Hardware access does not authorize fabricated measurements: record actual fan model, RPM, instruments, ambient conditions, and measurement uncertainty for every physical run.

## Upstream/dependency scope

Track original manufacturer fan datasets, public MI50 mechanical references, and toolchain/library revisions used in analysis. Re-check source-document revisions and preserve hashes/digitization provenance.


## Branch-specific work focus: MI50 photogrammetry and dimensional reconstruction

This branch develops the specimen-specific image-capture, reconstruction, scaling, landmark, and dimension-report workflow. It does not contain an actual MI50 photogrammetry capture or validated geometry.

- Read \`docs/PHOTOGRAMMETRY_WORKFLOW.md\` and \`docs/PHOTOGRAMMETRY_RECONSTRUCTION_HANDOFF.md\` before changing the reconstruction or measurement pipeline.
- Keep each specimen, SKU, board/cooler revision, and physical state in a separate capture/reconstruction session. Never merge assembled, deshrouded, and cooler-removed states or mix 16 GB/32 GB variants.
- Preserve original photos, EXIF, calibration artifacts, image/source hashes, COLMAP databases/models, dense clouds, and command/version manifests. Local captures and intermediate reconstruction outputs are specimen data; do not commit them by default or publish serial numbers.
- Distinguish camera calibration, sparse SfM, dense reconstruction, landmark picking, scale fitting, dimension extraction, and independent physical validation. Success at one stage does not prove later stages.
- Use only independently measured/published dimensions with documented applicability, datums, instruments, and uncertainty as scale constraints. Never invent uncertainty to satisfy the scale fitter. A nominal envelope dimension does not by itself establish a complete 3D scale.
- Do not combine landmark picks from separate point clouds. Require the exact source-cloud path to match every landmark row and record its SHA-256 alongside the CloudCompare pick-list hash; retain source photo IDs for each landmark.
- Treat right-handed datum selection, scale residuals, and declared axis/plane coverage as reviewable evidence. Plane and 3D reference lengths do not count as separate X/Y/Z axis checks. Operator declarations in CSV do not independently prove that a scale reference was aligned correctly.
- Photogrammetry is not authoritative for hidden interfaces, fine/repetitive fin geometry, narrow gaps, thermal-pad compression, or reflective/occluded features. Use appropriate direct metrology for fit-critical and airflow-critical dimensions.
- Keep reconstruction-derived dimensions labelled unvalidated until independently checked. Do not update \`data/mi50_envelope.json\`, manufacture fit-critical CAD, or claim CFD-ready geometry from an unverified point cloud.
- COLMAP dense stereo requires a supported backend. Do not assume MI50 gfx906 HIP support merely because the generic COLMAP build supports HIP; record exact build/backend and use a tested compatible host or separately validated alternative.
