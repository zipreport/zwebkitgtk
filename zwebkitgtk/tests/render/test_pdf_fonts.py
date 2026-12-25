#!/usr/bin/env python3
"""Fonts in the PDF hold only the glyphs the document uses (#31).

The reference is the same font with OS/2 fsType bit 8 set ("no subsetting"): it
must still be embedded whole, and every page must look like that one.
"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import Checker, gtk_init, pdf_text, write  # noqa: E402

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
CJK = "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixtures", "fonts")
TEXT = "Hamburgefonstiv 0123456789 Ação über ﬁ Ωλ"


def tables(sfnt):
    count = struct.unpack(">H", sfnt[4:6])[0]
    for i in range(count):
        yield struct.unpack(">4sIII", sfnt[12 + 16 * i:28 + 16 * i])


def no_subsetting(sfnt):
    """A copy whose OS/2 fsType forbids subsetting."""
    out = bytearray(sfnt)
    for tag, _, offset, _ in tables(sfnt):
        if tag == b"OS/2":
            struct.pack_into(">H", out, offset + 8, 0x0100)
            return bytes(out)
    raise ValueError("no OS/2 table")


def broken_math(sfnt):
    """A copy with MATH cut short: text looks the same, but HarfBuzz refuses to subset the font."""
    out = bytearray(sfnt)
    for i, (tag, _, _, _) in enumerate(tables(sfnt)):
        if tag == b"MATH":
            struct.pack_into(">I", out, 12 + 16 * i + 12, 8)
            return bytes(out)
    raise ValueError("no MATH table")


def woff(sfnt):
    """WOFF 1.0 with zlib-compressed tables."""
    entries = sorted(tables(sfnt))
    directory, body = b"", b""
    start = 44 + 20 * len(entries)
    for tag, checksum, offset, length in entries:
        raw = sfnt[offset:offset + length]
        packed = zlib.compress(raw)
        data = packed if len(packed) < length else raw
        directory += struct.pack(">4sIIII", tag, start + len(body), len(data), length, checksum)
        body += data + b"\0" * (-len(data) % 4)
    total = 12 + 16 * len(entries) + sum((e[3] + 3) & ~3 for e in entries)
    return struct.pack(">4s4sIHHIHHIIIII", b"wOFF", sfnt[:4], start + len(body), len(entries), 0,
                       total, 1, 0, 0, 0, 0, 0, 0) + directory + body


def embedded(path):
    """The TrueType font programs in the PDF, uncompressed."""
    from pypdf import PdfReader
    programs = {}
    for page in PdfReader(path).pages:
        for ref in page["/Resources"].get("/Font", {}).values():
            for descendant in ref.get_object().get("/DescendantFonts", []):
                descriptor = descendant.get_object()["/FontDescriptor"].get_object()
                if "/FontFile2" in descriptor:
                    programs[descriptor.raw_get("/FontFile2").idnum] = descriptor["/FontFile2"].get_data()
    return list(programs.values())


def glyph_bytes(program):
    """Size of the outlines in a TrueType font program, 0 if it is not one."""
    return sum(t[3] for t in tables(program) if t[0] == b"glyf") if program[:4] == b"\0\1\0\0" else 0


def checksum(data):
    data += b"\0" * (-len(data) % 4)
    return sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF


def checksums_match(program):
    """Whether every table checksum and the one of the whole file are right."""
    for tag, expected, offset, length in tables(program):
        table = program[offset:offset + length]
        if checksum(table[:8] + b"\0" * 4 + table[12:] if tag == b"head" else table) != expected:
            return False
    return checksum(program) == 0xB1B0AFBA


def pixels(path):
    out = subprocess.run(["pdftoppm", "-gray", "-r", "150", path], capture_output=True, check=True).stdout
    return out.split(b"\n", 3)[3]


def differing(path, reference):
    """Share of the reference's dark pixels that clearly differ: 0 is identical, 1 or more a missing text."""
    a, b = pixels(path), pixels(reference)
    return sum(abs(x - y) > 64 for x, y in zip(a, b)) / sum(y < 128 for y in b)


def main():
    c = Checker("pdf_fonts")
    work = tempfile.mkdtemp(prefix="zwk_fonts_")
    gtk_init()
    from _driver import WebKitEngine

    with open(FONT, "rb") as f:
        sfnt = f.read()
    for kind, wrap in (("ttf", bytes), ("woff", woff)):
        for name, data in (("plain", sfnt), ("whole", no_subsetting(sfnt)), ("broken", broken_math(sfnt))):
            with open(os.path.join(work, f"{name}.{kind}"), "wb") as f:
                f.write(wrap(data))
    for name, fixture in (("plain", "dejavu-sans"), ("whole", "dejavu-sans-no-subsetting")):
        shutil.copy(os.path.join(FIXTURES, fixture + ".woff2"), os.path.join(work, name + ".woff2"))

    def render(name, body, family=None, source=None):
        face = f"@font-face{{font-family:T;src:url({source})}}" if source else ""
        html = write(os.path.join(work, name + ".html"),
                     f"<meta charset=utf-8><style>{face}body{{font:24px {family or "T,'Droid Sans Fallback'"}}}</style><p>{body}</p>")
        out = os.path.join(work, name + ".pdf")
        WebKitEngine().render(html, out)
        return out

    one = render("one", "a", family="'DejaVu Sans'")
    size = os.path.getsize(one)
    c.check("one letter of a system font makes a small PDF", size < 30_000, f"{size} bytes")
    cjk = render("cjk", "漢字", family="'Droid Sans Fallback'")
    size = os.path.getsize(cjk)
    c.check("two characters of a CJK font make a small PDF", size < 30_000 and "漢字" in pdf_text(cjk),
            f"{size} bytes of a {os.path.getsize(CJK)} byte font, text {pdf_text(cjk).strip()!r}")

    expected = render("whole_ttf", TEXT, source="whole.ttf")
    c.check("ttf: a font that forbids subsetting is embedded whole", embedded(expected) == [no_subsetting(sfnt)],
            f"{[len(p) for p in embedded(expected)]} of {len(sfnt)}")
    for name in ("plain.ttf", "broken.ttf", "plain.woff", "whole.woff", "broken.woff", "plain.woff2", "whole.woff2"):
        out = render(name.replace(".", "_"), TEXT, source=name)
        fonts = embedded(out)
        # PDF readers cannot read a WOFF file: it must be unpacked if it cannot be subsetted
        c.check(f"{name}: one TrueType font is embedded", [p[:4] for p in fonts] == [b"\0\1\0\0"],
                f"{[p[:4] for p in fonts]}")
        glyphs = [glyph_bytes(p) for p in fonts]
        used = name.startswith("plain")
        c.check(f"{name}: {'only the used' if used else 'all'} glyphs are embedded",
                len(glyphs) == 1 and (glyphs[0] < 12_000 if used else glyphs[0] > 60_000), f"{glyphs} bytes")
        if name in ("whole.woff", "broken.woff", "whole.woff2"):
            c.check(f"{name}: the unpacked font has valid checksums",
                    len(fonts) == 1 and fonts[0][:4] == b"\0\1\0\0" and checksums_match(fonts[0]))
        text = " ".join(pdf_text(out).split())
        c.check(f"{name}: text extracts", text.replace("ﬁ", "fi") == TEXT.replace("ﬁ", "fi"), repr(text))
        share = differing(out, expected)
        c.check(f"{name}: text looks like the whole font's", share <= 0.02, f"{share:.3f}")
    blank = render("blank", "&nbsp;", family="'DejaVu Sans'")
    c.check("the comparison notices missing text", differing(blank, expected) > 0.5)
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
