"""Config loader and validator for scalar-loop.

The config is a single YAML file (default: scalar-loop.yaml) at the root
of the target repository. It is parsed into typed dataclasses, validated
eagerly, and then passed immutably through the rest of the pipeline.

All validation happens here. Downstream modules assume a valid Config.
"""

from __future__ import annotations

import dataclasses
import pathlib
from dataclasses import dataclass, field
from typing import Any

import yaml


class ConfigError(ValueError):
    """Raised when the config is malformed or internally inconsistent."""


_ALLOWED_DIRECTIONS = {"higher", "lower"}
_ALLOWED_GUARD_MODES = {"pass_fail", "metric"}


@dataclass(frozen=True)
class MetricConfig:
    command: str
    direction: str  # "higher" or "lower"
    # Optional: a regex with a single capturing group that extracts the
    # numeric value from the command's stdout. If absent, the last numeric
    # token in stdout is used.
    extract_pattern: str | None = None


@dataclass(frozen=True)
class GuardConfig:
    command: str
    # "pass_fail" -> exit code 0 = pass, nonzero = fail.
    # "metric"    -> guard output must also be numeric; only accept if
    #                the guard metric did not regress from baseline.
    mode: str = "pass_fail"
    # If mode is "metric", extract a number like MetricConfig does.
    extract_pattern: str | None = None


@dataclass(frozen=True)
class HarnessConfig:
    # Files that the agent is NOT allowed to modify. Their SHA-256 is
    # pinned at loop start; any drift aborts the run.
    sealed: tuple[str, ...] = ()


@dataclass(frozen=True)
class AgentConfig:
    # Shell command to invoke the agent. Must accept stdin (prompt) and
    # operate on the working directory (the target repo).
    command: str = "claude -p"
    # Optional override prompt template name. "default" uses the built-in
    # scalar-loop prompt. Custom names refer to files under .scalar-loop/prompts/.
    prompt_template: str = "default"
    # Hard timeout for a single agent invocation, in seconds.
    timeout_seconds: int = 1800


