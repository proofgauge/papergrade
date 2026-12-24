"""Parametric physical ageing artefacts: grain, foxing, creases, halftone, stamps."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from papergrade.noise import F32, blur, coords, fbm, rng_for, smoothstep
from papergrade.noise import shift as shift_

STAMP_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/sand-box/google/Courier Prime/CourierPrime-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    "C:/Windows/Fonts/courbd.ttf",
    "/System/Library/Fonts/Courier.ttc",
    "/Library/Fonts/Courier New Bold.ttf",
)


def load_font(candidates: tuple[str, ...], size: int) -> ImageFont.ImageFont:
    for c in candidates:
        if Path(c).exists():
            try:
                return ImageFont.truetype(c, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # pragma: no cover - very old Pillow
        return ImageFont.load_default()


# --------------------------------------------------------------------------- paper


def fiber_field(h: int, w: int, seed: int, scale: float = 1.0) -> np.ndarray:
    """Paper fibre grain in roughly [-1, 1]: fine pulp noise plus short fibre strands."""
    rng = rng_for(seed, 11)
    pulp = rng.standard_normal((h, w)).astype(F32)
    pulp = blur(pulp * 0.15 + 0.5, 0.45 * scale) - 0.5
    strands_h = value_noise_aniso(h, w, rng, 7.0 * scale, 1.3 * scale)
    strands_v = value_noise_aniso(h, w, rng, 1.3 * scale, 7.0 * scale)
    felt = fbm(h, w, rng, cell=28 * scale, octaves=3) - 0.5
    g = pulp * 2.2 + (strands_h - 0.5) * 0.9 + (strands_v - 0.5) * 0.9 + felt * 0.8
    return np.clip(g / (np.abs(g).max() + 1e-6), -1, 1)


def value_noise_aniso(h, w, rng, sx, sy):
    from papergrade.noise import stretched_noise

    return stretched_noise(h, w, rng, sx, sy)


def laid_lines(h: int, w: int, spacing: float = 5.0) -> np.ndarray:
    """Laid-paper chain pattern: fine horizontal lines with wider chain lines."""
    y = np.arange(h, dtype=F32)[:, None]
    laid = np.cos(2 * math.pi * y / spacing)
    x = np.arange(w, dtype=F32)[None, :]
    chain = np.exp(-(((x % (spacing * 9)) - spacing * 4.5) ** 2) / (2 * 1.2**2))
    return (laid * 0.6 + chain * 0.8).astype(F32) * np.ones((h, w), F32)


def foxing_spots(h: int, w: int, seed: int, density: float = 1.0) -> np.ndarray:
    """Foxing / age spots in [0, 1]: clusters of rust-brown blotches with darker rims."""
    rng = rng_for(seed, 23)
    img = Image.new("L", (w, h), 0)
    rim = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    dr = ImageDraw.Draw(rim)
    n_clusters = int(round(9 * density))
    s = min(h, w) / 900.0
    for _ in range(n_clusters):
        cx, cy = rng.uniform(0, w), rng.uniform(0, h)
        # foxing favours edges and corners a little
        for _ in range(int(rng.integers(3, 9))):
            px = cx + rng.normal(0, 70 * s)
            py = cy + rng.normal(0, 70 * s)
            r = float(rng.uniform(3, 16) * s * rng.uniform(0.7, 1.6))
            ry = r * float(rng.uniform(0.7, 1.3))
            v = int(rng.uniform(90, 200))
            d.ellipse([px - r, py - ry, px + r, py + ry], fill=v)
            dr.ellipse([px - r, py - ry, px + r, py + ry], outline=255, width=max(1, int(2 * s)))
    # scattered pin-point specks
    for _ in range(int(round(140 * density))):
        px, py = rng.uniform(0, w), rng.uniform(0, h)
        r = float(rng.uniform(0.6, 2.2) * s)
        d.ellipse([px - r, py - r, px + r, py + r], fill=int(rng.uniform(80, 220)))
    body = np.asarray(img, F32) / 255.0
    edge = np.asarray(rim, F32) / 255.0
    mott = fbm(h, w, rng_for(seed, 24), cell=9 * s, octaves=3)
    body = blur(body, 2.2 * s) * (0.55 + 0.9 * mott)
    edge = blur(edge, 1.2 * s) * 0.6
    return np.clip(body + edge * (body > 0.03), 0, 1)


def water_stains(h: int, w: int, seed: int, count: int = 3) -> np.ndarray:
    """Tide-line water stains: pale interiors bounded by a darker dried ring."""
    rng = rng_for(seed, 31)
    x, y = coords(h, w)
    out = np.zeros((h, w), F32)
    s = min(h, w) / 900.0
    for _ in range(count):
        cx, cy = rng.uniform(0.05, 0.95) * w, rng.uniform(0.05, 0.95) * h
        rad = rng.uniform(60, 170) * s
        wob = fbm(h, w, rng, cell=40 * s, octaves=3) - 0.5
        dist = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / rad + wob * 0.35
        inside = 1.0 - smoothstep(0.96, 1.0, dist)
        ring = np.exp(-((dist - 0.97) ** 2) / (2 * 0.025**2))
        out += inside * 0.25 + ring * 0.9
    return np.clip(out, 0, 1.4)


CREASE_MODES = ("none", "bi-fold", "tri-fold", "crumpled")


def crease_field(
    h: int, w: int, seed: int, mode: str = "none", strength: float = 1.0
) -> tuple[np.ndarray, np.ndarray]:
    """Return (height, shade) where shade > 0 is a lit ridge and < 0 a shadowed valley."""
    if mode not in CREASE_MODES:
        raise ValueError(f"unknown crease mode {mode!r}; choose from {', '.join(CREASE_MODES)}")
    height = np.zeros((h, w), F32)
    if mode == "none" or strength <= 0:
        return height, height.copy()
    rng = rng_for(seed, 41)
    x, y = coords(h, w)
    s = min(h, w) / 900.0
    lines: list[tuple[float, float, float, float, float]] = []  # x0,y0,x1,y1,amp
    wob = (fbm(h, w, rng, cell=90 * s, octaves=3) - 0.5) * 6 * s
    if mode == "bi-fold":
        lines.append((w / 2, 0, w / 2 + rng.uniform(-4, 4), h, 1.0))
    elif mode == "tri-fold":
        lines.append((w / 3, 0, w / 3 + rng.uniform(-4, 4), h, 0.9))
        lines.append((2 * w / 3, 0, 2 * w / 3 + rng.uniform(-4, 4), h, -0.9))
    else:  # crumpled
        lines.append((w / 2, 0, w / 2 + rng.uniform(-6, 6), h, 0.8))
        lines.append((0, h / 2, w, h / 2 + rng.uniform(-6, 6), -0.7))
        for _ in range(11):
            ang = rng.uniform(0, math.pi)
            cx, cy = rng.uniform(0, w), rng.uniform(0, h)
            ln = rng.uniform(0.25, 0.8) * max(h, w)
            dx, dy = math.cos(ang) * ln / 2, math.sin(ang) * ln / 2
            lines.append((cx - dx, cy - dy, cx + dx, cy + dy, float(rng.choice([-1, 1])) * rng.uniform(0.35, 0.8)))
    for x0, y0, x1, y1, amp in lines:
        vx, vy = x1 - x0, y1 - y0
        ln = math.hypot(vx, vy) + 1e-6
        nx, ny = -vy / ln, vx / ln
        t = ((x - x0) * vx + (y - y0) * vy) / (ln * ln)
        dist = (x - x0) * nx + (y - y0) * ny + wob
        width = (2.2 + 1.6 * abs(amp)) * s
        ridge = np.exp(-(dist**2) / (2 * width**2)) * amp
        # fold fades slightly towards the ends for crumpled creases
        if mode == "crumpled" and abs(amp) < 0.85:
            ridge = ridge * smoothstep(-0.05, 0.15, t) * (1 - smoothstep(0.85, 1.05, t))
        height += ridge
    # lighting from upper-left: gradient of height dotted with light dir
    gy, gx = np.gradient(blur(height, 1.0 * s))
    shade = -(gx * 0.7 + gy * 0.7) * 9.0
    shade += height * 0.12  # ridge tops catch a little light
    return height, np.clip(shade * strength, -1.5, 1.5)


def vignette(h: int, w: int, amount: float = 1.0, power: float = 2.2) -> np.ndarray:
    """Edge-darkening mask in [0, 1] (0 = centre, 1 = corner)."""
    x, y = coords(h, w)
    nx = (x / max(w - 1, 1) - 0.5) * 2
    ny = (y / max(h - 1, 1) - 0.5) * 2
    r = np.sqrt(nx**2 * 0.85 + ny**2 * 0.85) / math.sqrt(1.7)
    return (smoothstep(0.45, 1.05, r) ** (power / 2) * amount).astype(F32)


def edge_burn(h: int, w: int, seed: int, width: float = 0.06) -> np.ndarray:
    """Irregular browned page edges (oxidation), stronger at corners."""
    x, y = coords(h, w)
    d = np.minimum(np.minimum(x, w - 1 - x) / w, np.minimum(y, h - 1 - y) / h)
    wob = fbm(h, w, rng_for(seed, 51), cell=60, octaves=3)
    d = d + (wob - 0.5) * width * 0.9
    return (1.0 - smoothstep(0.0, width, d)).astype(F32)


def dust_specks(h: int, w: int, seed: int, count: int = 400, bright: bool = True) -> np.ndarray:
    rng = rng_for(seed, 61)
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    s = min(h, w) / 900.0
    for _ in range(count):
        px, py = rng.uniform(0, w), rng.uniform(0, h)
        r = float(rng.uniform(0.4, 1.6) * s)
        d.ellipse([px - r, py - r, px + r, py + r], fill=int(rng.uniform(120, 255)))
    # hairs and lint fibres
    for _ in range(max(2, count // 60)):
        px, py = rng.uniform(0, w), rng.uniform(0, h)
        pts = [(px, py)]
        ang = rng.uniform(0, 2 * math.pi)
        for _ in range(int(rng.integers(3, 7))):
            ang += rng.normal(0, 0.6)
            step = rng.uniform(6, 18) * s
            px, py = px + math.cos(ang) * step, py + math.sin(ang) * step
            pts.append((px, py))
        d.line(pts, fill=int(rng.uniform(90, 200)), width=1)
    a = np.asarray(img, F32) / 255.0
    return a if bright else -a


def scratches(h: int, w: int, seed: int, count: int = 6) -> np.ndarray:
    rng = rng_for(seed, 71)
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    for _ in range(count):
        x0 = rng.uniform(0, w)
        drift = rng.uniform(-12, 12)
        d.line([(x0, 0), (x0 + drift, h)], fill=int(rng.uniform(60, 160)), width=1)
    return np.asarray(img, F32) / 255.0


# --------------------------------------------------------------------------- ink


def ink_bleed(ink: np.ndarray, amount: float, seed: int = 0) -> np.ndarray:
    """Feather ink into paper fibres: soft spread, fibre-modulated edges and dot gain."""
    if amount <= 0:
        return ink
    s = min(ink.shape) / 900.0
    spread = blur(ink, (0.5 + 1.4 * amount) * s)
    fib = fiber_field(*ink.shape, seed + 5)
    edge = (spread > 0.04) & (spread < 0.9)
    feather = np.clip(spread + fib * 0.22 * amount * edge, 0, 1)
    # dot gain: ink soaks outward and strokes thicken slightly
    gained = np.clip(feather * (1.0 + 0.45 * amount) - 0.04 * amount, 0, 1)
    return np.clip(ink * (1.0 - 0.6 * amount) + np.maximum(gained, ink) * 0.6 * amount, 0, 1)


def halftone(tone: np.ndarray, cell: float = 6.0, angle: float = 45.0, softness: float = 0.9) -> np.ndarray:
    """AM clustered-dot halftone screen. `tone` is ink coverage in [0, 1]; returns ink."""
    h, w = tone.shape
    x, y = coords(h, w)
    a = math.radians(angle)
    xr = x * math.cos(a) + y * math.sin(a)
    yr = -x * math.sin(a) + y * math.cos(a)
    # slightly soften the source so dots merge smoothly in shadows
    t = blur(tone, cell * 0.35)
    fx = (xr / cell) - np.floor(xr / cell) - 0.5
    fy = (yr / cell) - np.floor(yr / cell) - 0.5
    dist = np.sqrt(fx**2 + fy**2) * math.sqrt(2)  # 0 centre .. ~1 corner
    # dot radius grows with coverage; sqrt keeps midtone area proportional
    spot = np.sqrt(np.clip(t, 0, 1)) * 1.02
    aa = softness / cell
    dots = 1.0 - smoothstep(spot - aa, spot + aa, dist)
    dots = np.where(t > 0.985, 1.0, dots)
    dots = np.where(t < 0.015, 0.0, dots)
    return dots.astype(F32)


def engraving(tone: np.ndarray, spacing: float = 4.0, seed: int = 0) -> np.ndarray:
    """Copperplate look: parallel swelling burin lines, cross-hatched as tone deepens.

    Each hatch family is a set of parallel lines whose thickness grows with local ink
    coverage, the way an engraver widens the burin cut in shadow.
    """
    h, w = tone.shape
    x, y = coords(h, w)
    t = blur(tone, 0.8)
    wob = (fbm(h, w, rng_for(seed, 81), cell=60, octaves=3) - 0.5) * 0.9
    out = np.zeros((h, w), F32)
    families = ((42.0, 0.05, 0.62), (-48.0, 0.34, 0.55), (0.0, 0.62, 0.45), (90.0, 0.82, 0.4))
    for ang, thresh, max_w in families:
        a = math.radians(ang)
        u = (-x * math.sin(a) + y * math.cos(a)) / spacing + wob
        f = np.abs((u - np.floor(u)) - 0.5) * 2.0  # 0 on line centre, 1 midway between lines
        lw = np.clip((t - thresh) / (1.0 - thresh), 0, 1) ** 0.75 * max_w
        aa = 0.16
        line = 1.0 - smoothstep(lw - aa, lw + aa, f)
        line = np.where(lw <= 0.02, 0.0, line)
        out = np.maximum(out, line)
    # faintest tones keep a sparse stipple of short flicks
    light = (t > 0.02) & (t <= 0.05)
    out = np.where(light, out * 0.6, out)
    # solid plate tone in the deepest shadows
    out = np.maximum(out, smoothstep(0.93, 1.0, t))
    return out.astype(F32)


# --------------------------------------------------------------------------- marks


def render_stamp(
    h: int,
    w: int,
    text: str,
    seed: int = 0,
    angle: float = -14.0,
    pos: tuple[float, float] = (0.62, 0.2),
    scale: float = 1.0,
) -> np.ndarray:
    """Distressed rubber-stamp mask in [0, 1] with a double-line rounded frame."""
    text = (text or "").strip().upper()
    if not text:
        return np.zeros((h, w), F32)
    s = min(h, w) / 900.0 * scale
    size = int(max(18, 78 * s))
    font = load_font(STAMP_FONT_CANDIDATES, size)
    tmp = Image.new("L", (10, 10))
    bbox = ImageDraw.Draw(tmp).textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = int(size * 0.45), int(size * 0.38)
    sw, sh = tw + pad_x * 2, th + pad_y * 2
    layer = Image.new("L", (sw, sh), 0)
    d = ImageDraw.Draw(layer)
    lw = max(2, int(size * 0.07))
    d.rounded_rectangle([lw, lw, sw - lw, sh - lw], radius=int(size * 0.18), outline=255, width=lw)
    d.rounded_rectangle(
        [lw * 3, lw * 3, sw - lw * 3, sh - lw * 3], radius=int(size * 0.12), outline=255, width=max(1, lw // 2)
    )
    d.text((pad_x - bbox[0], pad_y - bbox[1]), text, font=font, fill=255)
    layer = layer.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    canvas = Image.new("L", (w, h), 0)
    cx, cy = pos[0] * w, pos[1] * h
    canvas.paste(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))
    m = np.asarray(canvas, F32) / 255.0
    # uneven pressure: rubber stamps print patchily
    press = fbm(h, w, rng_for(seed, 91), cell=14 * s, octaves=4)
    grain = rng_for(seed, 92).random((h, w), dtype=F32)
    distress = smoothstep(0.22, 0.62, press * 0.75 + grain * 0.25)
    m = blur(m, 0.6 * s) * (0.35 + 0.65 * distress)
    return np.clip(m * 1.15, 0, 1)


def redaction_bars(
    h: int, w: int, boxes: list[tuple[float, float, float, float]], seed: int = 0
) -> np.ndarray:
    """Black marker redaction bars; boxes are fractional (x0, y0, x1, y1)."""
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    rng = rng_for(seed, 95)
    for x0, y0, x1, y1 in boxes:
        j = lambda v: v + rng.uniform(-1.5, 1.5)  # noqa: E731
        d.rectangle([j(x0 * w), j(y0 * h), j(x1 * w), j(y1 * h)], fill=255)
    m = np.asarray(img, F32) / 255.0
    streak = value_noise_aniso(h, w, rng, 30, 1.5)
    return np.clip(m * (0.9 + 0.1 * streak), 0, 1)


def hole_punches(h: int, w: int, count: int = 2) -> tuple[np.ndarray, np.ndarray]:
    """Return (hole mask, rim shadow) for filing holes along the left margin."""
    img = Image.new("L", (w, h), 0)
    rim = Image.new("L", (w, h), 0)
    d, dr = ImageDraw.Draw(img), ImageDraw.Draw(rim)
    s = min(h, w) / 900.0
    r = 13 * s
    cx = 34 * s
    ys = [h * 0.5] if count == 1 else [h * (0.5 + (i - (count - 1) / 2) * 0.075) for i in range(count)]
    for cy in ys:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
        dr.ellipse([cx - r - 2 * s, cy - r - 2 * s, cx + r + 2 * s, cy + r + 2 * s], outline=255, width=max(1, int(3 * s)))
    hole = np.asarray(img, F32) / 255.0
    rim_a = np.asarray(rim, F32) / 255.0
    # punched holes cast a shadow on the lower-right inner wall and catch light opposite
    rim_a = np.clip(rim_a + np.clip(shift_(hole, int(2 * s) + 1, int(2 * s) + 1) - hole, 0, 1), 0, 1)
    rim_a = blur(rim_a, 1.0 * s)
    return hole, rim_a


def staple_mark(h: int, w: int) -> np.ndarray:
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    s = min(h, w) / 900.0
    cx, cy = 60 * s, 58 * s
    ln, t = 34 * s, 4.5 * s
    ang = math.radians(-45)
    dx, dy = math.cos(ang) * ln / 2, math.sin(ang) * ln / 2
    d.line([cx - dx, cy - dy, cx + dx, cy + dy], fill=255, width=max(1, int(t)))
    a = np.asarray(img, F32) / 255.0
    return a


def deckle_mask(h: int, w: int, seed: int, depth: float = 0.018) -> tuple[np.ndarray, np.ndarray]:
    """Irregular hand-torn deckle edge: (paper alpha, edge shadow band)."""
    rng = rng_for(seed, 101)
    x, y = coords(h, w)
    s = min(h, w) / 900.0
    dep = depth * min(h, w)

    def rough(n: int) -> np.ndarray:
        g = rng.random(max(4, n // 24)).astype(F32)
        sm = np.interp(np.linspace(0, len(g) - 1, n), np.arange(len(g)), g)
        fine = rng.random(n).astype(F32)
        fine = np.convolve(fine, np.ones(3) / 3, mode="same")
        return (sm * 0.75 + fine * 0.25).astype(F32)

    top, bot = rough(w) * dep + dep * 0.25, rough(w) * dep + dep * 0.25
    left, right = rough(h) * dep + dep * 0.25, rough(h) * dep + dep * 0.25
    inside = (
        (y >= top[None, :])
        & (y <= h - 1 - bot[None, :])
        & (x >= left[:, None])
        & (x <= w - 1 - right[:, None])
    ).astype(F32)
    alpha = blur(inside, 0.7 * s)
    dist_edge = np.minimum(
        np.minimum(y - top[None, :], h - 1 - bot[None, :] - y),
        np.minimum(x - left[:, None], w - 1 - right[:, None] - x),
    )
    band = np.exp(-np.clip(dist_edge, 0, None) / (10 * s)) * inside
    thin = np.exp(-np.clip(dist_edge, 0, None) / (2.2 * s)) * inside
    return alpha, np.clip(band * 0.45 + thin * 0.35, 0, 1)


def plate_mark(h: int, w: int, inset: float = 0.045) -> np.ndarray:
    """Debossed copper-plate impression border: returns signed bevel shading."""
    s = min(h, w) / 900.0
    m = int(round(inset * min(h, w)))
    img = Image.new("L", (w, h), 0)
    ImageDraw.Draw(img).rectangle([m, m, w - 1 - m, h - 1 - m], fill=255)
    inside = np.asarray(img, F32) / 255.0
    soft = blur(inside, 1.6 * s)
    gy, gx = np.gradient(soft)
    bevel = -(gx * 0.7 + gy * 0.7) * 14 * s
    return np.clip(bevel, -1, 1).astype(F32)


def film_border_mask(h: int, w: int, inset: float = 0.035) -> np.ndarray:
    m = int(round(inset * min(h, w)))
    img = Image.new("L", (w, h), 0)
    ImageDraw.Draw(img).rounded_rectangle([m, m, w - 1 - m, h - 1 - m], radius=m, fill=255)
    return blur(np.asarray(img, F32) / 255.0, 1.2)


__all__ = [n for n in dir() if not n.startswith("_")]
_ = ImageFilter
