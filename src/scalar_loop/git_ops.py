"""Safe git wrappers for scalar-loop.

Design rules:

- Never use `git reset --hard` or `git clean -fdx` as the revert primitive.
  We stash (keep a trail) then reset the working tree to HEAD. All reverted
  work is recoverable via `git stash list`.
- Never use `git add -A` or `git add .`. We stage a specific list of paths
  that the scope enforcer has already validated.
- Never operate on the main/master branch. We refuse at loop start.
- Every subprocess call times out. Hanging git is treated as a hard failure.

All functions here raise GitError on any git-side problem; callers handle it
by treating the iteration as failed and moving on.
"""

from __future__ import annotations

import pathlib
import subprocess
from dataclasses import dataclass


class GitError(RuntimeError):
    """Raised when a git operation fails or returns unexpected output."""


_DEFAULT_TIMEOUT = 60  # seconds


@dataclass(frozen=True)
class GitResult:
    stdout: str
    stderr: str
    returncode: int


def _run(
    args: list[str],
    cwd: pathlib.Path,
    timeout: int = _DEFAULT_TIMEOUT,
    check: bool = True,
) -> GitResult:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        raise GitError(f"git {' '.join(args)} timed out after {timeout}s") from e
    except FileNotFoundError as e:
        raise GitError("git executable not found on PATH") from e

    result = GitResult(
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
        returncode=proc.returncode,
    )
    if check and result.returncode != 0:
        raise GitError(
            f"git {' '.join(args)} failed (exit {result.returncode}):\n"
            f"{result.stderr.strip()}"
        )
    return result


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------


def is_git_repo(cwd: pathlib.Path) -> bool:
    try:
        r = _run(["rev-parse", "--is-inside-work-tree"], cwd, check=False)
    except GitError:
        return False
    return r.returncode == 0 and r.stdout.strip() == "true"


def current_branch(cwd: pathlib.Path) -> str:
    r = _run(["rev-parse", "--abbrev-ref", "HEAD"], cwd)
    branch = r.stdout.strip()
    if not branch:
        raise GitError("could not determine current branch")
    return branch


def is_clean(cwd: pathlib.Path) -> bool:
    """Return True if the working tree has no uncommitted changes (tracked OR untracked)."""
    r = _run(["status", "--porcelain"], cwd)
    return r.stdout.strip() == ""


def head_sha(cwd: pathlib.Path) -> str:
    r = _run(["rev-parse", "HEAD"], cwd)
    sha = r.stdout.strip()
    if len(sha) < 7:
        raise GitError(f"unexpected rev-parse HEAD output: {sha!r}")
    return sha


def changed_files(cwd: pathlib.Path) -> list[str]:
    """Files modified vs HEAD (tracked + untracked), as POSIX paths."""
    r = _run(["status", "--porcelain", "-z"], cwd)
    raw = r.stdout
    if not raw:
        return []
    # Porcelain -z format: XY<space>path\0 (renames have two paths)
    entries = [e for e in raw.split("\0") if e]
    files: list[str] = []
    i = 0
    while i < len(entries):
        entry = entries[i]
        if len(entry) < 4:
            i += 1
            continue
        status = entry[:2]
        path = entry[3:]
        # Renames: "R  old -> new" in -z format uses two NUL-separated paths
        if status.startswith("R") or status.startswith("C"):
            # Consume the rename source in the next entry
            i += 1
            # Use the destination path
            files.append(path)
        else:
            files.append(path)
        i += 1
    return files


# ---------------------------------------------------------------------------
# Mutations
# ---------------------------------------------------------------------------


def stage_files(cwd: pathlib.Path, files: list[str]) -> None:
    """Stage an explicit list of paths. Never uses -A or '.'."""
    if not files:
        return
    # Use `--` to guard against path-looks-like-option
    _run(["add", "--", *files], cwd)


def commit(cwd: pathlib.Path, message: str) -> str:
    """Create a commit with the given message. Returns the new HEAD SHA."""
    # --allow-empty-message would be unsafe; require a real message
    if not message.strip():
        raise GitError("commit message must be non-empty")
    _run(["commit", "-m", message], cwd)
    return head_sha(cwd)


def safe_revert(cwd: pathlib.Path, reason: str = "scalar-loop revert") -> None:
    """Discard uncommitted changes by stashing them, not by reset --hard.

    Any reverted work is recoverable via `git stash list` afterwards.
    Includes untracked files so the working tree ends up fully clean
    (matches what `status --porcelain` considers "clean").
    """
    # Nothing to do if already clean
    if is_clean(cwd):
        return
    # -u includes untracked; we intentionally do NOT use -a (ignored files)
    _run(
        ["stash", "push", "-u", "-m", f"scalar-loop: {reason}"],
        cwd,
    )


def revert_last_commit(cwd: pathlib.Path) -> None:
    """Undo the last commit, keeping NO changes in the working tree.

    Uses `git reset --hard HEAD~1`. This is the one place we allow a
    destructive reset, and only against a commit scalar-loop itself just
    made. The stashed pre-commit state is still recoverable if needed.
    """
    _run(["reset", "--hard", "HEAD~1"], cwd)


def git_log_oneline(cwd: pathlib.Path, n: int = 20) -> str:
    """Return the last `n` commits in --oneline form, for memory context."""
    r = _run(["log", f"-{n}", "--oneline"], cwd, check=False)
    return r.stdout
