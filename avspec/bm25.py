import argparse
from collections import Counter
import math
from pathlib import Path
import re
import sys

from avspec.files import read_jsonl, write_json, write_jsonl
from avspec.search import evaluate


K1, B = 1.5, 0.75


def _tokens(text: str) -> Counter:
    tokens = Counter()
    for word in text.lower().split():
        padded = f" {word} "
        for size in range(2, 6):
            tokens.update(padded[start:start + size] for start in range(len(padded) - size + 1))
    return tokens


def rank_queries(chunks: list[dict], queries: list[str], k: int) -> list[list[dict]]:
    if type(k) is not int or k <= 0:
        raise ValueError("top-k must be a positive integer")
    if not chunks or any(any(not isinstance(chunk.get(key), str) or not chunk[key].strip() for key in ("chunk_id", "kind", "ref_id", "text")) or chunk["kind"] not in {"con", "sys", "srs", "msg", "sensor", "cpu"} for chunk in chunks):
        raise ValueError("valid nonempty chunks required")
    if len({chunk["chunk_id"] for chunk in chunks}) != len(chunks):
        raise ValueError("duplicate chunk_id")
    if any(not isinstance(query, str) or not query.strip() for query in queries):
        raise ValueError("query must be a nonempty string")
    documents = [_tokens(chunk["text"]) for chunk in chunks]
    lengths = [sum(document.values()) for document in documents]
    average = math.fsum(lengths) / len(documents)
    frequencies = Counter(term for document in documents for term in document)
    idf = {term: math.log1p((len(documents) - count + 0.5) / (count + 0.5)) for term, count in frequencies.items()}
    ranked = []
    for query in queries:
        terms = sorted(_tokens(query))
        scores = [math.fsum(idf[term] * document[term] * (K1 + 1) / (document[term] + K1 * (1 - B + B * length / average)) for term in terms if term in document) for document, length in zip(documents, lengths, strict=True)]
        positions = sorted(range(len(chunks)), key=lambda position: (-scores[position], chunks[position]["chunk_id"]))[:k]
        ranked.append([{**{key: chunks[position][key] for key in ("chunk_id", "kind", "ref_id")}, "score": scores[position]} for position in positions])
    return ranked


def query_language(text: str) -> str:
    """Classify query wording only; this function receives no answer IDs."""
    korean, english = bool(re.search(r"[가-힣]", text)), bool(re.search(r"[a-zA-Z]", text))
    return "mixed" if korean and english else "korean" if korean else "english" if english else "other"


def search(index: Path, query_path: Path, k: int) -> tuple[list[dict], dict]:
    chunks, queries = read_jsonl(index / "chunks.jsonl"), read_jsonl(query_path)
    if not queries:
        raise ValueError("queries file is empty")
    for query in queries:
        if not isinstance(query.get("query_id"), str) or not query["query_id"] or not isinstance(query.get("query"), str) or not query["query"].strip() or not isinstance(query.get("gold_ids"), list) or not query["gold_ids"] or any(not isinstance(ref_id, str) or not ref_id for ref_id in query["gold_ids"]):
            raise ValueError("each query requires query_id, query and nonempty gold_ids")
    if len({query["query_id"] for query in queries}) != len(queries):
        raise ValueError("duplicate query_id")
    ranked = rank_queries(chunks, [query["query"] for query in queries], k)
    results, metrics = evaluate(queries, ranked, k)
    metrics["bm25"] = {"k1": K1, "b": B, "tokenizer": "lowercase whitespace-boundary character 2-5 grams", "query_tf": "unique terms", "idf": "log(1 + (N - df + 0.5) / (df + 0.5))", "tie_break": "chunk_id ascending", "chunks": len(chunks)}
    metrics["by_query_language"] = {}
    for language in ("korean", "english", "mixed", "other"):
        group = [row for row in results if query_language(row["query"]) == language]
        hits = sum(row["hit"] for row in group)
        metrics["by_query_language"][language] = {"queries": len(group), "hits": hits, "recall_at_k": hits / len(group) if group else 0.0}
    return results, metrics


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Offline bonus BM25 comparison; official TF-IDF baseline is unchanged")
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--queries", type=Path, required=True)
    parser.add_argument("--top-k", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.top_k <= 0:
        parser.error("--top-k must be positive")
    try:
        results, metrics = search(args.index, args.queries, args.top_k)
        args.output.mkdir(parents=True, exist_ok=True)
        write_jsonl(args.output / "retrieval_results.jsonl", results)
        write_json(args.output / "retrieval_metrics.json", metrics)
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
        print(f"[Fail] bm25: {exc}", file=sys.stderr)
        return 1
    print(f"[Pass] BM25 queries={metrics['queries']} hits={metrics['hits']} Recall@{args.top_k}={metrics['recall_at_k']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
