"""Command-line interface for papergrade."""

from __future__ import annotations

import argparse
import math
import sys
from contextlib import ExitStack, closing
from pathlib import Path

from PIL import Image

from papergrade import __version__
from papergrade._output import check_output
from papergrade.demo import generate_demo_document, generate_demo_memo
from papergrade.engine import STOCKS, GradeOptions, get_stock, grade, jitter_frame, list_stocks
from papergrade.media import (
    VIDEO_OUTPUTS,
    VideoWriter,
    check_video_output,
    is_video,
    load_image,
    read_frames,
    save_image,
)


def _parse_redactions(text: str | None):
    if text is None:
        return None
    if text.strip().lower() in ("none", "off", ""):
        return ()
    boxes = []
    for part in text.split(";"):
        vals = [float(v) for v in part.split(",")]
        if len(vals) != 4:
            raise argparse.ArgumentTypeError("redactions use x0,y0,x1,y1 fractions separated by ';'")
        boxes.append(tuple(vals))
    return tuple(boxes)


def _parse_pos(text: str) -> tuple[float, float]:
    try:
        x, y = (float(v) for v in text.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("position must be 'x,y' fractions, e.g. 0.66,0.88") from exc
    return x, y


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="papergrade",
        description="Archival paper, newsprint, microfiche and vintage print-plate aging compositor.",
    )
    p.add_argument("--version", action="version", version=f"papergrade {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("apply", help="age an image or video clip onto an archival stock")
    a.add_argument("input", nargs="?", help="input image/video; omit to use the built-in demo document")
    a.add_argument(
        "-o", "--output", required=True,
        help="separate output path for a still (e.g. .png or .jpg) or clip. "
             f"Video and GIF inputs require one of {', '.join(sorted(VIDEO_OUTPUTS))}",
    )
    a.add_argument("-s", "--stock", default="broadsheet-1920", choices=list_stocks())
    a.add_argument("--demo", choices=("gazette", "memo"), help="use a built-in demo document")
    a.add_argument("--width", type=int, default=900, help="demo document width (default 900)")
    for name in ("grain", "foxing", "bleed", "halftone", "vignette", "crease-strength"):
        a.add_argument(f"--{name}", type=float, default=None, help=f"override {name} amount (0..1)")
    a.add_argument("--halftone-cell", type=float, default=None, help="halftone screen pitch in px at 900px")
    a.add_argument("--crease", choices=("none", "bi-fold", "tri-fold", "crumpled"), default=None)
    a.add_argument("--stamp", default=None, help="rubber stamp text, e.g. ARCHIVE; 'none' disables")
    a.add_argument("--stamp-color", default=None, help="stamp ink colour, hex like '#8a2a2a'")
    a.add_argument("--stamp-angle", type=float, default=-14.0)
    a.add_argument("--stamp-pos", type=_parse_pos, default=(0.66, 0.885), help="stamp centre 'x,y' fractions")
    a.add_argument("--stamp-scale", type=float, default=0.8)
    a.add_argument("--redactions", default=None, help="'x0,y0,x1,y1;...' fractions, or 'none'")
    a.add_argument("--intensity", type=float, default=1.0, help="blend all ageing toward the clean print (0..1)")
    a.add_argument("--seed", type=int, default=1926)
    a.add_argument("--transparent", action="store_true", help="transparent outside deckle edges (PNG)")
    a.add_argument("--jitter", type=float, default=1.0, help="video gate-weave jitter amount (0 disables)")
    a.add_argument("--max-frames", type=int, default=None, help="positive video frame limit")
    a.add_argument("--fps", type=float, default=None, help="positive, finite output frame rate")

    s = sub.add_parser("sheet", help="render the 3x2 six-stock proof sheet")
    s.add_argument("input", nargs="?", help="source image; omit for the built-in demo document")
    s.add_argument("-o", "--output", default="proof-sheet.png")
    s.add_argument("--panel-width", type=int, default=560)
    s.add_argument("--seed", type=int, default=1926)

    st = sub.add_parser("studio", help="launch the local dark-mode web studio")
    st.add_argument("--host", default="127.0.0.1")
    st.add_argument("--port", type=int, default=8765)
    st.add_argument("--no-browser", action="store_true")

    sub.add_parser("stocks", help="list the six archival stocks")
    return p


def options_from_args(ns: argparse.Namespace) -> GradeOptions:
    return GradeOptions(
        grain=ns.grain,
        foxing=ns.foxing,
        bleed=ns.bleed,
        halftone=ns.halftone,
        halftone_cell=ns.halftone_cell,
        vignette=ns.vignette,
        crease=ns.crease,
        crease_strength=ns.crease_strength,
        stamp=ns.stamp,
        stamp_color=ns.stamp_color,
        stamp_angle=ns.stamp_angle,
        stamp_pos=ns.stamp_pos,
        stamp_scale=ns.stamp_scale,
        redactions=_parse_redactions(ns.redactions),
        intensity=ns.intensity,
        seed=ns.seed,
        transparent_outside=ns.transparent,
    )


def _demo(kind: str | None, stock: str, width: int) -> Image.Image:
    if kind == "memo":
        return generate_demo_memo(width, int(round(width * 4 / 3)))
    return generate_demo_document(width, int(round(width * 4 / 3)))


def cmd_apply(ns: argparse.Namespace) -> int:
    opts = options_from_args(ns)
    get_stock(ns.stock)
    out = Path(ns.output)
    check_output(out, (Path(ns.input),) if ns.input else ())
    if ns.max_frames is not None and ns.max_frames <= 0:
        raise ValueError("--max-frames must be positive")
    if ns.fps is not None and (not math.isfinite(ns.fps) or ns.fps <= 0):
        raise ValueError("--fps must be positive and finite")
    if ns.input and is_video(ns.input):
        check_video_output(out)
        info, frames = read_frames(ns.input, ns.max_frames)
        fps = ns.fps or info["fps"]
        vw = None
        n = 0
        with closing(frames), ExitStack() as stack:
            for i, fr in enumerate(frames):
                g = grade(fr, ns.stock, opts, frame=i)
                if ns.jitter > 0:
                    g = jitter_frame(g, i, opts.seed, ns.jitter)
                if vw is None:
                    vw = stack.enter_context(VideoWriter(out, g.width, g.height, fps))
                vw.write(g)
                n += 1
        if vw is None:
            print("error: no frames decoded from input", file=sys.stderr)
            return 2
        print(f"wrote {out} ({n} frames, {ns.stock})")
        return 0

    src = load_image(ns.input) if ns.input else _demo(ns.demo, ns.stock, ns.width)
    g = grade(src, ns.stock, opts)
    if out.suffix.lower() in VIDEO_OUTPUTS:
        fps = ns.fps or 24.0
        n = ns.max_frames or int(fps * 3)
        with VideoWriter(out, g.width, g.height, fps) as vw:
            for i in range(n):
                vw.write(jitter_frame(g, i, opts.seed, ns.jitter) if ns.jitter > 0 else g)
        print(f"wrote {out} ({n} frames, {ns.stock})")
        return 0
    save_image(g, out)
    print(f"wrote {out} ({g.width}x{g.height}, {ns.stock})")
    return 0


def cmd_sheet(ns: argparse.Namespace) -> int:
    from papergrade.sheets import proof_sheet

    check_output(Path(ns.output), (Path(ns.input),) if ns.input else ())
    src = load_image(ns.input) if ns.input else None
    sheet = proof_sheet(src, panel_w=ns.panel_width, options=GradeOptions(seed=ns.seed))
    save_image(sheet, ns.output)
    print(f"wrote {ns.output} ({sheet.width}x{sheet.height})")
    return 0


def cmd_stocks() -> int:
    for slug in list_stocks():
        st = STOCKS[slug]
        print(f"{slug:<22} {st.name:<22} {st.description}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ns = build_parser().parse_args(argv)
    try:
        if ns.cmd == "apply":
            return cmd_apply(ns)
        if ns.cmd == "sheet":
            return cmd_sheet(ns)
        if ns.cmd == "stocks":
            return cmd_stocks()
        if ns.cmd == "studio":
            from papergrade.studio import serve

            serve(ns.host, ns.port, open_browser=not ns.no_browser)
            return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
