"""Lawful external integration connector registry and live health/freshness status.
Never fabricates live connections: unconfigured external systems honestly report NOT_CONFIGURED.
"""
from __future__ import annotations
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from config import Settings, PROJECT_ROOT
from integrations import (
    ABDMHIUAdapter,
    ClaimsTPAAdapter,
    DigiLockerAdapter,
    InsurerProviderAdapter,
    NABLDirectoryAdapter,
)
from policy_providers import get_provider_status


def _probe_ollama(settings: Settings) -> dict:
    if not settings.ollama_model:
        return {
            "id": "ollama_llm",
            "name": "Local Ollama LLM Provider",
            "status": "NOT_CONFIGURED",
            "source_version": "none",
            "freshness": "N/A",
            "last_success": None,
            "error": "Set OLLAMA_MODEL in backend/.env to enable local generative phrasing.",
            "note": "Deterministic grounded retrieval fallback is active.",
        }
    try:
        req = urllib.request.Request(f"{settings.ollama_url}/api/tags")
        with urllib.request.urlopen(req, timeout=2) as resp:
            data = json.load(resp)
        models = [m.get("name", "") for m in data.get("models", [])]
        matched = any(settings.ollama_model in m for m in models)
        return {
            "id": "ollama_llm",
            "name": "Local Ollama LLM Provider",
            "status": "CONFIGURED_READY" if matched else "MODEL_NOT_PULLED",
            "source_version": settings.ollama_model,
            "freshness": "LIVE_LOCAL_PROBE",
            "last_success": datetime.now(timezone.utc).isoformat(),
            "error": None if matched else f"Ollama reachable, but model '{settings.ollama_model}' not found in local tags.",
            "note": f"Endpoint: {settings.ollama_url}",
        }
    except Exception as exc:
        return {
            "id": "ollama_llm",
            "name": "Local Ollama LLM Provider",
            "status": "UNREACHABLE_FALLBACK_ACTIVE",
            "source_version": settings.ollama_model,
            "freshness": "STALE",
            "last_success": None,
            "error": str(exc)[:140],
            "note": "Falling back cleanly to deterministic grounded retrieval.",
        }


