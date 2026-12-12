#!/usr/bin/env python3
"""clm_server.py — shim CLM-v0.1-8B (Contrastive-LM) no contrato /v1/decisions.

Task W10-CLM-CRIVO-FITRAGEM (R14 2026-09-25) — CANDIDATO a motor System-One.
FITRAGEM: nada aqui canoniza/promove nada; é um candidato sob crivo.

Arquitetura (in-process, sem clm-serve separado):
  encoder  = Qwen3-8B GGUF via llama-server :8790 (--embeddings --pooling last, dim 4096)
  heads    = CLM_v0.1-8B.pt (Contrastive-LM/CLM-v0.1-8B) via clm.Engine (CPU)
  shim     = este arquivo, porta 9197

Contrato (mesmo shape do :9198 produção):
  POST /v1/decisions {"state": str,
                      "questions": {q: {"type": "choice|noul|score",
                                        "instructions": str, "criteria": ...}}}
  -> {"results": {q: {"choice","probabilities","confidence"}
                | {"value","probability","confidence"}
                | {"score","probabilities","confidence"}},
      "latency_ms": float, "backend": "clm-8b", "model": "CLM-v0.1-8B+qwen3-8b"}

Mapeamento CLM -> contrato (spec W10):
  choice: {"choice", "probabilities"} direto do CLM; confidence = max(p)
  noul:   p = P(sim) = answer.noul; value = p >= 0.5;
          probability = p se value senão 1-p; confidence = probability
  score:  score = nível esperado sum(i*p_i) (NÃO normalizado — desvio vs :9198
          documentado); probabilities por nível ordenado ("0".."n-1")

Fail-closed: qualquer falha de encoder/heads -> HTTP 503 {"error": ...}.
NUNCA inventa resultado. --stub liga backend determinístico (sem rede) e a
resposta carrega "stub": true. --selftest roda 100% offline com stub injetado.

Env (backend real):
  CLM_EMB_URL   (default http://127.0.0.1:8790/v1/embeddings)
  CLM_EMB_MODEL (default qwen3-8b)
  CLM_CKPT      (path do CLM_v0.1-8B.pt)
  CLM_DEVICE    (default cpu)

Uso:
  /tmp/opencode/clm-venv/bin/python clm_server.py --selftest
  /tmp/opencode/clm-venv/bin/python clm_server.py --serve [--port 9197]
  /tmp/opencode/clm-venv/bin/python clm_server.py --serve --stub   # stub explícito
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT_DEFAULT = 9197
BACKEND_NAME = "clm-8b"
MODEL_NAME = "CLM-v0.1-8B+qwen3-8b"
QUESTION_TYPES = ("choice", "noul", "score")


# ── mapeamento CLM answer -> contrato /v1/decisions (função pura) ─────────────
def map_answer(a: dict) -> dict:
    """Answer do clm (schema.py) -> result do contrato. Levanta em shape inesperado."""
    t = a.get("type")
    if t == "choice":
        probs = {str(k): float(v) for k, v in a["probabilities"].items()}
        if not probs:
            raise ValueError("choice sem probabilities")
        return {"choice": str(a["choice"]),
                "probabilities": probs,
                "confidence": max(probs.values())}
    if t == "noul":
        p = float(a["noul"])
        if not 0.0 <= p <= 1.0:
            raise ValueError(f"noul fora de [0,1]: {p}")
        value = p >= 0.5
        prob = p if value else 1.0 - p
        return {"value": value, "probability": prob, "confidence": prob}
    if t == "score":
        probs = {str(k): float(v) for k, v in a["probabilities"].items()}
        if not probs:
            raise ValueError("score sem probabilities")
        return {"score": float(a["score"]),
                "probabilities": probs,          # chaves "0".."n-1", ordem dos níveis
                "confidence": float(a["confidence"])}
    raise ValueError(f"tipo de answer desconhecido: {t!r}")


# ── validação de entrada (contrato) ───────────────────────────────────────────
def validate_request(body: dict):
    """Levanta ValueError descritivo em payload fora do contrato."""
    if not isinstance(body, dict):
        raise ValueError("body deve ser um objeto JSON")
    state = body.get("state")
    if not isinstance(state, str) or not state.strip():
        raise ValueError("state (str não-vazio) obrigatório")
    questions = body.get("questions")
    if not isinstance(questions, dict) or not questions:
        raise ValueError("questions (dict não-vazio) obrigatório")
    for qid, q in questions.items():
        if not isinstance(q, dict) or q.get("type") not in QUESTION_TYPES:
            raise ValueError(f"question {qid!r}: type deve ser choice|noul|score")
        if q["type"] in ("choice", "score") and not q.get("criteria"):
            raise ValueError(f"question {qid!r}: {q['type']} exige criteria")


# ── backends ──────────────────────────────────────────────────────────────────
class CLMBackend:
    """Engine contrastive-lm in-process (encoder HTTP + heads torch CPU)."""

    def __init__(self):
        import clm  # lazy: só no modo real (venv com contrastive-lm + torch)
        emb_url = os.environ.get("CLM_EMB_URL", "http://127.0.0.1:8790/v1/embeddings")
        ckpt = os.environ.get("CLM_CKPT")
        if ckpt and os.path.exists(ckpt):
            os.environ["CLM_CKPT"] = ckpt
        self.engine = clm.Engine(emb_url=emb_url,
                                 emb_model=os.environ.get("CLM_EMB_MODEL", "qwen3-8b"))
        if "clm-latest" not in self.engine.heads:
            raise RuntimeError("checkpoint CLM não carregado (CLM_CKPT?)")

    def decide(self, state: str, questions: dict) -> dict:
        out = self.engine.answer(state, questions)
        return {qid: map_answer(a) for qid, a in out["answers"].items()}


class StubBackend:
    """Determinístico, zero rede: sha256(state|qid) fixa a resposta. P/ --stub."""

    def decide(self, state: str, questions: dict) -> dict:
        results = {}
        for qid, q in questions.items():
            h = hashlib.sha256(f"{state}\x00{qid}".encode()).hexdigest()
            n = int(h[:8], 16)
            t = q["type"]
            if t == "choice":
                keys = list(q["criteria"])
                pick = keys[n % len(keys)]
                probs = {k: (0.75 if k == pick else 0.25 / (len(keys) - 1))
                         for k in keys}
                results[qid] = {"choice": pick, "probabilities": probs,
                                "confidence": max(probs.values())}
            elif t == "noul":
                value = bool(n % 2)
                prob = 0.75
                results[qid] = {"value": value, "probability": prob, "confidence": prob}
            else:  # score
                levels = q["criteria"]
                pick = n % len(levels)
                probs = {str(i): (0.75 if i == pick else 0.25 / (len(levels) - 1))
                         for i in range(len(levels))}
                score = sum(int(i) * p for i, p in probs.items())
                results[qid] = {"score": score, "probabilities": probs,
                                "confidence": max(probs.values())}
        return results


class ExplodingBackend:
    """Levanta sempre — para o teste fail-closed do selftest."""

    def decide(self, state: str, questions: dict) -> dict:
        raise RuntimeError("boom induzido (teste fail-closed)")


def safe_decide(backend, state: str, questions: dict):
    """-> (results, None) | (None, erro). Fail-closed: nunca inventa resultado."""
    try:
        return backend.decide(state, questions), None
    except Exception as e:  # noqa: BLE001 — erro bruto propagado no payload
        return None, f"{type(e).__name__}: {e}"


# ── servidor HTTP (stdlib) ────────────────────────────────────────────────────
def make_handler(backend, stub: bool):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # log enxuto em stderr
            sys.stderr.write("clm-server %s %s\n" % (self.address_string(), fmt % args))

        def _json(self, code: int, payload: dict):
            body = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                self._json(200, {"ok": True, "backend": BACKEND_NAME,
                                 "model": MODEL_NAME, "stub": stub})
            else:
                self._json(404, {"error": f"path {self.path!r} desconhecido"})

        def do_POST(self):
            if self.path != "/v1/decisions":
                self._json(404, {"error": f"path {self.path!r} desconhecido"})
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"{}")
                validate_request(body)
            except (ValueError, json.JSONDecodeError) as e:
                self._json(400, {"error": f"payload inválido: {e}"})
                return
            t0 = time.perf_counter()
            results, err = safe_decide(backend, body["state"], body["questions"])
            if err is not None:
                self._json(503, {"error": err, "backend": BACKEND_NAME})
                return
            out = {"results": results,
                   "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                   "backend": BACKEND_NAME, "model": MODEL_NAME}
            if stub:
                out["stub"] = True
            self._json(200, out)

    return Handler


def serve(backend, port: int, stub: bool):
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(backend, stub))
    print(f"clm-server ouvindo em http://127.0.0.1:{port} "
          f"(backend={BACKEND_NAME}, stub={stub})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        httpd.server_close()


# ── selftest (100% offline, stub injetado, zero rede) ──────────────────────────
def selftest() -> int:
    ok = True

    def check(nome, cond, detalhe=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + nome, detalhe, flush=True)
        ok = ok and cond

    # 1) map_answer: shape das 3 primitivas + soma de probs + regras de confiança
    a_choice = {"type": "choice", "choice": "b", "confidence": 0.9,
                "probabilities": {"a": 0.1, "b": 0.9}}
    r = map_answer(a_choice)
    check("map.choice-shape", set(r) == {"choice", "probabilities", "confidence"}, str(r))
    check("map.choice-conf-max", r["confidence"] == 0.9 and r["choice"] == "b")
    check("map.choice-soma", abs(sum(r["probabilities"].values()) - 1.0) < 1e-9)

    a_noul_t = {"type": "noul", "noul": 0.8}
    r = map_answer(a_noul_t)
    check("map.noul-true-shape", set(r) == {"value", "probability", "confidence"}
          and r["value"] is True and abs(r["probability"] - 0.8) < 1e-9
          and r["confidence"] == r["probability"], str(r))
    a_noul_f = {"type": "noul", "noul": 0.3}
    r = map_answer(a_noul_f)
    check("map.noul-false", r["value"] is False and abs(r["probability"] - 0.7) < 1e-9
          and r["confidence"] == r["probability"], str(r))

    a_score = {"type": "score", "score": 1.3, "confidence": 0.5,
               "probabilities": {"0": 0.2, "1": 0.3, "2": 0.5}}
    r = map_answer(a_score)
    check("map.score-shape", set(r) == {"score", "probabilities", "confidence"}
          and list(r["probabilities"]) == ["0", "1", "2"], str(r))
    check("map.score-soma", abs(sum(r["probabilities"].values()) - 1.0) < 1e-9)
    check("map.score-valor", abs(r["score"] - 1.3) < 1e-9)

    # 2) StubBackend: determinismo + shape + soma de probs nas 3 primitivas
    stub = StubBackend()
    qs = {"rota": {"type": "choice", "instructions": "rota?",
                   "criteria": {"tool": "t", "kb": "k", "llm": "l"}},
          "ok": {"type": "noul", "instructions": "ok?"},
          "niv": {"type": "score", "instructions": "nível?",
                  "criteria": ["baixa", "media", "alta"]}}
    r1 = stub.decide("estado de teste", qs)
    r2 = stub.decide("estado de teste", qs)
    check("stub-deterministico", r1 == r2)
    check("stub.choice-shape", set(r1["rota"]) == {"choice", "probabilities", "confidence"}
          and abs(sum(r1["rota"]["probabilities"].values()) - 1.0) < 1e-9)
    check("stub.noul-shape", set(r1["ok"]) == {"value", "probability", "confidence"}
          and 0.0 <= r1["ok"]["probability"] <= 1.0)
    check("stub.score-shape", set(r1["niv"]) == {"score", "probabilities", "confidence"}
          and abs(sum(r1["niv"]["probabilities"].values()) - 1.0) < 1e-9
          and 0.0 <= r1["niv"]["score"] <= 2.0)

    # 3) fail-closed: backend que explode -> erro propagado, NUNCA resultado
    results, err = safe_decide(ExplodingBackend(), "s", {"q": qs["ok"]})
    check("fail-closed-erro", results is None and err is not None
          and "boom induzido" in err, str(err))

    # 4) validação de entrada (contrato)
    for nome, body in [("sem-state", {"questions": qs}),
                       ("state-vazio", {"state": "", "questions": qs}),
                       ("sem-questions", {"state": "s"}),
                       ("tipo-invalido", {"state": "s", "questions":
                                          {"q": {"type": "x"}}}),
                       ("choice-sem-criteria", {"state": "s", "questions":
                                                {"q": {"type": "choice"}}})]:
        try:
            validate_request(body)
            check(f"valida-{nome}", False, "aceitou payload inválido")
        except ValueError:
            check(f"valida-{nome}", True)
    validate_request({"state": "s", "questions": qs})
    check("valida-payload-ok", True)

    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Shim CLM-v0.1-8B -> /v1/decisions (:9197)")
    ap.add_argument("--port", type=int, default=PORT_DEFAULT)
    ap.add_argument("--serve", action="store_true", help="sobe o servidor HTTP")
    ap.add_argument("--stub", action="store_true",
                    help="backend determinístico SEM rede (respostas marcadas stub:true)")
    ap.add_argument("--selftest", action="store_true", help="testes offline, sem rede")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.serve:
        ap.print_help()
        return 2
    backend = StubBackend() if args.stub else CLMBackend()
    serve(backend, args.port, stub=args.stub)
    return 0


if __name__ == "__main__":
    sys.exit(main())
