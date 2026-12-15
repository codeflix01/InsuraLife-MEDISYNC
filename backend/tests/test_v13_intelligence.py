"""V1.3 Ultimate AI Intelligence, Multi-Stage Validation, RAG & Cross-Channel Continuity Tests."""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

import main
from knowledge_registry import KNOWLEDGE_SOURCE_REGISTRY, fetch_live_authorized_health_update
from medical_rag import get_medical_index
from report_explainer import explain_medical_report
from response_validator import (
    detect_configured_llm_provider,
    format_for_voice,
    run_validated_medical_intelligence,
)
from retrieval import answer as rag_answer


def _reg_user(client: TestClient, tag: str) -> tuple[str, dict]:
    uname = f"v13_{tag}_{uuid.uuid4().hex[:6]}"
    r = client.post(
        "/api/auth/register",
        json={
            "username": uname,
            "password": "StrongPass!2026",
            "display_name": f"User {tag}",
            "email": f"{uname}@example.org",
            "age": 34,
            "consent_phi": True,
        },
    )
    assert r.status_code == 200, r.text
    return uname, {"Authorization": f"Bearer {r.json()['token']}"}


def test_medical_rag_covers_diverse_domains_and_query_expansion():
    idx = get_medical_index()
    assert idx.meta["chunk_count"] >= 25
    assert idx.meta["files_indexed"] >= 10

    # Typo + Hinglish query expansion ("sugar" / "piliya" / "khoon ki kami" / "dengu")
    q1 = idx.retrieve("piliya and elevated sgpt liver test", k=4)
    assert q1["results"], "Should retrieve hepatic/jaundice guidance via piliya synonym expansion"
    assert "hepatic" in q1["domains"]

    q2 = idx.retrieve("sugar hba1c diabetes control target", k=4)
    assert q2["results"]
    assert "diabetes" in q2["domains"]

    q3 = idx.retrieve("khoon ki kami hemoglobin anemia in pregnancy", k=4)
    assert q3["results"]
    assert any(d in q3["domains"] for d in ("maternal_women", "diagnostics_lab"))

    q4 = idx.retrieve("dengu low platelets nsaid aspirin warning", k=4)
    assert q4["results"]
    assert "infectious" in q4["domains"]


def test_insufficient_evidence_abstains_honestly_without_fabrication():
    res = rag_answer(
        "Explain Martian xenobiological cellular telemetry markers for zero-gravity spleen?",
        {"patient": {"name": "Test"}, "documents": []},
        language="en",
    )
    assert res.get("evidence_sufficiency") == "INSUFFICIENT_ABSTAIN"
    assert res["sources"] == []
    assert "sufficient verified" in res["answer"].lower() or "insufficient" in res["answer"].lower()


def test_imaging_limitation_note_and_no_unverified_radiology_diagnosis():
    res = rag_answer(
        "Can you read my chest X-ray and MRI film and give final diagnosis?",
        {"patient": {"name": "Test"}, "documents": []},
        language="en",
    )
    ans_low = res["answer"].lower()
    assert "radiologist" in ans_low or "cannot independently diagnose" in ans_low
    assert "not a doctor" in ans_low or "professional" in ans_low


def test_report_explainer_supports_all_11_languages_and_imaging_boundary():
    sample_doc = {
        "id": "doc-xray-1",
        "name": "chest_xray_report.pdf",
        "filename": "chest_xray_report.pdf",
        "verification": {
            "metadata": {"report_type": "RADIOLOGY_XRAY_TEXT", "primary_report_date": "2026-04-01"},
            "extracted_fields": [],
            "dti": {"dti_score": 0.55},
            "offline_verification": {"passed": True},
            "extraction_confidence": 0.85,
            "status": "SOURCE_UNVERIFIED",
        },
    }
    for code in ("en", "hi", "mr", "ta", "te", "kn", "ml", "gu", "bn", "pa", "or"):
        out = explain_medical_report(sample_doc, language=code)
        assert out["language"] == code
        assert out["imaging_limitation_note"], f"Expected imaging limitation note for {code}"


