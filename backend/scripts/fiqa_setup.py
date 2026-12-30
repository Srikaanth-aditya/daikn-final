#!/usr/bin/env python3
"""Prepare the FiQA corpus for DAIKN: classify, ingest, build the gold set.

FiQA-2018 is a real retrieval benchmark of 57,638 financial Q&A passages
with 6,648 queries and human relevance judgments (qrels). The data lives
in backend/data/fiqa (see the README) and never enters git.

    python scripts/fiqa_setup.py --classify          # corpus -> departments
    python scripts/fiqa_setup.py --ingest            # -> ./chroma_db_fiqa
    python scripts/fiqa_setup.py --gold-set          # -> eval/gold_set_fiqa.py
    python scripts/fiqa_setup.py                     # all three

The dataset has no department labels. Each passage is classified into the
six departments DAIKN already has (hr, finance, legal, technical,
operations, marketing) by keyword score, so the permission model and the
gold set live in the same shape as the sample corpus. The numbers in the
passages are what the Zero-Trust redaction masks; the law/rules content
is what lands in LEGAL; the systems content is TECHNICAL.
"""

import argparse
import json
import random
import re
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))
DATA_DIR = BACKEND_DIR / "data" / "fiqa"
CLASSIFIED = DATA_DIR / "classified.jsonl"

DEPARTMENTS = ["hr", "finance", "legal", "technical", "operations", "marketing"]

# Keyword scores per department. Order matters for ties: LEGAL wins
# insurance/claims questions ("insurance deductible" is a legal matter),
# FINANCE wins investing, TAX happens in FINANCE.
KEYWORDS = {
    "legal": ["insuranc", "claim", "lawsuit", "lawyer", "liabilit", "fraud",
              "compliance", "regulat", "dispute", "contract", "warrant", "scam",
              "court", "fine"],
    "finance": ["invest", "stock", "mutual fund", "tax", "retirement", "401k",
                "ira", "dividend", "bond", "market", "portfolio", "savings",
                "loan", "mortgage", "interest", "credit card", "debit", "bank",
                "roth", "capital gain", "trading", "fund", "equity", "inflation"],
    "hr": ["salary", "job", "employe", "wage", "employer", "career", "recruit",
           "training", "resign", "interview", "boss", "coworker", "overtime",
           "benefit", "vacation", "payroll", "raise"],
    "technical": ["app", "software", "website", "online", "digital", "mobile",
                  "automatic", "algorithm", "cryptocurrenc", "bitcoin", "wallet",
                  "server", "database"],
    "operations": ["expense", "invoice", "vat", "revenue", "profit", "accounting",
                   "inventory", "supplier", "logistic", "business plan",
                   "startup cost", "cash flow", "budget"],
    "marketing": ["social media", "advertis", "affiliate", "seo", "email list",
                  "customer acquisition", "brand", "launch", "promotion"],
}

TITLE_FALLBACK = re.compile(r"^([^.!?]{5,80})", re.I)


def classify(dept_scores: dict) -> str:
    best, best_score = "finance", -1
    for dept in DEPARTMENTS:
        score = dept_scores.get(dept, 0)
        if score > best_score:
            best, best_score = dept, score
    return best


def department_of(text: str) -> str:
    low = text.lower()
    scores = {}
    for dept, words in KEYWORDS.items():
        s = 0
        for w in words:
            n = low.count(w)
            # A 12+ character keyword is a phrase worth double.
            s += (2 if len(w) >= 12 else 1) * n
        scores[dept] = s
    return classify(scores)


def chunk_text(text: str, limit: int = 1100) -> list:
    """The pipeline treats one passage as one document; only long ones split."""
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return [text]
    parts, buf = [], []
    for sentence in re.split(r"(?<=[.!?]) ", text):
        if buf and len(" ".join(buf)) + len(sentence) + 1 > limit:
            parts.append(" ".join(buf))
            buf = []
        buf.append(sentence)
    if buf:
        parts.append(" ".join(buf))
    return parts


def classify_corpus() -> dict:
    """Classify every passage, report how many went where."""
    rows, counts = [], {d: 0 for d in DEPARTMENTS}
    with open(DATA_DIR / "corpus.jsonl", encoding="utf-8") as fh:
        for line in fh:
            doc = json.loads(line)
            text = doc.get("text", "").strip()
            if len(text) < 20:
                continue
            dept = department_of(f"{doc.get('title', '')} {text}")
            lead = TITLE_FALLBACK.match(text)
            title = doc.get("title", "").strip() or (lead.group(0).strip() + "..." if lead else f"FiQA passage {doc['_id']}")
            rows.append({"id": doc["_id"], "title": title, "text": text, "department": dept})
            counts[dept] += 1
    with open(CLASSIFIED, "w", encoding="utf-8") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("classification:", {k: v for k, v in sorted(counts.items(), reverse=True)},
          f"total={len(rows)}")
    return {"rows": len(rows)}


