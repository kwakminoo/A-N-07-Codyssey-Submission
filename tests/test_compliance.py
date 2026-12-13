import hashlib
import json
from pathlib import Path

import pytest

from scripts.build_submission import build
from scripts.check_compliance import integrity
from scripts.setup_materials import setup

ROOT = Path(__file__).resolve().parents[1]


def test_provided_hash_detects_change(tmp_path):
    (tmp_path / "docs").mkdir()
    for directory in ("spec_pkg", "spec_pkg_invalid", "data", "plant"):
        (tmp_path / directory).mkdir()
    (tmp_path / "archive/spec_pkg").mkdir(parents=True)
    original = b"original\n"
    (tmp_path / "archive/spec_pkg/input.csv").write_bytes(original)
    (tmp_path / "spec_pkg/input.csv").write_bytes(original)
    (tmp_path / "docs/provided_manifest.json").write_text(json.dumps({
        "source_directory": "archive", "files": {"spec_pkg/input.csv": hashlib.sha256(original).hexdigest()}}))
    integrity(tmp_path)
    (tmp_path / "spec_pkg/input.csv").write_text("changed")
    with pytest.raises(ValueError, match="changed"):
        integrity(tmp_path)


def test_submission_excludes_private_data_and_history(tmp_path):
    manifest = build(tmp_path / "candidate")
    candidate = tmp_path / "candidate"
    assert manifest
    assert not any(p.suffix.lower() in {".jpg", ".jpeg", ".png"} for p in candidate.rglob("*"))
    for forbidden in (".git", "spec_pkg", "spec_pkg_invalid", "data", "plant", "outputs", "llm_cache", "A-N-07_전체내용_사진원문.md", "docs/PROVIDED_README.md", "docs/REPORT.md"):
        assert not (candidate / forbidden).exists()
    for name, expected in manifest.items():
        assert hashlib.sha256((candidate / name).read_bytes()).hexdigest() == expected
    with pytest.raises(ValueError, match="new directory"):
        build(candidate)


def test_submission_refuses_source_destination():
    with pytest.raises(ValueError):
        build(ROOT / "spec_pkg/do-not-create")
    assert not (ROOT / "spec_pkg/do-not-create").exists()


def test_material_setup_checks_baseline_before_copying(tmp_path):
    source = tmp_path / "A-N-07_test하네스까지"
    source.mkdir()
    (source / "README.md").write_bytes(b"unchanged\n")
    setup(tmp_path)
    (source / "unexpected.txt").write_text("new unapproved content")
    with pytest.raises(ValueError, match="baseline changed"):
        setup(tmp_path)
    assert not (tmp_path / "unexpected.txt").exists()
