"""
Tests for mounting a remote node.

The admin points a department at a ChromaDB server that runs somewhere
else. The token is the node's own secret: mounting must not throw it away.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml
from fastapi.testclient import TestClient

import web_server

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "nodes.yaml"


class TestMountRemote(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(web_server.app)
        self.original = CONFIG_PATH.read_text(encoding="utf-8")
        token = web_server.get_security_store().authenticate("admin", "admin@123")
        self.headers = {"Authorization": f"Bearer {web_server.get_security_store().create_session('mount-test-token', token, 600)['token']}"}

    def tearDown(self):
        CONFIG_PATH.write_text(self.original, encoding="utf-8")
        web_server.get_security_store().delete_session("mount-test-token")

    def _entry(self, department):
        data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
        return (data.get("nodes") or {}).get(department) or {}

    def test_mounting_keeps_the_token_that_is_already_there(self):
        """The node's token is often an env-var placeholder. Mounting must
        not replace it with a literal."""
        before = self._entry("legal").get("auth_token")
        response = self.client.post("/api/admin/storage/mount-remote", json={
            "department": "legal", "host": "10.0.0.9", "port": 8003,
        }, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._entry("legal").get("auth_token"), before)

    def test_an_explicit_token_is_written(self):
        response = self.client.post("/api/admin/storage/mount-remote", json={
            "department": "legal", "host": "10.0.0.9", "port": 8003,
            "auth_token": "s3cret-node-token",
        }, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._entry("legal").get("auth_token"), "s3cret-node-token")
        self.assertEqual(self._entry("legal").get("host"), "10.0.0.9")
        self.assertEqual(self._entry("legal").get("port"), 8003)
        self.assertTrue(self._entry("legal").get("enabled"))

    def test_an_unknown_department_is_refused(self):
        response = self.client.post("/api/admin/storage/mount-remote", json={
            "department": "warehouse", "host": "10.0.0.9", "port": 8003,
        }, headers=self.headers)
        self.assertEqual(response.status_code, 400)

    def test_only_an_admin_may_mount(self):
        store = web_server.get_security_store()
        employee = store.authenticate("anil", "user@pass")
        token = store.create_session("mount-employee-token", employee, 600)["token"]
        response = self.client.post("/api/admin/storage/mount-remote", json={
            "department": "legal", "host": "10.0.0.9", "port": 8003,
        }, headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 403)
        store.delete_session("mount-employee-token")


if __name__ == "__main__":
    unittest.main()
