import json
from pathlib import Path
import socket

import pytest

from avspec.bm25 import main, rank_queries, search
from avspec.files import read_jsonl, write_jsonl


ROOT = Path(__file__).resolve().parents[1]


def chunks():
    return [
        {"chunk_id": "b", "kind": "srs", "ref_id": "SRS-002", "text": "battery voltage 전압 센서"},
        {"chunk_id": "a", "kind": "srs", "ref_id": "SRS-001", "text": "altitude pressure 고도 센서"},
    ]


def test_bm25_matches_korean_and_english():
    ranked = rank_queries(chunks(), ["전압", "altitude"], 1)
    assert [rows[0]["ref_id"] for rows in ranked] == ["SRS-002", "SRS-001"]
    assert all(rows[0]["score"] > 0 for rows in ranked)


def test_bm25_unknown_ties_and_input_order_are_deterministic():
    corpus = [{**row, "text": "identical text"} for row in chunks()]
    first = rank_queries(corpus, ["identical", "☃☃☃"], 5)
    assert all([row["chunk_id"] for row in rows] == ["a", "b"] for rows in first)
    assert all(row["score"] == 0 for row in first[1])
    assert first == rank_queries(list(reversed(corpus)), ["identical", "☃☃☃"], 5)


@pytest.mark.parametrize("corpus,queries,k", [([], ["test"], 1), (chunks(), [""], 1), (chunks(), [" "], 1), (chunks(), ["test"], 0), (chunks(), ["test"], True)])
def test_bm25_rejects_invalid_inputs(corpus, queries, k):
    with pytest.raises(ValueError):
        rank_queries(corpus, queries, k)


def test_bm25_empty_query_list_and_duplicate_chunks():
    assert rank_queries(chunks(), [], 1) == []
    with pytest.raises(ValueError, match="duplicate"):
        rank_queries([chunks()[0], chunks()[0]], ["battery"], 1)


def test_gold_changes_only_evaluation_and_search_is_offline(tmp_path, monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("BM25 must be offline")
    monkeypatch.setattr(socket, "create_connection", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    write_jsonl(tmp_path / "chunks.jsonl", chunks())
    query_file = tmp_path / "queries.jsonl"
    queries = [{"query_id": "q", "query": "전압", "gold_ids": ["SRS-002"]}]
    write_jsonl(query_file, queries)
    first, metrics = search(tmp_path, query_file, 1)
    assert metrics["hits"] == 1
    queries[0]["gold_ids"] = ["WRONG"]
    write_jsonl(query_file, queries)
    changed, metrics = search(tmp_path, query_file, 1)
    assert first[0]["results"] == changed[0]["results"]
    assert metrics["hits"] == 0
    assert metrics["by_query_language"]["korean"]["queries"] == 1


def test_bm25_cli_reproducibility_and_no_output_on_bad_query(tmp_path):
    index = tmp_path / "index"
    index.mkdir()
    write_jsonl(index / "chunks.jsonl", chunks())
    queries = tmp_path / "queries.jsonl"
    write_jsonl(queries, [{"query_id": "q", "query": "battery", "gold_ids": ["SRS-002"]}])
    for run in ("first", "second"):
        assert main(["--index", str(index), "--queries", str(queries), "--top-k", "5", "--output", str(tmp_path / run)]) == 0
    for name in ("retrieval_results.jsonl", "retrieval_metrics.json"):
        assert (tmp_path / "first" / name).read_bytes() == (tmp_path / "second" / name).read_bytes()
    assert read_jsonl(tmp_path / "first" / "retrieval_results.jsonl")[0]["hit"]
    assert json.loads((tmp_path / "first" / "retrieval_metrics.json").read_text())["bm25"]["k1"] == 1.5
    queries.write_text("", encoding="utf-8")
    assert main(["--index", str(index), "--queries", str(queries), "--top-k", "5", "--output", str(tmp_path / "bad")]) == 1
    assert not (tmp_path / "bad").exists()
