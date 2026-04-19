"""Main orchestrator — the deterministic iteration engine.

Phase order for each iteration:

  1. Pre-check       harness intact, working tree clean (starts clean).
  2. Agent propose   agent runs in the repo, edits files, returns.
  3. Harness check   re-hash sealed files; any drift -> tampered, revert.
  4. Scope check     diff vs HEAD; any out-of-scope path -> rejected, revert.
  5. Commit          stage only in-scope files, commit with iteration message.
  6. Verify          run metric command; compare vs best-so-far.
  7. Guard           run guard; pass_fail must pass, metric must not regress.
  8. Decide          accepted / rejected; if rejected, undo the commit.

All state transitions are logged to .scalar-loop/results.tsv. The only
agent signal respected is the explicit give-up marker; agent narration
in stdout is never used for decisions.
"""

from __future__ import annotations

import pathlib
import time
from dataclasses import dataclass

from scalar_loop import git_ops, harness, scope as scope_mod, verify, guard as guard_mod
from scalar_loop.agent import (
    Agent,
    AgentContext,
    build_default_agent,
    build_prompt,
    detected_give_up,
)
from scalar_loop.config import Config
from scalar_loop.precondition import run_preconditions
from scalar_loop.results import IterationRecord, ResultsLog
from scalar_loop.summary import build_summary, render_summary, write_summary_json


@dataclass
class LoopOutcome:
    termination_reason: str
    accepted: int
    total: int
    baseline_metric: float | None
    final_metric: float | None


