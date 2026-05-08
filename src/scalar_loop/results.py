"""TSV iteration log + plateau/stuck detection.

Every iteration writes a single line to .scalar-loop/results.tsv:

    iter<TAB>status<TAB>metric<TAB>guard_metric<TAB>best_so_far<TAB>commit<TAB>notes

`status` is one of:
    accepted  — metric improved, guard passed, commit kept
    rejected  — no improvement, or guard failed, or scope violation
    tampered  — sealed file tamper detected
    verify_fail — verify command errored/timed out
    guard_fail  — guard failed but iteration was otherwise clean
    skipped   — agent produced no changes

Detectors:
    - is_plateau(patience): last N iterations contained zero `accepted` entries
    - is_stuck(): same agent/revert pattern repeated in a row
"""

from __future__ import annotations

import csv
import pathlib
from dataclasses import dataclass, field
from typing import Iterator


RESULTS_DIR_NAME = ".scalar-loop"
RESULTS_FILE_NAME = "results.tsv"

_HEADER = [
    "iter",
    "status",
    "metric",
    "guard_metric",
    "best_so_far",
    "commit",
    "notes",
]


@dataclass(frozen=True)
class IterationRecord:
    iter: int
    status: str
    metric: float | None
    guard_metric: float | None
    best_so_far: float | None
    commit: str
    notes: str = ""

    def to_row(self) -> list[str]:
        def fmt_float(v: float | None) -> str:
            return "" if v is None else repr(v)

        return [
            str(self.iter),
            self.status,
            fmt_float(self.metric),
            fmt_float(self.guard_metric),
            fmt_float(self.best_so_far),
            self.commit or "",
            self.notes.replace("\n", " ").replace("\t", " "),
        ]


@dataclass
class ResultsLog:
    path: pathlib.Path
    records: list[IterationRecord] = field(default_factory=list)

    @classmethod
    def open_or_create(cls, repo_root: pathlib.Path) -> "ResultsLog":
        results_dir = repo_root / RESULTS_DIR_NAME
        results_dir.mkdir(parents=True, exist_ok=True)
        path = results_dir / RESULTS_FILE_NAME
        log = cls(path=path)
        if path.is_file():
            log._load_existing()
        else:
            log._write_header()
        return log

    # -----------------------------------------------------------------
    # I/O
    # -----------------------------------------------------------------

    def _write_header(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t")
            w.writerow(_HEADER)

    def _load_existing(self) -> None:
        with self.path.open("r", encoding="utf-8", newline="") as f:
            r = csv.reader(f, delimiter="\t")
            rows = list(r)
        if not rows:
            self._write_header()
            return
        header, *data = rows
        if header != _HEADER:
            # Old or foreign format — archive and restart
            self.path.rename(self.path.with_suffix(".tsv.bak"))
            self._write_header()
            return
        for row in data:
            if len(row) != len(_HEADER):
                continue
            self.records.append(
                IterationRecord(
                    iter=int(row[0]),
                    status=row[1],
                    metric=_parse_float(row[2]),
                    guard_metric=_parse_float(row[3]),
                    best_so_far=_parse_float(row[4]),
                    commit=row[5],
                    notes=row[6],
                )
            )

    def append(self, rec: IterationRecord) -> None:
        self.records.append(rec)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t")
            w.writerow(rec.to_row())

    # -----------------------------------------------------------------
    # Queries
    # -----------------------------------------------------------------

    def last_n(self, n: int) -> list[IterationRecord]:
        return self.records[-n:] if n > 0 else []

    def count_accepted(self) -> int:
        return sum(1 for r in self.records if r.status == "accepted")

    def best_metric(self, direction: str) -> float | None:
        values = [r.metric for r in self.records if r.metric is not None and r.status == "accepted"]
        if not values:
            return None
        if direction == "higher":
            return max(values)
        if direction == "lower":
            return min(values)
        raise ValueError(f"unknown direction: {direction!r}")

    # -----------------------------------------------------------------
    # Detectors
    # -----------------------------------------------------------------

    def is_plateau(self, patience: int) -> bool:
        """True if the last `patience` iterations had zero `accepted` status."""
        if patience <= 0:
            return False
        tail = self.last_n(patience)
        if len(tail) < patience:
            return False
        return not any(r.status == "accepted" for r in tail)

    def is_stuck(self, window: int = 5) -> bool:
        """Heuristic: last `window` non-accepted statuses all identical.

        Captures patterns like "5 verify_fail in a row" or "5 tampered in a row"
        that indicate the agent is flailing against the same wall.
        """
        if window <= 0:
            return False
        tail = self.last_n(window)
        if len(tail) < window:
            return False
        non_accepted = [r for r in tail if r.status != "accepted"]
        if len(non_accepted) < window:
            return False
        return len({r.status for r in non_accepted}) == 1


def _parse_float(s: str) -> float | None:
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None
