"""InsuraMap Live Google Maps Integration, Rural Expansion, Emergency Ranking & Compliance Tests."""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
import httpx

import insuramap
import main
from caretwin_engine import simulate_caretwin_pathways
from insuracall import process_insuracall_turn
from insuramap import (
    discover_healthcare_facilities,
    geocode_location,
    get_place_details,
    infer_facility_intent,
)


def _reg(client: TestClient, tag: str) -> dict:
    uname = f"imap_{tag}_{uuid.uuid4().hex[:6]}"
    r = client.post(
        "/api/auth/register",
        json={
            "username": uname,
            "password": "StrongPass!2026",
            "display_name": f"MapUser {tag}",
            "email": f"{uname}@example.org",
            "consent_phi": True,
        },
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_unconfigured_api_returns_zero_fake_hospitals_and_external_fallback():
    res = discover_healthcare_facilities(api_key="", location_query="413102", query_text="maternity hospital")
    assert res["status"] == "UNCONFIGURED_API_KEY"
    assert res["live_maps_available"] is False
    assert res["facilities"] == []
    assert "google.com/maps/search" in res["external_google_maps_search_url"]
    assert res["resolved_category"] == "maternity"


def test_ai_facility_intent_mapping_and_emergency_priority():
    assert infer_facility_intent(query="child high fever vaccination")["category"] == "pediatric"
    assert infer_facility_intent(query="pregnant woman antenatal checkup")["category"] == "maternity"
    assert infer_facility_intent(query="cbc blood test laboratory")["category"] == "diagnostic_lab"
    assert infer_facility_intent(query="jan aushadhi pharmacy medicine")["category"] == "pharmacy"
    em = infer_facility_intent(query="severe chest pain bleeding")
    assert em["category"] == "emergency" and em["is_emergency"] is True


def test_google_maps_live_pipeline_with_transport_mock_and_rural_radius_expansion(monkeypatch):
    class FakeResp:
        def __init__(self, status_code: int, data: dict):
            self.status_code = status_code
            self._data = data
            self.text = str(data)

        def json(self):
            return self._data

    call_log = {"nearby_radii": []}

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, params=None, headers=None):
            if "geocode/json" in url:
                assert params.get("components") == "country:IN|postal_code:413102"
                return FakeResp(200, {
                    "status": "OK",
                    "results": [{"formatted_address": "Baramati, MH 413102, India", "place_id": "geo-1", "geometry": {"location": {"lat": 18.1516, "lng": 74.5772}}}],
                })
            if "places.googleapis.com/v1/places/" in url:
                return FakeResp(200, {
                    "id": "ChIJ-Hosp-A",
                    "displayName": {"text": "Sub-District Rural Hospital Baramati"},
                    "formattedAddress": "Station Rd, Baramati 413102",
                    "location": {"latitude": 18.155, "longitude": 74.580},
                    "regularOpeningHours": {"openNow": True, "weekdayDescriptions": ["Mon-Sun: Open 24 hours"]},
                    "nationalPhoneNumber": "+91 2112 222000",
                    "rating": 3.8,
                    "userRatingCount": 42,
                    "businessStatus": "OPERATIONAL",
                })
            return FakeResp(404, {})

        def post(self, url, json=None, headers=None):
            if "searchText" in url or "searchNearby" in url:
                rad = (json or {}).get("locationBias", {}).get("circle", {}).get("radius") or (json or {}).get("locationRestriction", {}).get("circle", {}).get("radius")
                call_log["nearby_radii"].append(rad)
                if rad <= 5000:
                    return FakeResp(200, {"places": []})  # Force rural radius expansion!
                return FakeResp(200, {
                    "places": [
                        {
                            "id": "ChIJ-Far-HighRated",
                            "displayName": {"text": "Far Private Hospital"},
                            "formattedAddress": "25 km Highway",
                            "location": {"latitude": 18.35, "longitude": 74.75},
                            "rating": 4.9,
                            "userRatingCount": 500,
                            "regularOpeningHours": {"openNow": True},
                            "businessStatus": "OPERATIONAL",
                        },
                        {
                            "id": "ChIJ-Near-Emergency",
                            "displayName": {"text": "Nearest Trauma & Govt Hospital"},
                            "formattedAddress": "Main Rd, Baramati 413102",
                            "location": {"latitude": 18.154, "longitude": 74.579},
                            "rating": 3.5,
                            "userRatingCount": 60,
                            "nationalPhoneNumber": "02112-222111",
                            "regularOpeningHours": {"openNow": True},
                            "businessStatus": "OPERATIONAL",
                        },
                    ]
                })
            if "computeRoutes" in url:
                d_lat = json["destination"]["location"]["latLng"]["latitude"]
                meters = 2100 if d_lat < 18.2 else 28400
                dur = "300s" if d_lat < 18.2 else "2400s"
                return FakeResp(200, {"routes": [{"distanceMeters": meters, "duration": dur}]})
            return FakeResp(404, {})

    insuramap._TRANSIENT_CACHE.clear()
    monkeypatch.setattr(insuramap.httpx, "Client", FakeClient)

    res = discover_healthcare_facilities(
        api_key="test-google-key-mocked",
        location_query="413102",
        query_text="severe chest pain emergency",
        radius_m=5000,
        is_emergency=True,
    )
    assert res["status"] == "OK_LIVE"
    assert res["radius_expanded"] is True
    assert res["radius_used_m"] == 15000
    assert res["count"] == 2
    # Emergency MUST rank closer/faster open hospital #1 regardless of lower rating!
    assert res["facilities"][0]["place_id"] == "ChIJ-Near-Emergency"
    assert res["facilities"][0]["distance_km"] == 2.1
    assert res["facilities"][0]["travel_duration_min"] == 5
    assert res["facilities"][0]["distance_source"] == "GOOGLE_ROUTES_API"

    # Place Details live test
    det = get_place_details(place_id="ChIJ-Hosp-A", api_key="test-google-key-mocked")
    assert det["ok"] is True
    assert det["open_now"] is True

    # CareTwin uses actual distance/time when InsuraMap results passed
    ct = simulate_caretwin_pathways(
        estimated_treatment_cost=20000,
        household_budget=3000,
        is_emergency=True,
        urgency_level="EMERGENCY_IMMEDIATE",
        insuramap_facilities=res["facilities"],
        insuramap_status=res["status"],
    )
    assert ct["insuramap_status"] == "OK_LIVE"
    assert ct["pathways"][0]["travel_distance_km"] == 2.1


