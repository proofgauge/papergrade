"""Keep original media and prior exports safe across CLI and Python calls."""

import shutil

import pytest
from PIL import Image

from papergrade import cli, grade
from papergrade.engine import jitter_frame
from papergrade.media import VideoWriter, load_image, read_frames, save_image
from papergrade.sheets import demo_gif, proof_sheet


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "原稿 1.png"
    Image.new("RGB", (128, 72), "#6180bc").save(path)
    return path


@pytest.mark.parametrize("command", ["apply", "sheet"])
@pytest.mark.parametrize("alias", ["same", "relative", "hardlink", "symlink-parent"])
def test_cli_rejects_same_file_before_loading(source, command, alias, capsys, monkeypatch):
    monkeypatch.chdir(source.parent)
    original = source.read_bytes()
    target = source
    if alias == "relative":
        (source.parent / "sub").mkdir()
        target = source.parent / "sub" / ".." / source.name
    if alias == "hardlink":
        target = source.with_name("alias.jpg")
        target.hardlink_to(source)
    if alias == "symlink-parent":
        parent = source.parent / "shortcut"
        try:
            parent.symlink_to(source.parent, target_is_directory=True)
        except OSError:
            pytest.skip("Directory symlinks unavailable")
        target = parent / source.name
    monkeypatch.setattr(cli, "load_image", lambda *_: pytest.fail("Should reject before loading"))
    assert cli.main([command, source.name, "-o", str(target)]) == 2
    assert "different from the input" in capsys.readouterr().err
    assert target.samefile(source) and source.read_bytes() == original


def test_default_proof_sheet_name_is_protected(source, monkeypatch):
    monkeypatch.chdir(source.parent)
    original = source.read_bytes()
    target = source.rename("proof-sheet.png")
    assert cli.main(["sheet", target.name]) == 2
    assert target.read_bytes() == original


def test_unrelated_still_can_be_updated(source):
    target = source.with_name("approved.jpg")
    target.write_bytes(b"previous")
    original = source.read_bytes()
    assert cli.main(["apply", str(source), "-o", str(target)]) == 0
    with Image.open(target) as image:
        assert (image.format, image.size) == ("JPEG", (128, 72))
        image.verify()
    assert source.read_bytes() == original


def test_grade_protects_relative_pillow_source_across_directory_changes(source, monkeypatch):
    original = source.read_bytes()
    monkeypatch.chdir(source.parent)
    with Image.open(source.name) as image:
        result = jitter_frame(grade(image), 1)
    monkeypatch.chdir(source.parent.parent)
    with pytest.raises(ValueError, match="different from the input"):
        save_image(result, source)
    target = source.with_name("safe.png")
    save_image(result, target)
    with Image.open(target) as image:
        assert "_papergrade_sources" not in image.info
    assert source.read_bytes() == original


def test_sheet_and_external_edits_keep_inputs_safe(source):
    original = source.read_bytes()
    sheet = proof_sheet(load_image(source), panel_w=120)
    with pytest.raises(ValueError, match="different from the input"):
        save_image(sheet, source)
    with pytest.raises(ValueError, match="different from the input"):
        save_image(sheet.copy(), source, inputs=(source.with_name("another.png"), source))
    alias = source.with_name("demo.gif")
    alias.hardlink_to(source)
    with pytest.raises(ValueError, match="different from the input"):
        demo_gif(alias, load_image(source))
    assert alias.samefile(source)
    assert source.read_bytes() == original


def test_recheck_before_replacing_a_file_created_during_save(source, monkeypatch):
    original = source.read_bytes()
    target = source.with_name("output.png")

    def save(self, path):
        path.write_bytes(b"new")
        target.hardlink_to(source)

    monkeypatch.setattr(Image.Image, "save", save)
    with pytest.raises(ValueError, match="different from the input"):
        save_image(load_image(source), target)
    assert target.samefile(source) and source.read_bytes() == original
    assert set(source.parent.iterdir()) == {source, target}


@pytest.mark.parametrize("suffix", [".png", ".JPG", ".jpeg", ".webp", ".webm", ""])
def test_video_to_still_or_unsupported_container_never_starts_encoding(tmp_path, suffix, monkeypatch, capsys):
    target = tmp_path / ("approved" + suffix)
    target.write_bytes(b"previous")
    monkeypatch.setattr(cli, "read_frames", lambda *_: pytest.fail("Should reject before decoding"))
    assert cli.main(["apply", "clip.mp4", "--max-frames", "1", "-o", str(target)]) == 2
    assert "Video output" in capsys.readouterr().err
    with pytest.raises(ValueError, match="Video output"):
        VideoWriter(target, 128, 72, 10)
    assert target.read_bytes() == b"previous"


@pytest.mark.parametrize("suffix", [".mp4", ".gif"])
def test_clip_alias_rejected_before_decode(tmp_path, suffix, monkeypatch):
    source = tmp_path / ("clip" + suffix)
    source.write_bytes(b"source video")
    target = tmp_path / "approved.mp4"
    target.hardlink_to(source)
    monkeypatch.setattr(cli, "read_frames", lambda *_: pytest.fail("Should reject before decoding"))
    assert cli.main(["apply", str(source), "-o", str(target)]) == 2
    with pytest.raises(ValueError, match="different from the input"):
        VideoWriter(target, 128, 72, 10, inputs=source)
    assert target.samefile(source) and source.read_bytes() == b"source video"


@pytest.mark.parametrize("option", [["--max-frames", "0"], ["--fps", "0"], ["--fps", "nan"]])
def test_invalid_timing_cannot_replace_approved_clip(source, option):
    target = source.with_name("approved.gif")
    target.write_bytes(b"previous")
    assert cli.main(["apply", str(source), *option, "-o", str(target)]) == 2
    assert target.read_bytes() == b"previous"


def test_damaged_video_reports_a_cli_error(tmp_path, capsys):
    source = tmp_path / "broken.mp4"
    source.write_bytes(b"broken")
    target = tmp_path / "approved.mp4"
    target.write_bytes(b"previous")
    assert cli.main(["apply", str(source), "-o", str(target)]) == 2
    assert capsys.readouterr().err.startswith("error:")
    assert target.read_bytes() == b"previous"


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="Needs FFmpeg")
def test_video_source_discovered_on_second_frame_aborts_encoder(tmp_path):
    source = tmp_path / "clip.mp4"
    pixel = Image.new("RGB", (128, 72), "#6180bc")
    with VideoWriter(source, *pixel.size, 10) as writer:
        writer.write(pixel)
    original = source.read_bytes()
    _, frames = read_frames(source)
    (decoded,) = frames
    with pytest.raises(ValueError, match="different from the input"), VideoWriter(source, *pixel.size, 10) as writer:
        writer.write(pixel)
        writer.write(jitter_frame(grade(decoded), 0))
    assert writer.proc.poll() is not None
    assert source.read_bytes() == original
    assert list(tmp_path.iterdir()) == [source]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="Needs FFmpeg")
def test_late_video_alias_cannot_replace_a_frame_source(source):
    original = source.read_bytes()
    target = source.with_name("output.mp4")
    frame = load_image(source)
    with pytest.raises(ValueError, match="different from the input"), VideoWriter(target, *frame.size, 10) as writer:
        writer.write(frame)
        target.hardlink_to(source)
    assert writer.proc.poll() is not None
    assert target.samefile(source) and source.read_bytes() == original
    assert set(source.parent.iterdir()) == {source, target}
