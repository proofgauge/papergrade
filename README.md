<div align="center">

# papergrade

**Archival paper, newsprint, microfiche & vintage print-plate aging compositor.**

Six procedurally generated archival stocks for stills and video, with parametric fibre grain, foxing, fold creases, ink bleed, halftone screens, rubber stamps and gate-weave jitter. Pure CPU Python (NumPy + Pillow + FFmpeg).

![papergrade demo](docs/demo.gif)

</div>

## Proof sheet

The same source document (the built-in *Northern Gazette* demo page) pressed onto all six stocks:

![Six archival stocks](docs/proof-sheet.png)

| Stock | Era | Character |
|---|---|---|
| `broadsheet-1920` | c. 1920 | Aged newsprint fibre, coarse 45° halftone screen, ink bleed, yellowing vignette |
| `parchment-vellum` | manuscript | Calfskin grain, foxing spots, water stains, deckle-edge shadow, warm umber tone |
| `microfiche-scan` | archival scan | Blue-tinted inverted negative, dust specks, optical bloom, film frame border |
| `blueprint-cyanotype` | ferro-prussiate | Prussian-blue stock, crisp white linework, faint grid, fold creases |
| `declassified-memo` | typewriter era | Bond paper, toner speckling, redaction bars, staple & hole-punch marks, `DECLASSIFIED` stamp |
| `copperplate-etching` | intaglio | Warm rag cotton paper, swelling burin crosshatch on tonal passages, plate-mark deboss |

## Install

```bash
pip install git+https://github.com/proofgauge/papergrade
# FFmpeg is only needed for video / GIF input and output
```

## Quickstart

```bash
# Age the built-in demo document onto 1920s newsprint
papergrade apply -s broadsheet-1920 -o gazette.png

# Your own image, with a custom rubber stamp and crumpled folds
papergrade apply photo.jpg -s declassified-memo --stamp ARCHIVE --crease crumpled -o memo.png

# A video clip or GIF, with subtle gate-weave jitter
papergrade apply clip.mp4 -s microfiche-scan -o clip-microfiche.mp4

# Turn a still into a 3-second jittering archival loop
papergrade apply map.png -s parchment-vellum -o map-loop.gif

# 3x2 proof sheet of all six stocks
papergrade sheet photo.jpg -o proof-sheet.png

# Local dark-mode studio
papergrade studio
```

## CLI reference

```
papergrade apply [INPUT] -o OUTPUT [-s STOCK] [options]
  INPUT                    image (png/jpg/webp/tiff) or clip (mp4/mov/gif/webm); omit for the built-in demo
  -s, --stock              one of the six stocks (default: broadsheet-1920)
  --demo {gazette,memo}    built-in demo document to use when INPUT is omitted
  --width N                demo document width (default 900)
  --grain F                fibre grain amount
  --foxing F               foxing / age spots
  --bleed F                ink bleed / feathering
  --halftone F             halftone dot screen amount
  --halftone-cell F        halftone pitch in px (at 900 px width)
  --vignette F             vignette strength
  --crease MODE            none | bi-fold | tri-fold | crumpled
  --crease-strength F      crease depth
  --stamp TEXT             rubber stamp text (DECLASSIFIED, ARCHIVE, custom); 'none' disables
  --stamp-color #RRGGBB    stamp ink colour
  --stamp-angle DEG        stamp rotation (default -14)
  --stamp-pos X,Y          stamp centre as fractions (default 0.66,0.885)
  --stamp-scale F          stamp size (default 0.8)
  --redactions BOXES       'x0,y0,x1,y1;...' fractions, or 'none'
  --intensity F            0 = clean print, 1 = full stock treatment
  --seed N                 deterministic texture seed (default 1926)
  --transparent            keep area outside deckle edges transparent (PNG)
  --jitter F               video gate-weave jitter amount (0 disables)
  --max-frames N           limit frames (positive integer)
  --fps F                  output frame rate override (positive, finite)

papergrade sheet [INPUT] [-o proof-sheet.png] [--panel-width 560] [--seed 1926]
papergrade studio [--host 127.0.0.1] [--port 8765] [--no-browser]
papergrade stocks
```

All artifact amounts default to the chosen stock's own recipe; any flag overrides it.

## Python API

```python
from papergrade import grade, GradeOptions, list_stocks
from papergrade.demo import generate_demo_document, generate_demo_memo
from papergrade.media import load_image, save_image
from papergrade.sheets import proof_sheet

src = load_image("map.png")

# One stock, with overrides
out = grade(src, "parchment-vellum", GradeOptions(foxing=1.2, crease="bi-fold", stamp="ARCHIVE"))
save_image(out, "map-vellum.png")

# Every stock
for slug in list_stocks():
    save_image(grade(generate_demo_document(), slug), f"{slug}.png")

# Proof sheet
save_image(proof_sheet(src), "proof-sheet.png")
```

