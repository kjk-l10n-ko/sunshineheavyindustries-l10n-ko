#!/usr/bin/env python3
"""Extend the game's bitmap font atlas with the Hangul syllables the Korean
translation needs, and emit the patch rows that install it.

Background (see README.md): Sunshine Heavy Industries draws text from a bitmap
font -- a 64x64 glyph sheet inlined into main.*.chunk.js as a base64 data URI,
plus a metrics blob (module 138) holding parallel arrays
chars/advance/offset_x/offset_y/width/height/pack_x/pack_y. `engine/text/layout.ts`
silently SKIPS any character whose code is not in `metrics.chars`, so Korean
renders as nothing until its syllables are added to both the atlas and metrics.

Usage:
    python3 tools/build_font.py <extracted-game-dir>        # writes locales/font_ko.tsv + build/font_preview.png

Inputs:
    assets/fonts/Galmuri7.bdf  (vendored, SIL OFL 1.1 -- see assets/fonts/LICENSE-Galmuri.txt)
    locales/*_ko.tsv     (syllables are collected from the Korean column)
    <extracted>/build/static/js/main.*.chunk.js  (source atlas + metrics)

Output:
    locales/font_ko.tsv   patch rows for apply_patch.py (atlas data URI + metric arrays)
    build/font_preview.png   what the result will look like, at 8x, for eyeballing

The generated metrics follow the game's convention, derived from its ASCII
glyphs: offset_y is the glyph's top row relative to the baseline row, and both
Latin caps and Hangul sit ON the baseline (BDF yoff 0 -> bottom row = baseline-1).
"""
import base64
import csv
import io
import json
import re
import struct
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).parent.parent

# Galmuri7's DWIDTH is 8 (7px ink + 1px right bearing), and the game adds
# another 1px of letter-spacing on top. That reads noticeably looser than the
# Latin glyphs (advance 3-5), so Hangul is packed at 7 to sit tighter.
HANGUL_ADVANCE = 7


def find_bundle(extracted: Path) -> Path:
    js = sorted((extracted / "build/static/js").glob("main.*.chunk.js"))
    if not js:
        raise SystemExit(f"no main.*.chunk.js under {extracted}")
    return js[0]


def needed_syllables() -> list:
    """Every Hangul syllable used by any *_ko.tsv translation table."""
    syl = set()
    for tsv in sorted((ROOT / "locales").glob("*_ko.tsv")):
        with tsv.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                for ch in row.get("korean", ""):
                    if "\uac00" <= ch <= "\ud7a3":
                        syl.add(ch)
    return sorted(syl)


def parse_bdf(path: Path, want: set) -> dict:
    glyphs, cur = {}, None
    for line in path.open(encoding="utf-8"):
        s = line.strip()
        if s.startswith("STARTCHAR"):
            cur = {"bitmap": [], "in_bitmap": False}
        elif s.startswith("ENCODING") and cur is not None:
            cur["enc"] = int(s.split()[1])
        elif s.startswith("DWIDTH") and cur is not None:
            cur["dwidth"] = int(s.split()[1])
        elif s.startswith("BBX") and cur is not None:
            cur["bbx"] = tuple(int(x) for x in s.split()[1:5])
        elif s.startswith("BITMAP"):
            if cur is not None:
                cur["in_bitmap"] = True
        elif s.startswith("ENDCHAR"):
            if cur is not None and cur.get("enc") in want:
                glyphs[cur["enc"]] = cur
            cur = None
        elif cur is not None and cur.get("in_bitmap"):
            cur["bitmap"].append(s)
    return glyphs


def glyph_pixel(row_hex: str, rx: int) -> bool:
    """BDF rows are right-padded: the MSB is the leftmost pixel.

    ('!' is 1px wide and stored as 80 -> the pixel is bit 7, not bit 0.)
    Getting this wrong shifts every glyph left by (row_bits - width) pixels,
    which visibly chops the left edge off narrow glyphs.
    """
    bits = int(row_hex, 16)
    return bool(bits & (1 << (len(row_hex) * 4 - 1 - rx)))


def extract_metrics(bundle: str) -> dict:
    key = bundle.find('"pack_x"')
    brace = bundle.rfind("{", 0, key)
    depth = 0
    for i in range(brace, len(bundle)):
        if bundle[i] == "{":
            depth += 1
        elif bundle[i] == "}":
            depth -= 1
            if depth == 0:
                return json.loads(bundle[brace:i + 1])
    raise SystemExit("could not parse font metrics from bundle")


