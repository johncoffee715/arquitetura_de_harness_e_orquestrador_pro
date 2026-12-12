#!/usr/bin/env python3
"""
Testes TDD para a skill jev-adapter (W8-JEV-ADAPTER-FITRAGEM, R14/R81/R82/R103).

Cobre: shape do contrato por primitiva (choice/score/noul), normalização de
probabilidades (soma≈1, não-negativas, renormalização mascarada modo-jev),
noul P(sim) em [0,1], offline→503 sem traceback, retry máximo (1+max_retries,
semântica do adapter oficial: budget+1 tentativas) com exceção+fallback,
score ordinal com legend correto, latência presente, prob_source honesto
(logits quando o slot devolve logprobs; verbal quando não devolve — nunca
finge calibração), métricas de confiança absorvidas do adapter oficial,
config por arquivo (adapter.json) com env override, CLI --selftest offline.

Zero rede externa: o slot é stubbed por servidor fake http.server em thread
(localhost) OU transporte injetado; offline usa 127.0.0.1:1 (refused
imediato). O pytest NUNCA depende do slot real (:9086/:9088) estar online.

RED-first: escrito ANTES da implementação (evidência no relatório da task).
"""

import http.server
import importlib.util
import json
import math
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

SKILL_DIR = Path("{{HOME}}/.config/opencode/skills/jev-adapter")
MOTOR = SKILL_DIR / "tooling" / "adapter_server.py"
CFG_PATH = SKILL_DIR / "tooling" / "adapter.json"

_spec = importlib.util.spec_from_file_location("jev_adapter_motor", MOTOR)
adapter = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(adapter)

# ---------------------------------------------------------------- primitivas
CHOICE_Q = {"rota": {"type": "choice", "instructions": "Qual rota?",
                     "criteria": {"faq": "pergunta frequente", "simple": "resposta direta",
                                  "kb": "busca na base", "tool": "executar ferramenta",
                                  "llm": "raciocinio profundo"}}}
NOUL_Q = {"urgente": {"type": "noul", "instructions": "Requer resposta imediata?"}}
SCORE_Q = {"dificuldade": {"type": "score", "instructions": "Nivel de dificuldade?",
                           "criteria": ["facil", "medio", "dificil"]}}


# ---------------------------------------------------------------- helpers
def slot_ok(content, top0=None, model="stub-llm"):
    """Resposta estilo llama.cpp (build 2026): content + completion_probabilities
    com top_logprobs RAW (não mascarados pelo grammar). top0 = [(token, prob)]
    na posição 0 (ponto de divergência); o restante do content vira posições
    char-level triviais."""
    probs = []
    if top0:
        actual = top0[0][0]
        tops = [{"id": i, "token": t, "logprob": math.log(p)}
                for i, (t, p) in enumerate(top0) if p > 0]
        probs.append({"id": 0, "token": actual,
                      "logprob": math.log(top0[0][1]), "top_logprobs": tops})
        rest = content[len(actual):]
    else:
        rest = content
    for ch in rest:
        probs.append({"id": 0, "token": ch, "logprob": 0.0,
                      "top_logprobs": [{"id": 0, "token": ch, "logprob": 0.0}]})
    return {"content": content, "model": model, "stop": True, "stop_type": "eos",
            "completion_probabilities": probs}


class StubSlot:
    """Slot llama.cpp fake em localhost: enfileira políticas de resposta."""

    def __init__(self, responder):
        self.calls = []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                req = json.loads(self.rfile.read(n) or b"{}")
                outer.calls.append(req)
                status, body = responder(req, len(outer.calls))
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *a):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return "http://127.0.0.1:%d/completion" % self.httpd.server_address[1]

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)


def start_adapter(cfg_overrides=None):
    cfg = adapter.load_config(dict(cfg_overrides or {}))
    srv = adapter.make_server(cfg)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


