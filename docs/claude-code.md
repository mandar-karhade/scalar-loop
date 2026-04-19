# Using scalar-loop with Claude Code

scalar-loop ships a thin Claude Code plugin. It adds a `/loop` slash
command and a skill that teaches Claude Code to drive the CLI correctly.
The plugin is a convenience wrapper — the Python CLI still does all the
work. Everything in [docs/preconditions.md](preconditions.md) and
[docs/goodhart.md](goodhart.md) still applies.

## Prerequisites

1. `scalar-loop` CLI installed and on PATH. See the main
   [README.md](../README.md#install) — `uv venv` + `uv pip install -e ".[dev]"`
   from the scalar-loop source repo. Confirm with:
   ```bash
   scalar-loop version    # scalar-loop 0.1.0
   ```
2. Claude Code installed (`claude` on PATH).

## Install the plugin

The plugin lives at [claude-plugin/](../claude-plugin/) in the scalar-loop
source repo. There are two ways to load it:

### Option A — symlink into your Claude Code plugins dir

```bash
# From the scalar-loop source repo
ln -s "$(pwd)/claude-plugin" ~/.claude/plugins/scalar-loop
```

Restart Claude Code. `/loop` should appear in the slash-command menu.

### Option B — copy the contents

```bash
mkdir -p ~/.claude/plugins/scalar-loop
cp -r claude-plugin/. ~/.claude/plugins/scalar-loop/
```

(Symlinking is preferable — when you `git pull` upstream, the plugin
updates with no extra step.)

Confirm the plugin loaded:

```
/help
```

You should see `/loop` listed, and Claude Code will expose the
`scalar-loop` skill when asked about autonomous iteration.

## Conductor vs worker — two Claude roles

scalar-loop uses Claude in two distinct roles during a run. Getting
these straight is the key to understanding what the plugin does and why
`/loop` is not "Claude iterates on the code."

| Role | Who | Job |
|---|---|---|
| **Conductor** | The Claude Code session you're chatting with | Invokes `/loop`, watches the CLI, reads `summary.json` at the end, reports back. Does not make code edits. |
| **Worker** | A separate `claude -p` subprocess, spawned *by* the CLI, one per iteration | Receives a scoped prompt with the goal, current metric, scope globs, sealed files, last 20 commits. Makes edits and exits. Does not commit, does not run verify/guard, does not decide if its change was good. |

The worker is replaceable — swap `agent.command: "claude -p"` in the
YAML for any CLI agent. The Python core doesn't care which model is
working. That's the whole point: the loop's guarantees do not depend on
which model is in the worker slot.

## The `/loop` flow

Once the plugin is installed and the target repo has a `scalar-loop.yaml`:

1. **User types** `/loop` in Claude Code.
2. **Conductor** runs `scalar-loop check` and reads the 7-line report.
3. **If any precondition fails**, the conductor stops and surfaces the
   failures verbatim. It does not attempt to run the loop. (Do not ask
   it to bypass this — there is no bypass flag.)
4. **Otherwise** it runs `scalar-loop run`. This blocks. Progress
   streams to the terminal and is also written to
   `.scalar-loop/results.tsv`. Each iteration:
   - CLI builds a deterministic prompt from the current repo state
   - CLI spawns `claude -p` (the worker) with that prompt
   - Worker makes edits, exits
   - CLI checks scope, checks harness, stages only in-scope files,
     commits, runs verify, runs guard
   - CLI keeps the commit or reverts (stash + `reset --hard HEAD~1`)
   - Decision is logged to `results.tsv`
5. **Termination** happens on max_iterations, plateau, explicit
   give-up from the worker, or hard precondition/harness failure.
6. **Conductor** reads `.scalar-loop/summary.json` and reports:
   termination reason, baseline vs final metric, accepted-iteration
   count, best commit SHA, path to `results.tsv`.

What the conductor does **not** do:

- Narrate "what the agent accomplished" from its own inference — it
  reads the authoritative JSON.
- Invent iteration numbers or metric values.
- Edit sealed files on the worker's behalf.
- Decide when to stop. The Python core decides that.

## Example session

Against the demo project at
[mandar-karhade/test-case-tiny-js-bundle](https://github.com/mandar-karhade/test-case-tiny-js-bundle):

```
user> /loop

assistant> Running scalar-loop check in /home/me/test-case-tiny-js-bundle…
           [PASS] git repository
           [PASS] current branch (on scalar-loop/my-run)
           [PASS] clean working tree
           [PASS] scope matches real files (2 files)
           [PASS] metric command produces number (baseline=1492.0)
           [PASS] guard command passes at baseline
           [PASS] harness sealed files exist
           Baseline: 1492.0. Starting run.

           iter 1: 1492 → 88  ACCEPTED (commit 90e020b, 112.7s)
           iter 2:   88 → 75  ACCEPTED (commit ef6367d, 110.6s)
           iter 3:   75 → 70  ACCEPTED (commit 3f5bba5,  89.2s)
           iter 4: agent give_up ("Read-time policy…")

           Termination: agent_gave_up
           Baseline 1492.0 → Final 70.0  (-95.31%)
           4 accepted commits. Best: 3f5bba5.
           Full log: .scalar-loop/results.tsv
```

You (the user) did not drive any iteration. You did not decide anything
per-iteration. The loop did.

## When Claude Code should *not* run `/loop`

The skill at [claude-plugin/skills/scalar-loop/SKILL.md](../claude-plugin/skills/scalar-loop/SKILL.md)
teaches Claude Code when to decline:

- The user wants a single edit — use Edit directly, not a loop.
- There is no mechanical metric ("make this cleaner" — refuse).
- The target is `main`/`master`/`trunk`/`production` — refuse.
- No `scalar-loop.yaml` exists — help the user draft one, don't
  silently run.
- `scalar-loop check` fails any precondition — surface the report,
  don't try to work around it.

## Configuring the worker

The YAML's `agent:` block controls what the CLI spawns as the worker:

```yaml
agent:
  command: "claude -p"
  timeout_seconds: 1800
```

- `command` — any shell-callable agent that reads a prompt on stdin and
  writes edits to the working tree before exiting. `claude -p` is the
  default.
- `timeout_seconds` — hard timeout on the worker subprocess. Exceed it
  and the iteration is rejected; the loop continues.

Alternative workers:

- `codex` / other CLI agents — change `command` accordingly.
- A shell script wrapper that logs the prompt, post-processes, or
  chooses between models per iteration.
- A fake agent for testing the loop without burning tokens (see
  `tests/test_loop.py` for the protocol).

## Troubleshooting

**"`/loop` doesn't show up in Claude Code"** — the plugin isn't loaded.
Check `ls ~/.claude/plugins/scalar-loop/`. The directory should contain
`.claude-plugin/plugin.json`, `commands/loop.md`, and
`skills/scalar-loop/SKILL.md`. Restart Claude Code after installing.

**"scalar-loop: command not found"** — the CLI isn't on PATH. Activate
the venv first (`source .venv/bin/activate`) or install into a
system-wide Python environment. `/loop` will fail loudly rather than
silently.

**"Preconditions fail at step 3 (clean tree)"** — usually because a
previous run left `dist/` or `.scalar-loop/` around. Add them to
`.gitignore` and commit. See the demo repo's `.gitignore` for a minimal
example.

**"The worker Claude is very slow"** — each iteration spawns a fresh
`claude -p` subprocess. Expect 30s–several minutes per iteration on
real projects. `agent.timeout_seconds` is the hard ceiling.

**"The worker signals give-up with a fabricated reason"** — you saw
this in the bundle-size demo at iter 4. The stated reason is model
output and is untrusted. The loop correctly treats give-up as a
termination signal regardless of the narrative. Read `results.tsv`,
not the agent's explanation.
