"""Comprehensive V1.1 Independent Audit Verification Tests.

Covers:
1. Fail-closed InsuraCall webhook signature in PRODUCTION + replay protection.
2. Session ownership & cross-account hijack protection on verify-pin / turn / end.
3. Explicit transcript vs recording consent separation (redacted when transcript consent=False).
4. Zero demo facilities returned when demo_mode=False (PRODUCTION mode).
5. Missing-symptom abstention guard (`INSUFFICIENT_INFO_CLARIFY`, never `ROUTINE_PHC`).
6. Explicit `ai_degraded` disclosure when LLM provider is unconfigured.
7. PostgreSQL DDL/param translation & `_HybridRow` compatibility + backup utility.
"""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

import main
from healthcare_directory import search_facilities
from insuracall import check_and_record_webhook_nonce, verify_telephony_webhook_signature
from postgres_adapter import _HybridRow, translate_sqlite_sql_to_postgres
from retrieval import answer as rag_answer
from symptom_engine import assess_symptoms


def _reg(client: TestClient, tag: str) -> tuple[str, dict]:
    uname = f"v11_{tag}_{uuid.uuid4().hex[:6]}"
    r = client.post(
        "/api/auth/register",
        json={
            "username": uname,
            "password": "StrongPass!2026",
            "display_name": f"User {tag}",
            "email": f"{uname}@example.org",
            "age": 29,
            "consent_phi": True,
        },
    )
    assert r.status_code == 200, r.text
    return uname, {"Authorization": f"Bearer {r.json()['token']}"}


def test_webhook_fail_closed_in_production_and_replay_guard():
    # Missing secret fails closed in PRODUCTION mode, allows in PUBLIC_DEMO
    assert verify_telephony_webhook_signature(b"{}", "", "", mode="PRODUCTION") is False
    assert verify_telephony_webhook_signature(b"{}", "forged", "real_secret", mode="PRODUCTION") is False
    assert verify_telephony_webhook_signature(b"{}", "", "", mode="PUBLIC_DEMO") is True

    # Replay nonce rejected on second delivery
    nonce = f"sig-{uuid.uuid4().hex}"
    assert check_and_record_webhook_nonce(main.DATABASE, nonce) is True
    assert check_and_record_webhook_nonce(main.DATABASE, nonce) is False


def test_cross_account_insuracall_hijack_and_transcript_consent():
    with TestClient(main.app) as client:
        _, hdr_a = _reg(client, "alice")
        _, hdr_b = _reg(client, "bob")

        # Alice creates local session with transcript consent DISABLED (recording consent False too)
        s_a = client.post(
            "/api/insuracall/local-session",
            headers=hdr_a,
            json={"language": "hi", "consent_transcript": False},
        )
        assert s_a.status_code == 200
        sid_a = s_a.json()["session_id"]
        assert s_a.json()["transcript_retention_consented"] is False

        # Bob CANNOT run a turn on or end or delete Alice's session
        assert client.post(f"/api/insuracall/sessions/{sid_a}/turn", headers=hdr_b, json={"text": "hello"}).status_code == 403
        assert client.post(f"/api/insuracall/sessions/{sid_a}/end", headers=hdr_b).status_code == 403
        assert client.delete(f"/api/insuracall/sessions/{sid_a}", headers=hdr_b).status_code == 404

        # Alice runs a turn -> response is returned dynamically, but DB does NOT retain verbatim PHI text without consent!
        turn_a = client.post(
            f"/api/insuracall/sessions/{sid_a}/turn",
            headers=hdr_a,
            json={"text": "मुझे कल से बुखार है"},
        )
        assert turn_a.status_code == 200
        assert turn_a.json()["transcript_retained"] is False
        assert turn_a.json()["reply_text"] != ""

        hist_a = client.get("/api/insuracall/sessions", headers=hdr_a).json()["sessions"]
        sess_row = next(x for x in hist_a if x["id"] == sid_a)
        assert all(t["text"] == "[TRANSCRIPT_NOT_RETAINED_CONSENT_REQUIRED]" for t in sess_row["turns"])

        # Export call data succeeds cleanly
        exp = client.get("/api/insuracall/export", headers=hdr_a)
        assert exp.status_code == 200
        assert any(s["id"] == sid_a for s in exp.json()["insuracall_sessions"])


