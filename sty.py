#!/usr/bin/env python3
"""Export the pictures and texts of the player's .sty resource files as a web page.

Usage: python3 sty.py [-o DIR] FILE.sty [FILE.sty ...]
Writes DIR/<name>/*.png and DIR/<name>/index.html for each file.

Layout (little endian): "RU3\\x19" magic; table offset and count at 0x10/0x14 (pictures) and
0x20/0x24 (languages); XML with the names at the offset in 0x30. Table entries are
{u32 offset, u32 length, u16 type, u16 a, u32 b}. Type 2 is an RGB565 bitmap of a x b pixels;
type 1 is a language with a strings, each {u32 offset, u32 length} to UTF-16 text.
"""
import argparse
import html
import struct
import zlib
from array import array
from pathlib import Path
from xml.etree import ElementTree

STRINGS, BITMAP = 1, 2


def rgb(value):
    r, g, b = value >> 11, value >> 5 & 63, value & 31
    return bytes((r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2))


RGB = [rgb(v) for v in range(65536)]


def piece(data, offset, length):
    if offset + length > len(data):
        raise ValueError(f"entry at {offset:#x} runs past the end of the file")
    return data[offset:offset + length]


def entries(data, header):
    table, count = struct.unpack_from("<IH", data, header)
    return [struct.unpack_from("<IIHHI", data, table + 16 * i) for i in range(count)]


def parse(data):
    """Return (pictures, languages): [(name, width, height, pixels)], {language: {name: text}}."""
    if data[:4] != b"RU3\x19":
        raise ValueError("not a .sty file")
    xml = data[struct.unpack_from("<I", data, 0x30)[0]:].split(b"</ResDescriptor>")[0]
    root = ElementTree.fromstring(xml.decode("utf-8-sig") + "</ResDescriptor>")
    names = [e.get("Name") for e in root if e.get("Type") == "Picture"]
    langs = [(e.get("Name"), [s.get("Name") for s in e]) for e in root if e.get("Type") == "Language"]

    pictures = []
    for i, (offset, length, kind, width, height) in enumerate(entries(data, 0x10)):
        if kind != BITMAP:
            continue
        if length != width * height * 2:
            raise ValueError(f"picture {i}: {length} bytes for {width}x{height}")
        name = names[i] if i < len(names) else f"PIC{i:x}"
        pictures.append((name, width, height, piece(data, offset, length)))

    languages = {}
    for i, (table, _, kind, count, _) in enumerate(entries(data, 0x20)):
        if kind != STRINGS:
            continue
        lang, keys = langs[i] if i < len(langs) else (f"language {i}", [])
        texts = {}
        for j in range(count):
            text = piece(data, *struct.unpack_from("<II", data, table + 8 * j))
            key = keys[j] if j < len(keys) else f"string {j}"
            texts[key] = text.decode("utf-16-le", "replace").rstrip("\0")
        languages[lang] = texts
    return pictures, languages


def png(width, height, pixels):
    values = array("H", pixels)
    if array("H", b"\1\0")[0] != 1:
        values.byteswap()
    rows = (b"\0" + b"".join([RGB[v] for v in values[y * width:(y + 1) * width]])
            for y in range(height))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 1)) + chunk(b"IEND", b""))


def export(path, out):
    pictures, languages = parse(path.read_bytes())
    out = out / path.stem
    out.mkdir(parents=True, exist_ok=True)
    page = ["<!doctype html><meta charset=utf-8>", f"<title>{html.escape(path.name)}</title>",
            "<style>body{font:14px system-ui;margin:24px;background:#777;color:#fff}figure{display:"
            "inline-block;margin:8px;text-align:center}table{border-collapse:collapse}td,th{border:"
            "1px solid #999;padding:4px 8px;text-align:left}</style>", f"<h1>{html.escape(path.name)}</h1>"]
    for i, (name, width, height, pixels) in enumerate(pictures):
        (out / f"{i:03}.png").write_bytes(png(width, height, pixels))
        page.append(f"<figure><img src={i:03}.png loading=lazy><figcaption>{i} {html.escape(name)}<br>"
                    f"{width}×{height}</figcaption></figure>")
    if languages:
        keys = list(dict.fromkeys(k for texts in languages.values() for k in texts))
        page.append("<div style=overflow:auto><table><tr><th>" +
                    "".join(f"<th>{html.escape(name)}" for name in languages))
        for key in keys:
            page.append(f"<tr><th>{html.escape(key)}" + "".join(
                f"<td>{html.escape(texts.get(key, ''))}" for texts in languages.values()))
        page.append("</table></div>")
    (out / "index.html").write_text("\n".join(page), encoding="utf-8")
    return len(pictures), len(languages)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("-o", "--out", type=Path, default=Path(__file__).resolve().parent / "build" / "sty")
    args = parser.parse_args()
    for path in args.files:
        pictures, languages = export(path, args.out)
        print(f"{path.name}: {pictures} pictures, {languages} languages -> {args.out / path.stem / 'index.html'}")


if __name__ == "__main__":
    main()
