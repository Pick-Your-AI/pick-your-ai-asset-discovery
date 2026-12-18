# Image Provenance — `Pick-Your-AI/pick-your-ai-asset-discovery`

Recorded per [`pick-your-ai-brand-kit/imagery.md`](https://github.com/Pick-Your-AI/pick-your-ai-brand-kit/blob/main/imagery.md) and `github-showcase-skill` Option A icon workflow.

## `assets/icon.png`

- **Used in:** `docs/images/banner.png`, `docs/images/card.svg`, `assets/social-preview.png` (and repository showcase surfaces)
- **Date (UTC):** `2026-12-18T02:06:53Z`
- **Tool:** `codex exec` (`codex-cli 0.178.0`)
- **Model:** `gpt-6.2-astra` (as reported in Codex session rollout)
- **Seed:** `not supported`
- **Requested:** 1 image per invocation × 4 serial candidate slots (round 1)
- **Selected candidate:** `r1-slot-3` — session `01a286dd-88dd-7412-8fca-9801a3bfcb9a`, source `$CODEX_HOME/generated_images/01a286dd-88dd-7412-8fca-9801a3bfcb9a/exec-ccea44a6-fc55-4ed7-b8f6-54d5901bc38c.png`
- **Selection rationale:** Cleanest bold stroke weight, balanced device tile placement, and crisp spark dot with 0 QA warnings (slots 1–2 had lower stroke coverage warning; slot 4 also passed after slot 3).
- **Post-processing:** `showcase.py 1.0.0` (`ct-std-v1`) `content icon normalize --ground auto --strict --min-contrast 4.5 --ocr` (flat `#F0FDFA` background removed to transparent 1024 × 1024 RGBA, normalized inks `#0F766E` / `#B45309`, strict contrast and OCR verified)
- **Output SHA-256:** `89997b7861ca470b3abf9a545d2aba883b7b253d371736727770f454f8466acc`
- **Output size:** `189636 B` (185.2 KB)
- **Alt text:** Illustration: flat geometric teal quarter-circle scan arcs over three rounded-square device tiles with a single amber spark dot at the end of the sweep line.
- **Raw candidates storage:** Local operator scratch workspace outside git (never committed)

### Candidate Evaluation (Round 1)

| Slot | Codex session ID | Source (`$CODEX_HOME`-relative) | Outcome |
| --- | --- | --- | --- |
| r1-slot-1 | `01a286dc-b45c-7492-83a6-0893fd53cac7` | `$CODEX_HOME/generated_images/01a286dc-b45c-7492-83a6-0893fd53cac7/exec-362b126f-b73d-4160-b330-3a83cb5cb307.png` | Not selected (`qa=warn`, superseded by slot 3) |
| r1-slot-2 | `01a286dd-1a0b-7061-ad55-161eee024cc6` | `$CODEX_HOME/generated_images/01a286dd-1a0b-7061-ad55-161eee024cc6/exec-c96164da-b055-40de-b8f7-d7f4f3198cf3.png` | Not selected (`qa=warn`, superseded by slot 3) |
| r1-slot-3 | `01a286dd-88dd-7412-8fca-9801a3bfcb9a` | `$CODEX_HOME/generated_images/01a286dd-88dd-7412-8fca-9801a3bfcb9a/exec-ccea44a6-fc55-4ed7-b8f6-54d5901bc38c.png` | **Selected** (`qa=pass`, `189636 B` normalized) |
| r1-slot-4 | `01a286de-0629-7451-bdfa-a9bc11060f25` | `$CODEX_HOME/generated_images/01a286de-0629-7451-bdfa-a9bc11060f25/exec-561a977f-0e89-498a-b3b8-cdf6ff9b7bf9.png` | Not selected (`qa=pass`, superseded by slot 3) |

### Verbatim Prompt

```text
NEON NIGHT REPO ICON · Pick-Your-AI/pick-your-ai-asset-discovery

Create one square 1024 × 1024 px image of a single repository glyph.
Use a simple geometric silhouette with a luminous outline and one accent spark.
Fill the entire background with one perfectly flat #F0FDFA colour: no vignette, texture, gradient, shadow or glow in the background. Keep the glyph inside the central 688 × 688 px square.
Size class SQUARE: a squarish glyph about 600 to 660 px on each side.

GLYPH: Scan arcs sweeping over three device tiles. A quarter-circle scanner drawn as three concentric thin arcs radiating from a small pivot circle in the lower-left corner, with one straight sweep line from the pivot toward the upper right. Inside the arcs sit three small blank rounded-square device tiles at different distances from the pivot, each a thin continuous outline with no writing. Flat geometric shapes, even stroke weight, nothing else.
SPARK PLACEMENT: One small filled round dot at the far end of the sweep line, just beyond the outermost arc.
PALETTE: outline #0F766E, glow #14B8A6; one spark in #B45309.
The spark is the only filled shape and the only element in #B45309; keep the
glyph outline in #0F766E so the spark remains distinct at small sizes.

No text, letters, numbers, words, logos, brand marks, human figures or third-party IP.

Produce one image.
The lock pass renders assets/icon.png as a flat glyph in the family's light-surface
inks, without a tile or glow. Do not render the repository name in the image.
```
