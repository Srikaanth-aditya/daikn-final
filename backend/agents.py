"""
DAIKN — Distributed AI Knowledge Network
LangGraph-powered Multi-Department 5-Agent Pipeline Orchestration.
Features LLM-powered Semantic Intent Routing and Claim-Level Verification.
"""

import sys
import os
import json
import time
from typing import TypedDict, List, Dict, Any, Optional
from google.genai import Client as GenAIClient
from colorama import Fore, Style, init
from dotenv import load_dotenv
from langgraph.graph import StateGraph, START, END

from nodes import (DistributedNetwork, DEPARTMENTS,
                   NodeRegistry, get_registry, RemoteNodeClient, HealthStatus,
                   get_config, get_node_config)

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

load_dotenv()
init(autoreset=True)

# Configure Gemini. The HTTP timeout belongs on the client: a per-call
# timeout is not a parameter of generate_content, and passing one that the
# SDK does not know makes every call fail.
from google.genai import types

_client = GenAIClient(
    api_key=os.getenv("GEMINI_API_KEY"),
    http_options=types.HttpOptions(
        timeout=20000,                        # milliseconds
        retry_options=types.HttpRetryOptions(attempts=1),
    ),
)
GEMINI_MODEL = os.getenv("DAIKN_MODEL", "gemini-3.6-flash")

_LLM_CACHE = None


def _llm_cache():
    """The prompt-keyed model cache, opened on first use."""
    global _LLM_CACHE
    if _LLM_CACHE is None:
        try:
            from cache.llm_cache import LLMCache
            _LLM_CACHE = LLMCache(get_config().cache_path)
        except Exception:
            _LLM_CACHE = False
    return _LLM_CACHE or None

import concurrent.futures
from concurrent.futures import ThreadPoolExecutor
_EXECUTOR = concurrent.futures.ThreadPoolExecutor(max_workers=16)

# Keyword fallback map
DEPT_KEYWORDS = {
    "hr":         ["leave", "salary", "employee", "recruitment", "hr", "payroll",
                   "appraisal", "attendance", "holiday", "maternity", "paternity",
                   "onboarding", "termination", "resignation", "benefits", "probation",
                   "remote work", "hybrid work", "wfh", "stipend", "broadband", "handbook"],
    "finance":    ["budget", "invoice", "expense", "revenue", "cost", "finance",
                   "reimbursement", "tax", "audit", "capex", "opex",
                   "quarterly", "financial", "payment", "crore",
                   "per diem", "travel", "allowance", "lodging", "navan",
                   "invest", "stock", "brokerage", "mutual fund", "retirement",
                   "401k", "roth", "dividend", "bond", "market", "savings",
                   "loan", "mortgage", "interest", "credit card", "debit",
                   "equity", "inflation", "portfolio", "trading"],
    "legal":      ["contract", "legal", "compliance", "regulation", "agreement",
                   "nda", "intellectual", "property", "law", "dispute", "liability",
                   "gdpr", "privacy", "terms", "clause", "litigation", "confidential",
                   "confidentiality", "injunctive", "perpetuity", "insurance",
                   "claim", "premium", "deductible", "fraud", "lawsuit"],
    "technical":  ["server", "api", "database", "software", "hardware", "network",
                   "technical", "cloud", "deployment", "architecture", "security",
                   "it", "system", "infrastructure", "devops", "bug", "code", "vpn",
                   "mfa", "password", "encryption", "zero-trust", "eks", "teleport", "ssh",
                   "laptop", "laptops", "intrusion", "workstation", "device",
                   "offboarding", "deprovisioning", "deprovision", "terminated",
                   "account deactivation", "access revoked", "departing", "deactivate",
                   "disabled within"],
    "operations": ["operations", "logistics", "supply", "vendor", "facility",
                   "maintenance", "process", "workflow", "sla", "kpi", "performance",
                   "escalation", "incident", "capacity", "inventory", "disaster",
                   "rto", "rpo", "outage", "failover", "commander", "sop",
                   "procurement", "quotation", "onboarding", "sla breach"],
    "marketing": ["marketing", "campaign", "brand", "seo", "lead",
                  "advertising", "promotion", "social", "content", "event", "sponsorship"],
}


def _banner(label: str, color=Fore.CYAN):
    print(f"\n{color}{'─' * 60}")
    print(f"  {label}")
    print(f"{'─' * 60}{Style.RESET_ALL}")


def _step(agent_num: int, name: str, detail: str, color=Fore.BLUE):
    print(f"{color}[Agent {agent_num}] {Style.BRIGHT}{name}{Style.RESET_ALL}{color} → {detail}{Style.RESET_ALL}")
    # The pause is for reading the CLI trace. Under the API it would add
    # 1.5 seconds of sleeping to every request.
    delay = float(os.getenv("DAIKN_STEP_DELAY", "0"))
    if delay:
        time.sleep(delay)


# ── State Definition ──────────────────────────────────────────

