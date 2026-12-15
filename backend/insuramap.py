"""InsuraMap — Live Google Maps Platform Healthcare Discovery, Geocoding & Routing Engine.

Integrates:
  - Google Geocoding API (village, district, town, manual address, Indian 6-digit PIN codes)
  - Google Places API (New): Nearby Search, Text Search, Place Details
  - Google Routes API v2 (computeRoutes driving distance & travel time)
  - Deterministic clinical capability mapping & urgency-first ranking
  - Daily quota guard, timeouts, circuit breaker & honest error classification

Strict Zero-Mock & Compliance Policy:
  - NEVER generates fake hospitals, fabricated locations, invented distances, or synthetic ratings.
  - NEVER exposes the server Google Maps API key to frontend bundles.
  - NEVER stores restricted Places payloads indefinitely (transient TTL cache only; user saves `place_id`).
  - NEVER treats Google ratings as clinical quality, or assumes emergency/ICU bed availability from map presence.
  - When API key is missing, returns `status="UNCONFIGURED_API_KEY"`, `facilities=[]`, and genuine external Google Maps links.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
import os
import re
import threading
import time
from typing import Any
from urllib.parse import quote_plus

import httpx

FACILITY_CATEGORIES: dict[str, dict[str, Any]] = {
    "all": {"label": "All Healthcare Facilities", "places_types": ["hospital", "pharmacy", "medical_lab"], "text_suffix": "hospital clinic pharmacy diagnostic center"},
    "emergency": {"label": "Emergency & Trauma Care", "places_types": ["hospital"], "text_suffix": "emergency trauma hospital 24 hours"},
    "government_hospital": {"label": "Government Hospital", "places_types": ["hospital"], "text_suffix": "government hospital civil hospital district hospital"},
    "private_hospital": {"label": "Private Hospital", "places_types": ["hospital"], "text_suffix": "private hospital"},
    "multispecialty_hospital": {"label": "Multispecialty Hospital", "places_types": ["hospital"], "text_suffix": "multispecialty hospital"},
    "phc": {"label": "Primary Health Centre (PHC)", "places_types": ["hospital", "doctor"], "text_suffix": "primary health centre PHC ayushman arogya mandir"},
    "chc": {"label": "Community Health Centre (CHC)", "places_types": ["hospital"], "text_suffix": "community health centre CHC"},
    "maternity": {"label": "Maternity & Obstetric Care", "places_types": ["hospital"], "text_suffix": "maternity hospital obstetrics gynecology"},
    "pediatric": {"label": "Pediatric & Child Care", "places_types": ["hospital", "doctor"], "text_suffix": "pediatric hospital children hospital"},
    "clinic": {"label": "Specialty Clinic", "places_types": ["doctor", "medical_clinic"], "text_suffix": "medical clinic doctor"},
    "diagnostic_lab": {"label": "Diagnostic Laboratory", "places_types": ["medical_lab"], "text_suffix": "diagnostic laboratory pathology blood test x-ray"},
    "pharmacy": {"label": "Pharmacy / Jan Aushadhi", "places_types": ["pharmacy"], "text_suffix": "pharmacy medical store jan aushadhi"},
}

RATING_NON_CLINICAL_NOTE = (
    "Google Maps ratings reflect user reviews of general experience only — NEVER clinical quality, "
    "doctor qualifications, or emergency readiness."
)
CAPABILITY_DISCLAIMER = (
    "Map listing does NOT guarantee live bed availability, doctor duty roster, ICU/NICU status, "
    "or PM-JAY/insurance cashless acceptance. Confirm directly by phone before travel."
)

_LOCK = threading.Lock()
_DAILY_USAGE: dict[str, int] = {}  # date_str -> call count
_TRANSIENT_CACHE: dict[str, tuple[float, Any]] = {}  # ephemeral <= 30 min cache
_CIRCUIT_BREAKER = {"failures": 0, "opened_until": 0.0}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


def _check_and_increment_quota(daily_limit: int) -> bool:
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with _LOCK:
        used = _DAILY_USAGE.get(day, 0)
        if used >= max(1, daily_limit):
            return False
        _DAILY_USAGE[day] = used + 1
        return True


def get_quota_snapshot(daily_limit: int = 500) -> dict[str, Any]:
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with _LOCK:
        used = _DAILY_USAGE.get(day, 0)
    return {"date_utc": day, "calls_used_today": used, "daily_limit": daily_limit, "remaining": max(0, daily_limit - used)}


def _cache_get(key: str) -> Any | None:
    now_m = time.monotonic()
    with _LOCK:
        item = _TRANSIENT_CACHE.get(key)
        if not item:
            return None
        exp, val = item
        if now_m > exp:
            _TRANSIENT_CACHE.pop(key, None)
            return None
        return val


def _cache_set(key: str, val: Any, ttl_sec: int = 900) -> None:
    exp = time.monotonic() + min(1800, max(30, ttl_sec))
    with _LOCK:
        if len(_TRANSIENT_CACHE) > 200:
            _TRANSIENT_CACHE.clear()
        _TRANSIENT_CACHE[key] = (exp, val)


def infer_facility_intent(query: str = "", category: str | None = None, is_emergency: bool = False) -> dict[str, Any]:
    """Deterministically infer appropriate healthcare facility category from symptom or care query."""
    if category and category in FACILITY_CATEGORIES and category != "all":
        return {"category": category, "is_emergency": bool(is_emergency or category == "emergency"), "reason": "explicit_filter"}

    q = (query or "").lower()
    if is_emergency or any(k in q for k in ("chest pain", "cannot breathe", "bleeding", "stroke", "snakebite", "poison", "unconscious", "seizure", "emergency", "112", "108", "आपात", "सीने में दर्द", "छातीत दुख")):
        return {"category": "emergency", "is_emergency": True, "reason": "emergency_priority_intent"}
    if any(k in q for k in ("pregnant", "pregnancy", "matern", "delivery", "obstetric", "anc", "गर्भवती", "प्रसूती")):
        return {"category": "maternity", "is_emergency": False, "reason": "maternal_obstetric_intent"}
    if any(k in q for k in ("child", "baby", "infant", "newborn", "pediatric", "vaccination", "बच्चा", "बाळ", "शिशु")):
        return {"category": "pediatric", "is_emergency": False, "reason": "pediatric_intent"}
    if any(k in q for k in ("blood test", "cbc", "lab", "pathology", "diagnostic", "x-ray", "xray", "mri", "ultrasound", "hba1c", "thyroid test", "जांच", "तपासणी")):
        return {"category": "diagnostic_lab", "is_emergency": False, "reason": "diagnostic_lab_intent"}
    if any(k in q for k in ("pharmacy", "chemist", "medicine", "jan aushadhi", "medical store", "दवाई", "औषध")):
        return {"category": "pharmacy", "is_emergency": False, "reason": "pharmacy_intent"}
    if "chc" in q or "community health" in q:
        return {"category": "chc", "is_emergency": False, "reason": "chc_intent"}
    if "phc" in q or "primary health" in q:
        return {"category": "phc", "is_emergency": False, "reason": "phc_intent"}
    if any(k in q for k in ("govt", "government", "civil hospital", "district hospital", "सरकारी अस्पताल", "शासकीय रुग्णालय")):
        return {"category": "government_hospital", "is_emergency": False, "reason": "public_hospital_intent"}
    if "clinic" in q:
        return {"category": "clinic", "is_emergency": False, "reason": "clinic_intent"}
    return {"category": category or "all", "is_emergency": bool(is_emergency), "reason": "general_healthcare_search"}


def build_external_maps_search_url(query: str, location_query: str = "", lat: float | None = None, lng: float | None = None) -> str:
    """Build official external Google Maps search fallback URL (zero fake data)."""
    q_parts = [query.strip() or "hospital"]
    if location_query.strip():
        q_parts.append(location_query.strip())
    elif lat is not None and lng is not None:
        q_parts.append(f"{lat:.5f},{lng:.5f}")
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(' near '.join(q_parts))}"


def build_google_directions_url(
    dest_name: str,
    dest_place_id: str = "",
    dest_lat: float | None = None,
    dest_lng: float | None = None,
    origin_lat: float | None = None,
    origin_lng: float | None = None,
) -> str:
    params = ["api=1"]
    if origin_lat is not None and origin_lng is not None:
        params.append(f"origin={origin_lat:.6f},{origin_lng:.6f}")
    if dest_lat is not None and dest_lng is not None:
        params.append(f"destination={dest_lat:.6f},{dest_lng:.6f}")
    else:
        params.append(f"destination={quote_plus(dest_name or 'Hospital')}")
    if dest_place_id:
        params.append(f"destination_place_id={quote_plus(dest_place_id)}")
    params.append("travelmode=driving")
    return "https://www.google.com/maps/dir/?" + "&".join(params)


def _classify_http_error(status_code: int, body_text: str) -> str:
    low = (body_text or "").lower()
    if status_code in (401, 403) or "api key not valid" in low or "request_denied" in low or "key_invalid" in low:
        return "INVALID_API_KEY"
    if status_code == 429 or "quota" in low or "rate_limit" in low or "over_query_limit" in low:
        return "QUOTA_EXCEEDED"
    return f"PROVIDER_HTTP_{status_code}"


def geocode_location(
    *,
    location_query: str,
    api_key: str,
    daily_limit: int = 500,
    timeout: float = 6.0,
) -> dict[str, Any]:
    """Resolve village, district, city, address, or Indian 6-digit PIN code via Google Geocoding API."""
    q = (location_query or "").strip()
    if not q:
        return {"ok": False, "status": "EMPTY_LOCATION_QUERY"}
    if not api_key:
        return {"ok": False, "status": "UNCONFIGURED_API_KEY"}

    cache_k = f"geo:{q.lower()}"
    cached = _cache_get(cache_k)
    if cached:
        return {**cached, "cached": True}

    if not _check_and_increment_quota(daily_limit):
        return {"ok": False, "status": "QUOTA_EXCEEDED"}

    params: dict[str, str] = {"address": q, "key": api_key, "region": "in"}
    if re.fullmatch(r"\d{6}", q):
        params["components"] = f"country:IN|postal_code:{q}"

    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.get("https://maps.googleapis.com/maps/api/geocode/json", params=params)
        if r.status_code >= 400:
            return {"ok": False, "status": _classify_http_error(r.status_code, r.text)}
        payload = r.json()
        g_status = payload.get("status", "")
        if g_status == "REQUEST_DENIED":
            return {"ok": False, "status": "INVALID_API_KEY", "detail": payload.get("error_message", "")[:120]}
        if g_status == "OVER_QUERY_LIMIT":
            return {"ok": False, "status": "QUOTA_EXCEEDED"}
        if g_status != "OK" or not payload.get("results"):
            return {"ok": False, "status": f"GEOCODE_{g_status or 'ZERO_RESULTS'}"}

        top = payload["results"][0]
        loc = (top.get("geometry") or {}).get("location") or {}
        out = {
            "ok": True,
            "status": "OK",
            "lat": float(loc["lat"]),
            "lng": float(loc["lng"]),
            "formatted_address": top.get("formatted_address", q),
            "place_id": top.get("place_id", ""),
        }
        _cache_set(cache_k, out, ttl_sec=1800)
        return out
    except httpx.TimeoutException:
        return {"ok": False, "status": "NETWORK_TIMEOUT"}
    except Exception as exc:
        return {"ok": False, "status": f"NETWORK_ERROR:{type(exc).__name__}"}


def compute_route_metrics(
    *,
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    api_key: str,
    daily_limit: int = 500,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Compute genuine road distance and driving travel time via Google Routes API v2."""
    straight_km = _haversine_km(origin_lat, origin_lng, dest_lat, dest_lng)
    if not api_key:
        return {"distance_km": straight_km, "travel_duration_min": None, "distance_source": "HAVERSINE_STRAIGHT_LINE_UNVERIFIED"}

    cache_k = f"rt:{origin_lat:.4f},{origin_lng:.4f}->{dest_lat:.4f},{dest_lng:.4f}"
    cached = _cache_get(cache_k)
    if cached:
        return cached

    if not _check_and_increment_quota(daily_limit):
        return {"distance_km": straight_km, "travel_duration_min": None, "distance_source": "HAVERSINE_QUOTA_FALLBACK"}

    body = {
        "origin": {"location": {"latLng": {"latitude": origin_lat, "longitude": origin_lng}}},
        "destination": {"location": {"latLng": {"latitude": dest_lat, "longitude": dest_lng}}},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
    }
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": "routes.distanceMeters,routes.duration",
    }
    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.post("https://routes.googleapis.com/directions/v2:computeRoutes", json=body, headers=headers)
        if r.status_code >= 400:
            return {"distance_km": straight_km, "travel_duration_min": None, "distance_source": "HAVERSINE_ROUTES_FALLBACK"}
        routes = (r.json() or {}).get("routes") or []
        if not routes:
            return {"distance_km": straight_km, "travel_duration_min": None, "distance_source": "HAVERSINE_NO_ROUTE"}
        meters = int(routes[0].get("distanceMeters") or 0)
        dur_raw = str(routes[0].get("duration") or "0s").rstrip("s")
        mins = max(1, int(round(float(dur_raw) / 60.0))) if dur_raw else None
        out = {
            "distance_km": round(meters / 1000.0, 2) if meters > 0 else straight_km,
            "travel_duration_min": mins,
            "distance_source": "GOOGLE_ROUTES_API",
        }
        _cache_set(cache_k, out, ttl_sec=600)
        return out
    except Exception:
        return {"distance_km": straight_km, "travel_duration_min": None, "distance_source": "HAVERSINE_NETWORK_FALLBACK"}


