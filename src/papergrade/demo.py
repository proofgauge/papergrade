"""Built-in synthetic archival source: a 1920s expedition gazette with a survey chart."""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

from papergrade.artifacts import load_font

G = "/usr/share/fonts/truetype/sand-box/google/"
MASTHEAD = (G + "UnifrakturMaguntia/UnifrakturMaguntia-Regular.ttf", G + "Old Standard TT/OldStandardTT-Bold.ttf")
DISPLAY = (G + "Playfair Display SC/PlayfairDisplaySC-Black.ttf", G + "Old Standard TT/OldStandardTT-Bold.ttf")
HEAD = (G + "Old Standard TT/OldStandardTT-Bold.ttf", G + "Libre Baskerville/LibreBaskerville-VariableFont_wght.ttf")
BODY = (G + "Old Standard TT/OldStandardTT-Regular.ttf", G + "Libre Baskerville/LibreBaskerville-VariableFont_wght.ttf")
ITAL = (G + "Old Standard TT/OldStandardTT-Italic.ttf", G + "EB Garamond/EBGaramond-Italic-VariableFont_wght.ttf")
CINZEL = (G + "Cinzel/Cinzel-VariableFont_wght.ttf", G + "Old Standard TT/OldStandardTT-Bold.ttf")

INK = (18, 18, 18)


def _font(cands, size):
    f = load_font(tuple(cands), size)
    return f


def _wrap(draw, text, font, width):
    words, lines, cur = text.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if draw.textlength(t, font=font) <= width:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def _justify(draw, line, font, x, y, width, last=False):
    words = line.split()
    if last or len(words) < 2:
        draw.text((x, y), line, font=font, fill=INK)
        return
    total = sum(draw.textlength(wd, font=font) for wd in words)
    gap = (width - total) / (len(words) - 1)
    cx = x
    for wd in words:
        draw.text((cx, y), wd, font=font, fill=INK)
        cx += draw.textlength(wd, font=font) + gap


COL1 = (
    "PORT HARCOURT, March 14. After one hundred and twelve days beyond the last telegraph "
    "station, the Northern Survey Expedition returned to the coast on Thursday with the "
    "first complete chart of the upper Kestrel River and its tributaries. Captain E. "
    "Harrowby, who led the party of nine, reported that the survey was carried through "
    "despite the loss of two canoes in the rapids below Fort Selwyn and a fortnight of "
    "continuous rain in the high valleys. The chart, drawn by Mr. Aldous Penrose of the "
    "Royal Geographical Society, fixes the position of fourteen hitherto unmapped lakes "
    "and corrects the course of the river as shown on the Admiralty sheets of 1898."
)
COL2 = (
    "Interviewed on the quay, Captain Harrowby declined to speak of the hardships of the "
    "march, but confirmed that the expedition had met with a party of trappers who had "
    "wintered near the glacier and who supplied the surveyors with guides. Specimens of "
    "rock, pressed plants and a series of photographic plates have been deposited with "
    "the Society, and a full account will be read before the fellows in May. Asked "
    "whether a second expedition was planned, the Captain replied that the northern "
    "watershed remained to be traced, and that the matter rested with the Council."
)
COL3 = (
    "The plates brought back by the party were developed in the field under conditions of "
    "considerable difficulty, the river water being found too cold for the emulsions in "
    "use. Mr. Penrose states that the triangulation was checked by observations of the "
    "pole star on thirty-one separate nights, and that the resulting positions are "
    "believed to be accurate to within a quarter of a mile. The Society has announced "
    "that copies of the chart will be issued to subscribers with the June number of the "
    "Journal, together with a memoir on the geology of the Kestrel basin."
)


