#!/usr/bin/env python3
"""
Testes TDD para o cliente canônico JEV (W9-JEV-CLIENTE-DOUTRINA, R14/R29).

Cobre o contrato de jev_client.py (skills/jev-mesh/tooling/jev_client.py):
- decide() happy path contra slot fake (http.server em thread): retorno
  normalizado {"results", "latency_ms", "backend", "model"};
- url morta -> JevOfflineError (fail-closed, sem inventar dados);
- payload inválido sem "type" -> validate_questions() False;
- resposta 200 sem "results" -> JevInvalidResponse;
- latência numérica (server-reportada e fallback wall-clock);
- timeout -> JevOfflineError;
- retry de transporte bornado (máx 1 — nunca loop realimentado);
- __main__ --selftest: url morta -> erro tipado, SEM traceback.

Zero rede externa: o único servidor dos testes é um slot fake localhost
(http.server, porta efêmera) e uma URL morta (127.0.0.1:1, refused
imediato) — o pytest NUNCA depende da malha :9198 real estar online.

RED-first: escrito ANTES da implementação (evidência no relatório da task).
"""

import http.server
import importlib.util
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

TOOLING = Path(__file__).resolve().parents[1] / "skills" / "jev-mesh" / "tooling"
JEV_CLIENT_PY = TOOLING / "jev_client.py"

_spec = importlib.util.spec_from_file_location("jev_client", JEV_CLIENT_PY)
jev_client = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(jev_client)

decide = jev_client.decide
validate_questions = jev_client.validate_questions
JevOfflineError = jev_client.JevOfflineError
JevInvalidResponse = jev_client.JevInvalidResponse

QUESTIONS = {"urgente": {"type": "noul", "instructions": "Requer acao humana imediata?"}}
URL_MORTA = "http://127.0.0.1:1/v1/decisions"

VALID = {"results": {"urgente": {"value": False, "probability": 0.96,
                                 "confidence": 0.96}},
         "latency_ms": 47.0, "backend": "edgejev-neural",
         "model": "edgejev-laya-int8"}


# ---------------------------------------------------------------------------
# Slot fake — http.server em thread (porta efêmera, stdlib pura)
# ---------------------------------------------------------------------------

