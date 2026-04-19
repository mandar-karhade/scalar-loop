"""Shared pytest fixtures."""

from __future__ import annotations

import pathlib
import subprocess

import pytest


@pytest.fixture
def tmp_repo(tmp_path: pathlib.Path) -> pathlib.Path:
    """Create a fresh git repo with a committed README. Used by most tests."""
    _git(tmp_path, "init", "-q", "-b", "feature/scalar-loop")
    _git(tmp_path, "config", "user.email", "scalar-loop-test@example.com")
    _git(tmp_path, "config", "user.name", "scalar-loop-test")
    _git(tmp_path, "config", "commit.gpgsign", "false")

    (tmp_path / "README.md").write_text("hello\n", encoding="utf-8")
    _git(tmp_path, "add", "README.md")
    _git(tmp_path, "commit", "-q", "-m", "init")

    return tmp_path


def _git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
    )