def _terrain(d: ImageDraw.ImageDraw, box, s: float):
    """Draw a shaded-relief mountain range with engraved hatch strokes."""
    x0, y0, x1, y1 = box
    peaks = [
        (0.10, 0.55, 0.16), (0.25, 0.38, 0.20), (0.40, 0.50, 0.15), (0.55, 0.30, 0.24),
        (0.70, 0.46, 0.18), (0.86, 0.36, 0.20), (0.97, 0.55, 0.12),
    ]
    W, H = x1 - x0, y1 - y0
    base = y0 + H * 0.92
    for px, py, pw in peaks:
        cx = x0 + px * W
        top = y0 + py * H
        half = pw * W
        left = [(cx - half, base), (cx - half * 0.55, top + H * 0.18), (cx, top)]
        right = [(cx, top), (cx + half * 0.5, top + H * 0.22), (cx + half, base)]
        d.line(left, fill=INK, width=max(1, int(2 * s)), joint="curve")
        d.line(right, fill=INK, width=max(1, int(2 * s)), joint="curve")
        # shadowed right face: parallel hatch strokes following the slope
        n = int(half / (4.5 * s))
        for i in range(1, n):
            t = i / n
            sx = cx + half * t
            sy = top + (base - top) * (t**0.85)
            d.line([(sx, sy), (sx + half * 0.10 * (1 - t) + 2 * s, sy + (base - sy) * 0.55)], fill=(60, 60, 60), width=1)
        # ridgeline
        d.line([(cx, top), (cx + half * 0.08, base - H * 0.05)], fill=(70, 70, 70), width=1)
    # foothill contour lines
    for k in range(3):
        pts = []
        for i in range(61):
            t = i / 60
            yy = base + H * (0.03 + k * 0.025) + math.sin(t * 17 + k) * 3 * s
            pts.append((x0 + t * W, yy))
        d.line(pts, fill=(80, 80, 80), width=1)


def _chart(img: Image.Image, box, s: float):
    bx0, by0, bx1, by1 = [int(round(v)) for v in box]
    sub = Image.new("RGB", (bx1 - bx0, by1 - by0), (255, 255, 255))
    _chart_draw(sub, (0, 0, bx1 - bx0, by1 - by0), s)
    img.paste(sub, (bx0, by0))


def _chart_draw(img: Image.Image, box, s: float):
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    W, H = x1 - x0, y1 - y0
    d.rectangle(box, outline=INK, width=max(2, int(3 * s)))
    d.rectangle([x0 + 6 * s, y0 + 6 * s, x1 - 6 * s, y1 - 6 * s], outline=INK, width=1)
    # graticule
    for i in range(1, 8):
        gx = x0 + W * i / 8
        d.line([(gx, y0 + 6 * s), (gx, y1 - 6 * s)], fill=(150, 150, 150), width=1)
    for j in range(1, 5):
        gy = y0 + H * j / 5
        d.line([(x0 + 6 * s, gy), (x1 - 6 * s, gy)], fill=(150, 150, 150), width=1)
    small = _font(BODY, int(13 * s))
    for i in range(1, 8):
        d.text((x0 + W * i / 8 + 3 * s, y0 + 8 * s), f"{132 + i}°", font=small, fill=(70, 70, 70))
    # title cartouche
    f = _font(CINZEL, int(24 * s))
    d.text((x0 + 22 * s, y0 + 22 * s), "SURVEY OF THE KESTREL RIVER", font=f, fill=INK)
    fi = _font(ITAL, int(15 * s))
    d.text((x0 + 24 * s, y0 + 52 * s), "From observations made by the Northern Expedition, 1926", font=fi, fill=(40, 40, 40))
    _terrain(d, (x0 + 10 * s, y0 + H * 0.24, x1 - 10 * s, y0 + H * 0.66), s)
    # coastline / river
    river = []
    for i in range(81):
        t = i / 80
        rx = x0 + W * (0.04 + 0.92 * t)
        ry = y0 + H * (0.70 + 0.08 * math.sin(t * 9.0) + 0.05 * t)
        river.append((rx, ry))
    d.line(river, fill=INK, width=max(2, int(3.2 * s)))
    d.line([(px, py + 5 * s) for px, py in river], fill=(90, 90, 90), width=1)
    for k, t in enumerate((0.25, 0.52, 0.78)):
        bx = x0 + W * (0.04 + 0.92 * t)
        by = y0 + H * (0.70 + 0.08 * math.sin(t * 9.0) + 0.05 * t)
        trib = [(bx + math.sin(j / 8 * 3 + k) * 12 * s, by - j * H * 0.018) for j in range(9)]
        d.line(trib, fill=INK, width=max(1, int(1.8 * s)))
    # lakes
    for lx, ly, lw_, lh_ in ((0.18, 0.86, 0.07, 0.035), (0.62, 0.90, 0.09, 0.03)):
        cx, cy = x0 + lx * W, y0 + ly * H
        d.ellipse([cx - lw_ * W, cy - lh_ * H, cx + lw_ * W, cy + lh_ * H], outline=INK, width=max(1, int(2 * s)))
        for k in range(3):
            d.arc([cx - lw_ * W + 4 * s, cy - lh_ * H + (k + 1) * (2 * lh_ * H) / 4, cx + lw_ * W - 4 * s, cy + lh_ * H], 20, 160, fill=(110, 110, 110))
    lab = _font(ITAL, int(16 * s))
    d.text((x0 + W * 0.33, y0 + H * 0.64), "Kestrel River", font=lab, fill=(30, 30, 30))
    d.text((x0 + W * 0.08, y0 + H * 0.905), "Lake Penrose", font=lab, fill=(30, 30, 30))
    # compass rose
    cx, cy, r = x1 - W * 0.12, y0 + H * 0.2, 30 * s
    for k in range(8):
        a = k * math.pi / 4
        rr = r if k % 2 == 0 else r * 0.55
        d.polygon(
            [
                (cx, cy),
                (cx + math.cos(a - 0.18) * rr * 0.35, cy + math.sin(a - 0.18) * rr * 0.35),
                (cx + math.cos(a) * rr, cy + math.sin(a) * rr),
                (cx + math.cos(a + 0.18) * rr * 0.35, cy + math.sin(a + 0.18) * rr * 0.35),
            ],
            outline=INK,
            fill=INK if k % 4 == 0 else None,
        )
    d.text((cx - 5 * s, cy - r - 20 * s), "N", font=_font(HEAD, int(16 * s)), fill=INK)
    # scale bar
    sx0, sy0 = x0 + W * 0.36, y1 - H * 0.07
    for k in range(4):
        xa = sx0 + k * 40 * s
        d.rectangle([xa, sy0, xa + 40 * s, sy0 + 7 * s], outline=INK, fill=INK if k % 2 == 0 else None)
    d.text((sx0, sy0 + 9 * s), "0        20       40 Miles", font=small, fill=(40, 40, 40))


