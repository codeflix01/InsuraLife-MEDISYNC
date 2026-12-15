"""InsuraLife MEDISYNC — Complete Rural Healthcare Ecosystem FastAPI Router."""
from __future__ import annotations
import base64
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import json
import secrets
import uuid
from typing import Any

from pathlib import Path
import qrcode
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from db import check_password, now_iso
from gov_schemes import assess_government_schemes
from healthcare_directory import VERIFIED_EMERGENCY_NUMBERS, search_facilities
from insuramap import (
    FACILITY_CATEGORIES,
    build_external_maps_search_url,
    discover_healthcare_facilities,
    get_place_details,
    get_quota_snapshot,
)
from medisync_agents import MedisyncCoordinator, generate_action_plan_pdf
from report_explainer import explain_medical_report, generate_medical_explainer_pdf
from retrieval import detect_voice_navigation_intent
from symptom_engine import assess_symptoms


# -------------------------- Pydantic Request Models --------------------------

class EmergencySosBody(BaseModel):
    location_lat: float | None = None
    location_lng: float | None = None
    location_consent: bool = False


class DeleteAccountBody(BaseModel):
    password: str = Field(min_length=1, max_length=200)
    confirm_text: str = Field(min_length=1, max_length=32)


class InsuraMapDiscoverBody(BaseModel):
    lat: float | None = None
    lng: float | None = None
    location_query: str = Field(default="", max_length=160)
    query_text: str = Field(default="", max_length=160)
    category: str = Field(default="all", max_length=40)
    radius_m: int = Field(default=10000, ge=1000, le=50000)
    is_emergency: bool = False
    include_routes: bool = True
    consent_location: bool = False


class SaveFacilityBody(BaseModel):
    place_id: str = Field(min_length=2, max_length=180)
    facility_name: str = Field(min_length=2, max_length=200)
    category: str = Field(default="hospital", max_length=50)
    google_maps_uri: str = Field(default="", max_length=400)
    phone: str = Field(default="", max_length=60)
    notes: str = Field(default="", max_length=300)


class SymptomAssessBody(BaseModel):
    symptoms: list[str] = Field(default_factory=list)
    free_text: str = Field(default="", max_length=1500)
    duration: str = Field(default="", max_length=80)
    severity: str = Field(default="", pattern=r"^(|MILD|MODERATE|SEVERE)$")
    medical_history: list[str] = Field(default_factory=list)
    vitals: dict[str, Any] = Field(default_factory=dict)
    dependent_id: str = Field(default="", max_length=80)
    language: str = Field(default="en", pattern=r"^(en|hi|mr|ta|te|kn|ml|gu|bn|pa|or)$")
    auto_generate_action_plan: bool = False


class PassportProfileUpdateBody(BaseModel):
    blood_group: str = Field(default="", max_length=12)
    allergies: list[str] = Field(default_factory=list)
    chronic_conditions: list[str] = Field(default_factory=list)
    vaccinations: list[dict[str, Any]] = Field(default_factory=list)
    emergency_contacts: list[dict[str, Any]] = Field(default_factory=list)
    preferred_language: str = Field(default="en", pattern=r"^(en|hi|mr|ta)$")
    village_or_town: str = Field(default="", max_length=80)
    district: str = Field(default="", max_length=80)
    state: str = Field(default="", max_length=80)
    abha_address_ref: str = Field(default="", max_length=80)
    consent_share_default: bool = False


class TimelineEventCreateBody(BaseModel):
    event_type: str = Field(pattern=r"^(VISIT|PRESCRIPTION|VACCINATION|LAB_REPORT|SYMPTOM|REFERRAL|FOLLOWUP)$")
    title: str = Field(min_length=2, max_length=160)
    facility_name: str = Field(default="", max_length=140)
    doctor_name: str = Field(default="", max_length=100)
    notes: str = Field(default="", max_length=800)
    event_date: str = Field(min_length=4, max_length=32)
    follow_up_date: str = Field(default="", max_length=32)
    dependent_id: str = Field(default="", max_length=80)


class TimelineReminderPatchBody(BaseModel):
    reminder_status: str = Field(pattern=r"^(NONE|PENDING|COMPLETED|DISMISSED)$")


class PassportShareTokenBody(BaseModel):
    recipient_label: str = Field(default="Consulting Doctor / PHC", max_length=120)
    expires_hours: int = Field(default=24, ge=1, le=168)
    include_reports: bool = True
    include_timeline: bool = True
    include_emergency: bool = True


class FamilyMemberBody(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    relationship: str = Field(min_length=2, max_length=40)
    dob: str = Field(default="", max_length=20)
    age: int = Field(default=0, ge=0, le=120)
    blood_group: str = Field(default="", max_length=12)
    allergies: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    emergency_contact: str = Field(default="", max_length=40)
    caregiver_can_view: bool = True
    caregiver_can_upload: bool = True
    guardian_confirmed: bool = True
    consent_confirmed: bool = True


class ExpenseCreateBody(BaseModel):
    category: str = Field(default="CONSULTATION", pattern=r"^(CONSULTATION|MEDICINES|DIAGNOSTICS|HOSPITALIZATION|TRANSPORT|OTHER)$")
    title: str = Field(min_length=2, max_length=160)
    facility_name: str = Field(default="", max_length=140)
    amount: float = Field(gt=0, le=50000000)
    insurance_covered: float = Field(default=0, ge=0, le=50000000)
    scheme_covered: float = Field(default=0, ge=0, le=50000000)
    expense_date: str = Field(default="", max_length=32)
    dependent_id: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=400)


class SchemeAssessBody(BaseModel):
    state: str = Field(default="", max_length=80)
    annual_income: int | None = Field(default=None, ge=0, le=50000000)
    has_ration_card: bool | None = None
    is_pregnant_or_infant: bool = False
    age: int | None = Field(default=None, ge=0, le=120)
    query: str = Field(default="", max_length=200)
    language: str = Field(default="en", pattern=r"^(en|hi|mr|ta)$")


class AppointmentCreateBody(BaseModel):
    facility_id: str = Field(default="", max_length=60)
    facility_name: str = Field(min_length=2, max_length=160)
    doctor_name: str = Field(default="", max_length=120)
    specialty: str = Field(default="General Medicine", max_length=80)
    requested_date: str = Field(min_length=4, max_length=32)
    preferred_slot: str = Field(default="Morning", max_length=40)
    reason: str = Field(default="", max_length=500)
    dependent_id: str = Field(default="", max_length=80)
    share_passport_token_id: str = Field(default="", max_length=80)


class AppointmentPatchBody(BaseModel):
    status: str = Field(pattern=r"^(REQUESTED|CONFIRMED|COMPLETED|CANCELLED)$")
    notes: str = Field(default="", max_length=500)


class AshaHouseholdBody(BaseModel):
    head_name: str = Field(min_length=2, max_length=120)
    village_or_ward: str = Field(min_length=2, max_length=120)
    block_district: str = Field(min_length=2, max_length=120)
    phone: str = Field(default="", max_length=24)
    consent_recorded: bool = True
    consent_note: str = Field(default="Verbal/written household consent recorded", max_length=240)
    maternal_child_flag: bool = False
    maternal_child_notes: str = Field(default="", max_length=400)
    risk_priority: str = Field(default="ROUTINE", pattern=r"^(HIGH|MEDIUM|ROUTINE)$")
    next_followup_date: str = Field(default="", max_length=32)
    notes: str = Field(default="", max_length=500)


class AshaVisitBody(BaseModel):
    household_id: str = Field(min_length=4, max_length=80)
    visit_type: str = Field(default="GENERAL", pattern=r"^(MATERNAL|CHILD|NCD|FOLLOWUP|REFERRAL|GENERAL)$")
    vitals: dict[str, Any] = Field(default_factory=dict)
    symptoms_notes: str = Field(default="", max_length=600)
    referral_needed: bool = False
    referral_facility: str = Field(default="", max_length=160)
    visit_date: str = Field(default="", max_length=32)
    offline_client_id: str = Field(default="", max_length=80)


class ReferralPatchBody(BaseModel):
    status: str = Field(pattern=r"^(PENDING|ACCEPTED|COMPLETED|CANCELLED)$")
    doctor_notes: str = Field(default="", max_length=500)


class EmergencySosBody(BaseModel):
    location_lat: float | None = None
    location_lng: float | None = None
    location_consent: bool = False


class DeleteAccountBody(BaseModel):
    password: str = Field(min_length=1, max_length=200)
    confirm_text: str = Field(min_length=1, max_length=32)


class ActionPlanGenerateBody(BaseModel):
    trigger_source: str = Field(default="MANUAL", pattern=r"^(VOICE|SYMPTOM|REPORT|MANUAL)$")
    symptom_assessment_id: str | None = None
    document_id: str | None = None
    estimated_bill: int = Field(default=25000, ge=500, le=50000000)
    language: str = Field(default="en", pattern=r"^(en|hi|mr|ta)$")


class ActionPlanPatchBody(BaseModel):
    patient_notes: str = Field(default="", max_length=1200)
    selected_facility: str = Field(default="", max_length=160)
    custom_questions: list[str] = Field(default_factory=list)


class OfflineSyncBatchBody(BaseModel):
    items: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


class DoctorTokenLookupBody(BaseModel):
    share_token: str = Field(min_length=8, max_length=200)


class VoiceNavigateBody(BaseModel):
    utterance: str = Field(min_length=1, max_length=400)


class UserPreferencesBody(BaseModel):
    preferred_language: str | None = Field(default=None, pattern=r"^(en|hi|mr|ta)$")
    accessibility_large_text: bool | None = None
    accessibility_high_contrast: bool | None = None
    notify_followups: bool | None = None
    notify_appointments: bool | None = None
    notify_security: bool | None = None
    accept_terms: bool = False
    accept_privacy: bool = False
    accept_medical_disclaimer: bool = False
    onboarding_completed: bool | None = None


# -------------------------- Router Factory --------------------------

