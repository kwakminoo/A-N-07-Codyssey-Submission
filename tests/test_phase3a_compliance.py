import hashlib
import json

import pytest

from scripts.check_compliance import phase3a_rules


def test_phase3a_forbids_direct_api_client(tmp_path):
    (tmp_path / "avtrace").mkdir()
    (tmp_path / "avtrace/check.py").write_text("from openai import OpenAI\n")
    with pytest.raises(ValueError, match="offline"):
        phase3a_rules(tmp_path)


def test_phase3a_detects_changed_phase2_baseline(tmp_path):
    (tmp_path / "avtrace").mkdir()
    (tmp_path / "outputs/phase3a").mkdir(parents=True)
    p = tmp_path / "preserved.json"
    p.write_bytes(b"original")
    baseline = {"preserved.json": hashlib.sha256(p.read_bytes()).hexdigest()}
    (tmp_path / "outputs/phase3a/phase2_baseline_manifest.json").write_text(json.dumps(baseline))
    phase3a_rules(tmp_path)
    p.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Phase2"):
        phase3a_rules(tmp_path)
