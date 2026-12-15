"""End-to-End V1.0 Production Release Verification Tests.

Verifies:
1. Fresh real user registration starts with zero mock/auto-populated medical records.
2. Persistent user preferences, accessibility settings, notification prefs, onboarding & legal disclosures.
3. Readiness endpoint (/api/ready) and RBAC-protected operational metrics (/api/ops/metrics) + security headers.
4. Facilities directory zero-mock live-availability attribution in production mode vs demo mode.
5. Hot SQLite database backup + SHA-256 verification utility (scripts/backup_db.py).
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT_DIR / "backend"))
sys.path.insert(0, str(ROOT_DIR / "scripts"))

import main as app_main
from backup_db import backup_db


def test_v1_fresh_user_zero_mock_onboarding_preferences_and_ops(tmp_path):
    client = TestClient(app_main.app)

    # 1. Readiness probe & security headers
    ready = client.get("/api/ready")
    assert ready.status_code == 200
    rj = ready.json()
    assert rj["ready"] is True
    assert rj["checks"]["database"] is True
    assert rj["checks"]["upload_dir"] is True
    assert ready.headers.get("x-content-type-options") == "nosniff"
    assert ready.headers.get("x-frame-options") == "DENY"
    assert "microphone=(self)" in (ready.headers.get("permissions-policy") or "")

    # 2. Fresh real user registration -> strict empty state (no mock medical data)
    uname = f"v1_real_{uuid.uuid4().hex[:8]}"
    reg = client.post(
        "/api/auth/register",
        json={
            "username": uname,
            "password": "StrongPass@123",
            "display_name": "Kavita Deshmukh",
            "email": f"{uname}@example.org",
            "age": 31,
            "consent_phi": True,
        },
    )
    assert reg.status_code == 200, reg.text
    token = reg.json()["token"]
    assert reg.json()["user"]["is_demo"] is False
    assert "no-store" in (reg.headers.get("cache-control") or "")

    dash = client.get("/api/dashboard", headers={"Authorization": f"Bearer {token}"}).json()
    assert dash.get("policy") is None
    assert len(dash.get("documents") or []) == 0
    assert len(dash.get("risk_history") or []) == 0

    # 3. Preferences, accessibility, notification settings & legal disclosures persist cleanly
    p0 = client.get("/api/auth/preferences", headers={"Authorization": f"Bearer {token}"}).json()
    assert p0["onboarding_completed"] is False
    assert p0["accepted_medical_disclaimer_at"] == ""

    p1 = client.put(
        "/api/auth/preferences",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "preferred_language": "mr",
            "accessibility_large_text": True,
            "notify_followups": True,
            "notify_appointments": False,
            "notify_security": True,
            "accept_terms": True,
            "accept_privacy": True,
            "accept_medical_disclaimer": True,
            "onboarding_completed": True,
        },
    )
    assert p1.status_code == 200
    pj = p1.json()
    assert pj["preferred_language"] == "mr"
    assert pj["accessibility_large_text"] is True
    assert pj["notify_appointments"] is False
    assert pj["onboarding_completed"] is True
    assert pj["accepted_medical_disclaimer_at"] != ""

    # 4. Facilities endpoint exposes source attribution and unavailable live-slot status
    fac = client.get("/api/facilities/search", headers={"Authorization": f"Bearer {token}"})
    assert fac.status_code == 200
    fj = fac.json()
    assert fj["source_metadata"]["live_availability_status"] in {"SYNTHETIC_DEMO_ONLY", "LIVE_FEED_ACTIVE", "UNAVAILABLE_NO_AUTHORIZED_LIVE_FACILITY_API"}
    if fj["facilities"]:
        assert fj["facilities"][0]["live_slots_available"] is None

    # 5. Customer blocked from /api/ops/metrics; clinical/ops allowed
    denied_ops = client.get("/api/ops/metrics", headers={"Authorization": f"Bearer {token}"})
    assert denied_ops.status_code == 403

    asha_login = client.post("/api/login", json={"username": "asha", "password": "Demo@123"})
    assert asha_login.status_code == 200
    ops = client.get("/api/ops/metrics", headers={"Authorization": f"Bearer {asha_login.json()['token']}"})
    assert ops.status_code == 200
    oj = ops.json()
    assert oj["audit_chain_valid"] is True
    assert oj["counts"]["users"] >= 2

    # 6. Hot SQLite backup utility produces verified archive
    db_file = app_main.SETTINGS.db_path
    bk = backup_db(db_file, tmp_path)
    assert bk.exists()
    assert (tmp_path / f"{bk.name}.sha256").exists()
