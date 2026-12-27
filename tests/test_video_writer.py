import subprocess

import pytest
from PIL import Image

from papergrade.media import VideoWriter


def frame(w=64, h=36):
    return Image.new("RGB", (w, h))


def test_abort_reaps_encoder_and_keeps_original(tmp_path):
    out = tmp_path / "delivery.mp4"
    out.write_bytes(b"old")
    with pytest.raises(KeyboardInterrupt), VideoWriter(out, 64, 36, 12) as writer:
        writer.write(frame())
        raise KeyboardInterrupt
    assert writer.proc.poll() is not None
    assert out.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [out]


def test_small_frame_aborts_even_without_context_manager(tmp_path):
    out = tmp_path / "delivery.mp4"
    out.write_bytes(b"old")
    writer = VideoWriter(out, 64, 36, 12)
    writer.write(frame())
    with pytest.raises(ValueError):
        writer.write(frame(63))
    writer.close()
    assert writer.proc.poll() is not None
    assert out.read_bytes() == b"old"


def test_empty_stream_cannot_replace_delivery(tmp_path):
    out = tmp_path / "delivery.mp4"
    with pytest.raises(ValueError, match="No frames"), VideoWriter(out, 64, 36, 12):
        pass
    assert not out.exists()


def test_odd_input_and_idempotent_close(tmp_path):
    out = tmp_path / "delivery.mp4"
    with VideoWriter(out, 65, 37, 12) as writer:
        for _ in range(3):
            writer.write(frame(65, 37))
    writer.close()
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    )
    assert len(raw) == 3 * 64 * 36 * 3
    assert list(tmp_path.iterdir()) == [out]


def test_bad_decode_does_not_publish_partial_output(tmp_path, monkeypatch):
    import sys

    from papergrade import media

    monkeypatch.setattr(media, "probe_video", lambda path: {"width": 64, "height": 36})
    spawn = subprocess.Popen

    def noisy_child(cmd, **kwargs):
        return spawn(
            [sys.executable, "-c", "import sys;sys.stderr.write('x'*200000+'error');sys.exit(1)"],
            **kwargs,
        )

    monkeypatch.setattr(subprocess, "Popen", noisy_child)
    _, frames = media.read_frames("synthetic.mp4")
    with pytest.raises(RuntimeError, match="decode failed"):
        list(frames)