class DAIKNState(TypedDict, total=False):
    query: str
    role: str
    network: Any                         # DistributedNetwork instance
    permitted_departments: List[str]    # departments this caller may read
    intent: str
    target_departments: List[str]        # All identified relevant departments
    accessible_departments: List[str]    # Permitted for user's role
    restricted_departments: List[str]    # Relevant but blocked by RBAC
    offline_departments: List[str]       # Remote nodes offline at retrieval time
    node_health_snapshot: Dict[str, str] # dept -> online/offline
    sub_queries: Dict[str, str]          # Department-specific sub-queries
    access_granted: bool
    retrieval_query: str                 # Broadened / reformulated query
    retrieved_chunks: List[Dict[str, Any]]
    filtered_chunks: List[Dict[str, Any]]
    answer: str
    summary: str                        # the structured answer's lead
    key_points: List[str]               # facts attributed to departments
    confidence: float
    verification_verdict: str            # "VERIFIED", "FLAGGED", "FAILED"
    unsupported_claims: List[str]
    verification_reasoning: str
    retry_count: int
    max_retries: int
    status: str                          # "in_progress", "success", "access_denied", "no_data"


# ── LLM Helpers with Strict Timeout & Fallback ────────────────

def _safe_generate_content(prompt: str, timeout: float = 4.0) -> Optional[str]:
    if os.getenv("DAIKN_OFFLINE") == "1":
        return None
    """Execute Gemini generate_content with a strict timeout to avoid network hangs.

    The answer is cached by the prompt, so a repeated question is not paid
    for twice and the benchmark can be re-run without spending quota.
    """
    cache = _llm_cache()
    cache_key = f"{GEMINI_MODEL}\n{prompt}"
    if cache is not None:
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

    def _call():
        try:
            res = _client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt
            )
            return res.text.strip() if res and res.text else None
        except Exception as exc:
            # Rate limits and refusals are the common case on a free tier;
            # the caller falls back, but the operator should see why.
            print(f"         {Fore.YELLOW}⚠ Gemini call failed ({type(exc).__name__}).{Style.RESET_ALL}")
            return None

    future = _EXECUTOR.submit(_call)
    try:
        answer = future.result(timeout=timeout)
    except Exception:
        return None
    if answer and cache is not None:
        try:
            cache.set(cache_key, answer)
        except Exception:
            pass
    return answer



def _llm_classify_intent(query: str) -> Optional[Dict[str, Any]]:
    """Uses Gemini to semantically understand intent and route to target nodes."""
    prompt = f"""You are the Query Understanding & Router for DAIKN enterprise knowledge network.
Analyze the user query and identify which departmental knowledge nodes contain relevant information.
Department domains:
- hr: Employee leave policies, attendance, onboarding, recruitment, appraisals, probation, salaries, benefits, remote work.
- finance: Budgets, financial reports, expense reimbursements, travel and hotel allowances, invoices, vendor payments, costs, per diem.
- legal: NDAs, contracts, terms, regulatory compliance, data privacy, liability, IP rights, confidentiality.
- technical: IT security, password policies, MFA, VPN, cloud architecture, APIs, databases, servers, software access, zero-trust, device and laptop management, access reviews, and offboarding - deactivating the accounts of a departing employee.
- operations: Vendor SLAs, vendor management and onboarding, procurement thresholds, logistics, facilities, operational KPIs, maintenance, incident response SLAs, disaster recovery.
- marketing: Campaigns, brand, SEO, leads, advertising, events, social content.

Respond ONLY with valid JSON in this exact structure:
{{
  "departments": ["department_name_1", "department_name_2"],
  "intent": "Concise 1-sentence summary of query intent",
  "sub_queries": {{
    "department_name_1": "specific search string for this department"
  }}
}}

Query: {query}"""

    raw = _safe_generate_content(prompt, timeout=6.0)
    if not raw:
        return None

    try:
        if raw.startswith("```json"):
            raw = raw[7:]
        if raw.startswith("```"):
            raw = raw[3:]
        if raw.endswith("```"):
            raw = raw[:-3]
        data = json.loads(raw.strip())
        valid_depts = [d.lower() for d in data.get("departments", []) if d.lower() in DEPARTMENTS]
        if valid_depts:
            return {
                "departments": valid_depts,
                "intent": data.get("intent", "Enterprise Knowledge Request"),
                "sub_queries": data.get("sub_queries", {})
            }
    except Exception:
        pass
    return None


