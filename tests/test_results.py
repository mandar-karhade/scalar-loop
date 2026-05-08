"""Tests for ResultsLog — TSV iteration log."""

from __future__ import annotations

import pathlib

from scalar_loop.results import IterationRecord, ResultsLog


def _make_record(iter_n: int = 1, status: str = "accepted") -> IterationRecord:
    return IterationRecord(
        iter=iter_n,
        status=status,
        metric=42.0,
        guard_metric=None,
        best_so_far=42.0,
        commit="abc123",
        notes="test",
    )


def test_append_creates_parent_dir_when_missing(tmp_path: pathlib.Path) -> None:
    """Regression: append() should not crash if .scalar-loop/ doesn't exist yet.

    Simulates a fresh-repo path where ResultsLog is constructed directly
    (bypassing open_or_create) and append() is the first I/O. Prior to the
    fix, this raised FileNotFoundError on the missing parent directory.
    Repro: /ralph combo --auto on a clone with no prior .scalar-loop/.
    """
    results_path = tmp_path / ".scalar-loop" / "results.tsv"
    log = ResultsLog(path=results_path)

    log.append(_make_record())

    assert results_path.is_file()
    contents = results_path.read_text(encoding="utf-8")
    assert "accepted" in contents
    assert "42.0" in contents


def test_write_header_creates_parent_dir_when_missing(tmp_path: pathlib.Path) -> None:
    """Same defense in _write_header() — exercised when the parent dir was
    deleted between construction and the first write.
    """
    results_path = tmp_path / ".scalar-loop" / "results.tsv"
    log = ResultsLog(path=results_path)

    log._write_header()

    assert results_path.is_file()
    header_line = results_path.read_text(encoding="utf-8").splitlines()[0]
    assert header_line.split("\t") == [
        "iter",
        "status",
        "metric",
        "guard_metric",
        "best_so_far",
        "commit",
        "notes",
    ]


def test_open_or_create_then_append_roundtrip(tmp_path: pathlib.Path) -> None:
    """Happy path stays green after the defensive mkdir."""
    log = ResultsLog.open_or_create(tmp_path)
    log.append(_make_record(iter_n=1, status="accepted"))
    log.append(_make_record(iter_n=2, status="rejected"))

    reread = ResultsLog.open_or_create(tmp_path)
    assert len(reread.records) == 2
    assert [r.iter for r in reread.records] == [1, 2]
    assert [r.status for r in reread.records] == ["accepted", "rejected"]