@dataclass(frozen=True)
class Config:
    goal: str
    scope: tuple[str, ...]
    metric: MetricConfig
    guard: GuardConfig
    harness: HarnessConfig
    agent: AgentConfig
    max_iterations: int = 50
    plateau_patience: int = 15
    timeout_seconds: int = 600  # per-iteration wall-clock budget
    # Absolute path to the config file (populated by load()); useful for
    # resolving relative paths like scope globs.
    source_path: pathlib.Path | None = None

    # --------- dict round-trip helpers ---------

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        # source_path isn't part of the serialized schema
        d.pop("source_path", None)
        return d


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def load(path: str | pathlib.Path) -> Config:
    """Load and validate a scalar-loop config file.

    Raises ConfigError with a human-readable message on any problem.
    """
    p = pathlib.Path(path).expanduser().resolve()
    if not p.is_file():
        raise ConfigError(f"Config file not found: {p}")

    try:
        with p.open("r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ConfigError(f"YAML parse error in {p}: {e}") from e

    if not isinstance(raw, dict):
        raise ConfigError(
            f"Config root must be a mapping, got {type(raw).__name__}"
        )

    return _from_dict(raw, source_path=p)


def _from_dict(d: dict[str, Any], source_path: pathlib.Path | None = None) -> Config:
    # Required top-level keys
    _require_keys(d, ["goal", "scope", "metric", "guard"], context="config root")

    goal = _require_str(d["goal"], "goal")
    if not goal.strip():
        raise ConfigError("goal must be a non-empty string")

    scope = _require_str_list(d["scope"], "scope")
    if not scope:
        raise ConfigError("scope must contain at least one glob pattern")

    metric = _parse_metric(d["metric"])
    guard = _parse_guard(d["guard"])
    harness = _parse_harness(d.get("harness"))
    agent = _parse_agent(d.get("agent"))

    max_iterations = _opt_positive_int(d.get("max_iterations"), "max_iterations", 50)
    plateau_patience = _opt_positive_int(
        d.get("plateau_patience"), "plateau_patience", 15
    )
    timeout_seconds = _opt_positive_int(
        d.get("timeout_seconds"), "timeout_seconds", 600
    )

    if plateau_patience > max_iterations:
        raise ConfigError(
            f"plateau_patience ({plateau_patience}) cannot exceed "
            f"max_iterations ({max_iterations})"
        )

    return Config(
        goal=goal,
        scope=tuple(scope),
        metric=metric,
        guard=guard,
        harness=harness,
        agent=agent,
        max_iterations=max_iterations,
        plateau_patience=plateau_patience,
        timeout_seconds=timeout_seconds,
        source_path=source_path,
    )


# ---------------------------------------------------------------------------
# Section parsers
# ---------------------------------------------------------------------------


def _parse_metric(raw: Any) -> MetricConfig:
    if not isinstance(raw, dict):
        raise ConfigError("metric must be a mapping with keys: command, direction")
    _require_keys(raw, ["command", "direction"], context="metric")

    command = _require_str(raw["command"], "metric.command")
    direction = _require_str(raw["direction"], "metric.direction")
    if direction not in _ALLOWED_DIRECTIONS:
        raise ConfigError(
            f"metric.direction must be one of {sorted(_ALLOWED_DIRECTIONS)}, "
            f"got {direction!r}"
        )
    extract = raw.get("extract_pattern")
    if extract is not None and not isinstance(extract, str):
        raise ConfigError("metric.extract_pattern must be a string if provided")

    return MetricConfig(
        command=command,
        direction=direction,
        extract_pattern=extract,
    )


def _parse_guard(raw: Any) -> GuardConfig:
    if not isinstance(raw, dict):
        raise ConfigError("guard must be a mapping with key: command")
    _require_keys(raw, ["command"], context="guard")

    command = _require_str(raw["command"], "guard.command")
    mode = raw.get("mode", "pass_fail")
    if not isinstance(mode, str):
        raise ConfigError("guard.mode must be a string")
    if mode not in _ALLOWED_GUARD_MODES:
        raise ConfigError(
            f"guard.mode must be one of {sorted(_ALLOWED_GUARD_MODES)}, "
            f"got {mode!r}"
        )
    extract = raw.get("extract_pattern")
    if extract is not None and not isinstance(extract, str):
        raise ConfigError("guard.extract_pattern must be a string if provided")
    if mode == "metric" and extract is None:
        # Not strictly required - verify.py can fall back to last-number
        # extraction - but warn via ConfigError to force explicit intent.
        pass

    return GuardConfig(command=command, mode=mode, extract_pattern=extract)


def _parse_harness(raw: Any) -> HarnessConfig:
    if raw is None:
        return HarnessConfig()
    if not isinstance(raw, dict):
        raise ConfigError("harness must be a mapping if present")
    sealed = raw.get("sealed", [])
    sealed_list = _require_str_list(sealed, "harness.sealed", allow_empty=True)
    return HarnessConfig(sealed=tuple(sealed_list))


def _parse_agent(raw: Any) -> AgentConfig:
    if raw is None:
        return AgentConfig()
    if not isinstance(raw, dict):
        raise ConfigError("agent must be a mapping if present")
    command = raw.get("command", "claude -p")
    prompt_template = raw.get("prompt_template", "default")
    timeout_seconds = _opt_positive_int(
        raw.get("timeout_seconds"), "agent.timeout_seconds", 1800
    )
    if not isinstance(command, str) or not command.strip():
        raise ConfigError("agent.command must be a non-empty string")
    if not isinstance(prompt_template, str) or not prompt_template.strip():
        raise ConfigError("agent.prompt_template must be a non-empty string")
    return AgentConfig(
        command=command,
        prompt_template=prompt_template,
        timeout_seconds=timeout_seconds,
    )


# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------


def _require_keys(d: dict[str, Any], keys: list[str], context: str) -> None:
    missing = [k for k in keys if k not in d]
    if missing:
        raise ConfigError(
            f"{context}: missing required key(s): {', '.join(missing)}"
        )


def _require_str(val: Any, name: str) -> str:
    if not isinstance(val, str):
        raise ConfigError(f"{name} must be a string, got {type(val).__name__}")
    return val


def _require_str_list(val: Any, name: str, allow_empty: bool = False) -> list[str]:
    if not isinstance(val, list):
        raise ConfigError(f"{name} must be a list of strings")
    out: list[str] = []
    for i, item in enumerate(val):
        if not isinstance(item, str):
            raise ConfigError(
                f"{name}[{i}] must be a string, got {type(item).__name__}"
            )
        if not item.strip():
            raise ConfigError(f"{name}[{i}] must not be empty")
        out.append(item)
    if not out and not allow_empty:
        raise ConfigError(f"{name} must contain at least one entry")
    return out


def _opt_positive_int(val: Any, name: str, default: int) -> int:
    if val is None:
        return default
    if isinstance(val, bool) or not isinstance(val, int):
        raise ConfigError(f"{name} must be a positive integer")
    if val <= 0:
        raise ConfigError(f"{name} must be a positive integer, got {val}")
    return val
