#!/usr/bin/env python3
"""Robustness tests for the fork's CSS text: malformed paged-media CSS.

Two properties:

1. **No crash, no hang.** Randomly mutated `@page` selectors, margin at-rule
   names and declaration values must either render or raise a clean
   ``RenderError``. A segfault, an unhandled exception, or a render that never
   finishes is a failure. The RNG is seeded, so a failure is reproducible.

2. **No invalid acceptance.** A curated set of *invalid* constructs must be
   dropped by the parser: their marker text must not reach the page, while a
   valid sibling box still paints. This is the cheap in-repo stand-in for a
   parser conformance corpus.
"""
import os
import random
import string
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from _common import Checker, gtk_init, pdf_page_texts, write  # noqa: E402

SEED = 20261113
ITERATIONS = 24
RENDER_TIMEOUT = 30

PAGE_TEMPLATE = """<!doctype html><html><head><meta charset="utf-8"><style>
@page {
  size: A5; margin: 16mm;
  __RULES__
}
body { font-family: sans-serif; font-size: 10pt }
</style></head><body><p>Body text for the fuzz document.</p></body></html>"""

VALID_SIBLING = '@top-center { content: "OK"; }'


def anb_pieces(rng):
    """Random An+B-ish strings: some valid, most not."""
    numbers = ["0", "1", "2", "3", "-1", "-2", "10", "01", "1.5", "2px", "", " "]
    nd = rng.choice(["n", "N", "-n", "+n", "n-", "n+"])
    choice = rng.random()
    if choice < 0.45:
        a = rng.choice(numbers)
        b = rng.choice(["", "+1", "-1", "+ 1", "+1x", "+0"])
        expr = f"{a}{nd}{b}"
    elif choice < 0.7:
        expr = rng.choice(numbers)
    else:
        expr = "".join(rng.choice("0123456789n+-.x ()") for _ in range(rng.randint(1, 8)))
    return expr.strip()


def mutate_name(rng, name):
    """Near-miss margin at-rule name (edit distance 1-2)."""
    op = rng.random()
    i = rng.randrange(len(name))
    if op < 0.4:
        return name[:i] + name[i + 1:]
    if op < 0.7:
        return name[:i] + rng.choice(string.ascii_lowercase + "-") + name[i:]
    return name[:i] + rng.choice(string.ascii_lowercase) + name[i + 1:]


def mutate_value(rng, value):
    op = rng.random()
    if op < 0.3:                      # unbalanced quote / paren
        return value + rng.choice(['"', ")", "(", "'", '" "'])
    if op < 0.55:                     # random tokens from the CSS alphabet
        alphabet = 'abc{}();:"\'\\,/ 0123456789-+*#%'
        return "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 14)))
    if op < 0.75:                     # escapes / unicode / control-ish bytes
        return rng.choice(["\\", "\\0", "\u00a0", "\u202e", "\ufeff", "\\2014 ",
                           "''", '""'])
    if op < 0.9:                      # functional notation with junk inside
        fn = rng.choice(["counter", "string", "element", "var", "target-counter",
                         "attr", "url"])
        inner = "".join(rng.choice("abc() ,-\"'0123456789") for _ in range(rng.randint(0, 8)))
        return f"{fn}({inner})"
    return value.replace('"', "")


INVALID_CASES = [
    # (css inside @page, marker that must NOT paint, label)
    ('@top-leftt { content: "XX"; }', "XX", "unknown margin at-rule name"),
    ('@topleft { content: "XX"; }', "XX", "margin at-rule missing hyphen"),
    ('@top-left corner { content: "XX"; }', "XX", "margin at-rule with a stray ident"),
    ('@top-left, @top-right { content: "XX"; }', "XX", "margin at-rule list"),
]

INVALID_SELECTORS = [
    ("@page :nth(2px) { @top-left { content: \"XX\"; } }", "XX", ":nth with a dimension"),
    ("@page :nth() { @top-left { content: \"XX\"; } }", "XX", ":nth without arguments"),
    ("@page :nth(1x) { @top-left { content: \"XX\"; } }", "XX", ":nth with junk suffix"),
    ("@page :first() { @top-left { content: \"XX\"; } }", "XX", ":first with arguments"),
    ("@page 1 { @top-left { content: \"XX\"; } }", "XX", "numeric page selector"),
    ('@page "report" { @top-left { content: "XX"; } }', "XX", "quoted page name"),
]