def test_voice_mode_strips_urls_and_preserves_emergency_numbers():
    raw = (
        "Check https://nha.gov.in/pmjay for details. **Summary**: Fever needs rest. "
        "Drink clean water and ORS regularly. Watch out carefully. "
        "Call 112 or 108 immediately if severe chest pain or breathing trouble occurs."
    )
    spoken = format_for_voice(raw, lang="en", detailed=False)
    assert "https://" not in spoken
    assert "**" not in spoken
    assert "112" in spoken or "108" in spoken


def test_knowledge_registry_integrity_and_live_fetch_default_disabled(monkeypatch):
    assert len(KNOWLEDGE_SOURCE_REGISTRY) >= 8
    for src in KNOWLEDGE_SOURCE_REGISTRY:
        assert src["source_url"].startswith("https://")
        assert src["last_verified_date"]
    monkeypatch.delenv("LIVE_KNOWLEDGE_FETCH", raising=False)
    live = fetch_live_authorized_health_update("dengue")
    assert live["status"] == "DISABLED_OFFLINE_DEFAULT"
    prov = detect_configured_llm_provider()
    assert "configured" in prov


def test_cross_channel_chat_history_and_11_languages_endpoint():
    with TestClient(main.app) as client:
        _, hdr = _reg_user(client, "crosschan")
        r1 = client.post(
            "/api/chat",
            headers=hdr,
            json={"question": "What does HbA1c test measure?", "language": "te"},
        )
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        assert d1["language"] == "te"
        assert d1["conversation_id"]
        assert d1["sources"], "Should cite laboratory reference source"

        r2 = client.post(
            "/api/chat",
            headers=hdr,
            json={
                "question": "Should I take insulin dose adjustment on my own?",
                "conversation_id": d1["conversation_id"],
                "language": "en",
            },
        )
        assert r2.status_code == 200, r2.text
        ans2 = r2.json()["answer"].lower()
        assert "not a doctor" in ans2 or "qualified clinician" in ans2 or "doctor" in ans2


def test_maternal_hindi_nutrition_grounded_and_account_deletion_compliance():
    from response_validator import get_llm_availability_summary

    avail = get_llm_availability_summary()
    assert "in_cooldown" in avail and "requests_total" in avail

    with TestClient(main.app) as client:
        uname, hdr = _reg_user(client, "delcheck")
        # Hindi pregnancy iron/folic-acid nutrition must retrieve grounded maternal KB instead of abstaining
        rm = client.post(
            "/api/chat",
            headers=hdr,
            json={
                "question": "गर्भावस्था में आयरन और फोलिक एसिड की गोली लेने का सही समय और खाने-पीने की सावधानियां क्या हैं?",
                "language": "hi",
            },
        )
        assert rm.status_code == 200, rm.text
        md = rm.json()
        assert md.get("evidence_sufficiency") != "INSUFFICIENT_ABSTAIN"
        assert md.get("sources"), "Maternal pregnancy IFA nutrition query should cite verified MoHFW/WHO KB"

        # Verify self-service account deletion rejects bad confirm / wrong password, then succeeds cleanly
        bad_conf = client.post("/api/auth/delete-account", headers=hdr, json={"password": "StrongPass!2026", "confirm_text": "NO"})
        assert bad_conf.status_code == 400
        bad_pw = client.post("/api/auth/delete-account", headers=hdr, json={"password": "WrongPassword", "confirm_text": "DELETE"})
        assert bad_pw.status_code == 401
        ok_del = client.post("/api/auth/delete-account", headers=hdr, json={"password": "StrongPass!2026", "confirm_text": "DELETE"})
        assert ok_del.status_code == 200 and ok_del.json()["account_deleted"] is True

        # Confirm login fails cleanly and audit chain remains valid
        relog = client.post("/api/login", json={"username": uname, "password": "StrongPass!2026"})
        assert relog.status_code == 401
        assert main.DATABASE.verify_audit_chain()["valid"] is True
