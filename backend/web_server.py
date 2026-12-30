"""
DAIKN — Distributed AI Knowledge Network
Enterprise Web API Server (FastAPI + REST Endpoints)

Provides backend services for the DAIKN Web Cockpit:
  - Enterprise Authentication & Session Management (PBKDF2-HMAC-SHA256)
  - Live Multi-Agent Pipeline Query Execution (Agents 1-5 Telemetry)
  - Departmental Distributed Node Status & Stats
  - RBAC-Guarded Document Ingestion Studio (PDF, DOCX, TXT, MD)
  - Persistent SQLite Audit Trail Streaming & CSV/JSON Export
  - User Directory Management (Admin Only)
"""

import os
import sys
import secrets
import tempfile
import datetime
import time
import re
import html
import json
from pathlib import Path
from typing import Optional, List, Dict, Any

from fastapi import FastAPI, HTTPException, Header, Depends, UploadFile, File, Form, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

# Ensure offline flags to avoid remote HF connection hangs
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

from nodes import DistributedNetwork, DEPARTMENTS
from agents import run_query_pipeline
from ingest import IngestionEngine, SUPPORTED_EXTENSIONS
from storage import get_security_store, SecurityStore
from privacy import get_privacy_guard

# Initialize FastAPI App
app = FastAPI(
    title="DAIKN Enterprise API",
    description="Distributed AI Knowledge Network Enterprise Backend",
    version="2.0.0"
)

# Enable CORS for the origins the app is actually served from. A wildcard
# would let any site on the network call the API with a user's token.
_CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("DAIKN_CORS_ORIGINS", "http://localhost:5173,http://localhost:8000").split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Singleton Distributed Network & Store
_NETWORK: Optional[DistributedNetwork] = None

def get_network() -> DistributedNetwork:
    global _NETWORK
    if _NETWORK is None:
        _NETWORK = DistributedNetwork(persist_dir=os.environ.get("DAIKN_CHROMA_DIR", "./chroma_db"))
    return _NETWORK

# Sessions live in the security store, so a restart or a second worker
# does not sign everybody out.


# ── Dependency: Auth Token Verification ──────────────────────

SESSION_TTL_SECONDS = int(os.getenv("DAIKN_SESSION_TTL", str(8 * 3600)))


def get_current_user(
    authorization: Optional[str] = Header(None),
    token: Optional[str] = Query(None)
) -> Dict[str, Any]:
    """Validate Bearer token from header or query param and return logged-in user."""
    auth_token = None
    if authorization and authorization.startswith("Bearer "):
        auth_token = authorization.split(" ", 1)[1].strip()
    elif token:
        auth_token = token.strip()

    if not auth_token:
        raise HTTPException(status_code=401, detail="Authentication required. Please log in.")
    store = get_security_store()
    session = store.get_session(auth_token)
    if not session:
        raise HTTPException(status_code=401, detail="Session expired or invalid. Please log in again.")
    # A deactivated account loses its live sessions too, not just its password.
    account = store.get_user(session["username"])
    if not account or not account.get("is_active"):
        store.delete_session(auth_token)
        raise HTTPException(status_code=401, detail="Session expired or invalid. Please log in again.")
    return session


# ── Request / Response Schemas ────────────────────────────────

class LoginRequest(BaseModel):
    username: str
    password: str

class QueryRequest(BaseModel):
    query: str

class CreateUserRequest(BaseModel):
    username: str
    password: str
    name: str
    role: str
    department: Optional[str] = None

class ResolveConflictRequest(BaseModel):
    note: Optional[str] = ""


class ToggleMountRequest(BaseModel):
    department: str
    enabled: bool


class ProbeRemoteRequest(BaseModel):
    host: str
    port: int = 8006
    department: str = "marketing"


class MountRemoteRequest(BaseModel):
    department: str
    host: str
    port: int = 8006
    auth_token: Optional[str] = None


# ── 1. Authentication Endpoints ───────────────────────────────

