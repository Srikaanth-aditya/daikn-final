"""
Distributed Knowledge Nodes — each department has its own ChromaDB collection.
Handles ingestion (admin) and hybrid retrieval (BM25 + vector).
Supports both local and remote department nodes on a LAN.

This module includes:
- DepartmentNode: Local or remote ChromaDB node
- DistributedNetwork: Manages all department nodes
- RemoteNodeClient: HTTP client wrapper for remote ChromaDB
- NodeRegistry: Dynamic node registration and health monitoring
- HealthStatus: Node health tracking
"""

import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
import time
import socket
import yaml
import chromadb
from chromadb.utils import embedding_functions
from rank_bm25 import BM25Okapi
from okf import OKFDocument
from typing import Optional, List, Dict, Any, Callable
from dataclasses import dataclass
from pathlib import Path
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type


def _tcp_open(host: str, port: int, timeout: float = 2.0) -> bool:
    """Fast TCP reachability probe so offline Chroma fails in ~2s, not 60s."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────────
# CONFIGURATION LOADING (embedded from config/loader.py)
# ─────────────────────────────────────────────────────────────────

def _substitute_env_vars(value: Any) -> Any:
    """Recursively substitute ${ENV_VAR} patterns in config values."""
    if isinstance(value, str):
        if value.startswith("${") and value.endswith("}"):
            var_name = value[2:-1]
            return os.getenv(var_name, value)
        if value.startswith("$") and len(value) > 1:
            var_name = value[1:]
            return os.getenv(var_name, value)
        return value
    elif isinstance(value, dict):
        return {k: _substitute_env_vars(v) for k, v in value.items()}
    elif isinstance(value, list):
        return [_substitute_env_vars(item) for item in value]
    return value


def _validate_node_config(node_name: str, config: Dict[str, Any]) -> None:
    required = ["host", "port", "auth_token", "department", "enabled"]
    missing = [field for field in required if field not in config]
    if missing:
        raise ValueError(f"Node '{node_name}' missing required fields: {missing}")


@dataclass
class NodeConfig:
    """Typed node configuration."""
    name: str
    host: str
    port: int
    auth_token: str
    department: str
    enabled: bool = True
    timeout: float = 5.0
    retry_attempts: int = 2


class ConfigLoader:
    """Loads and validates the full node configuration from config/nodes.yaml."""
    
    def __init__(self, config_path: str = None):
        self.config_path = config_path or str(Path(__file__).parent / "config" / "nodes.yaml")
        self._raw_config: Dict[str, Any] = {}
        self._node_configs: Dict[str, NodeConfig] = {}
        self._load()
    
    def _load(self):
        config_file = Path(self.config_path)
        if not config_file.exists():
            raise FileNotFoundError(f"Config file not found: {self.config_path}")
        
        with open(config_file, "r") as f:
            self._raw_config = yaml.safe_load(f)
        
        self._raw_config = _substitute_env_vars(self._raw_config)
        
        nodes_section = self._raw_config.get("nodes", {})
        
        for node_name, node_cfg in nodes_section.items():
            _validate_node_config(node_name, node_cfg)
            self._node_configs[node_name] = NodeConfig(
                name=node_name,
                host=node_cfg["host"],
                port=int(node_cfg["port"]),
                auth_token=node_cfg["auth_token"],
                department=node_cfg["department"],
                enabled=node_cfg.get("enabled", True),
                timeout=float(node_cfg.get("timeout", 5.0)),
                retry_attempts=int(node_cfg.get("retry_attempts", 2))
            )
    
    def get_node_config(self, node_name: str) -> Optional[NodeConfig]:
        return self._node_configs.get(node_name)
    
    def get_all_enabled_nodes(self) -> List[NodeConfig]:
        return [cfg for cfg in self._node_configs.values() if cfg.enabled]
    
    def get_all_nodes(self) -> Dict[str, NodeConfig]:
        return dict(self._node_configs)
    
    def reload(self):
        self._node_configs.clear()
        self._load()
    
    @property
    def default_timeout(self) -> float:
        return float(self._raw_config.get("global", {}).get("default_timeout", 5.0))
    
    @property
    def default_retry_attempts(self) -> int:
        return int(self._raw_config.get("global", {}).get("default_retry_attempts", 2))
    
    @property
    def health_check_interval(self) -> int:
        return int(self._raw_config.get("health", {}).get("check_interval", 15))
    
    @property
    def cache_ttl_hours(self) -> int:
        return int(self._raw_config.get("cache", {}).get("ttl_hours", 24))
    
    @property
    def cache_max_entries(self) -> int:
        return int(self._raw_config.get("cache", {}).get("max_entries", 10000))
    
    @property
    def cache_path(self) -> str:
        return str(self._raw_config.get("cache", {}).get("path", "./cache/query_cache.db"))


# Global config loader instance
_config_loader: Optional[ConfigLoader] = None


def get_config() -> ConfigLoader:
    """Get the global config loader instance."""
    global _config_loader
    if _config_loader is None:
        _config_loader = ConfigLoader()
    return _config_loader


def init_config(config_path: str = None):
    global _config_loader
    _config_loader = ConfigLoader(config_path)


def get_node_config(node_name: str) -> Optional[NodeConfig]:
    return get_config().get_node_config(node_name)


def get_all_enabled_nodes() -> list:
    return get_config().get_all_enabled_nodes()


# ─────────────────────────────────────────────────────────────────
# HEALTH STATUS & CIRCUIT BREAKER
# ─────────────────────────────────────────────────────────────────

@dataclass
class HealthStatus:
    """Health check result for a remote node."""
    status: str  # "online", "degraded", "offline"
    latency_ms: float
    last_check: float  # Unix timestamp
    failure_count: int
    doc_count: Optional[int] = None


class CircuitBreaker:
    """Simple circuit breaker to avoid hammering unreachable nodes."""
    
    def __init__(self, failure_threshold: int = 3, recovery_timeout: float = 30.0):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self._failure_count = 0
        self._state = "closed"  # closed, open, half-open
        self._last_failure_time: Optional[float] = None
    
    def record_failure(self):
        self._failure_count += 1
        self._last_failure_time = time.time()
        if self._failure_count >= self.failure_threshold:
            self._state = "open"
    
    def record_success(self):
        self._failure_count = max(0, self._failure_count - 1)
        if self._state == "half-open" and self._failure_count == 0:
            self._state = "closed"
        elif self._state == "open" and time.time() - self._last_failure_time > self.recovery_timeout:
            self._state = "half-open"
    
    def can_execute(self) -> bool:
        if self._state == "closed":
            return True
        elif self._state == "half-open":
            return True
        return False


# ─────────────────────────────────────────────────────────────────
# REMOTE NODE CLIENT (ChromaDB HttpClient wrapper)
# ─────────────────────────────────────────────────────────────────

class RemoteNodeClient:
    """Wrapper around chromadb.HttpClient for departmental nodes."""
    
    def __init__(self, config: NodeConfig, circuit_breaker: Optional[CircuitBreaker] = None):
        self.config = config
        self.host = config.host
        self.port = config.port
        self.auth_token = config.auth_token
        self.department = config.department
        self.timeout = config.timeout
        self.retry_attempts = config.retry_attempts

        # Fast-fail before HttpClient (chroma>=1.x connects on init and blocks ~60s when down)
        if not _tcp_open(self.host, self.port, timeout=2.0):
            raise ConnectionRefusedError(f"Remote node {self.department} is offline ({self.host}:{self.port} unreachable)")
        
        headers = {}
        if self.auth_token and not self.auth_token.startswith("${"):
            headers["Authorization"] = f"Bearer {self.auth_token}"
        
        self._client = chromadb.HttpClient(
            host=self.host,
            port=self.port,
            headers=headers if headers else None
        )
        
        self._circuit_breaker = circuit_breaker or CircuitBreaker()
        self._last_success: Optional[float] = None
        self._last_failure: Optional[float] = None
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((ConnectionError, TimeoutError, Exception)),
        reraise=True
    )
    def _execute_with_retries(self, func, *args, **kwargs):
        start_time = time.time()
        try:
            result = func(*args, **kwargs)
            latency = (time.time() - start_time) * 1000
            self._record_success(latency)
            return result
        except Exception as e:
            latency = (time.time() - start_time) * 1000
            self._record_failure(latency)
            raise
    
    def _record_success(self, latency_ms: float):
        self._circuit_breaker.record_success()
        self._last_success = time.time()
        self._last_failure = None
    
    def _record_failure(self, latency_ms: float):
        self._circuit_breaker.record_failure()
        self._last_failure = time.time()
    
    def health_check(self) -> HealthStatus:
        """Fast-fail health check: single heartbeat, 15s negative cache when offline."""
        now = time.time()
        # TCP pre-check first so a killed chroma returns offline in ~2s
        if not _tcp_open(self.host, self.port, timeout=2.0):
            self._record_failure(5.0)
            self._last_offline = True
            self._last_offline_at = now
            return HealthStatus(status="offline", latency_ms=5.0, last_check=now,
                                failure_count=getattr(self._circuit_breaker, "_failure_count", 1))
        last_off = getattr(self, "_last_offline_at", 0)
        if getattr(self, "_circuit_breaker", None) and not self._circuit_breaker.can_execute():
            return HealthStatus(status="offline", latency_ms=0.0, last_check=now,
                                failure_count=self._circuit_breaker._failure_count)
        if now - last_off < 15 and getattr(self, "_last_offline", False):
            return HealthStatus(status="offline", latency_ms=0.0, last_check=now,
                                failure_count=getattr(self._circuit_breaker, "_failure_count", 1))
        start_time = time.time()

        try:
            # Single attempt only — retries here caused multi-second hangs per offline query.
            result = self._client.heartbeat()
            latency_ms = (time.time() - start_time) * 1000

            # Best-effort doc count for status UI (0 if collection missing)
            doc_count = None
            try:
                coll = self._get_collection()
                doc_count = coll.count()
            except Exception:
                doc_count = None
            
            status = HealthStatus(
                status="online",
                latency_ms=latency_ms,
                last_check=time.time(),
                failure_count=0,
                doc_count=doc_count
            )
            self._last_success = time.time()
            self._last_offline = False
            return status
            
        except Exception as e:
            latency_ms = (time.time() - start_time) * 1000
            self._record_failure(latency_ms)
            self._last_offline = True
            self._last_offline_at = time.time()
            
            status = HealthStatus(
                status="offline",
                latency_ms=latency_ms,
                last_check=time.time(),
                failure_count=self._circuit_breaker._failure_count
            )
            return status
    
    def _get_collection(self):
        """Get remote collection with same embedding fn as local nodes."""
        return self._client.get_collection(
            name=f"{self.department}_node",
            embedding_function=embedding_functions.SentenceTransformerEmbeddingFunction(
                model_name="all-MiniLM-L6-v2"
            )
        )

    def vector_search(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        """Perform vector similarity search on the remote department node."""
        if not self._circuit_breaker.can_execute():
            raise RuntimeError(f"Circuit breaker open for node {self.department}")
        
        def _query():
            coll = self._get_collection()
            total = coll.count()
            if total == 0:
                return []
            results = coll.query(
                query_texts=[query],
                n_results=min(top_k, total)
            )
            
            hits = []
            if results and results.get("documents"):
                for doc, meta, dist in zip(
                    results["documents"][0],
                    results["metadatas"][0] if results.get("metadatas") else [[]][0],
                    results["distances"][0]
                ):
                    hits.append({
                        "text": doc,
                        "meta": meta if meta else {},
                        "score": round(1 - dist, 4),
                        "method": "vector"
                    })
            return hits
        
        return self._execute_with_retries(_query)
    
    def bm25_search(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        """Perform BM25 keyword search (falls back to vector search via HTTP)."""
        if not self._circuit_breaker.can_execute():
            raise RuntimeError(f"Circuit breaker open for node {self.department}")
        
        def _query():
            results = self.vector_search(query, top_k)
            for hit in results:
                hit["method"] = "vector_fallback"
            return results
        
        return self._execute_with_retries(_query)
    
    def hybrid_search(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        """Perform hybrid search (currently falls back to vector search)."""
        return self.vector_search(query, top_k)


# ─────────────────────────────────────────────────────────────────
# NODE REGISTRY
# ─────────────────────────────────────────────────────────────────

class NodeRegistry:
    """Registry of department nodes in the distributed network."""
    
    def __init__(self, config_path: str = None):
        self.config_loader = ConfigLoader(config_path)
        self._nodes: Dict[str, NodeConfig] = {}
        self._clients: Dict[str, RemoteNodeClient] = {}
        self._health_statuses: Dict[str, HealthStatus] = {}
        self._health_callbacks: List[Callable[[str, HealthStatus], None]] = []
        self._watch_thread = None
        self._watch_enabled = False
        
        self._load()
    
    def _load(self):
        self._nodes = {}
        self._clients = {}
        self._health_statuses = {}
        
        enabled_nodes = self.config_loader.get_all_enabled_nodes()
        for node_cfg in enabled_nodes:
            self._nodes[node_cfg.name] = node_cfg
            try:
                client = RemoteNodeClient(node_cfg)
                self._clients[node_cfg.name] = client
                self._health_statuses[node_cfg.name] = self._check_health(node_cfg.name)
            except Exception as e:
                # Server offline at startup (chroma 1.5 HttpClient connects on init).
                # Don't crash main app — mark offline, retry live on each query.
                if node_cfg.name in self._clients:
                    del self._clients[node_cfg.name]
                self._health_statuses[node_cfg.name] = HealthStatus(
                    status="offline",
                    latency_ms=0.0,
                    last_check=time.time(),
                    failure_count=1
                )
                print(f"⚠ Node {node_cfg.department} offline at startup ({str(e)[:80]}), will retry on query")
    
    def register_node(self, node_config: NodeConfig) -> bool:
        if node_config.name in self._nodes:
            print(f"⚠ Node {node_config.name} already registered")
            return False
        
        try:
            client = RemoteNodeClient(node_config)
            health = self._check_health_direct(node_config.name)
            
            self._nodes[node_config.name] = node_config
            self._clients[node_config.name] = client
            self._health_statuses[node_config.name] = health
            
            print(f"✅ Node registered: {node_config.department} at {node_config.host}:{node_config.port}")
            self._trigger_health_callback(node_config.name, health)
            return True
            
        except Exception as e:
            print(f"❌ Failed to register node {node_config.department}: {e}")
            return False
    
    def unregister_node(self, node_name: str) -> bool:
        if node_name not in self._nodes:
            print(f"⚠ Node {node_name} not found in registry")
            return False
        
        del self._nodes[node_name]
        if node_name in self._clients:
            del self._clients[node_name]
        
        if node_name in self._health_statuses:
            old_status = self._health_statuses.pop(node_name)
            self._health_statuses[node_name] = HealthStatus(
                status="offline",
                latency_ms=0.0,
                last_check=time.time(),
                failure_count=(old_status.failure_count + 1) if old_status else 1
            )
            print(f"🔚 Node unregistered: {node_name}")
            return True
    
    def enable_node(self, node_name: str) -> bool:
        if node_name not in self._nodes:
            return False
        self._nodes[node_name].enabled = True
        try:
            self._clients[node_name] = RemoteNodeClient(self._nodes[node_name])
            health = self._check_health(node_name)
            self._trigger_health_callback(node_name, health)
            return True
        except Exception as e:
            print(f"❌ Failed to enable node {node_name}: {e}")
            return False
    
    def disable_node(self, node_name: str) -> bool:
        if node_name not in self._nodes:
            return False
        self._nodes[node_name].enabled = False
        if node_name in self._health_statuses:
            self._health_statuses[node_name].status = "offline"
        print(f"🛑 Node disabled: {node_name}")
        return True
    
    def get_node_config(self, node_name: str) -> Optional[NodeConfig]:
        return self._nodes.get(node_name)
    
    def get_all_configs(self) -> Dict[str, NodeConfig]:
        return dict(self._nodes)
    
    def get_enabled_configs(self) -> Dict[str, NodeConfig]:
        return {k: v for k, v in self._nodes.items() if v.enabled}
    
    def get_client(self, node_name: str) -> Optional[RemoteNodeClient]:
        return self._clients.get(node_name)
    
    def get_all_clients(self) -> Dict[str, RemoteNodeClient]:
        return dict(self._clients)
    
    def get_health_status(self, node_name: str) -> Optional[HealthStatus]:
        return self._health_statuses.get(node_name)
    
    def get_all_health_statuses(self) -> Dict[str, HealthStatus]:
        return dict(self._health_statuses)
    
    def get_online_nodes(self) -> List[str]:
        online = []
        for name, status in self._health_statuses.items():
            if status.status == "online":
                online.append(name)
        return online
    
    def get_offline_nodes(self) -> List[str]:
        offline = []
        for name, status in self._health_statuses.items():
            if status.status == "offline":
                offline.append(name)
        return offline
    
    def add_health_callback(self, callback: Callable[[str, HealthStatus], None]):
        self._health_callbacks.append(callback)
    
    def _trigger_health_callback(self, node_name: str, health: HealthStatus):
        for cb in self._health_callbacks:
            try:
                cb(node_name, health)
            except Exception as e:
                print(f"⚠ Health callback error: {e}")
    
    def _check_health(self, node_name: str) -> HealthStatus:
        if node_name not in self._clients:
            return HealthStatus(status="offline", latency_ms=0.0, last_check=time.time(), failure_count=1)
        
        client = self._clients[node_name]
        return client.health_check()
    
    def _check_health_direct(self, node_name: str) -> HealthStatus:
        if node_name not in self._clients:
            return HealthStatus(status="offline", latency_ms=0.0, last_check=time.time(), failure_count=1)
        
        start_time = time.time()
        try:
            health = self._clients[node_name].health_check()
            health.latency_ms = (time.time() - start_time) * 1000
            health.last_check = time.time()
            
            self._health_statuses[node_name] = health
            self._trigger_health_callback(node_name, health)
            return health
        except Exception as e:
            health = HealthStatus(
                status="offline",
                latency_ms=(time.time() - start_time) * 1000,
                last_check=time.time(),
                failure_count=self._health_statuses.get(node_name, HealthStatus()).failure_count + 1
            )
            self._health_statuses[node_name] = health
            self._trigger_health_callback(node_name, health)
            return health
    
    def start_health_monitoring(self, interval: int = 15):
        import threading
        
        if self._watch_enabled:
            return
        
        def _monitor_loop():
            while self._watch_enabled:
                try:
                    for node_name in list(self.get_enabled_configs().keys()):
                        self._check_health(node_name)
                    time.sleep(interval)
                except Exception as e:
                    print(f"⚠ Health monitor error: {e}")
                    time.sleep(interval)
        
        self._watch_enabled = True
        self._watch_thread = threading.Thread(target=_monitor_loop, daemon=True)
        self._watch_thread.start()
        print(f"🔄 Health monitoring started (interval: {interval}s)")
    
    def stop_health_monitoring(self):
        self._watch_enabled = False
        if self._watch_thread and self._watch_thread.is_alive():
            self._watch_thread.join(timeout=5)
        print("🛑 Health monitoring stopped")


# Global registry instance
_registry_instance: Optional[NodeRegistry] = None


def get_registry() -> NodeRegistry:
    global _registry_instance
    if _registry_instance is None:
        _registry_instance = NodeRegistry()
    return _registry_instance


# ─────────────────────────────────────────────────────────────────
# DEPARTMENT NODE & DISTRIBUTED NETWORK
# ─────────────────────────────────────────────────────────────────

# Departments / nodes in the distributed network
DEPARTMENTS = ["hr", "finance", "legal", "technical", "operations", "marketing"]

# Arm 2 of the three-arm benchmark: one central Chroma collection holds
# every department's chunks, and each DepartmentNode is a metadata-filtered
# view of it. Gated by DAIKN_CENTRAL=1 because it is an evaluation
# configuration, not the way a real deployment splits stores.
CENTRAL_INDEX_MODE = os.getenv("DAIKN_CENTRAL") == "1"

class DepartmentNode:
    """A single distributed knowledge node for one department.
    
    Can be either:
    - Local: Uses PersistentClient with local ChromaDB
    - Remote: Uses HttpClient to connect to a remote ChromaDB server
    """

    def __init__(self, department: str, persist_dir: str = "./chroma_db", client=None, embed_fn=None,
                 registry=None):
        self.department = department
        self.persist_dir = persist_dir
        os.makedirs(persist_dir, exist_ok=True)

        # Pre-initialize BM25 corpus so bm25_search/hybrid_search work
        # even before any ingestion or explicit _load_bm25_corpus() call.
        self._bm25_corpus: list = []
        self._bm25_meta: list = []
        self._bm25_index = None

        self.registry = registry or get_registry()
        self.embed_fn = embed_fn if embed_fn is not None else embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="all-MiniLM-L6-v2"
        )

        # Determine if this is a local or remote node
        node_config = self.registry.get_node_config(department)
        if node_config is None:
            # Fallback: create local node
            self.client = chromadb.PersistentClient(path=persist_dir)
            self._local_node = True
            print(f"📁 Local node created for department: {department}")
        elif hasattr(node_config, 'host') and node_config.host and getattr(node_config, 'enabled', True):
            # Remote node (enabled in nodes.yaml). Don't crash if server offline —
            # keep remote mode with lazy client so main app still starts.
            self._local_node = False
            try:
                self.client = RemoteNodeClient(node_config)
            except Exception as e:
                # HttpClient connects on init in chroma>=1.x; offline -> placeholder
                self.client = None
                self._remote_config = node_config
                print(f"🌐 Remote node {department} offline at startup ({str(e)[:80]}), will retry on query")
            else:
                print(f"🌐 Remote node configured for department: {department} at {node_config.host}:{node_config.port}")
        else:
            # Fallback: create local node
            self.client = chromadb.PersistentClient(path=persist_dir)
            self._local_node = True
            print(f"📁 Local node created for department: {department}")

        self.collection = self._init_collection()

        # Populate BM25 corpus from any already-persisted chunks so a
        # fresh process (e.g. web_server restart) can search immediately.
        if getattr(self, "_local_node", False) and self.collection is not None:
            try:
                self._load_bm25_corpus()
            except Exception:
                pass

    def _init_collection(self):
        """Initialize the ChromaDB collection."""
        if self._local_node:
            client = self.client
        else:
            return None

        if CENTRAL_INDEX_MODE:
            # The central collection was built by scripts/eval_arms.py with
            # explicit embeddings and a persisted embedding config.Sending a
            # different (sentence-transformers) one here would trip chroma's
            # function-conflict check and every node would fail to attach —
            # queries embed with the persisted default, which is the same
            # MiniLM model.
            return client.get_or_create_collection(name="central_node")
        collection = client.get_or_create_collection(
            name=f"{self.department}_node",
            embedding_function=self.embed_fn,
            metadata={"hnsw:space": "cosine"}
        )
        return collection

    def _scope(self) -> Optional[dict]:
        """The metadata scope of this node in central-index mode."""
        return {"department": self.department} if CENTRAL_INDEX_MODE else None

    # ── Ingestion ──────────────────────────────────────────────

    def ingest(self, okf_doc: OKFDocument):
        """Ingest an OKF document into this node."""
        if self._local_node:
            self.collection.upsert(
                ids=[f"{okf_doc.doc_id}_chunk{i}" for i in range(len(okf_doc.chunks))],
                documents=list(okf_doc.chunks),
                metadatas=[{
                    "doc_id":      okf_doc.doc_id,
                    "title":       okf_doc.title,
                    "department":  okf_doc.department,
                    "source_file": okf_doc.source_file,
                    "author":      okf_doc.author,
                    "doc_type":    okf_doc.doc_type,
                    "ingested_at": okf_doc.ingested_at,
                    "keywords":    ", ".join(okf_doc.keywords),
                    "quality":     str(okf_doc.quality_score),
                    "chunk_index": str(i),
                } for i in range(len(okf_doc.chunks))]
            )
            self._load_bm25_corpus()
        else:
            print(f"📤 Remote ingestion not directly supported for {self.department}; "
                  "use the department laptop's own ingestion process")

    def _ensure_remote_client(self):
        """Lazily (re)connect remote client when server comes back online."""
        if getattr(self, "_local_node", True):
            return self.client
        if getattr(self, "client", None) is not None:
            return self.client
        # Negative cache: don't hammer HttpClient init (blocks ~5s) on every offline query
        import time as _t
        if _t.time() < getattr(self, "_remote_retry_after", 0):
            raise ConnectionRefusedError(f"Remote node {self.department} is offline (retry in a few seconds)")
        cfg = getattr(self, "_remote_config", None) or self.registry.get_node_config(self.department)
        if cfg is None:
            raise RuntimeError(f"Remote node {self.department} offline (no config)")
        try:
            self.client = RemoteNodeClient(cfg)
        except Exception as e:
            self._remote_retry_after = _t.time() + 15
            raise ConnectionRefusedError(f"Remote node {self.department} is offline ({str(e)[:80]})")
        self._remote_config = cfg
        return self.client

    # ── Retrieval ──────────────────────────────────────────────

    def vector_search(self, query: str, top_k: int = 3) -> list[dict]:
        """Semantic vector search."""
        if self._local_node:
            total = self.collection.count()
            if total == 0:
                return []
            results = self.collection.query(
                query_texts=[query],
                n_results=min(top_k, total),
                **({"where": self._scope()} if self._scope() else {})
            )
            hits = []
            for doc, meta, dist in zip(
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0]
            ):
                hits.append({
                    "text":   doc,
                    "meta":   meta,
                    "score":  round(1 - dist, 4),
                    "method": "vector"
                })
            return hits
        else:
            return self._ensure_remote_client().vector_search(query, top_k)

    def bm25_search(self, query: str, top_k: int = 3) -> list[dict]:
        """BM25 keyword search."""
        if self._local_node:
            index = getattr(self, "_bm25_index", None)
            if index is None:
                # Corpus not loaded yet (e.g. node created from persisted
                # ChromaDB) — try loading it now instead of failing.
                try:
                    self._load_bm25_corpus()
                except Exception:
                    return []
                index = getattr(self, "_bm25_index", None)
                if index is None:
                    return []
            corpus = self._bm25_corpus
            tokenized_query = query.lower().split()
            scores = index.get_scores(tokenized_query)
            top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]
            hits = []
            for idx in top_indices:
                if scores[idx] > 0:
                    hits.append({
                        "text":   " ".join(self._bm25_corpus[idx]),
                        "meta":   self._bm25_meta[idx],
                        "score":  round(float(scores[idx]) / 10, 4),
                        "method": "bm25"
                    })
            return hits
        else:
            return self._ensure_remote_client().bm25_search(query, top_k)

    def hybrid_search(self, query: str, top_k: int = 3) -> list[dict]:
        """Combine BM25 + vector results, deduplicate, rank by combined score."""
        if self._local_node:
            vec_hits  = self.vector_search(query, top_k)
            bm25_hits = self.bm25_search(query, top_k)

            merged: dict[str, dict] = {}
            for hit in vec_hits + bm25_hits:
                key = hit["text"][:80]
                if key in merged:
                    merged[key]["score"] = round((merged[key]["score"] + hit["score"]) / 2, 4)
                    merged[key]["method"] = "hybrid"
                else:
                    merged[key] = hit

            ranked = sorted(merged.values(), key=lambda x: x["score"], reverse=True)
            return ranked[:top_k]
        else:
            return self._ensure_remote_client().hybrid_search(query, top_k)

    # ── Helpers ────────────────────────────────────────────────

    def _load_bm25_corpus(self):
        """Load all stored documents for BM25 indexing (local only).

        The index is built once here and reused by every search; building it
        per query made each query cost the whole corpus.
        """
        if self._local_node:
            total = self.collection.count()
            if total == 0:
                self._bm25_corpus = []
                self._bm25_meta = []
                self._bm25_index = None
                return
            # Full-corpus get() over the page window trips chroma's SQLite
            # 'too many SQL variables' limit past ~20k rows, so read in
            # limit/offset pages. The in-memory BM25 index is built once per
            # process, so the extra round trips are startup-only.
            docs, metas = [], []
            while len(docs) < total:
                page = self.collection.get(include=["documents", "metadatas"],
                                           limit=5000, offset=len(docs))
                if not page["ids"]:
                    break
                docs.extend(page["documents"] or [])
                metas.extend(page["metadatas"] or [])
            scope = self._scope()
            if scope:
                dept = scope["department"]
                pairs = [(d, m) for d, m in zip(docs, metas) if m.get("department") == dept]
                docs = [d for d, _ in pairs]
                metas = [m for _, m in pairs]
            self._bm25_corpus = [d.lower().split() for d in docs]
            self._bm25_meta   = metas
            self._bm25_index   = BM25Okapi(self._bm25_corpus) if self._bm25_corpus else None

    def doc_count(self) -> int:
        """Return document count for this node."""
        if self._local_node:
            # The scope filter is not supported on count in Chroma 1.5, so a
            # central-mode node reports the shared index's total.
            return self.collection.count()
        else:
            try:
                status = self._ensure_remote_client().health_check()
                return int(status.doc_count or 0)
            except Exception:
                return 0

    @property
    def is_remote(self) -> bool:
        """True when this node talks to a remote Chroma server."""
        return not getattr(self, "_local_node", True)


class DistributedNetwork:
    """Manages all department nodes together."""

    def __init__(self, persist_dir: str = "./chroma_db"):
        self.persist_dir = persist_dir
        os.makedirs(persist_dir, exist_ok=True)

        # Initialize the node registry
        self.registry = get_registry()

        # Build node references from registry
        self.nodes: dict[str, DepartmentNode] = {}
        self._node_statuses: dict[str, HealthStatus] = {}
        self._live_probe: dict[str, tuple] = {}

        # Create DepartmentNode instances for each registered department
        enabled_configs = self.registry.get_enabled_configs()
        for dept_name in DEPARTMENTS:
            if dept_name in enabled_configs:
                try:
                    node = DepartmentNode(
                        dept_name,
                        persist_dir=persist_dir,
                        registry=self.registry
                    )
                    self.nodes[dept_name] = node
                    if dept_name in self.registry._health_statuses:
                        self._node_statuses[dept_name] = self.registry._health_statuses[dept_name]
                except Exception as e:
                    print(f"⚠ Could not create node for {dept_name}: {e}")
                    try:
                        local_node = DepartmentNode(dept_name, persist_dir=persist_dir, registry=self.registry)
                        self.nodes[dept_name] = local_node
                    except Exception as e2:
                        print(f"❌ Failed to create fallback node for {dept_name}: {e2}")
            else:
                try:
                    local_node = DepartmentNode(dept_name, persist_dir=persist_dir, registry=self.registry)
                    self.nodes[dept_name] = local_node
                except Exception as e:
                    print(f"⚠ Could not create local node for {dept_name}: {e}")

    def get_node(self, department: str) -> DepartmentNode:
        if department in self.nodes:
            return self.nodes[department]
        try:
            node = DepartmentNode(department, registry=self.registry)
            self.nodes[department] = node
            return node
        except Exception as e:
            raise KeyError(f"Department node '{department}' not available: {e}")

    def get_node_status(self, department: str, max_age: float = 2.0) -> Optional[HealthStatus]:
        """Health of a node. A remote node is probed live, but the answer is
        reused for a couple of seconds: one request must not pay for the
        same round trip several times."""
        if department in self.registry._health_statuses:
            node = self.nodes.get(department)
            if node is not None and getattr(node, "is_remote", False):
                cached = self._live_probe.get(department)
                if cached and (time.time() - cached[0]) < max_age:
                    return cached[1]
                try:
                    live = node._ensure_remote_client().health_check()
                except Exception:
                    live = HealthStatus(status="offline", latency_ms=0.0, last_check=time.time(), failure_count=1)
                self._live_probe[department] = (time.time(), live)
                self.registry._health_statuses[department] = live
                return live
            return self.registry._health_statuses[department]
        return self._node_statuses.get(department)

    def get_all_statuses(self) -> dict[str, HealthStatus]:
        statuses = dict(self._node_statuses)
        for name, status in self.registry.get_all_health_statuses().items():
            if name not in statuses:
                statuses[name] = status
        return statuses

    def status(self) -> dict:
        """Return chunk counts per department: {dept: int}.

        NOTE: callers in main.py, ingest.py and web_server.py all expect
        plain int values (e.g. `count > 0`, `f"{count} chunks"`), so this
        must NOT return nested dicts. Use get_all_statuses() for detailed
        HealthStatus objects.
        """
        result: dict[str, int] = {}
        for dept in DEPARTMENTS:
            try:
                node = self.nodes.get(dept)
                if node is None:
                    result[dept] = 0
                else:
                    result[dept] = int(node.doc_count() or 0)
            except Exception:
                result[dept] = 0
        return result

    def get_online_nodes(self) -> list[str]:
        online = []
        for dept in DEPARTMENTS:
            status = self.get_node_status(dept)
            if status and status.status == "online":
                online.append(dept)
        return online

    def get_offline_nodes(self) -> list[str]:
        offline = []
        for dept in DEPARTMENTS:
            status = self.get_node_status(dept)
            if status and status.status == "offline":
                offline.append(dept)
        return offline

    def _yaml_entry(self, department: str) -> Optional[Dict[str, Any]]:
        """Raw config/nodes.yaml entry for a department (even when disabled)."""
        try:
            return self.registry.config_loader._raw_config.get("nodes", {}).get(department)
        except Exception:
            return None

    def mount_kind(self, department: str) -> str:
        """Where a department is served from: local partition or remote server."""
        if self.registry.get_node_config(department) is not None:
            return "remote"
        entry = self._yaml_entry(department)
        if entry and str(entry.get("host", "")) not in ("", "127.0.0.1", "localhost", "::1"):
            return "remote"
        return "local"

    def is_mounted(self, department: str) -> bool:
        """Whether a department should appear on the home page / receive queries."""
        if self.mount_kind(department) == "local":
            entry = self._yaml_entry(department)
            # Explicit admin unmount of a local dept is recorded via unmounted_local flag.
            if entry and entry.get("unmounted_local"):
                return False
            return True
        return self.registry.get_node_config(department) is not None