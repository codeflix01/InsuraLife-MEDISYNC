"""Rural Healthcare Facility Directory, Verified National Helplines & Authorized Live Feed Adapter.

Zero-Mock Production Rule:
- When `demo_mode=False` (PRODUCTION) and `facilities_api_url` is unconfigured, NO static/demo facilities
  or demonstration doctor names are returned (`search_facilities` returns `[]` with unavailable status).
- Optional authorized live feeds (`FACILITIES_API_URL`, e.g., ABDM HFR / state HMIS gateway) are fetched
  with timeout/error handling and source timestamps.
- Verified Indian national emergency helplines (112/108/104/102/1098/181) trigger native `tel:` links
  and NEVER simulate ambulance dispatch or fake call connection.
"""
from __future__ import annotations

import json
import math
import time
import urllib.request
from typing import Any

VERIFIED_EMERGENCY_NUMBERS = [
    {"number": "108", "name": "National Emergency Ambulance", "scope": "Medical, Trauma, Cardiac & Accident Emergency (24x7 Free)"},
    {"number": "112", "name": "National Single Emergency Helpline (ERSS)", "scope": "Police, Fire & Medical Emergency"},
    {"number": "104", "name": "State Health Helpline", "scope": "Medical advice, maternal/fever triage & grievance"},
    {"number": "102", "name": "Maternal & Infant Ambulance (JSSK)", "scope": "Free transport for pregnant women & sick newborns"},
    {"number": "1098", "name": "Childline India", "scope": "Child emergency & protection"},
    {"number": "181", "name": "Women Helpline", "scope": "24x7 support for women in distress"},
    {"number": "14416", "name": "Tele-MANAS Mental Health Helpline", "scope": "24x7 toll-free national tele-mental health support"},
]

# Isolated demonstration catalog ONLY returned in demo/sandbox mode (`demo_mode=True`).
DEMO_FACILITIES_CATALOG: list[dict[str, Any]] = [
    {
        "id": "FAC-MH-PHC-01",
        "name": "Mulshi Rural Primary Health Centre (PHC — Synthetic Demo)",
        "facility_type": "PHC",
        "district": "Pune",
        "state": "Maharashtra",
        "address": "Paud Road, Taluka Mulshi, Dist. Pune, Maharashtra 412108",
        "lat": 18.5015,
        "lng": 73.6112,
        "phone": "104",
        "specialties": ["General Medicine", "Maternal & Child Health", "Immunization", "Basic Lab"],
        "pmjay_empanelled": False,
        "public_facility": True,
        "demo_doctor": "Dr. Rajesh Kulkarni — PHC Demo (Synthetic)",
        "is_demo_facility": True,
    },
    {
        "id": "FAC-MH-CHC-01",
        "name": "Baramati Community Health Centre (CHC — Synthetic Demo)",
        "facility_type": "CHC",
        "district": "Pune",
        "state": "Maharashtra",
        "address": "Bhigwan Road, Baramati, Dist. Pune, Maharashtra 413102",
        "lat": 18.1516,
        "lng": 74.5772,
        "phone": "108",
        "specialties": ["General Medicine", "Obstetrics & Gynecology", "Pediatrics", "Orthopedics", "Emergency"],
        "pmjay_empanelled": True,
        "public_facility": True,
        "demo_doctor": "Dr. Sneha Patil — CHC Demo (Synthetic)",
        "is_demo_facility": True,
    },
    {
        "id": "FAC-MH-DH-01",
        "name": "Pune District General Hospital (Synthetic Demo)",
        "facility_type": "DISTRICT_HOSPITAL",
        "district": "Pune",
        "state": "Maharashtra",
        "address": "Station Road, Pune, Maharashtra 411001",
        "lat": 18.5256,
        "lng": 73.8712,
        "phone": "108",
        "specialties": ["Emergency", "Cardiology", "General Medicine", "Surgery", "Pediatrics", "OBG", "ICU"],
        "pmjay_empanelled": True,
        "public_facility": True,
        "demo_doctor": "District Hospital OPD Desk (Synthetic Demo)",
        "is_demo_facility": True,
    },
    {
        "id": "FAC-MH-PHC-02",
        "name": "Gadchiroli Rural Primary Health Centre (PHC — Synthetic Demo)",
        "facility_type": "PHC",
        "district": "Gadchiroli",
        "state": "Maharashtra",
        "address": "Dhanora Road, Dist. Gadchiroli, Maharashtra 442605",
        "lat": 20.1809,
        "lng": 80.0046,
        "phone": "104",
        "specialties": ["Malaria & Fever Clinic", "General Medicine", "Maternal & Child Health"],
        "pmjay_empanelled": False,
        "public_facility": True,
        "demo_doctor": "Dr. Amit Meshram — PHC Demo (Synthetic)",
        "is_demo_facility": True,
    },
    {
        "id": "FAC-TN-PHC-01",
        "name": "Kanchipuram Rural Primary Health Centre (PHC — Synthetic Demo)",
        "facility_type": "PHC",
        "district": "Kanchipuram",
        "state": "Tamil Nadu",
        "address": "Walajabad Block, Dist. Kanchipuram, Tamil Nadu 631605",
        "lat": 12.7924,
        "lng": 79.8211,
        "phone": "104",
        "specialties": ["General Medicine", "NCD Clinic", "Maternal & Child Health", "Diabetes Screening"],
        "pmjay_empanelled": True,
        "public_facility": True,
        "demo_doctor": "Dr. Karthik Subramanian — PHC Demo (Synthetic)",
        "is_demo_facility": True,
    },
    {
        "id": "FAC-UP-CHC-01",
        "name": "Barabanki Block Community Health Centre (CHC — Synthetic Demo)",
        "facility_type": "CHC",
        "district": "Barabanki",
        "state": "Uttar Pradesh",
        "address": "Dewa Block, Dist. Barabanki, Uttar Pradesh 225301",
        "lat": 26.9234,
        "lng": 81.1920,
        "phone": "108",
        "specialties": ["General Medicine", "Maternal & Child Health", "Emergency", "Pediatrics"],
        "pmjay_empanelled": True,
        "public_facility": True,
        "demo_doctor": "Dr. Anjali Verma — CHC Demo (Synthetic)",
        "is_demo_facility": True,
    },
]

