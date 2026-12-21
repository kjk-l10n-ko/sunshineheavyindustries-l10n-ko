"""Data checks for runtime_ko.tsv (the code patches for generated strings).

The armour-direction bug is the one worth pinning: a map keyed by the wrong
case silently produced the string "undefined 장갑" in-game, because a raw
`map[x]` returns undefined and JS string concatenation turns that into
"undefined". Every injected map must therefore be guarded by a fallback.
"""
import csv
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TSV = ROOT / "locales" / "runtime_ko.tsv"

MAP_RE = re.compile(r'\{[^{}]*"[^"]+"\s*:\s*"[^"]*"[^{}]*\}')


def rows():
    with TSV.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


class RuntimePatchTest(unittest.TestCase):
    def test_every_injected_map_has_a_fallback(self):
        for row in rows():
            repl = row["korean"]
            for m in MAP_RE.finditer(repl):
                # the map is indexed and then falls back: {...}[key]||original
                tail = repl[m.end():m.end() + 40]
                self.assertTrue(
                    re.match(r'\[\w+(?:\.\w+)*\]\s*\|\|', tail),
                    f"map in {row['context']} is not followed by a || fallback "
                    f"(would render 'undefined'): ...{repl[max(0, m.start()-30):m.end()+20]}",
                )

    def test_direction_map_uses_lowercase_keys(self):
        # requirements.ts sets direction: "front" | "rear" | "top" | "bottom"
        row = next(r for r in rows() if "A.direction" in r["original"])
        keys = set(re.findall(r'"([^"]+)"\s*:', row["korean"]))
        self.assertEqual(keys, {"front", "rear", "top", "bottom"})

    def test_homonym_part_names_use_the_right_sense(self):
        """English part words that have a wrong Korean homonym.

        ram_2x1 is Random Access Memory inside the Computation folder, not a
        naval ram; flier_1x1 is an advertising flyer, not a flying vehicle;
        stage_6x3 is a concert stage, not a rocket stage; horn_2x1 is a klaxon.
        """
        row = next(r for r in rows() if "t.map(r.startCase)" in r["original"])
        import json as _json
        blob = row["korean"]
        for part, expect, wrong in [
            ("ram_2x1", "RAM", "충각"),
            ("flier_1x1", "전단지", "비행체"),
            ("stage_6x3", "무대", "단"),
            ("stasis_pod_2x1", "스테이시스", "정지장"),
            ("horn_2x1", "경적", "뿔"),
        ]:
            m = _json.loads(blob[blob.index("{"):blob.index("}") + 1])
            self.assertIn(expect, m[part], f"{part} should be {expect!r}")
            self.assertNotIn(wrong, m[part], f"{part} must not be {wrong!r}")

    def test_every_row_target_looks_like_bundle_code(self):
        for row in rows():
            self.assertEqual(row["match"], "raw")
            self.assertEqual(int(row["expect_count"]), 1)
            self.assertTrue(row["original"].strip())
            self.assertNotEqual(row["original"], row["korean"])


if __name__ == "__main__":
    unittest.main()
