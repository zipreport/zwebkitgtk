# Mutation (falsifiability) checks

C++ mutations of the fork's own source: each patch under `cpp/` breaks one
behaviour, and the named test module must then fail. A mutation that is not
caught means the suite does not pin that behaviour. `mutations.json` lists the
patches, the test that must catch each, and a note.

Run through `./zwebkitgtk/test.sh --mutations`:

```sh
./zwebkitgtk/test.sh --mutations --list
./zwebkitgtk/test.sh --mutations --check-patches     # host only, no image: do all patches apply?
./zwebkitgtk/test.sh --mutations --with-cpp          # all 12 (hours)
./zwebkitgtk/test.sh --mutations --with-cpp --only cpp-target-page-map
```

`--check-patches` checks this checkout (`WEBPRINT_FORK_SRC` defaults to the
repository root). After a rebase, check the tree `rebase.sh` wrote instead; see
`../README.md`.

`--with-cpp` runs in a `--rm` container of the test image, against the image's
source tree `/src/webkitgtk-<PIN>` and its build tree `/build`. For each entry
it:

1. runs the test unmutated (the baseline; a test that already fails is
   `BASELINE FAIL`, not "caught");
2. applies the patch, rebuilds incrementally (`ninja -C /build -j $JOBS`, default 8);
3. runs the test: exit 1 is caught, exit 0 survived, any other exit code or a
   timeout is `ERROR`;
4. reverse-applies the patch, verifies the revert, rebuilds the clean tree.

Nothing persists into the image. Exit 0 only when every mutation was caught
(`N/N mutations behaved as expected`). Without `--with-cpp` or `--check-patches`
the runner prints `nothing run: pass --with-cpp or --check-patches` and exits 2.

`--skip-baseline` weakens the result: a test that dies with a traceback also
exits 1 and would count as caught. `--allow-survivors` is for exploration.

Run `--check-patches` first. A stale patch otherwise shows up as a failed
mutation hours later.

## Adding an entry

1. Pick a behaviour a test claims to protect.
2. Make the smallest C++ edit that changes it, as a `-p1` patch under `cpp/`.
3. Add it to `mutations.json` with the test that must fail.
4. Run `--only <name>`; the test must fail. If it passes, the test is too weak.