# ── Ingest into the six department nodes ────────────────────────

def ingest_corpus(limit: int | None = None) -> dict:
    import chromadb
    from chromadb.utils import embedding_functions

    rows = []
    with open(CLASSIFIED, encoding="utf-8") as fh:
        for line in fh:
            rows.append(json.loads(line))
            if limit and len(rows) >= limit:
                break

    db = chromadb.PersistentClient(path=str(BACKEND_DIR / "chroma_db_fiqa"))
    by_dept: dict = {d: [] for d in DEPARTMENTS}
    for row in rows:
        chunks = chunk_text(row["text"])
        for i, chunk in enumerate(chunks):
            by_dept[row["department"]].append({
                "id": f"{row['id']}_chunk{i}",
                "doc": chunk,
                "meta": {
                    "doc_id": row["id"], "title": row["title"],
                    "department": row["department"],
                    "source_file": f"fiqa_{row['department']}.jsonl",
                    "author": "FiQA-2018 corpus", "doc_type": "report",
                    "ingested_at": "2026-10-22", "keywords": "fiqa",
                    "quality": "0.8", "chunk_index": str(i),
                },
            })

    ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
    total = 0
    for dept in DEPARTMENTS:
        items = by_dept[dept]
        collection = db.get_or_create_collection(
            name=f"{dept}_node", embedding_function=ef, metadata={"hnsw:space": "cosine"}
        )
        try:
            db.delete_collection(f"{dept}_node")  # a re-run replaces the corpus, never duplicates it
        except Exception:
            pass
        collection = db.get_or_create_collection(
            name=f"{dept}_node", embedding_function=ef, metadata={"hnsw:space": "cosine"}
        )
        for begin in range(0, len(items), 256):
            batch = items[begin:begin + 256]
            collection.upsert(
                ids=[x["id"] for x in batch],
                documents=[x["doc"] for x in batch],
                metadatas=[x["meta"] for x in batch],
            )
        total += len(items)
        print(f"   {dept}_node: {len(items)} chunk(s) (episodes {len({x['meta']['doc_id'] for x in items})} doc(s))")
    return {"chunks": total}


# ── Gold set from the qrels ──────────────────────────────────────

def _router_targets(question: str) -> set:
    """Which departments the offline intent router would send this to.

    Mirrors the keyword fallback in the pipeline's query-understanding
    agent, so the generated refusals test questions whose intent the
    router actually identifies — a refusal test only means something
    when the routing name would land on it.
    """
    from agents import DEPT_KEYWORDS

    low = question.lower()
    return {dept for dept, words in DEPT_KEYWORDS.items() if any(w in low for w in words)}


def load_qrels() -> dict:
    """query-id -> the relevant corpus-id ('score: 1' rows only)."""
    qrels = {}
    for name in ("qrels_dev.jsonl", "qrels_test.jsonl"):
        with open(DATA_DIR / name, encoding="utf-8") as fh:
            for line in fh:
                row = json.loads(line)
                if str(row.get("score")) in ("1", "2", "3"):
                    qrels.setdefault(row["query-id"], row["corpus-id"])
    return qrels


def snippets_of(text: str) -> list:
    """One expected fact per chunk of the relevant passage.

    grounding is measured on the answer text, which quotes the retrieved
    chunks verbatim. A long passage is ingested as several chunks, so the
    expected fact is derived per chunk — whichever chunk the retriever
    finds, its fact can appear in the quoted answer.
    Returns a list of whitespace-normalized candidates (usually 1-2).
    """
    text = " ".join(str(text).split())
    facts = []
    for chunk in chunk_text(text) or [text]:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", chunk) if len(s) > 25]
        if not sentences:
            continue
        best = next((s for s in sentences if re.search(r"\d", s)), sentences[0])
        fact = best[:110].strip()
        if fact not in facts:
            facts.append(fact)
    return facts or [text[:110].strip()]


