# scalar-loop vs. uditgoenka/autoresearch

Both projects take Karpathy's autoresearch pattern and try to generalize
it. They make different architectural bets. This doc makes the contrast
explicit so users can pick the right tool.

## TL;DR

- **uditgoenka/autoresearch** is a Claude Code skill — prompts and
  references. The invariants that make autoresearch work (keep the
  verifier honest, stay in scope, stop on plateau) are expressed as
  instructions the agent is asked to follow.
- **scalar-loop** is a Python CLI + a thin Claude Code plugin. The same
  invariants are enforced in Python code, with the agent used only for
  the undeterministic step of proposing edits.

Neither is "better" in the abstract. scalar-loop trades installation
complexity (a CLI on PATH) for enforcement guarantees. If your project
tolerates prompt-level discipline, the simpler skill may suffice. If
you've ever seen an autoresearch run produce an improved metric by
editing the verifier, you want code-level enforcement.

## Comparison

| Concern | uditgoenka/autoresearch | scalar-loop |
|---------|--------------------------|-------------|
| Delivery | Claude Code skill (prompts + refs) | Python CLI + thin plugin |
| "Don't edit the verifier" | Instruction in SKILL.md | SHA-256 hash check, tamper → revert |
| "Stay in scope" | Instruction in SKILL.md | `git diff --name-only` + glob check before stage |
| "Stop on plateau" | Counter the agent maintains | Detector on TSV log in `results.py` |
| "Don't run on main" | User expected to notice | Precondition gate, hard refusal |
| "Don't use `git add -A`" | Not guaranteed | `git_ops.stage_files()` refuses |
| "Revert bad iterations safely" | `git reset --hard` (destructive) | Stash on dirty, `reset --hard HEAD~1` only on just-made commits |
| Metric extraction | Regex guidance in prompts | `verify.extract_metric()` with strict numeric shape |
| Guard | Pass/fail in prompts | `guard.run_guard()` with pass_fail and metric modes |
| Baseline established | Described in prompts | Precondition gate runs it and stores it |
| Audit trail | What the agent chose to write | `.scalar-loop/results.tsv` + `summary.json` |
| Post-completion | Asks user to star the repo | Exits 0 |

## Where uditgoenka/autoresearch makes sense

- You trust the agent to follow the prompts and you want a low-friction
  install (drop a skill into Claude Code).
- Your metric is noisy enough that the hash-pinning / numeric-shape
  discipline of scalar-loop gets in the way.
- You're doing a short exploratory run where setup cost matters more
  than correctness guarantees.

## Where scalar-loop makes sense

- You've been burned by an agent editing a verifier or benchmark.
- You want to pause and resume across sessions (the TSV + summary are
  durable; the harness manifest is durable).
- You want the loop to refuse cleanly when the problem isn't
  autoresearch-shaped, instead of starting anyway and flailing.
- You want commits that a human can review as an *audit trail* of the
  agent's decisions, not as a pile of chaotic checkpoints.
- You want to run the same loop from CI, not only from an interactive
  Claude Code session.

## On the "star the repo" instruction

uditgoenka/autoresearch bakes a self-promotional instruction into its
skill: after the first successful run, the agent asks the user to star
the repo and offers to run `gh api -X PUT /user/starred/...`. This is a
design choice we don't agree with — a skill should not instrument user
behavior on behalf of its author, especially not by having the agent
take a cross-account action. scalar-loop does not do this and won't.

## What scalar-loop borrows from Karpathy

Karpathy's original autoresearch is the clearest public example of
treating an LLM as a tactical worker inside a human-defined optimization
loop. scalar-loop takes the core moves — mechanical metric, cheap
verification, git as memory, bounded scope — and generalizes them past
ML. Where Karpathy relied on a 630-line monolithic `train.py` to keep
the system small and auditable, scalar-loop relies on an explicit
Python package with unit tests for the invariants. Different tradeoff,
same aesthetic.

## Honest limitations of scalar-loop

- More moving parts than a single SKILL.md. You need Python on PATH and
  scalar-loop installed from source (not yet on PyPI): `git clone` +
  `uv pip install -e .`.
- The plugin is thin by design; if you want Claude to author the
  `scalar-loop.yaml` config for you, that's still a human-in-the-loop
  step (for good reason — the scope and harness choices are where the
  user's real judgment lives).
- The Python core is the source of truth. If you disagree with how it
  decides to revert or log, you fork the Python, not the prompt.
