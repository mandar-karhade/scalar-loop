"""Tests for the precondition gate.

The claim: the loop refuses to start unless every named condition holds.
Each failure must be explicit, not implicit.
"""

from __future__ import annotations

import pathlib
import subprocess

import pytest

from scalar_loop import precondition
from scalar_loop.config import (
    AgentConfig,
    Config,
    GuardConfig,
    HarnessConfig,
    MetricConfig,
)


def _make_config(**overrides) -> Config:
    defaults = dict(
        goal="test goal",
        scope=("src/**/*.ts",),
        metric=MetricConfig(command="echo 42", direction="higher"),
        guard=GuardConfig(command="true", mode="pass_fail"),
        harness=HarnessConfig(sealed=()),
        agent=AgentConfig(),
        max_iterations=10,
        plateau_patience=3,
        timeout_seconds=30,
    )
    defaults.update(overrides)
    return Config(**defaults)


def _git(cwd: pathlib.Path, *args: str) -> None:
    subprocess.run(
        ["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True
    )


def test_non_git_directory_fails(tmp_path: pathlib.Path) -> None:
    config = _make_config()
    report = precondition.run_preconditions(config, tmp_path)
    assert not report.ok
    names = [r.name for r in report.results]
    assert "git repository" in names
    failed = report.failed()
    assert failed[0].name == "git repository"


def test_main_branch_fails(tmp_path: pathlib.Path) -> None:
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@e.com")
    _git(tmp_path, "config", "user.name", "t")
    _git(tmp_path, "config", "commit.gpgsign", "false")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.ts").write_text("export {};\n", encoding="utf-8")
    _git(tmp_path, "add", "src/a.ts")
    _git(tmp_path, "commit", "-q", "-m", "init")

    config = _make_config()
    report = precondition.run_preconditions(config, tmp_path)
    assert not report.ok
    offender = next(r for r in report.results if r.name == "current branch")
    assert not offender.ok
    assert "protected branch" in offender.detail


def test_master_branch_fails(tmp_path: pathlib.Path) -> None:
    _git(tmp_path, "init", "-q", "-b", "master")
    _git(tmp_path, "config", "user.email", "t@e.com")
    _git(tmp_path, "config", "user.name", "t")
    _git(tmp_path, "config", "commit.gpgsign", "false")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.ts").write_text("export {};\n", encoding="utf-8")
    _git(tmp_path, "add", "src/a.ts")
    _git(tmp_path, "commit", "-q", "-m", "init")

    config = _make_config()
    report = precondition.run_preconditions(config, tmp_path)
    assert not report.ok
    offender = next(r for r in report.results if r.name == "current branch")
    assert not offender.ok


def test_dirty_working_tree_fails(tmp_repo: pathlib.Path) -> None:
    (tmp_repo / "src").mkdir(exist_ok=True)
    (tmp_repo / "src" / "a.ts").write_text("export {};\n", encoding="utf-8")
    _git(tmp_repo, "add", "src/a.ts")
    _git(tmp_repo, "commit", "-q", "-m", "add a.ts")

    # Now dirty the tree
    (tmp_repo / "src" / "a.ts").write_text("export const x = 1;\n", encoding="utf-8")

    config = _make_config()
    report = precondition.run_preconditions(config, tmp_repo)
    offender = next(r for r in report.results if r.name == "clean working tree")
    assert not offender.ok


def test_scope_matches_nothing_fails(tmp_repo: pathlib.Path) -> None:
    # scope points at src/**/*.ts but the repo has no src dir
    config = _make_config()
    report = precondition.run_preconditions(config, tmp_repo)
    offender = next(r for r in report.results if r.name == "scope matches real files")
    assert not offender.ok


def test_metric_nonzero_exit_fails(tmp_repo: pathlib.Path) -> None:
    (tmp_repo / "src").mkdir()
    (tmp_repo / "src" / "a.ts").write_text("export {};\n", encoding="utf-8")
    _git(tmp_repo, "add", "src/a.ts")
    _git(tmp_repo, "commit", "-q", "-m", "add a.ts")

    config = _make_config(metric=MetricConfig(command="false", direction="higher"))
    report = precondition.run_preconditions(config, tmp_repo)
    offender = next(
        r for r in report.results if r.name == "metric command produces number"
    )
    assert not offender.ok


def test_metric_non_numeric_fails(tmp_repo: pathlib.Path) -> None:
    (tmp_repo / "src").mkdir()
    (tmp_repo / "src" / "a.ts").write_text("export {};\n", encoding="utf-8")
    _git(tmp_repo, "add", "src/a.ts")
    _git(tmp_repo, "commit", "-q", "-m", "add a.ts")

    config = _make_config(
        metric=MetricConfig(command="echo hello world", direction="higher")
    )
    report = precondition.run_preconditions(config, tmp_repo)
    offender = next(
        r for r in report.results if r.name == "metric command produces number"
    )
    assert not offender.ok


def test_all_clean_passes(tmp_repo: pathlib.Path) -> None:
    (tmp_repo / "src").mkdir()
    (tmp_repo / "src" / "a.ts").write_text("export {};\n", encoding="utf-8")
    _git(tmp_repo, "add", "src/a.ts")
    _git(tmp_repo, "commit", "-q", "-m", "add a.ts")

    config = _make_config()
    report = precondition.run_preconditions(config, tmp_repo)
    assert report.ok, report.render()
    assert report.baseline_metric == 42.0


def test_guard_failing_at_baseline_fails(tmp_repo: pathlib.Path) -> None:
    (tmp_repo / "src").mkdir()
    (tmp_repo / "src" / "a.ts").write_text("export {};\n", encoding="utf-8")
    _git(tmp_repo, "add", "src/a.ts")
    _git(tmp_repo, "commit", "-q", "-m", "add a.ts")

    config = _make_config(guard=GuardConfig(command="false", mode="pass_fail"))
    report = precondition.run_preconditions(config, tmp_repo)
    offender = next(
        r for r in report.results if r.name == "guard command passes at baseline"
    )
    assert not offender.ok
