#!/usr/bin/env python3
"""webkit_print_operation_print() writes the PDF and leaves the recent-files list alone (#40)."""
import os
import pathlib
import resource
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import Checker, gtk_init, pdf_text, write  # noqa: E402

WORK = os.path.realpath(tempfile.mkdtemp(prefix="print-recent-"))
RECENT = os.path.join(WORK, "data", "recently-used.xbel")
SAVE_MS = 700  # GTK saves the list 250 ms after a change

LIST = f"""<?xml version="1.0" encoding="UTF-8"?>
<xbel version="1.0" xmlns:bookmark="http://www.freedesktop.org/standards/desktop-bookmarks" xmlns:mime="http://www.freedesktop.org/standards/shared-mime-info">
  <bookmark href="file://{WORK}/letter.txt" added="2026-12-20T10:00:00Z" modified="2026-12-20T10:00:00Z" visited="2026-12-20T10:00:00Z"><info><metadata owner="http://freedesktop.org"><mime:mime-type type="text/plain"/><bookmark:applications><bookmark:application name="writer" exec="&apos;writer %u&apos;" modified="2026-12-20T10:00:00Z" count="1"/></bookmark:applications></metadata></info></bookmark>
</xbel>
"""


def main():
    # GLib reads the data directory once: set it before the first use.
    os.environ["XDG_DATA_HOME"] = os.path.dirname(RECENT)
    os.mkdir(os.path.dirname(RECENT))
    c = Checker("prints and the recent-files list")
    if not gtk_init():
        c.skip("prints and the recent-files list", "no display")
        return c.done()
    from _driver import WebKitEngine
    from gi.repository import GLib, Gtk, WebKit

    def wait(ms=SAVE_MS):
        loop = GLib.MainLoop()
        GLib.timeout_add(ms, loop.quit)
        loop.run()

    def state():
        st = os.stat(RECENT)
        with open(RECENT, encoding="utf-8") as f:
            return st.st_ino, st.st_mtime_ns, f.read()

    write(os.path.join(WORK, "letter.txt"), "x")
    long_doc = write(os.path.join(WORK, "long.html"), "<p>Long document</p>" + "<p>line</p>" * 3000)
    short_doc = write(os.path.join(WORK, "short.html"), "<p>Short document</p>")
    engine = WebKitEngine()

    for name in (None, "print-test"):
        if name:
            GLib.set_prgname(name)
        label = f"program name {name}" if name else "no program name"
        write(RECENT, LIST)
        wait()  # let GTK read the new file
        before = state()
        out = os.path.join(WORK, f"{name} a&b é.pdf")
        for _ in range(2):
            engine.render(short_doc, out)
            wait()
        c.check(f"{label}: the PDF is written", "Short document" in pdf_text(out))
        c.check(f"{label}: the list is not saved", state() == before, state()[2][-300:])

    # The control: GTK does save the list here when the program itself adds a file.
    Gtk.RecentManager.get_default().add_item(pathlib.Path(out).as_uri())
    wait()
    c.check("control: a file added by the program is saved with the old entry",
            "letter.txt" in state()[2] and ".pdf" in state()[2])

    def print_to(uri):
        settings = Gtk.PrintSettings()
        settings.set(Gtk.PRINT_SETTINGS_PRINTER, GLib.dgettext("gtk40", "Print to File"))
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, uri)
        op = WebKit.PrintOperation.new(engine._view)
        op.set_print_settings(settings)
        signals = []
        loop = GLib.MainLoop()
        op.connect("failed", lambda _op, error: signals.append(f"failed: {bool(error.message)}"))
        op.connect("finished", lambda _op: signals.append("finished") or loop.quit())
        timer = GLib.timeout_add_seconds(30, loop.quit)
        op.print_()
        if "finished" not in signals:
            loop.run()
        wait(300)  # a signal emitted twice would show
        if "finished" in signals:
            GLib.source_remove(timer)
        return signals

    # Over an existing, larger file: no rest of the old file may stay.
    out = os.path.join(WORK, "replaced.pdf")
    engine.render(long_doc, out)
    large = os.path.getsize(out)
    engine.render(short_doc, os.path.join(WORK, "other.pdf"))
    signals = print_to(pathlib.Path(out).as_uri())
    with open(out, "rb") as f:
        data = f.read()
    c.check("an existing file is replaced", signals == ["finished"] and len(data) < large
            and data.startswith(b"%PDF") and data.rstrip().endswith(b"%%EOF")
            and "Short document" in pdf_text(out), f"{signals} {large} -> {len(data)}")

    for label, path in (("a missing directory", os.path.join(WORK, "missing", "x.pdf")), ("a directory", WORK)):
        signals = print_to(pathlib.Path(path).as_uri())
        c.check(f"{label}: failed, then finished", signals == ["failed: True", "finished"], f"{signals}")
    signals = print_to(pathlib.Path(out).as_uri())
    c.check("the next print works", signals == ["finished"], f"{signals}")

    # A write that fails after the file was opened, as on a full disk.
    limits = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (1000, limits[1]))
    try:
        signals = print_to(pathlib.Path(WORK, "limited.pdf").as_uri())
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, limits)
    c.check("a write error: failed, then finished", signals == ["failed: True", "finished"], f"{signals}")

    # Without an output URI, GTK chooses the file from the directory and the name.
    settings = Gtk.PrintSettings()
    settings.set(Gtk.PRINT_SETTINGS_PRINTER, GLib.dgettext("gtk40", "Print to File"))
    settings.set(Gtk.PRINT_SETTINGS_OUTPUT_DIR, WORK)
    settings.set(Gtk.PRINT_SETTINGS_OUTPUT_BASENAME, "by-name")
    op = WebKit.PrintOperation.new(engine._view)
    op.set_print_settings(settings)
    loop = GLib.MainLoop()
    op.connect("finished", lambda _op: loop.quit())
    GLib.timeout_add_seconds(10, loop.quit)
    op.print_()
    loop.run()
    c.check("a print without an output URI is written", "Short document" in pdf_text(os.path.join(WORK, "by-name.pdf")))

    # One operation printed again from its failed signal, before the first print has finished.
    retry = os.path.join(WORK, "retry.pdf")
    op = WebKit.PrintOperation.new(engine._view)
    signals = []
    loop = GLib.MainLoop()

    def set_uri(path):
        settings = Gtk.PrintSettings()
        settings.set(Gtk.PRINT_SETTINGS_PRINTER, GLib.dgettext("gtk40", "Print to File"))
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, pathlib.Path(path).as_uri())
        op.set_print_settings(settings)

    def on_failed(_op, _error):
        signals.append("failed")
        if signals.count("failed") == 1:
            set_uri(retry)
            op.print_()

    def on_finished(_op):
        signals.append("finished")
        if signals.count("finished") == 2:
            loop.quit()

    op.connect("failed", on_failed)
    op.connect("finished", on_finished)
    GLib.timeout_add_seconds(10, loop.quit)
    set_uri(os.path.join(WORK, "missing", "x.pdf"))
    op.print_()
    loop.run()
    c.check("printed again from the failed signal", signals == ["failed", "finished", "finished"]
            and "Short document" in pdf_text(retry), f"{signals}")
    engine.close()
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
