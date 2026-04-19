"""scalar-loop command-line entry point.

Subcommands:
    scalar-loop run       — execute the loop against the current repo
    scalar-loop check     — run preconditions only (no agent, no commits)
    scalar-loop version   — print the package version
"""

from __future__ import annotations

import argparse
import pathlib
import sys

from scalar_loop import __version__
from scalar_loop.config import Config, ConfigError, load as load_config
from scalar_loop.precondition import run_preconditions
from scalar_loop.loop import run as run_loop


DEFAULT_CONFIG_NAME = "scalar-loop.yaml"


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "version":
        print(f"scalar-loop {__version__}")
        return 0

    # All other commands need a config
    try:
        config, repo_root = _resolve_config(args)
    except ConfigError as e:
        _err(f"config error: {e}")
        return 2
    except FileNotFoundError as e:
        _err(str(e))
        return 2

    if args.command == "check":
        return _cmd_check(config, repo_root)
    if args.command == "run":
        return _cmd_run(config, repo_root)

    # argparse should prevent this, but be defensive
    parser.print_help()
    return 2


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------


def _cmd_check(config: Config, repo_root: pathlib.Path) -> int:
    print(f"scalar-loop check: {repo_root}")
    report = run_preconditions(config, repo_root)
    print(report.render())
    return 0 if report.ok else 1


def _cmd_run(config: Config, repo_root: pathlib.Path) -> int:
    outcome = run_loop(config, repo_root)
    # Exit 0 if at least one iteration was accepted OR a clean plateau;
    # exit 1 if we bailed out on a hard failure.
    hard_failures = {
        "precondition_failed",
        "harness_seal_failed",
        "harness_tamper_halt",
    }
    if outcome.termination_reason in hard_failures:
        return 1
    return 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="scalar-loop",
        description=(
            "Deterministic autonomous iteration with harness integrity, "
            "precondition gating, and scope enforcement."
        ),
    )
    sub = p.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="run the iteration loop")
    _add_common_args(p_run)

    p_check = sub.add_parser(
        "check", help="run preconditions only (no agent, no commits)"
    )
    _add_common_args(p_check)

    sub.add_parser("version", help="print the version string")

    return p


def _add_common_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--config",
        "-c",
        default=None,
        help=f"Path to config file (default: ./{DEFAULT_CONFIG_NAME})",
    )
    p.add_argument(
        "--repo",
        default=None,
        help="Path to the target git repository (default: current directory)",
    )


def _resolve_config(args: argparse.Namespace) -> tuple[Config, pathlib.Path]:
    repo_root = pathlib.Path(args.repo or ".").resolve()
    if not repo_root.is_dir():
        raise FileNotFoundError(f"repo path does not exist: {repo_root}")

    cfg_path = (
        pathlib.Path(args.config).resolve()
        if args.config
        else repo_root / DEFAULT_CONFIG_NAME
    )
    if not cfg_path.is_file():
        raise FileNotFoundError(
            f"config not found: {cfg_path}. "
            f"Pass --config or create {DEFAULT_CONFIG_NAME} in the repo root."
        )
    config = load_config(cfg_path)
    return config, repo_root


def _err(msg: str) -> None:
    print(f"scalar-loop: {msg}", file=sys.stderr)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