def build(rules):
    return PAGE_TEMPLATE.replace("__RULES__", VALID_SIBLING + "\n  " + rules)


def main():
    gtk_init()
    from _driver import RenderError, WebKitEngine

    work = tempfile.mkdtemp(prefix="wp_fuzz_")
    c = Checker("css_fuzz")
    rng = random.Random(SEED)
    engine = WebKitEngine(timeout=RENDER_TIMEOUT)

    # --- 1. curated invalid corpus: parse, but never paint -------------------
    for i, (css, marker, label) in enumerate(INVALID_CASES + INVALID_SELECTORS):
        html = write(os.path.join(work, f"inv{i}.html"), build(css))
        out = os.path.join(work, f"inv{i}.pdf")
        try:
            engine.render(html, out)
            text = " ".join(pdf_page_texts(out))
            c.check(f"invalid css rejected: {label}", marker not in text,
                    f"{marker} painted")
            c.check(f"valid sibling still paints: {label}", "OK" in text)
        except RenderError as e:
            c.check(f"invalid css rejected: {label}", True, f"RenderError: {e}")
            c.check(f"valid sibling still paints: {label}", False,
                    "render aborted instead of dropping the rule")

    # --- 2. random mutation: never crash, never hang -------------------------
    names = ["top-left", "top-center", "top-right", "bottom-left",
             "bottom-center", "bottom-right", "left-top", "left-middle",
             "left-bottom", "right-top", "right-middle", "right-bottom",
             "top-left-corner", "top-right-corner",
             "bottom-left-corner", "bottom-right-corner"]
    crashes = hangs = 0
    slowest = 0.0
    for i in range(ITERATIONS):
        style = rng.random()
        if style < 0.35:
            rule = f"@{mutate_name(rng, rng.choice(names))} {{ content: \"ZZ\"; }}"
        elif style < 0.6:
            rule = (f"@top-left {{ content: \"{mutate_value(rng, 'ZZ')}\"; }}")
        elif style < 0.8:
            rule = f"@page :nth({anb_pieces(rng)}) {{ @top-left {{ content: \"ZZ\"; }} }}"
        else:
            rule = (f"@top-left {{ {rng.choice(['content', 'font-family', 'width', 'margin'])}: "
                    f"{mutate_value(rng, 'ZZ')}; }}")
        html = write(os.path.join(work, f"fz{i}.html"), build(rule))
        out = os.path.join(work, f"fz{i}.pdf")
        started = time.perf_counter()
        try:
            engine.render(html, out)
            produced = os.path.exists(out) and len(pdf_page_texts(out)) >= 1
            ok = produced
            detail = f"rule={rule[:70]!r}"
        except RenderError as e:
            elapsed = time.perf_counter() - started
            ok = elapsed < RENDER_TIMEOUT
            detail = f"clean RenderError after {elapsed:.1f}s: {e}"
        except Exception as e:  # noqa: BLE001 - any other exception is a bug
            crashes += 1
            ok = False
            detail = f"{type(e).__name__}: {e}"
        elapsed = time.perf_counter() - started
        slowest = max(slowest, elapsed)
        if elapsed >= RENDER_TIMEOUT:
            hangs += 1
        if not ok:
            c.check(f"fuzz case {i} is handled", False, detail)

    c.check("random css mutations never crash the renderer", crashes == 0,
            f"{crashes} unexpected exception(s)")
    c.check("random css mutations never hang", hangs == 0,
            f"slowest render {slowest:.1f}s / {RENDER_TIMEOUT}s")

    # --- 3. valid input is deterministic across renders -----------------------
    stable = write(os.path.join(work, "stable.html"), build(
        '@top-left { content: "S1"; } @top-right { content: string(t); }'))
    a, b = os.path.join(work, "s1.pdf"), os.path.join(work, "s2.pdf")
    engine.render(stable, a)
    engine.render(stable, b)
    ta, tb = pdf_page_texts(a), pdf_page_texts(b)
    c.check("repeated render is deterministic", ta == tb and len(ta) >= 1,
            f"{len(ta)} vs {len(tb)} pages")

    return c.done()


if __name__ == "__main__":
    sys.exit(main())
