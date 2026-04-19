"""Harness integrity — sealed-file SHA-256 pinning.

Purpose: defend against the most common autoresearch failure mode, where
the agent improves the metric by editing the verifier/tests/benchmark
itself instead of the target code. This is Goodhart's Law in action.

Mechanism:
  1. At loop start, the user declares a list of "sealed" file globs
     (typically: verify script, test files, package.json, benchmark fixture).
  2. We expand the globs, record a SHA-256 for each matched file, and store
     the manifest at .scalar-loop/harness.lock.
  3. Before trusting any metric result, we re-hash every sealed file and
     compare to the manifest. Any drift => HarnessTampered.
  4. On tamper, the iteration is rejected and the harness is restored from
     the last known-good committed state. The agent is told what it did.

This is structural, not polite. A prompt that says "please don't edit the
verifier" is not a defense; a hash check is.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
from dataclasses import dataclass
from glob import glob


HARNESS_DIR_NAME = ".scalar-loop"
HARNESS_LOCK_NAME = "harness.lock"


class HarnessError(RuntimeError):
    """Base class for harness-side problems."""


class HarnessTampered(HarnessError):
    """A sealed file's contents changed since the manifest was sealed."""


@dataclass(frozen=True)
class SealedFile:
    path: str          # POSIX path relative to repo root
    sha256: str        # hex digest


@dataclass(frozen=True)
class HarnessManifest:
    files: tuple[SealedFile, ...]

    def as_dict(self) -> dict[str, str]:
        return {f.path: f.sha256 for f in self.files}


# ---------------------------------------------------------------------------
# Core ops
# ---------------------------------------------------------------------------


def expand_sealed_globs(
    repo_root: pathlib.Path, patterns: tuple[str, ...] | list[str]
) -> list[pathlib.Path]:
    """Resolve a list of globs (relative to repo_root) into concrete files.

    Duplicates are removed. Non-file matches (directories, symlinks to
    directories) are skipped silently. Missing patterns (no matches) raise
    HarnessError — we don't want to silently pin nothing.
    """
    out: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()

    for pat in patterns:
        # Absolute anchor against repo_root; use recursive for ** patterns
        abs_pat = str(repo_root / pat)
        matches = glob(abs_pat, recursive=True)
        concrete: list[pathlib.Path] = []
        for m in matches:
            p = pathlib.Path(m).resolve()
            if not p.is_file():
                continue
            if p in seen:
                continue
            seen.add(p)
            concrete.append(p)
        if not concrete:
            raise HarnessError(
                f"sealed pattern {pat!r} matched zero files under {repo_root}"
            )
        out.extend(concrete)

    return sorted(out)


def hash_file(path: pathlib.Path) -> str:
    """SHA-256 of file contents, hex-encoded."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(
    repo_root: pathlib.Path, patterns: tuple[str, ...] | list[str]
) -> HarnessManifest:
    """Build a fresh manifest from the current on-disk state."""
    files = expand_sealed_globs(repo_root, patterns)
    entries = []
    for abs_path in files:
        rel = abs_path.relative_to(repo_root).as_posix()
        entries.append(SealedFile(path=rel, sha256=hash_file(abs_path)))
    return HarnessManifest(files=tuple(entries))


def write_manifest(
    repo_root: pathlib.Path, manifest: HarnessManifest
) -> pathlib.Path:
    """Persist manifest to .scalar-loop/harness.lock."""
    harness_dir = repo_root / HARNESS_DIR_NAME
    harness_dir.mkdir(parents=True, exist_ok=True)
    lock_path = harness_dir / HARNESS_LOCK_NAME
    payload = {"version": 1, "files": manifest.as_dict()}
    lock_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return lock_path


def read_manifest(repo_root: pathlib.Path) -> HarnessManifest:
    """Load the persisted manifest. Raises HarnessError if missing/corrupt."""
    lock_path = repo_root / HARNESS_DIR_NAME / HARNESS_LOCK_NAME
    if not lock_path.is_file():
        raise HarnessError(f"harness manifest not found at {lock_path}")
    try:
        data = json.loads(lock_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise HarnessError(f"harness manifest is corrupt: {e}") from e
    if not isinstance(data, dict) or "files" not in data:
        raise HarnessError(f"harness manifest malformed: {lock_path}")
    files_map = data.get("files", {})
    if not isinstance(files_map, dict):
        raise HarnessError("harness manifest 'files' must be an object")
    entries = tuple(
        SealedFile(path=str(k), sha256=str(v)) for k, v in sorted(files_map.items())
    )
    return HarnessManifest(files=entries)


def verify_integrity(
    repo_root: pathlib.Path, manifest: HarnessManifest
) -> None:
    """Raise HarnessTampered if any sealed file's hash no longer matches.

    Missing files are also a tamper (the agent deleted a verifier).
    """
    violations: list[str] = []
    for entry in manifest.files:
        abs_path = repo_root / entry.path
        if not abs_path.is_file():
            violations.append(f"{entry.path}: file missing")
            continue
        actual = hash_file(abs_path)
        if actual != entry.sha256:
            violations.append(
                f"{entry.path}: hash changed "
                f"(expected {entry.sha256[:12]}…, got {actual[:12]}…)"
            )
    if violations:
        raise HarnessTampered(
            "sealed file tamper detected:\n  - " + "\n  - ".join(violations)
        )


# ---------------------------------------------------------------------------
# Convenience
# ---------------------------------------------------------------------------


def seal(
    repo_root: pathlib.Path, patterns: tuple[str, ...] | list[str]
) -> HarnessManifest:
    """Build and persist a manifest in one call. Returns the manifest."""
    manifest = build_manifest(repo_root, patterns)
    write_manifest(repo_root, manifest)
    return manifest