def _make_handler(queue, delay):
    """Handler com fila de respostas programadas (a última repete)."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 — nome exigido pelo http.server
            cls = type(self)
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            cls.requests += 1
            resp = cls.queue[min(cls.requests - 1, len(cls.queue) - 1)]
            if cls.delay:
                time.sleep(cls.delay)
            body = resp.get("body", {})
            payload = body if isinstance(body, bytes) else (
                body.encode() if isinstance(body, str) else json.dumps(body).encode())
            try:
                self.send_response(resp.get("status", 200))
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass  # cliente desistiu (timeout) — ok no slot fake

        def log_message(self, *args):  # silencia stderr do handler
            pass

    Handler.queue = list(queue)
    Handler.delay = float(delay)
    Handler.requests = 0
    return Handler


class FakeJevSlot:
    """Slot JEV fake: POST /v1/decisions com respostas programadas."""

    def __init__(self, queue, delay=0.0):
        self.httpd = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), _make_handler(queue, delay))
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1/decisions"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def requests(self):
        return self.httpd.RequestHandlerClass.requests

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture()
def slot():
    s = FakeJevSlot([{"status": 200, "body": VALID}])
    yield s
    s.close()


# ---------------------------------------------------------------------------
# decide() — happy path + normalização
# ---------------------------------------------------------------------------

def test_decide_happy_path_normalizado(slot):
    out = decide(slot.url, "Slot :9095 DOWN persistente apos 2 restarts.", QUESTIONS)
    assert set(out) == {"results", "latency_ms", "backend", "model"}
    assert out["results"]["urgente"]["value"] is False
    assert out["backend"] == "edgejev-neural"
    assert out["model"] == "edgejev-laya-int8"


def test_latency_numerica_server_reportada(slot):
    out = decide(slot.url, "texto", QUESTIONS)
    assert isinstance(out["latency_ms"], float)
    assert out["latency_ms"] == pytest.approx(47.0)


def test_latency_numerica_fallback_wall_clock():
    """Server sem latency_ms -> cliente normaliza com wall-clock (numérico)."""
    s = FakeJevSlot([{"status": 200, "body": {
        "results": {"urgente": {"value": True, "probability": 0.9}},
        "backend": "x", "model": "y"}}])
    try:
        out = decide(s.url, "texto", QUESTIONS)
        assert isinstance(out["latency_ms"], float)
        assert out["latency_ms"] >= 0.0
    finally:
        s.close()


# ---------------------------------------------------------------------------
# fail-closed — url morta, timeout, HTTP de erro
# ---------------------------------------------------------------------------

def test_decide_url_morta_levanta_jev_offline():
    with pytest.raises(JevOfflineError):
        decide(URL_MORTA, "texto", QUESTIONS, timeout=2)


def test_decide_timeout_levanta_jev_offline():
    s = FakeJevSlot([{"status": 200, "body": VALID}], delay=1.0)
    try:
        t0 = time.perf_counter()
        with pytest.raises(JevOfflineError):
            decide(s.url, "texto", QUESTIONS, timeout=0.3)
        decorrido = time.perf_counter() - t0
        assert 0.3 <= decorrido < 5.0  # estourou timeout, sem pendurar
    finally:
        s.close()


def test_decide_http_500_levanta_jev_offline():
    s = FakeJevSlot([{"status": 500, "body": {"detail": "boom"}}])
    try:
        with pytest.raises(JevOfflineError):
            decide(s.url, "texto", QUESTIONS, timeout=2)
    finally:
        s.close()


# ---------------------------------------------------------------------------
# retry de transporte — bornado, máx 1 (nunca loop realimentado)
# ---------------------------------------------------------------------------

def test_retry_transporte_recupera_uma_falha():
    """1ª resposta 502, 2ª válida -> decide recupera com EXATAMENTE 2 POSTs."""
    s = FakeJevSlot([{"status": 502, "body": {"detail": "upstream"}},
                     {"status": 200, "body": VALID}])
    try:
        out = decide(s.url, "texto", QUESTIONS, timeout=2)
        assert out["results"]["urgente"]["value"] is False
        assert s.requests == 2  # 1 tentativa + 1 retry
    finally:
        s.close()


def test_retry_transporte_nunca_passa_de_1():
    """502 persistente -> JevOfflineError com EXATAMENTE 2 POSTs (máx 1 retry)."""
    s = FakeJevSlot([{"status": 502, "body": {"detail": "upstream"}}])
    try:
        with pytest.raises(JevOfflineError):
            decide(s.url, "texto", QUESTIONS, timeout=2)
        assert s.requests == 2
    finally:
        s.close()


# ---------------------------------------------------------------------------
# validate_questions() — payload inválido sem type
# ---------------------------------------------------------------------------

def test_validate_questions_validas():
    assert validate_questions(QUESTIONS)
    assert validate_questions({"rota": {"type": "choice",
                                        "criteria": {"a": None, "b": None}}})
    assert validate_questions({"nivel": {"type": "score",
                                          "criteria": ["baixo", "alto"]}})


def test_validate_questions_sem_type():
    """Obrigatório pelo contrato: question sem 'type' -> False."""
    assert not validate_questions({"q": {"instructions": "sem type"}})
    assert not validate_questions({"q": {"type": "", "instructions": "vazio"}})
    assert not validate_questions({"q": {"type": 42}})


def test_validate_questions_estrutura_invalida():
    assert not validate_questions({})            # vazio
    assert not validate_questions([])            # não-dict
    assert not validate_questions({"q": "noul"})  # question não-dict
    assert not validate_questions({"c": {"type": "choice"}})  # sem criteria
    assert not validate_questions({"s": {"type": "score", "criteria": []}})


def test_decide_questions_invalidas_falha_antes_da_rede(slot):
    """Questions inválidas -> ValueError ANTES de gastar rede (contrato SDK)."""
    with pytest.raises(ValueError):
        decide(slot.url, "texto", {"q": {"instructions": "sem type"}})
    assert slot.requests == 0  # nenhum POST foi feito


# ---------------------------------------------------------------------------
# JevInvalidResponse — 200 sem results / payload não-JSON
# ---------------------------------------------------------------------------

def test_decide_resposta_sem_results():
    s = FakeJevSlot([{"status": 200, "body": {"latency_ms": 1.0, "backend": "x"}}])
    try:
        with pytest.raises(JevInvalidResponse):
            decide(s.url, "texto", QUESTIONS, timeout=2)
    finally:
        s.close()


def test_decide_resposta_results_nulo():
    s = FakeJevSlot([{"status": 200, "body": {"results": None, "backend": "x"}}])
    try:
        with pytest.raises(JevInvalidResponse):
            decide(s.url, "texto", QUESTIONS, timeout=2)
    finally:
        s.close()


def test_decide_resposta_nao_json():
    s = FakeJevSlot([{"status": 200, "body": "isso não é JSON"}])
    try:
        with pytest.raises(JevInvalidResponse):
            decide(s.url, "texto", QUESTIONS, timeout=2)
    finally:
        s.close()


# ---------------------------------------------------------------------------
# __main__ --selftest — url morta -> erro tipado, SEM traceback
# ---------------------------------------------------------------------------

def test_main_selftest_sem_traceback():
    r = subprocess.run([sys.executable, str(JEV_CLIENT_PY), "--selftest"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, f"stdout={r.stdout}\nstderr={r.stderr}"
    assert "SELFTEST OK" in r.stdout
    assert "Traceback" not in r.stderr
    assert "Traceback" not in r.stdout
