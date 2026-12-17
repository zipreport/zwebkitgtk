#!/usr/bin/env python3
"""Run the whole ZWebKitGTK test suite.

Each test module is executed in its own process (so a renderer crash or a hung
GTK main loop cannot take down the run) and its exit code is aggregated.

Run it through ``zwebkitgtk/test.sh``, which sets the WebKit 6.0 typelib/lib
paths and xvfb in the test image.
"""
import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE


def discover():
    mods = []
    for path in sorted(glob.glob(os.path.join(HERE, "*", "test_*.py"))):
        mods.append(path)
    return mods


def main():
    mods = discover()
    if not mods:
        print("no tests found")
        return 1
    failed = []
    for path in mods:
        rel = os.path.relpath(path, ROOT)
        print(f"\n===== {rel} =====")
        rc = subprocess.run([sys.executable, path], cwd=ROOT).returncode
        if rc != 0:
            failed.append(rel)
    print("\n================ SUMMARY ================")
    for path in mods:
        rel = os.path.relpath(path, ROOT)
        print(f"{'FAIL' if rel in failed else 'PASS'}  {rel}")
    print(f"\n{len(mods) - len(failed)}/{len(mods)} test modules passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