def post_json(base, path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                 method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


# ---------------------------------------------------------------- contrato
def test_contrato_choice_shape_full_stack():
    stub = StubSlot(lambda req, n: (200, slot_ok(
        " faq", top0=[(" faq", 0.55), (" tool", 0.25), (" kb", 0.10),
                      (" llm", 0.03), (" simple", 0.02), (" zzz", 0.05)])))
    try:
        srv, base = start_adapter({"slot_url": stub.url})
        try:
            status, out = post_json(base, "/v1/decisions",
                                    {"state": "Rode o teste do sync", "questions": CHOICE_Q})
            assert status == 200
            assert set(out) == {"results", "latency_ms", "model", "backend", "prob_source"}
            assert out["backend"] == "adapter-llm"
            assert out["model"] == "stub-llm"
            assert out["prob_source"] == "logits"
            assert isinstance(out["latency_ms"], float) and out["latency_ms"] >= 0.0
            res = out["results"]["rota"]
            assert set(res) == {"choice", "probabilities", "confidence"}
            assert res["choice"] == "faq"
            assert set(res["probabilities"]) == set(CHOICE_Q["rota"]["criteria"])
            # renormalização mascarada: massa ilegal ("zzz") excluída; soma 1
            assert sum(res["probabilities"].values()) == pytest.approx(1.0, abs=1e-6)
            assert res["probabilities"]["faq"] == pytest.approx(0.55 / 0.95, abs=1e-6)
            assert all(v >= 0.0 for v in res["probabilities"].values())
            assert res["confidence"] == pytest.approx(
                adapter.choice_confidence(list(res["probabilities"].values())), abs=1e-6)
        finally:
            srv.shutdown()
            srv.server_close()
    finally:
        stub.stop()


def test_noul_p_sim_no_intervalo():
    def responder(req, n):
        if n == 1:
            return (200, slot_ok(" true", top0=[(" true", 0.8), (" false", 0.15), (" z", 0.05)]))
        return (200, slot_ok(" false", top0=[(" false", 0.7), (" true", 0.2), (" z", 0.1)]))

    stub = StubSlot(responder)
    try:
        srv, base = start_adapter({"slot_url": stub.url})
        try:
            status, out = post_json(base, "/v1/decisions", {"state": "x", "questions": NOUL_Q})
            assert status == 200
            res = out["results"]["urgente"]
            assert set(res) == {"value", "probability", "confidence"}
            assert res["value"] is True
            p = res["probability"]
            assert 0.0 <= p <= 1.0
            assert p == pytest.approx(0.8 / 0.95, abs=1e-6)
            assert res["confidence"] == pytest.approx(2 * p - 1, abs=1e-6)

            status, out = post_json(base, "/v1/decisions", {"state": "y", "questions": NOUL_Q})
            res = out["results"]["urgente"]
            assert res["value"] is False
            # P(sim)=0.2/0.9; value=False => probability = 1-P(sim)
            assert res["probability"] == pytest.approx(1 - 0.2 / 0.9, abs=1e-6)
            assert 0.0 <= res["probability"] <= 1.0
        finally:
            srv.shutdown()
            srv.server_close()
    finally:
        stub.stop()


def test_score_legend_ordinal_correto():
    stub = StubSlot(lambda req, n: (200, slot_ok(
        " 1", top0=[(" 0", 0.2), (" 1", 0.5), (" 2", 0.3)])))
    try:
        srv, base = start_adapter({"slot_url": stub.url})
        try:
            status, out = post_json(base, "/v1/decisions", {"state": "x", "questions": SCORE_Q})
            assert status == 200
            res = out["results"]["dificuldade"]
            assert set(res) == {"score", "probabilities", "confidence"}
            # legend: probabilidades chaveadas pelos nomes dos critérios
            assert set(res["probabilities"]) == {"facil", "medio", "dificil"}
            assert res["probabilities"]["medio"] == pytest.approx(0.5, abs=1e-6)
            assert sum(res["probabilities"].values()) == pytest.approx(1.0, abs=1e-6)
            # score = valor esperado do índice normalizado em [0,1]
            assert res["score"] == pytest.approx((0 * 0.2 + 1 * 0.5 + 2 * 0.3) / 2, abs=1e-6)
            assert res["confidence"] == pytest.approx(
                adapter.score_confidence([0.2, 0.5, 0.3]), abs=1e-6)
        finally:
            srv.shutdown()
            srv.server_close()
    finally:
        stub.stop()


def test_tres_primitivas_numa_chamada_transporte_injetado():
    queue = [slot_ok(" faq", top0=[(" faq", 0.6), (" tool", 0.3), (" kb", 0.1)]),
             slot_ok(" true", top0=[(" true", 0.9), (" false", 0.1)]),
             slot_ok(" 1", top0=[(" 0", 0.2), (" 1", 0.5), (" 2", 0.3)])]

    def transport(url, payload, timeout):
        return queue.pop(0)

    out = adapter.adapter_decide("estado x", {**CHOICE_Q, **NOUL_Q, **SCORE_Q},
                                 transport=transport)
    assert set(out["results"]) == {"rota", "urgente", "dificuldade"}
    assert out["prob_source"] == "logits"
    assert out["backend"] == "adapter-llm"
    assert out["model"] == "stub-llm"
    assert isinstance(out["latency_ms"], float) and out["latency_ms"] >= 0.0
    for probs in (out["results"]["rota"]["probabilities"], out["results"]["dificuldade"]["probabilities"]):
        assert sum(probs.values()) == pytest.approx(1.0, abs=1e-6)
        assert all(v >= 0.0 for v in probs.values())


# ---------------------------------------------------------------- offline/retry
def test_offline_503_sem_traceback(caplog):
    srv, base = start_adapter({"slot_url": "http://127.0.0.1:1/completion"})
    try:
        status, out = post_json(base, "/v1/decisions", {"state": "x", "questions": NOUL_Q})
        assert status == 503
        assert out["backend"] == "offline"
        assert out.get("error")
        # E log: a queda é registrada, não engolida
        assert any("offline" in r.getMessage().lower() or "slot" in r.getMessage().lower()
                   for r in caplog.records)
    finally:
        srv.shutdown()
        srv.server_close()


def test_retry_maximo_e_fallback():
    # slot sempre 500 => 1 tentativa + max_retries (=3) chamadas, depois exceção
    stub = StubSlot(lambda req, n: (500, {"error": "unavailable"}))
    try:
        cfg = {"slot_url": stub.url, "max_retries": 3, "timeout_s": 5}
        with pytest.raises(adapter.AdapterSlotError):
            adapter.adapter_decide("x", NOUL_Q, cfg=cfg)
        assert len(stub.calls) == 1 + 3
    finally:
        stub.stop()
    # fallback: transporte injetado que devolve lixo => SlotGarbageError idem
    n = {"c": 0}

    def garbage_transport(url, payload, timeout):
        n["c"] += 1
        return {"content": "maria chute denso sem logprobs"}

    with pytest.raises(adapter.SlotGarbageError):
        adapter.adapter_decide("x", CHOICE_Q, cfg={"max_retries": 3},
                               transport=garbage_transport)
    assert n["c"] == 1 + 3


# ---------------------------------------------------------------- prob_source
def test_prob_source_verbal_quando_slot_sem_logprobs():
    seen = []

    def responder(req, n):
        seen.append(req)
        if "grammar" in req:  # discreta veio sem completion_probabilities
            return (200, {"content": " faq", "model": "stub-llm", "stop": True})
        # fallback verbal: json_schema pede distribuição
        dist = {"faq": 0.7, "simple": 0.1, "kb": 0.1, "tool": 0.05, "llm": 0.05}
        return (200, {"content": json.dumps(dist), "model": "stub-llm", "stop": True})

    stub = StubSlot(responder)
    try:
        out = adapter.adapter_decide("x", CHOICE_Q, slot_url=stub.url, cfg={})
        assert out["prob_source"] == "verbal"
        res = out["results"]["rota"]
        assert res["choice"] == "faq"
        assert sum(res["probabilities"].values()) == pytest.approx(1.0, abs=1e-6)
        assert res["probabilities"]["faq"] == pytest.approx(0.7, abs=1e-6)
        # honestidade: a 1ª chamada PEDIU logprobs; a 2ª foi o verbal com schema
        assert seen[0].get("n_probs", 0) > 0
        assert "json_schema" in seen[1]
        assert len(seen) == 2
    finally:
        stub.stop()


def test_score_e_noul_verbais():
    def responder(req, n):
        if "grammar" in req:
            if "true" in req["grammar"]:  # noul
                return (200, {"content": " true", "model": "stub-llm"})
            return (200, {"content": " 1", "model": "stub-llm"})  # score, sem probs
        if "p_yes" in json.dumps(req.get("json_schema", {})):
            return (200, {"content": json.dumps({"p_yes": 0.8}), "model": "stub-llm"})
        return (200, {"content": json.dumps({"0": 0.1, "1": 0.6, "2": 0.3}),
                     "model": "stub-llm"})

    stub = StubSlot(responder)
    try:
        out = adapter.adapter_decide("x", SCORE_Q, slot_url=stub.url, cfg={})
        res = out["results"]["dificuldade"]
        assert out["prob_source"] == "verbal"
        assert set(res["probabilities"]) == {"facil", "medio", "dificil"}
        # E[índice]/(n-1) = (0*0.1 + 1*0.6 + 2*0.3)/2
        assert res["score"] == pytest.approx(0.6, abs=1e-6)

        out = adapter.adapter_decide("x", NOUL_Q, slot_url=stub.url, cfg={})
        res = out["results"]["urgente"]
        assert out["prob_source"] == "verbal"
        assert res["value"] is True and res["probability"] == pytest.approx(0.8, abs=1e-6)
    finally:
        stub.stop()


def test_walk_divergencia_modo_jev():
    # caso A: tokens distintos na posição 0 => renormalização mascarada
    positions = [{"token": " a", "logprob": math.log(0.6),
                  "top_logprobs": [{"token": " a", "logprob": math.log(0.6)},
                                   {"token": " b", "logprob": math.log(0.3)},
                                   {"token": " z", "logprob": math.log(0.1)}]}]
    p = adapter._branch_probabilities([" a", " b"], positions)
    assert p[" a"] == pytest.approx(0.6 / 0.9) and p[" b"] == pytest.approx(0.3 / 0.9)

    # caso B: prefixo compartilhado E token atual == compartilhado => recursão pos 1
    positions = [
        {"token": " n", "logprob": math.log(0.6),
         "top_logprobs": [{"token": " n", "logprob": math.log(0.6)},
                          {"token": " m", "logprob": math.log(0.3)},
                          {"token": " z", "logprob": math.log(0.1)}]},
        {"token": "otificar", "logprob": math.log(0.75),
         "top_logprobs": [{"token": "otificar", "logprob": math.log(0.75)},
                          {"token": "o", "logprob": math.log(0.15)},
                          {"token": "q", "logprob": math.log(0.1)}]}]
    p = adapter._branch_probabilities([" notificar", " no"], positions)
    # grupo " n" (0.6) divide na pos 1: notificar (0.75+0.075)/0.9, no 0.075/0.9
    assert p[" notificar"] == pytest.approx(0.55 / 0.6)
    assert p[" no"] == pytest.approx(0.05 / 0.6)

    # caso C: prefixo compartilhado mas token atual != compartilhado => split igual
    positions = [{"token": " ab", "logprob": math.log(0.5),
                  "top_logprobs": [{"token": " ab", "logprob": math.log(0.5)},
                                   {"token": " a", "logprob": math.log(0.3)},
                                   {"token": " q", "logprob": math.log(0.2)}]}]
    p = adapter._branch_probabilities([" ab", " ac"], positions)
    assert p[" ab"] == pytest.approx(0.65 / 0.8)
    assert p[" ac"] == pytest.approx(0.15 / 0.8)


# ---------------------------------------------------------------- absorções
def test_confidence_metrics_absorvidos():
    # valores oficiais: system-one-adapter-python/tests/utils/test_confidence_metrics.py:16-24
    assert adapter.choice_confidence([0.82, 0.18]) == pytest.approx(0.64)
    assert adapter.choice_confidence([0.5, 0.5]) == pytest.approx(0.0)
    assert adapter.choice_confidence([0.2, 0.2]) == pytest.approx(0.0)
    assert adapter.score_confidence([0.2] * 5) == pytest.approx(0.0)
    assert adapter.score_confidence([0.04] * 5) == pytest.approx(0.0)
    assert adapter.score_confidence([1.0]) == pytest.approx(1.0)
    assert adapter.choice_confidence([1.0]) == pytest.approx(1.0)


def test_rescale_absorvido_do_adapter_oficial():
    # distribuição inválida => rescale soma 1 (probability_normalization.py:57-73)
    r = adapter.rescale_probabilities({"faq": 2.0, "simple": 2.0})
    assert sum(r.values()) == pytest.approx(1.0) and r["faq"] == pytest.approx(0.5)
    # total zero => uniforme (doutrina oficial)
    assert adapter.rescale_probabilities({"a": 0.0, "b": 0.0}) == {"a": 0.5, "b": 0.5}


def test_grammar_gbnf_e_max_tokens():
    g = adapter.build_grammar("choice", ["faq", "tool"])
    assert "root ::=" in g and '" faq"' in g and '"faq"' in g and '" tool"' in g
    gn = adapter.build_grammar("noul", None)
    assert '" true"' in gn and '" false"' in gn
    gs = adapter.build_grammar("score", ["facil", "medio", "dificil"])
    assert '" 0"' in gs and '" 2"' in gs
    # max_tokens calculado do schema: piso e crescimento com o label
    assert adapter.calc_max_tokens(["a"]) >= 4
    assert adapter.calc_max_tokens(["pesquisardemais"]) > adapter.calc_max_tokens(["a"])


# ---------------------------------------------------------------- config/CLI
def test_config_por_arquivo():
    assert CFG_PATH.exists()
    raw = json.loads(CFG_PATH.read_text(encoding="utf-8"))
    assert raw["slot_url"] == "http://127.0.0.1:9086/completion"
    assert raw["port"] == 9187
    assert raw["temperature"] == 0.0
    assert raw["timeout_s"] == 20
    assert raw["max_retries"] == 3
    assert raw["logprobs_requested"] is True
    # env override (estilo casa: server.py produção usa env)
    cfg = adapter.load_config(env={"JEV_ADAPTER_PORT": "9123",
                                   "JEV_ADAPTER_SLOT_URL": "http://x/completion"})
    assert cfg["port"] == 9123 and cfg["slot_url"] == "http://x/completion"
    # cfg explícito vence o default; chaves ausentes vêm do arquivo
    cfg2 = adapter.load_config({"max_retries": 0})
    assert cfg2["max_retries"] == 0 and cfg2["port"] == 9187


def test_health_e_root():
    stub = StubSlot(lambda req, n: (200, slot_ok(" true", top0=[(" true", 0.9)])))
    try:
        srv, base = start_adapter({"slot_url": stub.url})
        try:
            with urllib.request.urlopen(base + "/health", timeout=5) as r:
                h = json.loads(r.read())
            assert h["status"] == "ok" and h["backend"] == "adapter-llm"
            with urllib.request.urlopen(base + "/", timeout=5) as r:
                root = json.loads(r.read())
            assert root["name"] == "jev-adapter" and "primitives" in root
        finally:
            srv.shutdown()
            srv.server_close()
    finally:
        stub.stop()


def test_questions_invalidas_400():
    srv, base = start_adapter({})
    try:
        status, out = post_json(base, "/v1/decisions",
                                 {"state": "x", "questions": {"q": {"type": "banana"}}})
        assert status == 400
        status, _ = post_json(base, "/v1/decisions",
                              {"state": "x", "questions": {"q": {"type": "choice"}}})
        assert status == 400
        status, _ = post_json(base, "/v1/decisions", {"state": "x", "questions": {}})
        assert status == 400
        status, _ = post_json(base, "/v1/decisions", {"questions": NOUL_Q})
        assert status == 400
    finally:
        srv.shutdown()
        srv.server_close()


def test_selftest_nunca_toca_rede():
    # selftest roda com slot morto e ainda assim PASS + exit 0 => zero rede real
    env = dict(os.environ, JEV_ADAPTER_SLOT_URL="http://127.0.0.1:1/completion")
    r = subprocess.run([sys.executable, str(MOTOR), "--selftest"],
                       capture_output=True, text=True, timeout=120, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "SELFTEST OK" in r.stdout