def get_connectors_status(settings: Settings, kb_meta: dict | None = None) -> dict:
    kb_dir = PROJECT_ROOT / "knowledge-base"
    kb_files = sorted(kb_dir.glob("*.md"))
    kb_mtime = (
        datetime.fromtimestamp(max(f.stat().st_mtime for f in kb_files), tz=timezone.utc).isoformat()
        if kb_files
        else None
    )
    ledger_path = PROJECT_ROOT / "backend" / "issuer_ledger.json"
    ledger_mtime = (
        datetime.fromtimestamp(ledger_path.stat().st_mtime, tz=timezone.utc).isoformat()
        if ledger_path.exists()
        else None
    )

    provider_info = get_provider_status(settings.mode)
    connectors = [
        {
            "id": "issuer_verification_api",
            "name": "Hospital / NABL Lab Verification API",
            "status": "CONFIGURED" if settings.external_issuer_api_url else "NOT_CONFIGURED",
            "diagnostic_status": "LIVE" if settings.external_issuer_api_url else ("UNCONFIGURED" if settings.mode == "PRODUCTION" else "SANDBOX"),
            "source_version": "synthetic-ledger-v1" if not settings.external_issuer_api_url else settings.external_issuer_api_url,
            "freshness": "SYNTHETIC_FIXTURE_ONLY" if not settings.external_issuer_api_url else "EXTERNAL",
            "last_success": ledger_mtime,
            "error": None if settings.external_issuer_api_url else "No external lab/NABL credentials configured; synthetic local issuer ledger active for demo fixtures only.",
            "note": "Real deployments require authenticated issuer verification endpoints or issuer-controlled PKI certificates.",
        },
        {
            "id": "insurer_product_feed",
            "name": "Insurer-Owned Product & Tariff Feed",
            "status": "CONFIGURED" if provider_info["mode"] == "LIVE" and provider_info["configured"] else ("NOT_CONFIGURED" if settings.mode == "PRODUCTION" else "LOCAL_SYNTHETIC"),
            "diagnostic_status": provider_info["diagnostic_status"],
            "source_version": provider_info["adapter"],
            "freshness": "LIVE_PARTNER" if provider_info["mode"] == "LIVE" and provider_info["configured"] else "SANDBOX_CATALOGUE",
            "last_success": kb_mtime,
            "error": None if (provider_info["mode"] == "LIVE" and provider_info["configured"]) else provider_info["note"],
            "note": "Not licensed insurer quotes or IRDAI-filed premiums unless LIVE partner credentials are configured.",
        },
        {
            "id": "policy_wording_kb",
            "name": "Approved Policy Wording Knowledge Base",
            "status": "ACTIVE_LOCAL_INDEX",
            "diagnostic_status": "LIVE",
            "source_version": (kb_meta or {}).get("version", "kb-v1"),
            "freshness": "LOCAL_MARKDOWN",
            "last_success": (kb_meta or {}).get("indexed_at") or kb_mtime,
            "error": None,
            "note": f"{len(kb_files)} approved Markdown policy documents indexed for hybrid RAG.",
        },
        {
            "id": "irdai_regulatory_feed",
            "name": "IRDAI Official Regulatory Updates",
            "status": "NOT_CONFIGURED",
            "diagnostic_status": "UNCONFIGURED",
            "source_version": "manual-2024-reference",
            "freshness": "MANUAL_REVIEW_REQUIRED",
            "last_success": None,
            "error": "No automated regulatory scraper enabled. Regulatory updates require authorized legal/compliance review before changing rules.",
            "note": "Static 2024 IRDAI reference excerpts only.",
        },
        {
            "id": "consented_wearables",
            "name": "Consented Wearable / HealthKit / ABHA Feed",
            "status": "NOT_CONFIGURED",
            "diagnostic_status": "UNCONFIGURED",
            "source_version": "none",
            "freshness": "N/A",
            "last_success": None,
            "error": "No wearable OAuth / ABHA consent gateway configured.",
            "note": "Requires explicit patient consent and clinical validation before influencing assessments.",
        },
        {
            "id": "telephony_callback",
            "name": "Telephony / Automated Callback Provider",
            "status": "CONFIGURED" if settings.telephony_provider else "NOT_CONFIGURED",
            "diagnostic_status": "LIVE" if settings.telephony_provider else "UNCONFIGURED",
            "source_version": settings.telephony_provider or "none",
            "freshness": "N/A",
            "last_success": None,
            "error": None if settings.telephony_provider else "No telephony provider configured; callback requests persist locally as 'Callback requested' tickets only.",
            "note": "Never claims 'Call connected' without an active configured telephony provider.",
        },
        {
            "id": "malware_scanner",
            "name": "Upload Malware Scanner",
            "status": "CONFIGURED" if settings.malware_scan_cmd else "NOT_CONFIGURED",
            "diagnostic_status": "LIVE" if settings.malware_scan_cmd else "UNCONFIGURED",
            "source_version": "external-cli" if settings.malware_scan_cmd else "static-hygiene-only",
            "freshness": "ON_UPLOAD",
            "last_success": None,
            "error": None if settings.malware_scan_cmd else "External AV scanner not configured; built-in magic-byte, macro, and PDF active-content checks are active.",
            "note": "Connect ClamAV or equivalent scanner via MALWARE_SCAN_CMD for production.",
        },
        {
            **_probe_ollama(settings),
            "diagnostic_status": (
                "LIVE" if _probe_ollama(settings)["status"] == "CONFIGURED_READY"
                else "UNCONFIGURED" if _probe_ollama(settings)["status"] == "NOT_CONFIGURED"
                else "ERROR"
            ),
        },
    ]

    # Include modular V6 public-DPI & partner integration adapters with honest LIVE/SANDBOX/UNAVAILABLE states
    v6_adapters = [
        DigiLockerAdapter().health(),
        ABDMHIUAdapter().health(),
        NABLDirectoryAdapter().health(),
        InsurerProviderAdapter(system_mode=settings.mode).health(),
        ClaimsTPAAdapter().health(),
    ]
    for h in v6_adapters:
        connectors.append(
            {
                "id": h.id,
                "name": h.name,
                "status": "CONFIGURED" if h.configured else "NOT_CONFIGURED",
                "diagnostic_status": "UNCONFIGURED" if h.state.value == "UNAVAILABLE" else h.state.value,
                "adapter_state": h.state.value,
                "source_version": h.official_docs or "adapter-v6",
                "freshness": "ADAPTER_HEALTH_CHECK",
                "last_success": h.checked_at if h.configured else None,
                "required_env_vars": h.required_env_vars,
                "error": None if h.configured else h.note,
                "note": h.note,
            }
        )

    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "environment": settings.env,
        "mode": settings.mode,
        "demo_mode": settings.demo_mode,
        "connectors": connectors,
        "notice": "Connectors without live credentials explicitly show UNCONFIGURED/NOT_CONFIGURED. No external live feeds are fabricated.",
    }


