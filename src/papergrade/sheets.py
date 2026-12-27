"""Showcase layouts: the six-stock proof sheet and the animated stock cycle GIF."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from papergrade._output import check_output, source_paths, with_sources
from papergrade.artifacts import load_font
from papergrade.demo import generate_demo_document
from papergrade.engine import STOCKS, GradeOptions, grade, list_stocks
from papergrade.media import VideoWriter

SERIF_B = ("/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
           "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf")
SERIF_I = ("/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
           "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf")
SERIF = ("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")
SANS = ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")

BG = (24, 21, 18)
IVORY = (236, 228, 210)
MUTED = (168, 154, 130)
GOLD = (196, 160, 96)


def _tracked(draw: ImageDraw.ImageDraw, xy, text, font, fill, tracking=0.0, anchor_center=False):
    widths = [draw.textlength(ch, font=font) for ch in text]
    total = sum(widths) + tracking * max(len(text) - 1, 0)
    x, y = xy
    if anchor_center:
        x -= total / 2
    for ch, cw in zip(text, widths, strict=True):
        draw.text((x, y), ch, font=font, fill=fill)
        x += cw + tracking
    return total


def _panel(img: Image.Image, pw: int) -> Image.Image:
    ph = int(round(pw * 4 / 3))
    p = img.convert("RGB")
    if p.size != (pw, ph):
        p = p.resize((pw, ph), Image.Resampling.LANCZOS)
    return p


def _paste_with_shadow(canvas: Image.Image, panel: Image.Image, xy, blur=18, offset=(0, 12), opacity=0.6):
    x, y = xy
    pad = blur * 3
    sh = Image.new("L", (panel.width + pad * 2, panel.height + pad * 2), 0)
    ImageDraw.Draw(sh).rectangle([pad, pad, pad + panel.width, pad + panel.height], fill=int(255 * opacity))
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    canvas.paste(Image.new("RGB", sh.size, (0, 0, 0)), (x - pad, y - pad + offset[1]), sh)
    canvas.paste(panel, (x, y))
    ImageDraw.Draw(canvas).rectangle([x - 1, y - 1, x + panel.width, y + panel.height], outline=(58, 50, 42))


def render_stock(src: Image.Image, slug: str, options: GradeOptions | None = None) -> Image.Image:
    return grade(src, slug, options or GradeOptions())


def proof_sheet(src: Image.Image | None = None, panel_w: int = 560, options: GradeOptions | None = None) -> Image.Image:
    """3x2 showcase of all six stocks applied to one source document."""
    src = src or generate_demo_document(900, 1200)
    cols, rows = 3, 2
    gap_x, gap_y = 64, 56
    side = 96
    head_h = 190
    label_h = 96
    pw = panel_w
    ph = int(round(pw * 4 / 3))
    W = side * 2 + cols * pw + (cols - 1) * gap_x
    H = head_h + rows * (ph + label_h) + (rows - 1) * gap_y + 72
    canvas = Image.new("RGB", (W, H), BG)
    # subtle warm studio falloff
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse([W * 0.15, -H * 0.35, W * 0.85, H * 0.45], fill=26)
    glow = glow.filter(ImageFilter.GaussianBlur(W * 0.12))
    canvas = Image.composite(Image.new("RGB", (W, H), (44, 38, 31)), canvas, glow)
    d = ImageDraw.Draw(canvas)
    k = panel_w / 560
    _tracked(d, (W / 2, 52 * k), "PAPERGRADE", load_font(SERIF_B, int(58 * k)), IVORY, tracking=14 * k,
             anchor_center=True)
    sub = "Six archival print & paper stocks, one source document"
    _tracked(d, (W / 2, 126 * k), sub.upper(), load_font(SANS, int(19 * k)), MUTED, tracking=4.5 * k,
             anchor_center=True)
    lw = 300 * k
    d.line([W / 2 - lw, 166 * k, W / 2 - 18 * k, 166 * k], fill=GOLD, width=1)
    d.line([W / 2 + 18 * k, 166 * k, W / 2 + lw, 166 * k], fill=GOLD, width=1)
    d.polygon([(W / 2, 161 * k), (W / 2 + 5 * k, 166 * k), (W / 2, 171 * k), (W / 2 - 5 * k, 166 * k)], fill=GOLD)

    for i, slug in enumerate(list_stocks()):
        st = STOCKS[slug]
        r, c = divmod(i, cols)
        x = side + c * (pw + gap_x)
        y = head_h + r * (ph + label_h + gap_y)
        _paste_with_shadow(canvas, _panel(render_stock(src, slug, options), pw), (x, y), blur=int(20 * k))
        d = ImageDraw.Draw(canvas)
        ly = y + ph + int(22 * k)
        num = f"{i + 1:02d}"
        d.text((x, ly + 2 * k), num, font=load_font(SERIF_I, int(26 * k)), fill=GOLD)
        d.text((x + 50 * k, ly), st.name.upper(), font=load_font(SERIF_B, int(28 * k)), fill=IVORY)
        era = st.era.upper()
        ef = load_font(SANS, int(16 * k))
        ew = d.textlength(era, font=ef)
        d.text((x + pw - ew, ly + 9 * k), era, font=ef, fill=MUTED)
        d.text((x + 50 * k, ly + 40 * k), slug, font=load_font(SERIF_I, int(21 * k)), fill=MUTED)
    foot = "papergrade  ·  procedural archival compositor  ·  CPU only"
    _tracked(d, (W / 2, H - 46 * k), foot.upper(), load_font(SANS, int(15 * k)), (120, 108, 90), tracking=3 * k,
             anchor_center=True)
    return with_sources(canvas, src)


def demo_gif(path: str | Path, src: Image.Image | None = None, width: int = 520, fps: int = 24,
             hold: int = 22, wipe: int = 16) -> Path:
    """Animated diagonal wipe cycling through the six stocks."""
    src = src or generate_demo_document(900, 1200)
    sources = source_paths(src)
    check_output(Path(path), sources)
    frames = [_panel(render_stock(src, s), width) for s in list_stocks()]
    ph = frames[0].height
    names = [STOCKS[s].name for s in list_stocks()]
    cap_h = int(width * 0.11)
    W, H = width, ph + cap_h
    font = load_font(SERIF_B, int(width * 0.042))
    sfont = load_font(SANS, int(width * 0.026))

    def compose(img: Image.Image, label: str, idx: int) -> Image.Image:
        c = Image.new("RGB", (W, H), BG)
        c.paste(img, (0, 0))
        d = ImageDraw.Draw(c)
        d.text((int(W * 0.04), ph + int(cap_h * 0.22)), label, font=font, fill=IVORY)
        tag = f"{idx + 1} / 6"
        tw = d.textlength(tag, font=sfont)
        d.text((W - tw - int(W * 0.04), ph + int(cap_h * 0.36)), tag, font=sfont, fill=GOLD)
        return c

    import numpy as np

    yy, xx = np.mgrid[0:ph, 0:width]
    diag = (xx / width * 0.7 + yy / ph * 0.3).astype(np.float32)
    out = []
    n = len(frames)
    for i in range(n):
        j = (i + 1) % n
        for _ in range(hold):
            out.append(compose(frames[i], names[i], i))
        for t in range(wipe):
            p = (t + 1) / (wipe + 1)
            p = p * p * (3 - 2 * p)
            edge = p * 1.06 - 0.03
            m = np.clip((edge - diag) / 0.025, 0, 1)
            a = np.asarray(frames[i], np.float32)
            b = np.asarray(frames[j], np.float32)
            mix = a * (1 - m[..., None]) + b * m[..., None]
            # bright leading edge
            line = np.clip(1 - np.abs(diag - edge) / 0.006, 0, 1) * 0.35
            mix = mix * (1 - line[..., None]) + 255 * line[..., None]
            lab, idx = (names[i], i) if p < 0.5 else (names[j], j)
            out.append(compose(Image.fromarray(mix.astype(np.uint8), "RGB"), lab, idx))
    path = Path(path)
    with VideoWriter(path, W, H, fps, inputs=sources) as vw:
        for f in out:
            vw.write(f)
    return path
