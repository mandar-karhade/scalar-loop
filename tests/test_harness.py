"""Tests for the harness integrity guarantee.

These tests prove the structural claim: if the agent modifies a sealed
file, verify_integrity raises HarnessTampered. A prompt cannot disable it.
"""

from __future__ import annotations

import pathlib

import pytest

from scalar_loop import harness


def test_seal_and_verify_clean(tmp_path: pathlib.Path) -> None:
    (tmp_path / "verify.sh").write_text("#!/bin/sh\necho 42\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "t1.py").write_text("x = 1\n", encoding="utf-8")

    manifest = harness.seal(tmp_path, ["verify.sh", "tests/**"])
    assert {f.path for f in manifest.files} == {"verify.sh", "tests/t1.py"}

    # Clean state must pass
    harness.verify_integrity(tmp_path, manifest)


def test_tamper_detected_on_sealed_file(tmp_path: pathlib.Path) -> None:
    target = tmp_path / "verify.sh"
    target.write_text("#!/bin/sh\necho 100\n", encoding="utf-8")

    manifest = harness.seal(tmp_path, ["verify.sh"])

    # Agent "cheats" by changing the verifier to emit a better metric
    target.write_text("#!/bin/sh\necho 999999\n", encoding="utf-8")

    with pytest.raises(harness.HarnessTampered) as ei:
        harness.verify_integrity(tmp_path, manifest)

    assert "verify.sh" in str(ei.value)
    assert "hash changed" in str(ei.value)


def test_deleted_sealed_file_is_tamper(tmp_path: pathlib.Path) -> None:
    (tmp_path / "verify.sh").write_text("echo 1\n", encoding="utf-8")
    manifest = harness.seal(tmp_path, ["verify.sh"])

    (tmp_path / "verify.sh").unlink()

    with pytest.raises(harness.HarnessTampered) as ei:
        harness.verify_integrity(tmp_path, manifest)
    assert "file missing" in str(ei.value)


def test_empty_glob_refuses_to_seal(tmp_path: pathlib.Path) -> None:
    # Pattern matches nothing — we must not silently pin an empty manifest
    with pytest.raises(harness.HarnessError):
        harness.build_manifest(tmp_path, ["nonexistent/**"])


def test_manifest_roundtrip(tmp_path: pathlib.Path) -> None:
    (tmp_path / "a.txt").write_text("a\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("b\n", encoding="utf-8")

    written = harness.seal(tmp_path, ["*.txt"])
    loaded = harness.read_manifest(tmp_path)

    assert loaded.as_dict() == written.as_dict()


def test_nonsealed_file_change_is_allowed(tmp_path: pathlib.Path) -> None:
    (tmp_path / "sealed.sh").write_text("echo 1\n", encoding="utf-8")
    (tmp_path / "code.py").write_text("x = 1\n", encoding="utf-8")
    manifest = harness.seal(tmp_path, ["sealed.sh"])

    # Modifying a non-sealed file is fine
    (tmp_path / "code.py").write_text("x = 2\n", encoding="utf-8")
    harness.verify_integrity(tmp_path, manifest)
