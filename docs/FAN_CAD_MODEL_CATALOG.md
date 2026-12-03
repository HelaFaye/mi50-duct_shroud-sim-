# Fan CAD model and mechanical-reference catalogue

_Status: public-source inventory completed; no fan CAD binaries are stored in this repository._  
_Research date: 2026-12-02_

## Purpose and evidence classes

This catalogue separates three different kinds of downloadable material:

1. **Fan-component CAD** — a STEP/solid model of a specific fan part number. It may be suitable for assembly placement or, where the supplier permits it, detailed engineering work.
2. **Manufacturer dimensional drawings** — dimensioned 2D drawings and mounting-hole patterns. These establish only the dimensions explicitly shown; they are not complete rotor, motor, bearing, or airflow geometry.
3. **MI50 shroud/adapter models** — complete or partial cooling-system geometry made by third parties. These are design precedents, not manufacturer fan models or validated MI50 thermal designs.

The source material is linked, not copied into this repository. A downloadable file is not automatically licensed for modification, redistribution, manufacturing, or performance simulation.

## Findings at a glance

- **Exact manufacturer STEP found:** Noctua NF-A9 PWM, NF-A12x25 PWM, NF-A12x25 G2 PWM, NF-A14 PWM, NF-A14x25 G2 PWM; Delta PFB0924DHEP0, PFB0812UHE-F00, and PFB0612UHE-F00.
- **Manufacturer 2D drawings found, but no STEP located in the product documentation reviewed:** ARCTIC P8 Slim PWM PST, P8 Max, P9 Max, P12 Max, and P14 Max.
- **MI50 shroud/adapter source models found:** the MIT OpenSCAD 92 mm shroud, a triple-slim fan shroud on Printables, the BA10033B12H blower shroud, a 120 mm curved duct, and a Sunon fan adapter repository.
- **No authoritative complete MI50 PCB/heatsink/shroud STEP assembly was found.**

## 1. Manufacturer fan-component STEP models

### Noctua public CAD downloads

Noctua publishes downloadable STEP models from the relevant product download pages:

| Fan model | Download page | Relationship to current candidate set |
|---|---|---|
| NF-A9 PWM, 92 mm | [Official NF-A9 PWM downloads](https://www.noctua.at/en/products/nf-a9-pwm/downloads) | Public-source 92 mm axial candidate |
| NF-A12x25 PWM, 120 mm | [Official NF-A12x25 PWM downloads](https://www.noctua.at/en/products/nf-a12x25-pwm/downloads) | Matches the original NF-A12x25 family candidate |
| NF-A12x25 G2 PWM, 120 mm | [Official NF-A12x25 G2 PWM downloads](https://www.noctua.at/en/products/nf-a12x25-g2-pwm/downloads) | Matches the Cybenetics NF-A12x25 G2 candidate |
| NF-A14 PWM, 140 mm | [Official NF-A14 PWM downloads](https://www.noctua.at/en/products/nf-a14-pwm/downloads) | Matches the manufacturer-curve NF-A14 candidate |
| NF-A14x25 G2 PWM, 140 mm | [Official NF-A14x25 G2 PWM downloads](https://www.noctua.at/en/products/nf-a14x25-g2-pwm/downloads) | Matches the Cybenetics NF-A14x25 G2 candidate |

**Use restrictions are material.** Noctua states that its public CAD models represent mounting and overall external dimensions, but that some features—particularly impeller geometry and internal frame structures—are modified to protect its intellectual property. Noctua says the models are for reference, visualization, and integration; it explicitly says not to use them for performance simulations or 3D printing, and prohibits their use for manufacture, reproduction, or commercialization of the represented or substantially similar products. See [Noctua's CAD-model policy](https://www.noctua.at/en/3d-cad-models).

Consequences for this project:

- These STEP files are suitable only for permitted visual layout/interference context and external-envelope integration.
- Do **not** use them as CFD, acoustic, blade-pass, rotor-inertia, or fan-performance geometry.
- Do **not** use them as the source for printable fan parts or a reproduction.
- Keep the downloaded model under its supplier terms; this repository links to the official source and does not redistribute the ZIP/STEP files.

The NF-A12x25 High Speed Edition is present as a separate Cybenetics dataset in the simulator. I did not verify a distinct official STEP download for that exact HS product variant. The regular NF-A12x25 public CAD model must not be labelled an exact HS model without confirming the variant's external geometry.

### Delta industrial fan STEP models

Delta's official product pages expose the following exact STEP downloads:

| Exact part number | Official product/download page | Published envelope and electrical distinction | Project relevance |
|---|---|---|---|
| PFB0924DHEP0 | [Product page and STEP](https://www.delta-fan.com/pfb0924dhep0.html) · [direct STEP](https://www.delta-fan.com/Download/3D/PFB0924DHEP0.stp) | 92 × 92 × 38 mm; 24 V; 8,000 RPM; 175.03 CFM; 46.21 mm H₂O; 66.5 dB(A); 34.8 W; four leads; PWM and tach | Exact part family named by the MI50 blower-source research. Industrial/high-noise envelope, not interchangeable with a 92 × 25 mm desktop fan |
| PFB0812UHE-F00 | [Product page and STEP](https://www.delta-fan.com/products/dc-axial-fans/pfb0812uhe-f00.html) · [direct STEP](https://www.delta-fan.com/Download/3D/PFB0812UHE-F00.stp) | 80 × 80 × 38 mm; 12 V; 7,500 RPM; 107.30 CFM; 34.75 mm H₂O; 61 dB(A); 18.60 W; three leads with tach | Adjacent industrial mechanical reference; not a four-wire PWM fan |
| PFB0612UHE-F00 | [Product page and STEP](https://www.delta-fan.com/products/dc-axial-fans/pfb0612uhe-f00.html) · [direct STEP](https://www.delta-fan.com/Download/3D/PFB0612UHE-F00.stp) | 60 × 60 × 38 mm; 12 V; 12,000 RPM; 67.85 CFM; 54.10 mm H₂O; 61.5 dB(A); 16.80 W; three leads with tach | Adjacent industrial mechanical reference; not a four-wire PWM fan |

Delta's pages identify each STEP file beside the exact model number. The PFB0924DHEP0 page identifies the exact fan as active, with PWM control and tach output. The PFB0812UHE-F00 and PFB0612UHE-F00 have three leads and are not equivalent electrical replacements for the four-wire fan-control path. Their STEP files can support dimensional study, but do not change the supported fan list or controller contract.

Delta's public product page provides the downloadable model; no general redistribution license for these STEP files was established in this research. Link to the manufacturer's download rather than committing the source files to this repository.

## 2. ARCTIC manufacturer drawings and mounting references

The ARCTIC support pages reviewed expose product drawings and mounting-hole PDFs, as well as P–Q charts and CFD workbooks. I did not locate an official STEP model for these candidate products in those product-document download lists.

| Candidate | Official documentation | Known drawing data / notes |
|---|---|---|
| P8 Slim PWM PST | [Documentation and downloads](https://support.arctic.de/en/p8-slim-pwm-pst/docs) · [2D drawing PDF](https://support.arctic.de/products/p8-slim-pwm-pst/techdocs/20240528_ARCTIC_Tech-Doc_P8-Slim-PWM-PST.pdf) · [80 mm mounting pattern](https://support.arctic.de/products/p8-slim-pwm-pst/techdocs/20240620_ARCTIC_Tech-Doc_80mm_Fan_Mounting_Hole_Drawing.pdf) | 80 × 80 × 15 mm; 71.5 mm hole pitch; Ø4.4 mm holes; seven blades visible in the manufacturer drawing. Drawing revision 2024-05-28 |
| P8 Max | [Product documentation and downloads](https://support.arctic.de/en/p8max/docs) · [P8 Series 2D drawing PDF](https://support.arctic.de/products/p8/techdocs/P8%20Series%20-%202D%20Drawing.PDF) | Product documentation includes 2D drawing and mounting-template references; no STEP located in the reviewed downloads |
| P9 Max | [Product documentation](https://support.arctic.de/en/p9-max/docs) · [P9 Series 2D drawing PDF, 2024-09-06](https://support.arctic.de/products/p9-max/techdocs/2D%20Drawing%2C%20P9%20Series%20%282024-09-06%29.pdf) | P9-series drawing shows 92 × 92 × 25 mm frame, 82.5 mm mounting-hole pitch and Ø4.4 mm holes. Confirm the exact revision/product applicability before treating it as a released P9 Max manufacturing drawing |
| P12 Max | [Product documentation and downloads](https://support.arctic.de/en/p12-max/docs) | Product page lists the P12 Max 2D drawing and 120 mm mounting-hole pattern |
| P14 Max | [Product documentation](https://support.arctic.de/en/p14-max) · [P14 Max 2D drawing PDF](https://support.arctic.de/products/p14-max/techdocs/P14%20Max%20%28Straight%20spokes%29%20-%20%202D%20drawing%20%2820250124%29.pdf) | Product documentation lists 2D drawing and mounting-pattern references |

These drawings are useful for a source-derived **mounting envelope**: frame width/height/thickness, hole pitch/diameter, and any explicitly dimensioned inlet or rotor outline. They do not provide a full 3D impeller, hub, motor, bearing, stator, or internal frame model. Any future CAD created from these drawings must be labelled a simplified dimensional envelope, not an exact fan solid or validated fluid domain.

ARCTIC's public 2D documents carry ARCTIC copyright notices. This repository links to the manufacturer's documents; it does not embed or rehost those PDFs.

## 3. MI50-specific community shrouds and fan adapters

These are models of adapters/shrouds, not manufacturer fan-body STEP files.

| Model | Source / format | License and evidence caveats |
|---|---|---|
| Single 92 mm P9 Max shroud | [roackim/mi50-92mm-shroud](https://github.com/roackim/mi50-92mm-shroud); editable OpenSCAD source plus generated STL | MIT. Designed around 92 × 92 × 25 mm fans and recommends ARCTIC P9 Max. Its README warns some GPU M2 hole positions are not a perfect fit. Best editable shroud precedent for the P9 form factor, not a verified MI50 factory drawing |
| Triple slim fan shroud | [Printables model 1413245](https://www.printables.com/model/1413245-amd-radeon-instinct-mi50-triple-slim-80mm-fan-shro); downloadable printable model | Listed CC BY-NC-SA 4.0. The title says 80 mm, while the descriptive text says 90 mm; the existing public-source notes identify a P8 Slim parts-list reference. Resolve the actual downloadable model dimensions and exact fan before adapting it. Author-reported fit is for a 16 GB specimen; no controlled cooling result is provided |
| BA10033B12H blower shroud | [Printables model 1229329](https://www.printables.com/model/1229329-shroud-for-amd-instinct-mi50-workstation-gpu-and-b); community shroud/adapter | Existing research indexes it as CC BY, but the precise original listing terms have not been independently confirmed in this pass. Do not copy or redistribute until the source-page license is checked and the blower suffix is matched to the physical/model documentation |
| Sunon EFB0251S3-C010-S9A adapter | [issuj/mi50-sunon-efb0251s3-c010-s9a](https://github.com/issuj/mi50-sunon-efb0251s3-c010-s9a); OpenSCAD `shroud.scad` and STL `v2.stl` | The repository README explicitly says the author did not know what license to apply. Its informal “print as many as you like” text is not a standard license grant. Treat it as a discovery/reference lead only; obtain permission before copying, modifying, or redistributing |
| 120 mm curved inlet adapter | [Thingiverse model 7179158](https://www.thingiverse.com/thing:7179158) | An MI50/MI25 duct precedent; the author reports a single 120 mm fan was insufficient under load. Treat the result as anecdotal and verify the original license before reuse |

The triple-slim listing contains a size-description contradiction and the BA blower's exact suffix remains unresolved. These are not details to “fix” by guessing; inspect the original files and source pages before any adaptation.

## 4. Recommended use in the current project

1. For an ARCTIC P9 Max layout, start from its official 2D frame/mounting drawing and the existing MIT 92 mm MI50 shroud as separate references. Do not call the resulting combination a validated fit; the shroud author documents imperfect M2 alignment.
2. For Noctua NF-A9/NF-A12x25/NF-A14 visual layout only, link the exact official STEP download and respect Noctua's limitations. Do not use these CAD models in the CFD or acoustic model.
3. For an exact industrial 92 × 38 mm fan solid, the Delta PFB0924DHEP0 STEP is the strongest manufacturer-provided model found. Its 24 V, 34.8 W, 66.5 dB(A) characteristics are a major electrical/acoustic distinction from desktop fans.
4. For P8 Slim triple-fan layout, use the official 2D drawing for the 80 × 15 mm fan envelope and inspect the Printables file dimensions before assuming the community shroud takes that exact fan.
5. Keep source CAD out of Git until the applicable license explicitly permits redistribution and the model is relevant to a tested use case. Do not turn a visual/reference model into manufacturing or simulation geometry when the source forbids it.

## 5. Initial browser fan-envelope library

The editor's contextual 3D preview offers source-backed external envelopes.
It draws transparent rectangular frame bounds and, only where a manufacturer
drawing supplies them, mounting-hole datum rings. It deliberately does not
draw a rotor, hub, motor, bearing, stator, internal frame detail, or airflow
passage.

| Preview record | Published external envelope | Mounting data included | Evidence and applicability |
|---|---:|---|---|
| ARCTIC P8 Slim PWM PST | 80 × 80 × 15 mm | 71.5 mm pitch; Ø4.4 mm holes | Product-specific 2D drawing, revision 2024-05-28; 80 mm mounting drawing revision 2024-06-20 |
| ARCTIC P9 Max | 92 × 92 × 25 mm | 82.5 mm pitch; Ø4.4 mm holes | P9 Series 2D drawing, revision 2024-09-06, linked from the P9 Max documentation; preserve the series/product applicability caveat |
| Delta PFB0924DHEP0 | 92 × 92 × 38 mm | Not included in this preview record | Exact part-number product specification; official STEP download is linked, not imported |
| Delta PFB0812UHE-F00 | 80 × 80 × 38 mm | Not included in this preview record | Exact part-number product specification; 3-lead tach variant, not a 4-wire PWM substitute |
| Delta PFB0612UHE-F00 | 60 × 60 × 38 mm | Not included in this preview record | Exact part-number product specification; 3-lead tach variant, not a 4-wire PWM substitute |

The selected preview envelope is stored independently of shroud geometry
parameters and the fan-curve selector. Frame-size or known mounting-pattern
mismatches are surfaced as warnings; unknown mounting coordinates are not
filled from a generic pattern. Selecting a model does not modify the shroud
mesh, solver data, STL, or OpenSCAD export.

This is an initial library, not a complete fan catalogue. ARCTIC P8 Max,
P12 Max, and P14 Max remain candidates for later inclusion after their
product-specific drawing dimensions and mounting-pattern applicability are
transcribed and reviewed.

## 6. What this does not establish

- No fan has been selected or physically identified for the four-port hub.
- No candidate's STEP model has been shown to fit the actual MI50 board, cooler, carrier, or shroud.
- No public model establishes the MI50 heatsink fin-channel geometry or pressure drop.
- No CAD model validates acoustic blade tones, duty-modulation tones, fluid performance, or cooling.
- No official complete MI50 PCB/heatsink/shroud assembly STEP was found.
