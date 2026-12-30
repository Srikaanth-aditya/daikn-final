#!/usr/bin/env python3
"""Start one department's ChromaDB server, with its own directory and token.

    python scripts/chroma_server.py --path /srv/daikn/legal --port 8003

`chroma run` starts the Rust frontend, which does not enforce the
authentication settings. This starts the Python server, which does. The
directory is passed explicitly because the server's Settings does not read
`CHROMA_PERSIST_DIRECTORY` — leave it out and the store is in memory and
gone on restart.

The token comes from `CHROMA_SERVER_AUTHN_CREDENTIALS`; `bootstrap_node.py`
sets it.
"""

import argparse
from pathlib import Path

import uvicorn
from chromadb.config import Settings
from chromadb.server.fastapi import FastAPI


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a DAIKN department node.")
    parser.add_argument("--path", required=True, help="the node's own data directory")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8006)
    args = parser.parse_args()

    Path(args.path).mkdir(parents=True, exist_ok=True)
    settings = Settings(is_persistent=True, persist_directory=args.path)
    uvicorn.run(FastAPI(settings).app(), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
