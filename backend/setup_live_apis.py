"""Secure Local Credential & Live API Activation Wizard for InsuraLife MEDISYNC V1.4.

Usage:
    backend\\.venv\\Scripts\\python.exe backend\\setup_live_apis.py

Features:
  - Uses masked `getpass.getpass` prompts so entered API keys are never echoed to terminal history.
  - Auto-generates cryptographically strong `INSURALIFE_JWT_SECRET` and `POSTGRES_PASSWORD` if missing/weak.
  - Writes strictly to local ignored `backend/.env`, `frontend/.env`, and root `.env` (never commits or zips `.env`).
  - Separates backend Google Maps server key (`GOOGLE_MAPS_SERVER_API_KEY`) from browser key (`VITE_GOOGLE_MAPS_JS_API_KEY`).
  - Runs real live connectivity verification (`get_admin_integrations_report(verify_live=True)`) after saving.
"""
from __future__ import annotations

from getpass import getpass
from pathlib import Path
import secrets
import sys

BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from config import DEMO_FALLBACK_SECRET, load_settings
from connectors import get_admin_integrations_report


def _read_env_map(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def _write_env_map(path: Path, data: dict[str, str], header: str) -> None:
    lines = [f"# {header} (NEVER commit to Git or share publicly)"]
    for k, v in data.items():
        lines.append(f"{k}={v}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def ensure_internal_secrets() -> None:
    b_env_path = BACKEND_DIR / ".env"
    r_env_path = ROOT_DIR / ".env"
    f_env_path = ROOT_DIR / "frontend" / ".env"

    b_env = _read_env_map(b_env_path)
    cur_jwt = b_env.get("INSURALIFE_JWT_SECRET", "")
    if not cur_jwt or cur_jwt == DEMO_FALLBACK_SECRET or "replace-with" in cur_jwt or len(cur_jwt) < 32:
        b_env["INSURALIFE_JWT_SECRET"] = secrets.token_urlsafe(48)
    b_env.setdefault("LIVE_KNOWLEDGE_FETCH", "true")
    b_env.setdefault("GEMINI_MODEL", "gemini-2.0-flash")
    b_env.setdefault("GOOGLE_MAPS_PLACES_ENABLED", "true")
    b_env.setdefault("GOOGLE_MAPS_DAILY_QUOTA_LIMIT", "500")
    _write_env_map(b_env_path, b_env, "InsuraLife MEDISYNC Local Backend Environment")

    r_env = _read_env_map(r_env_path)
    if not r_env.get("POSTGRES_PASSWORD"):
        r_env["POSTGRES_PASSWORD"] = secrets.token_urlsafe(24)
    r_env.setdefault("POSTGRES_DB", "medisync")
    r_env.setdefault("POSTGRES_USER", "medisync")
    r_env["INSURALIFE_JWT_SECRET"] = b_env["INSURALIFE_JWT_SECRET"]
    r_env.setdefault("INSURALIFE_CORS_ORIGINS", b_env.get("INSURALIFE_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"))
    _write_env_map(r_env_path, r_env, "InsuraLife MEDISYNC Root Docker Compose Environment")

    f_env = _read_env_map(f_env_path)
    f_env.setdefault("VITE_GOOGLE_MAPS_JS_API_KEY", "")
    _write_env_map(f_env_path, f_env, "InsuraLife MEDISYNC Frontend Build Environment")


def interactive_wizard() -> None:
    ensure_internal_secrets()
    b_env_path = BACKEND_DIR / ".env"
    f_env_path = ROOT_DIR / "frontend" / ".env"
    b_env = _read_env_map(b_env_path)
    f_env = _read_env_map(f_env_path)

    print("\n=== InsuraLife MEDISYNC Live API Setup Wizard (Leave blank & press Enter to keep existing) ===\n")
    prompts = [
        ("GEMINI_API_KEY", "Google Gemini API Key (https://aistudio.google.com/apikey)", True, b_env),
        ("OLLAMA_MODEL", "Local Ollama Model if running locally (e.g. llama3.2:latest or qwen2.5:3b)", False, b_env),
        ("SPEECH_PROVIDER", "Speech Provider (enter 'sarvam' if using Sarvam AI)", False, b_env),
        ("SPEECH_API_KEY", "Sarvam AI Subscription Key (https://dashboard.sarvam.ai/)", True, b_env),
        ("TELEPHONY_PROVIDER", "Telephony Provider (enter 'exotel' if using Exotel)", False, b_env),
        ("INSURACALL_PHONE_NUMBER", "Exotel Virtual DID (+91...)", False, b_env),
        ("TELEPHONY_ACCOUNT_ID", "Exotel Account SID", False, b_env),
        ("TELEPHONY_API_KEY", "Exotel API Key", True, b_env),
        ("TELEPHONY_API_SECRET", "Exotel API Token / Secret", True, b_env),
        ("PUBLIC_WEBHOOK_URL", "Public HTTPS Webhook URL (https://<domain>/api/insuracall/webhook/inbound)", False, b_env),
        ("PUBLIC_AUDIO_WEBSOCKET_URL", "Public WSS Stream URL (wss://<domain>/api/insuracall/ws)", False, b_env),
        ("GOOGLE_MAPS_SERVER_API_KEY", "Google Maps SERVER Key (Places New + Geocoding + Routes)", True, b_env),
        ("VITE_GOOGLE_MAPS_JS_API_KEY", "Google Maps BROWSER JS Key (HTTP-referrer restricted)", True, f_env),
        ("SMTP_HOST", "SMTP Host (e.g. smtp.gmail.com)", False, b_env),
        ("SMTP_USER", "SMTP Username / Email", False, b_env),
        ("SMTP_PASS", "SMTP App Password", True, b_env),
        ("SMTP_FROM", "SMTP From Address", False, b_env),
        ("SMS_API_URL", "SMS Gateway Endpoint URL", False, b_env),
        ("SMS_API_KEY", "SMS Gateway API Key", True, b_env),
    ]
    for key, label, is_secret, target_map in prompts:
        existing_badge = "[SET]" if target_map.get(key) else "[EMPTY]"
        prompt_str = f"{label} {existing_badge}: "
        val = getpass(prompt_str) if is_secret else input(prompt_str)
        if val.strip():
            target_map[key] = val.strip()
            if key == "VITE_GOOGLE_MAPS_JS_API_KEY":
                b_env["GOOGLE_MAPS_BROWSER_API_KEY"] = val.strip()

    _write_env_map(b_env_path, b_env, "InsuraLife MEDISYNC Local Backend Environment")
    _write_env_map(f_env_path, f_env, "InsuraLife MEDISYNC Frontend Build Environment")
    ensure_internal_secrets()

    print("\nSaved cleanly to backend/.env, frontend/.env, and .env (secrets NOT printed). Running live probe checks...\n")
    from dotenv import load_dotenv
    load_dotenv(b_env_path, override=True)
    rep = get_admin_integrations_report(load_settings(), verify_live=True)
    for item in rep["integrations"]:
        print(f"- {item['id']:24s} -> {item['status']} ({item.get('error') or 'OK'})")


if __name__ == "__main__":
    if "--init-only" in sys.argv:
        ensure_internal_secrets()
        print("INTERNAL_SECRETS_INITIALIZED")
    else:
        interactive_wizard()