def get_place_details(
    *,
    place_id: str,
    api_key: str,
    daily_limit: int = 500,
    timeout: float = 6.0,
) -> dict[str, Any]:
    """Retrieve live facility details via Google Places API (New) or transient cached OSM record."""
    pid = (place_id or "").strip()
    if not pid:
        return {"ok": False, "status": "MISSING_PLACE_ID"}
    cache_k = f"pd:{pid}"
    cached = _cache_get(cache_k)
    if cached:
        return {**cached, "cached": True}
    if pid.startswith("osm:"):
        return {"ok": False, "status": "OSM_DETAIL_EXPIRED_SEARCH_AGAIN", "place_id": pid}
    if not api_key:
        return {"ok": False, "status": "UNCONFIGURED_API_KEY"}

    if not _check_and_increment_quota(daily_limit):
        return {"ok": False, "status": "QUOTA_EXCEEDED"}

    field_mask = (
        "id,displayName,formattedAddress,location,types,primaryType,"
        "regularOpeningHours,nationalPhoneNumber,internationalPhoneNumber,"
        "websiteUri,googleMapsUri,rating,userRatingCount,businessStatus"
    )
    headers = {"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": field_mask}
    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.get(f"https://places.googleapis.com/v1/places/{quote_plus(pid)}", headers=headers)
        if r.status_code >= 400:
            return {"ok": False, "status": _classify_http_error(r.status_code, r.text)}
        p = r.json()
        loc = p.get("location") or {}
        oh = p.get("regularOpeningHours") or {}
        out = {
            "ok": True,
            "status": "OK_LIVE",
            "place_id": p.get("id") or pid,
            "name": (p.get("displayName") or {}).get("text") or "",
            "address": p.get("formattedAddress") or "",
            "lat": loc.get("latitude"),
            "lng": loc.get("longitude"),
            "primary_type": p.get("primaryType") or "",
            "types": p.get("types") or [],
            "open_now": oh.get("openNow"),
            "opening_hours": oh.get("weekdayDescriptions") or [],
            "phone": p.get("internationalPhoneNumber") or p.get("nationalPhoneNumber") or None,
            "website": p.get("websiteUri") or None,
            "google_maps_uri": p.get("googleMapsUri") or build_google_directions_url((p.get("displayName") or {}).get("text") or "", pid, loc.get("latitude"), loc.get("longitude")),
            "rating": p.get("rating"),
            "review_count": p.get("userRatingCount"),
            "business_status": p.get("businessStatus") or "UNSPECIFIED",
            "retrieved_at": _now_iso(),
            "rating_disclaimer": RATING_NON_CLINICAL_NOTE,
            "capability_disclaimer": CAPABILITY_DISCLAIMER,
        }
        _cache_set(cache_k, out, ttl_sec=900)
        return out
    except httpx.TimeoutException:
        return {"ok": False, "status": "NETWORK_TIMEOUT"}
    except Exception as exc:
        return {"ok": False, "status": f"NETWORK_ERROR:{type(exc).__name__}"}


