# Examples

Live examples are maintained as **separate repositories** so you can
see their full run history — baseline state on `main`, scalar-loop's
accepted iteration commits on `feature/demo`, and the `.scalar-loop/`
run artifacts committed in.

## Current examples

- [**mandar-karhade/test-case-tiny-js-bundle**](https://github.com/mandar-karhade/test-case-tiny-js-bundle)
  — a minimal JS project. The demo run shrinks `dist/bundle.js` from
  1492 → 70 characters (-95.31%) across 4 accepted commits, with
  harness integrity enforced on `tests/**`, `build.sh`, and
  `scalar-loop.yaml`.

## Adding a new example

Create a new standalone repo named after **what the project is** (not
after scalar-loop). The repo should have:

1. `main` branch: pristine baseline state of the project, with a
   `scalar-loop.yaml` at the root and a reader-facing README that
   explains the two-branch layout.
2. `feature/demo` branch (or any non-protected branch name): the
   scalar-loop run, including a final commit that force-adds the
   `.scalar-loop/` artifacts (`results.tsv`, `summary.json`,
   `harness.lock`) so readers can inspect the run without re-running.
3. A link back to this scalar-loop repo from the example's README.

Then add it to the list above.
