#!/usr/bin/env python3
"""Build the patched app.asar from the original one, no Node needed.

Only build/static/js/main.*.chunk.js changes: the bundle is extracted, the
locales TSVs are applied in order (text, content, runtime, font last -- see
docs/cases), and the result is appended to the archive with only its header
entry rewritten. Every other file and app.asar.unpacked/ stay byte-identical,
so the installer ships a small zstd delta of app.asar alone.

usage: build_asar.py <original app.asar> <output app.asar>
"""
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ("build", "static", "js", "main.805dc72f.chunk.js")
TSVS = ["text_ko.tsv", "content_ko.tsv", "runtime_ko.tsv", "font_ko.tsv"]


def read_header(f):
    """-> (header dict, data offset). asar = 4 uint32 pickle sizes + JSON, data after it."""
    _, header_size, _, json_len = struct.unpack("<4I", f.read(16))
    return json.loads(f.read(json_len)), 8 + header_size


def pack_header(header):
    j = json.dumps(header, separators=(",", ":")).encode()
    pickle = (4 + len(j) + 3) & ~3
    return struct.pack("<4I", 4, pickle + 4, pickle, len(j)) + j + b"\0" * (pickle - 4 - len(j))


def entry(header):
    node = header
    for part in BUNDLE:
        node = node["files"][part]
    return node


def main(src, dst):
    with open(src, "rb") as f:
        header, base = read_header(f)
        e = entry(header)
        f.seek(base + int(e["offset"]))
        bundle = f.read(e["size"])
        f.seek(0, 2)
        end = f.tell() - base

    with tempfile.TemporaryDirectory() as tmp:
        js = Path(tmp, BUNDLE[-1])
        js.write_bytes(bundle)
        for tsv in TSVS:
            subprocess.run([sys.executable, str(ROOT / "tools" / "apply_patch.py"), str(js),
                            "--tsv", str(ROOT / "locales" / tsv)], check=True)
        patched = js.read_bytes()

    # ponytail: the old bundle bytes stay in the archive as dead space (~1.9 MB); rewrite all offsets if size matters
    e["size"], e["offset"] = len(patched), str(end)
    e.pop("integrity", None)
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        fo.write(pack_header(header))
        fi.seek(base)
        while chunk := fi.read(8 << 20):
            fo.write(chunk)
        fo.write(patched)

    with open(dst, "rb") as f:  # read back through the new header
        h, b = read_header(f)
        f.seek(b + int(entry(h)["offset"]))
        assert f.read(len(patched)) == patched, "bundle read-back mismatch"
    print(f"wrote {dst} (bundle {len(bundle)} -> {len(patched)} bytes)")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