def extract_atlas(bundle: str, metrics: dict) -> Image.Image:
    """Find the font atlas among the inlined data URIs: the image whose pixels
    line up with every glyph box in the metrics."""
    boxes = [(metrics["pack_x"][i], metrics["pack_y"][i],
              metrics["width"][i], metrics["height"][i])
             for i in range(len(metrics["chars"]))]
    need_w = max(x + w for x, y, w, h in boxes)
    need_h = max(y + h for x, y, w, h in boxes)
    best = (0, None)
    for m in re.finditer(r'data:image/png;base64,([A-Za-z0-9+/=]+)', bundle):
        try:
            im = Image.open(io.BytesIO(base64.b64decode(m.group(1)))).convert("RGBA")
        except Exception:
            continue
        if im.width < need_w or im.height < need_h:
            continue
        px = im.load()
        ink = 0
        for (x, y, w, h) in boxes:
            if not w or not h:
                continue
            if any(px[xx, yy][3] > 0
                   for yy in range(y, y + h) for xx in range(x, x + w)):
                ink += 1
        # the atlas is a binary mask with a mostly transparent background; a
        # dense sprite sheet scores high on ink but fails the alpha test
        transparent = sum(1 for p in im.getdata() if p[3] == 0) / (im.width * im.height)
        score = ink + (transparent * 100 if transparent > 0.5 else 0)
        if score > best[0]:
            best = (score, im)
    if best[1] is None:
        raise SystemExit("font atlas not found in bundle")
    return best[1]


def pack(atlas: Image.Image, glyphs: dict) -> tuple:
    """Shelf-pack Hangul glyphs into a new atlas, preserving the original image
    verbatim at (0,0) so existing metrics stay valid."""
    items = []
    for enc in sorted(glyphs):
        g = glyphs[enc]
        w, h, xoff, yoff = g["bbx"]
        rows = list(g["bitmap"])  # raw hex rows; glyph_pixel handles alignment
        items.append((enc, w, h, xoff, yoff, rows, g["dwidth"]))
    # taller glyphs first -> tighter shelves
    items.sort(key=lambda it: (-it[2], -it[1]))

    padding = 1
    width = max(atlas.width, 128)
    x = 0
    y = atlas.height + padding  # never overlap the original glyph area
    shelf_h = 0
    placed = []
    for enc, w, h, xoff, yoff, rows, dwidth in items:
        if x + w + padding > width:
            x = 0
            y += shelf_h + padding
            shelf_h = 0
        placed.append((enc, x, y, w, h, xoff, yoff, rows))
        x += w + padding
        shelf_h = max(shelf_h, h)
    height = y + shelf_h + padding

    out = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    out.paste(atlas, (0, 0))
    px = out.load()
    for enc, gx, gy, w, h, xoff, yoff, rows in placed:
        for ry, row_hex in enumerate(rows):
            for rx in range(w):
                if glyph_pixel(row_hex, rx):
                    px[gx + rx, gy + ry] = (255, 255, 255, 255)
    return out, placed, width, height