def _normalize_place(
    p: dict[str, Any],
    *,
    category: str,
    origin_lat: float | None,
    origin_lng: float | None,
    api_key: str,
    include_route: bool,
    daily_limit: int,
) -> dict[str, Any]:
    loc = p.get("location") or {}
    plat, plng = loc.get("latitude"), loc.get("longitude")
    pid = p.get("id") or ""
    name = (p.get("displayName") or {}).get("text") or "Healthcare Facility"
    oh = p.get("regularOpeningHours") or {}

    dist_km: float | None = None
    dur_min: int | None = None
    dist_src = "UNAVAILABLE_NO_ORIGIN"
    if origin_lat is not None and origin_lng is not None and plat is not None and plng is not None:
        if include_route and api_key:
            rt = compute_route_metrics(
                origin_lat=origin_lat,
                origin_lng=origin_lng,
                dest_lat=float(plat),
                dest_lng=float(plng),
                api_key=api_key,
                daily_limit=daily_limit,
            )
            dist_km = rt["distance_km"]
            dur_min = rt["travel_duration_min"]
            dist_src = rt["distance_source"]
        else:
            dist_km = _haversine_km(origin_lat, origin_lng, float(plat), float(plng))
            dist_src = "HAVERSINE_STRAIGHT_LINE"

    return {
        "place_id": pid,
        "name": name,
        "category": category,
        "category_label": FACILITY_CATEGORIES.get(category, {}).get("label", category.replace("_", " ").title()),
        "primary_type": p.get("primaryType") or "",
        "types": p.get("types") or [],
        "address": p.get("formattedAddress") or "Address unavailable",
        "lat": plat,
        "lng": plng,
        "distance_km": dist_km,
        "travel_duration_min": dur_min,
        "distance_source": dist_src,
        "open_now": oh.get("openNow"),
        "opening_hours": (oh.get("weekdayDescriptions") or [])[:3],
        "phone": p.get("internationalPhoneNumber") or p.get("nationalPhoneNumber") or None,
        "website": p.get("websiteUri") or None,
        "google_maps_rating": p.get("rating"),
        "review_count": p.get("userRatingCount"),
        "business_status": p.get("businessStatus") or "UNSPECIFIED",
        "google_maps_uri": p.get("googleMapsUri") or build_external_maps_search_url(name),
        "directions_url": build_google_directions_url(name, pid, plat, plng, origin_lat, origin_lng),
        "retrieved_at": _now_iso(),
        "data_source": "GOOGLE_PLACES_API_NEW",
    }


