"""Test suite for papergrade."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from base64 import b64encode

import numpy as np
import pytest
from PIL import Image

from papergrade import STOCKS, GradeOptions, __version__, grade, list_stocks
from papergrade import artifacts as A
from papergrade.cli import main
from papergrade.demo import generate_demo_document, generate_demo_memo
from papergrade.engine import get_stock, jitter_frame
from papergrade.media import is_video, probe_video
from papergrade.sheets import demo_gif, proof_sheet
from papergrade.studio import make_server, render_request, stocks_payload

HAS_FFMPEG = shutil.which("ffmpeg") is not None
SLUGS = [
    "broadsheet-1920",
    "parchment-vellum",
    "microfiche-scan",
    "blueprint-cyanotype",
    "declassified-memo",
    "copperplate-etching",
]


@pytest.fixture(scope="module")
def doc() -> Image.Image:
    return generate_demo_document(360, 480)


@pytest.fixture(scope="module")
def memo() -> Image.Image:
    return generate_demo_memo(360, 480)


def arr(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0


# ---------------------------------------------------------------- stocks & metadata


def test_version():
    assert __version__ == "1.0.0"


def test_six_stocks_registered():
    assert list_stocks() == SLUGS
    assert set(STOCKS) == set(SLUGS)


def test_stock_descriptions_are_clean_unicode():
    assert "45\u00b0" in STOCKS["broadsheet-1920"].description
    assert "\u00c2" not in STOCKS["broadsheet-1920"].description


def test_unknown_stock_raises():
    with pytest.raises((KeyError, ValueError)):
        get_stock("papyrus-3000bc")


# ---------------------------------------------------------------- demo generator


def test_demo_document_shape(doc):
    assert doc.size == (360, 480)
    assert doc.mode == "RGB"
    a = arr(doc)
    assert a.mean() > 0.5  # mostly white paper with dark ink
    assert (a < 0.3).mean() > 0.02  # contains ink


def test_demo_document_nonstandard_aspect():
    im = generate_demo_document(400, 300)
    assert im.size == (400, 300)


def test_demo_memo(memo):
    assert memo.size == (360, 480)
    assert arr(memo).mean() > 0.6


# ---------------------------------------------------------------- grading


@pytest.mark.parametrize("slug", SLUGS)
def test_grade_each_stock_keeps_size_and_mode(doc, slug):
    out = grade(doc, slug)
    assert out.size == doc.size
    assert out.mode == "RGB"
    a = arr(out)
    assert np.isfinite(a).all()
    assert a.std() > 0.05  # not a flat fill


def test_stocks_are_visually_distinct(doc):
    outs = {s: arr(grade(doc, s)) for s in SLUGS}
    for i, a in enumerate(SLUGS):
        for b in SLUGS[i + 1 :]:
            assert np.abs(outs[a] - outs[b]).mean() > 0.03, (a, b)


def test_grade_is_deterministic(doc):
    a = arr(grade(doc, "parchment-vellum"))
    b = arr(grade(doc, "parchment-vellum"))
    assert np.array_equal(a, b)


def test_seed_changes_texture(doc):
    a = arr(grade(doc, "parchment-vellum", GradeOptions(seed=1)))
    b = arr(grade(doc, "parchment-vellum", GradeOptions(seed=2)))
    assert not np.array_equal(a, b)


def test_microfiche_is_inverted_and_blue(doc):
    a = arr(grade(doc, "microfiche-scan"))
    # background (white in source) becomes dark blue; blue channel dominates
    assert a.mean() < 0.45
    assert a[..., 2].mean() > a[..., 0].mean()


def test_blueprint_is_blue_with_light_lines(doc):
    a = arr(grade(doc, "blueprint-cyanotype"))
    assert a[..., 2].mean() > a[..., 0].mean() + 0.1
    lum = a.mean(axis=2)
    assert (lum > 0.6).mean() > 0.01  # white linework present


def test_accepts_stock_object(doc):
    out = grade(doc, STOCKS["copperplate-etching"])
    assert out.size == doc.size


def test_rgba_and_grayscale_inputs(doc):
    assert grade(doc.convert("RGBA"), "broadsheet-1920").size == doc.size
    assert grade(doc.convert("L"), "broadsheet-1920").size == doc.size


def test_intensity_zero_reduces_ageing(doc):
    full = arr(grade(doc, "broadsheet-1920"))
    none = arr(grade(doc, "broadsheet-1920", GradeOptions(intensity=0.0)))
    assert not np.array_equal(full, none)


def test_halftone_override_changes_output(doc):
    a = arr(grade(doc, "parchment-vellum"))
    b = arr(grade(doc, "parchment-vellum", GradeOptions(halftone=1.0, halftone_cell=8)))
    assert np.abs(a - b).mean() > 0.005


@pytest.mark.parametrize("mode", ["none", "bi-fold", "tri-fold", "crumpled"])
def test_crease_modes(doc, mode):
    out = grade(doc, "blueprint-cyanotype", GradeOptions(crease=mode))
    assert out.size == doc.size


def test_crease_modes_differ(doc):
    a = arr(grade(doc, "blueprint-cyanotype", GradeOptions(crease="none")))
    b = arr(grade(doc, "blueprint-cyanotype", GradeOptions(crease="crumpled")))
    assert np.abs(a - b).mean() > 0.002


def test_custom_stamp_and_disable(doc):
    base = arr(grade(doc, "broadsheet-1920"))
    stamped = arr(grade(doc, "broadsheet-1920", GradeOptions(stamp="ARCHIVE")))
    assert np.abs(base - stamped).mean() > 0.001
    memo_default = arr(grade(doc, "declassified-memo"))
    memo_off = arr(grade(doc, "declassified-memo", GradeOptions(stamp="none")))
    assert np.abs(memo_default - memo_off).mean() > 0.001


def test_redactions_toggle(doc):
    with_r = arr(grade(doc, "declassified-memo"))
    without = arr(grade(doc, "declassified-memo", GradeOptions(redactions=())))
    assert np.abs(with_r - without).mean() > 0.0005


def test_transparent_deckle_outputs_alpha(doc):
    out = grade(doc, "parchment-vellum", GradeOptions(transparent_outside=True))
    assert out.mode == "RGBA"
    alpha = np.asarray(out)[..., 3]
    assert alpha.min() == 0 and alpha.max() == 255


def test_jitter_frame_varies_between_frames(doc):
    g = grade(doc, "broadsheet-1920")
    a = arr(jitter_frame(g, 0))
    b = arr(jitter_frame(g, 1))
    assert a.shape == arr(g).shape
    assert not np.array_equal(a, b)
    assert np.abs(a - arr(g)).mean() < 0.2  # gate weave stays subtle


# ---------------------------------------------------------------- artefacts


def test_halftone_range():
    tone = np.tile(np.linspace(0, 1, 128, dtype=np.float32), (128, 1))
    ht = A.halftone(tone, cell=6.0)
    assert ht.shape == tone.shape
    assert ht.min() >= 0 and ht.max() <= 1
    # darker input yields more ink coverage on average
    assert ht[:, :32].mean() < ht[:, -32:].mean()


def test_engraving_range():
    tone = np.tile(np.linspace(0, 1, 128, dtype=np.float32), (128, 1))
    e = A.engraving(tone, spacing=4.0)
    assert e.shape == tone.shape and e.min() >= 0 and e.max() <= 1


def test_foxing_density_scales():
    low = A.foxing_spots(200, 200, 3, density=0.2).sum()
    high = A.foxing_spots(200, 200, 3, density=1.0).sum()
    assert high > low


def test_ink_bleed_softens_edges():
    ink = np.zeros((900, 900), np.float32)
    ink[:, 450:] = 1.0
    bled = A.ink_bleed(ink, 0.8)
    partial = lambda m: int(((m > 0.05) & (m < 0.95)).sum())  # noqa: E731
    assert partial(bled) > partial(ink)
    assert np.array_equal(A.ink_bleed(ink, 0.0), ink)


# ---------------------------------------------------------------- sheets


def test_proof_sheet_layout(doc):
    sheet = proof_sheet(doc, panel_w=140)
    assert sheet.mode == "RGB"
    assert sheet.width > 3 * 140
    assert sheet.height > 2 * 140 * 4 / 3


# ---------------------------------------------------------------- CLI


def test_cli_stocks(capsys):
    assert main(["stocks"]) == 0
    out = capsys.readouterr().out
    for s in SLUGS:
        assert s in out


def test_cli_apply_demo_png(tmp_path):
    out = tmp_path / "o.png"
    assert main(["apply", "-s", "broadsheet-1920", "-o", str(out), "--width", "300"]) == 0
    with Image.open(out) as image:
        assert image.size == (300, 400)


def test_cli_apply_input_image_with_options(tmp_path, doc):
    src = tmp_path / "src.jpg"
    doc.save(src)
    out = tmp_path / "o.jpg"
    rc = main(["apply", str(src), "-s", "declassified-memo", "--stamp", "ARCHIVE", "--crease", "crumpled",
               "--foxing", "0.5", "--redactions", "0.1,0.1,0.4,0.12;0.5,0.5,0.8,0.52", "-o", str(out)])
    assert rc == 0 and out.exists()


def test_cli_apply_transparent_png(tmp_path, doc):
    src = tmp_path / "src.png"
    doc.save(src)
    out = tmp_path / "o.png"
    assert main(["apply", str(src), "-s", "parchment-vellum", "--transparent", "-o", str(out)]) == 0
    with Image.open(out) as image:
        assert image.mode == "RGBA"


def test_cli_unknown_stock_exits(tmp_path):
    with pytest.raises(SystemExit):
        main(["apply", "-s", "bogus", "-o", str(tmp_path / "x.png")])


def test_cli_sheet(tmp_path):
    out = tmp_path / "sheet.png"
    assert main(["sheet", "-o", str(out), "--panel-width", "120"]) == 0
    with Image.open(out) as image:
        assert image.width > 360


needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")


@needs_ffmpeg
def test_cli_still_to_gif(tmp_path, doc):
    src = tmp_path / "src.png"
    doc.save(src)
    out = tmp_path / "o.gif"
    assert main(["apply", str(src), "-s", "microfiche-scan", "-o", str(out), "--max-frames", "6"]) == 0
    with Image.open(out) as im:
        assert getattr(im, "n_frames", 1) == 6


@needs_ffmpeg
def test_cli_video_input(tmp_path):
    src = tmp_path / "in.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=0.6",
         str(src)], check=True)
    assert is_video(src)
    assert probe_video(src)["width"] == 160
    out = tmp_path / "out.mp4"
    assert main(["apply", str(src), "-s", "blueprint-cyanotype", "-o", str(out)]) == 0
    info = probe_video(out)
    assert (info["width"], info["height"]) == (160, 120)


@needs_ffmpeg
def test_demo_gif(tmp_path, doc):
    out = demo_gif(tmp_path / "demo.gif", doc, width=120, hold=2, wipe=2)
    with Image.open(out) as im:
        assert im.n_frames == 6 * 4


# ---------------------------------------------------------------- studio


def test_studio_payload_lists_stocks():
    p = stocks_payload()
    assert [s["slug"] for s in p] == SLUGS


def test_studio_render_request_png():
    png = render_request({"stock": "copperplate-etching"})
    im = Image.open(io.BytesIO(png))
    assert im.format == "PNG" and im.size[0] <= 1000


def test_studio_render_upload_and_options():
    buf = io.BytesIO()
    Image.new("RGB", (200, 150), "white").save(buf, "PNG")
    data = "data:image/png;base64," + b64encode(buf.getvalue()).decode()
    png = render_request({"stock": "declassified-memo", "image": data, "stamp": "ARCHIVE",
                          "crease": "bi-fold", "foxing": 0.3, "stamp_pos": [0.5, 0.5], "full": True})
    assert Image.open(io.BytesIO(png)).size == (200, 150)


def test_studio_render_unknown_stock():
    with pytest.raises(ValueError):
        render_request({"stock": "marble"})


@pytest.fixture()
def server():
    httpd = make_server("127.0.0.1", 0)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_studio_http_endpoints(server):
    html = urllib.request.urlopen(server + "/").read().decode()
    assert "PAPERGRADE" in html and "Download PNG" in html
    stocks = json.loads(urllib.request.urlopen(server + "/api/stocks").read())
    assert len(stocks) == 6
    req = urllib.request.Request(server + "/api/render", data=json.dumps({"stock": "parchment-vellum"}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req) as resp:
        assert resp.headers["Content-Type"] == "image/png"
        with Image.open(io.BytesIO(resp.read())) as image:
            assert image.format == "PNG"


def test_studio_http_errors(server):
    req = urllib.request.Request(server + "/api/render", data=b'{"stock": "nope"}', method="POST")
    with pytest.raises(urllib.error.HTTPError) as ei:
        urllib.request.urlopen(req)
    with ei.value as response:
        assert response.code == 400
    with pytest.raises(urllib.error.HTTPError) as e2:
        urllib.request.urlopen(server + "/missing")
    with e2.value as response:
        assert response.code == 404
