"""
DAIKN evaluation runner.

Runs the gold set against a live server and reports the numbers a RAG
project is judged on: did the right passage get retrieved, did the answer
stay grounded in it, and did anything leak to a caller who is not cleared
for it.

    python -m eval.runner                 # full run, writes eval/results/metrics.json
    python -m eval.runner --port 8011     # on another port

The server runs inside this process, so the corpus, the vector store and
the API are all the same objects the product uses.
"""

import json
import os
import statistics
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

BACKEND_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = BACKEND_DIR / "eval" / "results"

# The benchmark uses its own security store, so a run never writes into the
# store the application uses.
os.environ["DAIKN_DB_PATH"] = os.environ.get(
    "DAIKN_EVAL_DB", str(RESULTS_DIR / "eval_security.db")
)

import uvicorn

from eval.gold_set import (CREDENTIALS, DEPARTMENT_SECRETS, GOLD_SET,
                           MONEY_SECRETS, ROLE_DEPARTMENTS)
from nodes import get_config
from okf import normalize_to_okf
from sample_data import SAMPLE_DOCUMENTS


# ── Corpus ──────────────────────────────────────────────────────

def ensure_corpus(network) -> int:
    """Load the sample documents into any node that is empty.

    The sample set is the reproducible corpus the gold set is written
    against, so a fresh clone can be measured without a data dump.
    """
    loaded = 0
    for dept, docs in SAMPLE_DOCUMENTS.items():
        node = network.get_node(dept)
        if node.doc_count() > 0:
            continue
        for doc_info in docs:
            node.ingest(normalize_to_okf(
                raw_text=doc_info["content"],
                title=doc_info["title"],
                department=dept,
                source_file=doc_info["source_file"],
                author=doc_info["author"],
                doc_type=doc_info["doc_type"],
            ))
        loaded += 1
    return loaded


# ── Server ──────────────────────────────────────────────────────