def build_medisync_router(database, orchestrator, user_from_token) -> APIRouter:
    router = APIRouter()
    coordinator = MedisyncCoordinator(database, orchestrator)

    def _require_role(allowed: set[str]):
        def _dep(user: dict = Depends(user_from_token)) -> dict:
            if user["role"] not in allowed:
                raise HTTPException(403, f"Access restricted to roles: {', '.join(sorted(allowed))}")
            return user
        return _dep

    require_patient = _require_role({"customer"})
    require_asha = _require_role({"asha", "doctor"})
    require_doctor = _require_role({"doctor"})
    require_clinical = _require_role({"customer", "asha", "doctor"})

    def _build_passport_payload(con, uid: int) -> dict:
        u = con.execute("SELECT id, username, display_name, patient_id, age, email FROM users WHERE id=?", (uid,)).fetchone()
        prof = database.get_or_init_profile(con, uid)
        pp = con.execute("SELECT * FROM health_passport_profiles WHERE user_id=?", (uid,)).fetchone()
        if not pp:
            ts = now_iso()
            con.execute(
                "INSERT OR IGNORE INTO health_passport_profiles(user_id, preferred_language, state, district, updated_at) VALUES(?,?,?,?,?)",
                (uid, "en", prof.get("state", ""), prof.get("city", ""), ts),
            )
            pp = con.execute("SELECT * FROM health_passport_profiles WHERE user_id=?", (uid,)).fetchone()
        pp_d = dict(pp)
        timeline = [
            {**dict(r), "metadata": json.loads(r["metadata_json"] or "{}")}
            for r in con.execute("SELECT * FROM medical_timeline_events WHERE user_id=? ORDER BY event_date DESC, created_at DESC LIMIT 60", (uid,)).fetchall()
        ]
        docs = [
            {
                "id": r["id"],
                "filename": r["filename"],
                "purpose": r["purpose"],
                "uploaded_at": r["uploaded_at"],
                "verification_status": json.loads(r["verification"] or "{}").get("status"),
                "dti_score": (json.loads(r["verification"] or "{}").get("dti") or {}).get("dti_score"),
                "offline_passed": bool((json.loads(r["verification"] or "{}").get("offline_verification") or {}).get("passed")),
            }
            for r in con.execute("SELECT id, filename, purpose, uploaded_at, verification FROM documents WHERE user_id=? ORDER BY uploaded_at DESC LIMIT 20", (uid,)).fetchall()
        ]
        tokens = [
            dict(r)
            for r in con.execute("SELECT id, recipient_label, scope_json, expires_at, revoked_at, access_count, last_accessed_at, created_at FROM passport_share_tokens WHERE user_id=? ORDER BY created_at DESC LIMIT 15", (uid,)).fetchall()
        ]
        appts = [
            dict(r)
            for r in con.execute("SELECT * FROM appointments WHERE user_id=? ORDER BY requested_date DESC LIMIT 15", (uid,)).fetchall()
        ]
        return {
            "patient": {
                "id": u["id"],
                "name": u["display_name"],
                "patient_id": u["patient_id"],
                "age": u["age"],
                "city": prof.get("city", ""),
                "state": pp_d.get("state") or prof.get("state", ""),
                "village_or_town": pp_d.get("village_or_town", ""),
                "district": pp_d.get("district", ""),
                "blood_group": pp_d.get("blood_group", ""),
                "preferred_language": pp_d.get("preferred_language", "en"),
                "abha_address_ref": pp_d.get("abha_address_ref", ""),
            },
            "allergies": json.loads(pp_d.get("allergies_json") or "[]"),
            "chronic_conditions": json.loads(pp_d.get("chronic_conditions_json") or "[]"),
            "vaccinations": json.loads(pp_d.get("vaccinations_json") or "[]"),
            "emergency_contacts": json.loads(pp_d.get("emergency_contacts_json") or "[]"),
            "consent_share_default": bool(pp_d.get("consent_share_default")),
            "timeline": timeline,
            "documents": docs,
            "appointments": appts,
            "share_tokens": tokens,
            "privacy_note": "QR sharing tokens contain an opaque time-limited reference only; private medical data is never embedded inside the QR payload.",
        }

    # --- 1. Voice Capabilities & Navigation ---
    @router.get("/api/voice/capabilities")
    def voice_capabilities(user: dict = Depends(user_from_token)):
        return {
            "supported_languages": [
                {"code": "en", "bcp47": "en-IN", "label": "English (India)"},
                {"code": "hi", "bcp47": "hi-IN", "label": "हिन्दी (Hindi)"},
                {"code": "mr", "bcp47": "mr-IN", "label": "मराठी (Marathi)"},
                {"code": "ta", "bcp47": "ta-IN", "label": "தமிழ் (Tamil)"},
            ],
            "stt_engine": "Browser Web Speech API (SpeechRecognition) with text fallback",
            "tts_engine": "Browser Web Speech Synthesis (speechSynthesis) with voice selection & replay",
            "requires_internet_note": (
                "Speech-to-text in Chrome/Edge Web Speech API typically sends audio to browser speech servers (internet required); "
                "text input, deterministic emergency screening, RapidOCR local document extraction, and cached Health Passport work offline."
            ),
        }

    @router.post("/api/voice/navigate")
    def voice_navigate(body: VoiceNavigateBody, user: dict = Depends(user_from_token)):
        nav = detect_voice_navigation_intent(body.utterance)
        return {"matched": bool(nav), "navigation_action": nav}

    # --- 2. Intelligent Symptom Assessment & Deterministic Red Flags ---
    @router.post("/api/symptoms/assess")
    def run_symptom_assessment(body: SymptomAssessBody, user: dict = Depends(require_clinical)):
        result = assess_symptoms(
            symptoms=body.symptoms,
            free_text=body.free_text,
            duration=body.duration,
            severity=body.severity,
            medical_history=body.medical_history,
            vitals=body.vitals,
            age=user.get("age"),
            language=body.language,
        )
        sid = str(uuid.uuid4())
        ts = now_iso()
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO symptom_assessments(
                    id, user_id, dependent_id, language, symptoms_json, duration, severity,
                    medical_history_json, vitals_json, emergency_red_flags_json, is_emergency,
                    urgency_level, recommended_facility, professional_type, guidance_json,
                    summary_text, multilingual_json, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    sid, user["id"], body.dependent_id, body.language,
                    json.dumps(result["symptoms"]), result["duration"], result["severity"],
                    json.dumps(result["medical_history"]), json.dumps(result["vitals"]),
                    json.dumps(result["emergency_red_flags"]), 1 if result["is_emergency"] else 0,
                    result["urgency_level"], result["recommended_facility"], result["professional_type"],
                    json.dumps(result), result["summary_text"], json.dumps(result["multilingual_guidance"]), ts,
                ),
            )
            con.execute(
                """
                INSERT INTO medical_timeline_events(
                    id, user_id, dependent_id, event_type, title, facility_name, notes,
                    event_date, metadata_json, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    str(uuid.uuid4()), user["id"], body.dependent_id, "SYMPTOM",
                    f"Symptom Assessment ({result['urgency_level'].replace('_', ' ')})",
                    result["recommended_facility"],
                    result["summary_text"], ts[:10],
                    json.dumps({"symptom_assessment_id": sid, "is_emergency": result["is_emergency"]}), ts,
                ),
            )
            database.append_audit(con, user["id"], "SYMPTOM_ASSESSMENT_COMPLETED", {"id": sid, "urgency": result["urgency_level"], "is_emergency": result["is_emergency"]})

        action_plan = None
        if body.auto_generate_action_plan:
            action_plan = coordinator.generate_unified_action_plan(
                user=user,
                trigger_source="SYMPTOM",
                symptom_assessment_id=sid,
                language=body.language,
            )
        return {"id": sid, "created_at": ts, "assessment": result, "action_plan": action_plan}

    @router.get("/api/symptoms/history")
    def get_symptom_history(user: dict = Depends(require_clinical)):
        with database.connect() as con:
            rows = con.execute("SELECT * FROM symptom_assessments WHERE user_id=? ORDER BY created_at DESC LIMIT 20", (user["id"],)).fetchall()
        items = [{**dict(r), "assessment": json.loads(r["guidance_json"] or "{}")} for r in rows]
        return {"assessments": items}

    # --- 3. Rural Health Passport & Tokenized QR Sharing ---
    @router.get("/api/passport")
    def get_health_passport(user: dict = Depends(require_clinical)):
        with database.connect() as con:
            return _build_passport_payload(con, user["id"])

    @router.put("/api/passport")
    def update_health_passport(body: PassportProfileUpdateBody, user: dict = Depends(require_clinical)):
        ts = now_iso()
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO health_passport_profiles(
                    user_id, blood_group, allergies_json, chronic_conditions_json, vaccinations_json,
                    emergency_contacts_json, preferred_language, village_or_town, district, state,
                    abha_address_ref, consent_share_default, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET
                    blood_group=excluded.blood_group,
                    allergies_json=excluded.allergies_json,
                    chronic_conditions_json=excluded.chronic_conditions_json,
                    vaccinations_json=excluded.vaccinations_json,
                    emergency_contacts_json=excluded.emergency_contacts_json,
                    preferred_language=excluded.preferred_language,
                    village_or_town=excluded.village_or_town,
                    district=excluded.district,
                    state=excluded.state,
                    abha_address_ref=excluded.abha_address_ref,
                    consent_share_default=excluded.consent_share_default,
                    updated_at=excluded.updated_at
                """,
                (
                    user["id"], body.blood_group.strip(), json.dumps(body.allergies),
                    json.dumps(body.chronic_conditions), json.dumps(body.vaccinations),
                    json.dumps(body.emergency_contacts), body.preferred_language,
                    body.village_or_town.strip(), body.district.strip(), body.state.strip(),
                    body.abha_address_ref.strip(), 1 if body.consent_share_default else 0, ts,
                ),
            )
            database.append_audit(con, user["id"], "HEALTH_PASSPORT_UPDATED", {"blood_group": body.blood_group})
            return _build_passport_payload(con, user["id"])

    @router.post("/api/passport/timeline")
    def add_passport_timeline_event(body: TimelineEventCreateBody, user: dict = Depends(require_clinical)):
        eid = str(uuid.uuid4())
        ts = now_iso()
        rem_status = "PENDING" if body.follow_up_date.strip() else "NONE"
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO medical_timeline_events(
                    id, user_id, dependent_id, event_type, title, facility_name, doctor_name,
                    notes, event_date, follow_up_date, reminder_status, metadata_json, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    eid, user["id"], body.dependent_id, body.event_type, body.title.strip(),
                    body.facility_name.strip(), body.doctor_name.strip(), body.notes.strip(),
                    body.event_date.strip(), body.follow_up_date.strip(), rem_status, "{}", ts,
                ),
            )
            database.append_audit(con, user["id"], "PASSPORT_TIMELINE_ADDED", {"event_id": eid, "event_type": body.event_type})
            row = dict(con.execute("SELECT * FROM medical_timeline_events WHERE id=?", (eid,)).fetchone())
        return {"event": row}

    @router.patch("/api/passport/timeline/{event_id}")
    def update_timeline_reminder(event_id: str, body: TimelineReminderPatchBody, user: dict = Depends(require_clinical)):
        with database.connect() as con:
            r = con.execute("SELECT id FROM medical_timeline_events WHERE id=? AND user_id=?", (event_id, user["id"])).fetchone()
            if not r:
                raise HTTPException(404, "Timeline event not found")
            con.execute("UPDATE medical_timeline_events SET reminder_status=? WHERE id=?", (body.reminder_status, event_id))
        return {"ok": True, "id": event_id, "reminder_status": body.reminder_status}

    @router.post("/api/passport/share-token")
    def create_passport_share_token(body: PassportShareTokenBody, request: Request, user: dict = Depends(require_clinical)):
        raw_token = "MEDISYNC-" + secrets.token_urlsafe(18)
        tok_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        tid = str(uuid.uuid4())
        ts = now_iso()
        exp = (datetime.now(timezone.utc) + timedelta(hours=body.expires_hours)).isoformat()
        scope = {"include_reports": body.include_reports, "include_timeline": body.include_timeline, "include_emergency": body.include_emergency}

        # QR encodes ONLY an opaque share link/token — NEVER private health records!
        share_url = f"/api/passport/shared/{raw_token}"
        qr_img = qrcode.make(share_url)
        qbuf = BytesIO()
        qr_img.save(qbuf, format="PNG")
        qr_b64 = "data:image/png;base64," + base64.b64encode(qbuf.getvalue()).decode()

        with database.connect() as con:
            con.execute(
                """
                INSERT INTO passport_share_tokens(
                    id, token_hash, user_id, scope_json, recipient_label, expires_at, created_at
                ) VALUES (?,?,?,?,?,?,?)
                """,
                (tid, tok_hash, user["id"], json.dumps(scope), body.recipient_label.strip(), exp, ts),
            )
            database.append_audit(con, user["id"], "PASSPORT_SHARE_TOKEN_CREATED", {"token_id": tid, "recipient": body.recipient_label, "expires_at": exp})

        return {
            "token_id": tid,
            "share_token": raw_token,
            "share_path": share_url,
            "expires_at": exp,
            "qr_png_data_url": qr_b64,
            "security_note": "QR contains ONLY the opaque time-limited share token path — zero personal health info is stored in the QR image.",
        }

    @router.post("/api/passport/share-token/{token_id}/revoke")
    def revoke_passport_share_token(token_id: str, user: dict = Depends(require_clinical)):
        ts = now_iso()
        with database.connect() as con:
            row = con.execute("SELECT id FROM passport_share_tokens WHERE id=? AND user_id=?", (token_id, user["id"])).fetchone()
            if not row:
                raise HTTPException(404, "Share token not found")
            con.execute("UPDATE passport_share_tokens SET revoked_at=? WHERE id=?", (ts, token_id))
            database.append_audit(con, user["id"], "PASSPORT_SHARE_TOKEN_REVOKED", {"token_id": token_id})
        return {"ok": True, "token_id": token_id, "revoked_at": ts}

    @router.get("/api/passport/shared/{raw_token}")
    def read_shared_passport(raw_token: str):
        tok_hash = hashlib.sha256(raw_token.strip().encode()).hexdigest()
        with database.connect() as con:
            row = con.execute("SELECT * FROM passport_share_tokens WHERE token_hash=?", (tok_hash,)).fetchone()
            if not row:
                raise HTTPException(404, "Invalid share token")
            if row["revoked_at"]:
                raise HTTPException(403, "Patient revoked access for this share token")
            if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
                raise HTTPException(410, "Share token expired")
            scope = json.loads(row["scope_json"] or "{}")
            payload = _build_passport_payload(con, row["user_id"])
            con.execute(
                "UPDATE passport_share_tokens SET access_count=access_count+1, last_accessed_at=? WHERE id=?",
                (now_iso(), row["id"]),
            )
            database.append_audit(con, row["user_id"], "PASSPORT_SHARED_ACCESSED", {"token_id": row["id"], "recipient": row["recipient_label"]})

        filtered: dict[str, Any] = {
            "patient": payload["patient"],
            "allergies": payload["allergies"],
            "chronic_conditions": payload["chronic_conditions"],
            "vaccinations": payload["vaccinations"],
            "recipient_label": row["recipient_label"],
            "expires_at": row["expires_at"],
        }
        if scope.get("include_emergency", True):
            filtered["emergency_contacts"] = payload["emergency_contacts"]
        if scope.get("include_timeline", True):
            filtered["timeline"] = payload["timeline"][:15]
        if scope.get("include_reports", True):
            filtered["documents"] = payload["documents"][:10]
        return filtered

    @router.get("/api/passport/summary-pdf")
    def download_passport_pdf(user: dict = Depends(require_clinical)):
        with database.connect() as con:
            pp = _build_passport_payload(con, user["id"])
        buf = BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=32, rightMargin=32, topMargin=32, bottomMargin=32)
        styles = getSampleStyleSheet()
        pat = pp["patient"]
        story = [
            Paragraph("<b>InsuraLife MEDISYNC — Rural Health Passport Summary</b>", styles["Title"]),
            Spacer(1, 8),
            Paragraph(f"Name: {pat['name']} | Patient ID: {pat['patient_id']} | Blood Group: {pat['blood_group'] or 'Not set'}", styles["Normal"]),
            Paragraph(f"Location: {pat['village_or_town']} {pat['district']} {pat['state']} | ABHA Ref: {pat['abha_address_ref'] or 'Not linked'}", styles["Normal"]),
            Spacer(1, 8),
            Paragraph(f"<b>Allergies:</b> {', '.join(pp['allergies']) or 'None recorded'}", styles["Normal"]),
            Paragraph(f"<b>Existing Conditions:</b> {', '.join(pp['chronic_conditions']) or 'None recorded'}", styles["Normal"]),
            Spacer(1, 8),
            Paragraph("<b>Medical Timeline & Visits:</b>", styles["Heading3"]),
        ]
        for ev in pp["timeline"][:15]:
            story.append(Paragraph(f"• [{ev['event_date']}] {ev['event_type']}: {ev['title']} — {ev['notes'][:140]}", styles["Normal"]))
        story.append(Spacer(1, 8))
        story.append(Paragraph("<b>Medical Reports on File:</b>", styles["Heading3"]))
        for d in pp["documents"][:10]:
            story.append(Paragraph(f"• {d['filename']} ({d['verification_status']}, DTI {d['dti_score']}/100)", styles["Normal"]))
        doc.build(story)
        return Response(content=buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="medisync-health-passport.pdf"'})

    # --- 4. AI Medical Report Explainer ---
    @router.get("/api/reports/{doc_id}/explain")
    def explain_report_route(doc_id: str, language: str = Query(default="en", pattern=r"^(en|hi|mr|ta)$"), user: dict = Depends(user_from_token)):
        with database.connect() as con:
            doc = con.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
            if not doc:
                raise HTTPException(404, "Report not found")
            if user["role"] not in {"insurer", "doctor"} and doc["user_id"] != user["id"]:
                raise HTTPException(403, "Access denied")
            all_docs = con.execute("SELECT id, filename, uploaded_at, verification FROM documents WHERE user_id=? ORDER BY uploaded_at ASC", (doc["user_id"],)).fetchall()
        doc_d = {"id": doc["id"], "name": doc["filename"], "uploaded_at": doc["uploaded_at"], "verification": json.loads(doc["verification"] or "{}")}
        hist_d = [{"id": r["id"], "name": r["filename"], "uploaded_at": r["uploaded_at"], "verification": json.loads(r["verification"] or "{}")} for r in all_docs]
        return explain_medical_report(doc_d, historical_docs=hist_d, language=language)

    @router.get("/api/reports/{doc_id}/explain/pdf")
    def explain_report_pdf_route(doc_id: str, language: str = Query(default="en", pattern=r"^(en|hi|mr|ta)$"), user: dict = Depends(user_from_token)):
        expl = explain_report_route(doc_id=doc_id, language=language, user=user)
        pdf = generate_medical_explainer_pdf(expl, patient_name=user.get("display_name") or "")
        return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="medisync-report-explanation-{doc_id[:8]}.pdf"'})

    # --- 5. Family Health Dashboard ---
    @router.get("/api/family/overview")
    def get_family_overview(user: dict = Depends(require_clinical)):
        with database.connect() as con:
            members = [
                {
                    **dict(r),
                    "allergies": json.loads(r["allergies_json"] or "[]"),
                    "conditions": json.loads(r["conditions_json"] or "[]"),
                    "caregiver_permissions": json.loads(r["caregiver_permissions_json"] or "{}"),
                    "is_minor": bool(r["is_minor"]),
                }
                for r in con.execute("SELECT * FROM family_care_profiles WHERE user_id=? ORDER BY created_at DESC", (user["id"],)).fetchall()
            ]
            deps = [dict(r) for r in con.execute("SELECT * FROM authorized_dependents WHERE user_id=? ORDER BY created_at DESC", (user["id"],)).fetchall()]
            docs = [
                {"id": r["id"], "filename": r["filename"], "dependent_id": r["dependent_id"], "uploaded_at": r["uploaded_at"], "status": json.loads(r["verification"] or "{}").get("status")}
                for r in con.execute("SELECT id, filename, dependent_id, uploaded_at, verification FROM documents WHERE user_id=? ORDER BY uploaded_at DESC", (user["id"],)).fetchall()
            ]
            exps = [dict(r) for r in con.execute("SELECT * FROM medical_expenses WHERE user_id=? ORDER BY expense_date DESC LIMIT 30", (user["id"],)).fetchall()]
            appts = [dict(r) for r in con.execute("SELECT * FROM appointments WHERE user_id=? ORDER BY requested_date DESC LIMIT 20", (user["id"],)).fetchall()]
        return {
            "members": members,
            "legacy_dependents": deps,
            "documents": docs,
            "expenses": exps,
            "appointments": appts,
            "isolation_note": "Each family member profile isolates records by dependent_id; children (<18) require guardian authorization.",
        }

    @router.post("/api/family/members")
    def add_family_member(body: FamilyMemberBody, user: dict = Depends(require_clinical)):
        if not body.consent_confirmed:
            raise HTTPException(400, "Explicit consent is required to create a family health profile")
        is_minor = body.age < 18
        if is_minor and not body.guardian_confirmed:
            raise HTTPException(400, "Guardian authorization is required for children under 18")
        mid = str(uuid.uuid4())
        did = str(uuid.uuid4())
        ts = now_iso()
        perms = {"can_view": body.caregiver_can_view, "can_upload": body.caregiver_can_upload, "guardian_authorized": is_minor and body.guardian_confirmed}
        with database.connect() as con:
            # Keep authorized_dependents synced for report assignment compatibility!
            con.execute(
                "INSERT INTO authorized_dependents(id, user_id, full_name, relationship, dob, consent_confirmed, created_at) VALUES(?,?,?,?,?,?,?)",
                (did, user["id"], body.full_name.strip(), body.relationship.strip(), body.dob.strip(), 1, ts),
            )
            con.execute(
                """
                INSERT INTO family_care_profiles(
                    id, user_id, dependent_id, full_name, relationship, dob, age, is_minor,
                    guardian_user_id, blood_group, allergies_json, conditions_json,
                    caregiver_permissions_json, emergency_contact, consent_confirmed, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    mid, user["id"], did, body.full_name.strip(), body.relationship.strip(),
                    body.dob.strip(), body.age, 1 if is_minor else 0, user["id"],
                    body.blood_group.strip(), json.dumps(body.allergies), json.dumps(body.conditions),
                    json.dumps(perms), body.emergency_contact.strip(), 1, ts, ts,
                ),
            )
            database.append_audit(con, user["id"], "FAMILY_MEMBER_ADDED", {"member_id": mid, "relationship": body.relationship, "is_minor": is_minor})
            row = dict(con.execute("SELECT * FROM family_care_profiles WHERE id=?", (mid,)).fetchone())
        return {"member": {**row, "allergies": body.allergies, "conditions": body.conditions, "caregiver_permissions": perms, "is_minor": is_minor}}

    @router.delete("/api/family/members/{member_id}")
    def delete_family_member(member_id: str, user: dict = Depends(require_clinical)):
        with database.connect() as con:
            row = con.execute("SELECT id, dependent_id FROM family_care_profiles WHERE id=? AND user_id=?", (member_id, user["id"])).fetchone()
            if not row:
                raise HTTPException(404, "Family member not found")
            con.execute("DELETE FROM family_care_profiles WHERE id=? AND user_id=?", (member_id, user["id"]))
            if row["dependent_id"]:
                con.execute("DELETE FROM authorized_dependents WHERE id=? AND user_id=?", (row["dependent_id"], user["id"]))
            database.append_audit(con, user["id"], "FAMILY_MEMBER_REMOVED", {"member_id": member_id})
        return {"ok": True}

    # --- 6. Expenses & Healthcare Affordability Intelligence ---
    @router.get("/api/expenses")
    def list_expenses(user: dict = Depends(require_clinical)):
        with database.connect() as con:
            rows = [dict(r) for r in con.execute("SELECT * FROM medical_expenses WHERE user_id=? ORDER BY expense_date DESC, created_at DESC", (user["id"],)).fetchall()]
        total_billed = round(sum(float(r["amount"]) for r in rows), 2)
        total_oop = round(sum(float(r["out_of_pocket"]) for r in rows), 2)
        total_ins = round(sum(float(r["insurance_covered"]) for r in rows), 2)
        total_sch = round(sum(float(r["scheme_covered"]) for r in rows), 2)
        return {
            "expenses": rows,
            "totals": {"billed": total_billed, "out_of_pocket": total_oop, "insurance_covered": total_ins, "scheme_covered": total_sch},
        }

    @router.post("/api/expenses")
    def create_expense(body: ExpenseCreateBody, user: dict = Depends(require_clinical)):
        oop = round(max(0.0, body.amount - body.insurance_covered - body.scheme_covered), 2)
        eid = str(uuid.uuid4())
        ts = now_iso()
        edate = body.expense_date.strip() or ts[:10]
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO medical_expenses(
                    id, user_id, dependent_id, category, title, facility_name, amount,
                    insurance_covered, scheme_covered, out_of_pocket, expense_date, notes, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (eid, user["id"], body.dependent_id, body.category, body.title.strip(), body.facility_name.strip(), body.amount, body.insurance_covered, body.scheme_covered, oop, edate, body.notes.strip(), ts),
            )
            database.append_audit(con, user["id"], "MEDICAL_EXPENSE_RECORDED", {"expense_id": eid, "amount": body.amount, "out_of_pocket": oop})
            row = dict(con.execute("SELECT * FROM medical_expenses WHERE id=?", (eid,)).fetchone())
        return {"expense": row}

    @router.delete("/api/expenses/{expense_id}")
    def delete_expense(expense_id: str, user: dict = Depends(require_clinical)):
        with database.connect() as con:
            r = con.execute("SELECT id FROM medical_expenses WHERE id=? AND user_id=?", (expense_id, user["id"])).fetchone()
            if not r:
                raise HTTPException(404, "Expense not found")
            con.execute("DELETE FROM medical_expenses WHERE id=? AND user_id=?", (expense_id, user["id"]))
        return {"ok": True}

    @router.get("/api/affordability/summary")
    def get_affordability_summary(user: dict = Depends(require_clinical)):
        with database.connect() as con:
            prof = database.get_or_init_profile(con, user["id"])
            exps = [dict(r) for r in con.execute("SELECT * FROM medical_expenses WHERE user_id=?", (user["id"],)).fetchall()]
            policy = database.get_active_policy(con, user["id"])
        annual_budget = int(prof.get("annual_budget") or 0)
        spent_oop = round(sum(float(e["out_of_pocket"]) for e in exps), 2)
        remaining_budget = round(max(0.0, annual_budget - spent_oop), 2) if annual_budget else None
        emergency_fund_target = max(15000, round((annual_budget or 24000) * 0.5))
        schemes = assess_government_schemes(state=prof.get("state") or "", age=user.get("age"))
        return {
            "annual_healthcare_budget": annual_budget,
            "total_oop_spent": spent_oop,
            "remaining_budget": remaining_budget,
            "recommended_emergency_health_fund": emergency_fund_target,
            "active_policy": {"product_name": policy["product_name"], "sum_insured": policy["sum_insured"]} if policy else None,
            "govt_schemes_preview": schemes["schemes"][:3],
            "note": "Real deterministic arithmetic based strictly on your recorded expenses, declared budget, and policy/scheme parameters.",
        }

    # --- 7. Government Health Schemes RAG ---
    @router.get("/api/schemes/search")
    def search_schemes(state: str = "", query: str = "", language: str = "en", user: dict = Depends(user_from_token)):
        return assess_government_schemes(state=state, query=query, language=language, age=user.get("age"))

    @router.post("/api/schemes/assess")
    def assess_schemes(body: SchemeAssessBody, user: dict = Depends(user_from_token)):
        return assess_government_schemes(
            state=body.state,
            annual_income=body.annual_income,
            has_ration_card=body.has_ration_card,
            is_pregnant_or_infant=body.is_pregnant_or_infant,
            age=body.age or user.get("age"),
            query=body.query,
            language=body.language,
        )

    # --- 8. Healthcare Facilities, Appointments & Doctor Dashboard ---
    @router.get("/api/facilities/search")
    def facilities_search(
        state: str = "",
        district: str = "",
        facility_type: str = "",
        specialty: str = "",
        lat: float | None = None,
        lng: float | None = None,
        user: dict = Depends(user_from_token),
    ):
        demo_mode = bool(getattr(database.settings, "demo_mode", False))
        fac_url = getattr(database.settings, "facilities_api_url", "")
        fac_key = getattr(database.settings, "facilities_api_key", "")
        items = search_facilities(
            state=state,
            district=district,
            facility_type=facility_type,
            specialty=specialty,
            lat=lat,
            lng=lng,
            demo_mode=demo_mode,
            facilities_api_url=fac_url,
            facilities_api_key=fac_key,
        )
        live_status = "LIVE_FEED_ACTIVE" if (fac_url and items) else ("SYNTHETIC_DEMO_ONLY" if demo_mode else "UNAVAILABLE_NO_AUTHORIZED_LIVE_FACILITY_API")
        # Check live InsuraMap config + discover endpoints
        return {
            "facilities": items,
            "source_metadata": {
                "source_name": "Authorized Live Facility API" if (fac_url and items) else ("Synthetic Demo Directory" if demo_mode else "No Authorized Live Facility API Configured"),
                "freshness_status": "LIVE_API" if (fac_url and items) else ("SYNTHETIC_DEMO" if demo_mode else "UNAVAILABLE"),
                "live_availability_status": live_status,
                "demo_mode": demo_mode,
            },
            "disclaimer": (
                "Showing Synthetic Demo facilities for non-production testing only. Live hospital slots/beds are unavailable."
                if demo_mode and not fac_url
                else (
                    "Connected to configured live facility API."
                    if (fac_url and items)
                    else "Live healthcare facility directory is UNAVAILABLE in production until FACILITIES_API_URL (e.g., ABDM HFR) is configured. No fake demonstration facilities are returned."
                )
            ),
        }

    @router.get("/api/insuramap/config")
    def insuramap_config(user: dict = Depends(user_from_token)):
        s = getattr(database, "settings", None)
        srv_key = getattr(s, "google_maps_server_api_key", "")
        brw_key = getattr(s, "google_maps_browser_api_key", "")
        places_on = bool(getattr(s, "google_maps_places_enabled", True))
        daily_lim = int(getattr(s, "google_maps_daily_quota_limit", 500))
        osm_on = bool(getattr(s, "osm_fallback_enabled", True))
        return {
            "server_api_configured": bool(srv_key),
            "js_api_configured": bool(brw_key),
            "js_api_key": brw_key if brw_key else None,
            "places_enabled": places_on,
            "osm_fallback_enabled": osm_on,
            "active_map_provider": "GOOGLE_MAPS" if srv_key else ("OPENSTREETMAP" if osm_on else "EXTERNAL_LINK_ONLY"),
            "categories": [{"id": k, "label": v["label"]} for k, v in FACILITY_CATEGORIES.items()],
            "quota": get_quota_snapshot(daily_lim),
            "integration_note": (
                "Google Maps Platform server key configured."
                if srv_key
                else (
                    "Using OpenStreetMap (Nominatim + Overpass + OSRM) live fallback while Google Maps billing/keys await activation."
                    if osm_on
                    else "GOOGLE_MAPS_SERVER_API_KEY not configured; external Google Maps search links are available as fallback with zero synthetic facilities."
                )
            ),
        }

    @router.post("/api/insuramap/discover")
    def insuramap_discover(body: InsuraMapDiscoverBody, user: dict = Depends(user_from_token)):
        s = getattr(database, "settings", None)
        srv_key = getattr(s, "google_maps_server_api_key", "")
        places_on = bool(getattr(s, "google_maps_places_enabled", True))
        daily_lim = int(getattr(s, "google_maps_daily_quota_limit", 500))
        osm_on = bool(getattr(s, "osm_fallback_enabled", True))
        osm_cfg = {
            "nominatim_url": getattr(s, "osm_nominatim_url", "https://nominatim.openstreetmap.org"),
            "overpass_url": getattr(s, "osm_overpass_url", "https://overpass-api.de/api/interpreter"),
            "osrm_url": getattr(s, "osm_osrm_url", "https://router.project-osrm.org"),
            "user_agent": getattr(s, "osm_user_agent", "InsuraLife-MEDISYNC/1.0"),
        }
        use_lat = body.lat if body.consent_location else None
        use_lng = body.lng if body.consent_location else None
        res = discover_healthcare_facilities(
            api_key=srv_key,
            lat=use_lat,
            lng=use_lng,
            location_query=body.location_query,
            query_text=body.query_text,
            category=body.category,
            radius_m=body.radius_m,
            is_emergency=body.is_emergency,
            include_routes=body.include_routes,
            daily_limit=daily_lim,
            places_enabled=places_on,
            enable_osm_fallback=osm_on,
            osm_config=osm_cfg,
        )
        with database.connect() as con:
            database.append_audit(
                con,
                user["id"],
                "INSURAMAP_DISCOVERY",
                {
                    "category": res.get("resolved_category"),
                    "has_location_query": bool(body.location_query.strip()),
                    "gps_consented": bool(body.consent_location and use_lat is not None),
                    "status": res.get("status"),
                    "count": res.get("count", 0),
                },
            )
        return res

    @router.get("/api/insuramap/place/{place_id}")
    def insuramap_place_detail(place_id: str, user: dict = Depends(user_from_token)):
        s = getattr(database, "settings", None)
        return get_place_details(
            place_id=place_id,
            api_key=getattr(s, "google_maps_server_api_key", ""),
            daily_limit=int(getattr(s, "google_maps_daily_quota_limit", 500)),
        )

    @router.get("/api/insuramap/saved")
    def list_saved_facilities(user: dict = Depends(user_from_token)):
        with database.connect() as con:
            rows = con.execute(
                "SELECT id, place_id, facility_name, category, google_maps_uri, phone, notes, saved_at FROM saved_facilities WHERE user_id=? ORDER BY saved_at DESC",
                (user["id"],),
            ).fetchall()
        return {"saved_facilities": [dict(r) for r in rows]}

    @router.post("/api/insuramap/saved")
    def save_facility(body: SaveFacilityBody, user: dict = Depends(user_from_token)):
        fid = str(uuid.uuid4())
        ts = now_iso()
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO saved_facilities(id, user_id, place_id, facility_name, category, google_maps_uri, phone, notes, saved_at)
                VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(user_id, place_id) DO UPDATE SET
                    facility_name=excluded.facility_name,
                    category=excluded.category,
                    google_maps_uri=excluded.google_maps_uri,
                    phone=excluded.phone,
                    notes=excluded.notes,
                    saved_at=excluded.saved_at
                """,
                (fid, user["id"], body.place_id, body.facility_name, body.category, body.google_maps_uri, body.phone, body.notes, ts),
            )
            database.append_audit(con, user["id"], "INSURAMAP_FACILITY_SAVED", {"place_id": body.place_id})
        return {"ok": True, "place_id": body.place_id, "saved_at": ts}

    @router.delete("/api/insuramap/saved/{place_id}")
    def delete_saved_facility(place_id: str, user: dict = Depends(user_from_token)):
        with database.connect() as con:
            con.execute("DELETE FROM saved_facilities WHERE user_id=? AND place_id=?", (user["id"], place_id))
        return {"ok": True, "deleted_place_id": place_id}

    @router.get("/api/appointments")
    def list_appointments(user: dict = Depends(require_clinical)):
        with database.connect() as con:
            if user["role"] == "doctor":
                rows = con.execute("SELECT a.*, u.display_name AS patient_name, u.patient_id FROM appointments a JOIN users u ON u.id=a.user_id ORDER BY a.requested_date DESC").fetchall()
            else:
                rows = con.execute("SELECT * FROM appointments WHERE user_id=? ORDER BY requested_date DESC", (user["id"],)).fetchall()
        return {"appointments": [dict(r) for r in rows]}

    @router.post("/api/appointments")
    def create_appointment(body: AppointmentCreateBody, user: dict = Depends(require_clinical)):
        aid = str(uuid.uuid4())
        ts = now_iso()
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO appointments(
                    id, user_id, dependent_id, facility_id, facility_name, doctor_name, specialty,
                    requested_date, preferred_slot, reason, status, shared_passport_token_id,
                    is_demo_facility, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)
                """,
                (
                    aid, user["id"], body.dependent_id, body.facility_id, body.facility_name.strip(),
                    body.doctor_name.strip(), body.specialty.strip(), body.requested_date.strip(),
                    body.preferred_slot.strip(), body.reason.strip(), "REQUESTED",
                    body.share_passport_token_id.strip(), ts, ts,
                ),
            )
            database.append_audit(con, user["id"], "APPOINTMENT_REQUESTED", {"appointment_id": aid, "facility": body.facility_name})
            row = dict(con.execute("SELECT * FROM appointments WHERE id=?", (aid,)).fetchone())
        return {
            "appointment": row,
            "notice": "Appointment request saved with status REQUESTED (not auto-confirmed; awaiting facility/doctor confirmation).",
        }

    @router.patch("/api/appointments/{appt_id}")
    def patch_appointment(appt_id: str, body: AppointmentPatchBody, user: dict = Depends(require_clinical)):
        ts = now_iso()
        with database.connect() as con:
            row = con.execute("SELECT * FROM appointments WHERE id=?", (appt_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Appointment not found")
            if user["role"] != "doctor" and row["user_id"] != user["id"]:
                raise HTTPException(403, "Access denied")
            if user["role"] != "doctor" and body.status in {"CONFIRMED", "COMPLETED"}:
                raise HTTPException(403, "Only an authorized doctor account can confirm or complete appointments")
            con.execute("UPDATE appointments SET status=?, notes=?, updated_at=? WHERE id=?", (body.status, body.notes.strip(), ts, appt_id))
            database.append_audit(con, user["id"], "APPOINTMENT_STATUS_UPDATED", {"appointment_id": appt_id, "status": body.status})
            updated = dict(con.execute("SELECT * FROM appointments WHERE id=?", (appt_id,)).fetchone())
        return {"appointment": updated}

    @router.get("/api/doctor/queue")
    def doctor_queue(user: dict = Depends(require_doctor)):
        with database.connect() as con:
            appts = [dict(r) for r in con.execute("SELECT a.*, u.display_name AS patient_name, u.patient_id FROM appointments a JOIN users u ON u.id=a.user_id ORDER BY a.created_at DESC LIMIT 40").fetchall()]
            refs = [dict(r) for r in con.execute("SELECT * FROM referrals ORDER BY created_at DESC LIMIT 40").fetchall()]
        return {"appointments": appts, "referrals": refs, "demo_label": "Demonstration Doctor Account (Synthetic)"}

    @router.post("/api/doctor/view-shared-passport")
    def doctor_view_shared_passport(body: DoctorTokenLookupBody, user: dict = Depends(require_doctor)):
        return read_shared_passport(body.share_token)

    # --- 9. ASHA Worker Portal ---
    @router.get("/api/asha/dashboard")
    def asha_dashboard(user: dict = Depends(require_asha)):
        with database.connect() as con:
            households = [dict(r) for r in con.execute("SELECT * FROM asha_households WHERE asha_user_id=? ORDER BY CASE risk_priority WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 ELSE 3 END, updated_at DESC", (user["id"],)).fetchall()]
            visits = [dict(r) for r in con.execute("SELECT * FROM asha_visits WHERE asha_user_id=? ORDER BY visit_date DESC, created_at DESC LIMIT 50", (user["id"],)).fetchall()]
            refs = [dict(r) for r in con.execute("SELECT * FROM referrals WHERE created_by_user_id=? ORDER BY created_at DESC LIMIT 40", (user["id"],)).fetchall()]
        high_cnt = sum(1 for h in households if h["risk_priority"] == "HIGH")
        mat_cnt = sum(1 for h in households if h["maternal_child_flag"])
        offline_cnt = sum(1 for v in visits if v["synced_from_offline"])
        return {
            "households": households,
            "visits": visits,
            "referrals": refs,
            "analytics": {
                "total_households": len(households),
                "high_priority_followups": high_cnt,
                "maternal_child_households": mat_cnt,
                "total_visits": len(visits),
                "offline_synced_visits": offline_cnt,
                "open_referrals": sum(1 for r in refs if r["status"] == "PENDING"),
            },
            "affiliation_disclaimer": "Community Health Worker Demo Portal — NOT officially affiliated with or connected to Government NHM/ASHA Portal.",
        }

    @router.post("/api/asha/households")
    def create_asha_household(body: AshaHouseholdBody, user: dict = Depends(require_asha)):
        if not body.consent_recorded:
            raise HTTPException(400, "Patient/household consent must be recorded before registration")
        hid = str(uuid.uuid4())
        ts = now_iso()
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO asha_households(
                    id, asha_user_id, head_name, village_or_ward, block_district, phone,
                    consent_recorded, consent_note, maternal_child_flag, maternal_child_notes,
                    risk_priority, next_followup_date, notes, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    hid, user["id"], body.head_name.strip(), body.village_or_ward.strip(),
                    body.block_district.strip(), body.phone.strip(), 1, body.consent_note.strip(),
                    1 if body.maternal_child_flag else 0, body.maternal_child_notes.strip(),
                    body.risk_priority, body.next_followup_date.strip(), body.notes.strip(), ts, ts,
                ),
            )
            database.append_audit(con, user["id"], "ASHA_HOUSEHOLD_REGISTERED", {"household_id": hid, "priority": body.risk_priority})
            row = dict(con.execute("SELECT * FROM asha_households WHERE id=?", (hid,)).fetchone())
        return {"household": row}

    @router.post("/api/asha/visits")
    def log_asha_visit(body: AshaVisitBody, user: dict = Depends(require_asha)):
        vid = str(uuid.uuid4())
        ts = now_iso()
        vdate = body.visit_date.strip() or ts[:10]
        with database.connect() as con:
            hh = con.execute("SELECT * FROM asha_households WHERE id=? AND asha_user_id=?", (body.household_id, user["id"])).fetchone()
            if not hh:
                raise HTTPException(404, "Household not found or unauthorized")
            if body.offline_client_id:
                dup = con.execute("SELECT * FROM asha_visits WHERE offline_client_id=? AND asha_user_id=?", (body.offline_client_id, user["id"])).fetchone()
                if dup:
                    return {"visit": dict(dup), "deduplicated": True}
            con.execute(
                """
                INSERT INTO asha_visits(
                    id, household_id, asha_user_id, visit_type, vitals_json, symptoms_notes,
                    referral_needed, referral_facility, synced_from_offline, offline_client_id, visit_date, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    vid, body.household_id, user["id"], body.visit_type, json.dumps(body.vitals),
                    body.symptoms_notes.strip(), 1 if body.referral_needed else 0,
                    body.referral_facility.strip(), 1 if body.offline_client_id else 0,
                    body.offline_client_id, vdate, ts,
                ),
            )
            con.execute("UPDATE asha_households SET last_visit_at=?, updated_at=? WHERE id=?", (vdate, ts, body.household_id))
            ref_row = None
            if body.referral_needed and body.referral_facility.strip():
                rid = str(uuid.uuid4())
                con.execute(
                    """
                    INSERT INTO referrals(
                        id, created_by_user_id, household_id, from_role, to_facility_name,
                        to_specialty, urgency, reason, summary, status, created_at, updated_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        rid, user["id"], body.household_id, user["role"], body.referral_facility.strip(),
                        "Maternal & Child Health" if body.visit_type in {"MATERNAL", "CHILD"} else "General Medicine",
                        "URGENT" if hh["risk_priority"] == "HIGH" else "ROUTINE",
                        body.symptoms_notes.strip() or f"{body.visit_type} community visit referral",
                        f"Household: {hh['head_name']} ({hh['village_or_ward']})", "PENDING", ts, ts,
                    ),
                )
                ref_row = dict(con.execute("SELECT * FROM referrals WHERE id=?", (rid,)).fetchone())
            database.append_audit(con, user["id"], "ASHA_VISIT_RECORDED", {"visit_id": vid, "household_id": body.household_id, "referral_needed": body.referral_needed})
            visit_row = dict(con.execute("SELECT * FROM asha_visits WHERE id=?", (vid,)).fetchone())
        return {"visit": visit_row, "referral": ref_row}

    @router.get("/api/asha/summary-pdf/{household_id}")
    def asha_household_pdf(household_id: str, user: dict = Depends(require_asha)):
        with database.connect() as con:
            hh = con.execute("SELECT * FROM asha_households WHERE id=? AND asha_user_id=?", (household_id, user["id"])).fetchone()
            if not hh:
                raise HTTPException(404, "Household not found")
            visits = con.execute("SELECT * FROM asha_visits WHERE household_id=? ORDER BY visit_date DESC", (household_id,)).fetchall()
        buf = BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4)
        styles = getSampleStyleSheet()
        story = [
            Paragraph("<b>InsuraLife MEDISYNC — Community Health Household Summary</b>", styles["Title"]),
            Spacer(1, 8),
            Paragraph(f"Household: {hh['head_name']} | Village/Ward: {hh['village_or_ward']} | Block: {hh['block_district']}", styles["Normal"]),
            Paragraph(f"Priority: {hh['risk_priority']} | Maternal/Child Flag: {'Yes' if hh['maternal_child_flag'] else 'No'} | Next Follow-up: {hh['next_followup_date'] or 'Not set'}", styles["Normal"]),
            Spacer(1, 8),
            Paragraph("<b>Visit History:</b>", styles["Heading3"]),
        ]
        for v in visits:
            story.append(Paragraph(f"• [{v['visit_date']}] {v['visit_type']}: {v['symptoms_notes']} (Referral: {v['referral_facility'] or 'None'})", styles["Normal"]))
        doc.build(story)
        return Response(content=buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="asha-household-{household_id[:8]}.pdf"'})

    @router.patch("/api/referrals/{referral_id}")
    def patch_referral(referral_id: str, body: ReferralPatchBody, user: dict = Depends(require_clinical)):
        if user["role"] not in {"doctor", "asha"}:
            raise HTTPException(403, "Only ASHA or Doctor accounts can update referrals")
        with database.connect() as con:
            r = con.execute("SELECT id FROM referrals WHERE id=?", (referral_id,)).fetchone()
            if not r:
                raise HTTPException(404, "Referral not found")
            con.execute("UPDATE referrals SET status=?, doctor_notes=?, updated_at=? WHERE id=?", (body.status, body.doctor_notes.strip(), now_iso(), referral_id))
            updated = dict(con.execute("SELECT * FROM referrals WHERE id=?", (referral_id,)).fetchone())
        return {"referral": updated}

    # --- 10. Emergency SOS ---
    @router.get("/api/emergency/card")
    def get_emergency_card(user: dict = Depends(user_from_token)):
        s = getattr(database, "settings", None)
        dm = bool(getattr(s, "demo_mode", False))
        f_url = getattr(s, "facilities_api_url", "")
        f_key = getattr(s, "facilities_api_key", "")
        with database.connect() as con:
            pp = _build_passport_payload(con, user["id"])
        return {
            "patient_emergency_card": {
                "name": pp["patient"]["name"],
                "patient_id": pp["patient"]["patient_id"],
                "blood_group": pp["patient"]["blood_group"] or "Not specified",
                "allergies": pp["allergies"],
                "chronic_conditions": pp["chronic_conditions"],
                "emergency_contacts": pp["emergency_contacts"],
                "location": f"{pp['patient']['village_or_town']} {pp['patient']['district']} {pp['patient']['state']}".strip(),
            },
            "verified_helplines": VERIFIED_EMERGENCY_NUMBERS,
            "facilities": search_facilities(state=pp["patient"]["state"], demo_mode=dm, facilities_api_url=f_url, facilities_api_key=f_key)[:4] or search_facilities(demo_mode=dm, facilities_api_url=f_url, facilities_api_key=f_key)[:4],
        }

    @router.post("/api/emergency/sos")
    def trigger_emergency_sos(body: EmergencySosBody, user: dict = Depends(user_from_token)):
        s = getattr(database, "settings", None)
        dm = bool(getattr(s, "demo_mode", False))
        f_url = getattr(s, "facilities_api_url", "")
        f_key = getattr(s, "facilities_api_key", "")
        im_key = getattr(s, "google_maps_server_api_key", "")
        with database.connect() as con:
            pp = _build_passport_payload(con, user["id"])
        nearby = search_facilities(
            lat=body.location_lat if body.location_consent else None,
            lng=body.location_lng if body.location_consent else None,
            demo_mode=dm,
            facilities_api_url=f_url,
            facilities_api_key=f_key,
        )[:3]
        insuramap_em = discover_healthcare_facilities(
            api_key=im_key,
            lat=body.location_lat if body.location_consent else None,
            lng=body.location_lng if body.location_consent else None,
            location_query=f"{pp['patient'].get('village_or_town','')} {pp['patient'].get('district','')} {pp['patient'].get('state','')}".strip(),
            category="emergency",
            is_emergency=True,
            include_routes=True,
            max_results=4,
            daily_limit=int(getattr(s, "google_maps_daily_quota_limit", 500)),
            places_enabled=bool(getattr(s, "google_maps_places_enabled", True)),
            enable_osm_fallback=bool(getattr(s, "osm_fallback_enabled", True)),
            osm_config={
                "nominatim_url": getattr(s, "osm_nominatim_url", "https://nominatim.openstreetmap.org"),
                "overpass_url": getattr(s, "osm_overpass_url", "https://overpass-api.de/api/interpreter"),
                "osrm_url": getattr(s, "osm_osrm_url", "https://router.project-osrm.org"),
                "user_agent": getattr(s, "osm_user_agent", "InsuraLife-MEDISYNC/1.0"),
            },
        )
        sid = str(uuid.uuid4())
        ts = now_iso()
        card = {
            "name": pp["patient"]["name"],
            "blood_group": pp["patient"]["blood_group"],
            "allergies": pp["allergies"],
            "chronic_conditions": pp["chronic_conditions"],
            "emergency_contacts": pp["emergency_contacts"],
        }
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO emergency_sos_logs(
                    id, user_id, triggered_at, location_lat, location_lng, location_consent,
                    nearest_facility_json, contacts_notified_json, emergency_card_snapshot_json, status
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    sid, user["id"], ts,
                    body.location_lat if body.location_consent else None,
                    body.location_lng if body.location_consent else None,
                    1 if body.location_consent else 0,
                    json.dumps((insuramap_em["facilities"][0] if insuramap_em.get("facilities") else (nearby[0] if nearby else {}))),
                    json.dumps(pp["emergency_contacts"]),
                    json.dumps(card),
                    "EMERGENCY_CARD_READY_USE_NATIVE_DIALER",
                ),
            )
            database.append_audit(con, user["id"], "EMERGENCY_SOS_ACTIVATED", {"sos_id": sid, "location_consent": body.location_consent})
        return {
            "sos_id": sid,
            "status": "EMERGENCY_CARD_READY_USE_NATIVE_DIALER",
            "verified_helplines": VERIFIED_EMERGENCY_NUMBERS,
            "nearest_facilities": nearby,
            "insuramap_emergency_facilities": insuramap_em.get("facilities", []),
            "insuramap_status": insuramap_em.get("status"),
            "external_google_maps_search_url": insuramap_em.get("external_google_maps_search_url") or build_external_maps_search_url("emergency hospital", lat=body.location_lat if body.location_consent else None, lng=body.location_lng if body.location_consent else None),
            "patient_emergency_card": card,
            "safety_notice": "Tap 112 or 108 to open your phone dialer directly. InsuraLife MEDISYNC never simulates ambulance dispatch or assumes bed availability from maps.",
        }

    # --- 11. Flagship Unified Healthcare Action Plan ---
    @router.post("/api/action-plan/generate")
    def generate_action_plan(body: ActionPlanGenerateBody, user: dict = Depends(require_clinical)):
        return coordinator.generate_unified_action_plan(
            user=user,
            trigger_source=body.trigger_source,
            symptom_assessment_id=body.symptom_assessment_id,
            document_id=body.document_id,
            estimated_bill=body.estimated_bill,
            language=body.language,
        )

    @router.get("/api/action-plan")
    def list_action_plans(user: dict = Depends(require_clinical)):
        with database.connect() as con:
            rows = con.execute("SELECT * FROM healthcare_action_plans WHERE user_id=? ORDER BY created_at DESC LIMIT 12", (user["id"],)).fetchall()
        plans = [
            {
                "id": r["id"],
                "trigger_source": r["trigger_source"],
                "verification_status": r["verification_status"],
                "plan": json.loads(r["plan_json"] or "{}"),
                "user_edits": json.loads(r["user_edits_json"] or "{}"),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]
        return {"action_plans": plans}

    @router.patch("/api/action-plan/{plan_id}")
    def update_action_plan(plan_id: str, body: ActionPlanPatchBody, user: dict = Depends(require_clinical)):
        with database.connect() as con:
            row = con.execute("SELECT * FROM healthcare_action_plans WHERE id=? AND user_id=?", (plan_id, user["id"])).fetchone()
            if not row:
                raise HTTPException(404, "Action plan not found")
            edits = {"patient_notes": body.patient_notes.strip(), "selected_facility": body.selected_facility.strip(), "custom_questions": body.custom_questions}
            ts = now_iso()
            con.execute("UPDATE healthcare_action_plans SET user_edits_json=?, updated_at=? WHERE id=?", (json.dumps(edits), ts, plan_id))
            database.append_audit(con, user["id"], "UNIFIED_ACTION_PLAN_EDITED", {"plan_id": plan_id})
        return {"ok": True, "id": plan_id, "user_edits": edits, "updated_at": ts}

    @router.get("/api/action-plan/{plan_id}/pdf")
    def download_action_plan_pdf(plan_id: str, user: dict = Depends(require_clinical)):
        with database.connect() as con:
            row = con.execute("SELECT * FROM healthcare_action_plans WHERE id=? AND user_id=?", (plan_id, user["id"])).fetchone()
            if not row:
                raise HTTPException(404, "Action plan not found")
        rec = {
            "id": row["id"],
            "verification_status": row["verification_status"],
            "plan": json.loads(row["plan_json"] or "{}"),
            "user_edits": json.loads(row["user_edits_json"] or "{}"),
        }
        pdf = generate_action_plan_pdf(rec, patient_name=user.get("display_name") or "")
        return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="medisync-action-plan-{plan_id[:8]}.pdf"'})

    # --- 12. Offline Batch Sync ---
    @router.post("/api/sync/batch")
    def sync_offline_batch(body: OfflineSyncBatchBody, user: dict = Depends(user_from_token)):
        synced = []
        errors = []
        ts = now_iso()
        with database.connect() as con:
            for item in body.items:
                itype = item.get("type")
                cid = str(item.get("offline_client_id") or "")
                try:
                    if itype == "asha_visit" and user["role"] in {"asha", "doctor"}:
                        hh_id = item.get("household_id", "")
                        hh = con.execute("SELECT id FROM asha_households WHERE id=? AND asha_user_id=?", (hh_id, user["id"])).fetchone()
                        if not hh:
                            raise ValueError("Household not found")
                        if cid and con.execute("SELECT id FROM asha_visits WHERE offline_client_id=? AND asha_user_id=?", (cid, user["id"])).fetchone():
                            synced.append({"offline_client_id": cid, "status": "DEDUPLICATED"})
                            continue
                        vid = str(uuid.uuid4())
                        con.execute(
                            "INSERT INTO asha_visits(id, household_id, asha_user_id, visit_type, vitals_json, symptoms_notes, referral_needed, referral_facility, synced_from_offline, offline_client_id, visit_date, created_at) VALUES(?,?,?,?,?,?,?,?,1,?,?,?)",
                            (vid, hh_id, user["id"], item.get("visit_type", "GENERAL"), json.dumps(item.get("vitals") or {}), item.get("symptoms_notes", ""), 1 if item.get("referral_needed") else 0, item.get("referral_facility", ""), cid, item.get("visit_date") or ts[:10], ts),
                        )
                        synced.append({"offline_client_id": cid, "id": vid, "status": "SYNCED"})
                    elif itype == "expense":
                        amt = float(item.get("amount") or 0)
                        ins = float(item.get("insurance_covered") or 0)
                        sch = float(item.get("scheme_covered") or 0)
                        eid = str(uuid.uuid4())
                        con.execute(
                            "INSERT INTO medical_expenses(id, user_id, category, title, facility_name, amount, insurance_covered, scheme_covered, out_of_pocket, expense_date, notes, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            (eid, user["id"], item.get("category", "OTHER"), item.get("title", "Offline Expense"), item.get("facility_name", ""), amt, ins, sch, max(0.0, amt - ins - sch), item.get("expense_date") or ts[:10], "Synced from offline queue", ts),
                        )
                        synced.append({"offline_client_id": cid, "id": eid, "status": "SYNCED"})
                    elif itype == "symptom_draft":
                        res = assess_symptoms(
                            symptoms=item.get("symptoms") or [],
                            free_text=item.get("free_text", ""),
                            duration=item.get("duration", ""),
                            severity=item.get("severity", "MODERATE"),
                            vitals=item.get("vitals") or {},
                            age=user.get("age"),
                            language=item.get("language", "en"),
                        )
                        sid = str(uuid.uuid4())
                        con.execute(
                            "INSERT INTO symptom_assessments(id, user_id, dependent_id, language, symptoms_json, duration, severity, medical_history_json, vitals_json, emergency_red_flags_json, is_emergency, urgency_level, recommended_facility, professional_type, guidance_json, summary_text, multilingual_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (sid, user["id"], "", res["language"], json.dumps(res["symptoms"]), res["duration"], res["severity"], "[]", json.dumps(res["vitals"]), json.dumps(res["emergency_red_flags"]), 1 if res["is_emergency"] else 0, res["urgency_level"], res["recommended_facility"], res["professional_type"], json.dumps(res), res["summary_text"], json.dumps(res["multilingual_guidance"]), ts),
                        )
                        synced.append({"offline_client_id": cid, "id": sid, "status": "SYNCED"})
                    elif itype == "careloop_checkin":
                        if cid and con.execute("SELECT id FROM careloop_events WHERE offline_client_id=? AND user_id=?", (cid, user["id"])).fetchone():
                            synced.append({"offline_client_id": cid, "status": "DEDUPLICATED"})
                            continue
                        clid = str(uuid.uuid4())
                        con.execute(
                            "INSERT INTO careloop_events(id, user_id, referral_id, appointment_id, title, status, loop_owner_role, next_action, due_date, offline_client_id, notes, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (clid, user["id"], item.get("referral_id", ""), item.get("appointment_id", ""), item.get("title", "Offline Follow-up"), item.get("status", "IN_PROGRESS"), user["role"], item.get("next_action", ""), item.get("due_date", ""), cid, item.get("notes", "Synced from offline queue"), ts, ts),
                        )
                        synced.append({"offline_client_id": cid, "id": clid, "status": "SYNCED"})
                    else:
                        errors.append({"offline_client_id": cid, "error": f"Unsupported or unauthorized sync item type: {itype}"})
                except Exception as exc:
                    errors.append({"offline_client_id": cid, "error": str(exc)})
            database.append_audit(con, user["id"], "OFFLINE_BATCH_SYNCED", {"synced_count": len(synced), "error_count": len(errors)})
        return {"synced": synced, "errors": errors, "synced_at": ts}

    # --- 13. Self-Service Account Health Data Deletion ---
    @router.delete("/api/auth/my-data")
    def delete_my_health_data(user: dict = Depends(user_from_token)):
        uid = int(user["id"])
        with database.connect() as con:
            for tbl in [
                "symptom_assessments", "medical_timeline_events", "passport_share_tokens",
                "family_care_profiles", "authorized_dependents", "medical_expenses",
                "appointments", "emergency_sos_logs", "healthcare_action_plans",
                "documents", "provisional_assessments", "chat_messages", "chat_conversations",
            ]:
                con.execute(f"DELETE FROM {tbl} WHERE user_id=?", (uid,))
            database.append_audit(con, uid, "USER_HEALTH_DATA_DELETED", {"scope": "self_service"})
        return {"ok": True, "notice": "Personal health records, timelines, share tokens, and uploaded metadata cleared."}

    @router.post("/api/auth/delete-account")
    def delete_account_permanently(body: DeleteAccountBody, user: dict = Depends(user_from_token)):
        """Permanent self-service account & PHI deletion after password reauthentication."""
        if user.get("is_demo"):
            raise HTTPException(403, "Built-in demo showcase accounts cannot be deleted.")
        if body.confirm_text.strip().upper() != "DELETE":
            raise HTTPException(400, "Type DELETE to confirm permanent account removal.")
        if not check_password(body.password, user.get("passhash", "")):
            raise HTTPException(401, "Incorrect password. Reauthentication failed.")

        uid = int(user["id"])
        files_root = Path(getattr(database.settings, "files_dir", Path("."))).resolve()
        paths_to_remove: list[Path] = []
        with database.connect() as con:
            doc_rows = con.execute("SELECT filepath FROM documents WHERE user_id=?", (uid,)).fetchall()
            for r in doc_rows:
                raw_fp = str(r["filepath"] or "").strip()
                if raw_fp:
                    try:
                        p = Path(raw_fp).resolve()
                        if p == files_root or files_root in p.parents:
                            paths_to_remove.append(p)
                    except Exception:
                        pass

            # Delete child records in FK dependency order
            con.execute(
                "DELETE FROM insuracall_turns WHERE session_id IN (SELECT id FROM insuracall_sessions WHERE user_id=?)",
                (uid,),
            )
            con.execute(
                "DELETE FROM workflow_steps WHERE run_id IN (SELECT id FROM workflow_runs WHERE user_id=?)",
                (uid,),
            )
            con.execute(
                "DELETE FROM support_messages WHERE ticket_id IN (SELECT id FROM support WHERE user_id=?)",
                (uid,),
            )
            user_id_tables = [
                "saved_facilities", "phone_otp_challenges", "user_preferences", "insuracall_sessions",
                "caller_phone_pins", "caretwin_simulations", "product_feedback", "careloop_events",
                "voiceback_checks", "consent_records", "healthcare_action_plans", "emergency_sos_logs",
                "appointments", "medical_expenses", "family_care_profiles", "passport_share_tokens",
                "medical_timeline_events", "health_passport_profiles", "symptom_assessments",
                "customer_imported_policies", "saved_plan_comparisons", "user_memory_facts",
                "voice_call_sessions", "claim_packets", "finance_scenarios", "provisional_assessments",
                "authorized_dependents", "extracted_policies", "background_jobs", "workflow_runs",
                "policy_link_requests", "extracted_field_corrections", "customer_profiles",
                "password_reset_requests", "idempotency_keys", "agent_traces", "support_messages",
                "chat_messages", "chat_conversations", "notifications", "evidence_reviews", "appeals",
                "customer_decisions", "offers", "insurance_applications", "policies",
                "documents", "risks", "decisions", "claims", "support",
                "underwriting_reviews", "asha_visits", "asha_households", "referrals",
            ]
            for tbl in user_id_tables:
                cols = database._column_names(con, tbl)
                for col in ("user_id", "sender_user_id", "reviewer_user_id", "asha_user_id", "created_by_user_id", "patient_user_id"):
                    if col in cols:
                        con.execute(f"DELETE FROM {tbl} WHERE {col}=?", (uid,))
            con.execute("DELETE FROM users WHERE id=?", (uid,))

            # Retain non-PII anonymized compliance audit entry (preserves SHA-256 chain integrity)
            anon_hash = hashlib.sha256(f"{uid}:{user.get('username', '')}".encode("utf-8")).hexdigest()[:16]
            database.append_audit(
                con,
                0,
                "ACCOUNT_DELETED_COMPLIANCE",
                {
                    "deleted_account_ref": anon_hash,
                    "retention_policy": "DPDP_ERASURE_WITH_ANONYMIZED_AUDIT_HASH",
                },
            )

        for p in paths_to_remove:
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass
        return {
            "ok": True,
            "account_deleted": True,
            "notice": "Account, uploaded documents, medical history, and tokens permanently deleted. An anonymized compliance audit hash is retained.",
        }

    # --- 14. Persistent Preferences, Accessibility, Legal Disclosures & Onboarding ---
    @router.get("/api/auth/preferences")
    def get_user_preferences(user: dict = Depends(user_from_token)):
        uid = int(user["id"])
        is_demo = bool(user.get("is_demo"))
        ts = now_iso()
        with database.connect() as con:
            row = con.execute("SELECT * FROM user_preferences WHERE user_id=?", (uid,)).fetchone()
            if not row:
                con.execute(
                    """
                    INSERT INTO user_preferences(
                        user_id, preferred_language, accessibility_large_text, accessibility_high_contrast,
                        notify_followups, notify_appointments, notify_security,
                        accepted_terms_at, accepted_privacy_at, accepted_medical_disclaimer_at,
                        onboarding_completed, updated_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (uid, "en", 0, 0, 1, 1, 1, ts if is_demo else "", ts if is_demo else "", ts if is_demo else "", 1 if is_demo else 0, ts),
                )
                row = con.execute("SELECT * FROM user_preferences WHERE user_id=?", (uid,)).fetchone()
        d = dict(row)
        return {
            "user_id": d["user_id"],
            "preferred_language": d["preferred_language"],
            "accessibility_large_text": bool(d["accessibility_large_text"]),
            "accessibility_high_contrast": bool(d["accessibility_high_contrast"]),
            "notify_followups": bool(d["notify_followups"]),
            "notify_appointments": bool(d["notify_appointments"]),
            "notify_security": bool(d["notify_security"]),
            "accepted_terms_at": d["accepted_terms_at"],
            "accepted_privacy_at": d["accepted_privacy_at"],
            "accepted_medical_disclaimer_at": d["accepted_medical_disclaimer_at"],
            "onboarding_completed": bool(d["onboarding_completed"]),
            "updated_at": d["updated_at"],
        }

    @router.put("/api/auth/preferences")
    def update_user_preferences(body: UserPreferencesBody, user: dict = Depends(user_from_token)):
        uid = int(user["id"])
        ts = now_iso()
        with database.connect() as con:
            row = con.execute("SELECT * FROM user_preferences WHERE user_id=?", (uid,)).fetchone()
            cur = dict(row) if row else {
                "preferred_language": "en",
                "accessibility_large_text": 0,
                "accessibility_high_contrast": 0,
                "notify_followups": 1,
                "notify_appointments": 1,
                "notify_security": 1,
                "accepted_terms_at": "",
                "accepted_privacy_at": "",
                "accepted_medical_disclaimer_at": "",
                "onboarding_completed": 0,
            }
            new_lang = body.preferred_language if body.preferred_language is not None else cur["preferred_language"]
            large_txt = int(body.accessibility_large_text) if body.accessibility_large_text is not None else int(cur["accessibility_large_text"])
            hi_con = int(body.accessibility_high_contrast) if body.accessibility_high_contrast is not None else int(cur["accessibility_high_contrast"])
            n_fol = int(body.notify_followups) if body.notify_followups is not None else int(cur["notify_followups"])
            n_app = int(body.notify_appointments) if body.notify_appointments is not None else int(cur["notify_appointments"])
            n_sec = int(body.notify_security) if body.notify_security is not None else int(cur["notify_security"])
            acc_terms = ts if body.accept_terms and not cur.get("accepted_terms_at") else cur.get("accepted_terms_at", "")
            acc_priv = ts if body.accept_privacy and not cur.get("accepted_privacy_at") else cur.get("accepted_privacy_at", "")
            acc_med = ts if body.accept_medical_disclaimer and not cur.get("accepted_medical_disclaimer_at") else cur.get("accepted_medical_disclaimer_at", "")
            onb = int(body.onboarding_completed) if body.onboarding_completed is not None else int(cur["onboarding_completed"])
            con.execute(
                """
                INSERT INTO user_preferences(
                    user_id, preferred_language, accessibility_large_text, accessibility_high_contrast,
                    notify_followups, notify_appointments, notify_security,
                    accepted_terms_at, accepted_privacy_at, accepted_medical_disclaimer_at,
                    onboarding_completed, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET
                    preferred_language=excluded.preferred_language,
                    accessibility_large_text=excluded.accessibility_large_text,
                    accessibility_high_contrast=excluded.accessibility_high_contrast,
                    notify_followups=excluded.notify_followups,
                    notify_appointments=excluded.notify_appointments,
                    notify_security=excluded.notify_security,
                    accepted_terms_at=excluded.accepted_terms_at,
                    accepted_privacy_at=excluded.accepted_privacy_at,
                    accepted_medical_disclaimer_at=excluded.accepted_medical_disclaimer_at,
                    onboarding_completed=excluded.onboarding_completed,
                    updated_at=excluded.updated_at
                """,
                (uid, new_lang, large_txt, hi_con, n_fol, n_app, n_sec, acc_terms, acc_priv, acc_med, onb, ts),
            )
            database.append_audit(con, uid, "USER_PREFERENCES_UPDATED", {"preferred_language": new_lang, "onboarding_completed": bool(onb)})
        return get_user_preferences(user)

    return router