@app.post("/api/auth/login")
def api_login(req: LoginRequest):
    """Authenticate user with salted PBKDF2 hash against SQLite store."""
    store = get_security_store()
    user = store.authenticate(username=req.username, password=req.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password.")

    token = secrets.token_hex(24)
    session_data = store.create_session(token, user, SESSION_TTL_SECONDS)
    session_data["id"] = user["id"]
    session_data["logged_in_at"] = session_data["created_at"]
    session_data["token"] = token

    # Return user details, writable departments, and accessible departments
    writable_depts = store.get_writable_departments(user["role"])
    readable_depts = store.get_role_permissions(user["role"]) if user["role"] != "admin" else DEPARTMENTS

    return {
        "status": "success",
        "token": token,
        "user": {
            **session_data,
            "writable_departments": writable_depts,
            "accessible_departments": readable_depts,
            "is_admin": user["role"] == "admin",
            "can_ingest": len(writable_depts) > 0,
        }
    }


@app.post("/api/auth/logout")
def api_logout(user: Dict[str, Any] = Depends(get_current_user)):
    """Terminate active session and log audit event."""
    store = get_security_store()
    store.log_event(
        action="LOGOUT",
        role=user["role"],
        username=user["username"],
        detail=f"User '{user['username']}' logged out via Web UI",
        status="SUCCESS"
    )
    token = user.get("token")
    if token:
        store.delete_session(token)
    return {"status": "success", "message": "Logged out successfully."}


@app.get("/api/auth/me")
def api_get_me(user: Dict[str, Any] = Depends(get_current_user)):
    """Get profile of current authenticated user."""
    store = get_security_store()
    writable_depts = store.get_writable_departments(user["role"])
    readable_depts = store.get_role_permissions(user["role"]) if user["role"] != "admin" else DEPARTMENTS
    return {
        "user": {
            **user,
            "writable_departments": writable_depts,
            "accessible_departments": readable_depts,
            "is_admin": user["role"] == "admin",
            "can_ingest": len(writable_depts) > 0,
        }
    }


# ── 2. Distributed Node Status & Stats ─────────────────────────

@app.get("/api/nodes")
def api_get_nodes(user: Dict[str, Any] = Depends(get_current_user)):
    """Return status and chunk stats for all 5 departmental nodes."""
    network = get_network()
    store = get_security_store()
    role = user["role"]

    permitted_read = store.get_role_permissions(role) if role != "admin" else DEPARTMENTS
    permitted_write = store.get_writable_departments(role)
    status_counts = network.status()

    nodes_info = []
    dept_meta = {
        "finance":     {"icon": "account_balance", "desc": "Fiscal Records, Budgets, EBITDA, Capital Allocation"},
        "legal":       {"icon": "gavel", "desc": "Contracts, NDAs, Litigation, Regulatory Compliance"},
        "hr":          {"icon": "badge", "desc": "Leave Policy, Benefits, Remote Work, Headcount"},
        "technical":   {"icon": "terminal", "desc": "Zero-Trust Infra, Cloud Security, API Architecture"},
        "operations":  {"icon": "precision_manufacturing", "desc": "Incident Management, SLAs, Disaster Recovery SOP"},
        "marketing":   {"icon": "megaphone", "desc": "Campaigns, Brand, Leads, Events"},
    }

    for dept in DEPARTMENTS:
        raw_count = status_counts.get(dept, 0)
        # Be tolerant: status() should return ints, but unwrap dicts
        # like {"chunks": N, ...} if the implementation ever changes.
        if isinstance(raw_count, dict):
            count = int(raw_count.get("chunks", raw_count.get("count", 0)) or 0)
        else:
            try:
                count = int(raw_count or 0)
            except (TypeError, ValueError):
                count = 0
        is_readable = (dept in permitted_read) or (role == "admin")
        is_writable = (dept in permitted_write) or (role == "admin")
        meta = dept_meta.get(dept, {"icon": "storage", "desc": "Departmental Knowledge"})

        # Collect distinct documents from ChromaDB for mesh visualization
        doc_list = []
        if is_readable and count > 0:
            try:
                node = network.get_node(dept)
                sample = None
                if getattr(node, "is_remote", False):
                    # Remote: don't touch node.collection (None); the document
                    # list would mean a fetch per document. The live status
                    # above already says whether the node answers.
                    pass
                else:
                    sample = node.collection.get(limit=15, include=["metadatas"])
                if sample and sample.get("metadatas"):
                    seen_titles = set()
                    for m in sample["metadatas"]:
                        t = m.get("title")
                        if t and t not in seen_titles:
                            seen_titles.add(t)
                            doc_list.append({
                                "title": t,
                                "source_file": m.get("source_file", ""),
                                "doc_type": m.get("doc_type", "policy"),
                                "quality": float(m.get("quality", 1.0))
                            })
            except Exception:
                pass

        # One live status lookup per department: each one costs a round trip
        # to a remote node, so asking six times per node was six round trips.
        node_status = network.get_node_status(dept)
        nodes_info.append({
            "department": dept,
            "display_name": dept.upper(),
            "chunk_count": count,
            "is_accessible": is_readable,
            "can_write": is_writable,
            "icon": meta["icon"],
            "description": meta["desc"],
            "documents": doc_list[:5],
            "status": (node_status.status if node_status else ("online" if not getattr(network.get_node(dept), "is_remote", False) else "unknown")),
            "latency_ms": round(node_status.latency_ms, 1) if node_status else 0,
            "failure_count": node_status.failure_count if node_status else 0,
            "mounted": network.is_mounted(dept),
            "kind": network.mount_kind(dept),
        })

    return {"nodes": nodes_info}


# ── 2b. Admin Storage Mounts (local partitions + remote servers) ──

LOCAL_PARTITION_CANDIDATES = [
    "./chroma_db",
    "./marketing_db",
    "./remote_daikn_temp/marketing_db",
]

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _scan_local_partitions() -> List[Dict[str, Any]]:
    """List on-disk ChromaDB partitions with their collections (read-only scan)."""
    import chromadb as _chroma
    found = []
    for p in LOCAL_PARTITION_CANDIDATES:
        base = Path(p)
        entry: Dict[str, Any] = {"path": p, "exists": base.exists(),
                                 "is_live": str(base) == "./chroma_db",
                                 "collections": [], "total_chunks": 0, "error": None}
        if not base.exists() or not (base / "chroma.sqlite3").exists():
            found.append(entry)
            continue
        try:
            client = _chroma.PersistentClient(path=str(base))
            cols = []
            for c in client.list_collections():
                try:
                    cols.append({"name": c.name, "count": c.count()})
                except Exception:
                    cols.append({"name": c.name, "count": 0})
            entry["collections"] = cols
            entry["total_chunks"] = sum(c.get("count", 0) for c in cols)
        except Exception as e:
            entry["error"] = str(e)[:120]
        found.append(entry)
    return found


def _read_nodes_yaml() -> Dict[str, Any]:
    import yaml as _yaml
    cfg_path = Path(__file__).parent / "config" / "nodes.yaml"
    with open(cfg_path, "r") as f:
        return _yaml.safe_load(f) or {}


def _patch_yaml_dept(department: str, fields: Dict[str, Any]) -> bool:
    """Surgically update one department block in config/nodes.yaml.

    Preserves comments, quoting, and formatting byte-for-byte outside the
    touched lines (yaml.safe_dump would strip them).
    Returns True if the department block already existed.
    """
    cfg_path = Path(__file__).parent / "config" / "nodes.yaml"
    text = cfg_path.read_text()
    lines = text.splitlines(keepends=True)
    out: List[str] = []
    in_block = False
    found = False
    pending = dict(fields)
    # yaml block scalar indentation for node entries is 4 spaces for keys.
    for i, ln in enumerate(lines):
        stripped = ln.strip()
        if stripped == f"{department}:":
            in_block = True
            found = True
            out.append(ln)
            continue
        if in_block:
            # End of block: next dept (2-space key ending with :) or top-level section.
            if stripped and not ln.startswith(" ") and not ln.startswith("\t"):
                # Write any missing keys before leaving the block.
                for k, v in pending.items():
                    out.append(f"    {k}: {v}\n")
                pending.clear()
                in_block = False
                out.append(ln)
                continue
            if ln.startswith("  ") and not ln.startswith("    ") and stripped.endswith(":"):
                for k, v in pending.items():
                    out.append(f"    {k}: {v}\n")
                pending.clear()
                in_block = False
                out.append(ln)
                continue
            replaced = False
            for k in list(pending.keys()):
                if stripped.startswith(f"{k}:"):
                    indent = ln[:len(ln) - len(ln.lstrip())]
                    out.append(f"{indent}{k}: {pending.pop(k)}\n")
                    replaced = True
                    break
            if not replaced:
                out.append(ln)
            continue
        out.append(ln)
    if not found:
        return False
    # Block ran to EOF: append any missing keys.
    if in_block and pending:
        for k, v in pending.items():
            out.append(f"    {k}: {v}\n")
    cfg_path.write_text("".join(out))
    return True


def _reload_network() -> None:
    """Reload registry + force DistributedNetwork rebuild so mounts apply immediately."""
    global _NETWORK
    from nodes import get_registry
    reg = get_registry()
    reg.config_loader.reload()
    reg._load()
    _NETWORK = None


def _require_admin(user: Dict[str, Any]) -> None:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access Denied: Storage mounts are restricted to System Administrators.")


@app.get("/api/admin/storage")
def api_storage_overview(user: Dict[str, Any] = Depends(get_current_user)):
    """Admin-only: local ChromaDB partitions + remote servers with live status."""
    _require_admin(user)
    network = get_network()
    counts = network.status()
    raw = _read_nodes_yaml()
    yaml_nodes = (raw.get("nodes") or {})
    remotes = []
    for dept in DEPARTMENTS:
        entry = yaml_nodes.get(dept) or {}
        host = str(entry.get("host", ""))
        port = int(entry.get("port", 8006) or 8006)
        enabled = bool(entry.get("enabled", False))
        kind = network.mount_kind(dept)
        mounted = network.is_mounted(dept)
        st = network.get_node_status(dept) if mounted else None
        remotes.append({
            "department": dept,
            "display_name": dept.upper(),
            "kind": kind,
            "host": host or None,
            "port": port,
            "enabled": enabled,
            "mounted": mounted,
            "status": (st.status if st else ("unmounted" if not mounted else ("online" if kind == "local" else "unknown"))),
            "latency_ms": round(st.latency_ms, 1) if st else 0,
            "doc_count": (st.doc_count if st and st.doc_count is not None else counts.get(dept, 0)) if mounted else 0,
            "failure_count": st.failure_count if st else 0,
        })
    return {"status": "success",
            "local_partitions": _scan_local_partitions(),
            "remotes": remotes,
            "mounted_departments": [d for d in DEPARTMENTS if network.is_mounted(d)]}


@app.post("/api/admin/storage/toggle")
def api_storage_toggle(req: ToggleMountRequest, user: Dict[str, Any] = Depends(get_current_user)):
    """Mount/unmount a department (persists enabled flag to config/nodes.yaml)."""
    _require_admin(user)
    dept = (req.department or "").strip().lower()
    if dept not in DEPARTMENTS:
        raise HTTPException(status_code=400, detail=f"Unknown department '{req.department}'.")
    raw = _read_nodes_yaml()
    nodes = raw.setdefault("nodes", {})
    entry = nodes.get(dept)
    if not entry:
        # Pure-local department: create a disabled entry to record unmounted state,
        # or re-enable by removing it (falls back to local anyway).
        if req.enabled:
            return {"status": "success", "message": f"{dept.upper()} is local and already mounted.", "mounted": True}
        block = (f"  {dept}:\n    host: \"127.0.0.1\"\n    port: {8000 + DEPARTMENTS.index(dept) + 1}\n"
                 f"    auth_token: \"dummy\"\n    department: \"{dept}\"\n    enabled: false\n"
                 f"    timeout: 5.0\n    retry_attempts: 2\n    unmounted_local: true\n")
        cfg_path = Path(__file__).parent / "config" / "nodes.yaml"
        with open(cfg_path, "a") as f:
            f.write("\n" + block)
    else:
        # Local-default entries (127.0.0.1 + disabled) stay local; only flip remote ones.
        from nodes import _tcp_open as _probe
        is_remote_like = bool(entry.get("enabled")) or str(entry.get("host", "")) not in _LOOPBACK_HOSTS or entry.get("unmounted_local")
        if not is_remote_like and not req.enabled:
            return {"status": "success", "message": f"{dept.upper()} is a local partition; nothing to unmount.", "mounted": True}
        _patch_yaml_dept(dept, {"enabled": "true" if req.enabled else "false"})
        cfg_file = Path(__file__).parent / "config" / "nodes.yaml"
        if not req.enabled and str(entry.get("host", "")) in _LOOPBACK_HOSTS and not entry.get("unmounted_local"):
            # Local dept explicitly unmounted: record so is_mounted() hides it.
            _patch_yaml_dept(dept, {"unmounted_local": "true"})
        if req.enabled:
            # Clear any unmounted_local marker when re-mounted.
            text = cfg_file.read_text()
            text = re.sub(r"(?m)^    unmounted_local:.*\n", "", text)
            cfg_file.write_text(text)
    _reload_network()
    network = get_network()
    return {"status": "success",
            "message": f"{dept.upper()} {'mounted' if req.enabled else 'unmounted'}.",
            "mounted": network.is_mounted(dept)}


@app.post("/api/admin/storage/probe-remote")
def api_storage_probe(req: ProbeRemoteRequest, user: Dict[str, Any] = Depends(get_current_user)):
    """Check what is happening on a remote ChromaDB server without saving anything."""
    _require_admin(user)
    import time as _t
    import chromadb as _chroma
    from nodes import _tcp_open
    t0 = _t.time()
    if not _tcp_open(req.host, req.port, timeout=2.0):
        return {"status": "offline", "online": False,
                "latency_ms": round((_t.time() - t0) * 1000, 1),
                "doc_count": 0, "error": f"{req.host}:{req.port} unreachable"}
    try:
        client = _chroma.HttpClient(host=req.host, port=req.port)
        client.heartbeat()
        count = 0
        try:
            from chromadb.utils import embedding_functions as _ef
            coll = client.get_collection(
                name=f"{req.department}_node",
                embedding_function=_ef.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2"))
            count = coll.count()
        except Exception:
            count = 0
        return {"status": "online", "online": True,
                "latency_ms": round((_t.time() - t0) * 1000, 1),
                "doc_count": count, "error": None}
    except Exception as e:
        return {"status": "offline", "online": False,
                "latency_ms": round((_t.time() - t0) * 1000, 1),
                "doc_count": 0, "error": str(e)[:160]}


@app.post("/api/admin/storage/mount-remote")
def api_storage_mount_remote(req: MountRemoteRequest, user: Dict[str, Any] = Depends(get_current_user)):
    """Point a department at a remote ChromaDB server and mount it (persists to nodes.yaml)."""
    _require_admin(user)
    dept = (req.department or "").strip().lower()
    if dept not in DEPARTMENTS:
        raise HTTPException(status_code=400, detail=f"Unknown department '{req.department}'.")
    raw = _read_nodes_yaml()
    fields = {"host": f"\"{req.host.strip()}\"", "port": int(req.port),
              "department": f"\"{dept}\"",
              "enabled": "true", "timeout": 5.0, "retry_attempts": 2}
    # The token is the node's own secret and is often an env-var
    # placeholder. Keep what is there unless the admin gives a new one.
    existing = ((raw.get("nodes") or {}).get(dept) or {}).get("auth_token")
    if req.auth_token:
        fields["auth_token"] = f"\"{req.auth_token}\""
    else:
        fields["auth_token"] = f"\"{existing}\"" if existing else f'"${{{dept.upper()}_NODE_TOKEN}}"' 
    if not _patch_yaml_dept(dept, fields):
        # No block yet: append a new one in the file's existing style.
        cfg_path = Path(__file__).parent / "config" / "nodes.yaml"
        block = "".join(f"    {k}: {v}\n" for k, v in fields.items())
        with open(cfg_path, "a") as f:
            f.write(f"\n  {dept}:\n{block}")
    else:
        # Remove any stale unmounted_local marker on explicit mount.
        cfg_path = Path(__file__).parent / "config" / "nodes.yaml"
        text = cfg_path.read_text()
        text = re.sub(r"(?m)^    unmounted_local:.*\n", "", text)
        cfg_path.write_text(text)
    _reload_network()
    network = get_network()
    st = network.get_node_status(dept)
    return {"status": "success", "message": f"{dept.upper()} mounted at {req.host}:{req.port}.",
            "mounted": True,
            "node_status": (st.status if st else "unknown"),
            "doc_count": (st.doc_count if st and st.doc_count is not None else 0)}


# ── 3. Multi-Agent Query Pipeline ─────────────────────────────

@app.post("/api/query")
def api_run_query(req: QueryRequest, user: Dict[str, Any] = Depends(get_current_user)):
    """
    Execute full 5-agent LangGraph query pipeline with live step-by-step trace.
    Records audit entry and returns structured reasoning telemetry.
    """
    query_text = req.query.strip()
    if not query_text:
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    store = get_security_store()
    network = get_network()
    role = user["role"]
    username = user["username"]
    permitted_read = store.get_role_permissions(role) if role != "admin" else DEPARTMENTS

    # Audit query start
    store.log_event(
        action="QUERY",
        role=role,
        username=username,
        detail=query_text[:120],
        status="SUCCESS"
    )

    try:
        # Run multi-agent StateGraph
        final_state = run_query_pipeline(query=query_text, role=role, network=network,
                                          permitted=permitted_read)

        # Format retrieved chunks for UI display
        raw_retrieved = final_state.get("retrieved_chunks", [])
        retrieved_list = []
        for c in raw_retrieved:
            meta = c.get("meta", {})
            retrieved_list.append({
                "chunk_id": c.get("chunk_id", ""),
                "department": c.get("source_node", meta.get("department", "unknown")),
                "title": meta.get("title", "Document"),
                "score": round(float(c.get("score", 0.0)), 3),
                "match_type": c.get("method", c.get("match_type", "vector")),
                "from_cache": bool(c.get("from_cache", False)),
                "node_status": c.get("node_status", "online"),
                "text_snippet": c.get("text", "")[:280] + ("..." if len(c.get("text", "")) > 280 else ""),
            })

        # Format filtered chunks & sources with RBAC Classification
        filtered_chunks = final_state.get("filtered_chunks", [])
        privacy_guard = get_privacy_guard()
        sources_list = []
        seen = set()

        for c in filtered_chunks:
            meta = c.get("meta", {})
            dept_lower = c.get("source_node", meta.get("department", "unknown")).lower()
            dept = dept_lower.upper()
            title = meta.get("title", "Untitled Document")
            key = (dept, title)
            if key not in seen:
                # Classify document: Company-wide public vs Restricted/Confidential
                is_company_wide = (dept_lower in ["hr", "operations"]) and not any(
                    kw in title.lower() for kw in ["budget", "confidential", "ebitda", "nda", "restricted", "vendor sla"]
                )
                classification = "COMPANY_WIDE" if is_company_wide else "RESTRICTED"

                # Check if user can deep-dive into full doc
                if role == "admin":
                    can_deepdive = True
                elif role == "employee":
                    can_deepdive = is_company_wide and (dept_lower in ["hr", "operations"])
                else:
                    can_deepdive = dept_lower in permitted_read

                sources_list.append({
                    "department": dept,
                    "title": title,
                    "source_file": meta.get("source_file", ""),
                    "author": meta.get("author", "DAIKN"),
                    "quality_score": meta.get("quality_score", 1.0),
                    "ingested_at": meta.get("ingested_at", "N/A"),
                    "classification": classification,
                    "can_deepdive": can_deepdive,
                    "from_cache": bool(c.get("from_cache", False)),
                    "node_status": c.get("node_status", "online"),
                    # Same Zero-Trust pass as the answer and the match list: a
                    # snippet must not carry what the answer above it hides.
                    "chunk_snippet": privacy_guard.redact(
                        c.get("text", "")[:320], role=role, department=user.get("department")
                    )["text"]
                })
                seen.add(key)

        # Apply Zero-Trust Privacy Guard to synthesized response & retrieved snippets
        raw_answer = final_state.get("answer", "")
        redacted_res = privacy_guard.redact(raw_answer, role=role, department=user.get("department"))

        # The structured parts (summary, key points) carry the same facts as
        # the answer, so they go through the same Zero-Trust pass — a redacted
        # answer with an unredacted summary would leak instead of hiding.
        raw_summary = final_state.get("summary", "")
        key_points = [privacy_guard.redact(str(p), role=role, department=user.get("department"))["text"]
                      for p in (final_state.get("key_points") or [])]

        # Redact snippets in retrieved matches for unauthorized roles
        for r in retrieved_list:
            r_redacted = privacy_guard.redact(r["text_snippet"], role=role, department=user.get("department"))
            r["text_snippet"] = r_redacted["text"]

        return {
            "status": "success",
            "query": query_text,
            "role": role,
            "answer": redacted_res["text"],
            "summary": privacy_guard.redact(raw_summary, role=role, department=user.get("department"))["text"],
            "key_points": key_points,
            "unmasked_answer": raw_answer if role == "admin" else None,
            "confidence": round(float(final_state.get("confidence", 0.0)), 1),
            "verification_verdict": final_state.get("verification_verdict", "VERIFIED"),
            "unsupported_claims": final_state.get("unsupported_claims", []),
            "verification_reasoning": final_state.get("verification_reasoning", ""),
            "privacy_shield": {
                "active": True,
                "redactions_count": redacted_res["redactions_count"],
                "categories": redacted_res["categories"],
                "has_redactions": redacted_res["has_redactions"]
            },
            "telemetry": {
                "agent1_intent": final_state.get("intent", "Domain Query"),
                "target_departments": [d.upper() for d in final_state.get("target_departments", [])],
                "accessible_departments": [d.upper() for d in final_state.get("accessible_departments", [])],
                "restricted_departments": [d.upper() for d in final_state.get("restricted_departments", [])],
                "offline_departments": [d.upper() for d in final_state.get("offline_departments", [])],
                "node_health": final_state.get("node_health_snapshot", {}),
                "cache_hit": any(c.get("from_cache") for c in raw_retrieved),
                "total_retrieved": len(raw_retrieved),
                "total_filtered": len(filtered_chunks),
                "chunks_pruned": max(0, len(raw_retrieved) - len(filtered_chunks)),
                "retrieved_matches": retrieved_list,
            },
            "sources": sources_list,
        }

    except Exception as e:
        store.log_event(
            action="QUERY_ERROR",
            role=role,
            username=username,
            detail=f"Query error: {str(e)[:80]}",
            status="FAILURE"
        )
        raise HTTPException(status_code=500, detail=f"Pipeline execution error: {str(e)}")


# ── 4. Document Ingestion Studio ───────────────────────────────

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB


@app.post("/api/ingest")
async def api_ingest_file(
    file: UploadFile = File(...),
    department: Optional[str] = Form(None),
    user: Dict[str, Any] = Depends(get_current_user)
):
    """
    Ingest uploaded file (PDF, DOCX, TXT, MD) into authorized departmental node.
    Enforces RBAC: Department heads write to their own domain; viewers are rejected.
    """
    store = get_security_store()
    network = get_network()
    role = user["role"]
    username = user["username"]
    permitted_read = store.get_role_permissions(role) if role != "admin" else DEPARTMENTS

    # 1. Check role write permissions
    if not store.can_ingest(role):
        store.log_event(
            action="INGEST_DENIED",
            role=role,
            username=username,
            detail=f"Denied ingestion attempt for file: {file.filename}",
            status="DENIED"
        )
        raise HTTPException(
            status_code=403,
            detail=f"Access Denied: Role '{role.upper()}' has read-only query permissions and cannot ingest documents."
        )

    writable_depts = store.get_writable_departments(role)

    # 2. Validate file extension
    ext = Path(file.filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Supported extensions: {', '.join(SUPPORTED_EXTENSIONS)}"
        )

    # 3. Determine target department
    target_dept = department.lower().strip() if department else None
    if not target_dept:
        # Fallback: if user is not admin, pin to their first writable department
        target_dept = writable_depts[0] if role != "admin" else None
    else:
        if role != "admin" and target_dept not in writable_depts:
            store.log_event(
                action="INGEST_DENIED",
                role=role,
                username=username,
                detail=f"Denied cross-department ingest: {file.filename} into {target_dept.upper()}",
                status="DENIED"
            )
            raise HTTPException(
                status_code=403,
                detail=f"Access Denied: Role '{role.upper()}' cannot ingest into '{target_dept.upper()}'. Your writable nodes: {[w.upper() for w in writable_depts]}"
            )

    # 4. Save file to temporary storage and process
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as temp_file:
            content = await file.read(MAX_UPLOAD_BYTES + 1)
            if len(content) > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="File is larger than 20 MB.")
            temp_file.write(content)
            temp_path = temp_file.name

        engine = IngestionEngine(network)
        # Parsing and embedding are blocking work: keep them off the event loop
        # so one upload does not stall every other request.
        doc = await run_in_threadpool(engine.ingest_file, temp_path, target_dept)

        # Log successful ingestion
        store.log_event(
            action="INGEST_FILE",
            role=role,
            username=username,
            detail=f"Ingested '{file.filename}' ➔ {doc.department.upper()} ({len(doc.chunks)} chunks)",
            status="SUCCESS"
        )

        return {
            "status": "success",
            "message": f"Successfully ingested {file.filename} into {doc.department.upper()} node.",
            "document": {
                "doc_id": doc.doc_id,
                "title": doc.title,
                "department": doc.department.upper(),
                "chunks_count": len(doc.chunks),
                "quality_score": doc.quality_score,
                "keywords": doc.keywords[:8],
                "ingested_at": doc.ingested_at,
            }
        }

    except HTTPException:
        raise
    except Exception as e:
        store.log_event(
            action="INGEST_FAILED",
            role=role,
            username=username,
            detail=f"Ingestion failed for '{file.filename}': {str(e)[:60]}",
            status="FAILURE"
        )
        raise HTTPException(status_code=500, detail=f"Ingestion error: {str(e)}")
    finally:
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass


# ── 5. Audit Trail & Export ───────────────────────────────────

@app.get("/api/audit")
def api_get_audit(
    limit: int = Query(50, ge=1, le=500),
    action: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    user: Dict[str, Any] = Depends(get_current_user)
):
    """
    Retrieve immutable persistent audit logs.
    Administrators view full enterprise ledger; departmental users view their activity.
    """
    if user["role"] == "employee":
        raise HTTPException(
            status_code=403,
            detail="Access Denied: Standard employees are restricted to querying only."
        )
    store = get_security_store()
    user_filter = None if user["role"] == "admin" else user["username"]
    logs = store.get_audit_logs(limit=limit, action=action, status=status, username=user_filter)
    return {
        "status": "success",
        "total": len(logs),
        "logs": logs,
        "is_admin": user["role"] == "admin",
    }


@app.get("/api/audit/verify")
def api_verify_audit(user: Dict[str, Any] = Depends(get_current_user)):
    """Check that the audit trail has not been edited: every row is hashed
    together with the row before it."""
    if user["role"] != "admin":
        raise HTTPException(
            status_code=403,
            detail="Access Denied: only System Administrators can verify the audit chain."
        )
    store = get_security_store()
    return {"status": "success", **store.verify_audit_chain()}


@app.get("/api/audit/export")
def api_export_audit(
    format: str = Query("csv", pattern="^(csv|json)$"),
    user: Dict[str, Any] = Depends(get_current_user)
):
    """
    Download audit logs in CSV or JSON format.
    Administrators export full enterprise logs; departmental users export their activity.
    """
    if user["role"] == "employee":
        raise HTTPException(
            status_code=403,
            detail="Access Denied: Standard employees are restricted to querying only."
        )
    store = get_security_store()
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    user_filter = None if user["role"] == "admin" else user["username"]
    prefix = "enterprise" if user["role"] == "admin" else user["username"]

    export_dir = Path("./audit_exports")
    export_dir.mkdir(parents=True, exist_ok=True)

    if format == "json":
        out_file = f"daikn_audit_{prefix}_{timestamp}.json"
        full_path = str((export_dir / out_file).resolve())
        file_path = store.export_audit_json(full_path, username=user_filter)
        media_type = "application/json"
    else:
        out_file = f"daikn_audit_{prefix}_{timestamp}.csv"
        full_path = str((export_dir / out_file).resolve())
        file_path = store.export_audit_csv(full_path, username=user_filter)
        media_type = "text/csv"

    return FileResponse(
        path=file_path,
        filename=out_file,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{out_file}"'}
    )


# ── 6. User Directory Management ──────────────────────────────

@app.get("/api/users")
def api_list_users(user: Dict[str, Any] = Depends(get_current_user)):
    """List all registered enterprise accounts (Admin only)."""
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Access Denied: User directory is restricted to System Administrators.")
    store = get_security_store()
    users = store.list_users()
    return {"users": users}


@app.post("/api/users")
def api_create_user(req: CreateUserRequest, user: Dict[str, Any] = Depends(get_current_user)):
    """Register a new enterprise user with salted PBKDF2 hash (Admin only)."""
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Access Denied: Only System Administrators can create accounts.")

    store = get_security_store()
    if len(req.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    created = store.create_user(
        username=req.username,
        password=req.password,
        name=req.name,
        role=req.role,
        department=req.department,
        created_by=user["username"]
    )
    if not created:
        raise HTTPException(status_code=400, detail=f"User '{req.username}' already exists.")

    return {"status": "success", "message": f"User '{req.username}' successfully created."}


# ── 6. Cross-Node Policy Conflicts Engine ──────────────────────

@app.get("/api/conflicts")
def api_get_conflicts(
    status: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    user: Dict[str, Any] = Depends(get_current_user)
):
    """
    Get policy conflicts filtered by the logged-in user's role and department.
    - Admin: all 5 departments
    - Managers: only conflicts involving their department
    - Employee: 403 Forbidden
    """
    if user["role"] == "employee":
        raise HTTPException(status_code=403, detail="Access Denied: General employees are not authorized to view internal policy discrepancies.")

    store = get_security_store()
    conflicts = store.get_conflicts(
        role=user["role"],
        department=user.get("department"),
        status=status,
        severity=severity
    )
    
    total_active = sum(1 for c in conflicts if c.get("status") == "ACTIVE")
    total_critical = sum(1 for c in conflicts if c.get("severity") == "CRITICAL" and c.get("status") == "ACTIVE")
    total_resolved = sum(1 for c in conflicts if c.get("status") == "RESOLVED")

    return {
        "status": "success",
        "role": user["role"],
        "department": user.get("department", "ALL"),
        "metrics": {
            "total": len(conflicts),
            "active": total_active,
            "critical": total_critical,
            "resolved": total_resolved
        },
        "conflicts": conflicts
    }


@app.post("/api/conflicts/{conflict_id}/resolve")
def api_resolve_conflict(
    conflict_id: int,
    req: ResolveConflictRequest,
    user: Dict[str, Any] = Depends(get_current_user)
):
    """Resolve a cross-node policy conflict with resolution notes and audit logging."""
    if user["role"] == "employee":
        raise HTTPException(status_code=403, detail="Access Denied: Employees cannot resolve policy conflicts.")

    store = get_security_store()
    note_text = (req.note or "").strip()
    if not note_text:
        note_text = f"Policy reconciled and approved by {user['name']} ({user['role'].upper()})."

    updated = store.resolve_conflict(
        conflict_id=conflict_id,
        username=user["username"],
        resolution_note=note_text,
        role=user["role"],
        user_dept=user.get("department")
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Conflict not found or you lack permission to resolve this domain discrepancy.")

    return {
        "status": "success",
        "message": f"Conflict #{conflict_id} resolved successfully.",
        "conflict": updated
    }


@app.post("/api/conflicts/scan")
def api_scan_conflicts(user: Dict[str, Any] = Depends(get_current_user)):
    """Trigger an on-demand cross-node policy conflict scan."""
    if user["role"] == "employee":
        raise HTTPException(status_code=403, detail="Access Denied")

    store = get_security_store()
    store.seed_default_conflicts()
    conflicts = store.get_conflicts(role=user["role"], department=user.get("department"))
    
    store.log_event(
        action="POLICY_SCAN",
        role=user["role"],
        username=user["username"],
        detail=f"Triggered cross-node contradiction scan: {len(conflicts)} items audited",
        status="SUCCESS"
    )

    return {
        "status": "success",
        "message": f"Cross-node policy scan completed. Found {len(conflicts)} items.",
        "count": len(conflicts)
    }


# ── 6b. Evaluation Results ─────────────────────────────────────

EVAL_RESULTS_PATH = Path(__file__).parent / "eval" / "results" / "metrics.json"


@app.get("/api/evaluation")
def api_evaluation(user: Dict[str, Any] = Depends(get_current_user)):
    """The last benchmark run: retrieval quality, grounding and access control.

    Written by `python -m eval.runner`. Admin only: it holds the questions
    and the answers the system gave.
    """
    _require_admin(user)
    if not EVAL_RESULTS_PATH.exists():
        return {
            "status": "empty",
            "message": "No benchmark has been run yet. Run `python -m eval.runner` in backend/.",
        }
    try:
        payload = json.loads(EVAL_RESULTS_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not read the benchmark results: {exc}")
    return {"status": "success", **payload}


# ── 7. Sidecar Document Deep-Dive with RBAC & Highlighting ─────

DOCUMENTS_ROOT = Path(__file__).parent / "documents"


def _resolve_document_path(department: str, source_file: Optional[str]) -> Optional[Path]:
    """Resolve a caller-supplied file name to a document inside the department folder.

    `source_file` arrives from the browser, so only the file name is honoured and
    the result must stay inside the department folder: a crafted path must not
    reach the rest of the disk.
    """
    if not source_file:
        return None
    base = (DOCUMENTS_ROOT / department).resolve()
    candidate = (base / Path(source_file).name).resolve()
    return candidate if base in candidate.parents else None


@app.get("/api/documents/preview")
def api_preview_document(
    department: str = Query(...),
    source_file: Optional[str] = Query(None),
    title: Optional[str] = Query(None),
    snippet: Optional[str] = Query(None),
    user: Dict[str, Any] = Depends(get_current_user)
):
    """
    Sidecar Document Deep-Dive with Ground-Truth Highlighting and Strict RBAC.
    """
    store = get_security_store()
    network = get_network()
    role = user["role"]
    dept_clean = department.strip().lower()
    if dept_clean not in DEPARTMENTS:
        raise HTTPException(status_code=400, detail=f"Unknown department '{department}'.")

    # 1. Document Classification Check
    doc_title_check = (title or source_file or "").lower()
    is_company_wide = (dept_clean in ["hr", "operations"]) and not any(
        kw in doc_title_check for kw in ["budget", "confidential", "ebitda", "nda", "restricted", "vendor sla"]
    )
    classification = "COMPANY_WIDE" if is_company_wide else "RESTRICTED"

    # 2. RBAC Access Gate
    if role == "employee":
        if not is_company_wide or dept_clean not in ["hr", "operations"]:
            raise HTTPException(
                status_code=403,
                detail=f"Clearance Level Insufficient: Source document '{title or source_file}' is classified as {classification}. Full document viewing is restricted to authorized Department Leadership."
            )
    elif role != "admin":
        permitted_depts = store.get_role_permissions(role)
        if dept_clean not in permitted_depts:
            raise HTTPException(
                status_code=403,
                detail=f"Access Denied: Role '{role}' does not have clearance to view documents in the '{dept_clean.upper()}' knowledge node."
            )

    # 3. Retrieve Full Document Content
    full_content = ""
    # Check filesystem first — only a plain file name inside the department folder.
    doc_path = _resolve_document_path(dept_clean, source_file)
    if doc_path and doc_path.is_file():
        try:
            full_content = doc_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            full_content = ""

    # If not on filesystem, gather from ChromaDB collection chunks
    if not full_content:
        try:
            node = network.get_node(dept_clean)
            results = node.collection.get(include=["documents", "metadatas"])
            matched_chunks = []
            if results and results.get("documents"):
                for doc_text, meta in zip(results["documents"], results["metadatas"]):
                    m_title = meta.get("title", "")
                    m_file = meta.get("source_file", "")
                    if (title and m_title.lower() == title.lower()) or (source_file and m_file.lower() == source_file.lower()):
                        c_idx = int(meta.get("chunk_index", 0))
                        matched_chunks.append((c_idx, doc_text))
            if matched_chunks:
                matched_chunks.sort(key=lambda x: x[0])
                full_content = "\n\n".join(c[1] for c in matched_chunks)
        except Exception:
            pass

    if not full_content:
        # Fallback to sample data definition if needed
        try:
            from sample_data import SAMPLE_DOCUMENTS
            sample_list = SAMPLE_DOCUMENTS.get(dept_clean, [])
            for s in sample_list:
                if (title and s.get("title", "").lower() == title.lower()) or (source_file and s.get("source_file", "").lower() == source_file.lower()):
                    full_content = s.get("content", "").strip()
                    break
        except Exception:
            pass

    if not full_content:
        full_content = f"Document content for '{title or source_file}' is indexed in the {dept_clean.upper()} ChromaDB vector node."

    # 4. Highlight target snippet in document
    highlighted_html = html.escape(full_content)
    if snippet:
        clean_snippet = re.sub(r'\s+', ' ', snippet.strip())
        search_target = clean_snippet[:50]
        if search_target and search_target in full_content:
            escaped_search = html.escape(search_target)
            highlighted_html = highlighted_html.replace(
                escaped_search,
                f'<mark class="chunk-highlight">{escaped_search}</mark>',
                1
            )

    # 5. Apply Zero-Trust Attribute Redaction based on user clearance
    privacy_guard = get_privacy_guard()
    redaction_res = privacy_guard.redact(highlighted_html, role=role, department=user.get("department"))

    return {
        "status": "success",
        "department": dept_clean.upper(),
        "title": title or source_file or "Document Preview",
        "source_file": source_file or "internal_record",
        "classification": classification,
        "content": redaction_res["text"],
        "raw_content": full_content if role == "admin" else None,
        "redactions_count": redaction_res["redactions_count"],
        "has_redactions": redaction_res["has_redactions"],
        "user_role": role,
    }


# ── Static UI Mounting ────────────────────────────────────────

_BACKEND_DIR = Path(__file__).parent
# The frontend is a Vite app in the sibling folder. Serve its production build
# when it exists, so the whole product runs on one port; in development the
# Vite server proxies /api here instead.
WEB_DIR = _BACKEND_DIR / "web"
if not (WEB_DIR / "index.html").exists():
    _FRONTEND_BUILD = _BACKEND_DIR.parent / "frontend" / "dist"
    if (_FRONTEND_BUILD / "index.html").exists():
        WEB_DIR = _FRONTEND_BUILD
WEB_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="static")


if __name__ == "__main__":
    import uvicorn
    host = os.getenv("DAIKN_HOST", "127.0.0.1")
    if host not in ("127.0.0.1", "localhost", "::1") and not os.getenv("DAIKN_ALLOW_DEMO"):
        print("Refusing to bind a non-loopback host while the demo admin password is active.")
        print("Change the admin password first, or set DAIKN_ALLOW_DEMO=1 to override.")
        sys.exit(1)
    print("\n" + "=" * 60)
    print("  DAIKN ENTERPRISE WEB DASHBOARD SERVER")
    print(f"  Running on: http://{host}:8000")
    print("=" * 60 + "\n")
    uvicorn.run("web_server:app", host=host, port=8000, reload=(host in ("127.0.0.1", "localhost")))
