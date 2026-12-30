"""
Verification test for Step 4: Real Document Ingestion Engine.
Tests that documents parsed from PDF, DOCX, TXT, and MD are retrievable
and correctly answered by the multi-agent pipeline.
"""

import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from colorama import Fore, Style
from nodes import DistributedNetwork
from storage import get_security_store
from agents import run_query_pipeline
from ingest import IngestionEngine

def run_tests():
    print(f"\n{Fore.CYAN}{'═' * 70}")
    print(f"  DAIKN STEP 4 VERIFICATION: REAL FILE INGESTION & RETRIEVAL")
    print(f"{'═' * 70}{Style.RESET_ALL}\n")

    network = DistributedNetwork(persist_dir="./chroma_db")
    engine = IngestionEngine(network)

    # 1. Ingest all documents from ./documents
    print(f"{Fore.YELLOW}[1/3] Ingesting documents across all formats (PDF, DOCX, TXT, MD)...{Style.RESET_ALL}")
    docs = engine.ingest_directory("./documents")
    print(f"{Fore.GREEN}✔ Ingestion completed for {len(docs)} documents.{Style.RESET_ALL}\n")

    # 2. Test Cases querying specific details only found in the real parsed files
    test_cases = [
        {
            "name": "TEST 1: DOCX File Parsing & Finance Retrieval",
            "query": "What is the per diem travel allowance for domestic and international trips, and what portal should I use to book?",
            "role": "finance_analyst",
            "expected_snippet": ["Navan", "85", "125"]
        },
        {
            "name": "TEST 2: PDF File Parsing & Legal Retrieval",
            "query": "How long do confidentiality obligations survive under the NDA, and what survives in perpetuity?",
            "role": "legal_counsel",
            "expected_snippet": ["five", "5", "perpetuity", "trade secrets"]
        },
        {
            "name": "TEST 3: TXT File Parsing & HR Retrieval",
            "query": "What is the home office stipend amount for new remote employees and the monthly broadband subsidy?",
            "role": "hr_manager",
            "expected_snippet": ["750", "60"]
        },
        {
            "name": "TEST 4: Markdown File Parsing & Operations SOP",
            "query": "What are the RTO and RPO objectives for a P0 outage and what AWS region is secondary failover?",
            "role": "operations_manager",
            "expected_snippet": ["15 minutes", "1 minute", "us-west-2"]
        }
    ]

    passed_count = 0
    print(f"{Fore.YELLOW}[2/3] Executing Multi-Agent Pipeline Retrieval on Ingested Docs...{Style.RESET_ALL}\n")

    for tc in test_cases:
        print(f"\n{Fore.CYAN}{'─' * 70}")
        print(f"  {tc['name']}")
        print(f"{'─' * 70}{Style.RESET_ALL}")
        print(f"Query: {tc['query']}")
        print(f"Role:  {tc['role']}\n")

        store = get_security_store()
        result = run_query_pipeline(tc["query"], tc["role"], network,
                                    permitted=store.get_role_permissions(tc["role"]))
        answer = result.get("answer") or result.get("final_answer", "")
        verdict = result.get("verification_verdict", "")

        # Check that expected snippets are present in the grounded answer or context
        found = any(snippet.lower() in answer.lower() for snippet in tc["expected_snippet"])
        if found:
            print(f"\n{Fore.GREEN}✔ {tc['name']} PASSED!{Style.RESET_ALL} (Verdict: {verdict})")
            passed_count += 1
        else:
            print(f"\n{Fore.RED}✖ {tc['name']} FAILED: Expected details {tc['expected_snippet']} not found in answer.{Style.RESET_ALL}")

    print(f"\n{Fore.CYAN}{'═' * 70}")
    print(f"  SUMMARY: {passed_count}/{len(test_cases)} INGESTION RETRIEVAL TESTS PASSED")
    print(f"{'═' * 70}{Style.RESET_ALL}\n")

    assert passed_count == len(test_cases), f"Only {passed_count}/{len(test_cases)} tests passed."

if __name__ == "__main__":
    run_tests()
