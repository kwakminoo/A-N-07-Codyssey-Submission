import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

import pytest

from avspec.files import read_jsonl, write_jsonl
from avspec.index import build_chunks, main as index_main
from avspec.parse import main as parse_main
from avspec.search import evaluate, rank_queries, search


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def parsed(tmp_path):
    output = tmp_path / "spec"
    assert parse_main(["--input", str(ROOT / "spec_pkg"), "--output", str(output)]) == 0
    return output


@pytest.fixture
def indexed(parsed, tmp_path):
    output = tmp_path / "index"
    assert index_main(["--input", str(parsed), "--output", str(output)]) == 0
    return output


def test_chunk_schema_counts_and_source_yaml(parsed, tmp_path):
    chunks = build_chunks(parsed)
    assert len(chunks) == 91
    assert {kind: sum(chunk["kind"] == kind for chunk in chunks) for kind in {"con", "sys", "srs", "msg", "sensor", "cpu"}} == {"con": 12, "sys": 16, "srs": 48, "msg": 10, "sensor": 4, "cpu": 1}
    assert all(set(chunk) == {"chunk_id", "kind", "ref_id", "text"} for chunk in chunks)
    source = tmp_path / "renamed-input"
    shutil.copytree(ROOT / "spec_pkg", source)
    hardware = source / "hardware.yaml"
    hardware.write_text(hardware.read_text(encoding="utf-8").replace("관성 센서", "독립입력센서"), encoding="utf-8")
    changed = tmp_path / "changed-parse"
    assert parse_main(["--input", str(source), "--output", str(changed)]) == 0
    assert any("독립입력센서" in chunk["text"] for chunk in build_chunks(changed))


def test_invalid_parse_cannot_be_indexed(tmp_path):
    output = tmp_path / "invalid"
    assert parse_main(["--input", str(ROOT / "spec_pkg_invalid"), "--output", str(output)]) == 1
    with pytest.raises(ValueError, match="successful parse"):
        build_chunks(output)


def test_changed_source_requires_reparse(tmp_path):
    source = tmp_path / "source"
    shutil.copytree(ROOT / "spec_pkg", source)
    parsed = tmp_path / "parsed"
    assert parse_main(["--input", str(source), "--output", str(parsed)]) == 0
    csv_path = source / "conops.csv"
    csv_path.write_text(csv_path.read_text(encoding="utf-8").replace("비행 제어기는", "제어기는", 1), encoding="utf-8")
    with pytest.raises(ValueError, match="run avspec.parse again"):
        build_chunks(parsed)
    assert parse_main(["--input", str(source), "--output", str(parsed)]) == 0
    assert len(build_chunks(parsed)) == 91


@pytest.mark.parametrize("analyzer", ["word", "char_wb"])
def test_official_search_is_offline_and_meets_goal(indexed, monkeypatch, analyzer):
    def deny_network(*args, **kwargs):
        raise AssertionError("search must not contact network or LLM")
    monkeypatch.setattr(socket, "create_connection", deny_network)
    monkeypatch.setattr(socket.socket, "connect", deny_network)
    results, metrics = search(indexed, ROOT / "data/queries_dev.jsonl", 5, analyzer)
    assert len(results) == metrics["queries"] == 30
    assert metrics["hits"] >= 24
    assert metrics["recall_at_k"] == metrics["hits"] / 30
    assert set(metrics) == {"k", "queries", "hits", "recall_at_k", "failures"}
    assert all(set(failure) == {"query_id", "gold_ids", "retrieved_ids"} for failure in metrics["failures"])
    assert metrics["hits"] == sum(result["hit"] for result in results)


def test_gold_ids_change_only_evaluation(indexed, tmp_path):
    queries = read_jsonl(ROOT / "data/queries_dev.jsonl")
    original, _ = search(indexed, ROOT / "data/queries_dev.jsonl", 5)
    for row in queries:
        row["gold_ids"] = ["NO-SUCH-ANSWER"]
    query_path = tmp_path / "changed_answers.jsonl"
    write_jsonl(query_path, queries)
    changed, metrics = search(indexed, query_path, 5)
    assert [row["results"] for row in original] == [row["results"] for row in changed]
    assert metrics["hits"] == 0


def test_ties_and_top_k_are_deterministic():
    chunks = [{"chunk_id": key, "kind": "srs", "ref_id": key, "text": "identical avionics text"} for key in ("c", "a", "b")]
    ranked = rank_queries(chunks, ["avionics", "unseenletters"], 2)
    assert all([row["chunk_id"] for row in result] == ["a", "b"] for result in ranked)
    assert ranked == rank_queries(list(reversed(chunks)), ["avionics", "unseenletters"], 2)
    assert len(rank_queries(chunks, ["avionics"], 10)[0]) == 3
    with pytest.raises(ValueError, match="positive"):
        rank_queries(chunks, ["avionics"], 0)


def test_hit_means_any_gold_ref_id():
    results, metrics = evaluate([{"query_id": "q", "query": "text", "gold_ids": ["wrong", "right"]}], [[{"ref_id": "right"}]], 5)
    assert results[0]["hit"] is True
    assert metrics["hits"] == 1 and metrics["recall_at_k"] == 1.0


def test_cli_reproducibility(parsed, tmp_path):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    outputs = []
    for run in (1, 2):
        index, output = tmp_path / f"index{run}", tmp_path / f"search{run}"
        for command in (
            ["avspec.index", "--input", str(parsed), "--output", str(index)],
            ["avspec.search", "--index", str(index), "--queries", str(ROOT / "data/queries_dev.jsonl"), "--top-k", "5", "--output", str(output)],
        ):
            result = subprocess.run([sys.executable, "-m", *command], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
            assert result.returncode == 0, result.stderr
        outputs.append((index, output))
    for filename, position in (("chunks.jsonl", 0), ("retrieval_results.jsonl", 1), ("retrieval_metrics.json", 1)):
        assert (outputs[0][position] / filename).read_bytes() == (outputs[1][position] / filename).read_bytes()


@pytest.mark.parametrize("module,args", [("avspec.index", ["--input", "missing", "--output", "out"]), ("avspec.search", ["--index", "missing", "--queries", "missing", "--top-k", "5", "--output", "out"]), ("avspec.search", ["--index", "missing", "--queries", "missing", "--top-k", "0", "--output", "out"])])
def test_cli_errors_are_nonzero_without_traceback(tmp_path, module, args):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(ROOT)}
    result = subprocess.run([sys.executable, "-m", module, *args], cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode != 0
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("row", [{}, {"query_id": "q", "query": "", "gold_ids": ["SRS-001"]}, {"query_id": "q", "query": "valid", "gold_ids": "SRS-001"}])
def test_query_validation(indexed, tmp_path, row):
    path = tmp_path / "bad.jsonl"
    path.write_text(json.dumps(row), encoding="utf-8")
    with pytest.raises(ValueError):
        search(indexed, path, 5)
