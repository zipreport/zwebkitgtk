"""Shared helpers for the ZWebKitGTK test suite."""
import os
import subprocess
import sys

MM2PT = 72.0 / 25.4


def gtk_init():
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    Gtk.init()
    return Gtk


def pdf_text(path):
    try:
        return subprocess.run(["pdftotext", path, "-"], capture_output=True,
                              text=True, timeout=30).stdout
    except Exception:  # noqa: BLE001
        return ""


def pdf_page_texts(path):
    return [p for p in pdf_text(path).split("\f") if p.strip()]


def pdf_pages(path):
    from pypdf import PdfReader
    return len(PdfReader(path).pages)


def mediabox_mm(path, i=0):
    from pypdf import PdfReader
    page = PdfReader(path).pages[i]
    return (float(page.mediabox.width) * 25.4 / 72.0,
            float(page.mediabox.height) * 25.4 / 72.0)


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


class Checker:
    """Collect PASS/FAIL/SKIP results and return a process exit code."""

    def __init__(self, name):
        self.name = name
        self.results = []
        self.skips = []

    def check(self, label, ok, detail=""):
        self.results.append((label, bool(ok)))
        print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"  [{detail}]" if detail else ""))
        return bool(ok)

    def skip(self, label, reason):
        # In CI, an unexpected skip is a failure. Two categories are allowed:
        # environment-limited bwrap/namespace cases, and skips that name a
        # documented limitation ("known limitation: ..."), which stay visible in
        # the output instead of silently passing.
        known = reason.startswith("known limitation:")
        if os.environ.get("WEBPRINT_STRICT_TESTS") == "1" and not known \
                and "bwrap" not in reason and "namespace" not in reason:
            self.results.append((label, False))
            print(f"FAIL  {label}  [unexpected skip: {reason}]")
            return
        self.skips.append(label)
        print(f"SKIP  {label}  [{reason}]")

    def done(self):
        passed = sum(1 for _, ok in self.results if ok)
        total = len(self.results)
        tail = f", {len(self.skips)} skipped" if self.skips else ""
        print(f"\n{self.name}: {passed}/{total} passed{tail}")
        rc = 0 if passed == total else 1
        # GTK/WebKit teardown on the process-global default context can
        # segfault after the results are printed; exit immediately so the exit
        # code reflects the checks, not a teardown crash.
        sys.stdout.flush()
        sys.stderr.flush()
        # Coverage measurement: flush and save explicitly, then hard-exit as
        # usual (GTK teardown would crash and lose the data).
        if os.environ.get("WEBPRINT_COVERAGE") == "1":
            try:
                import coverage
                collector = coverage.Coverage.current()
                if collector:
                    collector.stop()
                    collector.save()
            except Exception:  # noqa: BLE001 - measurement must never fail a test
                pass
        os._exit(rc)