def _rank_facilities(items: list[dict[str, Any]], *, is_emergency: bool) -> list[dict[str, Any]]:
    """Rank facilities deterministically: emergency prioritizes open + shortest time/distance; ratings NEVER override clinical urgency."""
    def _score_key(f: dict[str, Any]) -> tuple:
        operational = 0 if f.get("business_status") in ("OPERATIONAL", "UNSPECIFIED") else 1
        open_rank = 0 if f.get("open_now") is True else (1 if f.get("open_now") is None else 2)
        dur = f.get("travel_duration_min")
        dist = f.get("distance_km")
        time_metric = float(dur) if dur is not None else ((float(dist) * 2.5) if dist is not None else 99999.0)
        if is_emergency:
            return (operational, open_rank, time_metric)
        return (operational, time_metric, open_rank)

    return sorted(items, key=_score_key)


_OSM_LOCK = threading.Lock()
_OSM_LAST_REQ = 0.0


def _osm_polite_throttle(min_interval_sec: float = 1.05) -> None:
    """Enforce >= 1 req/sec throttle toward OpenStreetMap community endpoints unless overridden."""
    global _OSM_LAST_REQ
    with _OSM_LOCK:
        now_m = time.monotonic()
        wait = min_interval_sec - (now_m - _OSM_LAST_REQ)
        if wait > 0:
            time.sleep(wait)
        _OSM_LAST_REQ = time.monotonic()


def _osm_geocode(
    *,
    location_query: str,
    nominatim_url: str,
    user_agent: str,
    timeout: float = 6.0,
) -> dict[str, Any]:
    q = (location_query or "").strip()
    if not q:
        return {"ok": False, "status": "EMPTY_LOCATION_QUERY"}
    cache_k = f"osm_geo:{nominatim_url}:{q.lower()}"
    cached = _cache_get(cache_k)
    if cached:
        return {**cached, "cached": True}
    try:
        _osm_polite_throttle()
        with httpx.Client(timeout=timeout, headers={"User-Agent": user_agent}) as client:
            r = client.get(
                f"{nominatim_url.rstrip('/')}/search",
                params={"q": q, "countrycodes": "in", "format": "jsonv2", "limit": 1, "addressdetails": 1},
            )
        if r.status_code >= 400:
            return {"ok": False, "status": f"OSM_GEOCODE_HTTP_{r.status_code}"}
        items = r.json() or []
        if not items:
            return {"ok": False, "status": "OSM_GEOCODE_ZERO_RESULTS"}
        top = items[0]
        out = {
            "ok": True,
            "status": "OK_OSM",
            "lat": float(top["lat"]),
            "lng": float(top["lon"]),
            "formatted_address": top.get("display_name") or q,
        }
        _cache_set(cache_k, out, ttl_sec=1800)
        return out
    except httpx.TimeoutException:
        return {"ok": False, "status": "OSM_NETWORK_TIMEOUT"}
    except Exception as exc:
        return {"ok": False, "status": f"OSM_ERROR:{type(exc).__name__}"}


def _osm_route_metrics(
    *,
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    osrm_url: str,
    user_agent: str,
    timeout: float = 4.5,
) -> dict[str, Any]:
    straight_km = _haversine_km(origin_lat, origin_lng, dest_lat, dest_lng)
    cache_k = f"osm_rt:{origin_lat:.3f},{origin_lng:.3f}:{dest_lat:.3f},{dest_lng:.3f}"
    cached = _cache_get(cache_k)
    if cached:
        return cached
    try:
        with httpx.Client(timeout=timeout, headers={"User-Agent": user_agent}) as client:
            r = client.get(
                f"{osrm_url.rstrip('/')}/route/v1/driving/{origin_lng:.6f},{origin_lat:.6f};{dest_lng:.6f},{dest_lat:.6f}",
                params={"overview": "false"},
            )
        if r.status_code < 400:
            routes = (r.json() or {}).get("routes") or []
            if routes:
                rt = routes[0]
                out = {
                    "distance_km": round(float(rt.get("distance", straight_km * 1000)) / 1000.0, 2),
                    "travel_duration_min": max(1, int(round(float(rt.get("duration", 0)) / 60.0))),
                    "distance_source": "OSRM_DRIVING_ROUTE",
                }
                _cache_set(cache_k, out, ttl_sec=1800)
                return out
    except Exception:
        pass
    return {"distance_km": straight_km, "travel_duration_min": None, "distance_source": "HAVERSINE_STRAIGHT_LINE"}


def _osm_tags_for_category(category: str) -> str:
    if category == "pharmacy":
        return '["amenity"="pharmacy"]'
    if category == "diagnostic_lab":
        return '["healthcare"~"laboratory|sample_collection"]'
    if category in {"clinic", "phc"}:
        return '["amenity"~"clinic|doctors|hospital"]'
    return '["amenity"~"hospital|clinic|doctors|pharmacy"]'


