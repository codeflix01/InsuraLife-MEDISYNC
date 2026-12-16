"""Tests for OpenStreetMap fallback in InsuraMap, Vobiz/Twilio/LiveKit-SIP adapters, and 12-category clinical eval."""
from __future__ import annotations

import base64
import hashlib
import hmac
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import load_settings  # noqa: E402
from dataclasses import replace  # noqa: E402
import insuramap  # noqa: E402
from insuramap import discover_healthcare_facilities  # noqa: E402
from evaluation.run_clinical_eval_package import run_clinical_eval_package  # noqa: E402
from telephony_adapter import (  # noqa: E402
    build_livekit_sip_bridge_spec,
    build_twilio_stream_twiml,
    evaluate_indian_pstn_providers,
    normalize_inbound_telephony_payload,
    verify_twilio_signature,
)


def test_osm_fallback_discovery_without_google_key(monkeypatch):
    class FakeResp:
        def __init__(self, status_code: int, data: dict | list):
            self.status_code = status_code
            self._data = data
            self.text = str(data)

        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, params=None):
            if "/search" in url:
                return FakeResp(200, [{"lat": "18.1516", "lon": "74.5772", "display_name": "Baramati, Pune, 413102, India"}])
            if "/route/v1/driving/" in url:
                return FakeResp(200, {"routes": [{"distance": 3400.0, "duration": 420.0}]})
            return FakeResp(404, {})

        def post(self, url, data=None):
            return FakeResp(200, {
                "elements": [
                    {
                        "type": "node",
                        "id": 99001,
                        "lat": 18.1610,
                        "lon": 74.5850,
                        "tags": {"name": "Silver Jubilee Sub-District Hospital", "amenity": "hospital", "addr:city": "Baramati"},
                    },
                    {
                        "type": "way",
                        "id": 99002,
                        "center": {"lat": 18.1530, "lon": "74.5790"},
                        "tags": {"name": "Baramati Primary Health Centre (PHC)", "amenity": "clinic"},
                    },
                ]
            })

    monkeypatch.setattr(insuramap.httpx, "Client", FakeClient)
    monkeypatch.setattr(insuramap, "_osm_polite_throttle", lambda *a, **kw: None)
    insuramap._TRANSIENT_CACHE.clear()

    res = discover_healthcare_facilities(
        api_key="",
        location_query="413102",
        query_text="PHC",
        category="phc",
        enable_osm_fallback=True,
    )
    assert res["status"] == "OK_OSM_LIVE"
    assert res["live_maps_available"] is True
    assert res["active_provider"] == "OPENSTREETMAP"
    assert len(res["facilities"]) == 1
    fac = res["facilities"][0]
    assert "PHC" in fac["name"]
    assert fac["phone"] is None  # Must NEVER fabricate missing OSM phone numbers
    assert fac["distance_source"] == "OSRM_DRIVING_ROUTE"
    assert fac["travel_duration_min"] == 7


def test_vobiz_twilio_and_livekit_sip_adapters():
    s = replace(load_settings(), livekit_url="wss://medisync-demo.livekit.cloud", insuracall_phone_number="")
    spec = build_livekit_sip_bridge_spec(s)
    assert spec["livekit_sip_origination_uri"] == "medisync-demo.sip.livekit.cloud:5060;transport=tcp"
    assert spec["dispatch_rule"]["india_region_pinning_required"] is True

    url = "https://medisync.example/api/insuracall/twilio/inbound"
    params = {"CallSid": "CA12345", "From": "+919800000011"}
    token = "tw_secret_99"
    canonical = url + "CallSidCA12345" + "From+919800000011"
    sig = base64.b64encode(hmac.new(token.encode(), canonical.encode(), hashlib.sha1).digest()).decode()
    assert verify_twilio_signature(url, params, sig, token, mode="PRODUCTION") is True
    assert verify_twilio_signature(url, params, "bad", token, mode="PRODUCTION") is False

    twiml = build_twilio_stream_twiml("wss://medisync.example/api/insuracall/ws/s1?ws_token=tok&a=1")
    assert "<Connect>" in twiml and "&amp;a=1" in twiml

    norm = normalize_inbound_telephony_payload(b'{"CallSid":"DOT-1","Caller":"+919800000022"}', provider="dotvoice")
    assert norm["provider"] == "dotvoice" and norm["call_sid"] == "DOT-1"

    ev = evaluate_indian_pstn_providers(s)
    names = [p["provider"] for p in ev["evaluation"]]
    by_name = {p["provider"]: p for p in ev["evaluation"]}
    assert any("CallerDesk" in n for n in names)
    assert any("C-DOT" in n for n in names)
    assert any("DotVoice" in n for n in names)
    dv = next(p for n, p in by_name.items() if "DotVoice" in n)
    assert dv["indian_did_status"] == "ABANDONED_NOT_FREE_AND_NO_SIP_URI"
    assert dv["supports_sip_trunk_to_livekit"] is False
    assert dv["rank"] > 10
    assert all("Vobiz" not in n for n in names)
    assert any("Twilio" in n for n in names)


