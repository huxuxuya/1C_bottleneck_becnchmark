#!/usr/bin/env python3
"""Lookup 1C:Enterprise Syntax Assistant (.hbk) pages by object/property name."""

import argparse
import glob
import html
import io
import re
import struct
import sys
import zipfile


def find_default_hbk(lang: str = "ru") -> str:
    pattern = f"/opt/1cv8/*/shcntx_{lang}.hbk"
    matches = sorted(glob.glob(pattern))
    if not matches:
        sys.exit(f"No .hbk file found matching {pattern}")
    return matches[-1]


def open_filestorage(hbk_path: str) -> zipfile.ZipFile:
    with open(hbk_path, "rb") as f:
        data = f.read()

    def read_block(offset: int) -> bytes:
        hdr = data[offset : offset + 31].strip().split()
        total_len = int(hdr[0], 16)
        out = bytearray()
        cur = offset
        while len(out) < total_len:
            p = data[cur : cur + 31].strip().split()
            pl = int(p[1], 16)
            np = int(p[2], 16)
            out.extend(data[cur + 31 : cur + 31 + pl])
            if np in (0x7FFFFFFF, 0):
                break
            cur = np
        return bytes(out[:total_len])

    toc = read_block(16)
    entries = {}
    for i in range(0, len(toc), 12):
        hdr_off, body_off, marker = struct.unpack_from("<III", toc, i)
        if marker != 0x7FFFFFFF:
            continue
        name = read_block(hdr_off)[20:].decode("utf-16-le", errors="ignore").rstrip("\x00")
        entries[name] = body_off

    return zipfile.ZipFile(io.BytesIO(read_block(entries["FileStorage"])))


def html_to_text(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="ignore")
    text = re.sub(r"<style.*?</style>", "", text, flags=re.S | re.I)
    text = re.sub(r"<script.*?</script>", "", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", html.unescape(text))
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Search 1C .hbk Syntax Assistant.")
    parser.add_argument("query", nargs="+", help="Case-insensitive substrings to match in file paths")
    parser.add_argument("--hbk", help="Path to shcntx_*.hbk (defaults to latest /opt/1cv8/*/)")
    parser.add_argument("--lang", choices=("ru", "root"), default="ru", help="Language: ru or root (en)")
    parser.add_argument("--list", action="store_true", help="Only list matching HTML paths")
    parser.add_argument("--limit", type=int, default=5, help="Max pages to print (default: 5)")
    args = parser.parse_args()

    hbk_path = args.hbk or find_default_hbk(args.lang)
    zf = open_filestorage(hbk_path)
    terms = [t.lower() for t in args.query]
    matches = [
        name for name in zf.namelist()
        if name.endswith(".html") and all(t in name.lower() for t in terms)
    ]

    print(f"# Hbk: {hbk_path}")
    print(f"# Matches: {len(matches)}")
    if not matches:
        return

    if args.list:
        for name in matches[: args.limit]:
            print(name)
        return

    for name in matches[: args.limit]:
        print(f"\n=== {name} ===")
        print(html_to_text(zf.read(name)))


if __name__ == "__main__":
    main()
