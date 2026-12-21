"""Regression tests for the BDF parsing in build_font.py.

The bit-alignment convention is the one bug worth pinning: BDF rows are
right-padded (MSB = leftmost pixel). Reading them as `bit (width-1-x)` instead
shifts every glyph left by (row_bits - width) pixels, which chops the left edge
off narrow glyphs -- that shipped once and was only caught by eye.
"""
import csv
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build_font  # noqa: E402


def art(glyphs, ch):
    g = glyphs[ord(ch)]
    w = g["bbx"][0]
    return ["".join("#" if build_font.glyph_pixel(r, x) else "." for x in range(w))
            for r in g["bitmap"]]


class BdfAlignmentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bdf = ROOT / "assets/fonts/Galmuri7.bdf"
        cls.glyphs = build_font.parse_bdf(cls.bdf, {ord(c) for c in "!M1설"})

    def test_narrow_glyph_pixel_is_in_the_most_significant_bit(self):
        # '!' is 1px wide and stored as 0x80: the pixel is bit 7, not bit 0.
        self.assertEqual(art(self.glyphs, "!"), ["#", "#", "#", "#", "#", ".", "#"])

    def test_wide_glyph_keeps_its_outer_strokes(self):
        # 'M' is 5px wide, stored as 0x88: strokes at the far left and far right.
        self.assertEqual(art(self.glyphs, "M")[0], "#...#")
        self.assertEqual(art(self.glyphs, "1")[0], "##")

    def test_glyph_pixel_reads_from_the_left(self):
        self.assertTrue(build_font.glyph_pixel("80", 0))
        self.assertFalse(build_font.glyph_pixel("80", 1))
        self.assertTrue(build_font.glyph_pixel("01", 7))

    def test_hangul_glyph_widths_match_the_bdf(self):
        # 설 is 6px wide; a left-shifted parse would still report 6 but drop
        # real strokes, so check the actual pixel content of row 3.
        rows = art(self.glyphs, "설")
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[3], ".#####")


class CoverageTest(unittest.TestCase):
    def test_every_translated_syllable_exists_in_the_vendored_bdf(self):
        syllables = build_font.needed_syllables()
        glyphs = build_font.parse_bdf(ROOT / "assets/fonts/Galmuri7.bdf",
                                      {ord(c) for c in syllables})
        missing = [c for c in syllables if ord(c) not in glyphs]
        self.assertEqual(missing, [], f"BDF lacks glyphs for: {''.join(missing)}")

    def test_text_ko_rows_all_have_translations(self):
        with (ROOT / "locales" / "text_ko.tsv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        empty = [r["original"] for r in rows if not r["korean"]]
        self.assertEqual(empty, [], f"untranslated rows: {empty}")


if __name__ == "__main__":
    unittest.main()
