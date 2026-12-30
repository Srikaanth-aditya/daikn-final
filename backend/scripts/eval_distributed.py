#!/usr/bin/env python3
"""Run the gold-set evaluation with one department on a remote server.

    python scripts/eval_distributed.py --department legal --port 8009

What makes this a distributed run:

- this script starts a ChromaDB server for one department on its own
  port, behind its own token
- it copies that department's documents into the node's own store
  (on a real deployment they would be ingested on the node itself)
- it points config/nodes.yaml at the remote server, so the evaluation
  server starts with legal as a REMOTE node: the hub never opens the
  local legal collection, and every legal retrieval travels over HTTP
- it runs the same offline evaluation harness (docs/eval/runner.py)
  and writes eval/results/metrics_distributed.json

The configuration file is restored afterwards, and the node is stopped.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

TOKEN = "eval-node-token"


def sync_corpus(department: str, port: int) -> int:
    """Copy a department's local documents into its remote node's store.

    On a real deployment the department laptop ingests its own documents;
    this script needs the sample corpus, so it copies what the hub holds.
    """
    import chromadb
    from chromadb.utils import embedding_functions

    local = chromadb.PersistentClient(
        path=str(BACKEND_DIR / "chroma_db")
    ).get_collection(f"{department}_node")
    source = local.get(include=["documents", "metadatas"])

    headers = {"Authorization": f"Bearer {TOKEN}"}
    remote = chromadb.HttpClient(host="127.0.0.1", port=port, headers=headers)
    collection = remote.get_or_create_collection(
        name=f"{department}_node",
        embedding_function=embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="all-MiniLM-L6-v2"
        ),
        metadata={"hnsw:space": "cosine"},
    )
    if source.get("documents"):
        collection.upsert(
            ids=source["ids"],
            documents=source["documents"],
            metadatas=source["metadatas"],
        )
    return collection.count()


def mount_remote(department: str, port: int) -> None:
    """Point config/nodes.yaml at the remote server (the hub reads it fresh)."""
    config_path = BACKEND_DIR / "config" / "nodes.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["nodes"][department] = {
        "host": "127.0.0.1", "port": port, "auth_token": TOKEN,
        "department": department, "enabled": True,
        "timeout": 5.0, "retry_attempts": 2,
    }
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the evaluation distributed.")
    parser.add_argument("--department", default="legal",
                        choices=["legal", "marketing", "finance", "hr", "technical", "operations"])
    parser.add_argument("--port", type=int, default=8009)
    args = parser.parse_args()

    config_path = BACKEND_DIR / "config" / "nodes.yaml"
    original_config = config_path.read_text(encoding="utf-8")
    process = None
    ok = 0

    try:
        print(f"1. starting a ChromaDB server for {args.department.upper()} on port {args.port}")
        os.environ["DAIKN_NODE_TOKEN"] = TOKEN  # the demo module starts nodes with it
        from scripts.remote_node_demo import start_node
        process = start_node(
            args.department, args.port,
            Path(f"/tmp/daikn_eval_node_{args.department}"),
        )
        print(f"   node server up (pid {process.pid}), token protected")

        print(f"2. copying the {args.department.upper()} documents into the node's own store")
        chunks = sync_corpus(args.department, args.port)
        print(f"   {chunks} chunk(s) now in {args.department}_node on the remote server")

        print(f"3. pointing config/nodes.yaml at the remote server")
        mount_remote(args.department, args.port)

        print(f"4. running the offline evaluation harness")
        env = dict(os.environ)
        env.update({
            "DAIKN_EVAL_MODE": "offline",
            "DAIKN_EVAL_PORT": "8012",
            "DAIKN_EVAL_OUT": "metrics_distributed.json",
        })
        runner = subprocess.run(
            [sys.executable, "-m", "eval.runner"], cwd=str(BACKEND_DIR),
            env=env, capture_output=True, text=True, timeout=600,
        )
        sys.stdout.write(runner.stdout[-1200:])
        if runner.stdout.strip():
            sys.stdout.write("\n")
        if runner.returncode != 0:
            sys.stdout.write(runner.stderr[-800:])
            return runner.returncode or 1
        ok = 1

        metrics_path = BACKEND_DIR / "eval" / "results" / "metrics_distributed.json"
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        metrics["deployment"] = {
            "distributed": True,
            "nodes": [f"{args.department} on 127.0.0.1:{args.port}, its own ChromaDB "
                      "server process, behind a bearer token"],
            "evidence": ("config/nodes.yaml pointed the hub's " + args.department +
                         " node at the remote server for this run, so the hub never "
                         "opened the local store: every " + args.department +
                         " retrieval went over HTTP to the node's own ChromaDB server"),
            "node_store": str(Path(f"/tmp/daikn_eval_node_{args.department}") / "chroma.sqlite3"),
        }
        metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

        print("\n5. the legal items, retrieved through the remote server")
        for item in metrics["items"]:
            if args.department in item.get("retrieved_departments", []):
                print(f"   {item['id']}: latency={item['latency_ms']}ms "
                      f"sources={item.get('sources')} verdict={item.get('verdict')}")
        s = metrics["summary"]
        print(f"\n   context_recall={s['context_recall_pct']}% source_found={s['source_found_pct']}% "
              f"grounded={s['answer_grounding_pct']}% refused={s['access_refused_pct']}% "
              f"rbac_leaks={s['rbac_leaks']} p50={s['latency_p50_ms']}ms")
        return 0
    finally:
        if ok and process:
            print(f"\nnode stopped. metrics in backend/eval/results/metrics_distributed.json")
        config_path.write_text(original_config, encoding="utf-8")
        if process:
            process.terminate()
            try:
                process.wait(timeout=10)
            except Exception:
                process.kill()


if __name__ == "__main__":
    sys.exit(main())
