"""Minimal PyGObject driver: load a file in a WebKit 6.0 view and print it to PDF.

Public API is what the ported tests call: WebKitEngine/WebKitSession, RenderError.
"""
import os
import pathlib
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("WebKit", "6.0")
from gi.repository import GLib, Gtk, WebKit  # noqa: E402

Gtk.init()

_GRACE_MS = 300  # WebKit fires failure callbacks before the termination signal


class RenderError(RuntimeError):
    pass


class RenderCrash(RuntimeError):
    """The web process died. Not a RenderError: test_css_fuzz must see it as a bug."""


class WebKitEngine:
    def __init__(self, js=False, timeout=60, sandbox_paths=(), grant=True):
        self._timeout = timeout
        # A fresh context per engine: each context has its own web process, spawned
        # at the first load with the environment of that moment. The tests set
        # WEBPRINT_TARGET_PAGES_FILE / WEBPRINT_FOOTNOTE_DUMP just before
        # constructing an engine, so sharing a context would leak stale dumps.
        self._context = WebKit.WebContext()
        # Under WebKit's sandbox the web process writes only to granted paths, and
        # grants must precede its first spawn: grant the dump directories and
        # sandbox_paths now. With the sandbox off they change nothing.
        if grant:
            dirs = [os.path.dirname(os.path.abspath(os.environ[k]))
                    for k in ("WEBPRINT_TARGET_PAGES_FILE", "WEBPRINT_FOOTNOTE_DUMP")
                    if os.environ.get(k)]
            for d in dict.fromkeys(dirs + [os.path.abspath(p) for p in sandbox_paths]):
                self._context.add_path_to_sandbox(d, False)
        settings = WebKit.Settings()
        settings.set_enable_javascript(js)
        self._view = WebKit.WebView(settings=settings, web_context=self._context)
        self._view.connect("load-changed", self._on_load_changed)
        self._view.connect("load-failed", self._on_load_failed)
        self._view.connect("web-process-terminated", self._on_terminated)
        self._window = Gtk.Window()
        self._window.set_child(self._view)
        self._window.set_default_size(1024, 768)
        self._window.present()
        self._st = None
        self._loop = None
        self._loaded = False

    # -- view signals (act only while a call is running) ----------------------
    def _on_load_changed(self, _view, event):
        if self._st is not None and event == WebKit.LoadEvent.FINISHED:
            self._st["loaded"] = True
            self._loop.quit()

    def _on_load_failed(self, _view, _event, uri, error):
        if self._st is not None:
            self._st["load_error"] = f"{uri}: {error.message}"
            self._grace()
        # Handled: stop WebKit's default handler from loading its error page into
        # the view, which would cancel or replace the next render's load (#9).
        return True

    def _on_terminated(self, _view, reason):
        if self._st is not None and reason != WebKit.WebProcessTerminationReason.TERMINATED_BY_API:
            self._st["crashed"] = True
            self._loop.quit()

    def _grace(self):
        """Quit the current call's loop shortly, once; bound to this call."""
        st, loop = self._st, self._loop
        if st["grace"] is not None:
            return

        def fire():
            st["grace"] = None
            if self._st is st:
                loop.quit()
            return False

        st["grace"] = GLib.timeout_add(_GRACE_MS, fire)

    # -- helpers ---------------------------------------------------------------
    def _begin(self, timeout):
        self._st = {"loaded": False, "load_error": None, "crashed": False,
                    "timed_out": False, "error": None, "done": False, "grace": None}
        self._loop = GLib.MainLoop()
        self._deadline = time.monotonic() + (timeout if timeout is not None else self._timeout)

    def _run(self):
        """Run the main loop until it quits or the deadline passes."""
        st = self._st
        left = self._deadline - time.monotonic()

        def on_timeout():
            st["timed_out"] = True
            self._view.terminate_web_process()
            self._loop.quit()
            return False

        timer = GLib.timeout_add(max(1, int(left * 1000)), on_timeout)
        try:
            self._loop.run()
        finally:
            if not st["timed_out"]:
                GLib.source_remove(timer)

    def _end(self):
        st, self._st = self._st, None
        if st is not None and st["grace"] is not None:
            GLib.source_remove(st["grace"])
            st["grace"] = None

    def _check_crash(self):
        if self._st["crashed"]:
            self._end()
            raise RenderCrash("web process terminated")

    # -- API -------------------------------------------------------------------
    def render(self, html_path, out_pdf, timeout=None, page_size=None,
               measure_only=False, target_pages_file=None, print_scale=None):
        self._remove(out_pdf)
        self._loaded = False
        self._begin(timeout)
        try:
            self._view.load_uri(pathlib.Path(html_path).resolve().as_uri())
            st = self._st
            while not (st["loaded"] or st["load_error"] or st["crashed"] or st["timed_out"]):
                self._run()
            if st["crashed"]:
                raise RenderCrash("web process terminated during load")
            if st["timed_out"]:
                raise RenderError("load timed out")
            if st["load_error"]:
                raise RenderError(st["load_error"])
            self._loaded = True
            self._print(out_pdf, page_size, measure_only, target_pages_file, print_scale)
        finally:
            self._end()

    def print_loaded(self, out_pdf, timeout=None, page_size=None,
                     measure_only=False, target_pages_file=None, print_scale=None):
        """Print the document the last render loaded, without reloading it."""
        if not self._loaded:
            raise RenderError("nothing is loaded")
        self._remove(out_pdf)
        self._begin(timeout)
        try:
            self._print(out_pdf, page_size, measure_only, target_pages_file, print_scale)
        finally:
            self._end()

    def _print(self, out_pdf, page_size, measure_only, target_pages_file, print_scale=None):
        st = self._st
        out_pdf = os.path.abspath(out_pdf)
        settings = Gtk.PrintSettings()
        # GTK names its file printer with a translated string.
        settings.set(Gtk.PRINT_SETTINGS_PRINTER, GLib.dgettext("gtk40", "Print to File"))
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, pathlib.Path(out_pdf).as_uri())
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_FILE_FORMAT, "pdf")
        # With the setting on, the fork replaces the job's page setup with the
        # document's @page size, so an explicit page_size needs it off.
        settings.set_bool("zwebkit-css-page-size", page_size is None)
        settings.set_bool("zwebkit-target-pages-only", measure_only)
        if target_pages_file:
            settings.set("zwebkit-target-pages-file", os.fspath(target_pages_file))
        if print_scale is not None:
            settings.set_scale(print_scale)  # percent, as GtkPrintSettings stores it
        op = WebKit.PrintOperation.new(self._view)
        op.set_print_settings(settings)
        if page_size is not None:
            w, h = page_size
            setup = Gtk.PageSetup()
            setup.set_paper_size(Gtk.PaperSize.new_custom(f"custom_{w}x{h}", f"custom_{w}x{h}",
                                                         w, h, Gtk.Unit.MM))
            op.set_page_setup(setup)

        def on_failed(_op, error):
            st["error"] = error.message
            self._grace()

        def on_finished(_op):
            st["done"] = True
            if os.path.exists(out_pdf) and os.path.getsize(out_pdf) and not st["error"]:
                self._loop.quit()
            else:
                self._grace()

        handlers = [op.connect("failed", on_failed), op.connect("finished", on_finished)]
        try:
            op.print_()  # may iterate the main loop (printer enumeration)
            if (not st["done"] or st["grace"] is not None) and not st["crashed"]:
                self._run()
        finally:
            for h in handlers:
                op.disconnect(h)
        self._check_crash()
        if st["timed_out"]:
            self._remove(out_pdf)
            raise RenderError("print timed out")
        if st["error"]:
            self._remove(out_pdf)
            raise RenderError(st["error"])
        if not os.path.exists(out_pdf) or not os.path.getsize(out_pdf):
            self._remove(out_pdf)
            raise RenderError("no PDF produced")

    @staticmethod
    def _remove(path):
        try:
            os.remove(path)
        except OSError:
            pass

    def close(self):
        if self._window is not None:
            self._window.destroy()
        self._view = self._window = self._context = None


WebKitSession = WebKitEngine
