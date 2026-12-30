#!/usr/bin/env python3
"""
DAIKN remote node demo — the distributed part, end to end.

    python scripts/remote_node_demo.py --department legal --port 8007

It does what an admin does by hand, and prints what happened at each step:

1. start a ChromaDB server for one department, on its own port, behind a token
2. ingest a document into that server (the department's own data)
3. mount it through the admin API, the way the Studio does
4. show that the node is now on the mesh, online, with its chunks
5. ask a question and show the answer came from the remote node

The node keeps running afterwards so the mesh can be looked at in the UI.
The configuration file is restored, so the repository is left as it was.
"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import requests

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

TOKEN = os.environ.get("DAIKN_NODE_TOKEN", "demo-node-token")


def start_node(department: str, port: int, data_dir: Path) -> subprocess.Popen:
    """Start a ChromaDB server for one department, behind a token."""
    from scripts.bootstrap_node import setup_chromadb_auth

    data_dir.mkdir(parents=True, exist_ok=True)
    setup_chromadb_auth(TOKEN)
    os.environ["CHROMA_SERVER_ALLOW_ORIGINS"] = "*"
    process = subprocess.Popen(
        [sys.executable, str(BACKEND_DIR / "scripts" / "chroma_server.py"),
         "--path", str(data_dir), "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(BACKEND_DIR),
    )
    for _ in range(120):
        try:
            requests.get(f"http://127.0.0.1:{port}/api/v1/heartbeat", timeout=1)
            return process
        except Exception:
            if process.poll() is not None:
                raise RuntimeError("the node server stopped")
            time.sleep(0.5)
    raise RuntimeError("the node server did not come up")


def ingest_into_node(department: str, port: int) -> int:
    """Put one document into the department's own store."""
    import chromadb
    from chromadb.utils import embedding_functions

    client = chromadb.HttpClient(
        host="127.0.0.1", port=port,
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
    collection = client.get_or_create_collection(
        name=f"{department}_node",
        embedding_function=embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="all-MiniLM-L6-v2"
        ),
    )
    text = (
        "DAIKN Enterprises Legal Notice 2024. Trade secrets remain protected "
        "in perpetuity. Confidentiality obligations survive for 3 years after "
        "employment ends. Any breach must be reported to the Legal department "
        "within 24 hours of discovery. Disputes are subject to the jurisdiction "
        "of the courts in Bangalore."
    )
    collection.upsert(
        ids=["legal_demo_1"],
        documents=[text],
        metadatas=[{
            "title": "Legal Notice 2024",
            "department": department,
            "source_file": "legal_notice_2024.txt",
            "author": "Legal",
            "doc_type": "policy",
            "ingested_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "keywords": "legal, nda, confidentiality",
            "quality": "0.9",
            "chunk_index": "0",
        }],
    )
    return collection.count()


def main() -> int:
    parser = argparse.ArgumentParser(description="DAIKN remote node demo")
    parser.add_argument("--department", default="legal", choices=["legal", "marketing", "finance", "hr", "technical", "operations"])
    parser.add_argument("--port", type=int, default=8007)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="admin@123")
    args = parser.parse_args()

    config_path = BACKEND_DIR / "config" / "nodes.yaml"
    original_config = config_path.read_text(encoding="utf-8")

    print(f"1. starting a ChromaDB server for {args.department.upper()} on port {args.port}")
    node = start_node(args.department, args.port, Path(f"/tmp/daikn_node_{args.department}"))
    print(f"   node server up (pid {node.pid}), token protected")

    print(f"2. ingesting a document into the {args.department.upper()} node")
    count = ingest_into_node(args.department, args.port)
    print(f"   {count} chunk(s) in the {args.department}_node collection")

    try:
        token = requests.post(f"{args.api}/api/auth/login", json={
            "username": args.username, "password": args.password
        }, timeout=30).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        print(f"3. mounting it through the admin API")
        response = requests.post(f"{args.api}/api/admin/storage/mount-remote", json={
            "department": args.department,
            "host": "127.0.0.1",
            "port": args.port,
            "auth_token": TOKEN,
        }, headers=headers, timeout=60)
        response.raise_for_status()
        print(f"   {response.json()['message']}  status={response.json()['node_status']}")

        print(f"4. the mesh")
        nodes = requests.get(f"{args.api}/api/nodes", headers=headers, timeout=60).json()["nodes"]
        for node_info in nodes:
            if node_info["department"] == args.department:
                print(f"   {node_info['department']}: kind={node_info['kind']} "
                      f"status={node_info['status']} chunks={node_info['chunk_count']} "
                      f"latency={node_info['latency_ms']}ms mounted={node_info['mounted']}")

        print(f"5. asking a question that only the remote node can answer")
        question = "How long does the confidentiality obligation survive after employment ends?"
        answer = requests.post(f"{args.api}/api/query", json={"query": question},
                               headers=headers, timeout=180).json()
        print(f"   verdict: {answer.get('verification_verdict')} "
              f"confidence: {answer.get('confidence')}%")
        for source in answer.get("sources", []):
            print(f"   source: [{source['department']}] {source['title']}")
        print("   answer: " + (answer.get("answer") or "")[:300].replace("\n", " "))

        remote = [s for s in answer.get("sources", []) if s["department"].upper() == args.department.upper()]
        print()
        if remote:
            print(f"   PASS: the answer was served by the remote {args.department.upper()} node")
        else:
            print(f"   FAIL: the answer did not come from the remote node")
    finally:
        config_path.write_text(original_config, encoding="utf-8")
        print(f"\nconfig restored. The node keeps running on port {args.port} "
              f"(pid {node.pid}); stop it with: kill {node.pid}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
