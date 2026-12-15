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

    norm = normalize_inbound_telephony_payload(b'{"CallSid":"VOB-1","Caller":"+919800000022"}', provider="vobiz")
    assert norm["provider"] == "vobiz" and norm["call_sid"] == "VOB-1"

    ev = evaluate_indian_pstn_providers(s)
    names = [p["provider"] for p in ev["evaluation"]]
    assert any("Vobiz" in n for n in names)
    assert any("Twilio" in n for n in names)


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
