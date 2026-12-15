"""V1.4 Patch Verification Tests: 50fps Telephony WS, Multi-Chunk TTS, Native Language Synthesis, PII-Safe PubMed & Admin Matrix."""
from __future__ import annotations

import base64
from io import BytesIO
import uuid
import wave

from fastapi.testclient import TestClient

import insuracall
import knowledge_registry
import main
from medical_rag import get_medical_index
from retrieval import answer as rag_answer


def _make_wav_b64(freq_val: int = 0, n_frames: int = 800, rate: int = 8000) -> str:
    buf = BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((freq_val.to_bytes(2, "little", signed=True)) * n_frames)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def test_websocket_allows_50fps_20ms_exotel_frames_without_rate_limit():
    with TestClient(main.app) as client:
        wb = client.post("/api/insuracall/webhook/inbound", json={"CallSid": f"V14-50FPS-{uuid.uuid4().hex[:6]}", "From": "+919820011221"}).json()
        ulaw_20ms = base64.b64encode(b"\xff" * 160).decode("ascii")
        with client.websocket_connect(wb["stream_ws_url"]) as ws:
            conn = ws.receive_json()
            assert conn["event"] == "connected"
            # Send 50 consecutive 20ms media frames cleanly within 1 second
            rate_limited = 0
            for idx in range(50):
                ws.send_json({"event": "media", "streamSid": "str-50fps", "media": {"track": "inbound", "payload": ulaw_20ms}})
                ev = ws.receive_json()
                if ev.get("event") == "rate_limit":
                    rate_limited += 1
            assert rate_limited == 0, "Legitimate 50fps 20ms Exotel frames must NOT trigger rate limit"


def test_merge_wav_b64_chunks_preserves_all_ordered_audio_segments():
    w1 = _make_wav_b64(100, n_frames=400)
    w2 = _make_wav_b64(200, n_frames=600)
    w3 = _make_wav_b64(300, n_frames=500)
    merged = insuracall.merge_wav_b64_chunks([w1, w2, w3])
    assert merged
    raw = base64.b64decode(merged)
    with wave.open(BytesIO(raw), "rb") as wf:
        assert wf.getnframes() == 1500


def test_pubmed_pii_sanitization_and_efetch_abstract_parsing(monkeypatch):
    clean_q = knowledge_registry.sanitize_external_health_query(
        "Patient Ramesh Kumar +91 9820011223 email test@example.org dengue platelet warning"
    )
    assert "9820011223" not in clean_q
    assert "test@example.org" not in clean_q
    assert "Ramesh" not in clean_q
    assert "dengue" in clean_q.lower()

    class FakeHttpResp:
        def __init__(self, content: bytes):
            self._c = content
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return self._c

    def fake_urlopen(req, timeout=5.0):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "esearch.fcgi" in url:
            return FakeHttpResp(b'{"esearchresult":{"idlist":["99887766"]}}')
        return FakeHttpResp(
            b"<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>99887766</PMID><Article><Journal><Title>ICMR J</Title><JournalIssue><PubDate><Year>2026</Year></PubDate></JournalIssue></Journal><ArticleTitle>Dengue Platelet Care</ArticleTitle><Abstract><AbstractText>Avoid NSAIDs in suspected dengue fever.</AbstractText></Abstract></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"
        )

    knowledge_registry._LIVE_CB_FAILS.update({"count": 0, "opened_until": 0.0})
    monkeypatch.setenv("LIVE_KNOWLEDGE_FETCH", "true")
    monkeypatch.setattr(knowledge_registry.urllib.request, "urlopen", fake_urlopen)
    out = knowledge_registry.fetch_live_authorized_health_update("dengue fever")
    assert out["status"] == "LIVE_RETRIEVED"
    assert out["items"][0]["pmid"] == "99887766"
    assert "Avoid NSAIDs" in out["items"][0]["abstract_excerpt"]
    assert out["items"][0]["evidence_classification"] == "RECENT_RESEARCH_NOT_ESTABLISHED_CONSENSUS"


def test_expanded_corpus_and_native_language_guidance_not_english_only():
    idx = get_medical_index()
    idx.refresh()
    assert idx.meta["chunk_count"] >= 75

    for lang_code in ("hi", "mr", "ta", "te"):
        ans = rag_answer("What does HbA1c diabetes test measure?", {"patient": {"name": "Test"}, "documents": []}, language=lang_code)
        assert ans["language"] == lang_code
        # Substantive body contains regional Unicode characters, not only an English paragraph
        non_ascii = sum(1 for ch in ans["answer"] if ord(ch) > 127)
        assert non_ascii >= 40, f"Expected substantial native-script content for {lang_code}"


def test_admin_integration_status_endpoint_rbac_and_secret_redaction():
    with TestClient(main.app) as client:
        tok_pat = client.post("/api/login", json={"username": "customer", "password": "Demo@123"}).json()["token"]
        tok_ins = client.post("/api/login", json={"username": "insurer", "password": "Demo@123"}).json()["token"]
        assert client.get("/api/admin/integrations/status", headers={"Authorization": f"Bearer {tok_pat}"}).status_code == 403
        rep = client.get("/api/admin/integrations/status", headers={"Authorization": f"Bearer {tok_ins}"})
        assert rep.status_code == 200
        d = rep.json()
        assert any(i["id"] == "database" and i["status"] == "LIVE_VERIFIED" for i in d["integrations"])
        assert "AIza" not in str(d)
