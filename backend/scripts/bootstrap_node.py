#!/usr/bin/env python3
"""
DAIKN Department Node Bootstrap Script

Run this on each department laptop to:
1. Generate/load auth token
2. Initialize local ChromaDB
3. Ingest department documents
4. Start ChromaDB server with auth
5. Output connection info for main computer

Usage:
    python bootstrap_node.py --department hr --data-dir ./hr_documents --port 8001
    python bootstrap_node.py --department finance --data-dir ./fin_docs --port 8002
"""

import argparse
import os
import sys
import secrets
import subprocess
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from nodes import DepartmentNode
from ingest import IngestionEngine
from okf import OKFDocument


class NetworkStub:
    """Minimal network stub for single-node ingestion."""
    def __init__(self, node):
        self.node = node
    
    def get_node(self, dept):
        return self.node


def generate_token() -> str:
    """Generate a secure auth token."""
    return secrets.token_urlsafe(32)


def save_token(department: str, token: str):
    """Save token to file."""
    token_dir = Path("./tokens")
    token_dir.mkdir(exist_ok=True)
    token_file = token_dir / f"{department}.token"
    token_file.write_text(token)
    return token_file


def load_token(department: str) -> Optional[str]:
    """Load token from file."""
    token_file = Path("./tokens") / f"{department}.token"
    if token_file.exists():
        return token_file.read_text().strip()
    return None


def setup_chromadb_auth(token: str):
    """Configure ChromaDB server authentication.

    Chroma 1.5 renamed these settings. The old names are kept as well so
    an older server still gets them. Note that the Rust frontend that
    `chroma run` starts does not enforce them: the node has to run the
    Python server (see start_chromadb_server).
    """
    os.environ["CHROMA_SERVER_AUTHN_CREDENTIALS"] = token
    os.environ["CHROMA_SERVER_AUTHN_PROVIDER"] = (
        "chromadb.auth.token_authn.TokenAuthenticationServerProvider"
    )
    os.environ["CHROMA_SERVER_AUTH_CREDENTIALS"] = token
    os.environ["CHROMA_SERVER_AUTH_PROVIDER"] = (
        "chromadb.auth.token_authn.TokenAuthenticationServerProvider"
    )


def ingest_documents(department: str, data_dir: str, node: DepartmentNode) -> int:
    """Ingest all documents from data directory."""
    engine = IngestionEngine(NetworkStub(node))
    
    try:
        docs = engine.ingest_directory(data_dir, default_dept=department)
        total_chunks = sum(len(d.chunks) for d in docs)
        print(f"\n✅ Ingestion complete!")
        print(f"   Files: {len(docs)}")
        print(f"   Total chunks: {total_chunks}")
        print(f"   Node status: {node.doc_count()} chunks in ChromaDB")
        return total_chunks
    except Exception as e:
        print(f"❌ Ingestion failed: {e}")
        return 0


def start_chromadb_server(host: str, port: int, data_path: str):
    """Start the ChromaDB server.

    chroma_server.py runs the Python server on purpose: it is the one that
    enforces the token. The Rust frontend that `chroma run` starts ignores
    the auth settings.
    """
    cmd = [
        sys.executable, str(Path(__file__).resolve().parent / "chroma_server.py"),
        "--path", data_path,
        "--host", host,
        "--port", str(port),
    ]

    print(f"\n🚀 Starting ChromaDB server...")
    print(f"   Command: {' '.join(cmd)}")
    print(f"   Data path: {data_path}")
    print(f"   Binding to: {host}:{port}")
    print(f"\n📋 Connection info for main computer:")
    print(f"   Host: {host}")
    print(f"   Port: {port}")
    print(f"   Auth token: (saved to ./tokens/{department}.token)")
    print(f"\n📝 Add this to main computer's config/nodes.yaml:")
    print(f"   {department}:")
    print(f"     host: \"<THIS_LAPTOP_IP>\"")
    print(f"     port: {port}")
    print(f"     auth_token: \"<TOKEN_FROM_FILE>\"")
    print(f"     department: \"{department}\"")
    print(f"     enabled: true")
    print(f"\n⏹ Press Ctrl+C to stop the server")
    
    try:
        subprocess.run(cmd, check=True)
    except KeyboardInterrupt:
        print("\n🛑 Server stopped")
    except subprocess.CalledProcessError as e:
        print(f"❌ Server failed: {e}")
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Bootstrap a DAIKN department node",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # First time setup for HR department
  python bootstrap_node.py --department hr --data-dir ./hr_docs --port 8001

  # Regenerate token and restart
  python bootstrap_node.py --department finance --data-dir ./fin_docs --port 8002 --regenerate-token

  # Just start server (already ingested)
  python bootstrap_node.py --department legal --port 8003 --no-ingest
        """
    )
    
    parser.add_argument("--department", required=True, 
                       choices=["hr", "finance", "legal", "technical", "operations"],
                       help="Department name")
    parser.add_argument("--data-dir", type=str, 
                       help="Directory containing documents to ingest")
    parser.add_argument("--host", default="0.0.0.0", 
                       help="Host to bind to (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8001, 
                       help="Port for ChromaDB server (default: 8001)")
    parser.add_argument("--data-path", type=str, 
                       default=None,
                       help="ChromaDB data path (default: ./<department>_db)")
    parser.add_argument("--regenerate-token", action="store_true",
                       help="Generate new auth token")
    parser.add_argument("--no-ingest", action="store_true",
                       help="Skip document ingestion, just start server")
    
    args = parser.parse_args()
    
    department = args.department
    data_dir = args.data_dir
    host = args.host
    port = args.port
    data_path = args.data_path or f"./{department}_db"
    regenerate_token = args.regenerate_token
    no_ingest = args.no_ingest
    
    print(f"\n{'='*60}")
    print(f"  DAIKN Department Node Bootstrap")
    print(f"  Department: {department.upper()}")
    print(f"{'='*60}\n")
    
    # 1. Handle auth token
    if regenerate_token:
        token = generate_token()
        print(f"🔐 Generated new auth token")
    else:
        token = load_token(department)
        if token:
            print(f"🔐 Loaded existing auth token")
        else:
            token = generate_token()
            print(f"🔐 Generated new auth token")
    
    save_token(department, token)
    
    # 2. Configure ChromaDB auth
    setup_chromadb_auth(token)
    
    # 3. Initialize node
    print(f"\n📦 Initializing ChromaDB node at {data_path}...")
    node = DepartmentNode(department, persist_dir=data_path)
    
    # 4. Ingest documents (if not skipped)
    if not no_ingest:
        if not data_dir:
            print("❌ --data-dir is required unless --no-ingest is specified")
            return 1
        
        data_path_obj = Path(data_dir)
        if not data_path_obj.exists():
            print(f"❌ Data directory not found: {data_dir}")
            return 1
        
        print(f"\n📥 Ingesting documents from {data_dir}...")
        ingest_documents(department, data_dir, node)
    else:
        print(f"\n⏭ Skipping ingestion (--no-ingest)")
    
    # 5. Start server
    return start_chromadb_server(host, port, data_path)


if __name__ == "__main__":
    sys.exit(main())