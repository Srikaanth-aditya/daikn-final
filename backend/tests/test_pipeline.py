"""
Step 3 Verification Suite:
Tests LLM-Powered Semantic Intent Routing and Claim-Level Factual Verification.
"""

import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nodes import DistributedNetwork, DEPARTMENTS
from storage import get_security_store
from okf import normalize_to_okf
from sample_data import SAMPLE_DOCUMENTS
from agents import run_query_pipeline, _llm_classify_intent, _llm_verify_claims


def setup_all_nodes(net: DistributedNetwork):
    for dept, docs in SAMPLE_DOCUMENTS.items():
        node = net.get_node(dept)
        if node.doc_count() == 0:
            for doc in docs:
                okf = normalize_to_okf(
                    raw_text=doc["content"],
                    title=doc["title"],
                    department=dept,
                    source_file=doc["source_file"],
                    author=doc["author"],
                    doc_type=doc["doc_type"],
                )
                node.ingest(okf)


def test_step3():
    net = DistributedNetwork("./chroma_db")
    setup_all_nodes(net)

    print("\n" + "═" * 60)
    print(" TEST 1: Semantic Intent Routing (Conversational phrasing without keywords)")
    print("═" * 60)
    # Query phrased without "vpn", "mfa", or "password"
    conversational_query = "How can remote staff keep their work laptops safe from unauthorized intrusion?"
    state_semantic = run_query_pipeline(conversational_query, role="admin", network=net,
                                           permitted=DEPARTMENTS)

    assert state_semantic["access_granted"] is True
    assert "technical" in state_semantic["target_departments"], f"Expected technical in target departments, got {state_semantic['target_departments']}"
    assert state_semantic["verification_verdict"] in ["VERIFIED", "FLAGGED"]
    print("✔ TEST 1 PASSED: Semantic LLM router correctly mapped query to TECHNICAL node.")

    print("\n" + "═" * 60)
    print(" TEST 2: Factual Claim Verification (Agent 5)")
    print("═" * 60)
    hr_query = "What are the rules regarding annual sick leave and medical certificates?"
    store = get_security_store()
    state_hr = run_query_pipeline(hr_query, role="hr_manager", network=net,
                                  permitted=store.get_role_permissions("hr_manager"))

    assert state_hr["access_granted"] is True
    assert state_hr["verification_verdict"] == "VERIFIED", f"Expected VERIFIED, got {state_hr['verification_verdict']}"
    assert state_hr["confidence"] >= 70.0, f"Expected high confidence, got {state_hr['confidence']}"
    assert len(state_hr["unsupported_claims"]) == 0
    print("✔ TEST 2 PASSED: Agent 5 verified all factual claims against context.")

    print("\n" + "═" * 60)
    print(" ALL STEP 3 TESTS COMPLETED SUCCESSFULLY!")
    print("═" * 60)


if __name__ == "__main__":
    test_step3()