def _plate(img: Image.Image, box, s: float):
    """A tonal photographic plate: expedition camp beneath a mountain, with sky gradient."""
    x0, y0, x1, y1 = [int(v) for v in box]
    W, H = x1 - x0, y1 - y0
    plate = Image.new("L", (W, H), 255)
    px = plate.load()
    for yy in range(H):
        for xx in range(0, W, 1):
            t = yy / H
            v = 225 - 70 * (1 - t) ** 1.5 + 12 * math.sin(xx / W * 9.0 + yy / H * 3)
            px[xx, yy] = int(max(0, min(255, v)))
    d = ImageDraw.Draw(plate)
    base = H * 0.72
    peaks = [(0.15, 0.30, 0.28), (0.45, 0.18, 0.36), (0.78, 0.34, 0.30)]
    for cx_, top_, pw in peaks:
        cx, top, half = cx_ * W, top_ * H, pw * W
        d.polygon([(cx - half, base), (cx, top), (cx + half, base)], fill=120)
        d.polygon([(cx, top), (cx + half, base), (cx + half * 0.15, base)], fill=70)
        d.polygon([(cx, top), (cx - half * 0.25, top + H * 0.14), (cx + half * 0.05, top + H * 0.1), (cx + half * 0.3, top + H * 0.16)], fill=235)
    d.rectangle([0, base, W, H], fill=95)
    d.polygon([(0, base), (W * 0.3, base - H * 0.05), (W * 0.7, base + H * 0.02), (W, base - H * 0.03), (W, H), (0, H)], fill=80)
    # tents
    for tx, tw in ((0.30, 0.13), (0.52, 0.10)):
        cx = tx * W
        d.polygon([(cx - tw * W, H * 0.92), (cx, H * 0.74), (cx + tw * W, H * 0.92)], fill=40)
        d.polygon([(cx, H * 0.74), (cx + tw * W, H * 0.92), (cx + tw * W * 0.2, H * 0.92)], fill=20)
    d.line([(W * 0.70, H * 0.92), (W * 0.70, H * 0.76)], fill=15, width=max(1, int(2 * s)))
    d.polygon([(W * 0.70, H * 0.76), (W * 0.76, H * 0.79), (W * 0.70, H * 0.82)], fill=25)
    img.paste(Image.merge("RGB", (plate, plate, plate)), (x0, y0))
    ImageDraw.Draw(img).rectangle([x0, y0, x1, y1], outline=INK, width=max(1, int(2 * s)))


