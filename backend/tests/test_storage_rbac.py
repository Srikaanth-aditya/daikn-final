"""
Test Suite for DAIKN Storage, RBAC & Persistent Audit Engine
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from storage import (
    SecurityStore,
    hash_password,
    verify_password,
    DEFAULT_SEED_USERS,
)


class TestSecurityStore(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "test_daikn.db")
        self.store = SecurityStore(db_path=self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_password_hashing_and_verification(self):
        """Test PBKDF2 hashing with random salt and constant-time verification."""
        password = "SuperSecretPassword123!"
        h1, s1 = hash_password(password)
        h2, s2 = hash_password(password)

        # Different salts must generate different hashes
        self.assertNotEqual(s1, s2)
        self.assertNotEqual(h1, h2)

        # Verification must succeed with matching salt
        self.assertTrue(verify_password(password, h1, s1))
        self.assertTrue(verify_password(password, h2, s2))

        # Verification must fail with wrong password
        self.assertFalse(verify_password("WrongPassword", h1, s1))

    def test_seed_users_created(self):
        """Test that default seed users are automatically populated on first run."""
        users = self.store.list_users()
        self.assertGreaterEqual(len(users), 6)
        usernames = [u["username"] for u in users]
        for seed in DEFAULT_SEED_USERS:
            self.assertIn(seed["username"], usernames)

    def test_authentication_success_and_failure(self):
        """Test authenticating seed users and handling invalid credentials."""
        # Admin authentication
        admin_user = self.store.authenticate("admin", "admin@123")
        self.assertIsNotNone(admin_user)
        self.assertEqual(admin_user["role"], "admin")
        self.assertNotIn("password_hash", admin_user)

        # Priya (HR) authentication
        hr_user = self.store.authenticate("priya", "hr@pass")
        self.assertIsNotNone(hr_user)
        self.assertEqual(hr_user["role"], "hr_manager")

        # Wrong password
        fail_user = self.store.authenticate("admin", "wrong_pass")
        self.assertIsNone(fail_user)

        # Nonexistent user
        ghost_user = self.store.authenticate("ghost_user", "some_pass")
        self.assertIsNone(ghost_user)

    def test_user_creation_and_lifecycle(self):
        """Test creating a new user, logging in, updating password, and deactivating."""
        created = self.store.create_user(
            username="alex",
            password="mypassword",
            name="Alex Dev",
            role="it_engineer",
            department="technical"
        )
        self.assertTrue(created)

        # Duplicate username should fail
        duplicate = self.store.create_user(
            username="alex",
            password="anotherpassword",
            name="Alex Fake",
            role="admin"
        )
        self.assertFalse(duplicate)

        # Authenticate new user
        auth_user = self.store.authenticate("alex", "mypassword")
        self.assertIsNotNone(auth_user)
        self.assertEqual(auth_user["role"], "it_engineer")

        # Update password
        self.store.update_password("alex", "newpassword123")
        self.assertIsNone(self.store.authenticate("alex", "mypassword"))
        self.assertIsNotNone(self.store.authenticate("alex", "newpassword123"))

        # Deactivate user
        self.store.deactivate_user("alex")
        self.assertIsNone(self.store.authenticate("alex", "newpassword123"))

    def test_role_permissions(self):
        """Test checking role-to-department permissions."""
        self.assertTrue(self.store.has_department_access("admin", "finance"))
        self.assertTrue(self.store.has_department_access("admin", "operations"))
        self.assertTrue(self.store.has_department_access("hr_manager", "hr"))
        self.assertTrue(self.store.has_department_access("hr_manager", "operations"))
        self.assertFalse(self.store.has_department_access("hr_manager", "finance"))

    def test_audit_logging_and_export(self):
        """Test immutable audit logs, filtering, and export."""
        # Cause some audit events
        self.store.authenticate("admin", "admin@123")
        self.store.authenticate("admin", "bad_pass")
        self.store.log_event(
            action="QUERY",
            role="admin",
            detail="What is the Q3 EBITDA margin?",
            username="admin",
            status="SUCCESS"
        )

        logs = self.store.get_audit_logs(limit=20)
        self.assertGreaterEqual(len(logs), 3)

        # Filter by action
        query_logs = self.store.get_audit_logs(action="QUERY")
        self.assertTrue(any("EBITDA" in l["detail"] for l in query_logs))

        # Test CSV export
        csv_path = str(Path(self.temp_dir.name) / "audit_export.csv")
        exported_csv = self.store.export_audit_csv(csv_path)
        self.assertTrue(os.path.exists(exported_csv))
        with open(exported_csv, "r", encoding="utf-8") as f:
            content = f.read()
            self.assertIn("timestamp,username,role,action,detail", content)
            self.assertIn("EBITDA", content)

        # Test JSON export
        json_path = str(Path(self.temp_dir.name) / "audit_export.json")
        exported_json = self.store.export_audit_json(json_path)
        self.assertTrue(os.path.exists(exported_json))
        with open(exported_json, "r", encoding="utf-8") as f:
            content = f.read()
            self.assertIn('"action": "QUERY"', content)

    def test_audit_chain_detects_an_edited_row(self):
        """The audit trail is tamper-evident: every row is hashed with the
        row before it, so an edit breaks the chain and is located."""
        import sqlite3

        self.store.log_event("CHAIN_TEST", "admin", "first entry", username="admin")
        self.store.log_event("CHAIN_TEST", "admin", "second entry", username="admin")

        self.assertTrue(self.store.verify_audit_chain()["intact"])

        conn = sqlite3.connect(self.store.db_path)
        conn.execute("UPDATE audit_logs SET detail = 'edited' WHERE id = 1")
        conn.commit()
        conn.close()

        report = self.store.verify_audit_chain()
        self.assertFalse(report["intact"])
        self.assertEqual(report["broken_at"], 1)

    def test_durability_across_reboots(self):
        """Test that data persists when closing and reopening a new SecurityStore instance."""
        self.store.create_user(
            username="durable_user",
            password="secure_password",
            name="Durable Human",
            role="finance_analyst",
            department="finance"
        )
        self.store.log_event("DURABLE_TEST", "admin", "Persistence check")

        # Create a brand new SecurityStore pointing to the same file
        rebooted_store = SecurityStore(db_path=self.db_path)
        user = rebooted_store.authenticate("durable_user", "secure_password")
        self.assertIsNotNone(user)
        self.assertEqual(user["name"], "Durable Human")

        logs = rebooted_store.get_audit_logs(action="DURABLE_TEST")
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["detail"], "Persistence check")


if __name__ == "__main__":
    unittest.main()
