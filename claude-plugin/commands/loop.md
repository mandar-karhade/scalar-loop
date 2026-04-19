---
name: loop
description: Run the scalar-loop iteration engine against the current repo. Requires a scalar-loop.yaml at the repo root and the `scalar-loop` CLI on PATH. Not all control flow happens in prompts — the Python core enforces scope, harness integrity, verify/guard decisions, and commits.
---

# /loop

Run the scalar-loop iteration engine against the current repository.

## What this command does

1. Invokes `scalar-loop check` to confirm preconditions.
2. If preconditions pass, invokes `scalar-loop run`.
3. The Python core drives the loop. Each iteration, it calls out to an
   agent (you, via `claude -p`) with a scoped prompt, then deterministically
   verifies, guards, commits, or reverts. You do not control any of the
   verify/guard/commit/revert logic. That's the point.
4. The loop stops at `max_iterations`, on plateau (`plateau_patience`
   iterations without an accepted change), on give-up signal, or on hard
   precondition/harness failure.

## Arguments

- `$ARGUMENTS` (optional): extra flags to pass through to `scalar-loop`
  (for example `--config custom-config.yaml`).

## Prerequisites

Before running this command, ensure:

- `scalar-loop` CLI is installed and on PATH. See the main README for
  install instructions — not yet on PyPI, install from source with
  `git clone https://github.com/mandar-karhade/scalar-loop` then
  `uv pip install -e .`.
- A `scalar-loop.yaml` file exists at the repo root (or point to it via
  `--config`).
- You are on a feature branch, not `main`/`master`/`trunk`/`production`.
- The working tree is clean.
- The metric command and guard command both run to completion at baseline.

## Steps

1. Run `scalar-loop check $ARGUMENTS` and read the report.
2. If any precondition failed, stop and show the user what to fix. Do NOT
   attempt to run the loop.
3. Otherwise, run `scalar-loop run $ARGUMENTS`. This will block while the
   loop executes; progress is streamed to the terminal and full state is
   written to `.scalar-loop/results.tsv` and `.scalar-loop/summary.json`.
4. When the run ends, read `.scalar-loop/summary.json` and summarize:
   - Termination reason
   - Baseline vs final metric (absolute + percent change)
   - Count of accepted iterations
   - Pointer to `.scalar-loop/results.tsv` for details

## Important: what you (the agent) do NOT do here

- You do not decide when to keep or revert a change.
- You do not decide when to stop iterating.
- You do not edit the sealed files (verify script, tests, package manifest).
  They are hash-pinned; tampering is detected and the iteration discarded.
- You do not summarize "what you accomplished" based on your own narration.
  Read `summary.json` for the authoritative result.

## Run the command now

```bash
scalar-loop check $ARGUMENTS
```

If that succeeds, then:

```bash
scalar-loop run $ARGUMENTS
```
