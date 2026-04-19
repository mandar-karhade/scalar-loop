"""Precondition gate — refuse to run if the problem isn't autonomy-shaped.

Autonomous iteration only works when a narrow set of conditions hold. If any
of them fail, the loop will either thrash or accept meaningless wins. This
module enforces those conditions up front, before a single agent call.

Checks (all must pass):

1. The target directory is a git repository.
2. The current branch is NOT `main`, `master`, `trunk`, or `production`.
3. The working tree is clean (no uncommitted changes).
4. The scope globs match at least one real file.
5. The metric command runs within its timeout and produces a numeric value
   (this establishes the baseline AND proves the harness works).
6. The guard command runs within its timeout and either passes (pass_fail)
   or produces a numeric value (metric).
7. If harness.sealed is set, every sealed glob matches at least one file.

Failing any check returns a structured PreconditionReport with a human-
readable reason. The CLI prints this verbatim and exits non-zero.
"""

from __future__ import annotations

import pathlib
from dataclasses import dataclass, field

from scalar_loop import git_ops, harness, verify, guard as guard_mod
from scalar_loop.config import Config


_FORBIDDEN_BRANCHES = frozenset({"main", "master", "trunk", "production", "prod"})


@dataclass(frozen=True)
class PreconditionResult:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class PreconditionReport:
    results: list[PreconditionResult] = field(default_factory=list)
    baseline_metric: float | None = None
    baseline_guard_metric: float | None = None

    @property
    def ok(self) -> bool:
        return all(r.ok for r in self.results)

    def failed(self) -> list[PreconditionResult]:
        return [r for r in self.results if not r.ok]

    def render(self) -> str:
        lines = []
        for r in self.results:
            status = "PASS" if r.ok else "FAIL"
            lines.append(f"[{status}] {r.name}")
            if r.detail:
                for dl in r.detail.splitlines():
                    lines.append(f"       {dl}")
        if self.baseline_metric is not None:
            lines.append(f"\nBaseline metric: {self.baseline_metric}")
        if self.baseline_guard_metric is not None:
            lines.append(f"Baseline guard metric: {self.baseline_guard_metric}")
        return "\n".join(lines)


def run_preconditions(config: Config, repo_root: pathlib.Path) -> PreconditionReport:
    """Execute all precondition checks and return a full report.

    This function never raises for precondition failures; it collects them
    so the CLI can show every problem at once instead of forcing the user
    to fix one and re-run to discover the next.
    """
    report = PreconditionReport()

    # 1) git repo
    if not git_ops.is_git_repo(repo_root):
        report.results.append(
            PreconditionResult(
                name="git repository",
                ok=False,
                detail=f"{repo_root} is not inside a git work tree",
            )
        )
        # Without git, subsequent checks are meaningless
        return report
    report.results.append(
        PreconditionResult(name="git repository", ok=True)
    )

    # 2) branch is not main/master
    try:
        branch = git_ops.current_branch(repo_root)
    except git_ops.GitError as e:
        report.results.append(
            PreconditionResult(name="current branch", ok=False, detail=str(e))
        )
        return report

    if branch.lower() in _FORBIDDEN_BRANCHES:
        report.results.append(
            PreconditionResult(
                name="current branch",
                ok=False,
                detail=(
                    f"refusing to run on protected branch {branch!r}. "
                    "Create a feature branch first: git checkout -b scalar-loop/<slug>"
                ),
            )
        )
    else:
        report.results.append(
            PreconditionResult(
                name="current branch", ok=True, detail=f"on branch {branch}"
            )
        )

    # 3) clean working tree
    try:
        clean = git_ops.is_clean(repo_root)
    except git_ops.GitError as e:
        report.results.append(
            PreconditionResult(name="clean working tree", ok=False, detail=str(e))
        )
        return report
    if not clean:
        report.results.append(
            PreconditionResult(
                name="clean working tree",
                ok=False,
                detail=(
                    "working tree has uncommitted changes. Commit or stash them "
                    "before starting a scalar-loop run."
                ),
            )
        )
    else:
        report.results.append(
            PreconditionResult(name="clean working tree", ok=True)
        )

    # 4) scope globs match something
    scope_matches = _count_scope_matches(repo_root, config.scope)
    if scope_matches == 0:
        report.results.append(
            PreconditionResult(
                name="scope matches real files",
                ok=False,
                detail=(
                    f"scope patterns {list(config.scope)} match no files under "
                    f"{repo_root}. Fix the globs or run from the correct directory."
                ),
            )
        )
    else:
        report.results.append(
            PreconditionResult(
                name="scope matches real files",
                ok=True,
                detail=f"{scope_matches} file(s) in scope",
            )
        )

    # 5) metric command works and yields a number — establishes baseline
    try:
        metric_result = verify.run_metric(
            config.metric.command,
            cwd=repo_root,
            timeout_seconds=config.timeout_seconds,
            extract_pattern=config.metric.extract_pattern,
        )
        report.baseline_metric = metric_result.metric
        report.results.append(
            PreconditionResult(
                name="metric command produces number",
                ok=True,
                detail=f"baseline = {metric_result.metric}",
            )
        )
    except verify.VerifyTimeout as e:
        report.results.append(
            PreconditionResult(
                name="metric command produces number",
                ok=False,
                detail=str(e),
            )
        )
    except verify.VerifyFailure as e:
        report.results.append(
            PreconditionResult(
                name="metric command produces number",
                ok=False,
                detail=str(e),
            )
        )

    # 6) guard command — pass_fail must pass, metric must produce a number
    try:
        guard_result = guard_mod.run_guard(
            config.guard,
            cwd=repo_root,
            timeout_seconds=config.timeout_seconds,
            baseline_metric=None,
        )
        if guard_result.passed:
            detail = (
                f"guard baseline metric = {guard_result.metric}"
                if guard_result.metric is not None
                else "guard passes"
            )
            report.results.append(
                PreconditionResult(
                    name="guard command passes at baseline",
                    ok=True,
                    detail=detail,
                )
            )
            if guard_result.metric is not None:
                report.baseline_guard_metric = guard_result.metric
        else:
            report.results.append(
                PreconditionResult(
                    name="guard command passes at baseline",
                    ok=False,
                    detail=(
                        guard_result.reason
                        or f"guard returned {guard_result.returncode}"
                    ),
                )
            )
    except guard_mod.GuardTimeout as e:
        report.results.append(
            PreconditionResult(
                name="guard command passes at baseline",
                ok=False,
                detail=str(e),
            )
        )

    # 7) sealed globs match real files (only if sealed is declared)
    if config.harness.sealed:
        try:
            harness.expand_sealed_globs(repo_root, config.harness.sealed)
            report.results.append(
                PreconditionResult(
                    name="harness sealed files exist",
                    ok=True,
                )
            )
        except harness.HarnessError as e:
            report.results.append(
                PreconditionResult(
                    name="harness sealed files exist",
                    ok=False,
                    detail=str(e),
                )
            )

    return report


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _count_scope_matches(
    repo_root: pathlib.Path, patterns: tuple[str, ...]
) -> int:
    from glob import glob

    seen: set[pathlib.Path] = set()
    for pat in patterns:
        for m in glob(str(repo_root / pat), recursive=True):
            p = pathlib.Path(m)
            if p.is_file():
                seen.add(p.resolve())
    return len(seen)
