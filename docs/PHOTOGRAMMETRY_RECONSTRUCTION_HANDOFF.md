# MI50 photogrammetry reconstruction handoff

_Last updated: 2026-12-02_

## Status

The repository previously had a capture protocol and a scalar scale-fit utility, but no MI50 capture session, camera-calibration artifact, COLMAP reconstruction, dense point cloud, or reconstruction-derived dimensions. This workstream adds a repeatable landmark-to-dimension path; it does **not** claim that an actual MI50 has been reconstructed yet.

Branch: \`wip/mi50-photogrammetry-reconstruction\`

The raw image set and COLMAP workspace are intentionally local specimen data. The repository now ignores:

- \`data/photogrammetry/captures/\`
- \`data/photogrammetry/workspaces/\`
- \`data/photogrammetry/exports/\`

Commit the capture log, provenance manifest, named landmark/constraint/dimension CSVs, and reviewed JSON measurements only when they are appropriate to publish. Do not commit serial numbers, private photographs, or large intermediate data by default.

## What can be reused from public sources

Diego Strebel's MI50 article (25 June 2025) includes an exposed-PCB view, a view after outer-shroud removal with the cooler still installed, and a detached vapor-chamber view. It documents teardown context and is licensed CC BY-SA 4.0. The images are not a photogrammetry sequence: they do not form an overlapping orbit of one unchanged object, span different disassembly states, and do not include a calibrated scale/camera record. The author also states that the 32 GB variant is not owned by them. Use the page as a qualitative reference and provenance source, not as a reconstruction dataset or evidence for 32 GB internals:

- [MI50 teardown and article](https://diegostrebel.com/posts/instinct_mi_50/)
- [Exposed PCB image](https://diegostrebel.com/images/InstinctMI50/InstinctMI501.jpg)
- [Deshrouded card image](https://diegostrebel.com/images/InstinctMI50/MI50_noshroud.jpg)
- [Detached vapor-chamber image](https://diegostrebel.com/images/InstinctMI50/MI50_Cooler.jpg)

Do not mix these images into a new reconstruction with photographs of another card or another mechanical state.

## 1. Capture one specimen and one state per session

Use the existing [PHOTOGRAMMETRY_WORKFLOW.md](PHOTOGRAMMETRY_WORKFLOW.md) camera, lighting, datum, safety, and capture guidance. Every session must identify:

- Exact specimen, 16 GB/32 GB marketed SKU, vendor, PCB revision, VBIOS part number, cooler identifier, and assembly state.
- Camera body, physical lens, focal setting, focus regime, image dimensions, and calibration artifact.
- Original image filenames and SHA-256 hashes; preserve originals and EXIF.
- Calibration target identity and physically measured target spacing. Do not assume a printed target has its nominal dimensions.
- Reconstruction software/version, command arguments, compute backend, registered-image count, model choice, point-cloud/mesh hashes, and all rejected images.

Use separate sessions for assembled, deshrouded, and cooler-removed states. Do not combine a 16 GB public teardown with a 32 GB specimen. For the first pilot, capture a 20–40 image region with high overlap and visible parallax; verify alignment before capturing the whole card. Keep the card stationary and move the camera around it. Avoid ultrawide/digital zoom, changing lenses mid-session, moving highlights, and mixed focus/zoom settings.

The capture and reconstruction artifacts are recorded with:

- \`data/photogrammetry_capture_log_template.csv\`
- \`data/photogrammetry_reconstruction_manifest_template.json\`

## 2. Reconstruct with COLMAP

COLMAP is the selected starting pipeline because its CLI exposes feature extraction, matching, sparse mapping, image undistortion, PatchMatch stereo, and fused-cloud export. The reproducible command examples below target the released COLMAP 4.2.1 CLI; the live documentation site follows the development branch and already identifies itself as 4.3.0.dev0 on 2026-12-01. Use one exact pinned build per session and record its version, commit/build backend, and all command arguments in the manifest. Do not silently substitute the moving development build.

Example CPU sparse pipeline for a small, overlapping still-image set (run each command separately and inspect its result):

\`\`\`bash
SESSION=<specimen-state-session>
IMAGE_DIR="data/photogrammetry/captures/$SESSION/images"
WORKSPACE="data/photogrammetry/workspaces/$SESSION"

mkdir -p "$WORKSPACE/sparse"
colmap feature_extractor \\
  --database_path "$WORKSPACE/database.db" \\
  --image_path "$IMAGE_DIR" \\
  --FeatureExtraction.use_gpu 0

colmap exhaustive_matcher \\
  --database_path "$WORKSPACE/database.db" \\
  --FeatureMatching.use_gpu 0

colmap mapper \\
  --database_path "$WORKSPACE/database.db" \\
  --image_path "$IMAGE_DIR" \\
  --output_path "$WORKSPACE/sparse"

colmap model_analyzer --path "$WORKSPACE/sparse/0"
\`\`\`

If no reliable prior intrinsic calibration is available, omit the three `ImageReader` overrides and let COLMAP estimate intrinsics; do not invent placeholder camera parameters. For known calibration, the documented `ImageReader.single_camera`, `camera_model`, and `camera_params` options insert the intrinsics before matching; bundle adjustment can still refine them unless the relevant parameter groups are fixed. Inspect the final `cameras.txt` and record whether and how intrinsics were refined.

Do not assume that the mapper's first output is automatically the best model. Inspect the sparse-model folders, registered image count, reprojection statistics, camera intrinsics, camera positions, and whether the card is reconstructed as one connected component. Preserve all candidate models and record why one was selected.

Dense reconstruction is a separate capability gate. COLMAP's documented dense path is:

\`\`\`bash
mkdir -p "$WORKSPACE/dense"
colmap image_undistorter \\
  --image_path "$IMAGE_DIR" \\
  --input_path "$WORKSPACE/sparse/0" \\
  --output_path "$WORKSPACE/dense" \\
  --output_type COLMAP \\
  --max_image_size 2000

colmap patch_match_stereo \\
  --workspace_path "$WORKSPACE/dense" \\
  --workspace_format COLMAP \\
  --PatchMatchStereo.geom_consistency true

colmap stereo_fusion \\
  --workspace_path "$WORKSPACE/dense" \\
  --workspace_format COLMAP \\
  --input_type geometric \\
  --output_path "$WORKSPACE/dense/fused.ply"
\`\`\`

Run these dense commands only on a COLMAP build with a verified supported CUDA or HIP backend. The current COLMAP installation guide documents HIP/ROCm support for dense reconstruction, but its architecture examples do not name gfx906. Do not infer that a generic HIP build proves MI50 compatibility. A CPU-only COLMAP build can do sparse reconstruction but does not provide COLMAP's GPU dense-stereo path; use a supported reconstruction host or evaluate the CPU-capable OpenMVS route separately. Record the exact build and backend, not just the COLMAP version.

Relevant upstream references:
- [COLMAP 4.2.1 release notes](https://github.com/colmap/colmap/blob/main/CHANGELOG.rst)
- [COLMAP CLI](https://colmap.github.io/cli.html)
- [COLMAP installation and HIP build options](https://colmap.github.io/install.html)
- [COLMAP GPU/no-GPU limitations](https://colmap.github.io/faq.html)

## 3. Pick geometric landmarks from the dense cloud

Open the exact \`fused.ply\` for this session in CloudCompare. Use **Tools → Point list picking** and export the point list as ASCII with the index column (\`index,x,y,z\`). Record the source cloud path and hash; do not simplify or smooth the source cloud before selecting engineering points.

CloudCompare reference: [Point list picking](https://cloudcompare.org/doc/wiki/index.php?title=Point_list_picking). Its point-list tool can export indexed coordinates for later processing.

Fill \`data/photogrammetry_landmarks_template.csv\` with one row per named feature. Populate \`point_index\` from the CloudCompare export and retain the feature's component and source-photo IDs. Select four coordinate-frame datums in the same reconstruction:

- \`origin\`: the chosen mechanical datum intersection/origin.
- \`positive_x\`: a point in the direction from the I/O bracket toward the distal card end.
- \`positive_y\`: a point toward the top edge from the PCIe edge-finger datum, not collinear with +X.
- \`positive_z\`: a point on the component/cooler side of the PCB plane.

The tool constructs a right-handed frame and rejects a +Z reference that is coplanar or on the wrong side. The exact physical surfaces defining the origin and each direction must be described in the capture/measurement notes. Do not choose ambiguous edges, specular highlights, shadows, or points on a different mechanical state.

## 4. Scale from independent physical references

Fill \`data/photogrammetry_landmark_scale_constraints_template.csv\`. Each row identifies two named landmarks, the independently known physical distance between them, its stated uncertainty, and the axis/plane that distance checks.

The report tool requires at least two independently checked reference lengths on different axes/planes. It projects each reconstructed landmark pair into the selected card-coordinate axis/plane (X, Y, Z, XY, XZ, YZ, or 3D) before fitting scale, so an X-only reference is not fitted against an out-of-plane 3D chord. Use measured caliper distances with instrument/resolution/uncertainty recorded, or a manufacturer-published dimension only when its exact applicability and tolerance/uncertainty are defensible. Do not invent a tolerance to make the tool run. A nominal 267 mm board length is a useful overall cross-check, but it is not a complete 3D scale-validation set and should not be assigned an invented uncertainty.

Prefer references that cover X, Y, and Z, at more than one height/plane. The tool marks each requested dimension with \`scale_axis_validation_complete\`; any false value means at least one axis of that requested dimension lacks an independent scale reference. Do not use such a dimension as a fit-critical CAD constraint.

## 5. Request the dimensions to extract

Fill \`data/photogrammetry_dimension_pairs_template.csv\` with named feature pairs. \`axis_or_plane\` accepts:

- \`x\`, \`y\`, \`z\`: absolute distance along one card axis.
- \`xy\`, \`xz\`, \`yz\`: projected distance in that plane.
- \`3d\`: Euclidean 3D distance.

Start with card envelope and visible mechanical features: board corners, bracket edges, outer-cover edges, cooler envelope corners, fan/duct opening edges, fastener centers, vapor-chamber perimeter points, and relative positions of the black and silver fin fields. Add more landmarks only when the source cloud actually resolves them. Do not use sparse SfM feature points as precision mechanical datums; use dense-cloud picks and manually review each selection.

The following are especially poor photogrammetry targets and need direct inspection/measurement: fin pitch and thickness, narrow fin gaps, hidden screw interfaces, thermal-pad thickness/contact, covered surfaces, and small package edges with ambiguous reflections.

## 6. Generate the dimension report

Run from the repository root:

\`\`\`bash
python3 scripts/photogrammetry_landmark_report.py \\
  --scale-constraints data/photogrammetry_landmark_scale_constraints.csv \\
  --landmarks data/photogrammetry_landmarks.csv \\
  --dimensions data/photogrammetry_dimension_pairs.csv \\
  --picked-points data/photogrammetry/exports/<session>-point-list.txt \\
  --model-unit colmap-unit \\
  --output results/<session>-geometry-measurements.json
\`\`\`

The report stores SHA-256 hashes of the source CSVs, the exact dense-cloud file, and the optional point-pick export, plus the scale factor, reference residuals, card coordinate frame, transformed landmark coordinates, requested dimensions, and per-dimension declared axis-coverage flags. Every landmark row's `source_cloud` value must resolve to the exact file supplied through `--source-cloud`; mixed or mismatched cloud paths are rejected. Every scale-reference row must be independently checked; unchecked candidates are rejected rather than silently used in the scale fit. All landmarks must originate from one source cloud/reconstruction. The tool refuses missing landmarks, duplicate references, invalid datums, one-axis-only scale references, invalid values, and unsupported dimension metrics.

The report status is always \`reconstruction_derived_unvalidated\`. It does not estimate 3D point-picking uncertainty, reconstruction uncertainty, lens/model bias, or a final dimensional confidence interval. The reference-metric labels and axis-coverage flags are auditable declarations, not an automatic physical alignment or accuracy check. Its weighted scale-reference residual is a diagnostic, not the uncertainty of every reported dimension. A smooth dense surface or low reprojection error does not prove a mechanically accurate surface.

## 7. Verify against independent physical metrology

For every candidate fit-critical dimension, make at least one independent physical check using a suitable instrument and record:

- feature ID pair and physical datum definition;
- instrument, resolution, calibration state, method, repeated readings, and uncertainty;
- photogrammetry result, physical result, signed residual, and acceptance rationale.

Keep the reconstruction-derived value and physical measurement as separate records. Do not overwrite raw observations or silently average contradictory results. If residuals depend on direction, position, height, surface type, or camera view, reject a single uniform scale as insufficient and investigate the reconstruction/calibration before deriving geometry.

Only promote a value to \`photogrammetry_scaled\` after independent physical checking. Keep \`engineering_estimate\` and \`not_measured\` labels otherwise. Update \`data/mi50_envelope.json\` only with traceable, specimen-specific values and their evidence.

## Acceptance gate

A usable geometry session must have: a specimen/state identity; original-image hashes; camera-calibration evidence; a reconstruction manifest; inspected sparse/dense outputs; source-cloud hash; four documented datum picks; at least two independent scale references on different axes/planes; reviewed residuals and axis coverage; named dimension pairs; and independent physical checks for fit-critical dimensions.

Software tests cover the coordinate/scale/reporting logic only. No capture session, COLMAP reconstruction, dense cloud, or MI50 dimensional result is present merely because this tooling and its tests pass.
