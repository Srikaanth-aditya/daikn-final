#!/usr/bin/env python3
"""The three-arm comparison on the FiQA corpus.

    python scripts/eval_arms.py             # all three arms
    python scripts/eval_arms.py --arms 1,2  # just some

Arms, all answering the SAME gold set of real FiQA questions with qrels:

  1. central, no agents     one shared Chroma collection, raw hybrid
                            (vector + BM25, ranked by RRF) and an
                            extractive answer. No router, no clearance,
                            no verification.
  2. central + agents       the same central collection; the whole DAIKN
                            pipeline on top of it: intent routing, the
                            clearance filter as a metadata 'where',
                            synthesis and the verification agent.
  3. distributed + agents   six department stores, each in its own Chroma
                            SERVER process on its own port (a simulated
                            cloud), reached over HTTP with a bearer token.

Writes eval/results/arms_fiqa.json with the summaries side by side.
Everything runs offline: no model calls, no API quota.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

FIQA_DB = BACKEND_DIR / "chroma_db_fiqa"
CENTRAL_DB = BACKEND_DIR / "chroma_db_central"
RESULTS = BACKEND_DIR / "eval" / "results"
NODE_DATA = Path("/tmp/arm3_nodes")

TOKEN = os.environ.get("DAIKN_NODE_TOKEN", "arm3-node-token")
NODE_PORTS = {"hr": 8101, "finance": 8102, "legal": 8103,
              "technical": 8104, "operations": 8105, "marketing": 8106}


def _ef():
    from chromadb.utils import embedding_functions
    return embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")


def read_collection(coll, include, batch: int = 4000) -> dict:
    """A full collection read, in pages.

    A single .get() over the full FiQA store trips Chroma's SQLite
    'too many SQL variables' limit above roughly twenty thousand rows,
    so large reads go through limit/offset windows.
    """
    pages = {"ids": [], "documents": [], "metadatas": []}
    embed_pages = []
    want_embeddings = "embeddings" in include
    total = coll.count()
    while len(pages["ids"]) < total:
        page = coll.get(include=list(include), limit=batch, offset=len(pages["ids"]))
        if not page["ids"]:
            break
        pages["ids"].extend(page["ids"])
        pages["documents"].extend(page.get("documents") or [])
        pages["metadatas"].extend(page.get("metadatas") or [])
        if want_embeddings and page.get("embeddings") is not None:
            embed_pages.extend([list(map(float, e)) for e in page["embeddings"]])
    if want_embeddings:
        pages["embeddings"] = embed_pages
    return pages


# ── The central store: one collection with every department's chunks ──

def build_central() -> None:
    """Copy the six department collections into one central collection.

    The embeddings are copied rather than recomputed: the chunk text and
    the embedding model are identical between arms, so recomputing would
    be twenty minutes of CPU to produce the same vectors.
    """
    import chromadb

    central = chromadb.PersistentClient(path=str(CENTRAL_DB))
    target = central.get_or_create_collection("central_node")
    source_db = chromadb.PersistentClient(path=str(FIQA_DB))
    expected = sum(source_db.get_collection(f"{d}_node").count() for d in NODE_PORTS)
    if target.count() not in (0,) and target.count() == expected:
        print(f"   central store already built ({target.count()} chunks)")
        return
    if target.count():
        central.delete_collection("central_node")  # an interrupted copy
        target = central.get_or_create_collection("central_node")
    for dept in NODE_PORTS:
        source = source_db.get_collection(f"{dept}_node")
        chunk = read_collection(source, ["documents", "metadatas", "embeddings"])
        for begin in range(0, len(chunk["ids"]), 512):
            batch = slice(begin, begin + 512)
            target.upsert(
                ids=chunk["ids"][batch],
                documents=chunk["documents"][batch],
                metadatas=chunk["metadatas"][batch],
                embeddings=chunk["embeddings"][batch],
            )
        print(f"   central <- {dept}: {target.count()} chunks total")


# ── Arm 1: raw hybrid retrieval over the central store, no agents ─────

def fuse(vector: list, keyword: list, top: int = 8) -> list:
    """Reciprocal-rank fusion — the same rule the pipeline's fusion stage."""
    scores, seen = {}, {}
    for rank, match in enumerate(vector):
        key = match.get("id")
        scores[key] = scores.get(key, 0.0) + 1.0 / (60 + rank + 1)
        seen[key] = match
    for rank, match in enumerate(keyword):
        key = match.get("id")
        scores[key] = scores.get(key, 0.0) + 1.0 / (60 + rank + 1)
        seen[key] = match
    for key, match in seen.items():
        match["fusion_score"] = round(scores[key], 5)
    return sorted(seen.values(), key=lambda m: -m["fusion_score"])[:top]