def get_admin_integrations_report(settings: Settings, database=None, verify_live: bool = False) -> dict:
    """Centralized admin-only API readiness & connectivity verification matrix (never reveals raw secrets)."""
    from insuramap import geocode_location, get_quota_snapshot
    from knowledge_registry import fetch_live_authorized_health_update
    from response_validator import detect_configured_llm_provider, invoke_configured_llm

    checked_at = datetime.now(timezone.utc).isoformat()
    llm_prov = detect_configured_llm_provider()

    def _entry(
        pid: str,
        provider: str,
        configured: bool,
        capabilities: list[str],
        required_vars: list[str],
        *,
        status: str | None = None,
        error: str | None = None,
        quota: dict | None = None,
    ) -> dict:
        st = status or ("CONFIGURED_BUT_UNVERIFIED" if configured else "UNCONFIGURED")
        return {
            "id": pid,
            "provider": provider,
            "configured": configured,
            "status": st,  # LIVE_VERIFIED | CONFIGURED_BUT_UNVERIFIED | UNCONFIGURED | EXTERNALLY_BLOCKED | FAILED
            "verified_at": checked_at if st == "LIVE_VERIFIED" else None,
            "checked_at": checked_at,
            "capabilities": capabilities,
            "required_env_vars": required_vars,
            "error": error,
            "quota": quota,
        }

    # 1. LLM Provider
    llm_configured = bool(llm_prov["configured"])
    llm_status = "UNCONFIGURED"
    llm_err = None
    if llm_configured:
        if verify_live:
            txt, _, _, is_live = invoke_configured_llm(
                system_prompt="Reply OK.",
                user_prompt="Health check ping.",
            )
            llm_status = "LIVE_VERIFIED" if (is_live and txt) else "FAILED"
            if llm_status == "FAILED":
                llm_err = "Configured LLM provider did not return a live response."
        else:
            llm_status = "CONFIGURED_BUT_UNVERIFIED"

    # 2. Google Maps Platform
    gm_configured = bool(settings.google_maps_server_api_key)
    gm_status = "UNCONFIGURED"
    gm_err = None
    if gm_configured:
        if verify_live:
            g = geocode_location(
                location_query="Pune, Maharashtra",
                api_key=settings.google_maps_server_api_key,
                daily_limit=settings.google_maps_daily_quota_limit,
            )
            gm_status = "LIVE_VERIFIED" if g.get("ok") else "FAILED"
            if gm_status == "FAILED":
                gm_err = str(g.get("status"))
        else:
            gm_status = "CONFIGURED_BUT_UNVERIFIED"

    # 3. PubMed Live Knowledge Fetch
    pm_configured = bool(settings.live_knowledge_fetch)
    pm_status = "UNCONFIGURED"
    pm_err = None
    if pm_configured:
        if verify_live:
            pm = fetch_live_authorized_health_update("dengue prevention")
            pm_status = "LIVE_VERIFIED" if pm.get("available") else "FAILED"
            if pm_status == "FAILED":
                pm_err = str(pm.get("status"))
        else:
            pm_status = "CONFIGURED_BUT_UNVERIFIED"

    # 4. Speech (Sarvam AI) & Exotel Telephony
    sp_conf = bool(settings.speech_provider and settings.speech_api_key)
    tel_conf = bool(settings.telephony_provider and settings.telephony_account_id and settings.telephony_api_key)

    # 5. Database
    db_engine = getattr(database, "engine", "sqlite") if database is not None else "sqlite"
    db_ok = False
    db_err = None
    if database is not None:
        try:
            with database.connect() as con:
                con.execute("SELECT 1").fetchone()
            db_ok = True
        except Exception as exc:
            db_err = str(exc)[:100]

    integrations = [
        _entry(
            "llm_inference",
            f"LLM ({llm_prov.get('provider')}: {llm_prov.get('model')})",
            llm_configured,
            ["Agent orchestration", "Multilingual reasoning", "Grounded summarization"],
            ["GEMINI_API_KEY|LLM_API_KEY|OLLAMA_MODEL"],
            status=llm_status,
            error=llm_err,
        ),
        _entry(
            "sarvam_speech",
            f"Speech AI ({settings.speech_provider or 'Unconfigured'})",
            sp_conf,
            ["11-language STT/WSS", "Multi-chunk TTS"],
            ["SPEECH_PROVIDER", "SPEECH_API_KEY"],
            status="CONFIGURED_BUT_UNVERIFIED" if sp_conf else "EXTERNALLY_BLOCKED",
        ),
        _entry(
            "exotel_telephony",
            f"Telephony ({settings.telephony_provider or 'Unconfigured'})",
            tel_conf,
            ["Inbound PSTN DID", "AgentStream 20ms u-law WebSocket"],
            ["TELEPHONY_PROVIDER", "INSURACALL_PHONE_NUMBER", "TELEPHONY_ACCOUNT_ID", "TELEPHONY_API_KEY", "TELEPHONY_API_SECRET", "PUBLIC_WEBHOOK_URL", "PUBLIC_AUDIO_WEBSOCKET_URL"],
            status="CONFIGURED_BUT_UNVERIFIED" if tel_conf else "EXTERNALLY_BLOCKED",
        ),
        _entry(
            "google_maps_insuramap",
            "Google Maps Platform (Geocoding, Places New, Routes v2)",
            gm_configured,
            ["Nearby/Text hospital discovery", "PIN/village geocoding", "Driving route duration"],
            ["GOOGLE_MAPS_SERVER_API_KEY", "VITE_GOOGLE_MAPS_JS_API_KEY"],
            status=gm_status,
            error=gm_err,
            quota=get_quota_snapshot(settings.google_maps_daily_quota_limit),
        ),
        _entry(
            "pubmed_knowledge_fetch",
            "NCBI PubMed E-utilities Live Abstract Retrieval",
            pm_configured,
            ["Allowlisted live esearch + efetch abstracts"],
            ["LIVE_KNOWLEDGE_FETCH=true"],
            status=pm_status,
            error=pm_err,
        ),
        _entry(
            "smtp_email",
            f"SMTP Email ({settings.smtp_host or 'Unconfigured'})",
            bool(settings.smtp_host and settings.smtp_user and settings.smtp_pass),
            ["Email verification", "Password recovery"],
            ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS", "SMTP_FROM"],
        ),
        _entry(
            "sms_otp",
            "SMS OTP Delivery Gateway",
            bool(settings.sms_api_url and settings.sms_api_key),
            ["Phone ownership OTP"],
            ["SMS_API_URL", "SMS_API_KEY"],
        ),
        _entry(
            "database",
            f"Database ({db_engine})",
            True,
            ["Persistent healthcare records", "Hash-chained audit log"],
            ["DATABASE_URL (optional PostgreSQL)"],
            status="LIVE_VERIFIED" if db_ok else "FAILED",
            error=db_err,
        ),
    ]
    return {
        "checked_at": checked_at,
        "environment": settings.env,
        "mode": settings.mode,
        "integrations": integrations,
        "security_note": "Full API keys and secrets are strictly redacted from status responses.",
    }
