"""FastAPI REST API integration tests (uses SQLite in-memory/temp DB for fast CI runs)."""
from __future__ import annotations

import os
import tempfile
import unittest

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.gettempdir()}/cw_test_api.db")
os.environ.setdefault("TOKENIZER_KIND", "deterministic")

try:
    from fastapi.testclient import TestClient
    from app.db import Base, engine
    from app.main import app

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


@unittest.skipUnless(HAS_FASTAPI, "fastapi/sqlalchemy not installed in this environment")
class TestRestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        cls.client = TestClient(app)

    def test_health_and_ready(self) -> None:
        r = self.client.get("/api/v1/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")

        r2 = self.client.get("/api/v1/ready")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["status"], "ready")

    def test_conversation_lifecycle_and_window_fit(self) -> None:
        create = self.client.post(
            "/api/v1/conversations",
            json={
                "title": "Release Planning",
                "context_ceiling": 200,
                "completion_reserve": 50,
                "summary_max_tokens": 60,
            },
        )
        self.assertEqual(create.status_code, 201)
        conv_id = create.json()["id"]

        for i in range(6):
            t1 = self.client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={"role": "user", "content": f"Turn {i}: PROJECT: Orion-7 status update number {i}."},
            )
            self.assertEqual(t1.status_code, 201)
            t2 = self.client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={"role": "assistant", "content": f"Ack turn {i}: noted update {i}."},
            )
            self.assertEqual(t2.status_code, 201)

        fit = self.client.post(
            "/api/v1/window/fit",
            json={"conversation_id": conv_id, "use_rolling_summary": True},
        )
        self.assertEqual(fit.status_code, 200)
        data = fit.json()
        self.assertTrue(data["fitted"]["accounting"]["fits"])
        self.assertLessEqual(data["fitted"]["accounting"]["total_reserved_usage"], 200)

    def test_start_run_and_export_trace(self) -> None:
        r = self.client.post("/api/v1/runs", json={"task": "task5"})
        self.assertEqual(r.status_code, 202)
        run_id = r.json()["id"]

        detail = self.client.get(f"/api/v1/runs/{run_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["status"], "completed")

        exp = self.client.get(f"/api/v1/runs/{run_id}/export")
        self.assertEqual(exp.status_code, 200)
        self.assertIn("events", exp.json())
