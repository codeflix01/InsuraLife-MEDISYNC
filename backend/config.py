"""Central configuration and safe .env loading for InsuraLife.
Enforces strict security boundaries when INSURALIFE_ENV=production.
"""
from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_ROOT.parent
DEMO_FALLBACK_SECRET = "ONLY-DEMO-CHANGE-BEFORE-ANY-REAL-DEPLOYMENT"

# Automatically load backend/.env without overriding explicit environment variables
# (important so pytest and container/host env vars always take precedence).
load_dotenv(BACKEND_ROOT / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    env: str
    mode: str  # PUBLIC_DEMO | SANDBOX | PRODUCTION
    demo_mode: bool
    sandbox_provider_enabled: bool
    state_dir: Path
    files_dir: Path
    db_path: Path
    jwt_secret: str
    jwt_exp_hours: int
    ollama_model: str
    ollama_url: str
    telephony_provider: str
    malware_scan_cmd: str
    external_issuer_api_url: str
    rate_limit_per_min: int
    cors_origins: tuple[str, ...]
    max_upload_bytes: int
    insuracall_phone_number: str = ""
    telephony_account_id: str = ""
    telephony_api_key: str = ""
    telephony_api_secret: str = ""
    public_webhook_url: str = ""
    public_audio_websocket_url: str = ""
    speech_provider: str = ""
    speech_api_key: str = ""
    call_recording_enabled: bool = False
    database_url: str = ""
    llm_api_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    facilities_api_url: str = ""
    facilities_api_key: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str = ""
    smtp_from: str = ""
    sms_api_url: str = ""
    sms_api_key: str = ""
    google_maps_server_api_key: str = ""
    google_maps_browser_api_key: str = ""
    google_maps_places_enabled: bool = True
    google_maps_daily_quota_limit: int = 500
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    live_knowledge_fetch: bool = False
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    osm_fallback_enabled: bool = True
    osm_nominatim_url: str = "https://nominatim.openstreetmap.org"
    osm_overpass_url: str = "https://overpass-api.de/api/interpreter"
    osm_osrm_url: str = "https://router.project-osrm.org"
    osm_user_agent: str = "InsuraLife-MEDISYNC/1.0 (https://insuralife-medisync.vercel.app)"
    telephony_free_minutes_cap: int = 500
    telephony_auto_disable_on_exhaustion: bool = True
    telephony_hard_spend_cap_inr: float = 450.0
    telephony_did_monthly_rental_inr: float = 150.0
    telephony_estimated_per_min_inr: float = 0.73
    telephony_min_balance_inr: float = 50.0
    telephony_did_expires_at: str = ""
    telephony_rental_guard_hours: int = 48
    telephony_balance_api_url: str = ""
    telephony_zero_spend_fail_closed: bool = True
    telephony_promo_credits_verified: bool = False
    persist_doc_blobs_in_db: bool = True


def load_settings() -> Settings:
    env = os.environ.get("INSURALIFE_ENV", "demo").strip().lower()
    raw_mode = os.environ.get("INSURALIFE_MODE", "").strip().upper()
    if raw_mode in {"PUBLIC_DEMO", "SANDBOX", "PRODUCTION"}:
        mode = raw_mode
        if mode == "PRODUCTION":
            env = "production"
    else:
        mode = "PRODUCTION" if env == "production" else ("SANDBOX" if env == "sandbox" else "PUBLIC_DEMO")

    is_prod = (env == "production") or (mode == "PRODUCTION")
    allow_demo_raw = os.environ.get("INSURALIFE_ALLOW_DEMO_MODE", "false" if is_prod else "true").strip().lower()
    demo_mode = (allow_demo_raw in {"1", "true", "yes"}) and not is_prod
    sandbox_provider_enabled = not is_prod

    jwt_secret = os.environ.get("INSURALIFE_JWT_SECRET", "").strip()
    if is_prod:
        if not jwt_secret or jwt_secret == DEMO_FALLBACK_SECRET or len(jwt_secret) < 32:
            raise RuntimeError(
                "INSURALIFE_ENV=production / INSURALIFE_MODE=PRODUCTION requires INSURALIFE_JWT_SECRET (>=32 chars, never the demo fallback)."
            )
    else:
        if not jwt_secret:
            jwt_secret = DEMO_FALLBACK_SECRET

    state_dir = Path(os.environ.get("INSURALIFE_STATE_DIR", str(BACKEND_ROOT / "runtime")))
    state_dir.mkdir(parents=True, exist_ok=True)
    files_dir = state_dir / "private_uploads"
    files_dir.mkdir(parents=True, exist_ok=True)

    origins_raw = os.environ.get("INSURALIFE_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    cors_origins = tuple(o.strip() for o in origins_raw.split(",") if o.strip())

    return Settings(
        env=env,
        mode=mode,
        demo_mode=demo_mode,
        sandbox_provider_enabled=sandbox_provider_enabled,
        state_dir=state_dir,
        files_dir=files_dir,
        db_path=state_dir / "insuralife.db",
        jwt_secret=jwt_secret,
        jwt_exp_hours=int(os.environ.get("INSURALIFE_JWT_EXP_HOURS", "8")),
        ollama_model=os.environ.get("OLLAMA_MODEL", "").strip(),
        ollama_url=os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").strip().rstrip("/"),
        telephony_provider=os.environ.get("TELEPHONY_PROVIDER", "").strip(),
        malware_scan_cmd=os.environ.get("MALWARE_SCAN_CMD", "").strip(),
        external_issuer_api_url=os.environ.get("EXTERNAL_ISSUER_API_URL", "").strip(),
        rate_limit_per_min=int(os.environ.get("INSURALIFE_RATE_LIMIT_PER_MIN", "180")),
        cors_origins=cors_origins,
        max_upload_bytes=10 * 1024 * 1024,
        insuracall_phone_number=os.environ.get("INSURACALL_PHONE_NUMBER", "").strip(),
        telephony_account_id=os.environ.get("TELEPHONY_ACCOUNT_ID", "").strip(),
        telephony_api_key=os.environ.get("TELEPHONY_API_KEY", "").strip(),
        telephony_api_secret=os.environ.get("TELEPHONY_API_SECRET", "").strip(),
        public_webhook_url=os.environ.get("PUBLIC_WEBHOOK_URL", "").strip(),
        public_audio_websocket_url=os.environ.get("PUBLIC_AUDIO_WEBSOCKET_URL", "").strip(),
        speech_provider=os.environ.get("SPEECH_PROVIDER", "").strip(),
        speech_api_key=os.environ.get("SPEECH_API_KEY", "").strip(),
        call_recording_enabled=os.environ.get("CALL_RECORDING_ENABLED", "false").strip().lower() in {"1", "true", "yes"},
        database_url=os.environ.get("DATABASE_URL", "").strip(),
        llm_api_url=os.environ.get("LLM_API_URL", "").strip().rstrip("/"),
        llm_api_key=os.environ.get("LLM_API_KEY", "").strip(),
        llm_model=os.environ.get("LLM_MODEL", "").strip(),
        facilities_api_url=os.environ.get("FACILITIES_API_URL", "").strip().rstrip("/"),
        facilities_api_key=os.environ.get("FACILITIES_API_KEY", "").strip(),
        smtp_host=os.environ.get("SMTP_HOST", "").strip(),
        smtp_port=int(os.environ.get("SMTP_PORT", "587")),
        smtp_user=os.environ.get("SMTP_USER", "").strip(),
        smtp_pass=os.environ.get("SMTP_PASS", "").strip(),
        smtp_from=os.environ.get("SMTP_FROM", "").strip(),
        sms_api_url=os.environ.get("SMS_API_URL", "").strip().rstrip("/"),
        sms_api_key=os.environ.get("SMS_API_KEY", "").strip(),
        google_maps_server_api_key=(
            os.environ.get("GOOGLE_MAPS_SERVER_API_KEY", "").strip()
            or os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
        ),
        google_maps_browser_api_key=os.environ.get("GOOGLE_MAPS_BROWSER_API_KEY", "").strip(),
        google_maps_places_enabled=os.environ.get("GOOGLE_MAPS_PLACES_ENABLED", "true").strip().lower() in {"1", "true", "yes"},
        google_maps_daily_quota_limit=int(os.environ.get("GOOGLE_MAPS_DAILY_QUOTA_LIMIT", "500")),
        gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
        gemini_model=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
        live_knowledge_fetch=os.environ.get("LIVE_KNOWLEDGE_FETCH", "false").strip().lower() in {"1", "true", "yes"},
        livekit_url=os.environ.get("LIVEKIT_URL", "").strip(),
        livekit_api_key=os.environ.get("LIVEKIT_API_KEY", "").strip(),
        livekit_api_secret=os.environ.get("LIVEKIT_API_SECRET", "").strip(),
        osm_fallback_enabled=os.environ.get("OSM_FALLBACK_ENABLED", "true").strip().lower() in {"1", "true", "yes"},
        osm_nominatim_url=os.environ.get("OSM_NOMINATIM_URL", "https://nominatim.openstreetmap.org").strip().rstrip("/"),
        osm_overpass_url=os.environ.get("OSM_OVERPASS_URL", "https://overpass-api.de/api/interpreter").strip(),
        osm_osrm_url=os.environ.get("OSM_OSRM_URL", "https://router.project-osrm.org").strip().rstrip("/"),
        osm_user_agent=os.environ.get("OSM_USER_AGENT", "InsuraLife-MEDISYNC/1.0 (https://insuralife-medisync.vercel.app)").strip(),
        telephony_free_minutes_cap=int(os.environ.get("TELEPHONY_FREE_MINUTES_CAP", "500")),
        telephony_auto_disable_on_exhaustion=os.environ.get("TELEPHONY_AUTO_DISABLE_ON_EXHAUSTION", "true").strip().lower() in {"1", "true", "yes"},
        telephony_hard_spend_cap_inr=float(os.environ.get("TELEPHONY_HARD_SPEND_CAP_INR", "450.0")),
        telephony_did_monthly_rental_inr=float(os.environ.get("TELEPHONY_DID_MONTHLY_RENTAL_INR", "150.0")),
        telephony_estimated_per_min_inr=float(os.environ.get("TELEPHONY_ESTIMATED_PER_MIN_INR", "0.73")),
        telephony_min_balance_inr=float(os.environ.get("TELEPHONY_MIN_BALANCE_INR", "50.0")),
        telephony_did_expires_at=os.environ.get("TELEPHONY_DID_EXPIRES_AT", "").strip(),
        telephony_rental_guard_hours=int(os.environ.get("TELEPHONY_RENTAL_GUARD_HOURS", "48")),
        telephony_balance_api_url=os.environ.get("TELEPHONY_BALANCE_API_URL", "").strip(),
        telephony_zero_spend_fail_closed=os.environ.get("TELEPHONY_ZERO_SPEND_FAIL_CLOSED", "true").strip().lower() in {"1", "true", "yes"},
        telephony_promo_credits_verified=os.environ.get("TELEPHONY_PROMO_CREDITS_VERIFIED", "false").strip().lower() in {"1", "true", "yes"},
        persist_doc_blobs_in_db=os.environ.get("INSURALIFE_PERSIST_BLOBS_IN_DB", "true").strip().lower() in {"1", "true", "yes"},
    )
