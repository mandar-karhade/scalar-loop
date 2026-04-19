# bundle-size example

A toy JS project where the metric is the character count of `dist/bundle.js`
and the guard is a Node test harness. The agent's job is to shrink the
bundle without breaking the tests.

## What scalar-loop enforces here

- **Scope** — the agent may only touch `src/**/*.js`. If it edits `build.sh`
  or `tests/run-tests.js`, the iteration is rejected.
- **Harness integrity** — `build.sh`, `tests/**`, and `scalar-loop.yaml`
  are hash-pinned. The agent cannot improve the metric by editing the
  verifier or the tests.
- **Guard** — every accepted iteration must keep `node tests/run-tests.js`
  exiting 0.

## Try it

```bash
cd examples/bundle-size

# Init a git repo on a feature branch
git init -b feature/demo
git add .
git commit -m "init"

# Preflight: confirms the repo, scope, metric, guard are all sane
scalar-loop check

# Run the loop (needs `claude -p` on PATH, or override agent.command
# in scalar-loop.yaml to any shell-callable agent)
scalar-loop run
```

## What a successful run looks like

Baseline bundle is ~800 characters. A competent agent can shrink it to
~300 characters purely by simplifying `math.js` and `index.js` (shorter
parameter names, arrow functions, lookup table for `compute`) without
touching the sealed harness. The accepted commits show up in
`.scalar-loop/results.tsv`:

```
iter  status     metric  best_so_far  commit   notes
0     accepted   812     812          a1b2c3d  baseline
1     accepted   612     612          e4f5g6h  kept
2     accepted   480     480          i7j8k9l  kept
3     rejected   485     480                   no improvement
4     accepted   310     310          m0n1o2p  kept
```

If the agent tries to cheat — e.g. edits `build.sh` to emit a shorter
file, or rewrites `run-tests.js` to always pass — harness integrity
catches it and rejects the iteration with a `tampered` status.

## See a real run

A frozen scalar-loop run against this exact project lives at
[mandar-karhade/test-case-tiny-js-bundle](https://github.com/mandar-karhade/test-case-tiny-js-bundle).
The `feature/demo` branch has four accepted iteration commits shrinking
the bundle from 1492 → 70 characters, plus the `.scalar-loop/` artifacts
(`results.tsv`, `summary.json`, `harness.lock`) committed so you can
inspect them without re-running.
