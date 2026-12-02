# Agent Instructions

## Working method
- Read this file, the README, contribution/build instructions, and relevant source before editing. Trace the actual call path and data flow; do not infer behavior from filenames or old notes alone.
- Check the current branch, worktree status, diff, remotes, and submodules before changing anything. Preserve existing user edits and uncommitted work; never reset, clean, force-push, or overwrite it to make a task easier.
- Make small, reviewable changes. Prefer short sequential shell commands whose failures remain visible; do not use `set -e`, `exec`, or `exit` to bundle multi-step work.
- Distinguish implemented behavior from plans, guesses, and unverified device behavior.

## Plans, progress, and handoffs
- For substantial or multi-step work, keep the repository's plan, progress log, and engineering handoff current. Read them before work, update them as decisions or evidence change, and update relevant documents at the end of each work session.
- Record what changed, why, exact verification performed (commands and CI run links when available), results, remaining gaps, and next actionable steps. Do not mark work complete merely because code was written.
- Reuse the existing documentation structure. Create a new plan/progress/handoff document only when the work warrants a durable record; avoid duplicate or stale status documents.

## Verification and claims
- Before claiming success, inspect the diff and run the narrowest relevant tests, then broader build/integration checks affected by the change. Check formatting, generated outputs, and CI results where applicable.
- Add deterministic regression tests for bugs. Prefer fixtures and mocks; do not turn a test into a destructive or live-device operation.
- State exactly what passed, what failed, what was skipped, and what remains unverified. A host test, mock, or emulator result is not proof of physical-device behavior.

## Automation and upstream work
- Put repeatable, deterministic checks in CI when practical, extending existing workflows rather than adding redundant jobs.
- When a change fixes an upstream defect, inspect the current upstream implementation and contribution rules. Keep local changes separable, preserve attribution and license notices, and send a focused upstream fix or backport when useful. Do not blindly merge upstream or overwrite project-specific work.

## Project-specific guidance
This is an evidence-driven MI50 cooling research snapshot containing fan/system operating-point analysis, manually digitized fan data, photogrammetry tools, reference-source records, a static site, and tests. The repository status document explicitly lists CAD/CFD deliverables that are absent.

- Read `docs/REPOSITORY_STATUS.md`, source/provenance files, model assumptions, and tests before editing. Treat the checked-in tree as authoritative; do not recreate missing CAD/CFD files as empty placeholders or claim the browser page is an integrated CAD editor.
- Never invent fan curve points, dimensions, tolerances, pressure losses, or uncertainty values. Preserve source URLs, PDF/file hashes, digitization notes, measurement units, and confidence/provenance labels.
- Enforce the solver's no-extrapolation and physical-root/segment constraints. Add tests for invalid, boundary, and out-of-domain inputs. Clearly distinguish measured, manufacturer-published, digitized, hypothetical, and derived data.
- Run `python3 -m unittest discover -s tests -v` and `git diff --check`; add CI for the deterministic test suite and data validation. Check that generated outputs and SHA manifests are consistent.
- A fan/system solver result or ideal bulk-air calculation is not a thermal prediction for GPU junction, HBM, VRM, or a real enclosure. Photogrammetry scale fits do not establish geometry accuracy without scale references and residual reporting. Treat CFD as unvalidated until the mesh, boundary conditions, solver, and convergence evidence exist.
- Hardware access does not authorize fabricated measurements: record actual fan model, RPM, instruments, ambient conditions, and measurement uncertainty for every physical run.