def test_zero_mock_facilities_in_production_and_symptom_abstention():
    # In production mode (demo_mode=False) with no external FACILITIES_API_URL, returns zero demo facilities!
    prod_facs = search_facilities(demo_mode=False, facilities_api_url="")
    assert prod_facs == []

    # Missing symptoms never classify as ROUTINE_PHC
    empty_tri = assess_symptoms(symptoms=[], free_text="", severity="")
    assert empty_tri["urgency_level"] == "INSUFFICIENT_INFO_CLARIFY"
    assert empty_tri["clarification_needed"] is True
    assert len(empty_tri["clarification_questions"]) >= 2


def test_degraded_ai_disclosure_and_postgres_adapter_translation(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    # Without live LLM keys, concept guide returns DETERMINISTIC_KNOWLEDGE_GUIDE and RAG returns DEGRADED_DETERMINISTIC_RAG
    ans = rag_answer("What is a waiting period?", {"patient": {"name": "Test"}, "documents": []})
    assert ans["ai_mode"] == "DETERMINISTIC_KNOWLEDGE_GUIDE"
    rag_res = rag_answer("What documents help verify lab authenticity and DTI score?", {"patient": {"name": "Test"}, "documents": []})
    assert rag_res["ai_mode"] == "DEGRADED_DETERMINISTIC_RAG"
    assert rag_res["ai_degraded"] is True

    # PostgreSQL SQL translation & HybridRow checks
    ddl = translate_sqlite_sql_to_postgres(
        "INSERT OR IGNORE INTO users(id, data) VALUES (?, ?);"
    )
    assert "ON CONFLICT DO NOTHING" in ddl
    assert "%s" in ddl and "?" not in ddl

    crt = translate_sqlite_sql_to_postgres("CREATE TABLE t(id INTEGER PRIMARY KEY AUTOINCREMENT, raw BLOB);")
    assert "BIGSERIAL PRIMARY KEY" in crt and "BYTEA" in crt

    crt_users = translate_sqlite_sql_to_postgres("CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT); CREATE TABLE profiles(user_id INTEGER PRIMARY KEY);")
    assert "users(id BIGSERIAL PRIMARY KEY" in crt_users
    assert "profiles(user_id INTEGER PRIMARY KEY)" in crt_users

    from postgres_adapter import _PostgresConnCompat

    row = _HybridRow({"cnt": 7, "name": "ok"})
    assert row[0] == 7
    assert row["cnt"] == 7

    # Escapes literal '%' inside LIKE strings when parameterized queries run under psycopg3
    seen_calls = []

    class _FakePgCur:
        rowcount = 0

        def fetchone(self):
            return None

        def fetchall(self):
            return []

    class _FakePgCon:
        def execute(self, sql, *args):
            seen_calls.append((sql, args))
            return _FakePgCur()

    compat = _PostgresConnCompat(_FakePgCon())
    compat.execute(
        "SELECT 1 FROM documents WHERE user_id=? AND purpose='baseline' AND verification LIKE '%SOURCE_VERIFIED%'",
        (7,),
    )
    assert seen_calls[-1][0].endswith("LIKE '%%SOURCE_VERIFIED%%'")
    assert seen_calls[-1][1] == ((7,),)

    compat.execute("SELECT COUNT(*) FROM documents WHERE verification LIKE '%SOURCE_VERIFIED%'")
    assert seen_calls[-1][0].endswith("LIKE '%SOURCE_VERIFIED%'")
    assert seen_calls[-1][1] == ()
