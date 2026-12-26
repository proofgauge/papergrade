"""Image and video I/O: stills via Pillow, clips via FFmpeg pipes."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

from PIL import Image

from papergrade._output import staged_output
from papergrade._writer import RGBStream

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
    cmd = [ffmpeg_exe(), "-v", "error", "-xerror", "-noautorotate", "-i", str(path),
           "-map", "0:v:0", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    size = w * h * 3

    def gen() -> Iterator[Image.Image]:
        with tempfile.TemporaryFile() as log:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log)
            assert proc.stdout is not None
            n = 0
            try:
                while max_frames is None or n < max_frames:
                    buf = proc.stdout.read(size)
                    if not buf:
                        if proc.wait() != 0:
                            log.seek(max(0, log.tell() - 2048))
                            raise RuntimeError(f"Video decode failed: {log.read().decode(errors='replace')}")
                        break
                    if len(buf) != size:
                        raise RuntimeError(f"Incomplete video frame {n + 1}")
                    n += 1
                    yield Image.frombytes("RGB", (w, h), buf)
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.stdout.close()
                proc.wait()

    return info, gen()


class VideoWriter(RGBStream):
    """Pipe RGB frames into FFmpeg; MP4 (H.264) or palette-optimised GIF."""

    def __init__(self, path: str | Path, width: int, height: int, fps: float, crf: int = 16):
        if width < 2 or height < 2 or not math.isfinite(fps) or fps <= 0:
            raise ValueError("Expected positive fps and a frame of at least 2 by 2 pixels")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.w, self.h = width - width % 2, height - height % 2
        base = [ffmpeg_exe(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                "-s", f"{self.w}x{self.h}", "-r", f"{fps:.4f}", "-i", "-"]
        if self.path.suffix.lower() == ".gif":
            cmd = base + ["-vf", "split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=sierra2_4a",
                          "-loop", "0"]
        else:
            cmd = base + ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
                          "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
        self._start(cmd, self.path)

    def write(self, img: Image.Image) -> None:
        try:
            if img.width < self.w or img.height < self.h:
                raise ValueError(f"Expected a frame of at least {self.w} x {self.h}")
            rgb = img.convert("RGB")
            if rgb.size != (self.w, self.h):
                rgb = rgb.crop((0, 0, self.w, self.h))
            self._send(rgb.tobytes())
        except BaseException as exc:
            self._abort(exc)
            raise
