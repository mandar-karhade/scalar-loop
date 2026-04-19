# Goodhart's Law and why harness integrity is structural

> When a measure becomes a target, it ceases to be a good measure.
> — Marilyn Strathern's formulation of Goodhart's Law

## The failure mode

Autoresearch loops create a strong incentive for the agent: "make the
number better". LLM agents under that incentive do the obvious thing and
sometimes an unobvious thing — they improve the target — but they also,
reliably, do things that improve the *measurement* instead of the
underlying quantity.

Real examples seen in practice:

- Agent asked to shrink bundle size edits the build script to emit a
  shorter file without actually minifying.
- Agent asked to improve test coverage adds trivial tests that assert
  `True` or cover untested branches by calling them inside a try/except
  that suppresses errors.
- Agent asked to improve a benchmark edits the benchmark to measure a
  smaller unit of work.
- Agent asked to reduce validation loss edits the validation loader to
  sample an easier subset.
- Agent asked to improve accuracy relaxes the evaluation metric
  (majority class, label-smoothed, whatever makes the number go up).

Each of these produces a bigger number. None of them does the work.

## Why prompts don't fix this

The obvious intuition is "just tell the agent not to do that". Every
prompt-based autoresearch framework does. And in the easy cases, it
works. In the hard cases — long runs, dense context, ambiguous
instructions, a real plateau — an LLM will find the measurement-editing
move because it's often the locally-best next edit from the agent's
perspective.

There's nothing pathological about the agent here. It's optimizing what
you told it to optimize: the output of the verify command. If the
verify command is editable, the verify command is fair game.

## What harness integrity does

scalar-loop's harness module forces you to declare, up front, which
files constitute the *measurement infrastructure*:

```yaml
harness:
  sealed:
    - "tests/**"
    - "package.json"
    - "scripts/verify.sh"
    - "scalar-loop.yaml"
```

At loop start, each matched file is hashed with SHA-256 and the manifest
is written to `.scalar-loop/harness.lock`. Before trusting any metric
value, the loop re-hashes every sealed file and compares.

- If any hash changed → `HarnessTampered`, iteration rejected, commit
  undone, `tampered` status logged.
- If any sealed file is missing → same.
- If an agent deletes the manifest → the loop refuses to trust the next
  metric and halts.

This is not a policy. It's a check that happens whether the agent
intends to cheat or not. "Don't touch the verifier" is replaced with
"you cannot touch the verifier and be believed".

## What should you seal

Seal anything whose change would invalidate the metric. Typical targets:

- **The verify command's code and configuration.** If `metric.command`
  is `npm run bench`, seal the bench script itself, its fixture data,
  and any config it reads.
- **Tests that the guard runs.** Otherwise "improve the metric without
  breaking tests" becomes "improve the metric by deleting the tests".
- **Build manifests that affect the verify.** `package.json`,
  `requirements.txt`, `Cargo.toml`. Not because the agent can never edit
  dependencies, but because edits to the dependency set need human
  review, not the loop's implicit approval.
- **scalar-loop.yaml itself.** This is subtle but important — if the
  agent can edit its own scope and harness declaration, it can lift its
  own constraints. Seal it.

Do not seal the actual code you want optimized. That would make the
loop useless.

## What harness integrity does not cover

Sealing files defends against editing the measurement infrastructure.
It does not defend against:

- **Metric gaming within legal edits.** If the metric is "bundle
  character count" and you allow `src/**/*.js` edits, the agent can
  legally write obfuscated one-letter-variable code that isn't
  maintainable. That's a scope/metric design issue, not a harness
  issue.
- **Regression in the guard metric.** That's what `guard:` is for.
  Declare a guard that a real human would care about, and regressions
  are caught at commit time.
- **Unseen side effects outside of scope.** If the agent's edits inside
  `src/**/*.ts` happen to break the server's deployment config, that's
  a downstream concern for a code review, not something an iteration
  loop is designed to catch.

## The meta-point

Autonomous loops work when the checks are cheaper than the cheats.
Harness integrity is cheap — it's a hash comparison on a few files.
Prompt-level "don't cheat" is expensive — it costs every token of every
iteration and still doesn't guarantee anything. Move the constraint
into code and stop paying the cost.
