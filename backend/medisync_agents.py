"""InsuraLife MEDISYNC — 8 Coordinated Specialist Agents & Unified Healthcare Action Plan.

Coordinates:
  1. Health Assessment Agent      — Deterministic red-flag screening & symptom triage
  2. Multilingual Voice Agent     — EN/HI/MR/TA intent, speech script & navigation routing
  3. Medical Intelligence Agent   — RapidOCR ONNX extraction, parameters & Report Explainer
  4. Document Verification Agent  — 8-axis offline verification, DTI & provenance separation
  5. Emergency Response Agent     — Red-flag escalation, 108/112 helplines & nearest facility
  6. Healthcare Connectivity Agent— PHC/CHC discovery, doctor referral & appointment readiness
  7. Healthcare Affordability Agent— Out-of-pocket costs, insurance coverage & PM-JAY/state schemes
  8. Care Continuity Agent        — Health Passport history, follow-up reminders & Unified Action Plan
"""
from __future__ import annotations
from io import BytesIO
import json
import uuid
from typing import Any
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from db import Database, now_iso
from gov_schemes import assess_government_schemes
from healthcare_directory import VERIFIED_EMERGENCY_NUMBERS, search_facilities
from orchestrator import WorkflowOrchestrator
from report_explainer import explain_medical_report
from symptom_engine import assess_symptoms