def generate_demo_document(width: int = 900, height: int = 1200) -> Image.Image:
    """Render the built-in archival gazette page (dark ink on white) as RGB."""
    if height != int(round(width * 4 / 3)):
        cw = width
        base = _gazette(cw, int(round(cw * 4 / 3)))
        canvas = Image.new("RGB", (width, height), (255, 255, 255))
        fit = base.copy()
        fit.thumbnail((width, height), Image.Resampling.LANCZOS)
        canvas.paste(fit, ((width - fit.width) // 2, (height - fit.height) // 2))
        return canvas
    return _gazette(width, height)


def _gazette(width: int, height: int) -> Image.Image:
    s = width / 900.0
    img = Image.new("RGB", (width, height), (255, 255, 255))
    d = ImageDraw.Draw(img)
    m = 48 * s
    W = width
    # masthead
    y = 30 * s
    ears = _font(BODY, int(13 * s))
    d.text((m, y + 30 * s), "VOL. XLVII. No. 14,206", font=ears, fill=INK)
    rt = "PRICE TWOPENCE"
    d.text((W - m - d.textlength(rt, font=ears), y + 30 * s), rt, font=ears, fill=INK)
    mf = _font(MASTHEAD, int(92 * s))
    title = "The Northern Gazette"
    d.text(((W - d.textlength(title, font=mf)) / 2, y - 6 * s), title, font=mf, fill=INK)
    y += 118 * s
    d.line([(m, y), (W - m, y)], fill=INK, width=max(1, int(3 * s)))
    d.line([(m, y + 5 * s), (W - m, y + 5 * s)], fill=INK, width=1)
    info = _font(HEAD, int(14 * s))
    left, mid, right = "LONDON, MONDAY, MARCH 15, 1926", "LATE EDITION", "ESTABLISHED 1879"
    d.text((m, y + 10 * s), left, font=info, fill=INK)
    d.text(((W - d.textlength(mid, font=info)) / 2, y + 10 * s), mid, font=info, fill=INK)
    d.text((W - m - d.textlength(right, font=info), y + 10 * s), right, font=info, fill=INK)
    y += 34 * s
    d.line([(m, y), (W - m, y)], fill=INK, width=1)
    # headline
    y += 14 * s
    hf = _font(DISPLAY, int(50 * s))
    hl = "EXPEDITION RETURNS"
    d.text(((W - d.textlength(hl, font=hf)) / 2, y), hl, font=hf, fill=INK)
    y += 62 * s
    sf = _font(HEAD, int(25 * s))
    sub = "WITH CHART OF THE UNKNOWN KESTREL BASIN"
    d.text(((W - d.textlength(sub, font=sf)) / 2, y), sub, font=sf, fill=INK)
    y += 36 * s
    itf = _font(ITAL, int(18 * s))
    deck = "Nine Surveyors Reach the Coast After One Hundred and Twelve Days"
    d.text(((W - d.textlength(deck, font=itf)) / 2, y), deck, font=itf, fill=INK)
    y += 34 * s
    d.line([(m, y), (W - m, y)], fill=INK, width=max(1, int(2 * s)))
    # columns
    y += 14 * s
    ncol = 3
    gap = 18 * s
    cw = (W - 2 * m - gap * (ncol - 1)) / ncol
    bf = _font(BODY, int(15.5 * s))
    lh = 20 * s
    col_bottom = y
    wrapped = []
    for ci, text in enumerate((COL1, COL2, COL3)):
        cx = m + ci * (cw + gap)
        lines = _wrap(d, text, bf, cw)
        wrapped.append(lines)
        rows = len(lines) + (1 if ci == 0 else 0)
        col_bottom = max(col_bottom, y + rows * lh)
    chart_top = height - 40 * s - 280 * s
    plate_top = col_bottom + 16 * s
    plate_bottom = chart_top - 22 * s
    cap_h = 40 * s
    ph = plate_bottom - cap_h - plate_top
    pw = min((W - 2 * m) * 0.40, ph / 0.72)
    # if the plate would be too small, shorten the columns
    min_ph = 170 * s
    if ph < min_ph:
        plate_top -= min_ph - ph
        ph = min_ph
        pw = min((W - 2 * m) * 0.40, ph / 0.72)
    max_rows_bottom = plate_top - 16 * s
    for ci, lines in enumerate(wrapped):
        cx = m + ci * (cw + gap)
        cy = y
        if ci == 0:
            d.text((cx, cy), "FROM OUR SPECIAL CORRESPONDENT.", font=_font(HEAD, int(12.5 * s)), fill=INK)
            cy += lh
        for li, line in enumerate(lines):
            if cy + lh > max_rows_bottom + 1:
                break
            _justify(d, line, bf, cx, cy, cw, last=(li == len(lines) - 1))
            cy += lh
        if ci < ncol - 1:
            rx = cx + cw + gap / 2
            d.line([(rx, y), (rx, max_rows_bottom - lh * 0.3)], fill=(110, 110, 110), width=1)
    y = plate_top
    _plate(img, (m, y, m + pw, y + ph), s)
    cap = _font(ITAL, int(13.5 * s))
    cy = y + ph + 6 * s
    for line in _wrap(d, "The camp beneath the Kestrel Glacier, from a plate exposed by Mr. Penrose on January 9.", cap, pw):
        d.text((m, cy), line, font=cap, fill=INK)
        cy += 17 * s
    # side note box
    bx0 = m + pw + gap
    d.rectangle([bx0, y, W - m, y + ph], outline=INK, width=1)
    nf = _font(HEAD, int(17 * s))
    d.text((bx0 + 12 * s, y + 8 * s), "NOTICE TO SUBSCRIBERS", font=nf, fill=INK)
    nbody = _font(BODY, int(14 * s))
    note = (
        "Copies of the Kestrel River chart will be issued with the Journal of the Royal "
        "Geographical Society in June. Fellows are requested to apply to the Assistant "
        "Secretary before April 30. A public lecture will be given in the Society's hall."
    )
    ny = y + 34 * s
    for line in _wrap(d, note, nbody, W - m - bx0 - 24 * s):
        d.text((bx0 + 12 * s, ny), line, font=nbody, fill=INK)
        ny += 18 * s
    d.line([(m, chart_top - 14 * s), (W - m, chart_top - 14 * s)], fill=INK, width=1)
    _chart(img, (m, chart_top, W - m, height - 40 * s), s)
    foot = _font(BODY, int(11.5 * s))
    ft = "Printed and Published at the Gazette Office, Fleet Street, London."
    d.text(((W - d.textlength(ft, font=foot)) / 2, height - 30 * s), ft, font=foot, fill=INK)
    return img


def generate_demo_memo(width: int = 900, height: int = 1200) -> Image.Image:
    """A typewriter-era memorandum page (alternative demo source)."""
    s = width / 900.0
    img = Image.new("RGB", (width, height), (255, 255, 255))
    d = ImageDraw.Draw(img)
    mono = (G + "Special Elite/SpecialElite-Regular.ttf", G + "Courier Prime/CourierPrime-Regular.ttf")
    f = _font(mono, int(22 * s))
    fb = _font((G + "Courier Prime/CourierPrime-Bold.ttf",), int(26 * s))
    m = 110 * s
    d.text((m, 70 * s), "NORTHERN SURVEY OFFICE", font=fb, fill=INK)
    y = 130 * s
    for line in (
        "MEMORANDUM",
        "",
        "TO:      Records Division, Archive Room 4",
        "FROM:    Capt. E. Harrowby, Field Survey",
        "DATE:    15 March 1926",
        "SUBJECT: Disposition of Kestrel River plates",
        "",
    ):
        d.text((m, y), line, font=f, fill=INK)
        y += 34 * s
    d.line([(m, y), (width - m, y)], fill=INK, width=2)
    y += 30 * s
    body = (
        "The photographic plates and field notebooks of the Northern Survey "
        "Expedition have been deposited with the Society as instructed. The "
        "triangulation notebooks for stations 12 through 19 are to be held "
        "pending review by the Council. Guides employed at Fort Selwyn are "
        "named in the attached schedule. Please acknowledge receipt of the "
        "canisters by return of messenger."
    )
    for para in (body, "A second copy of the chart has been forwarded to the Admiralty hydrographer for comparison with the 1898 sheets."):
        for line in _wrap(d, para, f, width - 2 * m):
            d.text((m, y), line, font=f, fill=INK)
            y += 34 * s
        y += 24 * s
    y += 40 * s
    d.text((m, y), "E. Harrowby", font=_font((G + "Pinyon Script/PinyonScript-Regular.ttf",), int(54 * s)), fill=(30, 30, 30))
    return img