def build_gold_set(candidates_per_dept: int = 4) -> int:
    random.seed(17)
    qrels = load_qrels()
    with open(DATA_DIR / "queries.jsonl", encoding="utf-8") as fh:
        queries = {json.loads(line)["_id"]: " ".join(json.loads(line)["text"].split())
                   for line in fh}
    corpus = {}
    with open(CLASSIFIED, encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            corpus[row["id"]] = row

    # Role -> departments it may read (the same clearance the live store has).
    from eval.gold_set import ROLE_DEPARTMENTS
    by_dept: dict = {d: [] for d in DEPARTMENTS}
    for qid, cid in qrels.items():
        doc = corpus.get(cid)
        question = queries.get(qid, "").strip()
        if not doc or len(question) > 220:
            continue
        by_dept[doc["department"]].append({
            "qid": qid, "doc": doc, "question": question,
        })

    items = []
    seen_denials = set()
    for dept in DEPARTMENTS:
        pool = by_dept[dept]
        if not pool:
            continue
        reader_roles = [r for r, depts in ROLE_DEPARTMENTS.items() if dept in depts]
        readers_left = [r for r in reader_roles if r != "admin"]
        if not readers_left and not reader_roles:
            continue  # no role would ever answer for this department
        reader = next((r for r in readers_left if r != "admin"), reader_roles[0])
        random.shuffle(pool)
        for chosen in pool[:candidates_per_dept]:
            passage = chosen["doc"]["text"]
            items.append({
                "id": f"fiqa-{chosen['qid']}",
                "question": chosen["question"],
                "role": reader,
                "expect_departments": [dept],
                "expect_source": chosen["doc"]["title"] or None,
                "snippets": [snippets_of(passage)],
            })
        # One question the role is NOT allowed to ask: an RBAC refusal. The
        # question must be one the ROUTER would target at that department
        # (its vocabulary matches the department), because a refusal test
        # only means something when the intent is identified first — the
        # same rule the hand-written gold set follows.
        blocked = next((d for d in DEPARTMENTS if d != dept and by_dept[d]), None)
        if blocked and by_dept[blocked]:
            denied_role = next((r for r, depts in ROLE_DEPARTMENTS.items()
                                if blocked not in depts and r != "admin"), None)
            pool_b = [pick for pick in by_dept[blocked]
                      if blocked in _router_targets(pick["question"])]
            if denied_role and pool_b:
                chosen_b = pool_b[candidates_per_dept] if len(pool_b) > candidates_per_dept else pool_b[0]
                if chosen_b["qid"] not in seen_denials:
                    seen_denials.add(chosen_b["qid"])
                    items.append({
                        "id": f"denied-fiqa-{chosen_b['qid']}",
                        "question": chosen_b["question"],
                        "role": denied_role,
                        "expect_departments": [],
                        "expect_source": None,
                        "snippets": [],
                        "expect_access": "denied",
                        "blocked_department": blocked,
                    })

    script = (
        '"""Gold set built from the FiQA-2018 retrieval benchmark.\n\n'
        'Generated by scripts/fiqa_setup.py -- the questions are real user\n'
        'queries, the relevant passage for each is a human judgment (qrels),\n'
        'and the departments come from scripts/fiqa_setup.py (keyword\n'
        'classification). The expected fact of each item is a sentence of\n'
        'its relevant passage, so grounding measures whether the RIGHT\n'
        "passage's content reached the answer.\\n\\nFiles: backend/data/fiqa.\\n"
        '"""\n\n'
        "GOLD_SET = " + json.dumps(items, indent=4, ensure_ascii=False).replace("null", "None").replace("true", "True") + "\n"
    )
    path = BACKEND_DIR / "eval" / "gold_set_fiqa.py"
    path.write_text(script, encoding="utf-8")
    print(f"gold set: {len(items)} questions -> {path.name} "
          f"({sum(1 for i in items if str(i['id']).startswith('denied'))} refusals)")

    # The query list a reviewer uses, one real question per row.
    lines = [
        "# DAIKN query book — real questions from the FiQA-2018 corpus",
        "",
        "Every question below is a real user question from the 6,648 the dataset ships,",
        "chosen because a department in the knowledge base holds its relevant document",
        "(per the human relevance judgments). Ask as the role shown; sign in as a role",
        "with a different clearance to see the refusal path. The gold set", "",
        "(`eval/gold_set_fiqa.py`) asks the evaluable ones automatically.", "",
    ]
    for dept in DEPARTMENTS:
        pool = by_dept[dept]
        if not pool:
            continue
        reader_roles = [r for r, depts in ROLE_DEPARTMENTS.items() if dept in depts]
        reader = next((r for r in reader_roles if r != "admin"), reader_roles[0])
        lines.append(f"## {dept.upper()} — ask as `{reader}`")
        lines.append("")
        for chosen in pool[:5]:
            lines.append(f"- {chosen['question']}")
    (BACKEND_DIR.parent / "query.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"query book -> ../query.md")
    return len(items)


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare the FiQA corpus.")
    parser.add_argument("--classify", action="store_true")
    parser.add_argument("--ingest", action="store_true")
    parser.add_argument("--gold-set", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    if not any([args.classify, args.ingest, args.gold_set]):
        args.classify = args.ingest = args.gold_set = True

    if not (DATA_DIR / "corpus.jsonl").exists():
        print("data/fiqa missing — download per backend/README.md, 'The FiQA corpus'.")
        return 1
    if args.classify and not CLASSIFIED.exists():
        classify_corpus()
    if args.ingest:
        result = ingest_corpus(limit=args.limit)
        print("ingest:", result)
    if args.gold_set:
        build_gold_set()
    return 0


if __name__ == "__main__":
    sys.exit(main())
