"""Image and video I/O: stills via Pillow, clips via FFmpeg pipes."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import numpy as np
from PIL import Image

from papergrade._output import staged_output

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".gif"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}


def is_video(path: str | Path) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXTS


def ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg was not found on PATH; it is required for video/GIF input or output")
    return exe


def load_image(path: str | Path) -> Image.Image:
    with Image.open(path) as im:
        im.load()
        return im.copy()


def save_image(img: Image.Image, path: str | Path, quality: int = 94) -> None:
    final = Path(path)
    with staged_output(final) as p:
        if p.suffix.lower() in (".jpg", ".jpeg"):
            img.convert("RGB").save(p, quality=quality, subsampling=0)
        else:
            img.save(p)


def probe_video(path: str | Path) -> dict:
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height,r_frame_rate,nb_frames:format=duration", "-of", "json", str(path)],
            capture_output=True, text=True, check=True,
        ).stdout
        info = json.loads(out)
        st = info["streams"][0]
        num, den = (st.get("r_frame_rate") or "25/1").split("/")
        fps = float(num) / float(den or 1)
        return {"width": int(st["width"]), "height": int(st["height"]), "fps": fps or 25.0}
    with Image.open(path) as im:
        return {"width": im.width, "height": im.height, "fps": 1000.0 / im.info.get("duration", 100)}


def read_frames(path: str | Path, max_frames: int | None = None) -> tuple[dict, Iterator[Image.Image]]:
    info = probe_video(path)
    w, h = info["width"], info["height"]
    cmd = [ffmpeg_exe(), "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    size = w * h * 3

    def gen() -> Iterator[Image.Image]:
        n = 0
        try:
            assert proc.stdout is not None
            while max_frames is None or n < max_frames:
                buf = proc.stdout.read(size)
                if len(buf) < size:
                    break
                n += 1
                yield Image.fromarray(np.frombuffer(buf, np.uint8).reshape(h, w, 3).copy(), "RGB")
        finally:
            if proc.stdout:
                proc.stdout.close()
            proc.wait()

    return info, gen()


class VideoWriter:
    """Pipe RGB frames into FFmpeg; MP4 (H.264) or palette-optimised GIF."""

    def __init__(self, path: str | Path, width: int, height: int, fps: float, crf: int = 16):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.w, self.h = width - width % 2, height - height % 2
        base = [ffmpeg_exe(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                "-s", f"{self.w}x{self.h}", "-r", f"{fps:.4f}", "-i", "-"]
        if self.path.suffix.lower() == ".gif":
            cmd = base + ["-vf", "split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=sierra2_4a",
                          "-loop", "0", str(self.path)]
        else:
            cmd = base + ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
                          "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(self.path)]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        self.count = 0

    def write(self, img: Image.Image) -> None:
        rgb = img.convert("RGB")
        if rgb.size != (self.w, self.h):
            rgb = rgb.crop((0, 0, self.w, self.h))
        assert self.proc.stdin is not None
        self.proc.stdin.write(np.asarray(rgb, np.uint8).tobytes())
        self.count += 1

    def close(self) -> None:
        if self.proc.stdin:
            self.proc.stdin.close()
        err = self.proc.stderr.read() if self.proc.stderr else b""
        if self.proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed: {err.decode(errors='replace')}")

    def __enter__(self) -> VideoWriter:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
