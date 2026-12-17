#!/usr/bin/env python3
"""C++ mutation runner: prove the suite would notice a real regression in the fork.

Each entry in ``mutations.json`` names a small patch against the fork's C++
source and the test module that must fail because of it. The runner applies the
patch, rebuilds, runs the test, reverts the patch, verifies the revert and
rebuilds the clean tree. A mutation is *caught* when the test fails and
*survived* when it still passes (the suite does not pin that behaviour).

Run it through ``zwebkitgtk/test.sh --mutations``, inside the test image::

    ./zwebkitgtk/test.sh --mutations --check-patches        # cheap, on the host
    ./zwebkitgtk/test.sh --mutations --with-cpp             # all (hours)
    ./zwebkitgtk/test.sh --mutations --with-cpp --only cpp-target-page-map
    ./zwebkitgtk/test.sh --mutations --list
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
MANIFEST = os.path.join(HERE, "mutations.json")


def load_manifest():
    with open(MANIFEST, encoding="utf-8") as f:
        return json.load(f)["mutations"]


def cpp_config():
    """(source root, build command) for C++ mutations, from the environment."""
    src = os.environ.get("WEBPRINT_FORK_SRC", "")
    build = os.environ.get("WEBPRINT_BUILD_CMD", "")
    missing = [n for n, v in (("WEBPRINT_FORK_SRC", src),
                              ("WEBPRINT_BUILD_CMD", build)) if not v]
    if missing:
        sys.exit("--with-cpp needs " + " and ".join(missing) +
                 " (./zwebkitgtk/test.sh --mutations sets them)")
    if not os.path.isdir(src):
        sys.exit(f"WEBPRINT_FORK_SRC is not a directory: {src}")
    return src, build


def run_build(cmd, timeout):
    proc = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                          timeout=timeout)
    if proc.returncode != 0:
        tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-12:])
        raise SystemExit(f"build failed (rc={proc.returncode}):\n{tail}")


def apply_cpp_patch(src, patch_path, reverse=False, dry_run=False):
    cmd = ["patch", "-p1", "--no-backup-if-mismatch", "-i", patch_path]
    if reverse:
        cmd.append("-R")
    if dry_run:
        cmd.append("--dry-run")
    return subprocess.run(cmd, cwd=src, capture_output=True, text=True)


def run_test(path, python, timeout, extra_env=None):
    """(returncode, output); returncode is None when the test timed out."""
    env = dict(os.environ)
    env.update(extra_env or {})
    try:
        proc = subprocess.run([python, path], cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        return None, f"timed out after {timeout}s\n{e.stdout or ''}"
    return proc.returncode, proc.stdout + proc.stderr


def run_cpp_mutation(entry, args):
    src, build = cpp_config()
    patch_path = os.path.join(HERE, entry["patch"])
    test_path = os.path.join(ROOT, entry["test"])
    if not os.path.exists(patch_path):
        print(f"    missing patch {patch_path}")
        return "failed"
    if not os.path.exists(test_path):
        print(f"    ERROR: test file not found: {test_path}")
        return "error"
    dry = apply_cpp_patch(src, patch_path, dry_run=True)
    if dry.returncode != 0:
        print(f"    patch does not apply cleanly: {dry.stdout.strip()[:160]}")
        return "failed"

    if not args.skip_baseline:
        rc, out = run_test(test_path, args.python, args.timeout, entry.get("env"))
        if rc != 0:
            print(f"    BASELINE FAIL: {entry['test']} does not pass unmutated")
            print("\n".join(out.strip().splitlines()[-8:]))
            return "baseline-fail"

    apply_cpp_patch(src, patch_path)
    try:
        print("    rebuilding with the mutation ...")
        run_build(build, args.build_timeout)
        rc, out = run_test(test_path, args.python, args.timeout, entry.get("env"))
    finally:
        revert = apply_cpp_patch(src, patch_path, reverse=True)
        if revert.returncode != 0:
            raise SystemExit(f"failed to revert {patch_path}: {revert.stdout}")
        check = apply_cpp_patch(src, patch_path, dry_run=True)
        if check.returncode != 0:
            raise SystemExit(f"source tree not restored after {entry['name']}")
        print("    rebuilding clean tree ...")
        run_build(build, args.build_timeout)

    if rc == 1:
        print(f"    caught by {entry['test']}")
        print("\n".join(l for l in out.splitlines() if l.startswith("FAIL"))[:1500])
        return "ok"
    if rc == 0:
        print(f"    SURVIVED: {entry['test']} still passes")
        print("\n".join(out.strip().splitlines()[-6:]))
        return "failed"
    print(f"    ERROR: {entry['test']} exited with {rc}, neither pass nor fail")
    print("\n".join(out.strip().splitlines()[-6:]))
    return "error"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="run_mutations")
    ap.add_argument("--list", action="store_true", help="list mutations and exit")
    ap.add_argument("--only", default=None, help="run one mutation by name")
    ap.add_argument("--python", default=sys.executable, help="interpreter for tests")
    ap.add_argument("--timeout", type=int, default=900, help="per-test timeout (s)")
    ap.add_argument("--allow-survivors", action="store_true",
                    help="exit 0 even when a mutation is not caught")
    ap.add_argument("--skip-baseline", action="store_true",
                    help="do not first confirm the test passes unmutated; this "
                         "weakens the result, since a test that crashes with a "
                         "traceback also exits 1 and then counts as 'caught'")
    ap.add_argument("--with-cpp", action="store_true",
                    help="apply each patch, rebuild, test, revert, rebuild; needs "
                         "WEBPRINT_FORK_SRC and WEBPRINT_BUILD_CMD")
    ap.add_argument("--build-timeout", type=int, default=7200,
                    help="per-rebuild timeout for --with-cpp (s)")
    ap.add_argument("--check-patches", action="store_true",
                    help="only verify that every C++ mutation patch still applies "
                         "(cheap; catches stale patches without a rebuild)")
    args = ap.parse_args(argv)

    entries = load_manifest()
    if args.only:
        entries = [e for e in entries if e["name"] == args.only]
        if not entries:
            sys.exit(f"no mutation named {args.only!r}")

    if args.list:
        for e in entries:
            print(f"{e['name']:38s} {e['test']}")
            if e.get("note"):
                print(f"    {e['note']}")
        return 0

    if args.check_patches:
        src = os.environ.get("WEBPRINT_FORK_SRC", "")
        if not src or not os.path.isdir(src):
            sys.exit("--check-patches needs WEBPRINT_FORK_SRC (a source tree)")
        stale = []
        for e in entries:
            patch_path = os.path.join(HERE, e["patch"])
            result = apply_cpp_patch(src, patch_path, dry_run=True)
            status = "applies" if result.returncode == 0 else "STALE"
            print(f"{status:8s} {e['name']}")
            if result.returncode != 0:
                stale.append(e["name"])
        if stale:
            print(f"\n{len(stale)} stale patch(es): regenerate them against the current tree")
            return 1
        print("\nall C++ mutation patches apply")
        return 0

    if not args.with_cpp:
        print("nothing run: pass --with-cpp or --check-patches")
        return 2

    results = []
    for e in entries:
        print(f"\n=== {e['name']} (rebuild) ===")
        print(f"    {e['file']}: {e.get('note', '')}")
        results.append((e["name"], run_cpp_mutation(e, args)))

    print("\n================ MUTATION SUMMARY ================")
    for name, status in results:
        print(f"{status.upper():14s} {name}")
    bad = [r for r in results if r[1] != "ok"]
    waived = [r for r in bad if r[1] == "failed"] if args.allow_survivors else []
    if len(bad) > len(waived):
        print(f"\n{len(bad)} mutation(s) not caught or not run: the tests do not pin that behaviour")
        return 1
    print(f"\n{len(results) - len(bad)}/{len(results)} mutations behaved as expected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