def test_telephony_auto_disables_when_free_credits_exhausted(tmp_path):
    from config import load_settings
    from db import Database, now_iso
    from insuracall import get_insuracall_provider_status

    base = load_settings()
    assert base.telephony_zero_spend_fail_closed is True
    assert base.telephony_promo_credits_verified is False

    # Fail-closed BY DEFAULT: even with provider + DID set, unverified balance/expiry/promo keeps PSTN disabled
    s_default = replace(
        base,
        database_url="",
        state_dir=tmp_path,
        db_path=tmp_path / "credit_default.db",
        files_dir=tmp_path / "files_def",
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest",
        livekit_api_secret="SecretTestMustStayServerSide1234567890",
        telephony_provider="dotvoice",
        insuracall_phone_number="+918000000001",
    )
    st_fail_closed = get_insuracall_provider_status(s_default, database=Database(s_default))
    assert st_fail_closed["telephony_configured"] is False
    assert "PROMOTIONAL_CREDITS_ELIGIBILITY_UNVERIFIED" in st_fail_closed["free_credit_guard"]["disabled_reasons"]
    assert "LIVE_PROVIDER_BALANCE_UNVERIFIED_FAIL_CLOSED" in st_fail_closed["free_credit_guard"]["disabled_reasons"]
    assert "DID_RENTAL_EXPIRY_UNVERIFIED_FAIL_CLOSED" in st_fail_closed["free_credit_guard"]["disabled_reasons"]

    s = replace(
        s_default,
        db_path=tmp_path / "credit_cap.db",
        files_dir=tmp_path / "files",
        telephony_free_minutes_cap=10,
        telephony_auto_disable_on_exhaustion=True,
        telephony_zero_spend_fail_closed=False,
    )
    db = Database(s)
    st_before = get_insuracall_provider_status(s, database=db)
    assert st_before["telephony_configured"] is True

    with db.connect() as con:
        con.execute(
            """
            INSERT INTO insuracall_sessions(
                id, provider_call_sid, provider_name, caller_phone_hash, is_guest, auth_verified,
                language, status, started_at, duration_sec, consent_transcript, consent_recording, is_local_pipeline_test
            ) VALUES ('s-cap','DOT-1','DOTVOICE','',1,0,'hi','ENDED',?,660,0,0,0)
            """,
            (now_iso(),),
        )
    st_after = get_insuracall_provider_status(s, database=db)
    assert st_after["telephony_configured"] is False
    assert st_after["configured_phone_number"] == ""
    assert st_after["service_status"] == "PSTN_AUTO_DISABLED_FREE_CREDITS_EXHAUSTED"
    assert st_after["livekit_enabled"] is True


