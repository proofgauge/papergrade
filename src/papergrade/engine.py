"""Archival stock definitions and the compositing engine."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from papergrade import artifacts as A
from papergrade._output import with_sources
from papergrade.noise import F32, blur, fbm, hex_rgb, luminance, rng_for, shift, smoothstep, to_u8


@dataclass(frozen=True)
class Stock:
    slug: str
    name: str
    era: str
    description: str
    paper: str
    ink: str
    grain: float = 0.05
    foxing: float = 0.0
    stains: float = 0.0
    bleed: float = 0.2
    halftone: float = 0.0
    halftone_cell: float = 6.0
    vignette: float = 0.4
    crease: str = "none"
    crease_strength: float = 0.6
    edge_burn: float = 0.4
    mode: str = "print"  # print | negative | blueprint | engraving
    deckle: bool = False
    plate_mark: bool = False
    laid: bool = False
    holes: bool = False
    staple: bool = False
    stamp: str | None = None
    redactions: tuple[tuple[float, float, float, float], ...] = ()


STOCKS: dict[str, Stock] = {
    s.slug: s
    for s in (
        Stock(
            "broadsheet-1920",
            "Broadsheet 1920",
            "c. 1920",
            "Aged newsprint fibre, coarse 45\u00b0 halftone screen, ink bleed, yellowing vignette.",
            paper="#d9c89c",
            ink="#221c16",
            grain=0.07,
            foxing=0.25,
            bleed=0.45,
            halftone=1.0,
            halftone_cell=3.0,
            vignette=0.75,
            edge_burn=0.7,
            crease="bi-fold",
            crease_strength=0.45,
        ),
        Stock(
            "parchment-vellum",
            "Parchment Vellum",
            "manuscript",
            "Organic calfskin grain, foxing spots, deckle-edge shadow, warm umber tone.",
            paper="#e3cf9f",
            ink="#3a2412",
            grain=0.06,
            foxing=1.0,
            stains=0.8,
            bleed=0.3,
            vignette=0.45,
            edge_burn=0.55,
            deckle=True,
        ),
        Stock(
            "microfiche-scan",
            "Microfiche Scan",
            "archival scan",
            "Blue-tinted inverted negative scan, dust specks, optical bloom and frame border.",
            paper="#0b1426",
            ink="#c9dcf2",
            grain=0.04,
            bleed=0.1,
            vignette=0.6,
            edge_burn=0.0,
            mode="negative",
        ),
        Stock(
            "blueprint-cyanotype",
            "Blueprint Cyanotype",
            "ferro-prussiate",
            "Prussian-blue ferro-prussiate stock, crisp white linework, faint grid and fold creases.",
            paper="#123f7a",
            ink="#e8f1fb",
            grain=0.05,
            bleed=0.05,
            vignette=0.5,
            edge_burn=0.0,
            mode="blueprint",
            crease="tri-fold",
            crease_strength=0.7,
        ),
        Stock(
            "declassified-memo",
            "Declassified Memo",
            "typewriter era",
            "Bond paper, photocopier toner speckling, redaction bars, staple and hole-punch marks.",
            paper="#e9e5d8",
            ink="#1d1d22",
            grain=0.035,
            foxing=0.12,
            bleed=0.12,
            vignette=0.3,
            edge_burn=0.25,
            holes=True,
            staple=True,
            stamp="DECLASSIFIED",
            redactions=((0.665, 0.372, 0.935, 0.386), (0.690, 0.648, 0.905, 0.664)),
        ),
        Stock(
            "copperplate-etching",
            "Copperplate Etching",
            "intaglio",
            "Warm rag cotton paper, fine burin crosshatch, plate-mark deboss border.",
            paper="#efe5cc",
            ink="#2a211a",
            grain=0.045,
            foxing=0.35,
            bleed=0.05,
            vignette=0.25,
            edge_burn=0.3,
            mode="engraving",
            plate_mark=True,
            laid=True,
        ),
    )
}


@dataclass
class GradeOptions:
    """Parametric overrides; `None` means 'use the stock default'."""

    grain: float | None = None
    foxing: float | None = None
    bleed: float | None = None
    halftone: float | None = None
    halftone_cell: float | None = None
    vignette: float | None = None
    crease: str | None = None
    crease_strength: float | None = None
    stamp: str | None = None
    stamp_color: str | None = None
    stamp_angle: float = -14.0
    stamp_pos: tuple[float, float] = (0.66, 0.885)
    stamp_scale: float = 0.8
    redactions: tuple[tuple[float, float, float, float], ...] | None = None
    intensity: float = 1.0
    seed: int = 1926
    transparent_outside: bool = False
    extra: dict = field(default_factory=dict)


def list_stocks() -> list[str]:
    return list(STOCKS)


def get_stock(slug: str) -> Stock:
    key = slug.strip().lower()
    if key not in STOCKS:
        raise ValueError(f"unknown stock {slug!r}; choose from {', '.join(STOCKS)}")
    return STOCKS[key]


def _pick(v, default):
    return default if v is None else v


def _prepare_source(img: Image.Image) -> tuple[np.ndarray, np.ndarray | None]:
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        flat = Image.alpha_composite(bg, rgba).convert("RGB")
    else:
        flat = img.convert("RGB")
    rgb = np.asarray(flat, F32) / 255.0
    lum = luminance(rgb)
    # normalise paper white so scans with grey backgrounds still read as paper
    white = float(np.percentile(lum, 92))
    if white > 0.2:
        lum = np.clip(lum / white, 0, 1)
    ink = 1.0 - lum
    sat = rgb.max(-1) - rgb.min(-1)
    chroma = np.clip(sat * 1.4, 0, 1) * (1 - lum) ** 0.5
    return ink.astype(F32), np.stack([chroma, sat], -1).astype(F32)


def gradient_mag(a: np.ndarray) -> np.ndarray:
    gy, gx = np.gradient(a.astype(F32))
    return np.hypot(gx, gy).astype(F32)


def local_dark_line(ink: np.ndarray, s: float) -> np.ndarray:
    """1 where a dark pixel belongs to a thin stroke (text, rules) rather than a tonal area."""
    wide = blur(ink, 5.0 * max(s, 0.5))
    return np.clip(ink - wide * 0.85, 0, 1) * 1.6 + smoothstep(0.8, 0.98, ink) * 0.0


def _tint(paper: np.ndarray, ink_amt: np.ndarray, ink_col: np.ndarray) -> np.ndarray:
    return paper * (1 - ink_amt[..., None]) + ink_col[None, None, :] * ink_amt[..., None]


def grade(img: Image.Image, stock: str | Stock = "broadsheet-1920", options: GradeOptions | None = None,
          frame: int = 0) -> Image.Image:
    """Apply an archival stock to a PIL image and return an RGB (or RGBA) image."""
    st = get_stock(stock) if isinstance(stock, str) else stock
    o = options or GradeOptions()
    ink, _ = _prepare_source(img)
    h, w = ink.shape
    seed = int(o.seed)
    k = float(np.clip(o.intensity, 0, 1))
    s = min(h, w) / 900.0

    grain = _pick(o.grain, st.grain) * k
    foxing = _pick(o.foxing, st.foxing) * k
    bleed = _pick(o.bleed, st.bleed) * k
    ht = _pick(o.halftone, st.halftone) * k
    cell = _pick(o.halftone_cell, st.halftone_cell) * max(s, 0.5)
    vig = _pick(o.vignette, st.vignette) * k
    crease_mode = _pick(o.crease, st.crease)
    crease_strength = _pick(o.crease_strength, st.crease_strength) * k

    # --- ink preparation
    ink = A.ink_bleed(ink, bleed, seed)
    if ht > 0:
        # newsprint: photographs are screened, type stays mostly solid but gains dot edges
        screened = A.halftone(ink, cell=max(cell, 2.0), angle=45.0)
        solid_text = smoothstep(0.55, 0.9, ink) * smoothstep(0.3, 0.8, blur(ink, 0.8))
        mixed = screened * (1 - 0.55 * solid_text) + ink * 0.55 * solid_text
        ink_p = ink * (1 - ht) + mixed * ht
    elif st.mode == "engraving":
        hatched = A.engraving(ink, spacing=max(4.6 * s, 3.0), seed=seed)
        # lettering and ruled lines were cut with a single burin stroke: keep them solid,
        # and reserve swelling hatching for tonal passages such as plates and shading.
        # Crisp source edges (letterforms, rules, chart lines) stay as continuous burin
        # strokes; only broad tonal passages such as photographic plates are hatched.
        crisp = smoothstep(0.10, 0.32, blur(gradient_mag(ink), 1.1 * max(s, 0.5)))
        crisp = np.clip(blur(crisp, 0.8 * max(s, 0.5)) * 1.4, 0, 1)
        stroke = np.clip(ink * 1.08, 0, 1)
        ink_p = hatched * (1 - crisp) + stroke * crisp
    else:
        ink_p = ink
    ink_p = np.clip(ink_p, 0, 1)

    # --- paper base
    base = hex_rgb(st.paper)
    tone = fbm(h, w, rng_for(seed, 3), cell=120 * s, octaves=4)
    if st.mode == "negative":
        paper = base[None, None, :] * (0.85 + 0.3 * tone[..., None])
    elif st.mode == "blueprint":
        wash = fbm(h, w, rng_for(seed, 4), cell=200 * s, octaves=3)
        paper = base[None, None, :] * (0.82 + 0.32 * wash[..., None])
        paper = paper + (wash[..., None] - 0.5) * np.array([0.02, 0.04, 0.06], F32)
    else:
        warm = np.array([1.0, 0.965, 0.86], F32) if st.slug != "declassified-memo" else np.array([1, 0.995, 0.97], F32)
        paper = base[None, None, :] * (0.94 + 0.08 * tone[..., None]) * warm
    if st.laid:
        paper *= (1 + 0.025 * A.laid_lines(h, w, spacing=max(4.5 * s, 2)))[..., None]
    if st.slug == "parchment-vellum":
        skin = fbm(h, w, rng_for(seed, 6), cell=45 * s, octaves=5)
        veins = np.abs(fbm(h, w, rng_for(seed, 7), cell=70 * s, octaves=4) - 0.5) * 2
        paper *= (0.93 + 0.1 * skin)[..., None]
        paper *= (1 - 0.10 * smoothstep(0.0, 0.25, 0.25 - veins) * 0)[..., None]
        paper = paper * (1 - 0.08 * (1 - veins)[..., None] ** 3)
    fib = A.fiber_field(h, w, seed, scale=max(s, 0.6))
    paper = paper * (1 + fib * grain)[..., None]

    # --- stock-specific ink colouring & composition
    if st.mode == "negative":
        bg_l = luminance(paper)
        light = np.clip(ink_p * 1.05, 0, 1)
        fg = hex_rgb(st.ink)
        out = paper * (1 - light[..., None]) + fg[None, None, :] * light[..., None]
        bloom = blur(light, 6 * s)
        out += bloom[..., None] * np.array([0.10, 0.16, 0.26], F32)
        # scan noise & dust
        dust = A.dust_specks(h, w, seed + frame * 0, count=int(520 * k) + 1)
        scr = A.scratches(h, w, seed, count=int(7 * k))
        out += (dust * 0.55 + scr * 0.35)[..., None] * k
        darkdust = A.dust_specks(h, w, seed + 9, count=int(200 * k) + 1)
        out -= darkdust[..., None] * 0.25 * k
        frame_m = A.film_border_mask(h, w, inset=0.03)
        border_col = np.array([0.02, 0.025, 0.04], F32)
        edge_glow = np.clip(blur(frame_m, 5 * s) - frame_m, 0, 1)
        out = out * frame_m[..., None] + border_col * (1 - frame_m[..., None])
        out += edge_glow[..., None] * np.array([0.08, 0.12, 0.2], F32)
        _ = bg_l
    elif st.mode == "blueprint":
        line = np.clip(ink_p * 1.1, 0, 1)
        fg = hex_rgb(st.ink)
        # faint drafting grid
        grid = np.zeros((h, w), F32)
        step = max(int(round(30 * s)), 6)
        grid[::step, :] = 1
        grid[:, ::step] = 1
        major = np.zeros((h, w), F32)
        major[:: step * 5, :] = 1
        major[:, :: step * 5] = 1
        out = paper.copy()
        out = out * (1 - 0.10 * grid[..., None]) + fg * 0.10 * grid[..., None]
        out = out * (1 - 0.08 * major[..., None]) + fg * 0.08 * major[..., None]
        # slight blue halo around white lines (imperfect wash-out)
        halo = blur(line, 2.0 * s)
        out = out * (1 - 0.25 * halo[..., None]) + np.array([0.35, 0.55, 0.8], F32) * 0.25 * halo[..., None]
        out = out * (1 - line[..., None]) + fg * line[..., None]
        exposure = fbm(h, w, rng_for(seed, 8), cell=160 * s, octaves=3)
        out *= (0.92 + 0.14 * exposure)[..., None]
    else:
        ink_col = hex_rgb(st.ink)
        if st.slug == "broadsheet-1920":
            # uneven inking: roller banding
            band = fbm(h, w, rng_for(seed, 12), cell=80 * s, octaves=3)
            ink_p = ink_p * (0.86 + 0.14 * band)
        out = _tint(paper, ink_p, ink_col)

    # --- ageing overlays
    if foxing > 0 and st.mode not in ("negative",):
        fx = A.foxing_spots(h, w, seed, density=1.0)
        rust = np.array([0.55, 0.33, 0.14], F32) if st.mode != "blueprint" else np.array([0.45, 0.5, 0.42], F32)
        a = np.clip(fx * foxing * 0.85, 0, 1) * (1 - 0.6 * ink_p if st.mode != "blueprint" else 1)
        out = out * (1 - a[..., None]) + (out * 0.35 + rust * 0.65) * a[..., None]
    if st.stains > 0 and k > 0:
        ws = A.water_stains(h, w, seed, count=3)
        tea = np.array([0.62, 0.47, 0.26], F32)
        a = np.clip(ws * st.stains * k * 0.35, 0, 1)
        out = out * (1 - a[..., None]) + (out * 0.55 + tea * 0.45) * a[..., None]
    if st.slug == "declassified-memo" and k > 0:
        rng = rng_for(seed, 33)
        toner = (rng.random((h, w)) > 0.9975).astype(F32)
        toner = np.maximum(toner, (rng.random((h, w)) > 0.9992).astype(F32) * 0.7)
        out *= (1 - 0.75 * toner * k)[..., None]
        # copier edge streaks
        streak = np.zeros((h, w), F32)
        streak[:, int(w * 0.965) : int(w * 0.972)] = 0.5
        out *= (1 - blur(streak, 1.5) * k)[..., None]
        # faint show-through of verso text
    if st.edge_burn > 0 and k > 0:
        eb = A.edge_burn(h, w, seed, width=0.07)
        burn_col = np.array([0.62, 0.45, 0.22], F32)
        a = eb * st.edge_burn * k * 0.55
        out = out * (1 - a[..., None]) + (out * 0.5 + burn_col * 0.5) * a[..., None]
    if vig > 0:
        v = A.vignette(h, w, vig)
        if st.mode == "negative":
            out *= (1 - 0.55 * v)[..., None]
        elif st.slug == "broadsheet-1920":
            yellow = np.array([0.70, 0.52, 0.24], F32)
            out = out * (1 - 0.6 * v[..., None]) + yellow * 0.6 * v[..., None] * out.mean(-1, keepdims=True) * 1.2
        else:
            out *= (1 - 0.45 * v)[..., None]

    # --- creases
    if crease_mode != "none" and crease_strength > 0:
        _, shade = A.crease_field(h, w, seed, crease_mode, crease_strength)
        if st.mode == "blueprint":
            out += shade[..., None] * np.array([0.10, 0.13, 0.16], F32)
        elif st.mode == "negative":
            out += shade[..., None] * 0.08
        else:
            out *= (1 + 0.22 * shade)[..., None]

    # --- memo furniture
    if st.holes:
        hole, rim = A.hole_punches(h, w, 2)
        out *= (1 - 0.35 * rim)[..., None]
        # the punch reveals the dark backing board, with a pale torn-fibre lip on one side
        lip = np.clip(shift(hole, -int(2 * s) - 1, -int(2 * s) - 1) - hole, 0, 1)
        out = out * (1 - hole[..., None]) + np.array([0.13, 0.115, 0.10], F32) * hole[..., None]
        out = out * (1 - 0.55 * lip[..., None]) + np.clip(out * 1.1 + 0.08, 0, 1) * 0.55 * lip[..., None]
    if st.staple:
        sp = A.staple_mark(h, w)
        metal = np.array([0.50, 0.49, 0.47], F32)
        glint = np.clip(sp - shift(sp, 1, 1), 0, 1)
        out = out * (1 - sp[..., None] * 0.95) + metal * sp[..., None] * 0.95
        out = out * (1 - 0.6 * glint[..., None]) + np.array([0.86, 0.85, 0.82], F32) * 0.6 * glint[..., None]
        out *= (1 - 0.25 * blur(sp, 3 * s))[..., None]

    reds = _pick(o.redactions, st.redactions)
    if reds:
        rb = A.redaction_bars(h, w, list(reds), seed)
        out = out * (1 - rb[..., None] * 0.96) + np.array([0.05, 0.05, 0.05], F32) * rb[..., None] * 0.96

    # --- plate mark
    if st.plate_mark:
        pm = A.plate_mark(h, w)
        out *= (1 + 0.75 * pm)[..., None]
        bev = np.clip(pm, 0, 1)
        out = out * (1 - 0.18 * bev[..., None]) + np.clip(out * 1.15 + 0.06, 0, 1) * 0.18 * bev[..., None]
        m = int(round(0.045 * min(h, w)))
        inner = np.zeros((h, w), F32)
        inner[m:, m:] = 1
        # plate tone: faint ink film inside the plate area
        tone_in = np.zeros((h, w), F32)
        tone_in[m : h - m, m : w - m] = 1
        out *= (1 - 0.035 * blur(tone_in, 2) * k)[..., None]
        _ = inner

    # --- stamp
    stamp_text = o.stamp if o.stamp is not None else st.stamp
    if stamp_text and stamp_text.lower() not in ("none", "off", ""):
        sm = A.render_stamp(
            h, w, stamp_text, seed, angle=o.stamp_angle, pos=o.stamp_pos, scale=o.stamp_scale
        )
        if o.stamp_color:
            scol = hex_rgb(o.stamp_color)
        elif st.mode in ("negative", "blueprint"):
            scol = np.array([0.95, 0.55, 0.45], F32)
        else:
            scol = np.array([0.66, 0.13, 0.12], F32) if st.slug != "declassified-memo" else np.array([0.30, 0.25, 0.55], F32)
        a = sm * 0.82
        if st.mode in ("negative", "blueprint"):
            out = out * (1 - a[..., None]) + scol * a[..., None]
        else:
            out = out * (1 - a[..., None]) + (out * scol * 1.1) * a[..., None]

    # --- deckle edge
    alpha = None
    if st.deckle:
        alpha, band = A.deckle_mask(h, w, seed)
        out *= (1 - band * 0.55)[..., None]
        rim = np.clip(alpha * (1 - blur(alpha, 3 * s)) * 2.0, 0, 1)
        out = out * (1 - 0.0 * rim[..., None]) + np.clip(out * 1.08 + 0.04, 0, 1) * 0 * rim[..., None] + out * 0
        out = np.where(rim[..., None] > 0, out, out)  # keep
        lighter = np.clip(out * 1.12 + 0.05, 0, 1)
        out = out * (1 - rim[..., None] * 0.6) + lighter * rim[..., None] * 0.6
        if not o.transparent_outside:
            bg = np.array([0.0, 0.0, 0.0], F32)
            out = out * alpha[..., None] + bg * (1 - alpha[..., None])

    out = np.clip(out, 0, 1)
    res = Image.fromarray(to_u8(out), "RGB")
    if alpha is not None and o.transparent_outside:
        res = res.convert("RGBA")
        res.putalpha(Image.fromarray(to_u8(alpha), "L"))
    return with_sources(res, img)


def jitter_frame(img: Image.Image, frame: int, seed: int = 1926, amount: float = 1.0) -> Image.Image:
    """Subtle archival gate-weave / paper-weave jitter and exposure flicker for video frames."""
    rng = rng_for(seed + 1000, frame)
    dx = int(round(rng.normal(0, 0.9) * amount))
    dy = int(round(rng.normal(0, 0.9) * amount))
    arr = np.asarray(img.convert("RGB"), F32) / 255.0
    if dx or dy:
        for c in range(3):
            arr[..., c] = shift(arr[..., c], dx, dy, fill=float(arr[..., c].mean()))
    flick = 1.0 + rng.normal(0, 0.012) * amount
    arr = arr * flick
    # per-frame grain shimmer
    g = rng_for(seed + 2000, frame).standard_normal(arr.shape[:2]).astype(F32) * 0.012 * amount
    arr = arr + g[..., None]
    return with_sources(Image.fromarray(to_u8(np.clip(arr, 0, 1)), "RGB"), img)


_ = (ImageDraw, ImageFilter)