def arm1_answer(chunks: list) -> str:
    """The extractive answer the fallback writes — no model, no checks."""
    lines = []
    for c in chunks:
        meta = c.get("meta", {})
        lines.append(f"• [{meta.get('department', '?').upper()} - {meta.get('title', 'Document')}]:\n  {c['text']}")
    return "Summary of retrieved departmental records:\n\n" + "\n\n".join(lines)


def run_arm1() -> dict:
    import chromadb
    from rank_bm25 import BM25Okapi

    import eval.runner as runner
    from eval.gold_set_fiqa import GOLD_SET

    # summarize() reads the runner's module-level GOLD_SET for the count.
    runner.GOLD_SET = GOLD_SET

    coll = chromadb.PersistentClient(path=str(CENTRAL_DB)).get_collection("central_node")
    index = read_collection(coll, ["documents", "metadatas"])
    bm25 = BM25Okapi([d.lower().split() for d in index["documents"]])
    print(f"   central index: {coll.count()} chunks, BM25 ready")

    items = []
    for gold in GOLD_SET:
        started = time.perf_counter()
        vec = coll.query(query_texts=[gold["question"]], n_results=12)
        vector_hits = [{"id": i, "text": t, "meta": m, "score": round(1 - dist, 4)}
                       for i, t, m, dist in zip(vec["ids"][0], vec["documents"][0],
                                                vec["metadatas"][0], vec["distances"][0])]
        raw = bm25.get_scores(gold["question"].lower().split())
        order = sorted(range(len(raw)), key=lambda i: -raw[i])[:12]
        bm25_hits = [{"id": index["ids"][i], "text": index["documents"][i],
                      "meta": index["metadatas"][i], "score": round(float(raw[i]) / 10, 4)}
                     for i in order if raw[i] > 0]
        candidates = fuse(vector_hits, bm25_hits)
        payload = {
            "answer": arm1_answer(candidates),
            "sources": [{"department": c["meta"].get("department", "").upper()} for c in candidates],
            "verification_verdict": "NONE",
            "confidence": None,
            "telemetry": {"retrieved_matches": [
                {"department": c["meta"].get("department", "").upper(),
                 "title": c["meta"].get("title", ""),
                 "text_snippet": c["text"][:320]}
                for c in candidates]},
        }
        latency = int((time.perf_counter() - started) * 1000)
        items.append(runner.score_item(gold, payload, latency))

    summary = runner.summarize(items, mode="offline")
    summary["llm_synthesis_pct"] = 0.0
    summary["note"] = ("one shared index, hybrid retrieval, no pipeline agents:"
                       " no routing, no clearance filter, no verification")
    return {"name": "Arm 1 — central index, no agents", "summary": summary, "items": items}


# ── Arms 2 and 3: the full pipeline, as subprocesses of the runner ────

def run_runner_arm(label: str, env: dict) -> dict:
    run_env = dict(os.environ)
    run_env.update({k: str(v) for k, v in env.items()})
    runner = subprocess.run(
        [sys.executable, "-m", "eval.runner"], cwd=str(BACKEND_DIR), env=run_env,
        capture_output=True, text=True, timeout=2400,
    )
    if runner.returncode != 0:
        print(runner.stdout[-2000:])
        print(runner.stderr[-2000:])
        raise RuntimeError(f"eval runner failed for {label}")
    return json.loads((RESULTS / label).read_text(encoding="utf-8"))


