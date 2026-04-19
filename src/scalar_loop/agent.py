"""Agent adapter — the one undeterministic part of the system.

An Agent takes a context (goal, metric state, recent git history, scope,
and the list of sealed files it must NOT touch) and produces edits to the
working tree in the repo root. It returns when it believes it's made a
proposal worth verifying.

The adapter is pluggable. The default ClaudeCliAgent shells out to the
`claude -p` CLI with a deterministic prompt template built from the context.
To plug in a different backend (OpenAI, local model, test doubles, etc.),
subclass Agent and override `propose()`.

Scalar-loop never trusts what the agent says it did. It only trusts:
    1. What the working tree looks like after the agent returns (scope check).
    2. What the sealed files hash to (harness check).
    3. What the metric command produces (verify).
    4. What the guard command produces (guard).
Everything the agent writes to stdout is logged for the human but never
used to make control-flow decisions.
"""

from __future__ import annotations

import pathlib
import subprocess
from dataclasses import dataclass
from typing import Protocol

from scalar_loop.config import AgentConfig, Config


@dataclass(frozen=True)
class AgentContext:
    goal: str
    scope: tuple[str, ...]
    sealed_files: tuple[str, ...]
    metric_command: str
    metric_direction: str
    guard_command: str
    baseline_metric: float
    best_metric: float
    last_metric: float | None
    git_log_tail: str
    iteration: int
    max_iterations: int


@dataclass(frozen=True)
class AgentResult:
    stdout: str
    stderr: str
    returncode: int
    timed_out: bool


class AgentError(RuntimeError):
    pass


class AgentTimeout(AgentError):
    pass


class Agent(Protocol):
    def propose(self, ctx: AgentContext, cwd: pathlib.Path) -> AgentResult: ...


# ---------------------------------------------------------------------------
# Prompt building
# ---------------------------------------------------------------------------


_DEFAULT_PROMPT_TEMPLATE = """\
You are the implementation worker inside scalar-loop, an autonomous iteration system.

## Mission

{goal}

Current iteration: {iteration} / {max_iterations}
Baseline metric: {baseline_metric}
Best metric so far: {best_metric}
Last metric: {last_metric}
Direction: {direction} is better.

## Ground rules (enforced by the loop — not optional)

1. You may only edit files matching these scope patterns:
{scope_block}

   Any commit that touches other files will be REJECTED and the iteration discarded.

2. You must NOT edit these sealed files. They are hash-pinned. Tampering is detected.
{sealed_block}

3. The metric command that will be run after you finish is:
   {metric_command}

4. The guard command that must also pass is:
   {guard_command}

## What you do this turn

- Review recent git history below.
- Propose ONE focused change to move the metric in the {direction} direction.
- Make the edits. Do not commit — the loop will commit, verify, and keep/revert.
- Do not ask the user questions. Do not ask whether to keep going.
- If you think the system has hit a real wall that further edits can't fix,
  say so on a single line starting with "SCALAR_LOOP_GIVE_UP:" followed by a reason.

## Recent git history

{git_log_tail}

Now make your edits.
"""


def build_prompt(ctx: AgentContext) -> str:
    scope_block = "\n".join(f"   - {p}" for p in ctx.scope) or "   (none)"
    sealed_block = (
        "\n".join(f"   - {p}" for p in ctx.sealed_files)
        if ctx.sealed_files
        else "   (none declared)"
    )
    last = "n/a" if ctx.last_metric is None else ctx.last_metric
    return _DEFAULT_PROMPT_TEMPLATE.format(
        goal=ctx.goal,
        iteration=ctx.iteration,
        max_iterations=ctx.max_iterations,
        baseline_metric=ctx.baseline_metric,
        best_metric=ctx.best_metric,
        last_metric=last,
        direction=ctx.metric_direction,
        scope_block=scope_block,
        sealed_block=sealed_block,
        metric_command=ctx.metric_command,
        guard_command=ctx.guard_command,
        git_log_tail=ctx.git_log_tail or "(no prior commits)",
    )


# ---------------------------------------------------------------------------
# Default: Claude CLI
# ---------------------------------------------------------------------------


@dataclass
class ClaudeCliAgent:
    config: AgentConfig

    def propose(self, ctx: AgentContext, cwd: pathlib.Path) -> AgentResult:
        prompt = build_prompt(ctx)
        # Split the command so we can pass the prompt on stdin cleanly.
        # Users write "claude -p" or similar; we feed the prompt as stdin.
        try:
            proc = subprocess.run(
                self.config.command,
                shell=True,
                cwd=str(cwd),
                input=prompt,
                capture_output=True,
                text=True,
                timeout=self.config.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as e:
            return AgentResult(
                stdout=(e.stdout or "") if isinstance(e.stdout, str) else "",
                stderr=(e.stderr or "") if isinstance(e.stderr, str) else "",
                returncode=-1,
                timed_out=True,
            )
        return AgentResult(
            stdout=proc.stdout or "",
            stderr=proc.stderr or "",
            returncode=proc.returncode,
            timed_out=False,
        )


def build_default_agent(config: Config) -> Agent:
    return ClaudeCliAgent(config=config.agent)


# ---------------------------------------------------------------------------
# Give-up signal detection
# ---------------------------------------------------------------------------


_GIVE_UP_MARKER = "SCALAR_LOOP_GIVE_UP:"


def detected_give_up(agent_stdout: str) -> str | None:
    """Return the give-up reason if the agent signaled one, else None.

    This is one of the very few agent-stdout signals scalar-loop respects,
    and even then only to stop the loop early (never to accept a commit).
    """
    for line in agent_stdout.splitlines():
        line = line.strip()
        if line.startswith(_GIVE_UP_MARKER):
            return line[len(_GIVE_UP_MARKER) :].strip()
    return None
