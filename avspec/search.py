import argparse
import json
from pathlib import Path
import sys

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from avspec.files import read_jsonl, write_json, write_jsonl


def rank_queries(chunks: list[dict], queries: list[str], k: int, analyzer: str = "char_wb") -> list[list[dict]]:
    if k <= 0:
        raise ValueError("top-k must be positive")
    if analyzer not in {"word", "char_wb"}:
        raise ValueError("analyzer must be word or char_wb")
    if not chunks or any(any(not isinstance(chunk.get(key), str) or not chunk[key] for key in ("chunk_id", "kind", "ref_id", "text")) or chunk["kind"] not in {"con", "sys", "srs", "msg", "sensor", "cpu"} for chunk in chunks):
        raise ValueError("valid nonempty chunks required")
    if len({chunk["chunk_id"] for chunk in chunks}) != len(chunks):
        raise ValueError("duplicate chunk_id")
    if any(not isinstance(query, str) or not query.strip() for query in queries):
        raise ValueError("query must be a nonempty string")
    if not queries:
        return []
    vectorizer = TfidfVectorizer(analyzer=analyzer, ngram_range=(2, 5) if analyzer == "char_wb" else (1, 2), lowercase=True)
    matrix = vectorizer.fit_transform([chunk["text"] for chunk in chunks])
    similarities = cosine_similarity(vectorizer.transform(queries), matrix)
    ranked = []
    for scores in similarities:
        positions = sorted(range(len(chunks)), key=lambda position: (-float(scores[position]), chunks[position]["chunk_id"]))[:k]
        ranked.append([{"chunk_id": chunks[position]["chunk_id"], "kind": chunks[position]["kind"], "ref_id": chunks[position]["ref_id"], "score": float(scores[position])} for position in positions])
    return ranked


def evaluate(queries: list[dict], ranked: list[list[dict]], k: int) -> tuple[list[dict], dict]:
    results, failures = [], []
    for query, matches in zip(queries, ranked, strict=True):
        retrieved_ids = [match["ref_id"] for match in matches]
        hit = bool(set(query["gold_ids"]) & set(retrieved_ids))
        results.append({"query_id": query["query_id"], "query": query["query"], "results": matches, "retrieved_ids": retrieved_ids, "hit": hit})
        if not hit:
            failures.append({"query_id": query["query_id"], "gold_ids": query["gold_ids"], "retrieved_ids": retrieved_ids})
    hits = len(queries) - len(failures)
    return results, {"k": k, "queries": len(queries), "hits": hits, "recall_at_k": hits / len(queries) if queries else 0.0, "failures": failures}


def search(index: Path, query_path: Path, k: int, analyzer: str = "char_wb") -> tuple[list[dict], dict]:
    chunks = read_jsonl(index / "chunks.jsonl")
    queries = read_jsonl(query_path)
    if not queries:
        raise ValueError("queries file is empty")
    for query in queries:
        if not isinstance(query.get("query_id"), str) or not query["query_id"] or not isinstance(query.get("query"), str) or not query["query"].strip() or not isinstance(query.get("gold_ids"), list) or not query["gold_ids"] or any(not isinstance(ref_id, str) or not ref_id for ref_id in query["gold_ids"]):
            raise ValueError("each query requires query_id, query and nonempty gold_ids")
    if len({query["query_id"] for query in queries}) != len(queries):
        raise ValueError("duplicate query_id")
    ranked = rank_queries(chunks, [query["query"] for query in queries], k, analyzer)
    return evaluate(queries, ranked, k)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Offline TF-IDF cosine retrieval and post-search evaluation")
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--queries", type=Path, required=True)
    parser.add_argument("--top-k", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--analyzer", choices=("word", "char_wb"), default="char_wb")
    args = parser.parse_args(argv)
    if args.top_k <= 0:
        parser.error("--top-k must be positive")
    try:
        results, metrics = search(args.index, args.queries, args.top_k, args.analyzer)
        args.output.mkdir(parents=True, exist_ok=True)
        write_jsonl(args.output / "retrieval_results.jsonl", results)
        write_json(args.output / "retrieval_metrics.json", metrics)
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
        print(f"[Fail] search: {exc}", file=sys.stderr)
        return 1
    print(f"[Pass] queries={metrics['queries']} hits={metrics['hits']} Recall@{args.top_k}={metrics['recall_at_k']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
