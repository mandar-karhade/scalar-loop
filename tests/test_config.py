"""Tests for the YAML config loader and validator."""

from __future__ import annotations

import pathlib

import pytest

from scalar_loop import config as cfg


_MINIMAL = """\
goal: "Shrink bundle"
scope:
  - "src/**/*.ts"
metric:
  command: "echo 100"
  direction: "lower"
guard:
  command: "true"
"""


def _write(tmp_path: pathlib.Path, body: str) -> pathlib.Path:
    p = tmp_path / "scalar-loop.yaml"
    p.write_text(body, encoding="utf-8")
    return p


def test_minimal_valid_config(tmp_path: pathlib.Path) -> None:
    c = cfg.load(_write(tmp_path, _MINIMAL))
    assert c.goal == "Shrink bundle"
    assert c.scope == ("src/**/*.ts",)
    assert c.metric.command == "echo 100"
    assert c.metric.direction == "lower"
    assert c.guard.mode == "pass_fail"
    assert c.max_iterations == 50
    assert c.plateau_patience == 15


def test_missing_goal(tmp_path: pathlib.Path) -> None:
    bad = _MINIMAL.replace('goal: "Shrink bundle"\n', "")
    with pytest.raises(cfg.ConfigError, match="goal"):
        cfg.load(_write(tmp_path, bad))


def test_empty_scope(tmp_path: pathlib.Path) -> None:
    bad = _MINIMAL.replace('  - "src/**/*.ts"\n', "")
    with pytest.raises(cfg.ConfigError, match="scope"):
        cfg.load(_write(tmp_path, bad))


def test_invalid_direction(tmp_path: pathlib.Path) -> None:
    bad = _MINIMAL.replace('direction: "lower"', 'direction: "sideways"')
    with pytest.raises(cfg.ConfigError, match="direction"):
        cfg.load(_write(tmp_path, bad))


def test_invalid_guard_mode(tmp_path: pathlib.Path) -> None:
    body = _MINIMAL + 'guard:\n  command: "true"\n  mode: "wrong"\n'
    # last guard block wins in yaml merge semantics — rewrite cleanly
    full = """\
goal: "x"
scope: ["src/**/*.ts"]
metric: { command: "echo 1", direction: "higher" }
guard: { command: "true", mode: "wrong" }
"""
    with pytest.raises(cfg.ConfigError, match="guard.mode"):
        cfg.load(_write(tmp_path, full))


def test_plateau_patience_exceeds_max_iterations(tmp_path: pathlib.Path) -> None:
    body = _MINIMAL + "max_iterations: 5\nplateau_patience: 100\n"
    with pytest.raises(cfg.ConfigError, match="plateau_patience"):
        cfg.load(_write(tmp_path, body))


def test_harness_section(tmp_path: pathlib.Path) -> None:
    body = _MINIMAL + "harness:\n  sealed:\n    - verify.sh\n    - tests/**\n"
    c = cfg.load(_write(tmp_path, body))
    assert c.harness.sealed == ("verify.sh", "tests/**")


def test_agent_section_defaults(tmp_path: pathlib.Path) -> None:
    c = cfg.load(_write(tmp_path, _MINIMAL))
    assert c.agent.command == "claude -p"
    assert c.agent.prompt_template == "default"
    assert c.agent.timeout_seconds == 1800


def test_agent_section_override(tmp_path: pathlib.Path) -> None:
    body = _MINIMAL + (
        "agent:\n  command: \"my-agent --go\"\n  prompt_template: \"custom\"\n"
        "  timeout_seconds: 60\n"
    )
    c = cfg.load(_write(tmp_path, body))
    assert c.agent.command == "my-agent --go"
    assert c.agent.prompt_template == "custom"
    assert c.agent.timeout_seconds == 60


def test_config_file_not_found(tmp_path: pathlib.Path) -> None:
    with pytest.raises(cfg.ConfigError, match="not found"):
        cfg.load(tmp_path / "nope.yaml")


def test_malformed_yaml(tmp_path: pathlib.Path) -> None:
    p = tmp_path / "bad.yaml"
    p.write_text("goal: [unclosed\n", encoding="utf-8")
    with pytest.raises(cfg.ConfigError, match="YAML parse error"):
        cfg.load(p)
