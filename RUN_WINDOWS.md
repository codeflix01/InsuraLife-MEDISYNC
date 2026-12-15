# Running InsuraLife MEDISYNC V1.1 on Windows (PowerShell)

## Prerequisites
- **Python 3.12+**
- **Node.js 20+** (use `npm.cmd` in PowerShell if script execution policy restricts `npm.ps1`)
- Optional: **Tesseract OCR** (fallback for image-only scans alongside RapidOCR ONNX)
- Optional: **External/Local LLM** (`LLM_API_URL` / `LLM_API_KEY` or local Ollama `OLLAMA_MODEL`)
- Optional: **PostgreSQL 15+** with `backend/requirements-postgres.txt` when setting `DATABASE_URL`

---

## 1. Backend Setup (FastAPI + SQLite WAL / PostgreSQL)

```powershell
cd InsuraLife_Dynamic_Final\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Start the API server (`PUBLIC_DEMO`, `SANDBOX`, or `PRODUCTION` mode):
```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```
- Liveness check: `http://127.0.0.1:8000/api/health`
- Readiness probe: `http://127.0.0.1:8000/api/ready`

---

## 2. Frontend Setup (React 18 + Vite PWA)

```powershell
cd InsuraLife_Dynamic_Final\frontend
npm.cmd install
npm.cmd run dev
```
Open `http://127.0.0.1:5173` in your browser.

Production frontend build:
```powershell
npm.cmd run build
```

---

## 3. Running Verification Tests & Benchmarks

```powershell
cd InsuraLife_Dynamic_Final\backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe evaluation\run_medisync_benchmarks.py
```

---

## 4. Database Backup & PostgreSQL Migration

```powershell
# Hot online SQLite backup + SHA-256 verification:
.\backend\.venv\Scripts\python.exe scripts\backup_db.py backup

# Optional PostgreSQL migration (requires running PostgreSQL + DATABASE_URL):
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-postgres.txt
$env:DATABASE_URL = "postgresql://user:pass@localhost:5432/medisync"
.\backend\.venv\Scripts\python.exe scripts\migrate_sqlite_to_postgres.py
```