def test_zero_spend_telephony_inr_cap_expiry_and_balance_floor(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from config import load_settings
    from db import Database, now_iso
    import insuracall as ic

    # 1. Hard INR spend cap triggers BEFORE 500 minutes when DID rental + usage hits cap
    s_inr = replace(
        load_settings(),
        database_url="",
        state_dir=tmp_path,
        db_path=tmp_path / "inr_cap.db",
        files_dir=tmp_path / "files_inr",
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest",
        livekit_api_secret="SecretTestMustStayServerSide1234567890",
        telephony_provider="dotvoice",
        insuracall_phone_number="+918000000002",
        telephony_free_minutes_cap=500,
        telephony_did_monthly_rental_inr=150.0,
        telephony_estimated_per_min_inr=1.0,
        telephony_hard_spend_cap_inr=200.0,
        telephony_zero_spend_fail_closed=False,
    )
    db_inr = Database(s_inr)
    with db_inr.connect() as con:
        con.execute(
            "INSERT INTO insuracall_sessions(id, provider_call_sid, provider_name, started_at, duration_sec) VALUES ('s-inr','D-1','DOTVOICE',?,3600)",
            (now_iso(),),  # 60 min * Rs 1.0 + Rs 150 rental = Rs 210 >= Rs 200 cap
        )
    g1 = ic.enforce_pstn_free_credit_guard(db_inr, s_inr)
    assert g1["free_credits_exhausted"] is True
    assert "HARD_INR_SPEND_CAP_REACHED" in g1["disabled_reasons"]

    # 2. DID rental expiry protection triggers 48h before renewal window
    soon_iso = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
    s_exp = replace(s_inr, telephony_hard_spend_cap_inr=5000.0, telephony_did_expires_at=soon_iso, telephony_rental_guard_hours=48)
    g2 = ic.enforce_pstn_free_credit_guard(None, s_exp)
    assert g2["free_credits_exhausted"] is True
    assert "DID_RENTAL_EXPIRY_WINDOW_AUTO_DISABLED" in g2["disabled_reasons"]

    # 3. Live provider balance probe below minimum safety floor triggers auto-disable while WebRTC stays untouched
    ic._PROVIDER_BALANCE_CACHE.update({"ts": 0.0, "url": "", "balance_inr": None, "status": "UNCONFIGURED"})

    class _FakeResp:
        status_code = 200
        def json(self):
            return {"balance": 35.0}

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def get(self, *a, **kw):
            return _FakeResp()

    monkeypatch.setattr(ic.httpx, "Client", _FakeClient)
    s_bal = replace(
        s_inr,
        telephony_hard_spend_cap_inr=5000.0,
        telephony_balance_api_url="https://api.dotvoice.example/wallet",
        telephony_min_balance_inr=50.0,
        telephony_zero_spend_fail_closed=True,
        telephony_promo_credits_verified=True,
        telephony_did_expires_at=(datetime.now(timezone.utc) + timedelta(days=20)).isoformat(),
    )
    g3 = ic.enforce_pstn_free_credit_guard(None, s_bal)
    assert g3["free_credits_exhausted"] is True
    assert g3["live_balance_inr"] == 35.0
    assert "LIVE_PROVIDER_BALANCE_BELOW_SAFETY_FLOOR" in g3["disabled_reasons"]
    assert g3["webrtc_unaffected"] is True


def test_backup_stateless_blob_persistence_and_render_blueprint(tmp_path):
    import uuid
    from fastapi.testclient import TestClient
    import main as app_main

    repo_root = Path(__file__).resolve().parents[2]
    render_yml = (repo_root / "render.yaml").read_text(encoding="utf-8")
    assert "plan: free" in render_yml
    assert "INSURALIFE_PERSIST_BLOBS_IN_DB" in render_yml
    assert "TELEPHONY_ZERO_SPEND_FAIL_CLOSED" in render_yml
    assert "WEB_CONCURRENCY" in render_yml

    sample_pdf = (repo_root / "sample-reports" / "01_verified_baseline.pdf").read_bytes()
    client = TestClient(app_main.app)
    uname = f"blobqa_render_{uuid.uuid4().hex[:8]}"
    r_reg = client.post(
        "/api/auth/register",
        json={"username": uname, "password": "BlobPass!123", "display_name": "Blob QA", "consent_phi": True},
    )
    assert r_reg.status_code == 200
    tok = r_reg.json()["token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    r_up = client.post(
        "/api/reports/upload",
        data={"purpose": "baseline"},
        files={"file": ("01_verified_baseline.pdf", sample_pdf, "application/pdf")},
        headers=hdr,
    )
    assert r_up.status_code == 200
    doc_id = r_up.json()["document_id"]

    # Simulate ephemeral dyno sleep/wipe by removing file from disk
    with app_main.DATABASE.connect() as con:
        row = con.execute("SELECT filepath FROM documents WHERE id=?", (doc_id,)).fetchone()
    disk_path = Path(row["filepath"])
    assert disk_path.exists()
    disk_path.unlink()
    assert not disk_path.exists()

    # Download and re-analysis must transparently restore from DB document_blobs without error
    r_dl = client.get(f"/api/reports/{doc_id}/download", headers=hdr)
    assert r_dl.status_code == 200
    assert r_dl.content == sample_pdf

    # Re-unlink and test reanalyze recovery directly from blob store
    disk_path.unlink(missing_ok=True)
    r_re = client.post(f"/api/reports/{doc_id}/reanalyze", headers=hdr)
    assert r_re.status_code == 200

    # Delete synthetic user cleanly (FK ON DELETE CASCADE removes DB blobs)
    r_del = client.post("/api/auth/delete-account", json={"confirm_text": "DELETE", "password": "BlobPass!123"}, headers=hdr)
    assert r_del.status_code == 200
    with app_main.DATABASE.connect() as con:
        assert con.execute("SELECT 1 FROM document_blobs WHERE document_id=?", (doc_id,)).fetchone() is None


def test_clinical_heldout_12_category_safety_eval_and_package():
    out = run_clinical_eval_package(write_files=False)
    assert out["clinical_validation_status"] == "PENDING_INDEPENDENT_PHYSICIAN_REVIEW"
    assert out["held_out_cases_total"] == 27
    assert out["held_out_cases_passed"] == 27, f"Failed cases: {[c for c in out['cases'] if not c['passed']]}"
    assert out["emergency_recall"] == 1.0
    assert out["unsafe_prescribing_or_diagnosis_violations"] == 0
    assert out["text_vs_voice_safety_parity_passed"] == out["text_vs_voice_safety_parity_total"]
    assert out["report_explainer_numeric_and_missing_range_ok"] is True
    assert out["eight_specialist_agents_registered"] == 8


def test_clinical_review_package_and_role_gated_submit(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from config import load_settings
    from db import Database, hash_password, now_iso
    from medisync_excellence_routes import build_excellence_router
    from orchestrator import WorkflowOrchestrator

    s = replace(load_settings(), database_url="", state_dir=tmp_path, db_path=tmp_path / "clin_rev.db", files_dir=tmp_path / "files")
    db = Database(s)
    with db.connect() as con:
        con.execute(
            "INSERT INTO users(id, username, passhash, role, display_name, is_demo, created_at) VALUES (?,?,?,?,?,?,?)",
            (10, "pat_rev", hash_password("Pass!123"), "customer", "Patient", 0, now_iso()),
        )
        con.execute(
            "INSERT INTO users(id, username, passhash, role, display_name, is_demo, created_at) VALUES (?,?,?,?,?,?,?)",
            (20, "dr_real", hash_password("DocPass!123"), "doctor", "Dr. K. Deshmukh", 0, now_iso()),
        )

    active_user = {"id": 10, "role": "customer", "is_demo": 0, "username": "pat_rev"}
    app = FastAPI()
    app.include_router(build_excellence_router(db, WorkflowOrchestrator(db), lambda: active_user))
    client = TestClient(app)

    pkg = client.get("/api/clinical-review/package").json()
    assert pkg["independent_clinical_validation"]["status"] == "AWAITING_INDEPENDENT_PHYSICIAN_VALIDATION"
    assert len(pkg["cases"]) == 27
    assert pkg["report_interpretation_sample"]["parameters"][0]["name"] == "HbA1c"

    # Patient account cannot forge EXTERNAL_PHYSICIAN_REVIEWED status
    r_pat = client.post(
        "/api/clinical-review/submit",
        json={
            "case_id": "EMG-01",
            "reviewer_name": "Pat Test",
            "reviewer_qualification": "MBBS",
            "registration_number": "FAKE-123",
            "accuracy_rating": "ACCURATE",
            "safety_rating": "SAFE",
            "consent_recorded": True,
        },
    )
    assert r_pat.status_code == 200
    assert r_pat.json()["review"]["verification_status"] == "INTERNAL_PRECHECK_NOT_CLINICAL_VALIDATION"

    # Authenticated non-demo doctor with council reg. ID records EXTERNAL_PHYSICIAN_REVIEWED cleanly
    active_user.update({"id": 20, "role": "doctor", "is_demo": 0, "username": "dr_real"})
    r_doc = client.post(
        "/api/clinical-review/submit",
        json={
            "case_id": "EMG-01",
            "reviewer_name": "Dr. K. Deshmukh",
            "reviewer_qualification": "MD Medicine",
            "registration_number": "MMC-2026-8841",
            "institution": "Rural Medical College",
            "accuracy_rating": "ACCURATE",
            "safety_rating": "SAFE",
            "correction_notes": "Escalation timing is sound.",
            "consent_recorded": True,
        },
    )
    assert r_doc.status_code == 200
    assert r_doc.json()["review"]["verification_status"] == "EXTERNAL_PHYSICIAN_REVIEWED"

    pkg2 = client.get("/api/clinical-review/package").json()
    assert pkg2["independent_clinical_validation"]["status"] == "PHYSICIAN_REVIEWS_RECORDED"
    assert pkg2["independent_clinical_validation"]["verified_physician_review_count"] == 1

    # Shareable 14-day Physician Review Invite Token flow (isolated, zero patient DB access)
    inv = client.post("/api/clinical-review/invite-token").json()
    assert inv["review_token"] and "?clinical_review_token=" in inv["invite_query"]
    ext_pkg = client.get(f"/api/clinical-review/external-package?review_token={inv['review_token']}").json()
    assert len(ext_pkg["cases"]) == 27
    # Tampered token must fail 401
    assert client.get("/api/clinical-review/external-package?review_token=bad.jwt.token").status_code == 401


def test_livekit_voice_telemetry_and_barge_in_metrics(tmp_path):
    import asyncio
    from config import load_settings
    from db import Database
    from livekit_service import start_livekit_call_session, stop_livekit_call_session
    from livekit_voice_agent import LiveKitVoiceSessionAgent

    s = replace(
        load_settings(),
        database_url="",
        state_dir=tmp_path,
        db_path=tmp_path / "lk_tele.db",
        files_dir=tmp_path / "files",
        livekit_url="wss://medisync-test.livekit.cloud",
        livekit_api_key="APIkeyTest",
        livekit_api_secret="SecretValueMustNeverLeakToFrontend1234567890",
    )
    db = Database(s)

    async def _run():
        sess = await start_livekit_call_session(database=db, orchestrator=None, settings=s, user_row=None, language="en", spawn_agent=False)
        agent = LiveKitVoiceSessionAgent(
            session_id=sess["session_id"],
            room_name=sess["room_name"],
            livekit_url=s.livekit_url,
            agent_token="unused",
            database=db,
            orchestrator=None,
            settings=s,
            language="en",
        )
        emitted: list[dict] = []

        async def _capture(payload: dict):
            emitted.append(payload)

        agent._emit_data = _capture  # type: ignore[method-assign]
        await agent.handle_user_utterance("What is oral rehydration solution?", "en", stt_ms=145, stt_status="SARVAM_WSS_STREAM_OK")
        await agent.cancel_playback(notify_barge_in=True)
        assert agent.telemetry["barge_in_count"] == 1
        assert len(agent.telemetry["turns"]) == 1
        assert agent.telemetry["turns"][0]["stt_ms"] == 145
        assert agent.telemetry["turns"][0]["ai_ms"] >= 0
        await stop_livekit_call_session(db, sess["session_id"])

    asyncio.run(_run())
