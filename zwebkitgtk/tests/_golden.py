"""Golden-fingerprint helpers for render tests.

WebKit output is deterministic for a given binary, but byte-identical PDFs are
not a useful baseline: timestamps, object ordering and font subsetting differ
between builds. Instead we rasterise a page, downsample it to an ink grid and
compare that against a checked-in baseline. A layout, colour or visibility
regression moves ink between cells and fails the comparison; antialiasing noise
stays inside the per-cell tolerance.

Baselines live in ``tests/fixtures/golden/<name>.txt`` (text, so a regression
shows up as a reviewable diff). Regenerate them with::

    WEBPRINT_UPDATE_GOLDEN=1 python3 tests/render/test_golden.py
"""
import os
import subprocess
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
GOLDEN_DIR = os.path.join(os.path.dirname(__file__), "fixtures", "golden")

GRID = 24  # cells per side
DEFAULT_DPI = 40


def _parse_ppm(path):
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(b"P6"):
        raise ValueError("not a binary PPM")
    # Header: magic, width, height, maxval — comments are allowed before maxval.
    fields, pos = [], 2
    while len(fields) < 3:
        while pos < len(data) and data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b"#":
            pos = data.index(b"\n", pos) + 1
            continue
        end = pos
        while end < len(data) and not data[end:end + 1].isspace():
            end += 1
        fields.append(int(data[pos:end]))
        pos = end
    width, height, _ = fields
    pos += 1  # single whitespace byte before the raster
    return width, height, data[pos:]


def rasterize(pdf_path, page=1, dpi=DEFAULT_DPI):
    """Return (width, height, rgb bytes) for one page, via pdftoppm."""
    work = tempfile.mkdtemp(prefix="wpgolden_")
    prefix = os.path.join(work, "page")
    subprocess.run(
        ["pdftoppm", "-r", str(dpi), "-f", str(page), "-l", str(page),
         "-singlefile", pdf_path, prefix],
        check=True, timeout=120, capture_output=True)
    return _parse_ppm(prefix + ".ppm")


def fingerprint(pdf_path, page=1, dpi=DEFAULT_DPI, grid=GRID):
    """Ink grid (darkness 0-255, row-major) for one page.

    Ink, not colour, keeps the baseline readable and tolerant of AA while still
    detecting "box stopped painting", "text moved to another band", "footnote
    spilled into the body" and similar.
    """
    width, height, pixels = rasterize(pdf_path, page, dpi)
    rows = []
    for gy in range(grid):
        row = []
        y0 = gy * height // grid
        y1 = max(y0 + 1, (gy + 1) * height // grid)
        for gx in range(grid):
            x0 = gx * width // grid
            x1 = max(x0 + 1, (gx + 1) * width // grid)
            total = count = 0
            for y in range(y0, y1):
                base = y * width
                for x in range(x0, x1):
                    i = (base + x) * 3
                    luma = (pixels[i] * 299 + pixels[i + 1] * 587 + pixels[i + 2] * 114) // 1000
                    total += 255 - luma
                    count += 1
            row.append(total // max(1, count))
        rows.append(row)
    return rows


def _format(rows):
    return "\n".join("".join(f"{v:02x}" for v in row) for row in rows)


def _parse(text):
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        rows.append([int(line[i:i + 2], 16) for i in range(0, len(line), 2)])
    return rows


def baseline_path(name):
    return os.path.join(GOLDEN_DIR, name + ".txt")


def compare(expected, actual):
    """(max cell delta, mean delta, (row, col, expected, actual)) of the worst cell."""
    worst = (0, 0, 0, 0)
    total = 0
    cells = 0
    for y, (erow, arow) in enumerate(zip(expected, actual)):
        for x, (e, a) in enumerate(zip(erow, arow)):
            delta = abs(e - a)
            total += delta
            cells += 1
            if delta > worst[0]:
                worst = (delta, y, x, a)
    mean = total / max(1, cells)
    return worst[0], mean, (worst[1], worst[2], expected[worst[1]][worst[2]], worst[3])


def check_golden(checker, label, pdf_path, page, name,
                 max_cell=40, max_mean=6):
    """Compare one page against its baseline (or write it when updating)."""
    actual = fingerprint(pdf_path, page)
    path = baseline_path(name)
    update = os.environ.get("WEBPRINT_UPDATE_GOLDEN") == "1"
    if update:
        os.makedirs(GOLDEN_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"# golden {name} page={page} grid={GRID}\n")
            f.write(_format(actual) + "\n")
        return checker.check(label, True, f"baseline written to {path}")
    if not os.path.exists(path):
        return checker.check(label, False, f"missing baseline {path}; "
                                          "run WEBPRINT_UPDATE_GOLDEN=1")
    with open(path, "r", encoding="utf-8") as f:
        expected = _parse(f.read())
    if len(expected) != len(actual) or len(expected[0]) != len(actual[0]):
        return checker.check(label, False, "baseline grid shape changed")
    max_delta, mean_delta, worst = compare(expected, actual)
    ok = max_delta <= max_cell and mean_delta <= max_mean
    return checker.check(label, ok,
                         f"max={max_delta} mean={mean_delta:.1f} worst={worst}")