def run(
    config: Config,
    repo_root: pathlib.Path,
    agent: Agent | None = None,
    log_fn=print,
) -> LoopOutcome:
    """Execute the scalar-loop against repo_root using config.

    Returns a LoopOutcome describing why the loop stopped and where it landed.
    Never raises for normal failure modes; termination is always via an
    outcome record.
    """
    repo_root = repo_root.resolve()

    # ----- Phase 0: preconditions -----
    log_fn("scalar-loop: checking preconditions...")
    report = run_preconditions(config, repo_root)
    log_fn(report.render())
    if not report.ok:
        return LoopOutcome(
            termination_reason="precondition_failed",
            accepted=0,
            total=0,
            baseline_metric=report.baseline_metric,
            final_metric=None,
        )

    baseline_metric = report.baseline_metric
    assert baseline_metric is not None  # guaranteed by precondition report.ok
    baseline_guard = report.baseline_guard_metric

    # ----- Seal the harness -----
    if config.harness.sealed:
        try:
            manifest = harness.seal(repo_root, config.harness.sealed)
            log_fn(f"scalar-loop: sealed {len(manifest.files)} file(s).")
        except harness.HarnessError as e:
            log_fn(f"scalar-loop: could not seal harness: {e}")
            return LoopOutcome(
                termination_reason="harness_seal_failed",
                accepted=0,
                total=0,
                baseline_metric=baseline_metric,
                final_metric=None,
            )
    else:
        manifest = None

    # ----- Results log -----
    results = ResultsLog.open_or_create(repo_root)

    # Record baseline as iteration 0 (accepted, HEAD)
    best_metric = baseline_metric
    try:
        baseline_commit = git_ops.head_sha(repo_root)
    except git_ops.GitError:
        baseline_commit = ""
    results.append(
        IterationRecord(
            iter=0,
            status="accepted",
            metric=baseline_metric,
            guard_metric=baseline_guard,
            best_so_far=best_metric,
            commit=baseline_commit,
            notes="baseline",
        )
    )
    log_fn(f"scalar-loop: baseline metric = {baseline_metric}")

    # ----- Agent -----
    if agent is None:
        agent = build_default_agent(config)

    last_metric: float | None = None
    termination_reason = "max_iterations_reached"

    # ----- Main loop -----
    for i in range(1, config.max_iterations + 1):
        log_fn(f"\nscalar-loop: ===== iteration {i}/{config.max_iterations} =====")

        # --- Phase 1: pre-check (harness intact, tree clean) ---
        if manifest is not None:
            try:
                harness.verify_integrity(repo_root, manifest)
            except harness.HarnessTampered as e:
                # Mid-run tamper outside of an agent turn is not expected;
                # log and halt so a human can investigate.
                log_fn(f"scalar-loop: HARNESS TAMPER before iteration: {e}")
                results.append(
                    IterationRecord(
                        iter=i, status="tampered", metric=None, guard_metric=None,
                        best_so_far=best_metric, commit="", notes=str(e),
                    )
                )
                termination_reason = "harness_tamper_halt"
                break

        if not git_ops.is_clean(repo_root):
            # Someone (or a prior crash) left dirt behind. Revert so the
            # agent gets a clean starting point.
            log_fn("scalar-loop: working tree not clean at iter start — reverting")
            git_ops.safe_revert(repo_root, reason=f"pre-iter-{i} cleanup")

        head_before = git_ops.head_sha(repo_root)

        # --- Phase 2: agent propose ---
        git_tail = git_ops.git_log_oneline(repo_root, n=20)
        ctx = AgentContext(
            goal=config.goal,
            scope=config.scope,
            sealed_files=tuple(f.path for f in manifest.files) if manifest else (),
            metric_command=config.metric.command,
            metric_direction=config.metric.direction,
            guard_command=config.guard.command,
            baseline_metric=baseline_metric,
            best_metric=best_metric,
            last_metric=last_metric,
            git_log_tail=git_tail,
            iteration=i,
            max_iterations=config.max_iterations,
        )
        t0 = time.time()
        agent_result = agent.propose(ctx, repo_root)
        t_agent = time.time() - t0
        log_fn(f"scalar-loop: agent returned in {t_agent:.1f}s (rc={agent_result.returncode})")

        # Explicit give-up signal
        give_up = detected_give_up(agent_result.stdout)
        if give_up:
            log_fn(f"scalar-loop: agent signaled give-up: {give_up}")
            results.append(
                IterationRecord(
                    iter=i, status="skipped", metric=None, guard_metric=None,
                    best_so_far=best_metric, commit="", notes=f"give_up: {give_up}",
                )
            )
            termination_reason = f"agent_gave_up: {give_up}"
            break

        # --- Phase 3: harness integrity after agent turn ---
        if manifest is not None:
            try:
                harness.verify_integrity(repo_root, manifest)
            except harness.HarnessTampered as e:
                log_fn(f"scalar-loop: tampered sealed file(s) — rejecting iteration")
                git_ops.safe_revert(repo_root, reason=f"iter-{i} tamper")
                results.append(
                    IterationRecord(
                        iter=i, status="tampered", metric=None, guard_metric=None,
                        best_so_far=best_metric, commit="", notes=str(e),
                    )
                )
                _check_stop(results, config, log_fn)
                continue

        # --- Phase 4: scope check ---
        changed = git_ops.changed_files(repo_root)
        if not changed:
            log_fn("scalar-loop: agent made no changes — skipping")
            results.append(
                IterationRecord(
                    iter=i, status="skipped", metric=None, guard_metric=None,
                    best_so_far=best_metric, commit="", notes="no changes",
                )
            )
            if _plateau_or_stuck(results, config, log_fn):
                termination_reason = "plateau_detected"
                break
            continue

        scope_check = scope_mod.check_paths(changed, config.scope)
        if not scope_check.ok:
            offenders = list(scope_check.out_of_scope)
            log_fn(
                "scalar-loop: SCOPE VIOLATION — reverting.\n"
                + "\n".join(f"  out-of-scope: {p}" for p in offenders)
            )
            git_ops.safe_revert(repo_root, reason=f"iter-{i} scope violation")
            results.append(
                IterationRecord(
                    iter=i, status="rejected", metric=None, guard_metric=None,
                    best_so_far=best_metric, commit="",
                    notes="scope violation: " + ",".join(offenders),
                )
            )
            _check_stop(results, config, log_fn)
            continue

        # --- Phase 5: commit (only in-scope files) ---
        try:
            git_ops.stage_files(repo_root, list(scope_check.in_scope))
            commit_sha = git_ops.commit(
                repo_root,
                message=f"scalar-loop iter {i}: candidate change",
            )
        except git_ops.GitError as e:
            log_fn(f"scalar-loop: commit failed — reverting: {e}")
            git_ops.safe_revert(repo_root, reason=f"iter-{i} commit failure")
            results.append(
                IterationRecord(
                    iter=i, status="rejected", metric=None, guard_metric=None,
                    best_so_far=best_metric, commit="", notes=f"commit failed: {e}",
                )
            )
            _check_stop(results, config, log_fn)
            continue

        # --- Phase 6: verify ---
        try:
            v = verify.run_metric(
                config.metric.command,
                cwd=repo_root,
                timeout_seconds=config.timeout_seconds,
                extract_pattern=config.metric.extract_pattern,
            )
        except (verify.VerifyTimeout, verify.VerifyFailure) as e:
            log_fn(f"scalar-loop: verify failed — rolling back commit: {e}")
            git_ops.revert_last_commit(repo_root)
            results.append(
                IterationRecord(
                    iter=i, status="verify_fail", metric=None, guard_metric=None,
                    best_so_far=best_metric, commit=commit_sha, notes=str(e)[:400],
                )
            )
            _check_stop(results, config, log_fn)
            continue

        new_metric = v.metric
        last_metric = new_metric
        log_fn(f"scalar-loop: metric = {new_metric} (best was {best_metric})")

        improved = verify.is_improvement(new_metric, best_metric, config.metric.direction)
        if not improved:
            log_fn("scalar-loop: no improvement — rolling back commit")
            git_ops.revert_last_commit(repo_root)
            results.append(
                IterationRecord(
                    iter=i, status="rejected", metric=new_metric, guard_metric=None,
                    best_so_far=best_metric, commit=commit_sha, notes="no improvement",
                )
            )
            _check_stop(results, config, log_fn)
            if _plateau_or_stuck(results, config, log_fn):
                termination_reason = "plateau_detected"
                break
            continue

        # --- Phase 7: guard ---
        try:
            g = guard_mod.run_guard(
                config.guard,
                cwd=repo_root,
                timeout_seconds=config.timeout_seconds,
                baseline_metric=baseline_guard,
            )
        except guard_mod.GuardTimeout as e:
            log_fn(f"scalar-loop: guard timed out — rolling back commit: {e}")
            git_ops.revert_last_commit(repo_root)
            results.append(
                IterationRecord(
                    iter=i, status="guard_fail", metric=new_metric, guard_metric=None,
                    best_so_far=best_metric, commit=commit_sha, notes=str(e)[:400],
                )
            )
            _check_stop(results, config, log_fn)
            continue

        if not g.passed:
            log_fn(f"scalar-loop: guard failed — rolling back commit. {g.reason}")
            git_ops.revert_last_commit(repo_root)
            results.append(
                IterationRecord(
                    iter=i, status="guard_fail", metric=new_metric,
                    guard_metric=g.metric, best_so_far=best_metric,
                    commit=commit_sha, notes=g.reason[:400],
                )
            )
            _check_stop(results, config, log_fn)
            continue

        # --- Phase 8: accept ---
        best_metric = new_metric
        results.append(
            IterationRecord(
                iter=i, status="accepted", metric=new_metric,
                guard_metric=g.metric, best_so_far=best_metric,
                commit=commit_sha, notes="kept",
            )
        )
        log_fn(f"scalar-loop: ACCEPTED. new best = {best_metric}")

        if _plateau_or_stuck(results, config, log_fn):
            termination_reason = "plateau_detected"
            break

    # ----- Final summary -----
    summary = build_summary(config, results, baseline_metric, termination_reason)
    log_fn("\n" + render_summary(summary, config.metric.direction))
    write_summary_json(summary, repo_root)

    return LoopOutcome(
        termination_reason=termination_reason,
        accepted=results.count_accepted() - 1,  # minus baseline
        total=len([r for r in results.records if r.iter != 0]),
        baseline_metric=baseline_metric,
        final_metric=best_metric,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _plateau_or_stuck(
    results: ResultsLog, config: Config, log_fn
) -> bool:
    if results.is_plateau(config.plateau_patience):
        log_fn(
            f"scalar-loop: plateau detected — {config.plateau_patience} "
            "iterations without acceptance. Stopping."
        )
        return True
    if results.is_stuck(window=5):
        log_fn("scalar-loop: loop appears stuck (5 identical failures). Stopping.")
        return True
    return False


def _check_stop(results: ResultsLog, config: Config, log_fn) -> None:
    # Intentionally a no-op hook: _plateau_or_stuck is called at decision
    # points already. Kept as an extension point without changing flow.
    return None
