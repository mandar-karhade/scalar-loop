"""Tests for metric extraction and improvement checks."""

from __future__ import annotations

import pathlib

import pytest

from scalar_loop import verify


# -----------------------------
# extract_metric
# -----------------------------


def test_extract_last_number_on_last_numeric_line() -> None:
    stdout = "build took 1234ms\nsize: 42 bytes\n"
    assert verify.extract_metric(stdout, None) == 42.0


def test_extract_ignores_trailing_non_numeric_lines() -> None:
    stdout = "size: 100\ndone\n"
    assert verify.extract_metric(stdout, None) == 100.0


def test_extract_regex_with_group() -> None:
    stdout = "ok\nval_bpb=1.2345 something\n"
    assert verify.extract_metric(stdout, r"val_bpb=([0-9.]+)") == 1.2345


def test_extract_regex_without_group_uses_match() -> None:
    # No group — use group(0); but the whole match must be a valid number
    stdout = "result: 7.5\n"
    assert verify.extract_metric(stdout, r"7\.5") == 7.5


def test_extract_negative_number() -> None:
    stdout = "delta: -3.14\n"
    assert verify.extract_metric(stdout, None) == -3.14


def test_extract_rejects_plus_inf_nan() -> None:
    with pytest.raises(verify.VerifyFailure):
        verify.extract_metric("result: nan\n", None)
    with pytest.raises(verify.VerifyFailure):
        verify.extract_metric("result: inf\n", None)


def test_extract_fails_on_no_number() -> None:
    with pytest.raises(verify.VerifyFailure):
        verify.extract_metric("no numbers at all\n", None)


def test_extract_regex_fails_on_no_match() -> None:
    with pytest.raises(verify.VerifyFailure):
        verify.extract_metric("result: 42\n", r"score=([0-9.]+)")


# -----------------------------
# run_metric
# -----------------------------


def test_run_metric_success(tmp_path: pathlib.Path) -> None:
    result = verify.run_metric(
        command="echo 3.14",
        cwd=tmp_path,
        timeout_seconds=10,
    )
    assert result.metric == 3.14
    assert result.returncode == 0


def test_run_metric_failure_nonzero_exit(tmp_path: pathlib.Path) -> None:
    with pytest.raises(verify.VerifyFailure):
        verify.run_metric("false", cwd=tmp_path, timeout_seconds=10)


def test_run_metric_timeout(tmp_path: pathlib.Path) -> None:
    with pytest.raises(verify.VerifyTimeout):
        verify.run_metric("sleep 5", cwd=tmp_path, timeout_seconds=1)


# -----------------------------
# is_improvement
# -----------------------------


def test_is_improvement_higher() -> None:
    assert verify.is_improvement(10, 9, "higher")
    assert not verify.is_improvement(9, 9, "higher")
    assert not verify.is_improvement(8, 9, "higher")


def test_is_improvement_lower() -> None:
    assert verify.is_improvement(5, 10, "lower")
    assert not verify.is_improvement(10, 10, "lower")
    assert not verify.is_improvement(11, 10, "lower")


def test_is_improvement_unknown_direction() -> None:
    with pytest.raises(ValueError):
        verify.is_improvement(1, 2, "sideways")
