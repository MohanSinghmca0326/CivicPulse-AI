"""
test_grievance_persistence.py
─────────────────────────────
Tests for SQLite-backed grievance and citizen-request persistence:
  1. Data survives a store "reload" (close + re-init)
  2. Invalid state transition returns 409
  3. SQL-injection string stored as plain text, not executed
  4. Concurrent updates do not corrupt data
"""

from __future__ import annotations

import os
import tempfile
import threading
from unittest.mock import patch

from fastapi.testclient import TestClient


def _make_test_app(db_path: str):
    """Initialize a fresh SQLite DB at db_path and return the FastAPI app."""
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"

    from app.db import close_db, init_db
    from app.main import app

    close_db()
    init_db(url=f"sqlite:///{db_path}")
    return app


def test_persistence_across_store_reload():
    """Grievances and ingested citizen requests survive close_db() + init_db()."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_persist.db")
        app = _make_test_app(db_path)
        client = TestClient(app)

        with patch("app.core.config.settings.GEMINI_API_KEY", ""):
            resp = client.post(
                "/api/v1/citizen-requests",
                json={
                    "source": "web",
                    "language": "en",
                    "raw_text": "Persistent water issue in ward 5",
                    "region_id": "REG-IND-UP-KANP-02",
                },
            )
        assert resp.status_code == 201
        created_req_id = resp.json()["id"]

        from app.services.grievance_store import create_grievance

        created_grv = create_grievance(
            citizen_request_id=created_req_id,
            region_id="REG-IND-UP-KANP-02",
            citizen_name="Persist Tester",
        )

        issues_before = client.get("/api/v1/issues").json()
        assert any(i["id"] == created_grv.id for i in issues_before)

        # Simulate server restart (close and re-init DB)
        from app.db import close_db, init_db

        close_db()
        init_db(url=f"sqlite:///{db_path}")

        issues_after = client.get("/api/v1/issues").json()
        assert len(issues_after) == len(issues_before)
        assert any(i["id"] == created_grv.id for i in issues_after)

        requests_after = client.get("/api/v1/citizen-requests").json()
        assert any(r["id"] == created_req_id for r in requests_after)

        close_db()


def test_invalid_state_transition_returns_409():
    """Attempting to resolve a VERIFIED_CLOSED grievance returns 409."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_409.db")
        app = _make_test_app(db_path)
        client = TestClient(app)

        # GRV-DEMO-0003 is VERIFIED_CLOSED in the seed data
        resolve_payload = {
            "resolution_notes": "Attempting to resolve an already-closed issue for testing.",
            "staff_id": "STAFF-TEST-001",
            "staff_name": "Test Officer",
        }
        resp = client.post("/api/v1/issues/GRV-DEMO-0003/resolve-pending", json=resolve_payload)
        assert resp.status_code == 409
        assert "VERIFIED_CLOSED" in resp.json()["detail"]

        from app.db import close_db

        close_db()


def test_sql_injection_stored_as_plain_text():
    """A SQL-injection string in input is stored verbatim, not executed."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_sqli.db")
        app = _make_test_app(db_path)
        client = TestClient(app)

        sqli_text = "Robert'); DROP TABLE grievances;--"
        with patch("app.core.config.settings.GEMINI_API_KEY", ""):
            resp = client.post(
                "/api/v1/citizen-requests",
                json={
                    "source": "web",
                    "language": "en",
                    "raw_text": sqli_text,
                    "region_id": "REG-IND-UP-KANP-02",
                },
            )
        assert resp.status_code == 201

        # The grievance table must still exist and have demo seeds
        issues = client.get("/api/v1/issues").json()
        assert len(issues) >= 5

        # Verify the text was stored verbatim
        requests = client.get("/api/v1/citizen-requests").json()
        matched = [r for r in requests if sqli_text in r.get("original_text", "")]
        assert len(matched) >= 1

        from app.db import close_db

        close_db()


def test_concurrent_updates():
    """Multiple threads updating different grievances concurrently must not corrupt data."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_concurrent.db")
        _make_test_app(db_path)

        from app.services.grievance_store import (
            create_grievance,
            get_grievance,
            update_grievance,
        )

        grievance_ids = []
        for i in range(10):
            g = create_grievance(
                citizen_request_id=f"REQ-CONC-{i:03d}",
                region_id="REG-IND-UP-KANP-02",
                citizen_name=f"Thread User {i}",
            )
            grievance_ids.append(g.id)

        errors: list[Exception] = []

        def update_worker(gid: str, idx: int) -> None:
            try:
                record = get_grievance(gid)
                if record:
                    record.citizen_name = f"Updated-{idx}"
                    update_grievance(record)
            except Exception as e:  # noqa: BLE001
                errors.append(e)

        threads = []
        for idx, gid in enumerate(grievance_ids):
            t = threading.Thread(target=update_worker, args=(gid, idx))
            threads.append(t)
            t.start()

        for t in threads:
            t.join(timeout=10)

        assert len(errors) == 0, f"Concurrent update errors: {errors}"

        for idx, gid in enumerate(grievance_ids):
            record = get_grievance(gid)
            assert record is not None
            assert record.citizen_name == f"Updated-{idx}"

        from app.db import close_db

        close_db()