def discover_osm_healthcare(
    *,
    lat: float | None = None,
    lng: float | None = None,
    location_query: str = "",
    query_text: str = "",
    category: str = "all",
    radius_m: int = 10000,
    is_emergency: bool = False,
    include_routes: bool = True,
    max_results: int = 10,
    osm_config: dict[str, str] | None = None,
    timeout: float = 7.0,
) -> dict[str, Any]:
    """Genuine OpenStreetMap (Nominatim + Overpass + OSRM) healthcare discovery with caching & throttling."""
    cfg = osm_config or {}
    nom_url = cfg.get("nominatim_url") or os.environ.get("OSM_NOMINATIM_URL", "https://nominatim.openstreetmap.org")
    ovp_url = cfg.get("overpass_url") or os.environ.get("OSM_OVERPASS_URL", "https://overpass-api.de/api/interpreter")
    osrm_url = cfg.get("osrm_url") or os.environ.get("OSM_OSRM_URL", "https://router.project-osrm.org")
    ua = cfg.get("user_agent") or os.environ.get("OSM_USER_AGENT", "InsuraLife-MEDISYNC/1.0")

    intent = infer_facility_intent(query=f"{query_text} {category}", category=category if category != "all" else None, is_emergency=is_emergency)
    resolved_cat = intent["category"]
    emerg_mode = intent["is_emergency"]
    cat_meta = FACILITY_CATEGORIES.get(resolved_cat, FACILITY_CATEGORIES["all"])
    external_url = build_external_maps_search_url(query_text or cat_meta["label"], location_query=location_query, lat=lat, lng=lng)

    origin_lat, origin_lng = lat, lng
    resolved_loc: dict[str, Any] | None = None
    if (origin_lat is None or origin_lng is None) and location_query.strip():
        geo = _osm_geocode(location_query=location_query, nominatim_url=nom_url, user_agent=ua, timeout=min(timeout, 6.0))
        if not geo.get("ok"):
            return {
                "status": geo.get("status", "OSM_GEOCODE_FAILED"),
                "live_maps_available": False,
                "active_provider": "OPENSTREETMAP",
                "resolved_category": resolved_cat,
                "is_emergency_priority": emerg_mode,
                "intent_reason": intent["reason"],
                "resolved_location": None,
                "radius_used_m": radius_m,
                "radius_expanded": False,
                "facilities": [],
                "count": 0,
                "retrieved_at": _now_iso(),
                "external_google_maps_search_url": external_url,
                "attribution": "© OpenStreetMap contributors (ODbL)",
                "notice": f"OpenStreetMap geocoding returned {geo.get('status')}. Use the direct Google Maps link or verify village/PIN code.",
            }
        origin_lat, origin_lng = geo["lat"], geo["lng"]
        resolved_loc = {"lat": origin_lat, "lng": origin_lng, "formatted_address": geo.get("formatted_address")}
    elif origin_lat is not None and origin_lng is not None:
        resolved_loc = {"lat": origin_lat, "lng": origin_lng, "formatted_address": "Shared Device GPS (transient)"}

    if origin_lat is None or origin_lng is None:
        return {
            "status": "LOCATION_REQUIRED",
            "live_maps_available": True,
            "active_provider": "OPENSTREETMAP",
            "resolved_category": resolved_cat,
            "is_emergency_priority": emerg_mode,
            "facilities": [],
            "count": 0,
            "retrieved_at": _now_iso(),
            "external_google_maps_search_url": external_url,
            "notice": "Share GPS location or enter a village, district, city, or 6-digit Indian PIN code.",
        }

    cache_k = f"osm_disc:{resolved_cat}:{origin_lat:.3f},{origin_lng:.3f}:{radius_m}:{query_text.strip().lower()[:30]}"
    cached = _cache_get(cache_k)
    if cached:
        return {**cached, "cached": True}

    tag_expr = _osm_tags_for_category(resolved_cat)
    radii_to_try = [max(2000, min(35000, int(radius_m)))]
    for fallback_r in (15000, 30000):
        if fallback_r > radii_to_try[-1]:
            radii_to_try.append(fallback_r)

    elements: list[dict[str, Any]] = []
    radius_used = radii_to_try[0]
    upstream_status = "OK_OSM_LIVE"
    ovp_mirrors = [ovp_url]
    if "overpass-api.de" in ovp_url:
        ovp_mirrors.append("https://overpass.kumi.systems/api/interpreter")
    for rad in radii_to_try:
        radius_used = rad
        ovp_q = (
            f"[out:json][timeout:8];"
            f"(nwr{tag_expr}(around:{rad},{origin_lat:.5f},{origin_lng:.5f}););"
            f"out center {min(35, max(15, max_results * 3))};"
        )
        got_elements = False
        for mirror_url in ovp_mirrors:
            try:
                _osm_polite_throttle()
                with httpx.Client(timeout=timeout, headers={"User-Agent": ua}) as client:
                    r = client.post(mirror_url, data={"data": ovp_q})
                if r.status_code >= 400:
                    upstream_status = f"OSM_HTTP_{r.status_code}"
                    continue
                elements = (r.json() or {}).get("elements") or []
                upstream_status = "OK_OSM_LIVE"
                got_elements = True
                break
            except httpx.TimeoutException:
                upstream_status = "OSM_NETWORK_TIMEOUT"
            except Exception as exc:
                upstream_status = f"OSM_ERROR:{type(exc).__name__}"
        if got_elements and elements:
            break

    # If Overpass mirrors are saturated/502, try polite Nominatim viewbox search cleanly
    if not elements and upstream_status != "OK_OSM_LIVE":
        try:
            _osm_polite_throttle()
            d_deg = max(0.08, min(0.35, radius_used / 111000.0))
            nom_q = "pharmacy" if resolved_cat == "pharmacy" else ("clinic" if resolved_cat in {"clinic", "phc"} else "hospital")
            viewbox = f"{origin_lng - d_deg:.4f},{origin_lat + d_deg:.4f},{origin_lng + d_deg:.4f},{origin_lat - d_deg:.4f}"
            with httpx.Client(timeout=timeout, headers={"User-Agent": ua}) as client:
                nr = client.get(
                    f"{nom_url.rstrip('/')}/search",
                    params={
                        "q": nom_q,
                        "countrycodes": "in",
                        "format": "jsonv2",
                        "addressdetails": 1,
                        "viewbox": viewbox,
                        "bounded": 1,
                        "limit": min(15, max(5, max_results)),
                    },
                )
            if nr.status_code < 400:
                for nitem in nr.json() or []:
                    if nitem.get("lat") and nitem.get("lon"):
                        elements.append({
                            "type": nitem.get("osm_type", "node"),
                            "id": nitem.get("osm_id", ""),
                            "lat": float(nitem["lat"]),
                            "lon": float(nitem["lon"]),
                            "tags": {
                                "name": (nitem.get("name") or (nitem.get("display_name") or "").split(",")[0]).strip(),
                                "amenity": nom_q,
                                "addr:city": (nitem.get("address") or {}).get("city") or (nitem.get("address") or {}).get("town") or (nitem.get("address") or {}).get("county") or "",
                                "addr:state": (nitem.get("address") or {}).get("state") or "",
                                "addr:postcode": (nitem.get("address") or {}).get("postcode") or "",
                            },
                        })
                if elements:
                    upstream_status = "OK_OSM_LIVE"
        except Exception:
            pass

    normalized: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for el in elements:
        tags = el.get("tags") or {}
        name = (tags.get("name") or tags.get("name:en") or "").strip()
        if not name:
            continue
        plat = el.get("lat") or (el.get("center") or {}).get("lat")
        plng = el.get("lon") or (el.get("center") or {}).get("lon")
        if plat is None or plng is None:
            continue
        plat_f, plng_f = float(plat), float(plng)
        name_key = f"{name.lower()}:{plat_f:.3f}"
        if name_key in seen_names:
            continue
        seen_names.add(name_key)

        low_name = f"{name} {tags.get('operator', '')} {tags.get('healthcare:speciality', '')}".lower()
        if resolved_cat == "phc" and not any(w in low_name for w in ("phc", "primary health", "arogya", "sub centre", "clinic", "health")):
            continue
        if resolved_cat == "chc" and not any(w in low_name for w in ("chc", "community health", "rural hospital", "sub district", "hospital")):
            continue
        if resolved_cat == "maternity" and not any(w in low_name for w in ("matern", "women", "obstetric", "gynae", "gynec", "hospital")):
            continue
        if resolved_cat == "pediatric" and not any(w in low_name for w in ("pediatric", "paediatric", "child", "shishu", "hospital")):
            continue
        if resolved_cat == "government_hospital" and not any(w in low_name for w in ("govt", "government", "civil", "district", "general", "aiims", "esic", "railway", "municipal", "medical college")):
            continue

        addr_parts = [
            tags.get("addr:housename") or tags.get("addr:street") or "",
            tags.get("addr:suburb") or tags.get("addr:village") or tags.get("addr:city") or "",
            tags.get("addr:district") or tags.get("addr:state") or "",
            tags.get("addr:postcode") or "",
        ]
        addr = ", ".join(p for p in addr_parts if p).strip() or "Verified OSM coordinates (street address not tagged)"
        pid = f"osm:{el.get('type', 'node')}:{el.get('id', '')}"
        oh_raw = tags.get("opening_hours") or ""
        phone_raw = tags.get("phone") or tags.get("contact:phone") or tags.get("contact:mobile") or None
        straight_km = _haversine_km(origin_lat, origin_lng, plat_f, plng_f)

        item = {
            "place_id": pid,
            "name": name,
            "category": resolved_cat,
            "category_label": cat_meta["label"],
            "primary_type": tags.get("amenity") or tags.get("healthcare") or "hospital",
            "types": [t for t in (tags.get("amenity"), tags.get("healthcare")) if t],
            "address": addr,
            "lat": plat_f,
            "lng": plng_f,
            "distance_km": straight_km,
            "travel_duration_min": None,
            "distance_source": "HAVERSINE_STRAIGHT_LINE",
            "open_now": True if "24/7" in oh_raw else None,
            "opening_hours": [oh_raw] if oh_raw else [],
            "phone": phone_raw,
            "website": tags.get("website") or tags.get("contact:website") or None,
            "google_maps_rating": None,
            "review_count": None,
            "business_status": "OPERATIONAL",
            "google_maps_uri": f"https://www.openstreetmap.org/?mlat={plat_f:.6f}&mlon={plng_f:.6f}#map=16/{plat_f:.6f}/{plng_f:.6f}",
            "directions_url": build_google_directions_url(name, "", plat_f, plng_f, origin_lat, origin_lng),
            "retrieved_at": _now_iso(),
            "data_source": "OPENSTREETMAP_OVERPASS_NOMINATIM",
        }
        normalized.append(item)
        _cache_set(f"pd:{pid}", {"ok": True, "place_id": pid, **item}, ttl_sec=1800)

    normalized.sort(key=lambda x: x.get("distance_km") if x.get("distance_km") is not None else 99999.0)
    top_items = normalized[:max_results]
    if include_routes:
        for idx, f in enumerate(top_items[:4]):
            rt = _osm_route_metrics(
                origin_lat=origin_lat,
                origin_lng=origin_lng,
                dest_lat=f["lat"],
                dest_lng=f["lng"],
                osrm_url=osrm_url,
                user_agent=ua,
            )
            f["distance_km"] = rt["distance_km"]
            f["travel_duration_min"] = rt["travel_duration_min"]
            f["distance_source"] = rt["distance_source"]
    ranked = _rank_facilities(top_items, is_emergency=emerg_mode)
    if not ranked and upstream_status == "OK_OSM_LIVE":
        upstream_status = "OSM_NO_RESULTS"

    res = {
        "status": upstream_status,
        "live_maps_available": upstream_status in {"OK_OSM_LIVE", "OSM_NO_RESULTS"},
        "active_provider": "OPENSTREETMAP",
        "attribution": "© OpenStreetMap contributors (ODbL)",
        "resolved_category": resolved_cat,
        "is_emergency_priority": emerg_mode,
        "intent_reason": intent["reason"],
        "resolved_location": resolved_loc,
        "radius_used_m": radius_used,
        "radius_expanded": radius_used > int(radius_m),
        "facilities": ranked,
        "count": len(ranked),
        "retrieved_at": _now_iso(),
        "external_google_maps_search_url": external_url,
        "rating_disclaimer": RATING_NON_CLINICAL_NOTE,
        "capability_disclaimer": CAPABILITY_DISCLAIMER,
        "notice": (
            "Powered by OpenStreetMap (Nominatim + Overpass + OSRM) fallback because Google Maps API key is unconfigured or unavailable. "
            "Phone numbers and hours are shown only where tagged by OpenStreetMap contributors."
        ),
    }
    if ranked:
        _cache_set(cache_k, res, ttl_sec=1800)
    return res


