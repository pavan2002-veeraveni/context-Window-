"""FastAPI REST API & RBAC integration tests (SQLite temp DB for fast CI runs)."""
from __future__ import annotations

import os
import tempfile
import unittest

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.gettempdir()}/cw_test_api.db")
os.environ.setdefault("TOKENIZER_KIND", "deterministic")
os.environ.setdefault("SEED_DEMO_USERS", "true")

try:
    from fastapi.testclient import TestClient
    from app.config import settings
    from app.db import Base, SessionLocal, engine
    from app.main import app
    from app.models import EvictionEvent
    from app.services.auth_service import seed_default_users

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


@unittest.skipUnless(HAS_FASTAPI, "fastapi/sqlalchemy not installed in this environment")
class TestRestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            seed_default_users(db)
        finally:
            db.close()
        cls.client = TestClient(app)

        cls.admin_headers = cls._login("admin", settings.demo_admin_password)
        cls.operator_headers = cls._login("operator", settings.demo_operator_password)
        cls.viewer_headers = cls._login("viewer", settings.demo_viewer_password)

    @classmethod
    def _login(cls, username: str, password: str) -> dict[str, str]:
        r = cls.client.post("/api/v1/auth/login", json={"username": username, "password": password})
        assert r.status_code == 200, f"Login failed for {username}: {r.text}"
        body = r.json()
        assert "password_hash" not in str(body)
        return {"Authorization": f"Bearer {body['access_token']}"}

    def test_health_and_ready_are_public(self) -> None:
        r = self.client.get("/api/v1/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")

        r2 = self.client.get("/api/v1/ready")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["status"], "ready")

    def test_unauthenticated_requests_rejected_401(self) -> None:
        self.assertEqual(self.client.get("/api/v1/conversations").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/runs").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/auth/users").status_code, 401)

    def test_bad_login_and_self_register_defaults_to_viewer(self) -> None:
        bad = self.client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong-password"})
        self.assertEqual(bad.status_code, 401)

        reg = self.client.post(
            "/api/v1/auth/register",
            json={
                "username": "auditor_new",
                "full_name": "New Auditor",
                "password": "SafePassword!9",
                "role": "admin",  # attempted privilege escalation must be ignored
            },
        )
        self.assertEqual(reg.status_code, 201)
        self.assertEqual(reg.json()["user"]["role"], "viewer")
        self.assertNotIn("password_hash", reg.json()["user"])

        dup = self.client.post(
            "/api/v1/auth/register",
            json={"username": "auditor_new", "full_name": "Dup", "password": "SafePassword!9"},
        )
        self.assertEqual(dup.status_code, 409)

    def test_rbac_viewer_is_read_only(self) -> None:
        # Allowed reads
        self.assertEqual(self.client.get("/api/v1/conversations", headers=self.viewer_headers).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/runs", headers=self.viewer_headers).status_code, 200)

        # Forbidden writes and admin endpoints
        self.assertEqual(
            self.client.post("/api/v1/conversations", json={"title": "Blocked"}, headers=self.viewer_headers).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/v1/runs", json={"task": "task1"}, headers=self.viewer_headers).status_code,
            403,
        )
        self.assertEqual(self.client.get("/api/v1/auth/users", headers=self.viewer_headers).status_code, 403)

    def test_rbac_operator_cannot_manage_users(self) -> None:
        self.assertEqual(self.client.get("/api/v1/auth/users", headers=self.operator_headers).status_code, 403)
        me = self.client.get("/api/v1/auth/me", headers=self.operator_headers)
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["role"], "operator")

    def test_rbac_admin_user_management_and_self_demote_guard(self) -> None:
        users = self.client.get("/api/v1/auth/users", headers=self.admin_headers)
        self.assertEqual(users.status_code, 200)
        data = users.json()
        self.assertGreaterEqual(len(data), 3)
        self.assertTrue(all("password_hash" not in u for u in data))

        admin_id = next(u["id"] for u in data if u["username"] == "admin")
        auditor_id = next(u["id"] for u in data if u["username"] == "auditor_new")

        self_demote = self.client.patch(
            f"/api/v1/auth/users/{admin_id}/role",
            json={"role": "viewer"},
            headers=self.admin_headers,
        )
        self.assertEqual(self_demote.status_code, 400)

        promote = self.client.patch(
            f"/api/v1/auth/users/{auditor_id}/role",
            json={"role": "operator"},
            headers=self.admin_headers,
        )
        self.assertEqual(promote.status_code, 200)
        self.assertEqual(promote.json()["role"], "operator")

    def test_conversation_lifecycle_and_window_fit_as_operator(self) -> None:
        create = self.client.post(
            "/api/v1/conversations",
            json={
                "title": "Release Planning",
                "context_ceiling": 200,
                "completion_reserve": 50,
                "summary_max_tokens": 60,
            },
            headers=self.operator_headers,
        )
        self.assertEqual(create.status_code, 201)
        conv_id = create.json()["id"]
        self.assertIsNotNone(create.json()["created_by"])

        for i in range(6):
            t1 = self.client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={"role": "user", "content": f"Turn {i}: PROJECT: Orion-7 status update number {i}."},
                headers=self.operator_headers,
            )
            self.assertEqual(t1.status_code, 201)
            t2 = self.client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={"role": "assistant", "content": f"Ack turn {i}: noted update {i}."},
                headers=self.operator_headers,
            )
            self.assertEqual(t2.status_code, 201)

        # Viewer can read the created conversation, but cannot fit/mutate it
        self.assertEqual(
            self.client.get(f"/api/v1/conversations/{conv_id}", headers=self.viewer_headers).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/window/fit",
                json={"conversation_id": conv_id, "use_rolling_summary": True},
                headers=self.viewer_headers,
            ).status_code,
            403,
        )

        fit = self.client.post(
            "/api/v1/window/fit",
            json={"conversation_id": conv_id, "use_rolling_summary": True},
            headers=self.operator_headers,
        )
        self.assertEqual(fit.status_code, 200)
        data = fit.json()
        self.assertTrue(data["fitted"]["accounting"]["fits"])
        self.assertLessEqual(data["fitted"]["accounting"]["total_reserved_usage"], 200)

    def test_start_run_and_export_trace_viewer_allowed_to_export(self) -> None:
        r = self.client.post("/api/v1/runs", json={"task": "task5"}, headers=self.operator_headers)
        self.assertEqual(r.status_code, 202)
        run_id = r.json()["id"]

        detail = self.client.get(f"/api/v1/runs/{run_id}", headers=self.viewer_headers)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["status"], "completed")

        exp = self.client.get(f"/api/v1/runs/{run_id}/export", headers=self.viewer_headers)
        self.assertEqual(exp.status_code, 200)
        self.assertIn("events", exp.json())

    def test_invalid_budget_returns_400_and_limits_update(self) -> None:
        create = self.client.post(
            "/api/v1/conversations",
            json={"title": "Limits Check", "context_ceiling": 200, "completion_reserve": 50},
            headers=self.operator_headers,
        )
        self.assertEqual(create.status_code, 201)
        conv_id = create.json()["id"]

        bad_fit = self.client.post(
            "/api/v1/window/fit",
            json={"conversation_id": conv_id, "context_ceiling": 100, "completion_reserve": 100},
            headers=self.operator_headers,
        )
        self.assertEqual(bad_fit.status_code, 400)

        bad_patch = self.client.patch(
            f"/api/v1/conversations/{conv_id}/limits",
            json={"context_ceiling": 100, "completion_reserve": 100, "summary_max_tokens": 50},
            headers=self.operator_headers,
        )
        self.assertEqual(bad_patch.status_code, 400)

        ok_patch = self.client.patch(
            f"/api/v1/conversations/{conv_id}/limits",
            json={"context_ceiling": 320, "completion_reserve": 70, "summary_max_tokens": 80},
            headers=self.operator_headers,
        )
        self.assertEqual(ok_patch.status_code, 200)
        self.assertEqual(ok_patch.json()["context_ceiling"], 320)

        missing = self.client.get("/api/v1/conversations/does-not-exist", headers=self.viewer_headers)
        self.assertEqual(missing.status_code, 404)

    def test_run_all_persists_evictions_and_validates_turn_cap(self) -> None:
        too_many = self.client.post(
            "/api/v1/runs", json={"task": "task4", "total_turns": 300}, headers=self.operator_headers
        )
        self.assertEqual(too_many.status_code, 422)

        r = self.client.post(
            "/api/v1/runs", json={"task": "all", "total_turns": 20}, headers=self.operator_headers
        )
        self.assertEqual(r.status_code, 202)
        run_id = r.json()["id"]

        detail = self.client.get(f"/api/v1/runs/{run_id}", headers=self.admin_headers)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["status"], "completed")

        db = SessionLocal()
        try:
            evictions = db.query(EvictionEvent).filter(EvictionEvent.run_id == run_id).all()
            self.assertGreater(len(evictions), 0)
        finally:
            db.close()
