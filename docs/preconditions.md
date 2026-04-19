# Preconditions

scalar-loop refuses to run unless every precondition below holds. Each is
named in the `scalar-loop check` output; each failure is explicit.

The goal is to fail loudly *before* the first agent invocation, not
silently thrash through 50 iterations with a broken setup.

## 1. Git repository

**Check**: `git rev-parse --is-inside-work-tree` returns `true`.

**Why**: every revert primitive scalar-loop uses is a git operation. No
git, no loop.

**Fix**: `git init`.

---

## 2. Current branch is not protected

**Check**: current branch is not one of `main`, `master`, `trunk`,
`production`, `prod` (case-insensitive).

**Why**: autonomous iteration creates and reverts commits. Running it on
a shared mainline branch is how you get force-pushes to `main` at 3am.
scalar-loop treats this as so obviously wrong that it's a hard stop, not
a warning.

**Fix**: `git checkout -b scalar-loop/<slug>`.

---

## 3. Clean working tree

**Check**: `git status --porcelain` produces no output.

**Why**: if you start with uncommitted changes, scalar-loop cannot
distinguish "changes I made this iteration" from "changes that were
already there". Scope enforcement would either let pre-existing
violations through or refuse every iteration.

**Fix**: commit, stash, or discard the current changes, then re-run.

---

## 4. Scope matches real files

**Check**: the declared `scope:` globs, expanded at the repo root, match
at least one regular file.

**Why**: a scope that matches zero files is always a config mistake —
either wrong CWD or wrong glob. Silently accepting it would let the
agent touch nothing and "converge" immediately.

**Fix**: check your working directory, or run `ls` against the pattern
to see what it resolves to.

---

## 5. Metric command produces a number

**Check**: run `metric.command` with the configured timeout. It must
exit 0 and stdout must contain at least one numeric token (or match
`extract_pattern` if provided).

**Why**: this is simultaneously a liveness check on the verifier AND the
establishment of the baseline value. If the verifier doesn't work at
baseline, no iteration can be evaluated.

**Fix**: run the exact command by hand and confirm it prints a number.
If it prints "42 bytes", that's fine — the last numeric token is used
unless you specify `extract_pattern`. If you want to lock onto a
specific token, use:

```yaml
metric:
  command: "..."
  direction: lower
  extract_pattern: "size=([0-9]+)"
```

---

## 6. Guard command passes at baseline

**Check**:
- `mode: pass_fail` — guard command must exit 0 at baseline.
- `mode: metric` — guard command must exit 0 AND produce a number at
  baseline (stored as the guard baseline for regression detection).

**Why**: if the guard is already failing before any iteration, it's
either broken or the project is already in a regression state. Either
way, the loop has no way to tell real regressions from pre-existing
ones.

**Fix**: make the guard pass at baseline. If you think it's broken,
fix it. If the project genuinely is in a regression state, the
iteration loop is not the right tool to fix it — do that by hand first.

---

## 7. Harness sealed files exist

**Check** (only if `harness.sealed` is declared): every pattern in
`harness.sealed` expands to at least one real file.

**Why**: a sealed pattern that matches nothing silently weakens the
harness. If you told scalar-loop to seal `tests/**` but the tests
directory doesn't exist, that's a surprise the loop shouldn't paper
over.

**Fix**: make sure the files exist, or remove the pattern.

---

## What happens on failure

- `scalar-loop check` prints a report with one line per precondition and
  exits 1 if any failed.
- `scalar-loop run` runs the same check internally and refuses to enter
  the loop if any precondition fails — but still writes the report so
  you can see what's wrong.

There is no bypass flag. If you find yourself wanting one, the right
answer is almost always to fix the underlying problem, not skip the
check.