# Backward-compatible symbol for internal sandbox/demo tests ONLY
FACILITIES_DIRECTORY = DEMO_FACILITIES_CATALOG

_LIVE_FAC_CACHE: dict[str, Any] = {"ts": 0.0, "items": None, "error": ""}


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)


def _fetch_live_facilities(api_url: str, api_key: str = "") -> tuple[list[dict[str, Any]] | None, str]:
    now_m = time.monotonic()
    if _LIVE_FAC_CACHE["items"] is not None and (now_m - _LIVE_FAC_CACHE["ts"]) < 300:
        return _LIVE_FAC_CACHE["items"], ""
    try:
        headers = {"Accept": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(api_url, headers=headers)
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = json.load(resp)
        items = data.get("facilities") if isinstance(data, dict) else (data if isinstance(data, list) else None)
        if isinstance(items, list):
            _LIVE_FAC_CACHE.update({"ts": now_m, "items": items, "error": ""})
            return items, ""
        return None, "INVALID_LIVE_FACILITY_RESPONSE"
    except Exception as exc:
        err = f"LIVE_FACILITY_API_ERROR:{str(exc)[:80]}"
        _LIVE_FAC_CACHE["error"] = err
        return None, err


def search_facilities(
    *,
    state: str = "",
    district: str = "",
    facility_type: str = "",
    specialty: str = "",
    lat: float | None = None,
    lng: float | None = None,
    demo_mode: bool = False,
    facilities_api_url: str = "",
    facilities_api_key: str = "",
) -> list[dict[str, Any]]:
    """Search live authorized healthcare facilities, or demo fixtures strictly when demo_mode=True.

    In PRODUCTION (`demo_mode=False`) without `FACILITIES_API_URL`, returns `[]` so demonstration
    facilities and demo doctor profiles are never exposed to production callers.
    """
    source_rows: list[dict[str, Any]] = []
    source_kind = "UNAVAILABLE"

    if facilities_api_url:
        live_rows, _ = _fetch_live_facilities(facilities_api_url, facilities_api_key)
        if live_rows:
            source_rows = live_rows
            source_kind = "LIVE_AUTHORIZED_API"

    if not source_rows:
        if demo_mode:
            source_rows = DEMO_FACILITIES_CATALOG
            source_kind = "SYNTHETIC_DEMO_CATALOG"
        else:
            return []

    st = (state or "").strip().lower()
    dist = (district or "").strip().lower()
    ftype = (facility_type or "").strip().upper()
    spec = (specialty or "").strip().lower()

    results = []
    for f in source_rows:
        if st and st not in str(f.get("state", "")).lower():
            continue
        if dist and dist not in str(f.get("district", "")).lower() and dist not in str(f.get("name", "")).lower():
            continue
        if ftype and ftype != "ALL" and str(f.get("facility_type", "")).upper() != ftype:
            continue
        specs = f.get("specialties") or []
        if spec and not any(spec in str(s).lower() for s in specs):
            continue
        item = dict(f)
        if source_kind == "LIVE_AUTHORIZED_API":
            item.setdefault("is_demo_facility", False)
            item.setdefault("freshness_status", "LIVE_API")
            item.setdefault("live_availability_status", "LIVE_FEED_ACTIVE")
        else:
            item["source_name"] = "Synthetic Rural PHC/CHC Demo Catalog (Non-Production)"
            item["source_url"] = "https://hfr.abdm.gov.in/"
            item["last_verified_date"] = "2026-04-01"
            item["freshness_status"] = "SYNTHETIC_DEMO_FIXTURE"
            item["live_availability_status"] = "UNAVAILABLE_NO_LIVE_HOSPITAL_API"
            item["live_slots_available"] = None
            item["doctor_roster_note"] = "Synthetic demo doctor for testing only; live slot API not connected."
        if lat is not None and lng is not None and item.get("lat") is not None and item.get("lng") is not None:
            item["distance_km"] = _haversine_km(lat, lng, float(item["lat"]), float(item["lng"]))
        results.append(item)

    if lat is not None and lng is not None:
        results.sort(key=lambda x: x.get("distance_km", 99999))
    return results
