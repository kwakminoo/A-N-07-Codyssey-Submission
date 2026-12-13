import hashlib
import json
from pathlib import Path

import pytest

from scripts.build_submission import DOC_FILES, ROOT_FILES, build


@pytest.fixture
def materials(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    for name in [*ROOT_FILES, *("docs/" + name for name in DOC_FILES)]:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("authored fixture\n", encoding="utf-8")
    for package in ("avspec", "avagent", "avtrace", "avreview", "avmbd", "aveval"):
        (root / package).mkdir()
        (root / package / "__init__.py").write_text("fixture = True\n")
    for name, text in {
        "configs/agent.yaml": "provider: fixture\n",
        "configs/review_policy.yaml": "status: pending\n",
        "docs/REPORT.md": "# Incomplete fixture report\n",
        "docs/PROVIDED_README.md": "provided instructions\n",
        "spec_pkg/input.csv": "provided\n",
        "spec_pkg_invalid/input.csv": "invalid fixture\n",
        "data/queries_dev.jsonl": "{}\n",
        "plant/plant.py": "fixture = True\n",
        "출력_규격.md": "provided format\n",
        "outputs/arch/architecture.json": "{}\n",
        "llm_cache/prompt.json": '{"origin":"fixture_only"}\n',
        "llm_cache_run2/second.json": '{"origin":"fixture_only"}\n',
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    for name in ("notebooks", "generated", "generated_tests", "designed_tests"):
        (root / name).mkdir()
        (root / name / ".gitkeep").write_text("")
    return root


def test_source_only_keeps_new_packages_and_configs_but_no_materials(materials, tmp_path):
    target = tmp_path / "source"
    manifest = build(target, root=materials)
    assert "avreview/__init__.py" in manifest and "aveval/__init__.py" in manifest
    assert "configs/review_policy.yaml" in manifest
    for name in ("spec_pkg", "outputs", "llm_cache", "docs/REPORT.md"):
        assert not (target / name).exists()


def test_private_delivery_preserves_actual_cache_and_reports_missing_artifacts(materials, tmp_path):
    target = tmp_path / "delivery"
    manifest = build(target, root=materials, mode="private-delivery")
    for name in ("spec_pkg/input.csv", "outputs/arch/architecture.json", "llm_cache/prompt.json", "llm_cache_run2/second.json", "docs/REPORT.md", "출력_규격.md"):
        assert (target / name).read_bytes() == (materials / name).read_bytes()
    for name, expected in manifest.items():
        assert hashlib.sha256((target / name).read_bytes()).hexdigest() == expected
    status = json.loads((target / "SUBMISSION_STATUS.json").read_text(encoding="utf-8"))
    assert status["assessment"] == "file_presence_only"
    assert status["complete"] is False
    assert {"notebooks", "generated", "generated_tests", "designed_tests"} <= set(status["missing"])
    assert not (target / "generated/.gitkeep").exists()
    publication = json.loads((target / "PUBLICATION_REVIEW.json").read_text(encoding="utf-8"))
    assert publication["publication_allowed"] is False
    assert publication["private_delivery_only"] is True
    assert publication["rights_unconfirmed"]["llm_cache"]
    assert publication["rights_unconfirmed"]["provided_materials"]


def test_readme_placeholders_do_not_count_as_generated_artifacts_or_notebooks(materials, tmp_path):
    for name in ("notebooks", "generated", "generated_tests", "designed_tests"):
        (materials / name / "README.md").write_text("Not generated yet\n")
    target = tmp_path / "delivery"
    build(target, root=materials, mode="private-delivery")
    status = json.loads((target / "SUBMISSION_STATUS.json").read_text(encoding="utf-8"))
    assert {"notebooks", "generated", "generated_tests", "designed_tests"} <= set(status["missing"])


def test_private_delivery_excludes_history_keys_photos_and_eval(materials, tmp_path):
    forbidden = (".git/config", ".env", "eval_data/answer_key.json", "outputs/photo.jpg", "docs/key.pem", "llm_cache/token.key", "data/.env.local", "A-N-07_전체내용_사진원문.md", "docs/A-N-07_전체내용_사진원문.md", "outputs/A-N-07_archive/blob.txt")
    for name in forbidden:
        path = materials / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("must not be copied\n")
    target = tmp_path / "delivery"
    build(target, root=materials, mode="private-delivery")
    assert all(not (target / name).exists() for name in forbidden)


@pytest.mark.parametrize("content", ["nvapi-" + "x" * 64, "-----BEGIN " + "PRIVATE KEY-----\nmaterial", "Authorization: Bearer " + "x" * 50], ids=["nvidia_token", "private_key", "authorization"])
def test_credentials_fail_before_creating_output(materials, tmp_path, content):
    (materials / "outputs/secret.txt").write_text(content)
    output = tmp_path / "rejected"
    with pytest.raises(ValueError, match="credential"):
        build(output, root=materials, mode="private-delivery")
    assert not output.exists()


def test_changed_provided_manifest_fails_before_copy(materials, tmp_path):
    digest = hashlib.sha256((materials / "spec_pkg/input.csv").read_bytes()).hexdigest()
    (materials / "docs/provided_manifest.json").write_text(json.dumps({"files": {"spec_pkg/input.csv": digest}}))
    (materials / "spec_pkg/input.csv").write_text("changed\n")
    with pytest.raises(ValueError, match="integrity"):
        build(tmp_path / "candidate", root=materials, mode="private-delivery")


def test_symlink_input_and_protected_destination_are_rejected(materials, tmp_path, monkeypatch):
    outside = tmp_path / "outside.txt"
    outside.write_text("outside\n")
    link = materials / "outputs/link.txt"
    link.write_text("link-like input\n")
    is_symlink = Path.is_symlink
    with monkeypatch.context() as patch:
        patch.setattr(Path, "is_symlink", lambda path: path == link or is_symlink(path))
        with pytest.raises(ValueError, match="Symlink"):
            build(tmp_path / "candidate", root=materials, mode="private-delivery")
    link.unlink()
    for name in ("outputs/new", "generated/new", "llm_cache/new", "avmbd/new"):
        with pytest.raises(ValueError, match="inside source"):
            build(materials / name, root=materials, mode="private-delivery")


def test_symlink_destination_ancestors_are_rejected(materials, tmp_path, monkeypatch):
    parent = tmp_path / "linked_destination"
    is_symlink = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda path: path == parent or is_symlink(path))
    with pytest.raises(ValueError, match="Symlink"):
        build(parent / "candidate", root=materials, mode="private-delivery")
    assert not parent.exists()


def test_resolved_input_cannot_escape_through_a_reparse_path(materials, tmp_path, monkeypatch):
    entry = materials / "outputs/arch/architecture.json"
    resolve = Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda path, *args, **kwargs: tmp_path / "outside.json" if path == entry else resolve(path, *args, **kwargs))
    with pytest.raises(ValueError, match="escapes"):
        build(tmp_path / "candidate", root=materials, mode="private-delivery")
