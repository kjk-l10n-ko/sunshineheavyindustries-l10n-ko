"""build_asar.py must emit the same Chromium-pickle header layout Electron reads."""
import io
import json
import unittest

from tools import build_asar


def asar(files):
    """Minimal archive: {name: bytes} -> bytes, in Electron's own header encoding."""
    header, off, body = {"files": {}}, 0, b""
    for name, data in files.items():
        header["files"][name] = {"size": len(data), "offset": str(off)}
        off, body = off + len(data), body + data
    return build_asar.pack_header(header) + body


class HeaderTest(unittest.TestCase):
    def test_roundtrip_and_alignment(self):
        for pad in range(4):  # json length mod 4 changes the pickle padding
            raw = asar({"a" * (1 + pad): b"xyz", "b": b"12345"})
            f = io.BytesIO(raw)
            header, base = build_asar.read_header(f)
            self.assertEqual(base % 4, 0)
            self.assertEqual(sorted(header["files"]), sorted(["a" * (1 + pad), "b"]))
            e = header["files"]["b"]
            self.assertEqual(raw[base + int(e["offset"]):][:e["size"]], b"12345")

    def test_matches_original_layout(self):
        # bytes taken from the shipped app.asar prefix: sizes 0x28bd88/84/7e for a 0x28bd7e-byte json
        j = json.dumps({"files": {}}, separators=(",", ":")).encode()
        pad = -(4 + len(j)) % 4
        raw = build_asar.pack_header({"files": {}})
        self.assertEqual(raw[:16].hex(), "04000000" + (4 + len(j) + pad + 4).to_bytes(4, "little").hex()
                         + (4 + len(j) + pad).to_bytes(4, "little").hex() + len(j).to_bytes(4, "little").hex())


if __name__ == "__main__":
    unittest.main()
