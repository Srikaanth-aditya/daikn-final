"""
OKF — Open Knowledge Format
Normalizes any document into DAIKN's standard format before indexing.
"""

import hashlib
import datetime
from dataclasses import dataclass, field
from typing import List


@dataclass
class OKFDocument:
    doc_id: str
    title: str
    department: str
    source_file: str
    author: str
    created_at: str
    ingested_at: str
    doc_type: str          # policy / report / record / manual
    chunks: List[str] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)
    quality_score: float = 1.0


def normalize_to_okf(
    raw_text: str,
    title: str,
    department: str,
    source_file: str,
    author: str = "Unknown",
    doc_type: str = "policy",
    chunk_size: int = 300,
    chunk_overlap: int = 50
) -> OKFDocument:
    """Convert raw text into OKF standard format."""

    # Clean text
    cleaned = " ".join(raw_text.split())

    # Create unique doc ID from content hash
    doc_id = hashlib.md5(cleaned.encode()).hexdigest()[:12]

    # Chunk the text
    words = cleaned.split()
    chunks = []
    start = 0
    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunk = " ".join(words[start:end])
        chunks.append(chunk)
        start += chunk_size - chunk_overlap

    # Extract keywords (simple frequency-based)
    stopwords = {"the", "a", "an", "is", "in", "on", "at", "to", "for",
                 "of", "and", "or", "with", "that", "this", "it", "be",
                 "are", "was", "were", "will", "shall", "by", "as", "from"}
    word_freq = {}
    for w in words:
        w_clean = w.lower().strip(".,;:\"'()")
        if w_clean not in stopwords and len(w_clean) > 3:
            word_freq[w_clean] = word_freq.get(w_clean, 0) + 1
    keywords = sorted(word_freq, key=word_freq.get, reverse=True)[:15]

    # Quality score based on content length
    quality_score = min(1.0, len(words) / 200)

    provenance = {
        "source_file": source_file,
        "department": department,
        "author": author,
        "doc_type": doc_type,
        "hash": doc_id
    }

    return OKFDocument(
        doc_id=doc_id,
        title=title,
        department=department,
        source_file=source_file,
        author=author,
        created_at="2024-01-01",
        ingested_at=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        doc_type=doc_type,
        chunks=chunks,
        keywords=keywords,
        provenance=provenance,
        quality_score=round(quality_score, 2)
    )
