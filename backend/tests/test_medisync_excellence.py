"""Tests for MEDISYNC Competition Excellence Features:
SSE Agent Telemetry, CareTwin & CareBarrier, VoiceBack, CareLoop, Benchmarks & Feedback.
"""
from __future__ import annotations
import uuid
from fastapi.testclient import TestClient
import main


def _reg(client: TestClient, name: str = "Sunita Kale") -> dict:
    uname = f"ex_{uuid.uuid4().hex[:8]}"
    res = client.post(
        "/api/auth/register",
        json={
            "username": uname,
            "password": "StrongPass!2026",
            "display_name": name,
            "email": f"{uname}@example.com",
            "age": 32,
            "consent_phi": True,
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_agent_live_telemetry_and_sse_stream():
    with TestClient(main.app) as client:
        hdr = _reg(client)
        # SSE streaming action plan
        stream_res = client.post(
            "/api/action-plan/stream",
            headers=hdr,
            json={"trigger_source": "MANUAL", "estimated_bill": 15000, "language": "mr"},
        )
        assert stream_res.status_code == 200
        body = stream_res.text
        assert "pipeline_started" in body
        assert "agent_step_completed" in body
        assert "plan_ready" in body

        tel = client.get("/api/agents/live-telemetry", headers=hdr)
        assert tel.status_code == 200
        td = tel.json()
        assert len(td["dag_edges"]) == 7
        assert len(td["recent_traces"]) >= 1
        assert "credentials" in td["privacy_guarantee"].lower()


def test_caretwin_pathways_double_counting_and_urgency_override():
    with TestClient(main.app) as client:
        hdr = _reg(client)
        # Routine with both insurance & scheme enabled -> never double-count on same pathway
        r1 = client.post(
            "/api/caretwin/compare",
            headers=hdr,
            json={
                "estimated_treatment_cost": 25000,
                "household_budget": 5000,
                "has_active_insurance": True,
                "insurance_sum_insured": 500000,
                "scheme_likely_eligible": True,
                "urgency_level": "ROUTINE_PHC",
                "is_emergency": False,
            },
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert len(d1["pathways"]) == 5
        for p in d1["pathways"]:
            assert not (p["potential_insurance_coverage"] > 0 and p["potential_scheme_assistance"] > 0)

        # Emergency -> urgency override ranks CHC/DH #1 and disables teleconsultation
        r2 = client.post(
            "/api/caretwin/compare",
            headers=hdr,
            json={
                "estimated_treatment_cost": 25000,
                "household_budget": 200,
                "urgency_level": "EMERGENCY_IMMEDIATE",
                "is_emergency": True,
            },
        )
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["urgency_override_applied"] is True
        assert d2["pathways"][0]["id"] == "GOVT_CHC_DH"
        tele = next(p for p in d2["pathways"] if p["id"] == "TELECONSULTATION")
        assert tele["clinically_appropriate"] is False


def test_voiceback_careloop_benchmarks_and_honest_feedback():
    with TestClient(main.app) as client:
        hdr = _reg(client)

        # VoiceBack teach-back prompt & verification
        vp = client.post("/api/voiceback/prompt", headers=hdr, json={"language": "hi", "recommended_facility": "Mulshi PHC"})
        assert vp.status_code == 200
        vv = client.post(
            "/api/voiceback/verify",
            headers=hdr,
            json={
                "language": "hi",
                "recommended_facility": "Mulshi PHC",
                "prompt_text": vp.json()["prompt_text"],
                "user_response": "मुझे PHC अस्पताल जाना है और सीने में दर्द होने पर 108 कॉल करना है और रिपोर्ट साथ ले जाना है",
            },
        )
        assert vv.status_code == 200
        assert vv.json()["comprehension_status"] == "UNDERSTOOD_CONFIRMED"

        # CareLoop check-in + offline batch sync
        cl = client.post(
            "/api/careloop/checkin",
            headers=hdr,
            json={"title": "PHC Hemoglobin Followup", "status": "OPEN", "next_action": "Repeat Hb in 2 weeks"},
        )
        assert cl.status_code == 200
        cl_list = client.get("/api/careloop", headers=hdr)
        assert cl_list.status_code == 200
        assert len(cl_list.json()["careloop_events"]) >= 1

        # Benchmarks & PDF
        bm = client.get("/api/benchmarks/latest", headers=hdr)
        assert bm.status_code == 200
        assert bm.json()["red_flag_screening"]["accuracy_pct"] == 100.0
        bm_pdf = client.get("/api/benchmarks/pdf", headers=hdr)
        assert bm_pdf.status_code == 200 and bm_pdf.content.startswith(b"%PDF")

        # Feedback: awaiting external review status preserved honestly & questionnaire PDF works
        fb_list = client.get("/api/feedback", headers=hdr)
        assert fb_list.status_code == 200
        assert fb_list.json()["external_review_status"] == "Awaiting external review"

        fb_post = client.post(
            "/api/feedback",
            headers=hdr,
            json={
                "reviewer_label": "Internal QA Test",
                "consent_recorded": True,
                "is_external_clinical_reviewer": False,
                "ratings": {"workflow_usefulness": 5, "patient_safety": 5},
                "suggestions": "Keep regional voice prompts concise.",
            },
        )
        assert fb_post.status_code == 200
        assert fb_post.json()["feedback"]["verification_status"] == "INTERNAL_OR_DEMO_REVIEW_AWAITING_EXTERNAL_VALIDATION"
        assert client.get("/api/feedback", headers=hdr).json()["external_review_status"] == "Awaiting external review"

        q_pdf = client.get("/api/feedback/questionnaire-pdf", headers=hdr)
        assert q_pdf.status_code == 200 and q_pdf.content.startswith(b"%PDF")
