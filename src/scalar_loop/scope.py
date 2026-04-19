"""Scope enforcement.

The user declares a list of glob patterns in `scope:`. Any file the agent
touches must match at least one scope pattern. Untouched files outside the
scope are fine; EDITED files outside the scope are rejected.

This is enforced two ways:

1. Before commit: we diff HEAD against the working tree, cross-check each
   modified path against the scope patterns, and refuse to stage anything
   that's out-of-scope. The iteration is then reverted via git_ops.safe_revert.

2. After commit (defense in depth): we re-check the committed diff. If an
   out-of-scope path slipped through (shouldn't happen, but paranoia is
   cheap), we undo the commit.

Scope globs support `**` for recursive matching, consistent with how users
expect gitignore/eslint-style patterns to behave.
"""

from __future__ import annotations

import fnmatch
import pathlib
import re
from dataclasses import dataclass


class ScopeViolation(RuntimeError):
    """Raised when an out-of-scope file was modified."""

    def __init__(self, offenders: list[str], patterns: tuple[str, ...] | list[str]):
        self.offenders = offenders
        self.patterns = tuple(patterns)
        msg = (
            "scope violation — these files are not covered by any scope pattern:\n"
            + "\n".join(f"  - {p}" for p in offenders)
            + "\n\nDeclared scope patterns:\n"
            + "\n".join(f"  - {p}" for p in patterns)
        )
        super().__init__(msg)


@dataclass(frozen=True)
class ScopeCheck:
    in_scope: tuple[str, ...]
    out_of_scope: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.out_of_scope


# ---------------------------------------------------------------------------
# Pattern matching
# ---------------------------------------------------------------------------


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Translate a gitignore-style glob (with `**`) to a regex.

    Rules:
        - `**/` matches zero or more path segments (including none)
        - `**`  at end matches anything remaining
        - `*`   matches within a single segment (no `/`)
        - `?`   matches a single character except `/`
        - `.`   matches a literal dot
        - other characters are literal
        - leading `./` is stripped; pattern is anchored at repo root
    """
    pat = pattern.strip()
    if pat.startswith("./"):
        pat = pat[2:]

    # Normalize backslashes
    pat = pat.replace("\\", "/")

    i = 0
    out: list[str] = []
    n = len(pat)
    while i < n:
        c = pat[i]
        if c == "*":
            # Check for **
            if i + 1 < n and pat[i + 1] == "*":
                # Consume **
                i += 2
                # `**/` -> match zero or more segments
                if i < n and pat[i] == "/":
                    out.append(r"(?:.*/)?")
                    i += 1
                else:
                    # `**` at end (or followed by non-slash): match anything
                    out.append(r".*")
            else:
                out.append(r"[^/]*")
                i += 1
        elif c == "?":
            out.append(r"[^/]")
            i += 1
        elif c in ".+^$()|{}[]":
            out.append(re.escape(c))
            i += 1
        elif c == "/":
            out.append("/")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1

    regex = "^" + "".join(out) + "$"
    return re.compile(regex)


def _compile_patterns(patterns: tuple[str, ...] | list[str]) -> list[re.Pattern[str]]:
    return [_glob_to_regex(p) for p in patterns]


def path_in_scope(path: str, patterns: tuple[str, ...] | list[str]) -> bool:
    """True if `path` matches any scope pattern.

    `path` must be POSIX-style and relative to the repo root.
    """
    normalized = path.replace("\\", "/")
    if normalized.startswith("./"):
        normalized = normalized[2:]

    compiled = _compile_patterns(patterns)
    for regex in compiled:
        if regex.match(normalized):
            return True
        # Also allow fnmatch-style plain globs for paths that don't use `**`.
        # This handles simple patterns like "README.md" cleanly.
        if fnmatch.fnmatchcase(normalized, _simple_fnmatch_form(regex.pattern)):
            return True
    return False


def _simple_fnmatch_form(_regex_pattern: str) -> str:
    """Return a never-matching fnmatch pattern.

    The regex path above is the authoritative matcher; this fallback is a
    safety net that returns a pattern guaranteed not to match anything.
    (Using fnmatch directly on glob patterns with `**` is unreliable.)
    """
    return "\x00\x00\x00\x00"  # no filename will ever contain NULs


def check_paths(
    paths: list[str], patterns: tuple[str, ...] | list[str]
) -> ScopeCheck:
    in_scope: list[str] = []
    out_of_scope: list[str] = []
    for p in paths:
        if path_in_scope(p, patterns):
            in_scope.append(p)
        else:
            out_of_scope.append(p)
    return ScopeCheck(tuple(in_scope), tuple(out_of_scope))


def enforce(paths: list[str], patterns: tuple[str, ...] | list[str]) -> list[str]:
    """Return the in-scope paths, or raise ScopeViolation if any are out-of-scope."""
    check = check_paths(paths, patterns)
    if not check.ok:
        raise ScopeViolation(list(check.out_of_scope), patterns)
    return list(check.in_scope)


# ---------------------------------------------------------------------------
# Repo-level helpers
# ---------------------------------------------------------------------------


def normalize_repo_paths(
    paths: list[str], repo_root: pathlib.Path
) -> list[str]:
    """Ensure paths are POSIX-style and relative to repo_root."""
    out: list[str] = []
    root = repo_root.resolve()
    for p in paths:
        if not p:
            continue
        path = pathlib.Path(p)
        if path.is_absolute():
            try:
                rel = path.resolve().relative_to(root)
            except ValueError:
                # Outside the repo — definitively out-of-scope; pass through
                # so the caller sees the violation.
                out.append(path.as_posix())
                continue
            out.append(rel.as_posix())
        else:
            out.append(path.as_posix())
    return out
