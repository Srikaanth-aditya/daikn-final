"""
DAIKN Query Cache

SQLite-backed cache of grounded answers, with TTL and LRU eviction. It is
what lets a department node that is offline still answer from what the
network already retrieved.
"""

import os
import sqlite3
import json
import time
import hashlib
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from pathlib import Path
from datetime import timedelta


@dataclass
class CachedResult:
    """A cached query result."""
    query_id: int
    query_text: str
    results_json: str  # JSON serialized list of chunks
    created_at: float
    expires_at: float
    hit_count: int = 0
    node_status_snapshot: Optional[Dict[str, str]] = None  # {dept: "online"|"offline"}


class QueryCache:
    """SQLite-backed cache of grounded answers with TTL and LRU eviction."""

    def __init__(self, db_path: str, ttl_hours: int = 24, max_entries: int = 10000):
        """
        Initialize the query cache.

        Args:
            db_path: Path to SQLite database file
            ttl_hours: Time-to-live in hours for cached entries
            max_entries: Maximum number of entries before LRU eviction
        """
        self.db_path = db_path
        self.ttl = timedelta(hours=ttl_hours)
        self.max_entries = max_entries

        # Ensure directory exists
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)

        self._init_db()

    def _init_db(self):
        """Initialize the SQLite database schema."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS query_cache (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query_text TEXT NOT NULL,
                    query_hash TEXT NOT NULL,
                    results_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    hit_count INTEGER DEFAULT 0,
                    node_status_snapshot TEXT,  -- JSON dict
                    UNIQUE(query_hash)
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_query_hash ON query_cache(query_hash)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_expires_at ON query_cache(expires_at)
            """)
            conn.commit()

    def _get_hash(self, query: str) -> str:
        """Generate a hash for the query text."""
        return hashlib.sha256(query.lower().strip().encode()).hexdigest()[:32]

    def get(self, query: str) -> Optional[CachedResult]:
        """
        Get the cached result for an exact query match, if it has not expired.

        Args:
            query: The query text

        Returns:
            CachedResult if found and not expired, None otherwise
        """
        query_hash = self._get_hash(query)
        now = time.time()

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("""
                SELECT * FROM query_cache
                WHERE query_hash = ? AND expires_at > ?
            """, (query_hash, now)).fetchone()

            if row:
                conn.execute("""
                    UPDATE query_cache SET hit_count = hit_count + 1 WHERE id = ?
                """, (row["id"],))
                conn.commit()

                return CachedResult(
                    query_id=row["id"],
                    query_text=row["query_text"],
                    results_json=row["results_json"],
                    created_at=row["created_at"],
                    expires_at=row["expires_at"],
                    hit_count=row["hit_count"],
                    node_status_snapshot=json.loads(row["node_status_snapshot"]) if row["node_status_snapshot"] else None
                )
        return None

    def set(self, query: str, results: List[Dict[str, Any]],
            node_status: Optional[Dict[str, str]] = None) -> int:
        """
        Store grounded results in the cache.

        Args:
            query: The query text
            results: List of result chunks
            node_status: Current node status snapshot

        Returns:
            The query ID of the cached entry
        """
        query_hash = self._get_hash(query)
        now = time.time()
        expires_at = now + self.ttl.total_seconds()
        results_json = json.dumps(results)
        status_json = json.dumps(node_status) if node_status else None

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            existing = conn.execute(
                "SELECT id FROM query_cache WHERE query_hash = ?",
                (query_hash,)
            ).fetchone()

            if existing:
                conn.execute("""
                    UPDATE query_cache
                    SET query_text = ?, results_json = ?,
                        expires_at = ?, hit_count = 0, node_status_snapshot = ?
                    WHERE id = ?
                """, (query, results_json, expires_at, status_json, existing["id"]))
                query_id = existing["id"]
            else:
                cursor = conn.execute("""
                    INSERT INTO query_cache
                    (query_text, query_hash, results_json,
                     created_at, expires_at, node_status_snapshot)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (query, query_hash, results_json, now, expires_at, status_json))
                query_id = cursor.lastrowid

            conn.commit()

        # Enforce LRU eviction if over limit
        self._evict_if_needed()

        return query_id

    def _evict_if_needed(self):
        """Evict the least used entries if over max_entries."""
        with sqlite3.connect(self.db_path) as conn:
            count = conn.execute("SELECT COUNT(*) FROM query_cache").fetchone()[0]
            if count > self.max_entries:
                to_delete = count - self.max_entries
                conn.execute("""
                    DELETE FROM query_cache
                    WHERE id IN (
                        SELECT id FROM query_cache
                        ORDER BY hit_count ASC, created_at ASC
                        LIMIT ?
                    )
                """, (to_delete,))
                conn.commit()
