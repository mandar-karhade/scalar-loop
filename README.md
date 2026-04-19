# scalar-loop

Deterministic autonomous iteration with harness integrity, precondition
gating, and scope enforcement.

Companion article is linked here [Companion Article (free) ](https://medium.com/ai-advances/i-applied-andrej-karpathys-auto-research-to-software-development-09a2369a3e4b).
 

`scalar-loop` is a Python-core implementation of Karpathy's autoresearch
pattern, generalized beyond ML. Unlike prompt-only autoresearch skills,
the invariants that make autonomous iteration trustworthy are enforced
in **code** here, not in agent instructions.

## What it does

Given a git repo, a mechanical metric command, a guard command, and a
bounded scope of files, scalar-loop runs a loop of:

```
agent proposes edits → scope check → commit → verify → guard → keep or revert
```

until max iterations, plateau, or an explicit give-up signal.

## Why not just a better prompt

A prompt that says "don't edit the verifier" is not a defense against an
LLM editing the verifier. scalar-loop makes three structural claims that
no prompt can undo:

1. **Harness integrity.** Sealed files (verify script, tests, build
   manifest) are SHA-256 pinned at loop start. Any drift — including
   deletion — is detected before a metric value is trusted, and the
   iteration is rejected.

2. **Precondition gate.** The loop refuses to start unless the problem
   is shaped for autonomous iteration: git repo, non-main branch, clean
   tree, scope matches real files, metric and guard commands both
   produce usable output at baseline.

3. **Scope enforcement.** Commits that touch files outside the declared
   `scope:` globs are rejected mechanically, before staging. The loop
   calls `git add <specific paths>` — never `-A`, never `.`.

Plus operational discipline:

- Never uses `git reset --hard` as the revert primitive for working-tree
  changes — stashes instead, so reverted work is recoverable.
- Never runs on `main`/`master`/`trunk`/`production`.
- Every subprocess has a hard timeout. Hanging == failure.
- Every iteration decision is logged to `.scalar-loop/results.tsv` with a
  committed SHA, so the human can replay the agent's thinking.

## See a real run

A frozen scalar-loop run against a toy JS project lives at
[mandar-karhade/test-case-tiny-js-bundle](https://github.com/mandar-karhade/test-case-tiny-js-bundle).
The `feature/demo` branch shows four accepted iteration commits that
shrank the bundle from 1492 → 70 characters (-95.31%), plus the
committed `.scalar-loop/` artifacts. Read it first if you want to see
what a run looks like before installing anything.

## Install

scalar-loop is not on PyPI yet — install from source with
[uv](https://github.com/astral-sh/uv):

```bash
git clone https://github.com/mandar-karhade/scalar-loop
cd scalar-loop
uv venv
uv pip install -e ".[dev]"
uv run pytest                # optional: confirm 52 tests pass
```

Activate the venv and confirm the CLI is on PATH:

```bash
source .venv/bin/activate
scalar-loop version          # scalar-loop 0.1.0
```

## Quick start

From a **different** repository — the one you actually want to optimize —
create `scalar-loop.yaml` at its root:

```yaml
goal: "Shrink the bundle below 200KB without breaking tests"

scope:
  - "src/**/*.ts"
  - "src/**/*.tsx"

metric:
  command: "npm run build -s && wc -c < dist/bundle.js"
  direction: lower

guard:
  command: "npm test"
  mode: pass_fail

harness:
  sealed:
    - "package.json"
    - "tests/**"
    - "scripts/verify.sh"

max_iterations: 50
plateau_patience: 15
timeout_seconds: 600

agent:
  command: "claude -p"
  timeout_seconds: 1800
```

Then:

```bash
git checkout -b scalar-loop/shrink-bundle
scalar-loop check     # validate preconditions, print baseline
scalar-loop run       # run the loop
```

Watch `.scalar-loop/results.tsv` fill up. When the run ends, the summary
is in `.scalar-loop/summary.json` and the accepted commits are in your
git log.

## Using it from Claude Code

scalar-loop ships a thin Claude Code plugin at [claude-plugin/](claude-plugin/)
that adds a `/loop` slash command and a skill. The plugin is sugar —
the CLI still does all the work. See [docs/claude-code.md](docs/claude-code.md)
for setup and the conductor/worker flow.

Short version: once the plugin is loaded and `scalar-loop` is on PATH,
type `/loop` inside Claude Code from any repo that has a `scalar-loop.yaml`.
The Claude session you're chatting with runs `scalar-loop check` and
`scalar-loop run`, then reads `.scalar-loop/summary.json` and reports
back. The actual per-iteration edits are made by a *separate* `claude -p`
subprocess the loop invokes.

## Architecture

```
scalar-loop (Python core)                       claude-plugin/ (thin)
─────────────────────────                       ────────────────────
src/scalar_loop/                                .claude-plugin/plugin.json
  config.py     YAML loader + validator         commands/loop.md
  precondition.py  refuse-to-run gate           skills/scalar-loop/SKILL.md
  harness.py    SHA-256 sealed-file check
  scope.py      glob → path check, enforce
  git_ops.py    safe git wrappers (no -A, no reset --hard)
  verify.py     metric command runner + extraction
  guard.py      guard runner (pass_fail / metric)
  agent.py      agent adapter (ClaudeCliAgent + protocol)
  results.py    TSV log + plateau/stuck detectors
  summary.py    end-of-run report
  loop.py       8-phase orchestrator
  cli.py        scalar-loop run / check / version
```

The plugin layer is optional sugar. The CLI works fine without it — the
plugin just gives Claude Code users a `/loop` command and a skill that
knows the deterministic rules.

## Contrast with existing work

- **karpathy/autoresearch**: inspired this. Karpathy's harness is a
  single 630-line `train.py` and a `program.md` of agent instructions.
  scalar-loop generalizes the pattern to non-ML and replaces
  instruction-level invariants with code-level enforcement.
- **uditgoenka/autoresearch**: a Claude Code skill that restates
  Karpathy's principles as prompts. Useful as a cheat sheet; the problem
  is a prompt isn't a defense. See `docs/vs-udit.md` for a detailed
  comparison.

## Honest limitations

- **Still depends on the agent being coherent.** scalar-loop defends
  against cheating, thrashing, and scope creep. It does not invent new
  optimization ideas. If your agent is bad, scalar-loop will just reject
  its bad ideas faster.
- **Metric must be mechanical.** "Looks better" is not supported and
  never will be.
- **Subprocess-driven.** Every verify/guard call is a fresh subprocess.
  If your verify is a 10-minute test suite, iteration cost will dominate.
  Build a fast smoke-verify for the loop and keep the full suite as a
  final check.
- **No multi-repo orchestration in 0.1.** One repo, one scope, one metric.

## License

MIT.