class MedisyncCoordinator:
    """Runs coordinated multi-agent workflows and builds the Unified Healthcare Action Plan."""

    def __init__(self, database: Database, orchestrator: WorkflowOrchestrator):
        self.db = database
        self.orchestrator = orchestrator

    def generate_unified_action_plan(
        self,
        *,
        user: dict,
        trigger_source: str = "MANUAL",
        symptom_assessment_id: str | None = None,
        document_id: str | None = None,
        estimated_bill: int = 25000,
        language: str = "en",
    ) -> dict[str, Any]:
        uid = int(user["id"])
        lang = language if language in {"en", "hi", "mr", "ta"} else "en"

        with self.db.connect() as con:
            profile = self.db.get_or_init_profile(con, uid)
            passport = con.execute("SELECT * FROM health_passport_profiles WHERE user_id=?", (uid,)).fetchone()
            passport_dict = dict(passport) if passport else {}

            # Load latest or specified symptom assessment
            sym_row = None
            if symptom_assessment_id:
                sym_row = con.execute("SELECT * FROM symptom_assessments WHERE id=? AND user_id=?", (symptom_assessment_id, uid)).fetchone()
            if not sym_row:
                sym_row = con.execute("SELECT * FROM symptom_assessments WHERE user_id=? ORDER BY created_at DESC LIMIT 1", (uid,)).fetchone()

            # Load latest or specified medical report
            doc_row = None
            if document_id:
                doc_row = con.execute("SELECT * FROM documents WHERE id=? AND user_id=?", (document_id, uid)).fetchone()
            if not doc_row:
                doc_row = con.execute("SELECT * FROM documents WHERE user_id=? ORDER BY uploaded_at DESC LIMIT 1", (uid,)).fetchone()

            all_docs = con.execute("SELECT id, filename, uploaded_at, verification FROM documents WHERE user_id=? ORDER BY uploaded_at DESC LIMIT 12", (uid,)).fetchall()
            timeline = con.execute("SELECT * FROM medical_timeline_events WHERE user_id=? ORDER BY event_date DESC LIMIT 8", (uid,)).fetchall()
            active_policy = self.db.get_active_policy(con, uid)

        # Agent step outputs (real tool execution, zero simulation)
        sym_data = None
        if sym_row:
            sym_data = {
                "id": sym_row["id"],
                "symptoms": json.loads(sym_row["symptoms_json"] or "[]"),
                "duration": sym_row["duration"],
                "severity": sym_row["severity"],
                "is_emergency": bool(sym_row["is_emergency"]),
                "red_flags": json.loads(sym_row["emergency_red_flags_json"] or "[]"),
                "urgency_level": sym_row["urgency_level"],
                "recommended_facility": sym_row["recommended_facility"],
                "professional_type": sym_row["professional_type"],
                "guidance": json.loads(sym_row["guidance_json"] or "{}"),
                "summary_text": sym_row["summary_text"],
            }

        parsed_docs = [
            {"id": d["id"], "name": d["filename"], "uploaded_at": d["uploaded_at"], "verification": json.loads(d["verification"] or "{}")}
            for d in all_docs
        ]
        target_doc = next((d for d in parsed_docs if doc_row and d["id"] == doc_row["id"]), None)
        report_expl = explain_medical_report(target_doc, historical_docs=parsed_docs, language=lang) if target_doc else None

        allergies = json.loads(passport_dict.get("allergies_json") or "[]") if passport_dict else []
        conditions = json.loads(passport_dict.get("chronic_conditions_json") or "[]") if passport_dict else (profile.get("declared_conditions") or [])
        state_val = (passport_dict.get("state") if passport_dict else "") or profile.get("state") or ""
        district_val = (passport_dict.get("district") if passport_dict else "") or profile.get("city") or ""

        # Define concrete orchestrator steps for the 8 specialist agents
        step_results: dict[str, Any] = {}

        def _health_assessment_step():
            if sym_data:
                out = sym_data
            elif target_doc:
                out = assess_symptoms(
                    symptoms=[],
                    free_text="",
                    severity="",
                    medical_history=conditions,
                    age=user.get("age"),
                    language=lang,
                )
                out["summary_text"] = "No acute symptom intake submitted; reviewing uploaded medical report findings and general follow-up safety."
            else:
                out = assess_symptoms(
                    symptoms=[],
                    free_text="",
                    severity="",
                    medical_history=conditions,
                    age=user.get("age"),
                    language=lang,
                )
            step_results["health_assessment"] = out
            return {"urgency_level": out["urgency_level"], "is_emergency": out["is_emergency"]}

        def _medical_intel_step():
            if report_expl:
                step_results["medical_intelligence"] = report_expl
                return {
                    "document_id": report_expl["document_id"],
                    "parameters_count": report_expl["parameters_count"],
                    "out_of_range_count": report_expl["out_of_range_count"],
                }
            step_results["medical_intelligence"] = None
            return {"parameters_count": 0, "note": "No report uploaded yet"}

        def _doc_verification_step():
            if target_doc:
                ver = target_doc["verification"]
                ov = ver.get("offline_verification") or {}
                res = {
                    "document_id": target_doc["id"],
                    "status": ver.get("status", "SOURCE_UNVERIFIED"),
                    "offline_passed": bool(ov.get("passed")),
                    "dti_score": (ver.get("dti") or {}).get("dti_score"),
                    "extraction_confidence": ver.get("extraction_confidence"),
                    "authenticity_note": (
                        "Issuer independently authenticated."
                        if ver.get("status") == "SOURCE_VERIFIED"
                        else "Offline quality & extraction verified; independent lab verification pending (not marked fake)."
                    ),
                }
            else:
                res = {"status": "NO_REPORT", "authenticity_note": "No document attached to this action plan."}
            step_results["document_verification"] = res
            return res

        def _emergency_step():
            is_em = bool((step_results.get("health_assessment") or {}).get("is_emergency"))
            out = {
                "emergency_triggered": is_em,
                "red_flags": (step_results.get("health_assessment") or {}).get("emergency_red_flags") or (step_results.get("health_assessment") or {}).get("red_flags") or [],
                "helplines": VERIFIED_EMERGENCY_NUMBERS[:4],
                "instruction": (
                    "URGENT: Call 108 / 112 immediately and proceed to the nearest Emergency / District Hospital."
                    if is_em
                    else "No acute red flags detected; keep 108 / 112 saved for emergencies."
                ),
            }
            step_results["emergency_response"] = out
            return {"emergency_triggered": is_em}

        def _connectivity_step():
            s = getattr(self.db, "settings", None)
            demo_mode = bool(getattr(s, "demo_mode", False))
            fac_url = getattr(s, "facilities_api_url", "")
            fac_key = getattr(s, "facilities_api_key", "")
            facilities = search_facilities(state=state_val, district=district_val, demo_mode=demo_mode, facilities_api_url=fac_url, facilities_api_key=fac_key)
            if not facilities:
                facilities = search_facilities(state=state_val, demo_mode=demo_mode, facilities_api_url=fac_url, facilities_api_key=fac_key) or search_facilities(demo_mode=demo_mode, facilities_api_url=fac_url, facilities_api_key=fac_key)
            rec_fac = (step_results.get("health_assessment") or {}).get("recommended_facility", "Undetermined")
            out = {
                "recommended_facility_type": rec_fac,
                "recommended_professional": (step_results.get("health_assessment") or {}).get("professional_type", "Medical Officer"),
                "nearby_facilities": facilities[:3],
                "live_directory_status": "LIVE_API" if fac_url else ("SYNTHETIC_DEMO_CATALOG" if demo_mode else "UNAVAILABLE_NO_AUTHORIZED_LIVE_FACILITY_API"),
            }
            step_results["healthcare_connectivity"] = out
            return {"facility_count": len(out["nearby_facilities"]), "recommended_facility_type": rec_fac}

        def _affordability_step():
            schemes = assess_government_schemes(
                state=state_val,
                annual_income=(profile.get("annual_budget") or 0) * 10 if profile.get("annual_budget") else None,
                age=user.get("age"),
                language=lang,
            )
            si = int(active_policy["sum_insured"]) if active_policy else 0
            ded = int(active_policy.get("deductible", 0)) if active_policy else 0
            copay = int(active_policy.get("copay_pct", 0)) if active_policy else 0
            if active_policy and si > 0:
                after_ded = max(0, estimated_bill - ded)
                ins_cover = min(si, int(round(after_ded * (100 - copay) / 100.0)))
                est_oop = max(0, estimated_bill - ins_cover)
                cov_note = f"Active/declared policy ({active_policy.get('product_name')}, ₹{si:,} cover) may offset up to ₹{ins_cover:,} subject to policy wording."
            else:
                ins_cover = 0
                est_oop = estimated_bill
                cov_note = "No active private insurance policy on file; check PM-JAY / state health scheme or Jan Aushadhi generic savings."
            out = {
                "estimated_expense_inr": estimated_bill,
                "potential_insurance_coverage_inr": ins_cover,
                "estimated_out_of_pocket_without_govt_scheme_inr": est_oop,
                "insurance_note": cov_note,
                "relevant_schemes": [
                    {
                        "id": s["id"],
                        "name": s["short_name"],
                        "preliminary_eligibility": s["preliminary_eligibility"],
                        "indicative_benefit": s["indicative_benefit"],
                        "official_url": s["official_url"],
                        "last_verified": s["last_verified"],
                    }
                    for s in schemes["schemes"][:4]
                ],
                "jan_aushadhi_tip": "Ask your doctor for generic equivalents available at Jan Aushadhi Kendras to lower medicine costs.",
            }
            step_results["healthcare_affordability"] = out
            return {"estimated_expense_inr": estimated_bill, "schemes_matched": len(out["relevant_schemes"])}

        def _care_continuity_step():
            followups = [
                {
                    "title": r["title"],
                    "follow_up_date": r["follow_up_date"],
                    "status": r["reminder_status"],
                }
                for r in timeline
                if r["follow_up_date"]
            ]
            out = {
                "medical_history_summary": {
                    "blood_group": passport_dict.get("blood_group", "") if passport_dict else "",
                    "allergies": allergies,
                    "chronic_conditions": conditions,
                    "recent_timeline_count": len(timeline),
                },
                "follow_up_actions": [
                    *(
                        ["Seek emergency care immediately via 108/112."]
                        if (step_results.get("emergency_response") or {}).get("emergency_triggered")
                        else ["Book a PHC/CHC consultation or share your Health Passport QR with the doctor."]
                    ),
                    "Bring your verified/provisional report summary and medicine list to the consultation.",
                    "Check eligibility on beneficiary.nha.gov.in if hospitalization is advised.",
                ],
                "pending_reminders": followups,
            }
            step_results["care_continuity"] = out
            return {"follow_up_actions": len(out["follow_up_actions"])}

        def _voice_step():
            ha = step_results.get("health_assessment") or {}
            me = step_results.get("medical_intelligence") or {}
            af = step_results.get("healthcare_affordability") or {}
            ha_msg = ha.get("guidance_message") or (ha.get("guidance") or {}).get("guidance_message") or ha.get("summary_text") or "Your unified healthcare action plan is ready."
            script_parts = [ha_msg]
            if me:
                script_parts.append(me.get("voice_explanation_script") or "")
            if af.get("relevant_schemes"):
                top_sch = ", ".join(s["name"] for s in af["relevant_schemes"][:2])
                script_parts.append(f"Relevant government support options: {top_sch}.")
            out = {"language": lang, "voice_summary_script": " ".join(p for p in script_parts if p).strip()}
            step_results["multilingual_voice"] = out
            return {"language": lang, "script_chars": len(out["voice_summary_script"])}

        trace = self.orchestrator.run_pipeline(
            uid,
            f"MEDISYNC_UNIFIED_ACTION_PLAN:{trigger_source}",
            [
                ("health_assessment_agent", _health_assessment_step, False),
                ("medical_intelligence_agent", _medical_intel_step, False),
                ("document_verification_agent", _doc_verification_step, False),
                ("emergency_response_agent", _emergency_step, bool((sym_data or {}).get("is_emergency"))),
                ("healthcare_connectivity_agent", _connectivity_step, False),
                ("healthcare_affordability_agent", _affordability_step, False),
                ("care_continuity_agent", _care_continuity_step, False),
                ("multilingual_voice_agent", _voice_step, False),
            ],
        )

        # Combine doctor questions from both symptoms and lab report
        questions = []
        ha_obj = step_results["health_assessment"]
        ha_questions = ha_obj.get("doctor_questions") or (ha_obj.get("guidance") or {}).get("doctor_questions") or []
        ha_guidance_msg = ha_obj.get("guidance_message") or (ha_obj.get("guidance") or {}).get("guidance_message") or ha_obj.get("summary_text", "")
        for q in ha_questions:
            if q not in questions:
                questions.append(q)
        if report_expl:
            for q in (report_expl.get("doctor_questions") or []):
                if q not in questions:
                    questions.append(q)

        ver_status = step_results["document_verification"]["status"]
        plan_payload = {
            "trigger_source": trigger_source,
            "language": lang,
            "patient_reported_symptoms": ha_obj,
            "relevant_medical_history": step_results["care_continuity"]["medical_history_summary"],
            "medical_report_findings": report_expl,
            "document_verification_status": step_results["document_verification"],
            "preliminary_urgency_assessment": {
                "urgency_level": ha_obj["urgency_level"],
                "is_emergency": step_results["emergency_response"]["emergency_triggered"],
                "red_flags": step_results["emergency_response"]["red_flags"],
                "guidance": ha_guidance_msg,
            },
            "recommended_healthcare_facility": step_results["healthcare_connectivity"],
            "questions_for_doctor": questions[:6],
            "affordability_and_schemes": step_results["healthcare_affordability"],
            "follow_up_actions": step_results["care_continuity"]["follow_up_actions"],
            "voice_summary_script": step_results["multilingual_voice"]["voice_summary_script"],
            "evidence_and_assumptions": {
                "evidence_sources": [
                    *(["Symptom assessment intake"] if sym_row else []),
                    *([f"Uploaded report: {report_expl['filename']}"] if report_expl else []),
                    "Rural Health Passport profile & history",
                    "Authoritative Indian Government Schemes Reference (verified 2026-01-15)",
                ],
                "assumptions": [
                    f"Estimated outpatient/episode baseline bill used for illustration: ₹{estimated_bill:,} (editable).",
                    "Preliminary symptom & scheme guidance requires licensed doctor / official portal confirmation.",
                ],
                "verification_status": ver_status,
            },
            "agent_trace": trace,
        }

        plan_id = str(uuid.uuid4())
        ts = now_iso()
        with self.db.connect() as con:
            con.execute(
                """
                INSERT INTO healthcare_action_plans(
                    id, user_id, trigger_source, symptom_assessment_id, document_id,
                    plan_json, verification_status, user_edits_json, share_token_id, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    plan_id,
                    uid,
                    trigger_source,
                    sym_row["id"] if sym_row else "",
                    doc_row["id"] if doc_row else "",
                    json.dumps(plan_payload, default=str),
                    ver_status,
                    "{}",
                    "",
                    ts,
                    ts,
                ),
            )
            self.db.append_audit(
                con,
                uid,
                "UNIFIED_ACTION_PLAN_GENERATED",
                {"plan_id": plan_id, "trigger_source": trigger_source, "trace_id": trace["trace_id"], "urgency": plan_payload["preliminary_urgency_assessment"]["urgency_level"]},
            )
        return {"id": plan_id, "created_at": ts, "updated_at": ts, "verification_status": ver_status, "plan": plan_payload, "user_edits": {}}


def generate_action_plan_pdf(plan_record: dict, patient_name: str = "") -> bytes:
    """Export Unified Healthcare Action Plan as a clean downloadable PDF."""
    plan = plan_record.get("plan") or {}
    edits = plan_record.get("user_edits") or {}
    urg = plan.get("preliminary_urgency_assessment") or {}
    aff = plan.get("affordability_and_schemes") or {}
    fac = plan.get("recommended_healthcare_facility") or {}

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=32, rightMargin=32, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("<b>InsuraLife MEDISYNC — Unified Healthcare Action Plan</b>", styles["Title"]),
        Spacer(1, 6),
        Paragraph(f"Patient: {patient_name or 'Authenticated Patient'} | Plan ID: {str(plan_record.get('id', ''))[:12]} | Status: {plan_record.get('verification_status', '')}", styles["Normal"]),
        Spacer(1, 8),
        Paragraph(f"<b>1. Urgency & Triage:</b> {urg.get('urgency_level', '')} — {urg.get('guidance', '')}", styles["Normal"]),
        Spacer(1, 6),
        Paragraph(f"<b>2. Recommended Facility:</b> {fac.get('recommended_facility_type', '')} ({fac.get('recommended_professional', '')})", styles["Normal"]),
        Spacer(1, 6),
        Paragraph(f"<b>3. Document Verification:</b> {(plan.get('document_verification_status') or {}).get('authenticity_note', '')}", styles["Normal"]),
        Spacer(1, 6),
        Paragraph(f"<b>4. Affordability & Schemes:</b> Est. Expense ₹{aff.get('estimated_expense_inr', 0):,} | {aff.get('insurance_note', '')}", styles["Normal"]),
        Spacer(1, 6),
        Paragraph("<b>5. Questions for Doctor:</b>", styles["Heading3"]),
    ]
    for q in plan.get("questions_for_doctor") or []:
        story.append(Paragraph(f"• {q}", styles["Normal"]))
    story.append(Spacer(1, 6))
    story.append(Paragraph("<b>6. Follow-Up Actions:</b>", styles["Heading3"]))
    for act in plan.get("follow_up_actions") or []:
        story.append(Paragraph(f"• {act}", styles["Normal"]))
    if edits.get("patient_notes"):
        story.append(Spacer(1, 6))
        story.append(Paragraph(f"<b>Patient Notes:</b> {edits['patient_notes']}", styles["Normal"]))
    story.append(Spacer(1, 10))
    story.append(Paragraph("<i>Disclaimer: Preliminary decision-support & navigation aid only. Not a clinical diagnosis or government/insurer approval.</i>", styles["Normal"]))
    doc.build(story)
    return buf.getvalue()