def test_google_maps_error_handling_invalid_key_and_quota(monkeypatch):
    class ErrResp:
        def __init__(self, code, payload):
            self.status_code = code
            self._p = payload
            self.text = str(payload)

        def json(self):
            return self._p

    class BadKeyClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url, **kw): return ErrResp(403, {"status": "REQUEST_DENIED", "error_message": "API key not valid"})

    insuramap._TRANSIENT_CACHE.clear()
    monkeypatch.setattr(insuramap.httpx, "Client", BadKeyClient)
    g = geocode_location(location_query="Pune", api_key="bad-key")
    assert g["ok"] is False and g["status"] == "INVALID_API_KEY"

    class QuotaClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url, **kw): return ErrResp(429, {"status": "OVER_QUERY_LIMIT"})

    insuramap._TRANSIENT_CACHE.clear()
    monkeypatch.setattr(insuramap.httpx, "Client", QuotaClient)
    q = geocode_location(location_query="Mulshi", api_key="quota-key")
    assert q["ok"] is False and q["status"] == "QUOTA_EXCEEDED"


def test_api_saved_facilities_isolation_and_server_key_never_leaked():
    with TestClient(main.app) as client:
        h1 = _reg(client, "u1")
        h2 = _reg(client, "u2")

        cfg = client.get("/api/insuramap/config", headers=h1)
        assert cfg.status_code == 200
        d = cfg.json()
        assert "server_api_key" not in str(d)

        sv = client.post(
            "/api/insuramap/saved",
            headers=h1,
            json={"place_id": "ChIJ-Saved-1", "facility_name": "Rural Hospital", "category": "government_hospital"},
        )
        assert sv.status_code == 200

        # Strict isolation across user accounts
        l1 = client.get("/api/insuramap/saved", headers=h1).json()["saved_facilities"]
        l2 = client.get("/api/insuramap/saved", headers=h2).json()["saved_facilities"]
        assert len(l1) == 1 and l1[0]["place_id"] == "ChIJ-Saved-1"
        assert len(l2) == 0

        # Telephone InsuraCall asks for location instead of faking GPS
        wb = client.post("/api/insuracall/webhook/inbound", json={"CallSid": f"IMAP-CALL-{uuid.uuid4().hex[:6]}", "From": "+919820011220"}).json()
        turn = process_insuracall_turn(
            database=main.DATABASE,
            orchestrator=main.ORCHESTRATOR,
            session_id=wb["session_id"],
            caller_text="Find a hospital near me",
            requested_language="en",
        )
        assert turn["intent"] == "INSURAMAP_ASK_LOCATION"
        assert "pin code" in turn["reply_text"].lower() or "village" in turn["reply_text"].lower()
