# Copyright 2025 Everfox
# Licensed under the Apache License, Version 2.0 (see LICENSE.txt)
"""Deterministic test input files, generated with the standard library only.

Run directly to write them to a directory:  python fixtures.py <dir>
"""
from __future__ import annotations

import gzip
import io
import random
import struct
import sys
import tarfile
import zipfile
import zlib
from pathlib import Path

FIXED_DATE = (2025, 1, 1, 0, 0, 0)
MANIFEST_XML = b'<?xml version="1.0"?><manifest><document>doc.pdf</document></manifest>'
MINIMAL_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\n"
    b"trailer<</Root 1 0 R>>\n%%EOF\n"
)


def _zip(entries: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            zf.writestr(zipfile.ZipInfo(name, FIXED_DATE), data)
    return buf.getvalue()


def _tar(entries: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for name, data in entries:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = 1735689600
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _png() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x00\x00")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def build() -> dict[str, bytes]:
    tar_bytes = _tar([("data/readme.txt", b"hello\n"), ("data/values.csv", b"a,b\n1,2\n")])
    return {
        "sample.json": b'{"id": 1, "name": "example", "tags": ["a", "b"]}\n',
        "UPPER.JSON": b'{"id": 2}\n',
        "sample.xml": b'<?xml version="1.0" encoding="UTF-8"?>\n<root><item id="1">value</item></root>\n',
        "sample.csv": b"id,name,value\n1,alpha,10\n2,beta,20\n",
        "sample.pdf": MINIMAL_PDF,
        "sample.txt": b"This is a plain human-written text document.\nIt has two lines.\n",
        "plain.zip": _zip([("readme.txt", b"hello\n"), ("data.csv", b"a,b\n1,2\n")]),
        "sample.tar": tar_bytes,
        "sample.tar.gz": gzip.compress(tar_bytes, mtime=0),
        # Matches example-custom-mime-types.xml: manifest is the first entry.
        "manifest.zip": _zip([("example-manifest.xml", MANIFEST_XML), ("doc.pdf", MINIMAL_PDF)]),
        # Manifest is not the first entry, so the custom definition cannot see it.
        "manifest-late.zip": _zip([("doc.pdf", MINIMAL_PDF * 4), ("example-manifest.xml", MANIFEST_XML)]),
        "image.png": _png(),
        "random.bin": random.Random(42).randbytes(2048),
        "empty.dat": b"",
    }


def write(directory: Path) -> list[str]:
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.iterdir():
        if old.is_file():
            old.unlink()
    files = build()
    for name, data in files.items():
        path = directory / name
        path.write_bytes(data)
        path.chmod(0o644)
    return sorted(files)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {sys.argv[0]} <dir>")
    print("\n".join(write(Path(sys.argv[1]))))
