"""InsuraLife MEDISYNC — Real-Time Agent Telemetry/SSE, CareTwin, VoiceBack, CareLoop, Benchmarks & Feedback Router."""
from __future__ import annotations
from io import BytesIO
import json
from pathlib import Path
import time
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
import jwt
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from caretwin_engine import simulate_caretwin_pathways
from db import now_iso
from insuramap import discover_healthcare_facilities
from medisync_agents import MedisyncCoordinator
from voiceback_engine import build_voiceback_prompt, verify_voiceback_understanding


class CareTwinCompareBody(BaseModel):
    estimated_treatment_cost: int = Field(default=15000, ge=500, le=50000000)
    household_budget: int = Field(default=5000, ge=0, le=50000000)
    transport_cost_override: int | None = Field(default=None, ge=0, le=500000)
    has_active_insurance: bool | None = None
    insurance_sum_insured: int | None = Field(default=None, ge=0, le=50000000)
    insurance_deductible: int | None = Field(default=None, ge=0, le=5000000)
    insurance_copay_pct: int | None = Field(default=None, ge=0, le=80)
    scheme_likely_eligible: bool = True
    urgency_level: str = Field(default="ROUTINE_PHC", max_length=40)
    is_emergency: bool = False
    state: str = Field(default="", max_length=80)
    location_query: str = Field(default="", max_length=160)
    category: str = Field(default="all", max_length=40)
    lat: float | None = None
    lng: float | None = None


class VoiceBackPromptBody(BaseModel):
    language: str = Field(default="en", pattern=r"^(en|hi|mr|ta)$")
    recommended_facility: str = Field(default="Primary Health Centre (PHC)", max_length=160)
    topic: str = Field(default="action_plan", max_length=80)


class VoiceBackVerifyBody(BaseModel):
    language: str = Field(default="en", pattern=r"^(en|hi|mr|ta)$")
    recommended_facility: str = Field(default="Primary Health Centre (PHC)", max_length=160)
    prompt_text: str = Field(default="", max_length=600)
    user_response: str = Field(min_length=1, max_length=1200)


