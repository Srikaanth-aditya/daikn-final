"""
Security tests for the trust boundaries in DAIKN.

These cover the boundaries an attacker touches: the file path in the document
preview, the redaction of a value the caller is not cleared for, and the
lifetime of a session token. No server and no vector store are needed.
"""

import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

import web_server
from privacy import get_privacy_guard


class _StubNetwork:
    """Stands in for the node network so no vector store is opened."""

    def get_node(self, department):
        raise RuntimeError("no node network in tests")


def _session(username, role, department="general", expires_in=3600):
    """Open a session in the store, without going through the login route."""
    token = f"test-token-{username}-{time.time()}"
    web_server.get_security_store().create_session(token, {
        "username": username, "name": username.title(),
        "role": role, "department": department,
    }, expires_in)
    return token


class TestDocumentPathIsolation(unittest.TestCase):
    """source_file comes from the browser: it must not reach outside the folder."""

    def _assert_inside(self, resolved, department="hr"):
        base = (web_server.DOCUMENTS_ROOT / department).resolve()
        self.assertIsNotNone(resolved)
        self.assertIn(base, resolved.parents)
        self.assertNotEqual(resolved, base)

    def test_absolute_path_is_rewritten_into_the_department_folder(self):
        resolved = web_server._resolve_document_path("hr", "/etc/passwd")
        self._assert_inside(resolved)
        self.assertNotEqual(str(resolved), "/etc/passwd")

    def test_parent_traversal_is_rewritten_into_the_department_folder(self):
        for attempt in ("../../.env", "../hr/../../.env", "..%2f.env"):
            resolved = web_server._resolve_document_path("hr", attempt)
            self._assert_inside(resolved)
            self.assertNotIn(".env", str(resolved.parent.parent))

    def test_nested_path_is_reduced_to_its_file_name(self):
        resolved = web_server._resolve_document_path("hr", "../../etc/shadow")
        self._assert_inside(resolved)
        self.assertEqual(resolved.name, "shadow")

    def test_plain_file_name_is_accepted(self):
        resolved = web_server._resolve_document_path("hr", "remote_work_policy.txt")
        self._assert_inside(resolved)
        self.assertEqual(resolved.name, "remote_work_policy.txt")

    def test_empty_source_file_resolves_to_nothing(self):
        self.assertIsNone(web_server._resolve_document_path("hr", ""))
        self.assertIsNone(web_server._resolve_document_path("hr", None))


class TestPreviewCannotReadTheDisk(unittest.TestCase):
    """An employee must not be able to read a file through the preview route."""

    def setUp(self):
        self.client = TestClient(web_server.app)
        self.token = _session("anil", "employee", "general")
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def tearDown(self):
        web_server.get_security_store().delete_session(self.token)

    def test_absolute_path_returns_placeholder_not_the_file(self):
        with patch.object(web_server, "get_network", return_value=_StubNetwork()):
            response = self.client.get(
                "/api/documents/preview",
                params={"department": "hr", "source_file": "/etc/passwd"},
                headers=self.headers,
            )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertNotIn("root:", body["content"])
        self.assertIn("indexed in the HR", body["content"])

    def test_parent_traversal_does_not_return_the_env_file(self):
        with patch.object(web_server, "get_network", return_value=_StubNetwork()):
            response = self.client.get(
                "/api/documents/preview",
                params={"department": "hr", "source_file": "../../.env"},
                headers=self.headers,
            )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("GEMINI_API_KEY", response.json()["content"])

    def test_unknown_department_is_rejected(self):
        with patch.object(web_server, "get_network", return_value=_StubNetwork()):
            response = self.client.get(
                "/api/documents/preview",
                params={"department": "not-a-department", "source_file": "x.txt"},
                headers=self.headers,
            )
        self.assertEqual(response.status_code, 400)

    def test_restricted_department_is_refused_for_an_employee(self):
        with patch.object(web_server, "get_network", return_value=_StubNetwork()):
            response = self.client.get(
                "/api/documents/preview",
                params={"department": "finance", "source_file": "budget.docx", "title": "Corporate Budget"},
                headers=self.headers,
            )
        self.assertEqual(response.status_code, 403)


class TestRedactionDoesNotShipTheValue(unittest.TestCase):
    """A redacted value must not travel to the caller in any form."""

    def setUp(self):
        self.guard = get_privacy_guard()

    def test_employee_does_not_receive_the_raw_value(self):
        result = self.guard.redact("The stipend is $750 per month.", role="employee", department="general")
        self.assertNotIn("data-raw", result["text"])
        self.assertNotIn("750", result["text"])
        self.assertIn("[REDACTED: COMPENSATION]", result["text"])

    def test_a_cleared_role_sees_the_value_directly(self):
        # Admin is cleared for every category, so nothing is redacted for it:
        # there is no pill to reveal and no value hidden in the markup.
        result = self.guard.redact("The stipend is $750 per month.", role="admin", department="ALL")
        self.assertIn("750", result["text"])
        self.assertNotIn("data-raw", result["text"])
        self.assertEqual(result["redactions_count"], 0)

    def test_grouped_amount_without_a_symbol_is_redacted(self):
        result = self.guard.redact("The CTC is 12,00,000 per year.", role="employee", department="general")
        self.assertNotIn("12,00,000", result["text"])

    def test_ordinary_grouped_numbers_are_left_alone(self):
        result = self.guard.redact("The team has 1,000 employees in 3,000 cities.", role="employee", department="general")
        self.assertIn("1,000", result["text"])
        self.assertIn("3,000", result["text"])


class TestSessionLifetime(unittest.TestCase):
    """A token must stop working when it expires or when the account is closed."""

    def setUp(self):
        self.client = TestClient(web_server.app)

    def tearDown(self):
        store = web_server.get_security_store()
        for token in list(store.list_session_tokens()):
            if token.startswith("test-token-"):
                store.delete_session(token)

    def test_expired_session_is_refused(self):
        token = _session("anil", "employee", expires_in=-1)
        response = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)

    def test_session_of_a_deactivated_account_is_refused(self):
        # A username that is not in the store stands in for a closed account.
        token = _session("closed_account", "employee")
        response = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)

    def test_live_session_is_accepted(self):
        token = _session("anil", "employee")
        response = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 200)

    def test_a_session_survives_a_restart(self):
        """The session lives in the store, not in the process: a restart
        (or a second worker) must not sign the user out."""
        token = _session("anil", "employee")
        store = web_server.get_security_store()
        # A fresh store on the same file is what a restarted process sees.
        from storage import SecurityStore
        restarted = SecurityStore(db_path=store.db_path)
        session = restarted.get_session(token)
        self.assertIsNotNone(session)
        self.assertEqual(session["username"], "anil")
        self.assertIsNotNone(restarted.get_user("anil"))


if __name__ == "__main__":
    unittest.main()
