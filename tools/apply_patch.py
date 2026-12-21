#!/usr/bin/env python3
"""Apply text_ko.tsv translations onto the game's minified JS bundle.

This game ships no locale files -- all UI text is TypeScript string literals
compiled into resources/app.asar -> build/static/js/main.*.chunk.js (see
README.md). So "installing" the Korean patch means rewriting those literals in
the compiled bundle and repacking the asar.

Matching rule: every TSV `original` is matched as a *quoted JS string literal*
(`"<text>"`), never as a bare substring. Every source string used by the game
is a plain double-quoted literal -- the minified build transpiles template
literals into `"..." + x` / `"".concat(x, "...")`, so no backticks are involved.
Quoting is what keeps short generic entries like "Cost" or "Status" from
matching identifiers/property keys elsewhere in the 1.8 MB bundle.

Safety: each row carries an `expect_count` (occurrences verified against the
current bundle). If the actual count differs, the script aborts without writing
anything -- that means the game updated and strings moved, or a target string
is shared in contexts that must not all be translated. Rows with an empty
`korean` are skipped (translation not filled in yet).

Usage:
    python3 apply_patch.py <path/to/main.*.chunk.js> [--out <output.js>]
    # then repack:  npx @electron/asar pack <extracted-dir> app.asar

Exits non-zero on any mismatch and writes nothing in that case.
"""
import csv
import sys
from pathlib import Path

TSV = Path(__file__).parent.parent / "locales" / "text_ko.tsv"


def load_rows(tsv: Path = None):
    with (tsv or TSV).open(encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f, delimiter="\t")]


def main():
    argv = sys.argv[1:]
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        sys.exit(1)
    tsv = None
    if "--tsv" in argv:
        tsv = Path(argv[argv.index("--tsv") + 1])
    bundle_path = Path(args[0])
    if "--out" in sys.argv:
        out_path = Path(sys.argv[sys.argv.index("--out") + 1])
    else:
        out_path = bundle_path

    bundle = bundle_path.read_text(encoding="utf-8")
    orig_len = len(bundle)
    rows = load_rows(tsv)

    pending, skipped_untranslated, skipped_absent, errors = [], 0, 0, []
    for row in rows:
        original = row["original"]
        korean = row["korean"]
        expect = int(row["expect_count"])
        raw = row.get("match", "quoted") == "raw"
        if raw:
            candidates = [(original, korean)]
        else:
            # Terser emits a literal with the quote style that needs fewer escapes,
            # so a string containing " comes out single-quoted. Try, in order: the
            # double-quoted form, the source's own escaping wrapped in single
            # quotes (terser preserves it), then a re-escaped single-quoted form.
            candidates = [(f'"{original}"', f'"{korean}"'),
                          (f"'{original}'", f"'{korean}'"),
                          ("'%s'" % original.replace("\\", "\\\\").replace("'", "\\'"),
                           "'%s'" % korean.replace("\\", "\\\\").replace("'", "\\'"))]
        if not korean:
            skipped_untranslated += 1
            continue
        if original == korean:
            skipped_untranslated += 1
            continue
        if expect == 0:
            # string not in this bundle (game updated; see extract_strings.py)
            skipped_absent += 1
            continue

        match, repl, actual = None, None, 0
        for cand_match, cand_repl in candidates:
            n = bundle.count(cand_match)
            if n:
                match, repl, actual = cand_match, cand_repl, n
                break
        if match is None:
            match, repl = candidates[0]
        if actual != expect:
            errors.append((original[:120], expect, actual))
            continue
        pending.append((match, repl))

    if errors:
        print(f"ABORT: {len(errors)} row(s) have unexpected occurrence counts.")
        print("Nothing written. Either the game updated (re-run "
              "extract_strings.py) or the string is not safe to translate:")
        for original, expect, actual in errors:
            print(f"  expected {expect}, found {actual}: {original!r}")
        sys.exit(2)

    # Apply the longest targets first: a short literal (a character name, a
    # common phrase) can appear *inside* a longer string that is also being
    # translated. Replacing the short one first rewrites part of the long one,
    # after which the long one no longer matches and is silently skipped.
    pending.sort(key=lambda pair: -len(pair[0]))

    # Surface that class of overlap so a bad ordering can be reviewed.
    overlaps = [(a[:60], b[:60]) for a, _ in pending for b, _ in pending
                if a != b and a in b]
    if overlaps:
        print(f"note: {len(overlaps)} overlapping target(s) — applying longest first")
        for a, b in overlaps[:5]:
            print(f"   {a!r} is inside {b!r}")

    replaced_counts = []
    for match, repl in pending:
        n = bundle.count(match)
        bundle = bundle.replace(match, repl)
        replaced_counts.append((match, n))

    # A row whose target was already consumed by another row's replacement does
    # nothing at all -- that is how a partial translation slipped through once.
    silent = [(m[:70], n) for m, n in replaced_counts if n == 0]
    if silent:
        print("ABORT: rows matched at count time but replaced nothing "
              "(another row changed their text first):")
        for m, _ in silent:
            print(f"  {m!r}")
        sys.exit(4)

    # post-condition: every replaced source is gone from the output.
    leftover = [m[:120] for m, _ in pending if m in bundle]
    if leftover:
        print("ABORT: post-check failed, source text still present in output:")
        for o in leftover:
            print(f"  {o!r}")
        sys.exit(3)

    out_path.write_text(bundle, encoding="utf-8")
    print(f"applied {len(pending)} translations "
          f"({skipped_untranslated} skipped: untranslated/identical, "
          f"{skipped_absent} skipped: not in bundle)")
    print(f"wrote {out_path} ({orig_len} -> {len(bundle)} chars)")


if __name__ == "__main__":
    main()
