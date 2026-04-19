"""Guard command runner.

The guard is the "don't regress correctness" check that must pass alongside
any metric improvement. Two modes:

- pass_fail: the guard command exits 0 (pass) or nonzero (fail). Typically
  a test suite. A failed guard means the iteration is discarded even if the
  metric improved.

- metric: the guard command additionally emits a numeric value (same
  extraction rules as verify.py). The baseline is the guard value at loop
  start; the iteration is only accepted if the new guard value did not
  regress past the baseline. Useful when your "correctness" isn't boolean
  but also isn't the primary metric (e.g. primary metric = latency, guard
  metric = accuracy that must not drop).
"""

from __future__ import annotations

import pathlib
import subprocess
from dataclasses import dataclass

from scalar_loop.config import GuardConfig
from scalar_loop.verify import extract_metric


class GuardError(RuntimeError):
    """Base class for guard-side problems."""


class GuardTimeout(GuardError):
    pass


@dataclass(frozen=True)
class GuardResult:
    passed: bool
    returncode: int
    stdout: str
    stderr: str
    # Populated only in metric mode
    metric: float | None = None
    reason: str = ""


def run_guard(
    guard_cfg: GuardConfig,
    cwd: pathlib.Path,
    timeout_seconds: int,
    baseline_metric: float | None = None,
) -> GuardResult:
    """Execute the guard command and evaluate pass/fail.

    Args:
        guard_cfg: parsed guard configuration
        cwd: repository root
        timeout_seconds: hard wall-clock budget
        baseline_metric: required when guard_cfg.mode == "metric"; the
            guard value at loop start. A new value that regresses past
            this baseline fails the guard.
    """
    try:
        proc = subprocess.run(
            guard_cfg.command,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        raise GuardTimeout(
            f"guard command timed out after {timeout_seconds}s: {guard_cfg.command}"
        ) from e

    if guard_cfg.mode == "pass_fail":
        passed = proc.returncode == 0
        reason = "" if passed else f"guard exited with code {proc.returncode}"
        return GuardResult(
            passed=passed,
            returncode=proc.returncode,
            stdout=proc.stdout or "",
            stderr=proc.stderr or "",
            reason=reason,
        )

    if guard_cfg.mode == "metric":
        # Must still exit 0 to be considered alive
        if proc.returncode != 0:
            return GuardResult(
                passed=False,
                returncode=proc.returncode,
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
                reason=f"guard exited with code {proc.returncode}",
            )
        try:
            current = extract_metric(proc.stdout or "", guard_cfg.extract_pattern)
        except Exception as e:
            return GuardResult(
                passed=False,
                returncode=proc.returncode,
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
                reason=f"guard metric extraction failed: {e}",
            )

        if baseline_metric is None:
            # No baseline yet — caller is probably recording the first value.
            return GuardResult(
                passed=True,
                returncode=proc.returncode,
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
                metric=current,
                reason="recording initial guard baseline",
            )

        # Guard metric uses "not worse than baseline" semantics. By convention
        # we assume higher-is-better for guard metrics (correctness-style).
        passed = current >= baseline_metric
        reason = (
            ""
            if passed
            else f"guard metric regressed: {current} < baseline {baseline_metric}"
        )
        return GuardResult(
            passed=passed,
            returncode=proc.returncode,
            stdout=proc.stdout or "",
            stderr=proc.stderr or "",
            metric=current,
            reason=reason,
        )

    raise ValueError(f"unknown guard mode: {guard_cfg.mode!r}")