def start_remote_nodes() -> dict:
    """Six Chroma servers on six ports, each holding one department's store."""
    import chromadb

    # The demo module reads its token from the environment at import time,
    # so the token has to be set BEFORE the import or the server and the
    # copy client end up with different secrets.
    os.environ["DAIKN_NODE_TOKEN"] = TOKEN
    from scripts.remote_node_demo import start_node

    processes = {}
    source_db = chromadb.PersistentClient(path=str(FIQA_DB))
    NODE_DATA.mkdir(exist_ok=True)
    for dept, port in NODE_PORTS.items():
        process = start_node(dept, port, NODE_DATA / dept)
        processes[dept] = process
        client = chromadb.HttpClient(
            host="127.0.0.1", port=port,
            headers={"Authorization": f"Bearer {TOKEN}"})
        collection = client.get_or_create_collection(
            name=f"{dept}_node", embedding_function=_ef())
        source = source_db.get_collection(f"{dept}_node")
        if collection.count() and collection.count() == source.count():
            print(f"   node {dept} on :{port} already populated ({collection.count()})")
            continue
        chunk = read_collection(source, ["documents", "metadatas", "embeddings"])
        for begin in range(0, len(chunk["ids"]), 512):
            batch = slice(begin, begin + 512)
            collection.upsert(
                ids=chunk["ids"][batch],
                documents=chunk["documents"][batch],
                metadatas=chunk["metadatas"][batch],
                embeddings=chunk["embeddings"][batch],
            )
        count = collection.count()
        if count != source.count():
            raise RuntimeError(f"{dept}: {count} copied, expected {source.count()}")
        print(f"   node {dept} on :{port} — {count} chunks")
    return processes


def config_all_remote() -> str:
    """Point every department at its simulated-cloud server."""
    import yaml

    path = BACKEND_DIR / "config" / "nodes.yaml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    for dept, port in NODE_PORTS.items():
        config["nodes"][dept] = {
            "host": "127.0.0.1", "port": port, "auth_token": TOKEN,
            "department": dept, "enabled": True, "timeout": 30.0, "retry_attempts": 2,
        }
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path.read_text(encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the three-arm comparison.")
    parser.add_argument("--arms", default="1,2,3")
    args = parser.parse_args()
    wanted = {a.strip() for a in args.arms.split(",")}

    RESULTS.mkdir(exist_ok=True)
    original_config = (BACKEND_DIR / "config" / "nodes.yaml").read_text(encoding="utf-8")
    nodes = None
    results = {}

    try:
        if "1" in wanted or "2" in wanted:
            print("1. the central store (copies chunk vectors, no re-embedding)")
            build_central()
        if "1" in wanted:
            print("2. arm 1 — central index, no agents")
            results["arm1"] = run_arm1()

        if "2" in wanted:
            print("3. arm 2 — central index + the full agent pipeline")
            arm2_result = run_runner_arm("metrics_arm2_fiqa.json", {
                "DAIKN_EVAL_MODE": "offline", "DAIKN_EVAL_GOLD": "fiqa",
                "DAIKN_CENTRAL": "1", "DAIKN_CHROMA_DIR": str(CENTRAL_DB),
                "DAIKN_EVAL_PORT": "8014", "DAIKN_EVAL_OUT": "metrics_arm2_fiqa.json",
            })
            results["arm2"] = {"name": "Arm 2 — central index, the full agent pipeline",
                               "summary": arm2_result["summary"]}

        if "3" in wanted:
            print("4. arm 3 — six department stores on six server processes")
            nodes = start_remote_nodes()
            print("   pointing nodes.yaml at the six servers")
            config_all_remote()
            arm3_result = run_runner_arm("metrics_arm3_fiqa.json", {
                "DAIKN_EVAL_MODE": "offline", "DAIKN_EVAL_GOLD": "fiqa",
                "DAIKN_EVAL_PORT": "8015", "DAIKN_EVAL_OUT": "metrics_arm3_fiqa.json",
            })
            results["arm3"] = {"name": "Arm 3 — distributed: six stores, six ports, the full pipeline",
                               "summary": arm3_result["summary"]}

        payload = {
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "corpus": "backend/data/fiqa (FiQA-2018, 57.6k passages)",
            "gold_set": "gold_set_fiqa (28 real questions with qrels; 5 are refusals)",
            "eval_mode": "offline (no model calls)",
            "arms": {key: {"name": arm["name"], "summary": arm["summary"]}
                     for key, arm in results.items()},
        }
        out = RESULTS / "arms_fiqa.json"
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"\nwrote {out.name}")
        for key, arm in results.items():
            s = arm["summary"]
            print(f"{arm['name']}\n   recall={s['context_recall_pct']} source={s['source_found_pct']} "
                  f"grounded={s['answer_grounding_pct']} refused={s['access_refused_pct']} "
                  f"leaks={s['rbac_leaks']} p50={s['latency_p50_ms']}ms")
        return 0
    finally:
        (BACKEND_DIR / "config" / "nodes.yaml").write_text(original_config, encoding="utf-8")
        if nodes:
            for process in nodes.values():
                process.terminate()
            print("stopped the six nodes")


if __name__ == "__main__":
    sys.exit(main())
