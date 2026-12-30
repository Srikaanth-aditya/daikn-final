"""
DAIKN LLM Cache

A prompt-keyed cache of model answers. Two reasons it exists:

- Cost: a repeated question is a repeated prompt, and a repeated prompt
  should not be paid for twice.
- Reproducibility: the benchmark can be re-run without spending quota,
  so the numbers in the README can be checked by anyone.

The key is the hash of the whole prompt, so the answer is only reused for
the identical prompt. A prompt that carries a caller's retrieved context
therefore never serves another role's answer.
"""

import hashlib
import sqlite3
import time
from pathlib import Path
from typing import Optional


class LLMCache:
    """SQLite cache of model answers, keyed by the prompt."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS llm_cache (
                    key TEXT PRIMARY KEY,
                    prompt_hash TEXT NOT NULL,
                    response TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    hits INTEGER DEFAULT 0
                )
            """)
            conn.commit()

    @staticmethod
    def key_for(prompt: str) -> str:
        return hashlib.sha256(prompt.encode("utf-8")).hexdigest()

    def get(self, prompt: str) -> Optional[str]:
        key = self.key_for(prompt)
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT response FROM llm_cache WHERE key = ?", (key,)
            ).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE llm_cache SET hits = hits + 1 WHERE key = ?", (key,))
            conn.commit()
        return row[0]

    def set(self, prompt: str, response: str) -> None:
        key = self.key_for(prompt)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO llm_cache (key, prompt_hash, response, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET response = excluded.response
            """, (key, key, response, time.time()))
            conn.commit()

    def stats(self) -> dict:
        with sqlite3.connect(self.db_path) as conn:
            total = conn.execute("SELECT COUNT(*) FROM llm_cache").fetchone()[0]
            hits = conn.execute("SELECT SUM(hits) FROM llm_cache").fetchone()[0] or 0
        return {"entries": total, "hits": hits}
