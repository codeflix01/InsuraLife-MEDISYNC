"""Comprehensive E2E, RBAC, Security & Benchmark Tests for InsuraLife MEDISYNC."""
from __future__ import annotations
from io import BytesIO
import time
import uuid

import fitz
from fastapi.testclient import TestClient

import main
from symptom_engine import assess_symptoms, screen_emergency_red_flags


def _register_user(client: TestClient, name: str = "Ramesh Patil", age: int = 34) -> tuple[str, dict]:
    uname = f"med_{uuid.uuid4().hex[:8]}"
    res = client.post(
        "/api/auth/register",
        json={
            "username": uname,
            "password": "StrongPass!2026",
            "display_name": name,
            "email": f"{uname}@example.com",
            "age": age,
            "consent_phi": True,
        },
    )
    assert res.status_code == 200, res.text
    tok = res.json()["token"]
    return tok, {"Authorization": f"Bearer {tok}"}


def _login_demo(client: TestClient, username: str) -> dict:
    res = client.post("/api/login", json={"username": username, "password": "Demo@123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _make_lab_pdf(rows: list[tuple[str, str, str, str]], header_lines: list[str]) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    y = 50
    for ln in header_lines:
        page.insert_text((45, y), ln, fontsize=10)
        y += 16
    y += 10
    page.insert_text((45, y), "Test Description", fontsize=9)
    page.insert_text((250, y), "Observed Value", fontsize=9)
    page.insert_text((345, y), "Unit", fontsize=9)
    page.insert_text((435, y), "Reference Interval", fontsize=9)
    y += 16
    for test, val, unit, ref in rows:
        page.insert_text((45, y), test, fontsize=9)
        page.insert_text((250, y), val, fontsize=9)
        page.insert_text((345, y), unit, fontsize=9)
        page.insert_text((435, y), ref, fontsize=9)
        y += 16
    buf = BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def test_deterministic_red_flag_screening_all_languages():
    cases = [
        ("severe chest pain radiating to left arm", None, True),
        ("सीने में तेज दर्द और सांस लेने में तकलीफ", None, True),
        ("छातीत दुखत आहे", None, True),
        ("நெஞ்சு வலி மற்றும் மூச்சு திணறல்", None, True),
        ("mild seasonal cough for 1 day", {"spo2": 98}, False),
        ("mild headache", {"spo2": 85}, True),
        ("dizzy", {"systolic_bp": 188}, True),
    ]
    for text, vitals, expected in cases:
        flags = screen_emergency_red_flags(text, vitals=vitals)
        assert bool(flags) is expected, (text, vitals, flags)


def test_use_case_1_multilingual_voice_and_symptom_triage():
    with TestClient(main.app) as client:
        _, hdr = _register_user(client, "Savita Deshmukh")

        # Marathi voice/chat query + navigation intent
        r_mr = client.post("/api/chat", headers=hdr, json={"question": "माझे आरोग्य पासपोर्ट उघडा", "language": "mr"})
        assert r_mr.status_code == 200, r_mr.text
        assert r_mr.json()["language"] == "mr"
        assert r_mr.json()["navigation_action"]["target_view"] == "passport"

        # Hindi emergency red flag in chat triggers emergency screening
        r_hi = client.post("/api/chat", headers=hdr, json={"question": "मुझे सीने में तेज दर्द हो रहा है", "language": "hi"})
        assert r_hi.status_code == 200, r_hi.text
        assert r_hi.json().get("emergency_alert") is True
        assert "108" in r_hi.json()["answer"]

        # Tamil greeting
        r_ta = client.post("/api/chat", headers=hdr, json={"question": "வணக்கம்", "language": "ta"})
        assert r_ta.status_code == 200, r_ta.text
        assert r_ta.json()["language"] == "ta"

        # Structured symptom assessment + auto action plan
        sym = client.post(
            "/api/symptoms/assess",
            headers=hdr,
            json={
                "symptoms": ["Fever", "Cough"],
                "free_text": "High fever since 3 days",
                "duration": "3 days",
                "severity": "MODERATE",
                "vitals": {"temperature_f": 101.8, "spo2": 97},
                "language": "hi",
                "auto_generate_action_plan": True,
            },
        )
        assert sym.status_code == 200, sym.text
        body = sym.json()
        assert body["assessment"]["is_emergency"] is False
        assert body["assessment"]["urgency_level"] in {"PRIORITY_24_48H", "URGENT_TODAY"}
        assert body["action_plan"]["plan"]["agent_trace"]["status"] == "COMPLETED"
        assert len(body["action_plan"]["plan"]["agent_trace"]["steps"]) == 8


def test_use_case_2_report_upload_explainer_and_pdf():
    with TestClient(main.app) as client:
        _, hdr = _register_user(client, "Ramesh Patil")
        pdf1 = _make_lab_pdf(
            rows=[
                ("Haemoglobin (Hb)", "10.2", "g/dL", "13.0 - 17.0"),
                ("Fasting Blood Glucose", "142", "mg/dL", "70 - 100"),
                ("Serum Creatinine", "0.9", "mg/dL", "0.7 - 1.3"),
            ],
            header_lines=[
                "Sahyadri Rural Diagnostic Centre",
                "Patient Name: Ramesh Patil",
                "Date: 10-Nov-2026",
                "Lab ID: SRD-10293",
                "Tab. Metformin 500mg OD after food",
            ],
        )
        up1 = client.post("/api/reports/upload", headers=hdr, data={"purpose": "baseline"}, files={"file": ("cbc_ramesh.pdf", pdf1, "application/pdf")})
        assert up1.status_code == 200, up1.text
        doc_id = up1.json()["document_id"]

        # AI Medical Report Explainer in Marathi
        expl = client.get(f"/api/reports/{doc_id}/explain?language=mr", headers=hdr)
        assert expl.status_code == 200, expl.text
        ed = expl.json()
        assert ed["parameters_count"] >= 2
        assert ed["out_of_range_count"] >= 1
        assert ed["document_authenticity_status"] == "SOURCE_UNVERIFIED"
        assert "fake" in ed["authenticity_distinction_note"].lower()
        assert ed["doctor_questions"]

        # Download PDF summary
        pdf_res = client.get(f"/api/reports/{doc_id}/explain/pdf?language=en", headers=hdr)
        assert pdf_res.status_code == 200
        assert pdf_res.headers["content-type"] == "application/pdf"
        assert pdf_res.content.startswith(b"%PDF")


def test_use_case_3_family_isolation_expenses_and_govt_schemes():
    with TestClient(main.app) as client:
        _, hdr_a = _register_user(client, "Meena Kumari")
        _, hdr_b = _register_user(client, "Other User")

        # Minor without guardian authorization rejected
        bad_minor = client.post(
            "/api/family/members",
            headers=hdr_a,
            json={"full_name": "Child Raju", "relationship": "Child", "age": 8, "guardian_confirmed": False, "consent_confirmed": True},
        )
        assert bad_minor.status_code == 400

        # Valid minor with guardian authorization
        ok_minor = client.post(
            "/api/family/members",
            headers=hdr_a,
            json={"full_name": "Child Raju", "relationship": "Child", "age": 8, "blood_group": "O+", "guardian_confirmed": True, "consent_confirmed": True},
        )
        assert ok_minor.status_code == 200, ok_minor.text

        # User B cannot see User A's family members
        fam_b = client.get("/api/family/overview", headers=hdr_b).json()
        assert len(fam_b["members"]) == 0

        # Expense tracking + affordability summary
        ex = client.post(
            "/api/expenses",
            headers=hdr_a,
            json={"category": "MEDICINES", "title": "Jan Aushadhi generics", "amount": 1200, "insurance_covered": 0, "scheme_covered": 400},
        )
        assert ex.status_code == 200
        assert ex.json()["expense"]["out_of_pocket"] == 800.0

        aff = client.get("/api/affordability/summary", headers=hdr_a)
        assert aff.status_code == 200
        assert aff.json()["total_oop_spent"] == 800.0

        # Government schemes assessment (Maharashtra + low income)
        sch = client.post(
            "/api/schemes/assess",
            headers=hdr_a,
            json={"state": "Maharashtra", "annual_income": 150000, "has_ration_card": True, "language": "mr"},
        )
        assert sch.status_code == 200
        ids = {s["id"] for s in sch.json()["schemes"]}
        assert "PMJAY" in ids and "MJPJAY" in ids and "JANAUSHADHI" in ids


def test_use_case_4_health_passport_qr_sharing_and_revocation():
    with TestClient(main.app) as client:
        _, hdr = _register_user(client, "Kavita Jadhav")

        up_pp = client.put(
            "/api/passport",
            headers=hdr,
            json={
                "blood_group": "B+",
                "allergies": ["Penicillin"],
                "chronic_conditions": ["Hypertension"],
                "emergency_contacts": [{"name": "Suresh Jadhav", "phone": "+91 9822011223"}],
                "village_or_town": "Paud",
                "district": "Pune",
                "state": "Maharashtra",
            },
        )
        assert up_pp.status_code == 200
        assert up_pp.json()["patient"]["blood_group"] == "B+"

        # Generate QR token -> QR payload is opaque token only, no PHI
        sh = client.post("/api/passport/share-token", headers=hdr, json={"recipient_label": "PHC Doctor", "expires_hours": 12})
        assert sh.status_code == 200
        tok = sh.json()["share_token"]
        tid = sh.json()["token_id"]
        assert "Penicillin" not in sh.json()["share_path"]
        assert sh.json()["qr_png_data_url"].startswith("data:image/png;base64,")

        # Shared endpoint works before revocation
        shared = client.get(f"/api/passport/shared/{tok}")
        assert shared.status_code == 200
        assert shared.json()["allergies"] == ["Penicillin"]

        # Revoke immediately blocks access
        rev = client.post(f"/api/passport/share-token/{tid}/revoke", headers=hdr)
        assert rev.status_code == 200
        blocked = client.get(f"/api/passport/shared/{tok}")
        assert blocked.status_code == 403

        # Emergency SOS returns verified 108/112 helplines & nearest facilities
        sos = client.post("/api/emergency/sos", headers=hdr, json={"location_lat": 18.51, "location_lng": 73.62, "location_consent": True})
        assert sos.status_code == 200
        assert any(h["number"] == "108" for h in sos.json()["verified_helplines"])
        assert len(sos.json()["nearest_facilities"]) >= 1


def test_use_case_5_asha_doctor_appointment_offline_sync_and_action_plan_pdf():
    with TestClient(main.app) as client:
        _, hdr_pat = _register_user(client, "Anita Pawar")
        hdr_asha = _login_demo(client, "asha")
        hdr_doc = _login_demo(client, "doctor")

        # RBAC: customer cannot access ASHA or Doctor portals
        assert client.get("/api/asha/dashboard", headers=hdr_pat).status_code == 403
        assert client.get("/api/doctor/queue", headers=hdr_pat).status_code == 403

        # ASHA registers consent-based household + offline batch sync visit
        hh = client.post(
            "/api/asha/households",
            headers=hdr_asha,
            json={
                "head_name": "Pawar Family",
                "village_or_ward": "Kolvan",
                "block_district": "Mulshi, Pune",
                "consent_recorded": True,
                "maternal_child_flag": True,
                "risk_priority": "HIGH",
            },
        )
        assert hh.status_code == 200, hh.text
        hh_id = hh.json()["household"]["id"]

        sync_res = client.post(
            "/api/sync/batch",
            headers=hdr_asha,
            json={
                "items": [
                    {
                        "type": "asha_visit",
                        "offline_client_id": f"off-{uuid.uuid4().hex[:8]}",
                        "household_id": hh_id,
                        "visit_type": "MATERNAL",
                        "symptoms_notes": "ANC checkup completed offline",
                        "referral_needed": True,
                        "referral_facility": "Baramati CHC",
                    }
                ]
            },
        )
        assert sync_res.status_code == 200
        assert sync_res.json()["synced"][0]["status"] == "SYNCED"

        # Patient requests appointment -> Doctor confirms
        appt = client.post(
            "/api/appointments",
            headers=hdr_pat,
            json={
                "facility_id": "FAC-MH-PHC-01",
                "facility_name": "Mulshi Rural Primary Health Centre (PHC)",
                "requested_date": "2026-12-20",
                "reason": "Fever & follow-up",
            },
        )
        assert appt.status_code == 200
        aid = appt.json()["appointment"]["id"]
        assert appt.json()["appointment"]["status"] == "REQUESTED"

        conf = client.patch(f"/api/appointments/{aid}", headers=hdr_doc, json={"status": "CONFIRMED", "notes": "OPD slot confirmed"})
        assert conf.status_code == 200
        assert conf.json()["appointment"]["status"] == "CONFIRMED"

        # Generate Unified Healthcare Action Plan + Edit + PDF Export
        t0 = time.perf_counter()
        ap = client.post("/api/action-plan/generate", headers=hdr_pat, json={"trigger_source": "MANUAL", "estimated_bill": 18000, "language": "en"})
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        assert ap.status_code == 200, ap.text
        plan_id = ap.json()["id"]
        assert latency_ms < 5000
        assert len(ap.json()["plan"]["agent_trace"]["steps"]) == 8

        patch_ap = client.patch(f"/api/action-plan/{plan_id}", headers=hdr_pat, json={"patient_notes": "Ask about generic medicines"})
        assert patch_ap.status_code == 200

        pdf_ap = client.get(f"/api/action-plan/{plan_id}/pdf", headers=hdr_pat)
        assert pdf_ap.status_code == 200
        assert pdf_ap.content.startswith(b"%PDF")

        # Audit chain integrity remains valid
        assert main.DATABASE.verify_audit_chain()["valid"] is True
