#!/usr/bin/env python3
"""Report English text still left in the patched bundle.

The patch pipeline translates known literals, but the minifier can rewrite
source text before we ever see it: template literals become `.concat(...)`
and constant concatenations get folded into a single literal
(`tankBaseDesc + " Also provides armor."` -> `"A fuel tank. Also provides armor."`).
Both bit us: the string simply was not in any translation table.

So instead of trusting the extraction lists, scan the built bundle for
English prose and report anything that is not in a translation table.

Usage:
    python3 tools/check_leftovers.py <path/to/main.*.chunk.js> [--all]

Exit code 1 when actionable leftovers are found (usable as a gate).
Categories that are intentional are listed by SKIP_PATTERNS below.
"""
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent

# Deliberately untranslated: asset paths, CSS, console/dev output, credits names,
# brand names. Anything NOT matching these and still English is a bug.
SKIP_PATTERNS = re.compile(
    r"^(\./|https?:|data:|rgba?\(|hsl|linear-gradient"
    r"|MIGRATION|migrating|upgrading|deleting|mission clicked|starting |leaving "
    r"|marking |making mission|Unreachable|Missing script|Tried to play|======="
    r"|bought|Loaded |decoded |saving to|Copy|Mozilla|Copyright|@|cascade"
    r"|not counted|use strict|Cloud enabled|STEAM:|steam API|Steam API|greenworks"
    r"|connected failure|Cannot find module|Missing audio|Missing sprite"
    r"|Color count|debug: saved game|image cache|started game"
    r"|free via progression|progression missions|from cleared level"
    r"|Story deps|Part deps|Unreached story nodes|Hardcoded ship"
    r"|\(in before/after|The following elements are derived|TODO: Has no mission"
    r"|Lilibri from Petal Crash|JACK MCGEE)"
)
# Console/dev markers can appear anywhere in the string (often after an emoji or
# an escaped newline), so match them unanchored rather than by prefix.
DEV_MARKERS = re.compile(
    r"(TODO:|steam API|Cloud enabled|STEAM:|greenworks error|Missing (audio|sprite)"
    r"|Color count|image cache|free via progression|progression missions"
    r"|from cleared level|Story deps|Part deps|Unreached story nodes|Hardcoded ship"
    r"|saving to png|decoded |use strict|MISSION PROGRESSION|not counted"
    r"|The following elements are derived|Lilibri from Petal Crash|JACK MCGEE)"
)
# Logic keys / folder values deliberately kept in English (mapped at render time).
RENDER_MAPPED = {
    "Heat Management", "Landing Gear", "2 Spooky", "Misc", "Armor", "Cargo",
    "Command", "Comms", "Computation", "Energy", "Engines", "Fuel",
    "Maneuverability", "Passengers", "Radar", "Scrap", "Structural", "Weapons",
}


def translated_literals() -> set:
    out = set()
    for tsv in sorted((ROOT / "locales").glob("*_ko.tsv")):
        with tsv.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                out.add(row["original"])
    return out


def is_prose(s: str) -> bool:
    return len(s) >= 8 and bool(re.search(r"[A-Za-z]{3,}\s+[A-Za-z]{3,}", s))


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    bundle = Path(sys.argv[1]).read_text(encoding="utf-8")
    show_all = "--all" in sys.argv
    translated = translated_literals()

    leftovers = {}
    for m in re.finditer(r'"((?:\\.|[^"\\\n])*)"', bundle):
        s = m.group(1)
        if not is_prose(s) or s in translated:
            continue
        if re.search(r"[\uac00-\ud7a3]", s):
            continue  # already translated (or a mixed Korean/brand string)
        if (SKIP_PATTERNS.search(s.strip()) or DEV_MARKERS.search(s)
                or s in RENDER_MAPPED):
            continue
        if re.match(r"^[A-Z][A-Z ]{5,}$", s) and not re.search(r"[a-z]", s):
            continue  # credits names
        if re.search(r"(px|ttf|woff|png|ogg|json|zip)$", s):
            continue
        leftovers[s] = bundle.count('"%s"' % s)

    if not leftovers:
        print("no actionable English leftovers")
        return
    print(f"{len(leftovers)} actionable English leftover(s):")
    for s, n in sorted(leftovers.items(), key=lambda kv: -len(kv[0])):
        print(f"  x{n}  {s[:100]!r}")
    if show_all:
        sys.exit(1)
    sys.exit(1)


if __name__ == "__main__":
    main()
