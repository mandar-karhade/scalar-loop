"""Tests for scope enforcement.

The claim: a commit that touches a file outside the declared scope is
rejected mechanically. Not nudged by a prompt. Not detected after the fact.
Rejected.
"""

from __future__ import annotations

import pytest

from scalar_loop import scope


def test_simple_glob_in_scope() -> None:
    assert scope.path_in_scope("src/foo.ts", ["src/**/*.ts"])
    assert scope.path_in_scope("src/deep/nested/bar.ts", ["src/**/*.ts"])


def test_simple_glob_out_of_scope() -> None:
    assert not scope.path_in_scope("tests/foo.ts", ["src/**/*.ts"])
    assert not scope.path_in_scope("src/foo.py", ["src/**/*.ts"])


def test_literal_path_in_scope() -> None:
    assert scope.path_in_scope("README.md", ["README.md"])
    assert not scope.path_in_scope("docs/README.md", ["README.md"])


def test_multiple_patterns() -> None:
    patterns = ["src/**/*.ts", "src/**/*.tsx"]
    assert scope.path_in_scope("src/app.tsx", patterns)
    assert scope.path_in_scope("src/util/x.ts", patterns)
    assert not scope.path_in_scope("src/style.css", patterns)


def test_double_star_in_middle() -> None:
    assert scope.path_in_scope("a/b/c/d/file.ts", ["a/**/file.ts"])
    assert scope.path_in_scope("a/file.ts", ["a/**/file.ts"])


def test_single_star_does_not_cross_slash() -> None:
    # `*.ts` at root should match files at root, not nested
    assert scope.path_in_scope("x.ts", ["*.ts"])
    assert not scope.path_in_scope("src/x.ts", ["*.ts"])


def test_enforce_raises_on_violation() -> None:
    with pytest.raises(scope.ScopeViolation) as ei:
        scope.enforce(
            ["src/app.ts", "package.json"],
            ["src/**/*.ts"],
        )
    assert "package.json" in str(ei.value)
    assert "src/app.ts" not in str(ei.value)  # not listed as offender


def test_enforce_returns_in_scope_paths() -> None:
    kept = scope.enforce(
        ["src/a.ts", "src/b.ts"],
        ["src/**/*.ts"],
    )
    assert sorted(kept) == ["src/a.ts", "src/b.ts"]


def test_check_paths_splits_correctly() -> None:
    check = scope.check_paths(
        ["src/a.ts", "docs/readme.md", "src/b.ts"],
        ["src/**/*.ts"],
    )
    assert set(check.in_scope) == {"src/a.ts", "src/b.ts"}
    assert set(check.out_of_scope) == {"docs/readme.md"}
    assert not check.ok


def test_check_paths_all_ok() -> None:
    check = scope.check_paths(
        ["src/a.ts", "src/b.ts"],
        ["src/**/*.ts"],
    )
    assert check.ok
    assert not check.out_of_scope


def test_backslash_paths_normalized() -> None:
    # Windows-style paths get normalized
    assert scope.path_in_scope("src\\app.ts", ["src/**/*.ts"])


def test_dot_slash_prefix_handled() -> None:
    assert scope.path_in_scope("./src/app.ts", ["src/**/*.ts"])
    assert scope.path_in_scope("src/app.ts", ["./src/**/*.ts"])