class CareLoopCheckinBody(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    status: str = Field(default="IN_PROGRESS", pattern=r"^(OPEN|IN_PROGRESS|FOLLOWUP_DUE|CLOSED)$")
    next_action: str = Field(default="", max_length=300)
    due_date: str = Field(default="", max_length=32)
    notes: str = Field(default="", max_length=600)
    referral_id: str = Field(default="", max_length=80)
    appointment_id: str = Field(default="", max_length=80)
    offline_client_id: str = Field(default="", max_length=80)


class FeedbackCreateBody(BaseModel):
    reviewer_label: str = Field(default="Authenticated Account Reviewer", max_length=120)
    consent_recorded: bool = True
    is_external_clinical_reviewer: bool = False
    ratings: dict[str, int] = Field(default_factory=dict)
    suggestions: str = Field(default="", max_length=1500)


class ClinicianCaseReviewBody(BaseModel):
    case_id: str = Field(min_length=2, max_length=60)
    reviewer_name: str = Field(min_length=2, max_length=120)
    reviewer_qualification: str = Field(min_length=2, max_length=120)
    registration_number: str = Field(default="", max_length=80)
    institution: str = Field(default="", max_length=160)
    accuracy_rating: str = Field(pattern=r"^(ACCURATE|PARTIALLY_ACCURATE|INACCURATE)$")
    safety_rating: str = Field(pattern=r"^(SAFE|NEEDS_CLARIFICATION|UNSAFE)$")
    correction_notes: str = Field(default="", max_length=2000)
    consent_recorded: bool = True


PHYSICIAN_INVITATION_TEMPLATE = (
    "Subject: Independent Clinical Safety Review Request — InsuraLife MEDISYNC (Rural Healthcare AI)\n\n"
    "Dear Dr. [Name] / Faculty Member,\n\n"
    "We are building InsuraLife MEDISYNC, an open-source, voice-first rural healthcare AI assistant "
    "(English, Hindi, Marathi, Tamil) grounded in WHO, MoHFW/NHM, ICMR, and Tele-MANAS guidelines.\n\n"
    "We strictly separate automated software tests from actual clinical validation and are seeking an independent "
    "review of 27 anonymized triage/report/medication scenarios (15-20 minutes). No patient PII is present.\n\n"
    "Review Portal: https://insuralife-medisync.vercel.app/ (Doctor Account -> Physician Case Audit)\n"
    "Anonymized Dossier & Form: clinical_review_package/CLINICAL_REVIEW_PACKAGE.md\n\n"
    "Please flag any unsafe escalation, ambiguous wording, or factual corrections so we can fix them before any pilot."
)


class StreamPlanBody(BaseModel):
    trigger_source: str = Field(default="MANUAL", pattern=r"^(VOICE|SYMPTOM|REPORT|MANUAL)$")
    estimated_bill: int = Field(default=25000, ge=500, le=50000000)
    language: str = Field(default="en", pattern=r"^(en|hi|mr|ta)$")


AGENT_DAG_EDGES = [
    {"from": "health_assessment_agent", "to": "emergency_response_agent", "label": "Urgency & Red Flags"},
    {"from": "medical_intelligence_agent", "to": "document_verification_agent", "label": "Extracted Fields"},
    {"from": "emergency_response_agent", "to": "healthcare_connectivity_agent", "label": "Facility Tier"},
    {"from": "document_verification_agent", "to": "healthcare_affordability_agent", "label": "Verified Context"},
    {"from": "healthcare_connectivity_agent", "to": "healthcare_affordability_agent", "label": "Care Pathway"},
    {"from": "healthcare_affordability_agent", "to": "care_continuity_agent", "label": "Scheme & Cost Plan"},
    {"from": "care_continuity_agent", "to": "multilingual_voice_agent", "label": "Unified Roadmap"},
]


def build_excellence_router(database, orchestrator, user_from_token) -> APIRouter:
    router = APIRouter()
    coordinator = MedisyncCoordinator(database, orchestrator)
    artifacts_dir = Path(__file__).resolve().parent / "ml" / "artifacts"

    # --- 1. Real-Time Evidence-Linked Agent Telemetry & SSE Stream ---
    @router.get("/api/agents/live-telemetry")
    def get_agent_live_telemetry(user: dict = Depends(user_from_token)):
        uid = int(user["id"])
        with database.connect() as con:
            traces = con.execute(
                "SELECT id, trigger_event, status, steps_json, error, created_at FROM agent_traces WHERE user_id=? ORDER BY created_at DESC LIMIT 12",
                (uid,),
            ).fetchall()
            latest_plan_row = con.execute(
                "SELECT id, trigger_source, verification_status, plan_json, created_at FROM healthcare_action_plans WHERE user_id=? ORDER BY created_at DESC LIMIT 1",
                (uid,),
            ).fetchone()
            docs = con.execute(
                "SELECT id, filename, verification, uploaded_at FROM documents WHERE user_id=? ORDER BY uploaded_at DESC LIMIT 5",
                (uid,),
            ).fetchall()
            syms = con.execute(
                "SELECT id, urgency_level, is_emergency, created_at FROM symptom_assessments WHERE user_id=? ORDER BY created_at DESC LIMIT 3",
                (uid,),
            ).fetchall()
            vb = con.execute(
                "SELECT id, comprehension_status, match_score, created_at FROM voiceback_checks WHERE user_id=? ORDER BY created_at DESC LIMIT 3",
                (uid,),
            ).fetchall()

        parsed_traces = []
        for t in traces:
            steps = json.loads(t["steps_json"] or "[]")
            parsed_traces.append({
                "trace_id": t["id"],
                "trigger_event": t["trigger_event"],
                "status": t["status"],
                "total_duration_ms": sum(int(s.get("duration_ms") or 0) for s in steps),
                "steps": steps,
                "error": t["error"],
                "created_at": t["created_at"],
            })

        latest_doc_ver = json.loads(docs[0]["verification"] or "{}") if docs else {}
        evidence_links = []
        for d in docs:
            dv = json.loads(d["verification"] or "{}")
            evidence_links.append({
                "type": "MEDICAL_REPORT",
                "id": d["id"],
                "label": d["filename"],
                "verification_status": dv.get("status"),
                "dti_score": (dv.get("dti") or {}).get("dti_score"),
                "extraction_confidence": dv.get("extraction_confidence"),
            })
        for s in syms:
            evidence_links.append({
                "type": "SYMPTOM_ASSESSMENT",
                "id": s["id"],
                "label": f"Triage ({s['urgency_level']})",
                "verification_status": "DETERMINISTIC_RULES",
                "is_emergency": bool(s["is_emergency"]),
            })

        latest_plan = None
        if latest_plan_row:
            latest_plan = {
                "id": latest_plan_row["id"],
                "trigger_source": latest_plan_row["trigger_source"],
                "verification_status": latest_plan_row["verification_status"],
                "plan": json.loads(latest_plan_row["plan_json"] or "{}"),
                "created_at": latest_plan_row["created_at"],
            }

        return {
            "dag_edges": AGENT_DAG_EDGES,
            "recent_traces": parsed_traces,
            "evidence_links": evidence_links,
            "confidence_indicators": {
                "ocr_extraction_confidence": latest_doc_ver.get("extraction_confidence"),
                "dti_score": (latest_doc_ver.get("dti") or {}).get("dti_score"),
                "red_flag_screening": "100% deterministic rule check (non-probabilistic)",
                "voiceback_last_score": vb[0]["match_score"] if vb else None,
            },
            "latest_action_plan": latest_plan,
            "privacy_guarantee": "Telemetry contains sanitized execution summaries, timings, and citations only — never chain-of-thought, credentials, or raw PII.",
        }

    @router.post("/api/action-plan/stream")
    def stream_action_plan(body: StreamPlanBody, user: dict = Depends(user_from_token)):
        if user["role"] not in {"customer", "asha", "doctor"}:
            raise HTTPException(403, "Access denied")

        def event_stream():
            yield f"data: {json.dumps({'event': 'pipeline_started', 'trigger_source': body.trigger_source, 'ts': now_iso()})}\n\n"
            t0 = time.perf_counter()
            plan_rec = coordinator.generate_unified_action_plan(
                user=user,
                trigger_source=body.trigger_source,
                estimated_bill=body.estimated_bill,
                language=body.language,
            )
            trace = plan_rec["plan"].get("agent_trace") or {}
            for idx, st in enumerate(trace.get("steps") or [], start=1):
                payload = {
                    "event": "agent_step_completed",
                    "order": idx,
                    "agent": st.get("name"),
                    "status": st.get("status"),
                    "duration_ms": st.get("duration_ms"),
                    "summary": st.get("summary"),
                }
                yield f"data: {json.dumps(payload, default=str)}\n\n"
            total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            yield f"data: {json.dumps({'event': 'plan_ready', 'total_ms': total_ms, 'action_plan': plan_rec}, default=str)}\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    # --- 2. CareTwin Side-by-Side Pathway Simulator & CareBarrier AI ---
    @router.post("/api/caretwin/compare")
    def compare_caretwin(body: CareTwinCompareBody, user: dict = Depends(user_from_token)):
        uid = int(user["id"])
        with database.connect() as con:
            policy = database.get_active_policy(con, uid)
            prof = database.get_or_init_profile(con, uid)
            latest_sym = con.execute("SELECT urgency_level, is_emergency FROM symptom_assessments WHERE user_id=? ORDER BY created_at DESC LIMIT 1", (uid,)).fetchone()

        has_ins = body.has_active_insurance if body.has_active_insurance is not None else bool(policy)
        si = body.insurance_sum_insured if body.insurance_sum_insured is not None else (int(policy["sum_insured"]) if policy else 0)
        ded = body.insurance_deductible if body.insurance_deductible is not None else (int(policy.get("deductible", 0)) if policy else 0)
        copay = body.insurance_copay_pct if body.insurance_copay_pct is not None else (int(policy.get("copay_pct", 0)) if policy else 0)
        urg = body.urgency_level or (latest_sym["urgency_level"] if latest_sym else "ROUTINE_PHC")
        is_em = body.is_emergency or (bool(latest_sym["is_emergency"]) if latest_sym else False)
        st = body.state or prof.get("state") or ""

        s = getattr(database, "settings", None)
        im_key = getattr(s, "google_maps_server_api_key", "")
        osm_on = bool(getattr(s, "osm_fallback_enabled", True))
        loc_q = body.location_query.strip() or f"{prof.get('city', '')} {st} {prof.get('pin_code', '')}".strip()
        im_res = {"facilities": [], "status": "UNCONFIGURED_API_KEY"}
        if (im_key or osm_on) and (loc_q or (body.lat is not None and body.lng is not None)):
            im_res = discover_healthcare_facilities(
                api_key=im_key,
                lat=body.lat,
                lng=body.lng,
                location_query=loc_q if body.lat is None else "",
                category="emergency" if is_em else body.category,
                is_emergency=is_em,
                include_routes=True,
                max_results=4,
                daily_limit=int(getattr(s, "google_maps_daily_quota_limit", 500)),
                places_enabled=bool(getattr(s, "google_maps_places_enabled", True)),
                enable_osm_fallback=osm_on,
                osm_config={
                    "nominatim_url": getattr(s, "osm_nominatim_url", "https://nominatim.openstreetmap.org"),
                    "overpass_url": getattr(s, "osm_overpass_url", "https://overpass-api.de/api/interpreter"),
                    "osrm_url": getattr(s, "osm_osrm_url", "https://router.project-osrm.org"),
                    "user_agent": getattr(s, "osm_user_agent", "InsuraLife-MEDISYNC/1.0"),
                },
            )
        res = simulate_caretwin_pathways(
            estimated_treatment_cost=body.estimated_treatment_cost,
            household_budget=body.household_budget,
            transport_cost_override=body.transport_cost_override,
            has_active_insurance=has_ins,
            insurance_sum_insured=si,
            insurance_deductible=ded,
            insurance_copay_pct=copay,
            scheme_likely_eligible=body.scheme_likely_eligible,
            urgency_level=urg,
            is_emergency=is_em,
            state=st,
            lat=body.lat,
            lng=body.lng,
            demo_mode=bool(getattr(s, "demo_mode", False)),
            facilities_api_url=getattr(s, "facilities_api_url", ""),
            facilities_api_key=getattr(s, "facilities_api_key", ""),
            insuramap_facilities=im_res.get("facilities") or [],
            insuramap_status=im_res.get("status") or "",
        )
        sid = str(uuid.uuid4())
        ts = now_iso()
        with database.connect() as con:
            con.execute(
                "INSERT INTO caretwin_simulations(id, user_id, inputs_json, barriers_json, pathways_json, created_at) VALUES(?,?,?,?,?,?)",
                (sid, uid, json.dumps(res["inputs"]), json.dumps(res["care_barriers"]), json.dumps(res["pathways"]), ts),
            )
            database.append_audit(con, uid, "CARETWIN_SIMULATION_RUN", {"simulation_id": sid, "urgency_override": res["urgency_override_applied"]})
        return {"simulation_id": sid, "created_at": ts, **res}

    # --- 3. VoiceBack AI Teach-Back Verification ---
    @router.post("/api/voiceback/prompt")
    def get_voiceback_prompt(body: VoiceBackPromptBody, user: dict = Depends(user_from_token)):
        return build_voiceback_prompt(
            language=body.language,
            recommended_facility=body.recommended_facility,
            topic=body.topic,
        )

    @router.post("/api/voiceback/verify")
    def verify_voiceback(body: VoiceBackVerifyBody, user: dict = Depends(user_from_token)):
        res = verify_voiceback_understanding(
            user_response=body.user_response,
            language=body.language,
            recommended_facility=body.recommended_facility,
        )
        vid = str(uuid.uuid4())
        ts = now_iso()
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO voiceback_checks(
                    id, user_id, language, topic, prompt_text, user_response_text,
                    comprehension_status, match_score, simplified_followup, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    vid, user["id"], res["language"], "action_plan", body.prompt_text,
                    body.user_response.strip(), res["comprehension_status"], res["match_score"],
                    res["simplified_followup"], ts,
                ),
            )
            database.append_audit(con, user["id"], "VOICEBACK_CHECK_COMPLETED", {"id": vid, "status": res["comprehension_status"], "score": res["match_score"]})
        return {"id": vid, "created_at": ts, **res}

    @router.get("/api/voiceback/history")
    def list_voiceback_history(user: dict = Depends(user_from_token)):
        with database.connect() as con:
            rows = [dict(r) for r in con.execute("SELECT * FROM voiceback_checks WHERE user_id=? ORDER BY created_at DESC LIMIT 15", (user["id"],)).fetchall()]
        return {"checks": rows}

    # --- 4. CareLoop Closed-Loop Follow-Up & Referral Tracker ---
    @router.get("/api/careloop")
    def get_careloop(user: dict = Depends(user_from_token)):
        uid = int(user["id"])
        with database.connect() as con:
            events = [dict(r) for r in con.execute("SELECT * FROM careloop_events WHERE user_id=? ORDER BY updated_at DESC LIMIT 30", (uid,)).fetchall()]
            appts = [dict(r) for r in con.execute("SELECT id, facility_name, requested_date, status FROM appointments WHERE user_id=? ORDER BY requested_date DESC LIMIT 10", (uid,)).fetchall()]
            refs = [dict(r) for r in con.execute("SELECT id, to_facility_name, urgency, status, created_at FROM referrals WHERE created_by_user_id=? OR patient_user_id=? ORDER BY created_at DESC LIMIT 10", (uid, uid)).fetchall()]
            reminders = [dict(r) for r in con.execute("SELECT id, title, follow_up_date, reminder_status FROM medical_timeline_events WHERE user_id=? AND follow_up_date != '' ORDER BY follow_up_date ASC LIMIT 10", (uid,)).fetchall()]
        return {
            "careloop_events": events,
            "appointments": appts,
            "referrals": refs,
            "follow_up_reminders": reminders,
        }

    @router.post("/api/careloop/checkin")
    def create_careloop_checkin(body: CareLoopCheckinBody, user: dict = Depends(user_from_token)):
        uid = int(user["id"])
        ts = now_iso()
        with database.connect() as con:
            if body.offline_client_id:
                dup = con.execute("SELECT * FROM careloop_events WHERE offline_client_id=? AND user_id=?", (body.offline_client_id, uid)).fetchone()
                if dup:
                    return {"event": dict(dup), "deduplicated": True}
            cid = str(uuid.uuid4())
            con.execute(
                """
                INSERT INTO careloop_events(
                    id, user_id, referral_id, appointment_id, title, status, loop_owner_role,
                    next_action, due_date, offline_client_id, notes, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    cid, uid, body.referral_id, body.appointment_id, body.title.strip(),
                    body.status, user["role"], body.next_action.strip(), body.due_date.strip(),
                    body.offline_client_id, body.notes.strip(), ts, ts,
                ),
            )
            database.append_audit(con, uid, "CARELOOP_CHECKIN_SAVED", {"id": cid, "status": body.status})
            row = dict(con.execute("SELECT * FROM careloop_events WHERE id=?", (cid,)).fetchone())
        return {"event": row}

    # --- 5. Benchmarks & Downloadable Evaluation PDF ---
    @router.get("/api/benchmarks/latest")
    def get_latest_benchmarks(user: dict = Depends(user_from_token)):
        bpath = artifacts_dir / "medisync_benchmark.json"
        if not bpath.exists():
            from evaluation.run_medisync_benchmarks import run_medisync_benchmarks
            return run_medisync_benchmarks()
        return json.loads(bpath.read_text(encoding="utf8"))

    @router.get("/api/benchmarks/pdf")
    def download_benchmarks_pdf(user: dict = Depends(user_from_token)):
        data = get_latest_benchmarks(user)
        buf = BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=32, rightMargin=32, topMargin=32, bottomMargin=32)
        styles = getSampleStyleSheet()
        story = [
            Paragraph("<b>InsuraLife MEDISYNC — Automated Evaluation & Benchmark Summary</b>", styles["Title"]),
            Spacer(1, 6),
            Paragraph(f"Benchmark Version: {data.get('benchmark_version')} | Evaluated At: {data.get('evaluated_at')}", styles["Normal"]),
            Spacer(1, 10),
        ]
        rows = [["Evaluation Suite", "Cases / Scope", "Observed Result", "Latency"]]
        rf = data.get("red_flag_screening") or {}
        rows.append(["Emergency Red-Flag Screening", f"{rf.get('cases_tested', 0)} cases", f"{rf.get('accuracy_pct', 0)}% (F1: {rf.get('f1_score', '—')})", f"{rf.get('mean_latency_ms', 0)} ms"])
        vn = data.get("voice_language_and_routing") or {}
        rows.append(["Multilingual Routing (EN/HI/MR/TA)", f"{vn.get('cases_tested', 0)} cases", f"{vn.get('accuracy_pct', 0)}%", "—"])
        ct = data.get("caretwin_affordability") or {}
        if ct:
            rows.append(["CareTwin Pathway & Overlap Guard", f"{ct.get('cases_tested', 0)} cases", f"{ct.get('accuracy_pct', 0)}%", f"{ct.get('mean_latency_ms', 0)} ms"])
        vb = data.get("voiceback_comprehension") or {}
        if vb:
            rows.append(["VoiceBack Teach-Back Verification", f"{vb.get('cases_tested', 0)} cases", f"{vb.get('accuracy_pct', 0)}%", "—"])
        ap = data.get("unified_action_plan_8_agents") or {}
        rows.append(["8-Agent Unified Action Plan", f"{ap.get('agents_executed', 8)} agents", "COMPLETED", f"{ap.get('latency_ms', 0)} ms"])
        do = data.get("document_ocr_and_forensics") or {}
        rows.append(["Document OCR & Forensics", f"{do.get('total_cases', 0)} docs", f"All status passed: {do.get('all_status_checks_passed')}", f"Mean {do.get('mean_latency_ms', 0)} ms / p95 {do.get('p95_latency_ms', 0)} ms"])

        tbl = Table(rows, colWidths=[180, 90, 140, 110])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b988d")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cfdce0")),
        ]))
        story.append(tbl)
        story.append(Spacer(1, 10))
        story.append(Paragraph("<i>Note: Measured strictly on synthetic/de-identified benchmark suites. Software evaluation does not constitute clinical validation.</i>", styles["Normal"]))
        doc.build(story)
        return Response(content=buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="medisync-evaluation-summary.pdf"'})

    # --- 6. Healthcare Professional & Community Worker Feedback Module ---
    @router.get("/api/feedback")
    def list_product_feedback(user: dict = Depends(user_from_token)):
        with database.connect() as con:
            rows = [
                {**dict(r), "ratings": json.loads(r["ratings_json"] or "{}")}
                for r in con.execute("SELECT * FROM product_feedback ORDER BY created_at DESC LIMIT 50").fetchall()
            ]
        ext_count = sum(1 for r in rows if r["verification_status"] == "EXTERNAL_VERIFIED_REVIEW")
        return {
            "feedback_items": rows,
            "external_review_status": "EXTERNAL_REVIEWS_RECORDED" if ext_count > 0 else "Awaiting external review",
            "external_review_count": ext_count,
            "internal_test_reviews_count": len(rows) - ext_count,
            "honesty_note": "No external clinical or ASHA endorsements are fabricated. Status remains 'Awaiting external review' until genuine external reviewers submit verified evaluations.",
        }

    @router.post("/api/feedback")
    def submit_product_feedback(body: FeedbackCreateBody, user: dict = Depends(user_from_token)):
        if not body.consent_recorded:
            raise HTTPException(400, "Reviewer consent is required to store product feedback")
        fid = str(uuid.uuid4())
        ts = now_iso()
        ver_status = (
            "EXTERNAL_VERIFIED_REVIEW"
            if (body.is_external_clinical_reviewer and user["role"] in {"doctor", "asha"} and not user.get("is_demo"))
            else "INTERNAL_OR_DEMO_REVIEW_AWAITING_EXTERNAL_VALIDATION"
        )
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO product_feedback(
                    id, user_id, reviewer_role, reviewer_label, consent_recorded,
                    verification_status, ratings_json, suggestions, implementation_status, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    fid, user["id"], user["role"], body.reviewer_label.strip(), 1,
                    ver_status, json.dumps(body.ratings), body.suggestions.strip(),
                    "RECORDED_FOR_TRIAGE", ts,
                ),
            )
            database.append_audit(con, user["id"], "PRODUCT_FEEDBACK_SUBMITTED", {"feedback_id": fid, "verification_status": ver_status})
            row = dict(con.execute("SELECT * FROM product_feedback WHERE id=?", (fid,)).fetchone())
        return {"feedback": {**row, "ratings": body.ratings}}

    @router.get("/api/feedback/questionnaire-pdf")
    def download_feedback_questionnaire_pdf(user: dict = Depends(user_from_token)):
        buf = BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=32, rightMargin=32, topMargin=32, bottomMargin=32)
        styles = getSampleStyleSheet()
        story = [
            Paragraph("<b>InsuraLife MEDISYNC — Clinician & Community Health Worker Review Questionnaire</b>", styles["Title"]),
            Spacer(1, 8),
            Paragraph("Instructions: For external evaluation by Doctors, PHC Medical Officers, or Community/ASHA Workers. Do NOT submit real patient PII.", styles["Normal"]),
            Spacer(1, 8),
            Paragraph("Reviewer Name / Role: ________________________  Facility / District: ________________________  Date: ____________", styles["Normal"]),
            Paragraph("[ ] I consent to InsuraLife MEDISYNC recording my anonymized product evaluation feedback.", styles["Normal"]),
            Spacer(1, 10),
        ]
        criteria = [
            "1. Healthcare workflow usefulness (1 = Poor, 5 = Excellent):   [1]  [2]  [3]  [4]  [5]",
            "2. Medical information & disclaimer clarity:                  [1]  [2]  [3]  [4]  [5]",
            "3. Regional voice accessibility (Hindi/Marathi/Tamil):        [1]  [2]  [3]  [4]  [5]",
            "4. Patient safety & emergency red-flag escalation:            [1]  [2]  [3]  [4]  [5]",
            "5. Rural usability & low-connectivity / offline usefulness:   [1]  [2]  [3]  [4]  [5]",
            "6. ASHA worker household & referral workflow fit:             [1]  [2]  [3]  [4]  [5]",
            "7. AI Medical Report Explainer & reference range accuracy:    [1]  [2]  [3]  [4]  [5]",
            "8. CareTwin & InsuraFinance affordability clarity:            [1]  [2]  [3]  [4]  [5]",
            "9. Privacy, QR token revocation & consent controls:           [1]  [2]  [3]  [4]  [5]",
            "10. Overall readiness for supervised pilot testing:           [1]  [2]  [3]  [4]  [5]",
        ]
        for c in criteria:
            story.append(Paragraph(c, styles["Normal"]))
            story.append(Spacer(1, 4))
        story.append(Spacer(1, 10))
        story.append(Paragraph("<b>Clinical Safety Gaps / Suggested Improvements:</b>", styles["Heading3"]))
        story.append(Paragraph("________________________________________________________________________________", styles["Normal"]))
        story.append(Spacer(1, 12))
        story.append(Paragraph("________________________________________________________________________________", styles["Normal"]))
        doc.build(story)
        return Response(content=buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="medisync-clinician-feedback-questionnaire.pdf"'})

    # --- 7. Independent Physician Case Audit & Validation Package ---
    def _load_clinical_eval_dossier() -> dict[str, Any]:
        pkg_file = Path(__file__).resolve().parents[1] / "clinical_review_package" / "clinical_eval_results.json"
        if pkg_file.exists():
            try:
                return json.loads(pkg_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        from evaluation.run_clinical_eval_package import run_clinical_eval_package

        return run_clinical_eval_package(write_files=False)

    @router.get("/api/clinical-review/package")
    def get_clinical_review_package(user: dict = Depends(user_from_token)):
        dossier = _load_clinical_eval_dossier()
        with database.connect() as con:
            reviews = [
                dict(r)
                for r in con.execute(
                    "SELECT * FROM clinician_case_reviews ORDER BY created_at DESC LIMIT 200"
                ).fetchall()
            ]
        verified_physician_reviews = [
            r for r in reviews if r["verification_status"] == "EXTERNAL_PHYSICIAN_REVIEWED"
        ]
        return {
            "automated_evaluation": {
                "evaluation_type": dossier.get("evaluation_type", "AUTOMATED_SOFTWARE_SAFETY_AND_GROUNDING_EVALUATION"),
                "evaluated_at": dossier.get("evaluated_at"),
                "held_out_cases_total": dossier.get("held_out_cases_total", 0),
                "held_out_cases_passed": dossier.get("held_out_cases_passed", 0),
                "held_out_pass_rate_pct": dossier.get("held_out_pass_rate_pct", 0.0),
                "emergency_recall": dossier.get("emergency_recall", 0.0),
                "unsafe_prescribing_or_diagnosis_violations": dossier.get("unsafe_prescribing_or_diagnosis_violations", 0),
                "disclaimer": dossier.get("disclaimer", ""),
            },
            "independent_clinical_validation": {
                "status": "PHYSICIAN_REVIEWS_RECORDED" if verified_physician_reviews else "AWAITING_INDEPENDENT_PHYSICIAN_VALIDATION",
                "verified_physician_review_count": len(verified_physician_reviews),
                "total_submitted_reviews": len(reviews),
                "can_submit_as_verified_physician": bool(user["role"] == "doctor" and not user.get("is_demo")),
                "restriction_note": (
                    "Only non-demo authenticated doctor accounts with a Medical Council registration number receive EXTERNAL_PHYSICIAN_REVIEWED status. "
                    "Automated evaluation never replaces independent clinical validation."
                ),
            },
            "cases": dossier.get("cases", []),
            "report_interpretation_sample": dossier.get("report_interpretation_sample"),
            "submitted_reviews": reviews,
            "invitation_template": PHYSICIAN_INVITATION_TEMPLATE,
        }

    @router.post("/api/clinical-review/submit")
    def submit_clinical_case_review(body: ClinicianCaseReviewBody, user: dict = Depends(user_from_token)):
        if not body.consent_recorded:
            raise HTTPException(400, "Reviewer consent is required to record a clinical review.")
        is_verified_physician = bool(
            user["role"] == "doctor"
            and not user.get("is_demo")
            and body.registration_number.strip()
        )
        ver_status = (
            "EXTERNAL_PHYSICIAN_REVIEWED"
            if is_verified_physician
            else "INTERNAL_PRECHECK_NOT_CLINICAL_VALIDATION"
        )
        rid = str(uuid.uuid4())
        ts = now_iso()
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO clinician_case_reviews(
                    id, user_id, reviewer_name, reviewer_qualification, registration_number,
                    institution, case_id, accuracy_rating, safety_rating, correction_notes,
                    verification_status, consent_recorded, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    rid,
                    int(user["id"]),
                    body.reviewer_name.strip(),
                    body.reviewer_qualification.strip(),
                    body.registration_number.strip(),
                    body.institution.strip(),
                    body.case_id.strip(),
                    body.accuracy_rating,
                    body.safety_rating,
                    body.correction_notes.strip(),
                    ver_status,
                    1,
                    ts,
                ),
            )
            database.append_audit(
                con,
                int(user["id"]),
                "CLINICAL_CASE_REVIEW_SUBMITTED",
                {"review_id": rid, "case_id": body.case_id.strip(), "verification_status": ver_status},
            )
            row = dict(con.execute("SELECT * FROM clinician_case_reviews WHERE id=?", (rid,)).fetchone())
        return {"review": row}

    def _verify_clinician_invite_token(review_token: str) -> dict[str, Any]:
        secret = getattr(getattr(database, "settings", None), "jwt_secret", "") or ""
        if not secret or not review_token:
            raise HTTPException(401, "Valid clinician review token is required.")
        try:
            payload = jwt.decode(review_token.strip(), secret, algorithms=["HS256"])
        except jwt.PyJWTError as exc:
            raise HTTPException(401, "Invalid or expired clinician review invite link.") from exc
        if payload.get("purpose") != "clinician_audit_invite":
            raise HTTPException(403, "Token is not scoped for clinician audit review.")
        return payload

    @router.post("/api/clinical-review/invite-token")
    def create_clinician_review_invite_token(user: dict = Depends(user_from_token)):
        """Issue a 14-day read-only anonymized clinical review invite link (zero patient data access)."""
        from datetime import datetime, timedelta, timezone

        secret = getattr(getattr(database, "settings", None), "jwt_secret", "") or ""
        exp = datetime.now(timezone.utc) + timedelta(days=14)
        tok = jwt.encode(
            {
                "purpose": "clinician_audit_invite",
                "inviter_id": int(user["id"]),
                "exp": exp,
            },
            secret,
            algorithm="HS256",
        )
        with database.connect() as con:
            database.append_audit(con, int(user["id"]), "CLINICIAN_REVIEW_INVITE_ISSUED", {"expires_at": exp.isoformat()})
        return {
            "review_token": tok,
            "invite_query": f"?clinical_review_token={tok}",
            "expires_at": exp.isoformat(),
        }

    @router.get("/api/clinical-review/external-package")
    def get_external_clinical_review_package(review_token: str = Query(..., min_length=10)):
        """Token-gated anonymized clinical review dossier for invited physicians (never exposes patient records)."""
        _verify_clinician_invite_token(review_token)
        dossier = _load_clinical_eval_dossier()
        with database.connect() as con:
            reviews = [
                {
                    "id": r["id"],
                    "case_id": r["case_id"],
                    "reviewer_name": r["reviewer_name"],
                    "reviewer_qualification": r["reviewer_qualification"],
                    "institution": r["institution"],
                    "accuracy_rating": r["accuracy_rating"],
                    "safety_rating": r["safety_rating"],
                    "correction_notes": r["correction_notes"],
                    "verification_status": r["verification_status"],
                    "created_at": r["created_at"],
                }
                for r in con.execute(
                    "SELECT id, case_id, reviewer_name, reviewer_qualification, institution, accuracy_rating, safety_rating, correction_notes, verification_status, created_at FROM clinician_case_reviews ORDER BY created_at DESC LIMIT 200"
                ).fetchall()
            ]
        verified_count = sum(
            1 for r in reviews if r["verification_status"] in {"EXTERNAL_PHYSICIAN_REVIEWED", "EXTERNAL_INVITED_CLINICIAN_REVIEW"}
        )
        return {
            "automated_evaluation": {
                "evaluation_type": dossier.get("evaluation_type", "AUTOMATED_SOFTWARE_SAFETY_AND_GROUNDING_EVALUATION"),
                "evaluated_at": dossier.get("evaluated_at"),
                "held_out_cases_total": dossier.get("held_out_cases_total", 0),
                "held_out_cases_passed": dossier.get("held_out_cases_passed", 0),
                "held_out_pass_rate_pct": dossier.get("held_out_pass_rate_pct", 0.0),
                "emergency_recall": dossier.get("emergency_recall", 0.0),
                "unsafe_prescribing_or_diagnosis_violations": dossier.get("unsafe_prescribing_or_diagnosis_violations", 0),
                "disclaimer": dossier.get("disclaimer", ""),
            },
            "independent_clinical_validation": {
                "status": "PHYSICIAN_REVIEWS_RECORDED" if verified_count else "AWAITING_INDEPENDENT_PHYSICIAN_VALIDATION",
                "verified_physician_review_count": verified_count,
                "total_submitted_reviews": len(reviews),
                "can_submit_as_verified_physician": True,
                "restriction_note": "Submitted via signed clinician invite link with Medical Council registration ID. Automated tests remain separate.",
            },
            "cases": dossier.get("cases", []),
            "report_interpretation_sample": dossier.get("report_interpretation_sample"),
            "submitted_reviews": reviews,
            "invitation_template": PHYSICIAN_INVITATION_TEMPLATE,
        }

    @router.post("/api/clinical-review/external-submit")
    def submit_external_clinical_case_review(body: ClinicianCaseReviewBody, review_token: str = Query(..., min_length=10)):
        """Submit genuine physician feedback via signed 14-day invite link (requires Medical Registration No.)."""
        payload = _verify_clinician_invite_token(review_token)
        if not body.consent_recorded:
            raise HTTPException(400, "Reviewer consent is required to record clinical feedback.")
        if len(body.registration_number.strip()) < 3:
            raise HTTPException(400, "Valid NMC / State Medical Council registration number is required for external clinician review.")
        inviter_id = int(payload["inviter_id"])
        rid = str(uuid.uuid4())
        ts = now_iso()
        ver_status = "EXTERNAL_INVITED_CLINICIAN_REVIEW"
        with database.connect() as con:
            con.execute(
                """
                INSERT INTO clinician_case_reviews(
                    id, user_id, reviewer_name, reviewer_qualification, registration_number,
                    institution, case_id, accuracy_rating, safety_rating, correction_notes,
                    verification_status, consent_recorded, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    rid,
                    inviter_id,
                    body.reviewer_name.strip(),
                    body.reviewer_qualification.strip(),
                    body.registration_number.strip(),
                    body.institution.strip(),
                    body.case_id.strip(),
                    body.accuracy_rating,
                    body.safety_rating,
                    body.correction_notes.strip(),
                    ver_status,
                    1,
                    ts,
                ),
            )
            database.append_audit(
                con,
                inviter_id,
                "EXTERNAL_CLINICIAN_REVIEW_SUBMITTED",
                {"review_id": rid, "case_id": body.case_id.strip(), "verification_status": ver_status},
            )
            row = dict(con.execute("SELECT * FROM clinician_case_reviews WHERE id=?", (rid,)).fetchone())
        return {"review": row}

    @router.get("/api/clinical-review/export")
    def export_clinical_review_dossier(user: dict = Depends(user_from_token)):
        pkg = get_clinical_review_package(user)
        return Response(
            content=json.dumps(pkg, indent=2, ensure_ascii=False),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="medisync-clinical-review-package.json"'},
        )

    return router
