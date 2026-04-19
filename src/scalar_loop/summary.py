"""End-of-run summary rendering.

Called when the loop terminates (any reason). Reads the results log and
produces a human-readable summary + a machine-readable JSON artifact.
"""

from __future__ import annotations

import json
import pathlib
from dataclasses import asdict, dataclass

from scalar_loop.config import Config
from scalar_loop.results import ResultsLog


@dataclass
class RunSummary:
    goal: str
    termination_reason: str
    total_iterations: int
    accepted_iterations: int
    baseline_metric: float | None
    final_metric: float | None
    improvement: float | None
    improvement_pct: float | None
    best_commit: str
    results_path: str


def build_summary(
    config: Config,
    log: ResultsLog,
    baseline_metric: float | None,
    termination_reason: str,
) -> RunSummary:
    accepted = [r for r in log.records if r.status == "accepted"]
    final_metric = accepted[-1].metric if accepted else baseline_metric
    best_commit = accepted[-1].commit if accepted else ""

    improvement: float | None = None
    improvement_pct: float | None = None
    if baseline_metric is not None and final_metric is not None:
        improvement = final_metric - baseline_metric
        if baseline_metric != 0:
            improvement_pct = (improvement / abs(baseline_metric)) * 100.0

    return RunSummary(
        goal=config.goal,
        termination_reason=termination_reason,
        total_iterations=len(log.records),
        accepted_iterations=len(accepted),
        baseline_metric=baseline_metric,
        final_metric=final_metric,
        improvement=improvement,
        improvement_pct=improvement_pct,
        best_commit=best_commit,
        results_path=str(log.path),
    )


def render_summary(s: RunSummary, direction: str) -> str:
    lines = [
        "=" * 60,
        "scalar-loop run summary",
        "=" * 60,
        f"Goal: {s.goal}",
        f"Termination: {s.termination_reason}",
        f"Iterations: {s.total_iterations} total, {s.accepted_iterations} accepted",
        f"Baseline metric: {s.baseline_metric}",
        f"Final metric:    {s.final_metric}",
    ]
    if s.improvement is not None:
        direction_word = "lower" if direction == "lower" else "higher"
        sign = "+" if s.improvement >= 0 else ""
        pct_str = (
            f" ({sign}{s.improvement_pct:.2f}%)" if s.improvement_pct is not None else ""
        )
        lines.append(
            f"Delta:           {sign}{s.improvement}{pct_str} "
            f"(direction: {direction_word} is better)"
        )
    if s.best_commit:
        lines.append(f"Best commit:     {s.best_commit}")
    lines.append(f"Full log:        {s.results_path}")
    lines.append("=" * 60)
    return "\n".join(lines)


def write_summary_json(summary: RunSummary, repo_root: pathlib.Path) -> pathlib.Path:
    out = repo_root / ".scalar-loop" / "summary.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(asdict(summary), indent=2) + "\n", encoding="utf-8")
    return out