def _llm_verify_claims(answer: str, chunks: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Uses Gemini as a factual verification judge to detect hallucinations or unsupported claims."""
    context = "\n\n".join([f"[{c['meta'].get('title','?')}]\n{c['text']}" for c in chunks])
    prompt = f"""You are the DAIKN Verification & Hallucination Guard Agent.
Evaluate whether the synthesized ANSWER is strictly supported by the CONTEXT.

CONTEXT:
{context}

ANSWER:
{answer}

Respond ONLY with valid JSON in this exact structure:
{{
  "verdict": "VERIFIED",
  "confidence": 88.0,
  "unsupported_claims": [],
  "reasoning": "Brief explanation of factual consistency"
}}
Guidelines:
- "verdict": "VERIFIED" (confidence 75-97%) if all statements are faithfully grounded.
- "verdict": "FLAGGED" (confidence 40-70%) if statements are partially extrapolated or ambiguous.
- "verdict": "FAILED" (confidence <40%) if any clear hallucinations or false facts exist.
- "unsupported_claims": list of any specific claims in the answer that lack evidence in the context."""

    raw = _safe_generate_content(prompt, timeout=6.0)
    if not raw:
        return None

    try:
        if raw.startswith("```json"):
            raw = raw[7:]
        if raw.startswith("```"):
            raw = raw[3:]
        if raw.endswith("```"):
            raw = raw[:-3]
        data = json.loads(raw.strip())
        return {
            "verdict": data.get("verdict", "VERIFIED"),
            "confidence": min(float(data.get("confidence", 75.0)), 97.0),
            "unsupported_claims": data.get("unsupported_claims", []),
            "reasoning": data.get("reasoning", "Factually supported by retrieved documents.")
        }
    except Exception:
        pass
    return None



# ── LangGraph Nodes ───────────────────────────────────────────

def query_understanding_node(state: DAIKNState) -> Dict[str, Any]:
    """Agent 1: Semantic Intent Routing & Granular RBAC Check."""
    query = state["query"]
    role = state["role"]
    _step(1, "Query Understanding", "Analyzing semantic intent & routing departmental nodes (LLM)...")

    # 1. Semantic classification via LLM
    llm_res = _llm_classify_intent(query)
    if llm_res and llm_res["departments"]:
        matched = llm_res["departments"]
        intent_label = llm_res["intent"]
        sub_queries = llm_res["sub_queries"]
    else:
        # Fallback to keyword matching
        query_lower = query.lower()
        scores = {dept: 0 for dept in DEPT_KEYWORDS}
        for dept, kws in DEPT_KEYWORDS.items():
            for kw in kws:
                if kw in query_lower:
                    scores[dept] += 1
        matched = [dept for dept, score in scores.items() if score > 0]
        if not matched:
            # Unknown vocabulary: the keyword router cannot guess one
            # department, so scatter-gather over every node the caller may
            # read instead of hard-coding one (the LLM router does the
            # same thing when it is unsure).
            matched = [d for d in (state.get("permitted_departments") or []) if scores.get(d) is not None] or ["hr"]
        dept_names = ", ".join([d.upper() for d in matched])
        intent_label = f"Domain Query ({dept_names})"
        sub_queries = {d: query for d in matched}

    # 2. RBAC partitioning — the permitted list comes from the caller's
    #    clearance, which the API reads from the security store.
    permitted = state.get("permitted_departments") or []
    accessible = [d for d in matched if d in permitted]
    restricted = [d for d in matched if d not in accessible]

    access_granted = len(accessible) > 0

    dept_names = ", ".join([d.upper() for d in matched])
    print(f"         {Fore.WHITE}Intent: {intent_label}{Style.RESET_ALL}")
    print(f"         {Fore.WHITE}Target Nodes: {dept_names}{Style.RESET_ALL}")
    if accessible:
        print(f"         {Fore.GREEN}✔ Authorized Nodes: {', '.join([d.upper() for d in accessible])}{Style.RESET_ALL}")
    if restricted:
        print(f"         {Fore.RED}⛔ Restricted Nodes: {', '.join([d.upper() for d in restricted])} (Access blocked by RBAC){Style.RESET_ALL}")

    return {
        "intent": intent_label,
        "target_departments": matched,
        "accessible_departments": accessible,
        "restricted_departments": restricted,
        "sub_queries": sub_queries,
        "access_granted": access_granted,
        "retrieval_query": state.get("retrieval_query") or query,
    }


def access_denied_node(state: DAIKNState) -> Dict[str, Any]:
    """Handles unauthorized access attempts cleanly."""
    role = state.get("role", "unknown")
    targets = [d.upper() for d in state.get("target_departments", [])]
    denial_msg = f"⛔ Access Denied: Role '{role}' does not have permission to query the requested node(s): {', '.join(targets)}."
    print(f"         {Fore.RED}{denial_msg}{Style.RESET_ALL}")
    return {
        "answer": denial_msg,
        "summary": f"Access denied: role '{role}' may not query {'/'.join(targets)}.",
        "confidence": 0.0,
        "verification_verdict": "FAILED",
        "status": "access_denied",
        "filtered_chunks": [],
        "retrieved_chunks": []
    }


RRF_K = 60           # reciprocal rank fusion constant
TARGET_CHUNKS = 6    # how many passages the synthesis stage is given


def _search_department(network: DistributedNetwork, dept: str, query: str, top_k: int):
    """Search one department node. Returns (dept, hits, state, message)."""
    try:
        if hasattr(network, "is_mounted") and not network.is_mounted(dept):
            return dept, [], "skipped", "unmounted"
    except Exception:
        pass
    try:
        node = network.get_node(dept)
    except Exception as exc:
        return dept, [], "offline", str(exc)[:80]

    try:
        if node.doc_count() == 0:
            return dept, [], "empty", "no documents"
    except Exception as exc:
        return dept, [], "offline", str(exc)[:80]

    try:
        results = node.hybrid_search(query, top_k=top_k)
    except Exception as exc:
        return dept, [], "offline", str(exc)[:100]

    for r in results:
        r["source_node"] = dept
        r["node_status"] = "online"
        r["from_cache"] = False
    return dept, results, "online", ""


def retrieval_node(state: DAIKNState) -> Dict[str, Any]:
    """Agent 2: Scatter-Gather Hybrid Retrieval across accessible nodes with failover support.

    The nodes are queried in parallel and the results are merged with
    reciprocal rank fusion, so a node with ten times the documents cannot
    crowd out a smaller one by score.
    """
    accessible = state.get("accessible_departments", [])
    network: DistributedNetwork = state["network"]

    # Live health per dept (get_node_status does a live heartbeat for remotes,
    # so killing chroma shows offline immediately instead of stale snapshot).
    node_statuses = {}
    for _d in accessible:
        try:
            _hs = network.get_node_status(_d)
        except Exception:
            _hs = None
        if _hs is not None:
            node_statuses[_d] = _hs
    try:
        offline_nodes = [d for d in accessible if node_statuses.get(d) and node_statuses[d].status == "offline"]
    except Exception:
        offline_nodes = []

    sub_queries = state.get("sub_queries", {})
    fallback_query = state.get("retrieval_query", state["query"])
    retry_count = state.get("retry_count", 0)

    nodes_str = ", ".join([d.upper() for d in accessible])
    step_info = f"Scatter-gather querying across [{nodes_str}]..."
    if retry_count > 0:
        step_info += f" [Retry #{retry_count}]"
    _step(2, "Retrieval Agent", step_info)

    all_chunks = []
    top_k_per_node = 6 if len(accessible) > 1 else (6 if retry_count == 0 else 8)

    # ── Phase 1: Query live (online) nodes, in parallel ───────────
    queries = {d: sub_queries.get(d, fallback_query) for d in accessible}
    live_results: List[Dict[str, Any]] = []
    if accessible:
        with ThreadPoolExecutor(max_workers=min(8, len(accessible))) as pool:
            futures = [
                pool.submit(_search_department, network, dept, queries[dept], top_k_per_node)
                for dept in accessible
            ]
            for future in futures:
                dept, results, node_state, message = future.result()
                if node_state == "online":
                    live_results.extend(results)
                elif node_state == "skipped":
                    print(f"         {Fore.YELLOW}⏭ Node {dept.upper()} is unmounted, skipping.{Style.RESET_ALL}")
                elif node_state == "empty":
                    print(f"         {Fore.YELLOW}⚠ No documents in {dept.upper()} node (online).{Style.RESET_ALL}")
                else:
                    print(f"         {Fore.RED}✖ Node {dept.upper()} is offline ({message}).{Style.RESET_ALL}")
                    if dept not in offline_nodes:
                        offline_nodes.append(dept)

    for r in live_results:
        bar = "█" * int(r["score"] * 20)
        print(f"         {Fore.CYAN}[{r['source_node'].upper():<7}]{Fore.GREEN}{bar:<16}{Style.RESET_ALL} "
              f"{r['score']:.3f} [{r['method']}] {r['meta'].get('title', '?')[:35]}")
    all_chunks.extend(live_results)

    # ── Phase 2: Cache fallback for offline nodes ─────────────────
    offline_nodes = sorted(set(offline_nodes))
    if offline_nodes:
        print(f"         {Fore.MAGENTA}🔍 Checking cache for {len(offline_nodes)} offline node(s)...{Style.RESET_ALL}")
        try:
            from cache.query_cache import QueryCache
            _cfg = get_config()
            _cache = QueryCache(_cfg.cache_path, ttl_hours=_cfg.cache_ttl_hours, max_entries=_cfg.cache_max_entries)
        except Exception as e:
            print(f"         {Fore.RED}✖ Cache unavailable: {e}{Style.RESET_ALL}")
            _cache = None
        if _cache is not None:
            for dept in offline_nodes:
                try:
                    _hit = _cache.get(sub_queries.get(dept, fallback_query))
                except Exception:
                    _hit = None
                if _hit:
                    import json as _json
                    try:
                        _all = _json.loads(_hit.results_json)
                    except Exception:
                        _all = []
                    _dept_hits = [r for r in _all if r.get("source_node") == dept][:3]
                    if _dept_hits:
                        for r in _dept_hits:
                            r["node_status"] = "offline"
                            r["from_cache"] = True
                            if r.get("method") not in ("cache_exact", "cache_similar"):
                                r["method"] = "cache_exact"
                        print(f"         {Fore.GREEN}✔ Node {dept.upper()} is offline — serving {_dept_hits.__len__()} cached result(s) (from cache).{Style.RESET_ALL}")
                        all_chunks.extend(_dept_hits)
                        continue
                print(f"         {Fore.YELLOW}⚠ Node {dept.upper()} is offline — no cached results yet. Query it once while online to prime cache.{Style.RESET_ALL}")

    # ── Phase 3: Update node statuses in state for downstream agents ────
    _snap = {}
    for _d in accessible:
        _snap[_d] = "offline" if _d in offline_nodes else "online"
    state["node_health_snapshot"] = _snap
    state["offline_departments"] = sorted(set(offline_nodes))

    return {"retrieved_chunks": all_chunks, "offline_departments": sorted(set(offline_nodes)), "node_health_snapshot": _snap}


def context_filter_node(state: DAIKNState) -> Dict[str, Any]:
    """Agent 3: Context Filtering, Cross-Node Re-ranking & Deduplication.

    The hits of every node are fused with reciprocal rank fusion and a
    per-node quota, so the department with the largest collection cannot
    take every slot in the context.
    """
    _step(3, "Context Filtering", "Filtering and cross-ranking multi-node context...")
    chunks = state.get("retrieved_chunks", [])
    if not chunks:
        return {"filtered_chunks": []}

    threshold = 0.08 if state.get("retry_count", 0) > 0 else 0.10

    # Deduplicate by text prefix, keeping the first (best ranked) copy.
    seen_prefixes = set()
    candidates = []
    removed = 0
    for chunk in chunks:
        if chunk["score"] < threshold:
            removed += 1
            continue
        prefix = chunk["text"][:80]
        if prefix in seen_prefixes:
            removed += 1
            continue
        seen_prefixes.add(prefix)
        candidates.append(chunk)

    # Rank each node's own hits, then fuse the rankings. A chunk scores
    # 1/(K + rank) in every node list it appears in, so ranks compare
    # across nodes while raw BM25 and cosine scores do not.
    by_node: Dict[str, List[Dict[str, Any]]] = {}
    for chunk in candidates:
        by_node.setdefault(chunk.get("source_node", "?"), []).append(chunk)
    for hits in by_node.values():
        hits.sort(key=lambda c: c["score"], reverse=True)

    fused: Dict[int, float] = {}
    for hits in by_node.values():
        for rank, chunk in enumerate(hits, start=1):
            key = id(chunk)
            fused[key] = fused.get(key, 0.0) + 1.0 / (RRF_K + rank)

    live = [c for c in candidates if c.get("node_status", "unknown") != "offline"]
    offline = [c for c in candidates if c.get("node_status", "unknown") == "offline"]
    live.sort(key=lambda c: fused.get(id(c), 0.0), reverse=True)
    offline.sort(key=lambda c: fused.get(id(c), 0.0), reverse=True)
    combined = live + offline

    # Quota: every department that answered gets room in the context.
    quota = max(1, TARGET_CHUNKS // max(1, len(by_node)))
    final_filtered: List[Dict[str, Any]] = []
    taken: Dict[str, int] = {}
    chosen = set()
    for chunk in combined:
        if len(final_filtered) >= TARGET_CHUNKS:
            break
        dept = chunk.get("source_node", "?")
        if taken.get(dept, 0) >= quota:
            continue
        taken[dept] = taken.get(dept, 0) + 1
        final_filtered.append(chunk)
        chosen.add(id(chunk))
    if len(final_filtered) < TARGET_CHUNKS:
        for chunk in combined:
            if len(final_filtered) >= TARGET_CHUNKS:
                break
            if id(chunk) in chosen:
                continue
            final_filtered.append(chunk)
            chosen.add(id(chunk))

    for chunk in final_filtered:
        chunk["fusion_score"] = round(fused.get(id(chunk), 0.0), 5)

    print(f"         {Fore.WHITE}{len(final_filtered)} passages selected across {len(by_node)} node(s) "
          f"({removed} filtered/pruned, quota {quota}/node){Style.RESET_ALL}")
    return {"filtered_chunks": final_filtered}


def _strip_json_fences(raw):
    """Strip the markdown fences a model sometimes adds around JSON."""
    if raw.startswith("```json"):
        raw = raw[7:]
    if raw.startswith("```"):
        raw = raw[3:]
    if raw.endswith("```"):
        raw = raw[:-3]
    return raw.strip()


# ── Agent 4, structured ─────────────────────────────────────────

GENERATION_JSON_PROMPT = """You are DAIKN, a trusted enterprise distributed knowledge assistant.
Answer ONLY from the departmental context provided. Do not invent facts.

Reply with STRICT JSON and nothing else:
{{
  "summary": "1-3 plain sentences that answer the question directly",
  "key_points": ["one fact per item, attributed with [DEPARTMENT]"],
  "answer": "the full detailed answer in markdown: bold section headers, facts attributed to [DEPARTMENT - source], and a short 'Limitations' note if the context is incomplete"
}}

Rules:
- Every fact must come from the CONTEXT. Attribute each fact to its source department.
- If different departments answer different aspects of the question, give each its own section.
- If the context does not contain the answer, say what is missing in both "summary" and "answer".
- No preamble, no markdown fences, nothing outside the JSON object.

CONTEXT:
{context}

QUESTION: {query}
JSON:"""


def _structured_synthesis(query: str, context: str):
    """One model call that returns the answer in three parts: a summary,
    key points with department attributions, and the detailed markdown.

    The prompt cache keys on the prompt, so a repeated question costs
    nothing. Returns None when the model is unavailable or replies with
    something that is not the expected object — the caller then writes
    the extractive fallback.
    """
    raw = _safe_generate_content(
        GENERATION_JSON_PROMPT.format(context=context, query=query), timeout=12.0
    )
    if not raw:
        return None
    try:
        data = json.loads(_strip_json_fences(raw))
        summary = str(data.get("summary") or "").strip()
        answer = str(data.get("answer") or "").strip()
        if not summary or not answer:
            return None
        points = data.get("key_points")
        key_points = [str(p).strip() for p in points if str(p).strip()] if isinstance(points, list) else []
        return {"summary": summary, "key_points": key_points, "answer": answer}
    except Exception:
        # A reply that is not the expected object is worse than no reply:
        # the fallback below is deterministic and grounded.
        return None


def _extractive_synthesis(query, chunks) -> dict:
    """The grounded answer built directly from the retrieved context.

    Used when the model is unavailable (offline mode, rate limits) — the
    same answer shape as the structured one, so the UI does not change
    with the model in and out of the loop.
    """
    def lead(text, words=45):
        plain = " ".join(str(text).split())
        parts = plain.split(". ")
        return (" ".join(parts[:2]) if len(plain.split()) > words else plain).strip()

    lines, points = [], []
    for c in chunks:
        dept = str(c.get('source_node', c['meta'].get('department', '?'))).upper()
        title = c['meta'].get('title', 'Document')
        text = c["text"]
        lines.append(f"**[{dept} — {title}]**\n\n{text}")
        points.append(f"[{dept}] {lead(text)}")
    summary = lead(chunks[0]["text"]) if chunks else ""
    return {
        "summary": summary or "Summary of retrieved departmental records.",
        "key_points": points[:5],
        "answer": "Summary of retrieved departmental records:\n\n" + "\n\n".join(lines),
    }


def no_context_node(state: DAIKNState) -> Dict[str, Any]:
    """Fallback when no relevant chunks survive filtering."""
    accessible = [d.upper() for d in state.get("accessible_departments", [])]
    nodes_str = ", ".join(accessible) if accessible else "authorized"
    msg = f"Insufficient context retrieved. No matching documents found in the {nodes_str} knowledge node(s)."
    _off = state.get("offline_departments", []) or []
    if _off:
        msg += f" Note: Node(s) [{', '.join([d.upper() for d in _off])}] is offline — no cached results yet. Query it once while online to prime cache, then offline queries will serve from cache (from cache)."
    print(f"         {Fore.YELLOW}⚠ {msg}{Style.RESET_ALL}")
    return {
        "answer": msg,
        "summary": f"Insufficient context: nothing matched in the {nodes_str} knowledge node(s).",
        "confidence": 0.0,
        "verification_verdict": "FAILED",
        "status": "no_data"
    }


def generation_node(state: DAIKNState) -> Dict[str, Any]:
    """Agent 4: Gemini Multi-Department Knowledge Synthesis, in three parts.

    The model is asked ONCE, for a structured object: a summary, key
    points, and the detailed markdown answer. The summary is what the UI
    shows collapsed; the detailed answer is what it shows expanded. When
    the model is unavailable the same structure is built from the
    retrieved text, so the UI never depends on whether the model ran.
    """
    _step(4, "Generation Agent (LLM)", "Synthesizing cross-node context with Gemini...")
    chunks = state.get("filtered_chunks", [])
    query = state["query"]
    restricted = state.get("restricted_departments", [])

    if not chunks:
        return {
            "answer": "Insufficient context retrieved. Please ensure documents are ingested.",
            "summary": "No matching documents in the knowledge nodes you may read.",
            "key_points": [],
        }

    context = "\n\n".join([
        f"[Department: {c.get('source_node', c['meta'].get('department', '?')).upper()} | Source: {c['meta'].get('title','?')}]\n{c['text']}"
        for c in chunks
    ])

    structured = _structured_synthesis(query, context)
    if not structured:
        structured = _extractive_synthesis(query, chunks)
    answer, summary, key_points = structured["answer"], structured["summary"], structured["key_points"]

    if restricted:
        restricted_note = f"\n\n*Note: Information from restricted node(s) [{', '.join([d.upper() for d in restricted])}] was excluded due to your role permissions.*"
        answer += restricted_note

    # Offline + cache notice so UI/CLI explicitly states fallback
    try:
        _off = state.get("offline_departments", []) or []
        _cached = [c for c in (chunks or []) if c.get("from_cache")]
        if _off:
            if _cached:
                answer += f"\n\n*Note: Node(s) [{', '.join([d.upper() for d in _off])}] is offline — response served from cache (from cache). Live results unavailable.*"
            else:
                answer += f"\n\n*Note: Node(s) [{', '.join([d.upper() for d in _off])}] is offline and no cached results were available. Showing live nodes only.*"
        elif _cached:
            answer += "\n\n*Note: Part of this response was served from cache (from cache).*"
    except Exception:
        pass

    return {"answer": answer, "summary": summary, "key_points": key_points}


def verification_node(state: DAIKNState) -> Dict[str, Any]:
    """Agent 5: LLM Factual Verification & Claim-Level Hallucination Guard."""
    _step(5, "Verification & Refinement", "Fact-checking claims against evidence with Gemini Evaluator...")
    chunks = state.get("filtered_chunks", [])
    answer = state.get("answer", "")

    if not chunks or not answer or "Insufficient context" in answer or "Access Denied" in answer:
        return {
            "confidence": 0.0,
            "verification_verdict": "FAILED",
            "unsupported_claims": [],
            "verification_reasoning": "No answer or context available to verify.",
            "status": "completed"
        }

    # 1. LLM Claim Verification
    eval_result = _llm_verify_claims(answer, chunks)

    if eval_result:
        verdict = eval_result["verdict"]
        confidence = eval_result["confidence"]
        unsupported = eval_result["unsupported_claims"]
        reasoning = eval_result["reasoning"]
    else:
        # Fallback heuristic
        top_score = max(c["score"] for c in chunks) if chunks else 0.5
        avg_score = (sum(c["score"] for c in chunks) / len(chunks)) if chunks else 0.5
        context_words = set(" ".join(c["text"] for c in chunks).lower().split())
        answer_words = set(answer.lower().split())
        overlap_ratio = len(answer_words & context_words) / max(len(answer_words), 1)

        if overlap_ratio >= 0.65:
            # Answer is firmly grounded in retrieved documents
            confidence = round(72.0 + (overlap_ratio - 0.65) * 65.0, 1)
            confidence = min(confidence, 96.0)
            verdict = "VERIFIED"
        else:
            confidence = round((top_score * 0.4 + avg_score * 0.2 + overlap_ratio * 0.4) * 100, 1)
            confidence = min(max(confidence, 25.0), 97.0)
            verdict = "VERIFIED" if confidence >= 55.0 else "FLAGGED"

        unsupported = []
        reasoning = f"Evaluated via lexical overlap ({round(overlap_ratio*100, 1)}%) and retrieval relevance heuristic."


    bar_len = int(confidence / 5)
    color = Fore.GREEN if verdict == "VERIFIED" else Fore.YELLOW if verdict == "FLAGGED" else Fore.RED
    icon = "✔" if verdict == "VERIFIED" else "⚠" if verdict == "FLAGGED" else "✖"

    print(f"         {color}Verdict: [{verdict} {icon}]  Confidence: {confidence}%  "
          f"{'█' * bar_len}{'░' * (20 - bar_len)}{Style.RESET_ALL}")
    if reasoning:
        print(f"         {Fore.WHITE}Audit: {reasoning}{Style.RESET_ALL}")
    if unsupported:
        print(f"         {Fore.YELLOW}⚠ Flagged Claims: {', '.join(unsupported)}{Style.RESET_ALL}")

    return {
        "confidence": confidence,
        "verification_verdict": verdict,
        "unsupported_claims": unsupported,
        "verification_reasoning": reasoning,
        "status": "completed"
    }


def query_reformulation_node(state: DAIKNState) -> Dict[str, Any]:
    """Self-Correction Node: Broadens search query when confidence is marginal."""
    current_retry = state.get("retry_count", 0) + 1
    orig_query = state["query"]
    print(f"\n         {Fore.YELLOW}🔄 Low confidence / flagged claims detected. Initiating self-correction retry #{current_retry}...{Style.RESET_ALL}")

    words = [w for w in orig_query.split() if len(w) > 3]
    broadened_query = " ".join(words)

    return {
        "retry_count": current_retry,
        "retrieval_query": broadened_query,
    }


# ── Conditional Routing Functions ─────────────────────────────

def route_after_understanding(state: DAIKNState) -> str:
    if not state.get("access_granted", False):
        return "access_denied"
    return "retrieval"


def route_after_filter(state: DAIKNState) -> str:
    if not state.get("filtered_chunks"):
        return "no_context"
    return "generation"


def route_after_verification(state: DAIKNState) -> str:
    confidence = state.get("confidence", 0.0)
    verdict = state.get("verification_verdict", "VERIFIED")
    retry_count = state.get("retry_count", 0)
    max_retries = state.get("max_retries", 1)

    # Retry if confidence is low or flagged and retry limit not reached
    if (confidence < 40.0 or verdict == "FAILED") and retry_count < max_retries:
        return "reformulate"
    return END


# ── Build LangGraph Workflow ──────────────────────────────────

def build_daikn_graph():
    """Compiles the multi-node 5-agent LangGraph state machine."""
    workflow = StateGraph(DAIKNState)

    # Register nodes
    workflow.add_node("query_understanding", query_understanding_node)
    workflow.add_node("access_denied", access_denied_node)
    workflow.add_node("retrieval", retrieval_node)
    workflow.add_node("context_filter", context_filter_node)
    workflow.add_node("no_context", no_context_node)
    workflow.add_node("generation", generation_node)
    workflow.add_node("verification", verification_node)
    workflow.add_node("reformulate", query_reformulation_node)

    # Register edges
    workflow.add_edge(START, "query_understanding")

    workflow.add_conditional_edges(
        "query_understanding",
        route_after_understanding,
        {
            "access_denied": "access_denied",
            "retrieval": "retrieval",
        }
    )

    workflow.add_edge("access_denied", END)
    workflow.add_edge("retrieval", "context_filter")

    workflow.add_conditional_edges(
        "context_filter",
        route_after_filter,
        {
            "no_context": "no_context",
            "generation": "generation",
        }
    )

    workflow.add_edge("no_context", END)
    workflow.add_edge("generation", "verification")

    workflow.add_conditional_edges(
        "verification",
        route_after_verification,
        {
            "reformulate": "reformulate",
            END: END,
        }
    )

    workflow.add_edge("reformulate", "retrieval")

    return workflow.compile()


# Global compiled graph instance
daikn_graph = build_daikn_graph()


# ── Master Pipeline Runner ─────────────────────────────────────

def run_query_pipeline(query: str, role: str, network: DistributedNetwork,
                       permitted: Optional[List[str]] = None) -> Dict[str, Any]:
    """Runs the LangGraph cross-node orchestration pipeline for a user query.

    `permitted` is the caller's list of readable departments. It comes from
    the security store, so there is one permission map in the system.
    """
    if permitted is None:
        permitted = DEPARTMENTS if role == "admin" else []
    _banner(f"DAIKN QUERY  |  Role: {role.upper()}", Fore.CYAN)
    print(f"{Fore.WHITE}Query: \"{query}\"{Style.RESET_ALL}\n")

    initial_state: DAIKNState = {
        "query": query,
        "role": role,
        "network": network,
        "permitted_departments": list(permitted),
        "intent": "",
        "target_departments": [],
        "accessible_departments": [],
        "restricted_departments": [],
        "sub_queries": {},
        "access_granted": False,
        "retrieval_query": query,
        "retrieved_chunks": [],
        "filtered_chunks": [],
        "answer": "",
        "confidence": 0.0,
        "verification_verdict": "PENDING",
        "unsupported_claims": [],
        "verification_reasoning": "",
        "retry_count": 0,
        "max_retries": 1,
        "status": "in_progress",
    }

    final_state = daikn_graph.invoke(initial_state)

    answer = final_state.get("answer", "")
    confidence = final_state.get("confidence", 0.0)
    verdict = final_state.get("verification_verdict", "VERIFIED")
    filtered = final_state.get("filtered_chunks", [])
    unsupported = final_state.get("unsupported_claims", [])

    # Write-through cache so offline queries can be served from cache.
    # Only cache grounded answers with live (non-cache) chunks.
    try:
        _live = [c for c in (filtered or []) if not c.get("from_cache")]
        if _live and verdict in ("VERIFIED", "FLAGGED"):
            from cache.query_cache import QueryCache
            _cfg = get_config()
            _qc = QueryCache(_cfg.cache_path, ttl_hours=_cfg.cache_ttl_hours, max_entries=_cfg.cache_max_entries)
            _qc.set(query, _live, node_status=final_state.get("node_health_snapshot"))
    except Exception as _e:
        print(f"         {Fore.YELLOW}⚠ Cache write skipped: {_e}{Style.RESET_ALL}")

    # Final Response Display
    _banner("FINAL RESPONSE", Fore.MAGENTA)
    print(f"{Fore.WHITE}{answer}{Style.RESET_ALL}\n")

    if filtered:
        print(f"{Fore.YELLOW}{'─' * 60}")
        print(f"  SOURCES & PROVENANCE (Cross-Node)")
        print(f"{'─' * 60}{Style.RESET_ALL}")
        seen = set()
        for c in filtered:
            title = c["meta"].get("title", "?")
            dept_label = c.get("source_node", c["meta"].get("department", "?")).upper()
            ingested = c["meta"].get("ingested_at", "?")
            if (dept_label, title) not in seen:
                print(f"  {Fore.CYAN}▸ [{dept_label} Node]{Style.RESET_ALL} {title}  (ingested: {ingested})")
                seen.add((dept_label, title))

        status_color = Fore.GREEN if verdict == "VERIFIED" else Fore.YELLOW if verdict == "FLAGGED" else Fore.RED
        print(f"\n  {status_color}Verification Verdict: {verdict} ({confidence}% Confidence){Style.RESET_ALL}")
        if unsupported:
            print(f"  {Fore.RED}⚠ Flagged Unsupported Claims: {', '.join(unsupported)}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{'─' * 60}{Style.RESET_ALL}\n")

    return final_state
