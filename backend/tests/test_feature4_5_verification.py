"""
Test verification script for Feature 4 & 5:
- Zero-Trust Dynamic PII/Attribute Redaction (Feature 4)
- Sidecar Document Deep-Dive with RBAC Document Gate & Ground-Truth Highlighting (Feature 5)
"""
import sys
import requests

BASE_URL = "http://127.0.0.1:8000"

def run_tests():
    print("==================================================================")
    print("  RUNNING FEATURES 4 & 5 INTEGRATION VERIFICATION SUITE")
    print("==================================================================")

    # 1. Login as Admin
    print("\n[Step 1] Logging in as Admin (admin / admin@123)...")
    res = requests.post(f"{BASE_URL}/api/auth/login", json={"username": "admin", "password": "admin@123"})
    assert res.status_code == 200, f"Admin login failed: {res.text}"
    admin_token = res.json()["token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    print("  --> Admin authenticated successfully.")

    # 2. Login as Common Employee
    print("\n[Step 2] Logging in as Employee (anil / user@pass)...")
    res = requests.post(f"{BASE_URL}/api/auth/login", json={"username": "anil", "password": "user@pass"})
    assert res.status_code == 200, f"Employee login failed: {res.text}"
    employee_token = res.json()["token"]
    employee_headers = {"Authorization": f"Bearer {employee_token}"}
    print("  --> Employee authenticated successfully.")

    # 3. Test Zero-Trust Redaction on Query as Employee
    print("\n[Step 3] Querying as Employee: checking Zero-Trust redaction pills...")
    q_res = requests.post(
        f"{BASE_URL}/api/query",
        json={"query": "What is the home office allowance and remote work internet stipend?"},
        headers=employee_headers
    )
    assert q_res.status_code == 200, f"Query failed: {q_res.text}"
    data = q_res.json()
    print(f"  --> Answer received: {data['answer'][:120]}...")
    print(f"  --> Privacy Shield: {data['privacy_shield']}")
    print(f"  --> Sources returned: {len(data['sources'])}")
    for s in data['sources']:
        print(f"      - [{s['department']}] '{s['title']}' | Classification: {s['classification']} | can_deepdive: {s['can_deepdive']}")

    # Check unmasked_answer is None for employee
    assert data.get("unmasked_answer") is None, "Security breach: unmasked_answer leaked to common employee!"
    print("  --> Security Verified: unmasked_answer is None for non-admin.")

    # 4. Test Query as Admin: unmasked_answer must be present
    print("\n[Step 4] Querying as Admin: checking unmasked_answer availability...")
    q_admin = requests.post(
        f"{BASE_URL}/api/query",
        json={"query": "What is the home office allowance and remote work internet stipend?"},
        headers=admin_headers
    )
    assert q_admin.status_code == 200
    admin_data = q_admin.json()
    assert admin_data.get("unmasked_answer") is not None, "Admin did not receive unmasked_answer!"
    print("  --> Admin unmasked_answer verified.")

    # 5. Test Deep-Dive Document Preview for Employee on COMPANY_WIDE document (Leave/WFH)
    print("\n[Step 5] Employee requesting preview of COMPANY_WIDE document (HR)...")
    preview_res = requests.get(
        f"{BASE_URL}/api/documents/preview?department=HR&source_file=remote_work_and_wfh_policy.txt&title=Remote Work Policy&snippet=stipend",
        headers=employee_headers
    )
    print(f"  --> Status: {preview_res.status_code}")
    assert preview_res.status_code == 200, f"Employee should access company-wide doc preview: {preview_res.text}"
    doc_info = preview_res.json()
    print(f"  --> Classification: {doc_info['classification']}")
    print(f"  --> Redactions Count: {doc_info['redactions_count']}")
    assert doc_info["classification"] == "COMPANY_WIDE"
    print("  --> Deep-Dive preview succeeded for authorized employee.")

    # 6. Test RBAC Gate: Employee requesting preview of RESTRICTED document (Finance / Budget)
    print("\n[Step 6] Employee attempting to preview RESTRICTED Finance document (RBAC Gate test)...")
    forbidden_res = requests.get(
        f"{BASE_URL}/api/documents/preview?department=FINANCE&source_file=corporate_budget_and_travel_guidelines.docx&title=Corporate Budget",
        headers=employee_headers
    )
    print(f"  --> Status: {forbidden_res.status_code}")
    assert forbidden_res.status_code == 403, f"Expected 403 Forbidden for employee, got {forbidden_res.status_code}: {forbidden_res.text}"
    print(f"  --> Access Gate Verified: Correctly rejected with 403: {forbidden_res.json()['detail']}")

    # 7. Test Admin requesting preview of RESTRICTED document
    print("\n[Step 7] Admin requesting preview of RESTRICTED Finance document...")
    admin_preview_res = requests.get(
        f"{BASE_URL}/api/documents/preview?department=FINANCE&source_file=corporate_budget_and_travel_guidelines.docx&title=Corporate Budget",
        headers=admin_headers
    )
    print(f"  --> Status: {admin_preview_res.status_code}")
    assert admin_preview_res.status_code == 200, f"Admin should access restricted doc preview: {admin_preview_res.text}"
    admin_doc_info = admin_preview_res.json()
    print(f"  --> Admin retrieved document '{admin_doc_info['title']}' ({admin_doc_info['classification']})")
    print("  --> Admin raw_content provided:", bool(admin_doc_info.get("raw_content")))
    assert admin_doc_info.get("raw_content") is not None, "Admin should have access to raw_content in preview"

    print("\n==================================================================")
    print("  ALL FEATURE 4 & 5 VERIFICATION TESTS PASSED PERFECTLY!")
    print("==================================================================")

if __name__ == "__main__":
    try:
        run_tests()
    except Exception as e:
        print(f"\n❌ TEST FAILED: {e}", file=sys.stderr)
        sys.exit(1)