def discover_healthcare_facilities(
    *,
    api_key: str,
    lat: float | None = None,
    lng: float | None = None,
    location_query: str = "",
    query_text: str = "",
    category: str = "all",
    radius_m: int = 10000,
    is_emergency: bool = False,
    include_routes: bool = True,
    max_results: int = 10,
    daily_limit: int = 500,
    places_enabled: bool = True,
    timeout: float = 7.0,
    enable_osm_fallback: bool = False,
    osm_config: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Execute genuine Google Maps nearby/text healthcare discovery, falling back to OpenStreetMap if enabled."""
    intent = infer_facility_intent(query=f"{query_text} {category}", category=category if category != "all" else None, is_emergency=is_emergency)
    resolved_cat = intent["category"]
    emerg_mode = intent["is_emergency"]
    cat_meta = FACILITY_CATEGORIES.get(resolved_cat, FACILITY_CATEGORIES["all"])

    external_url = build_external_maps_search_url(
        query_text or cat_meta["label"],
        location_query=location_query,
        lat=lat,
        lng=lng,
    )

    if not places_enabled or not api_key:
        if enable_osm_fallback:
            return discover_osm_healthcare(
                lat=lat,
                lng=lng,
                location_query=location_query,
                query_text=query_text,
                category=category,
                radius_m=radius_m,
                is_emergency=is_emergency,
                include_routes=include_routes,
                max_results=max_results,
                osm_config=osm_config,
                timeout=timeout,
            )
        return {
            "status": "UNCONFIGURED_API_KEY" if not api_key else "PLACES_DISABLED_BY_CONFIG",
            "live_maps_available": False,
            "active_provider": "NONE",
            "resolved_category": resolved_cat,
            "is_emergency_priority": emerg_mode,
            "intent_reason": intent["reason"],
            "resolved_location": None,
            "radius_used_m": radius_m,
            "radius_expanded": False,
            "facilities": [],
            "count": 0,
            "retrieved_at": _now_iso(),
            "external_google_maps_search_url": external_url,
            "rating_disclaimer": RATING_NON_CLINICAL_NOTE,
            "capability_disclaimer": CAPABILITY_DISCLAIMER,
            "quota": get_quota_snapshot(daily_limit),
            "notice": (
                "Live Google Maps Places/Geocoding/Routes integration requires GOOGLE_MAPS_SERVER_API_KEY on the backend. "
                "Zero synthetic/hardcoded hospitals are generated. Use the direct Google Maps link below or configure API credentials."
            ),
        }

    now_m = time.monotonic()
    with _LOCK:
        if now_m < _CIRCUIT_BREAKER["opened_until"]:
            if enable_osm_fallback:
                return discover_osm_healthcare(
                    lat=lat,
                    lng=lng,
                    location_query=location_query,
                    query_text=query_text,
                    category=category,
                    radius_m=radius_m,
                    is_emergency=is_emergency,
                    include_routes=include_routes,
                    max_results=max_results,
                    osm_config=osm_config,
                    timeout=timeout,
                )
            return {
                "status": "CIRCUIT_OPEN_TEMPORARILY_UNAVAILABLE",
                "live_maps_available": False,
                "resolved_category": resolved_cat,
                "is_emergency_priority": emerg_mode,
                "facilities": [],
                "count": 0,
                "retrieved_at": _now_iso(),
                "external_google_maps_search_url": external_url,
                "notice": "Google Maps upstream temporarily circuit-broken after consecutive errors; use external Google Maps search link.",
            }

    origin_lat, origin_lng = lat, lng
    resolved_loc: dict[str, Any] | None = None
    if (origin_lat is None or origin_lng is None) and location_query.strip():
        geo = geocode_location(location_query=location_query, api_key=api_key, daily_limit=daily_limit, timeout=timeout)
        if not geo.get("ok"):
            if enable_osm_fallback and geo.get("status") in {"INVALID_API_KEY", "QUOTA_EXCEEDED", "UNCONFIGURED_API_KEY", "NETWORK_TIMEOUT"}:
                return discover_osm_healthcare(
                    lat=lat,
                    lng=lng,
                    location_query=location_query,
                    query_text=query_text,
                    category=category,
                    radius_m=radius_m,
                    is_emergency=is_emergency,
                    include_routes=include_routes,
                    max_results=max_results,
                    osm_config=osm_config,
                    timeout=timeout,
                )
            return {
                "status": geo.get("status", "GEOCODE_FAILED"),
                "live_maps_available": geo.get("status") not in {"INVALID_API_KEY", "QUOTA_EXCEEDED", "UNCONFIGURED_API_KEY"},
                "resolved_category": resolved_cat,
                "is_emergency_priority": emerg_mode,
                "resolved_location": None,
                "facilities": [],
                "count": 0,
                "retrieved_at": _now_iso(),
                "external_google_maps_search_url": external_url,
                "quota": get_quota_snapshot(daily_limit),
                "notice": f"Location lookup returned {geo.get('status')}. Use direct Google Maps link or verify village/PIN code.",
            }
        origin_lat, origin_lng = geo["lat"], geo["lng"]
        resolved_loc = {"lat": origin_lat, "lng": origin_lng, "formatted_address": geo.get("formatted_address")}
    elif origin_lat is not None and origin_lng is not None:
        resolved_loc = {"lat": origin_lat, "lng": origin_lng, "formatted_address": "Shared Device GPS (transient)"}

    if origin_lat is None or origin_lng is None:
        return {
            "status": "LOCATION_REQUIRED",
            "live_maps_available": True,
            "resolved_category": resolved_cat,
            "is_emergency_priority": emerg_mode,
            "resolved_location": None,
            "facilities": [],
            "count": 0,
            "retrieved_at": _now_iso(),
            "external_google_maps_search_url": external_url,
            "notice": "Share GPS location or enter a village, district, city, or 6-digit Indian PIN code.",
        }

    field_mask = (
        "places.id,places.displayName,places.formattedAddress,places.location,"
        "places.types,places.primaryType,places.regularOpeningHours,"
        "places.nationalPhoneNumber,places.internationalPhoneNumber,"
        "places.websiteUri,places.googleMapsUri,places.rating,places.userRatingCount,places.businessStatus"
    )
    headers = {"Content-Type": "application/json", "X-Goog-Api-Key": api_key, "X-Goog-FieldMask": field_mask}

    # Rural radius step expansion: initial -> 15km -> 30km -> 50km if empty
    radii_to_try = [max(1000, min(50000, int(radius_m)))]
    for fallback_r in (15000, 30000, 50000):
        if fallback_r > radii_to_try[-1]:
            radii_to_try.append(fallback_r)

    use_text_search = bool(query_text.strip()) or resolved_cat not in {"all", "pharmacy", "diagnostic_lab", "clinic"}
    raw_places: list[dict[str, Any]] = []
    radius_used = radii_to_try[0]
    upstream_status = "OK_LIVE"

    for rad in radii_to_try:
        if not _check_and_increment_quota(daily_limit):
            upstream_status = "QUOTA_EXCEEDED"
            break
        radius_used = rad
        try:
            with httpx.Client(timeout=timeout) as client:
                if use_text_search:
                    q_str = f"{query_text.strip()} {cat_meta['text_suffix']}".strip()
                    if location_query.strip():
                        q_str = f"{q_str} near {location_query.strip()}"
                    r = client.post(
                        "https://places.googleapis.com/v1/places:searchText",
                        headers=headers,
                        json={
                            "textQuery": q_str,
                            "locationBias": {"circle": {"center": {"latitude": origin_lat, "longitude": origin_lng}, "radius": float(rad)}},
                            "maxResultCount": min(20, max(5, max_results)),
                        },
                    )
                else:
                    r = client.post(
                        "https://places.googleapis.com/v1/places:searchNearby",
                        headers=headers,
                        json={
                            "includedTypes": cat_meta["places_types"],
                            "maxResultCount": min(20, max(5, max_results)),
                            "locationRestriction": {"circle": {"center": {"latitude": origin_lat, "longitude": origin_lng}, "radius": float(rad)}},
                        },
                    )
            if r.status_code >= 400:
                upstream_status = _classify_http_error(r.status_code, r.text)
                if upstream_status in {"INVALID_API_KEY", "QUOTA_EXCEEDED"}:
                    with _LOCK:
                        _CIRCUIT_BREAKER["failures"] += 1
                    break
                continue
            with _LOCK:
                _CIRCUIT_BREAKER["failures"] = 0
            raw_places = (r.json() or {}).get("places") or []
            if raw_places:
                upstream_status = "OK_LIVE"
                break
        except httpx.TimeoutException:
            upstream_status = "NETWORK_TIMEOUT"
            with _LOCK:
                _CIRCUIT_BREAKER["failures"] += 1
                if _CIRCUIT_BREAKER["failures"] >= 3:
                    _CIRCUIT_BREAKER["opened_until"] = time.monotonic() + 60.0
            break
        except Exception as exc:
            upstream_status = f"NETWORK_ERROR:{type(exc).__name__}"
            with _LOCK:
                _CIRCUIT_BREAKER["failures"] += 1
            break

    if enable_osm_fallback and (not raw_places) and upstream_status in {"INVALID_API_KEY", "QUOTA_EXCEEDED", "NETWORK_TIMEOUT"}:
        return discover_osm_healthcare(
            lat=lat,
            lng=lng,
            location_query=location_query,
            query_text=query_text,
            category=category,
            radius_m=radius_m,
            is_emergency=is_emergency,
            include_routes=include_routes,
            max_results=max_results,
            osm_config=osm_config,
            timeout=timeout,
        )

    normalized = [
        _normalize_place(
            p,
            category=resolved_cat,
            origin_lat=origin_lat,
            origin_lng=origin_lng,
            api_key=api_key,
            include_route=(include_routes and idx < 5),  # Cost guard: compute driving routes only on top 5
            daily_limit=daily_limit,
        )
        for idx, p in enumerate(raw_places[:max_results])
    ]
    ranked = _rank_facilities(normalized, is_emergency=emerg_mode)

    if not ranked and upstream_status == "OK_LIVE":
        upstream_status = "NO_RESULTS"

    return {
        "status": upstream_status,
        "live_maps_available": upstream_status in {"OK_LIVE", "NO_RESULTS"},
        "resolved_category": resolved_cat,
        "is_emergency_priority": emerg_mode,
        "intent_reason": intent["reason"],
        "resolved_location": resolved_loc,
        "radius_used_m": radius_used,
        "radius_expanded": radius_used > int(radius_m),
        "facilities": ranked,
        "count": len(ranked),
        "retrieved_at": _now_iso(),
        "external_google_maps_search_url": external_url,
        "rating_disclaimer": RATING_NON_CLINICAL_NOTE,
        "capability_disclaimer": CAPABILITY_DISCLAIMER,
        "quota": get_quota_snapshot(daily_limit),
    }