`grade()` is deterministic for a given `seed`, so batches and video frames share the same paper texture.

## papergrade studio

`papergrade studio` starts a local web UI on the standard library's `http.server` (no extra dependencies) and opens `http://127.0.0.1:8765/`:

- stock selector for all six archival stocks with descriptions
- artifact sliders: intensity, fibre grain, foxing, ink bleed, halftone, vignette, crease depth, plus fold-crease mode
- rubber-stamp editor: free text, `DECLASSIFIED` / `ARCHIVE` presets, ink colour, angle, size and X/Y position
- source switch between the built-in gazette and memo demos, or upload your own image
- live preview that re-renders as you drag, and **Download PNG** at full resolution

## How it works

1. The source is reduced to an ink-coverage map (luminance, alpha-aware).
2. Ink is prepared per stock: fibre-modulated bleed and dot gain, a 45° rotated halftone screen for newsprint, swelling burin hatching for copperplate tonal passages (lettering stays as solid strokes), or inversion for microfiche and cyanotype.
3. The stock's paper base is synthesised from fractal noise: fibre fields, laid lines, mottling, foxing clusters, tideline water stains, fold-crease shading, edge burn and vignette.
4. Stock furniture is composited: deckle edge (vellum), plate mark (copperplate), film border, dust and scratches (microfiche), grid (blueprint), hole punches, staple, redaction bars and rubber stamp (memo).
5. Video frames share the static paper and add per-frame gate weave and exposure flicker.

## License

MIT © proofgauge

## Protecting inputs and replacing exports

Choose a separate output for `apply` and `sheet`. The CLI rejects the input
file itself, a hard link to it and other paths to the same file. This includes
the default `proof-sheet.png`. An existing, unrelated regular file can still be
updated. Symlink and directory destinations are rejected.

For clips and GIFs, use an H.264 container (`.mp4`, `.mov`, `.m4v`, `.mkv`,
`.avi`) or `.gif`. WebM input is supported. A clip with a PNG or JPEG
destination returns exit code 2 before decoding, even with `--max-frames 1`.
The frame limit controls the length of a video export.

Try the check in a temporary directory. The first command creates a clip
from the demo page. The second conversion should stop without creating
`frame.png`.

```sh
work=$(mktemp -d)
papergrade apply --width 300 --max-frames 1 -o "$work/clip.mp4"
papergrade apply "$work/clip.mp4" --max-frames 1 -o "$work/frame.png"
```

To save one frame as a still, decode it explicitly in Python.

```python
from contextlib import closing

from papergrade import grade
from papergrade.media import read_frames, save_image

_, frames = read_frames("clip.mp4", max_frames=1)
with closing(frames):
    first = next(frames, None)
    if first is None:
        raise ValueError("No video frames")
    save_image(grade(first), "first.png")
```

`save_image` and `VideoWriter` protect known inputs from Pillow images with
filenames, `load_image` and `read_frames`. The source paths stay in memory
through `grade`, `jitter_frame` and `proof_sheet`. For unnamed streams or after
external edits such as cropping, pass paths explicitly with
`inputs=("original.png", "overlay.png")`. Pillow's own `Image.save` bypasses
these checks.

Allow enough disk space for a temporary copy beside the destination. Each
file is replaced after a successful, nonempty write. There is no lock on
other processes, so avoid moving or editing inputs and outputs during a run.
This checks write completion only. Reopen important deliveries to confirm
their content.

Run these checks from the repository root with the development dependencies,
FFmpeg and ffprobe installed.

```sh
python -m pytest -q tests/test_input_protection.py tests/test_output_commit.py tests/test_video_writer.py
```

## Safe video output

Use `with VideoWriter(path, width, height, fps) as writer:` and call `writer.write(frame)` inside the block. Only a successful block with at least one frame replaces the destination. An error or interrupt stops FFmpeg and discards partial output. Explicit `close()` is also supported. Dimensions are cropped to the even output size. Smaller frames are rejected. The video reader processes the stored raster without applying rotation metadata. It raises an error on broken input.

### Small screens

The Studio adapts its controls and preview to narrow windows. Resizing the page leaves the export dimensions unchanged.

To check the layout locally, start `papergrade studio` on the loopback address.
With Node.js, Playwright and Chromium installed, run the command below in a
second terminal. Set `STUDIO_URL` to the local URL printed by Studio.
The test checks the actual page at eight widths from 320 to 1280 pixels.
Playwright is only needed for this test.

```sh
node tests/check-studio.cjs "$STUDIO_URL"
```
