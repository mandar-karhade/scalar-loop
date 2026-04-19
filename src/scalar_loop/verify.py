"""Metric extraction.

Runs the user's verify command in a subprocess with a hard timeout, captures
stdout/stderr, and extracts a single numeric value according to the rules:

1. If an `extract_pattern` regex is provided, apply it and use group 1.
2. Otherwise, scan stdout for numeric tokens and return the LAST one on
   the LAST line that contains any numeric token.

Both extraction paths enforce a strict numeric shape:
    ^-?[0-9]+(\\.[0-9]+)?$

Anything else (NaN, +inf, "1.2.3", "v0.1") is rejected. A failed extraction
or a nonzero exit code produces a VerifyFailure, not a silent 0.0.
"""

from __future__ import annotations

import pathlib
import re
import subprocess
from dataclasses import dataclass


_NUMERIC_RE = re.compile(r"^-?[0-9]+(?:\.[0-9]+)?$")
# Token-level matcher used when no extract_pattern is supplied.
_NUMERIC_TOKEN_RE = re.compile(r"-?\d+(?:\.\d+)?")


class VerifyError(RuntimeError):
    """Base class for verify-side problems."""


class VerifyTimeout(VerifyError):
    """The verify command exceeded its timeout budget."""


class VerifyFailure(VerifyError):
    """The verify command ran but produced no usable metric."""


@dataclass(frozen=True)
class VerifyResult:
    metric: float
    returncode: int
    stdout: str
    stderr: str


def run_metric(
    command: str,
    cwd: pathlib.Path,
    timeout_seconds: int,
    extract_pattern: str | None = None,
) -> VerifyResult:
    """Execute the verify command and extract a single numeric metric.

    Raises:
        VerifyTimeout: command exceeded timeout
        VerifyFailure: command returned nonzero OR no metric could be extracted
    """
    proc = _run_command(command, cwd, timeout_seconds)

    if proc.returncode != 0:
        raise VerifyFailure(
            f"verify command exited with code {proc.returncode}:\n"
            f"--- stdout ---\n{proc.stdout.strip()}\n"
            f"--- stderr ---\n{proc.stderr.strip()}"
        )

    metric = extract_metric(proc.stdout, extract_pattern)
    return VerifyResult(
        metric=metric,
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
    )


def _run_command(
    command: str, cwd: pathlib.Path, timeout_seconds: int
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        raise VerifyTimeout(
            f"verify command timed out after {timeout_seconds}s: {command}"
        ) from e


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------


def extract_metric(stdout: str, extract_pattern: str | None) -> float:
    """Pull a single numeric value out of stdout. Raises VerifyFailure on miss.

    Contract:
        - If extract_pattern is provided: apply regex with re.search, use group(1).
          If no groups are defined in the pattern, use group(0).
        - If extract_pattern is None: take the LAST numeric token from the
          LAST line that contains any numeric token.
    """
    if stdout is None:
        raise VerifyFailure("verify command produced no output")

    text = stdout

    if extract_pattern is not None:
        match = re.search(extract_pattern, text, flags=re.MULTILINE)
        if not match:
            raise VerifyFailure(
                f"extract_pattern {extract_pattern!r} did not match stdout"
            )
        # Prefer group(1) if the pattern defines any groups
        raw = match.group(1) if match.groups() else match.group(0)
        return _coerce_numeric(raw)

    # Default extraction: last numeric token on the last numeric line
    for line in reversed(text.splitlines()):
        tokens = _NUMERIC_TOKEN_RE.findall(line)
        if tokens:
            return _coerce_numeric(tokens[-1])

    raise VerifyFailure("no numeric token found anywhere in verify stdout")


def _coerce_numeric(raw: str) -> float:
    raw = raw.strip()
    if not _NUMERIC_RE.match(raw):
        raise VerifyFailure(f"extracted value {raw!r} is not a plain number")
    try:
        return float(raw)
    except ValueError as e:  # pragma: no cover - regex already guards this
        raise VerifyFailure(f"could not parse {raw!r} as float") from e


# ---------------------------------------------------------------------------
# Direction comparison
# ---------------------------------------------------------------------------


def is_improvement(new: float, baseline: float, direction: str) -> bool:
    """True if `new` is strictly better than `baseline` under the given direction."""
    if direction == "higher":
        return new > baseline
    if direction == "lower":
        return new < baseline
    raise ValueError(f"unknown direction: {direction!r}")