def render_preview(atlas: Image.Image, metrics: dict, text: str, scale: int = 8) -> Image.Image:
    """Re-implement the game's glyph placement (engine/text/render.ts + layout.ts)
    so the result can be checked before touching the game."""
    line_height = metrics["ascent"] - metrics["descent"] + 4
    letter_spacing = 1
    lines = text.split("\n")
    glyphs = []
    W = H = 0
    # measure
    widths = []
    for line in lines:
        w = 0
        for ch in line:
            i = metrics["chars"].index(ord(ch)) if ord(ch) in metrics["chars"] else None
            if i is None:
                continue
            w += metrics["advance"][i] + letter_spacing
        widths.append(w)
    W = max(widths) + 4
    H = len(lines) * line_height + 4
    canvas = Image.new("RGBA", (W, H), (20, 20, 40, 255))
    for li, line in enumerate(lines):
        cx, cy = 2, (li + 1) * line_height
        for ch in line:
            code = ord(ch)
            if code not in metrics["chars"]:
                continue
            i = metrics["chars"].index(code)
            w, h = metrics["width"][i], metrics["height"][i]
            if w and h:
                glyph = atlas.crop((metrics["pack_x"][i], metrics["pack_y"][i],
                                    metrics["pack_x"][i] + w, metrics["pack_y"][i] + h))
                canvas.alpha_composite(glyph, (cx + metrics["offset_x"][i],
                                               cy + metrics["offset_y"][i]))
            cx += metrics["advance"][i] + letter_spacing
    return canvas.resize((canvas.width * scale, canvas.height * scale), Image.NEAREST)


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    extracted = Path(sys.argv[1])
    bundle_path = find_bundle(extracted)
    bundle = bundle_path.read_text(encoding="utf-8")

    metrics = extract_metrics(bundle)

    # locate the atlas data URI substring precisely (we must replace it verbatim)
    atlas_img = extract_atlas(bundle, metrics)
    atlas = None
    for m in re.finditer(r'data:image/png;base64,([A-Za-z0-9+/=]+)', bundle):
        try:
            im = Image.open(io.BytesIO(base64.b64decode(m.group(1)))).convert("RGBA")
        except Exception:
            continue
        if im.size == atlas_img.size and list(im.getdata()) == list(atlas_img.getdata()):
            atlas = im
            atlas_uri_offset = m.start()
            atlas_uri = m.group(0)
            break
    if atlas is None:
        raise SystemExit("atlas data URI not located")

    syllables = needed_syllables()
    glyphs = parse_bdf(ROOT / "assets/fonts/Galmuri7.bdf", {ord(c) for c in syllables})
    missing = [c for c in syllables if ord(c) not in glyphs]
    if missing:
        raise SystemExit(f"BDF lacks glyphs for: {''.join(missing)}")

    new_atlas, placed, W, H = pack(atlas, glyphs)

    # build the extended metric arrays
    ext = {k: list(metrics[k]) for k in
           ("chars", "advance", "offset_x", "offset_y", "width", "height", "pack_x", "pack_y")}
    for enc, gx, gy, w, h, xoff, yoff, rows in sorted(placed):
        ext["chars"].append(enc)
        ext["advance"].append(HANGUL_ADVANCE)
        ext["offset_x"].append(xoff)
        # game convention: offset_y is the top row relative to the baseline row;
        # BDF yoff=0 means the glyph sits on the baseline, i.e. bottom row = -1
        ext["offset_y"].append(-(yoff + h))
        ext["width"].append(w)
        ext["height"].append(h)
        ext["pack_x"].append(gx)
        ext["pack_y"].append(gy)

    # preview using the extended metrics
    preview_metrics = dict(metrics)
    preview_metrics.update(ext)
    (ROOT / "build").mkdir(exist_ok=True)
    render_preview(new_atlas, preview_metrics,
                   "새 게임  Aa1g\n> 옵션  Settings\n요구 사항 123k  -45k").save(ROOT / "build" / "font_preview.png")

    # emit the patch rows
    buf = io.BytesIO()
    new_atlas.save(buf, format="PNG", optimize=True)
    new_uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

    rows = [(atlas_uri, new_uri, 1, "raw",
             f"font atlas {atlas.width}x{atlas.height} -> {W}x{H}")]

    def arr(name, values):
        return f'"{name}":[' + ",".join(str(v) for v in values) + "]"

    for name in ("chars", "advance", "offset_x", "offset_y", "width", "height", "pack_x", "pack_y"):
        old = arr(name, metrics[name])
        new = arr(name, ext[name])
        assert bundle.count(old) == 1, f"{name} not unique in bundle"
        rows.append((old, new, 1, "raw", f"font metrics: {name} ({len(ext[name])} glyphs)"))

    old_cc = f'"char_count":{metrics["char_count"]}'
    new_cc = f'"char_count":{len(ext["chars"])}'
    assert bundle.count(old_cc) == 1, "char_count not unique"
    rows.append((old_cc, new_cc, 1, "raw", "font metrics: char_count"))

    with (ROOT / "locales" / "font_ko.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["original", "korean", "expect_count", "match", "context"])
        w.writerows(rows)

    print(f"atlas {atlas.width}x{atlas.height} -> {W}x{H} (+{len(placed)} Hangul glyphs)")
    print(f"metrics: {metrics['char_count']} -> {len(ext['chars'])} glyphs")
    print(f"wrote locales/font_ko.tsv ({len(rows)} rows) and build/font_preview.png")


if __name__ == "__main__":
    main()
