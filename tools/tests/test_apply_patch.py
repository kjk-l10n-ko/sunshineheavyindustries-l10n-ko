"""Tests for the quote-scoped matching and occurrence-count guard in apply_patch.py.

Runs against a synthetic mini-bundle, so no game install is needed.
"""
import csv
import os
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))
import apply_patch  # noqa: E402

# A stand-in for the game bundle: short words appear BOTH as quoted UI literals
# and as bare identifiers/property keys, which is the exact trap the quoting
# rule exists to avoid.
MINI_BUNDLE = (
    'x={Cost:1,label:"Cost",rows:[{Status:"ok"},{label:"Status"}]};'
    'label:"On".concat(1?"On":"Off")+"On"+"Off";'
)


def write_tsv(rows):
    f = tempfile.NamedTemporaryFile("w", suffix=".tsv", delete=False,
                                   encoding="utf-8", newline="")
    w = csv.writer(f, delimiter="\t", lineterminator="\n")
    w.writerow(["original", "korean", "expect_count", "match", "context"])
    w.writerows(rows)
    f.close()
    return Path(f.name)


class ApplyPatchTest(unittest.TestCase):
    def setUp(self):
        self.bundle = Path(tempfile.mkdtemp()) / "bundle.js"
        self.bundle.write_text(MINI_BUNDLE, encoding="utf-8")
        self._tsv = apply_patch.TSV

    def tearDown(self):
        apply_patch.TSV = self._tsv
        self.bundle.unlink()

    def run_patch(self, rows):
        tsv = write_tsv(rows)
        self.addCleanup(tsv.unlink)
        apply_patch.TSV = tsv
        sys.argv = ["apply_patch.py", str(self.bundle)]
        try:
            apply_patch.main()
            return 0
        except SystemExit as e:
            return e.code

    def test_translates_all_quoted_occurrences_not_the_identifier(self):
        assert self.run_patch([["Cost", "비용", 1, "label"],
                               ["Status", "상태", 1, "label"],
                               ["On", "켬", 3, "toggle"],
                               ["Off", "끔", 2, "toggle"]]) == 0
        out = self.bundle.read_text(encoding="utf-8")
        self.assertIn('label:"비용"', out)
        self.assertIn('{Cost:1,', out)      # property key untouched
        self.assertIn('{Status:"ok"}', out)    # unquoted key untouched
        self.assertIn('label:"상태"', out)       # quoted literal translated
        self.assertEqual(out.count('"켬"'), 3)
        self.assertNotIn('"On"', out)

    def test_aborts_and_writes_nothing_on_count_mismatch(self):
        before = self.bundle.read_text(encoding="utf-8")
        assert self.run_patch([["Cost", "비용", 99, "wrong count"]]) == 2
        self.assertEqual(self.bundle.read_text(encoding="utf-8"), before)

    def test_aborts_when_target_string_absent(self):
        before = self.bundle.read_text(encoding="utf-8")
        assert self.run_patch([["Nope", "없음", 1, "not in bundle"]]) == 2
        self.assertEqual(self.bundle.read_text(encoding="utf-8"), before)

    def test_skips_untranslated_and_absent_rows(self):
        assert self.run_patch([["Cost", "", 1, "untranslated"],
                               ["Cost", "Cost", 1, "identical"],
                               ["Gone", "사라짐", 0, "absent after update"]]) == 0
        self.assertEqual(self.bundle.read_text(encoding="utf-8"), MINI_BUNDLE)

    def test_finds_single_quoted_literals(self):
        # a literal containing " is emitted single-quoted with escaped '
        raw = Path(self.bundle.parent) / "quotes.js"
        raw.write_text(
            "var a=['\"You\\'re so cool,\" they will say.'];var b=1;",
            encoding="utf-8")
        self.bundle.unlink()
        self.bundle = raw
        assert self.run_patch([['"You\'re so cool," they will say.',
                                '"넌 정말 멋져"라고 사람들이 말할 거야.', 1, "quoted", "dialogue"]]) == 0
        out = raw.read_text(encoding="utf-8")
        self.assertIn('넌 정말 멋져', out)
        self.assertNotIn("You're so cool", out)

    def test_longer_targets_win_over_shorter_substrings(self):
        # "Bob Johnson" also occurs inside the sentence; the sentence must be
        # translated first or the name replacement corrupts it.
        raw = Path(self.bundle.parent) / "overlap.js"
        # the name is quoted inside the sentence, exactly like the game's
        # 'Some people refer to me as "Science Bear".' case
        raw.write_text("x=['Say hi to \"Bob Johnson\".'];y=[\"Bob Johnson\"];", encoding="utf-8")
        self.bundle.unlink()
        self.bundle = raw
        assert self.run_patch([["Bob Johnson", "밥 존슨", 2, "quoted", "name"],
                               ['Say hi to "Bob Johnson".', '밥 존슨에게 인사해.', 1, "quoted", "sentence"]]) == 0
        out = raw.read_text(encoding="utf-8")
        self.assertIn("'밥 존슨에게 인사해.'", out)  # sentence fully translated
        self.assertIn('"밥 존슨"', out)              # name still translated elsewhere

    def test_aborts_when_a_row_is_silently_consumed_by_another(self):
        # row B's target disappears once row A replaces the enclosing text:
        # that must abort loudly instead of producing a partial translation.
        raw = Path(self.bundle.parent) / "consumed.js"
        raw.write_text('x={"a":1};', encoding="utf-8")
        self.bundle.unlink()
        self.bundle = raw
        assert self.run_patch([['{"a":1}', '{}', 1, "raw", "enclosing"],
                               ['"a":1', '"a":2', 1, "raw", "inner"]]) == 4
        self.assertEqual(raw.read_text(encoding="utf-8"), 'x={"a":1};')

    def test_raw_mode_replaces_non_literal_text(self):
        # font patch rows: JSON fragments / data URIs are matched verbatim
        raw = Path(self.bundle.parent) / "raw.js"
        raw.write_text('a={"w":[0,1],"label":"Cost"};uri="data:image/png;base64,AAAA";',
                       encoding="utf-8")
        self.bundle.unlink()
        self.bundle = raw
        assert self.run_patch([['"w":[0,1]', '"w":[0,1,2]', 1, "raw", "metrics"],
                               ['"data:image/png;base64,AAAA"',
                                '"data:image/png;base64,BBBB"', 1, "raw", "atlas"]]) == 0
        out = raw.read_text(encoding="utf-8")
        self.assertEqual(out, 'a={"w":[0,1,2],"label":"Cost"};uri="data:image/png;base64,BBBB";')


if __name__ == "__main__":
    unittest.main()