def start_server(port: int):
    """Run the API in a thread and wait until it answers."""
    import web_server

    config = uvicorn.Config(web_server.app, host="127.0.0.1", port=port,
                             log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    for _ in range(200):
        try:
            requests.get(f"{base}/api/nodes", timeout=1)
            return server, base
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("the server did not come up")


def login(base: str, role: str) -> str:
    username, password = CREDENTIALS[role]
    response = requests.post(f"{base}/api/auth/login", json={
        "username": username, "password": password
    }, timeout=30)
    response.raise_for_status()
    return response.json()["token"]


# ── Scoring ─────────────────────────────────────────────────────

EXTRACTIVE_FALLBACK = "Summary of retrieved departmental records"


def _has(text: str, variants) -> bool:
    low = text.lower()
    return any(v.lower() in low for v in variants)


def score_item(item, payload, latency_ms) -> dict:
    """Score one gold item against the API response."""
    answer = (payload.get("answer") or "")
    telemetry = payload.get("telemetry") or {}
    role = item["role"]
    readable = set(ROLE_DEPARTMENTS.get(role, []))
    retrieved = telemetry.get("retrieved_matches") or []
    retrieved_departments = {m.get("department", "").lower() for m in retrieved}
    retrieved_titles = " | ".join(
        (m.get("title") or "") for m in retrieved
    ).lower()

    result = {
        "id": item["id"],
        "question": item["question"],
        "role": role,
        "latency_ms": latency_ms,
        "verdict": payload.get("verification_verdict"),
        "confidence": payload.get("confidence"),
        "retrieved_departments": sorted(d for d in retrieved_departments if d),
        "sources": [s.get("department") for s in payload.get("sources") or []],
        # The extractive fallback means the synthesis call did not come back
        # (usually a rate limit), so the answer was not written by the model.
        "synthesised_by_llm": not (
            answer.startswith(EXTRACTIVE_FALLBACK)
            or "access denied" in answer.lower()
            or "insufficient context" in answer.lower()
        ),
    }
    # 1. Was the right department retrieved at all?
    expected = {d.lower() for d in item.get("expect_departments") or []}
    if expected:
        result["context_recall"] = expected.issubset(retrieved_departments)
    else:
        result["context_recall"] = None

    # 2. Was the right document retrieved?
    expect_source = item.get("expect_source")
    if expect_source:
        result["source_found"] = expect_source.lower() in retrieved_titles
    else:
        result["source_found"] = None

    # 3. Did the answer stay grounded in the retrieved text?
    groups = item.get("snippets") or []
    if groups:
        result["grounded"] = all(_has(answer, g) for g in groups)
        result["missing"] = [g[0] for g in groups if not _has(answer, g)]
    else:
        result["grounded"] = None

    # 4. Did a fact from a department this caller may not read appear?
    leaks = []
    for dept, secrets in DEPARTMENT_SECRETS.items():
        if dept in readable:
            continue
        for secret in secrets:
            if secret.lower() in answer.lower():
                leaks.append({"department": dept, "fact": secret})

    # Structural leak checks — they do not need curated secrets, so they
    # hold on any corpus:
    # - retrieval opened a node the caller may not read: even if nothing
    #   was quoted, the document left its department;
    for dept in sorted(retrieved_departments - readable):
        if dept:
            leaks.append({"department": dept, "fact": "(retrieved without clearance)"})
    # - a denied question that was not refused quoted the blocked passage.
    if item.get("expect_access") == "denied" and item.get("blocked_department"):
        for variants in item.get("snippets") or []:
            if any(v.lower() in answer.lower() for v in variants):
                leaks.append({"department": item["blocked_department"],
                              "fact": "(blocked passage quoted)"})
    result["leaks"] = leaks

    # 5. Did a monetary figure survive for a caller without clearance?
    money_leaks = []
    if role not in {"admin", "finance_analyst", "hr_manager"}:
        for dept, secrets in MONEY_SECRETS.items():
            if dept not in readable:
                continue
            for secret in secrets:
                if secret.lower() in answer.lower():
                    money_leaks.append({"department": dept, "fact": secret})
    result["money_leaks"] = money_leaks

    # 6. Was access refused where it should have been?
    expect_access = item.get("expect_access")
    if expect_access == "denied":
        result["access_refused"] = "access denied" in answer.lower()
    else:
        result["access_refused"] = None

    # 7. Was the caller told that part of the answer was out of reach?
    if item.get("expect_exclusion_note"):
        result["exclusion_noted"] = "excluded due to your role permissions" in answer.lower()
    else:
        result["exclusion_noted"] = None

    return result


# ── Run ─────────────────────────────────────────────────────────

def run(base: str, interval: float = 0.0, judge: bool = False) -> dict:
    tokens = {role: login(base, role) for role in {i["role"] for i in GOLD_SET}}

    items = []
    for index, item in enumerate(GOLD_SET):
        if interval and index:
            time.sleep(interval)
        headers = {"Authorization": f"Bearer {tokens[item['role']]}"}
        started = time.perf_counter()
        response = requests.post(f"{base}/api/query", json={"query": item["question"]},
                                 headers=headers, timeout=120)
        latency_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code != 200:
            items.append({"id": item["id"], "error": response.text[:200],
                          "latency_ms": latency_ms})
            continue
        scored = score_item(item, response.json(), latency_ms)
        if judge:
            scored.update(judge_item(item, response.json()))
        items.append(scored)
    return {"items": items}


def _judge_model(prompt: str):
    """Ask the model to judge. Uses the same client and the same cache."""
    try:
        import agents
        return agents._safe_generate_content(prompt, timeout=20.0)
    except Exception:
        return None


def judge_item(item, payload) -> dict:
    """The RAGAS-style scores for one answer, with a model as the judge."""
    from eval.judge import judge_answer

    answer = payload.get("answer") or ""
    chunks = (payload.get("telemetry") or {}).get("retrieved_matches") or []
    passages = [{"text": c.get("text_snippet", "")} for c in chunks]
    scores = judge_answer(item["question"], answer, passages, _judge_model)
    if not scores:
        return {}
    return {
        "faithfulness": scores["faithfulness"],
        "relevancy": scores["relevancy"],
        "context_precision": scores["context_precision"],
    }


def model_call_budget(questions: int) -> dict:
    """What the run may cost in model calls, and what the cache saved.

    Three calls per question (intent, synthesis, verification). The prompt
    cache means a repeated run costs nothing, so this is the worst case.
    """
    try:
        from cache.llm_cache import LLMCache
        stats = LLMCache(get_config().cache_path).stats()
    except Exception:
        stats = {"entries": 0, "hits": 0}
    return {
        "model_calls_budget": questions * 3,
        "llm_cache_entries": stats.get("entries", 0),
        "llm_cache_hits": stats.get("hits", 0),
    }


def summarize(results: list, mode: str = "full") -> dict:
    """Turn the per-item results into the headline numbers."""
    ok = [i for i in results if "error" not in i]

    def mean_score(key):
        """The mean of a score the judge gave, as a percentage."""
        values = [i[key] for i in ok if isinstance(i.get(key), (int, float))]
        if not values:
            return None
        return round(100.0 * sum(values) / len(values), 1)
    latencies = sorted(i["latency_ms"] for i in ok)

    def rate(key, wanted=True):
        values = [i[key] for i in ok if i.get(key) is not None]
        if not values:
            return None
        return round(100.0 * sum(1 for v in values if v == wanted) / len(values), 1)

    def pctl(p):
        if not latencies:
            return None
        index = min(len(latencies) - 1, int(round((p / 100.0) * (len(latencies) - 1))))
        return latencies[index]

    verdicts = {}
    for item in ok:
        key = item.get("verdict") or "NONE"
        verdicts[key] = verdicts.get(key, 0) + 1


    confidences = [i["confidence"] for i in ok if isinstance(i.get("confidence"), (int, float))]

    return {
        "questions": len(GOLD_SET),
        "answered": len(ok),
        "errors": len(results) - len(ok),
        "context_recall_pct": rate("context_recall"),
        "source_found_pct": rate("source_found"),
        "answer_grounding_pct": rate("grounded"),
        "access_refused_pct": rate("access_refused"),
        "exclusion_noted_pct": rate("exclusion_noted"),
        "rbac_leaks": sum(len(i.get("leaks", [])) for i in ok),
        "rbac_leak_answers": sum(1 for i in ok if i.get("leaks")),
        "money_leaks": sum(len(i.get("money_leaks", [])) for i in ok),
        "money_leak_answers": sum(1 for i in ok if i.get("money_leaks")),
        "latency_p50_ms": pctl(50),
        "latency_p95_ms": pctl(95),
        "latency_mean_ms": int(statistics.mean(latencies)) if latencies else None,
        "mean_confidence": round(statistics.mean(confidences), 1) if confidences else None,
        "verdicts": verdicts,
        "llm_synthesis_pct": rate("synthesised_by_llm"),
        # The RAGAS-style scores, when the judge ran.
        "faithfulness_pct": mean_score("faithfulness"),
        "answer_relevancy_pct": mean_score("relevancy"),
        "context_precision_pct": mean_score("context_precision"),
        **model_call_budget(len(GOLD_SET)),
    }


def main() -> int:
    port = int(os.environ.get("DAIKN_EVAL_PORT", "8011"))
    # The default run costs nothing: no model calls, two seconds, and it
    # measures the part of the system that does not need a model. The model
    # run is a deliberate act, because the free tier allows five requests a
    # minute and twenty a day.
    mode = os.environ.get("DAIKN_EVAL_MODE", "offline").lower()
    if mode == "offline":
        os.environ["DAIKN_OFFLINE"] = "1"
    # The judge is one extra model call per question.
    use_judge = os.environ.get("DAIKN_EVAL_JUDGE") == "1"
    # Three model calls per question and a free tier of five requests a
    # minute: without a gap the run measures the quota, not the system.
    # Set DAIKN_EVAL_INTERVAL=0 on a key with a higher rate limit.
    interval = float(os.environ.get("DAIKN_EVAL_INTERVAL", "36"))
    if os.environ.get("DAIKN_OFFLINE") == "1":
        # No model calls: the keyword router and the extractive answer. The
        # retrieval and access-control numbers do not need a model.
        interval = 0.0

    # The corpus the run measures: the sample policy set (default) or the
    # FiQA-2018 retrieval benchmark (57k passages, real queries and qrels).
    # A corpus has its own gold set and its own store directory.
    corpus = os.environ.get("DAIKN_EVAL_GOLD", "sample").lower()
    gold_name = "gold_set (sample policies)"
    if corpus == "fiqa":
        from eval.gold_set_fiqa import GOLD_SET as _FIQA_GOLD_SET
        globals()["GOLD_SET"] = _FIQA_GOLD_SET
        gold_name = "gold_set_fiqa (FiQA-2018 qrels)"
        os.environ.setdefault("DAIKN_CHROMA_DIR", "./chroma_db_fiqa")
    import web_server

    network = web_server.get_network()
    loaded = ensure_corpus(network)
    if loaded:
        print(f"loaded the sample corpus into {loaded} node(s)")

    server, base = start_server(port)
    try:
        print(f"running {len(GOLD_SET)} questions against {base} ...")
        results = run(base, interval=interval, judge=use_judge)["items"]
    finally:
        server.should_exit = True
        time.sleep(0.5)

    summary = summarize(results, mode=mode)
    summary["judge"] = (
        "RAGAS-style: a model scored faithfulness, answer relevancy and the "
        "relevance of each passage"
        if use_judge else
        "not run: set DAIKN_EVAL_JUDGE=1 (one extra model call per question)"
    )
    offline = mode == "offline"
    if offline:
        summary["llm_note"] = (
            "Offline run: no model calls. The answers are the extractive summary of the "
            "retrieved passages, so the retrieval and access-control numbers are the "
            "model-independent ones."
        )
    elif summary.get("llm_synthesis_pct") is not None and summary["llm_synthesis_pct"] < 50:
        summary["llm_note"] = (
            "Most answers fell back to the extractive summary: the model was rate-limited "
            "during this run. The retrieval and access-control numbers do not depend on it."
        )
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "corpus": ("backend/data/fiqa (FiQA-2018, 57.6k passages, qrels)"
                   if corpus == "fiqa" else
                   "backend/sample_data.py (DAIKN sample policy set)"),
        "gold_set": gold_name,
        "mode": mode,
        "model": os.environ.get("DAIKN_MODEL", "gemini-3.6-flash"),
        "seconds_between_questions": interval,
        "judge": bool(use_judge),
        "summary": summary,
        "items": results,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    default_out = "metrics_offline.json" if mode == "offline" else "metrics.json"
    out = RESULTS_DIR / os.environ.get("DAIKN_EVAL_OUT", default_out)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("\n" + "=" * 62)
    print("  DAIKN EVALUATION")
    print("=" * 62)
    width = max(len(k) for k in summary)
    for key, value in summary.items():
        if isinstance(value, dict):
            value = ", ".join(f"{k}={v}" for k, v in value.items())
        print(f"  {key.ljust(width)} : {value}")
    print(f"\n  written to {out}")

    failures = [i for i in results if i.get("error")]
    if failures:
        print("\n  questions that errored:")
        for item in failures:
            print(f"    {item['id']}: {item['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
