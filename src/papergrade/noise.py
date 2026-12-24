"""Procedural noise, filters and colour helpers (NumPy + Pillow only)."""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageFilter

F32 = np.float32


def rng_for(seed: int, salt: int = 0) -> np.random.Generator:
    """Deterministic generator derived from a user seed and a per-effect salt."""
    return np.random.default_rng([int(seed) & 0xFFFFFFFF, int(salt) & 0xFFFFFFFF])


def blur(a: np.ndarray, radius: float) -> np.ndarray:
    """Gaussian blur of a float array in [0, 1] (or any range, clipped for 8-bit path)."""
    if radius <= 0:
        return a.astype(F32, copy=True)
    lo, hi = float(a.min()), float(a.max())
    span = hi - lo
    if span < 1e-9:
        return a.astype(F32, copy=True)
    u8 = np.clip((a - lo) / span * 255.0, 0, 255).astype(np.uint8)
    img = Image.fromarray(u8, "L").filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(img, dtype=F32) / 255.0 * span + lo


def resize(a: np.ndarray, w: int, h: int) -> np.ndarray:
    img = Image.fromarray(a.astype(F32), "F").resize((w, h), Image.Resampling.BICUBIC)
    return np.asarray(img, dtype=F32)


def value_noise(h: int, w: int, cell: float, rng: np.random.Generator) -> np.ndarray:
    """Smooth value noise with roughly `cell` pixels per lattice step."""
    cell = max(1.0, float(cell))
    gh, gw = int(math.ceil(h / cell)) + 2, int(math.ceil(w / cell)) + 2
    g = rng.random((gh, gw), dtype=F32)
    up = resize(g, int(gw * cell), int(gh * cell))
    return up[:h, :w]


def fbm(
    h: int,
    w: int,
    rng: np.random.Generator,
    cell: float = 64.0,
    octaves: int = 5,
    gain: float = 0.5,
) -> np.ndarray:
    out = np.zeros((h, w), F32)
    amp, tot, c = 1.0, 0.0, cell
    for _ in range(octaves):
        out += amp * value_noise(h, w, c, rng)
        tot += amp
        amp *= gain
        c = max(1.0, c / 2.0)
    out /= tot
    lo, hi = float(out.min()), float(out.max())
    return (out - lo) / (hi - lo + 1e-9)


def stretched_noise(
    h: int, w: int, rng: np.random.Generator, sx: float, sy: float
) -> np.ndarray:
    """Anisotropic noise: lattice steps sx horizontally, sy vertically."""
    gh, gw = int(math.ceil(h / max(sy, 1))) + 2, int(math.ceil(w / max(sx, 1))) + 2
    g = rng.random((gh, gw), dtype=F32)
    up = resize(g, int(gw * max(sx, 1)), int(gh * max(sy, 1)))
    return up[:h, :w]


def smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0 + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def coords(h: int, w: int) -> tuple[np.ndarray, np.ndarray]:
    y, x = np.mgrid[0:h, 0:w]
    return x.astype(F32), y.astype(F32)


def luminance(rgb: np.ndarray) -> np.ndarray:
    return (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]).astype(F32)


def hex_rgb(s: str) -> np.ndarray:
    s = s.lstrip("#")
    return np.array([int(s[i : i + 2], 16) for i in (0, 2, 4)], F32) / 255.0


def shift(a: np.ndarray, dx: int, dy: int, fill: float = 0.0) -> np.ndarray:
    """Translate a 2-D array by integer pixels without wrap-around."""
    out = np.full_like(a, fill)
    h, w = a.shape
    sx0, sx1 = max(0, -dx), min(w, w - dx)
    sy0, sy1 = max(0, -dy), min(h, h - dy)
    if sx1 <= sx0 or sy1 <= sy0:
        return out
    out[sy0 + dy : sy1 + dy, sx0 + dx : sx1 + dx] = a[sy0:sy1, sx0:sx1]
    return out


def to_u8(rgb: np.ndarray) -> np.ndarray:
    return np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)
