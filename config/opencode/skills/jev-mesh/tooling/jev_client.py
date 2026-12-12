#!/usr/bin/env python3
"""
jev_client.py — Cliente CANÔNICO da malha JEV (:9198) — W9-JEV-CLIENTE-DOUTRINA (R14).

Um único cliente stdlib-puro para o contrato `POST /v1/decisions`:
    {"state": <texto>, "questions": {nome: {type, instructions, criteria}}}
      -> {"results": {...}, "latency_ms": float, "backend": str, "model": str}

Deduz os clientes ad-hoc de urllib (mesh.py, golden_eval.py,
decisao-continua/mecanica.py, agent_battery/agent_eval.py) e alinha a
doutrina do SDK oficial typesafe-sdk-python (MIT):
  - validação de questions ANTES de gastar rede (normalize_questions);
  - erros tipados (offline vs resposta inválida), nunca retorno inventado;
  - retry de transporte bornado: MÁX 1 (conexão/timeout/408/429/5xx) —
    nunca loop realimentado, nunca retry de payload inválido.

Uso:
    from jev_client import decide, validate_questions, JevOfflineError
    out = decide("http://127.0.0.1:9198/v1/decisions", "Slot DOWN 2 restarts",
                 {"urgente": {"type": "noul", "instructions": "Imediato?"}})
    # out == {"results": {"urgente": {...}}, "latency_ms": 47.0,
    #         "backend": "edgejev-neural", "model": "edgejev-laya-int8"}

CLI:
    python3 jev_client.py --selftest   # url morta -> erro tipado, sem traceback
"""

import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

__all__ = ["decide", "decide_batch", "validate_questions", "JevError",
           "JevOfflineError", "JevInvalidResponse",
           "MAX_TRANSPORT_RETRIES", "RETRY_BACKOFF_S"]

MAX_TRANSPORT_RETRIES = 1   # máx 1 retry de transporte — nunca loop realimentado
RETRY_BACKOFF_S = 0.2       # pausa fixa e mínima entre a tentativa e o retry
_RETRYABLE_HTTP = {408, 429, *range(500, 600)}


# ── Erros tipados (espelho local de typesafe_sdk._core.errors) ──────────────

class JevError(Exception):
    """Erro base do cliente JEV — todo erro do cliente deriva daqui."""


class JevOfflineError(JevError):
    """Rede/timeout/HTTP falhou — malha inalcançável ou recusou (fail-closed)."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status  # código HTTP quando houver resposta, senão None


class JevInvalidResponse(JevError):
    """HTTP 2xx mas o payload não honra o contrato (sem 'results', não-JSON)."""

    def __init__(self, message, field="results"):
        super().__init__(message)
        self.field = field  # campo responsável, p/ log/auditoria


# ── Validação (forma bool de typesafe_sdk._core.questions.normalize_questions)

def validate_questions(questions):
    """True se `questions` honra o contrato JEV: mapeamento não-vazio; cada
    pergunta é dict com "type" str não-vazio; choice/score exigem "criteria";
    score exige criteria não-vazio. Espelho bool do SDK oficial."""
    if not isinstance(questions, dict) or not questions:
        return False
    for question in questions.values():
        if not isinstance(question, dict):
            return False
        qtype = question.get("type")
        if not isinstance(qtype, str) or not qtype:
            return False
        if qtype in ("choice", "score") and "criteria" not in question:
            return False
        if qtype == "score" and not question.get("criteria"):
            return False
    return True


# ── decide() — o único cabo da malha ─────────────────────────────────────────

def decide(url, state, questions, *, timeout=10):
    """POST consultivo na malha JEV. Retorna o dict NORMALIZADO:
    {"results": dict, "latency_ms": float, "backend": str, "model": str}.

    Contrato:
      - questions inválidas -> ValueError ANTES de gastar rede;
      - rede/timeout/HTTP≠2xx -> JevOfflineError (fail-closed, nada inventa);
      - 2xx sem "results" dict / payload não-JSON -> JevInvalidResponse;
      - máx 1 retry de transporte (conexão, timeout, 408/429/5xx);
        4xx determinístico (400/401/403/404/422) NÃO tem retry;
      - latency_ms: valor do server se numérico; senão wall-clock local.
    """
    if not validate_questions(questions):
        raise ValueError("questions inválidas (dict não-vazio, cada pergunta "
                         'com "type" str; choice/score exigem "criteria") — '
                         "use validate_questions() antes")
    body = json.dumps({"state": state, "questions": questions}).encode()
    last_error = None
    for attempt in range(1 + MAX_TRANSPORT_RETRIES):
        if attempt:  # pausa mínima antes do retry de transporte
            time.sleep(RETRY_BACKOFF_S)
        try:
            req = urllib.request.Request(url, data=body, method="POST",
                                         headers={"Content-Type": "application/json"})
            t0 = time.perf_counter()
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            wall_ms = (time.perf_counter() - t0) * 1000.0
            out = json.loads(raw)
            if not isinstance(out, dict) or not isinstance(out.get("results"), dict):
                raise JevInvalidResponse(
                    f"resposta sem 'results' (dict obrigatório): {str(out)[:120]!r}")
            latency = out.get("latency_ms")
            if isinstance(latency, bool) or not isinstance(latency, (int, float)):
                latency = wall_ms  # normaliza: server não reportou -> wall-clock
            backend = out.get("backend")
            model = out.get("model")
            return {"results": out["results"],
                    "latency_ms": float(latency),
                    "backend": backend if isinstance(backend, str) else "?",
                    "model": model if isinstance(model, str) else "?"}
        except JevInvalidResponse:
            raise  # contrato violado: retry não conserta payload
        except json.JSONDecodeError as e:
            raise JevInvalidResponse(f"payload não é JSON válido: {e}") from e
        except urllib.error.HTTPError as e:
            last_error = JevOfflineError(f"HTTP {e.code} em POST {url}", status=e.code)
            if e.code in _RETRYABLE_HTTP and attempt < MAX_TRANSPORT_RETRIES:
                continue
            raise last_error from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_error = JevOfflineError(f"malha inalcançável ({e})")
            if attempt < MAX_TRANSPORT_RETRIES:
                continue
            raise last_error from e
    raise last_error  # inalcançável por construção (loop bornado acima)


# ── decide_batch() — N POSTs paralelos (fold leva 2, decide() intocada) ───────

def decide_batch(url, states, questions, *, timeout=10, max_workers=4):
    """POSTs paralelos na malha JEV — um decide() por state em ThreadPool.

    Contrato:
      - questions/states inválidos -> ValueError ANTES de submeter tarefa;
      - retorna lista de dicts normalizados NA MESMA ORDEM de `states`
        (mesmo contrato de decide(): results/latency_ms/backend/model);
      - falha tipada NÃO é engolida: a PRIMEIRA exceção (JevError ou outra)
        propaga para o chamador (fail-closed — nada de lista com buraco);
      - stdlib puro: concurrent.futures.ThreadPoolExecutor, sem LLM.
    """
    if not isinstance(states, (list, tuple)) or not states:
        raise ValueError("states inválido (lista/tupla não-vazia de states)")
    if not isinstance(max_workers, int) or isinstance(max_workers, bool) \
            or max_workers < 1:
        raise ValueError("max_workers inválido (int >= 1)")
    if not validate_questions(questions):
        raise ValueError("questions inválidas — use validate_questions() antes")
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(decide, url, state, questions, timeout=timeout)
                   for state in states]
        # result() em ordem de submissão: 1ª falha tipada propaga (fail-closed)
        return [future.result() for future in futures]


# ── __main__ --selftest — zero dependência da malha real ─────────────────────

def _selftest():
    ok = True

    def check(nome, cond, detalhe=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + nome, detalhe, flush=True)
        ok = ok and cond

    # 1) validação local (zero rede) — espelho bool do SDK oficial
    check("validate-ok", validate_questions(
        {"u": {"type": "noul", "instructions": "x"}}))
    check("validate-sem-type", not validate_questions(
        {"u": {"instructions": "sem type"}}))
    check("validate-vazio", not validate_questions({}))
    check("validate-score-sem-criteria", not validate_questions(
        {"s": {"type": "score", "criteria": []}}))
    # 2) url morta -> erro TIPADO, sem traceback (contrato do --selftest)
    try:
        decide("http://127.0.0.1:1/v1/decisions", "x",
               {"u": {"type": "noul", "instructions": "x"}}, timeout=2)
        check("offline-tipado", False, "não levantou JevOfflineError")
    except JevOfflineError as e:
        check("offline-tipado", True, f"JevOfflineError: {e}")
    except Exception as e:  # noqa: BLE001 — selftest reporta qualquer fuga
        check("offline-tipado", False, f"erro NÃO tipado: {type(e).__name__}: {e}")
    # 3) happy path + resposta inválida contra slot fake local (thread)
    import http.server
    import threading

    class _Handler(http.server.BaseHTTPRequestHandler):
        queue = []

        def do_POST(self):  # noqa: N802 — nome exigido pelo http.server
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            body = json.dumps(type(self).queue.pop(0) if type(self).queue
                              else {"results": {}, "backend": "fake", "model": "m"})
            payload = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/v1/decisions"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        _Handler.queue = [{"results": {"u": {"value": True, "probability": 0.9}},
                           "latency_ms": 5.0, "backend": "fake", "model": "m"}]
        out = decide(url, "x", {"u": {"type": "noul", "instructions": "x"}}, timeout=2)
        check("happy-path-normalizado",
              set(out) == {"results", "latency_ms", "backend", "model"}
              and out["results"]["u"]["value"] is True
              and isinstance(out["latency_ms"], float),
              f"backend={out['backend']}")
        _Handler.queue = [{"latency_ms": 1.0, "backend": "x"}]  # sem results
        try:
            decide(url, "x", {"u": {"type": "noul", "instructions": "x"}}, timeout=2)
            check("invalid-response-tipado", False, "não levantou JevInvalidResponse")
        except JevInvalidResponse as e:
            check("invalid-response-tipado", True, f"JevInvalidResponse: {e}")
    finally:
        httpd.shutdown()
        httpd.server_close()

    # 4) decide_batch — N POSTs paralelos, ORDEM preservada (mock local)
    class _EchoHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 — nome exigido pelo http.server
            length = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(length))
            # devolve o state recebido: prova que a ordem saiu intacta
            payload = json.dumps({
                "results": {"q": {"value": req.get("state")}},
                "latency_ms": 1.0, "backend": "fake", "model": "m"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    httpd2 = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _EchoHandler)
    url2 = f"http://127.0.0.1:{httpd2.server_address[1]}/v1/decisions"
    threading.Thread(target=httpd2.serve_forever, daemon=True).start()
    try:
        states = ["s0", "s1", "s2", "s3"]
        out = decide_batch(url2, states,
                           {"q": {"type": "noul", "instructions": "x"}},
                           timeout=2, max_workers=4)
        check("batch-ordem-paralela",
              isinstance(out, list) and len(out) == 4
              and [o["results"]["q"]["value"] for o in out] == states,
              f"n={len(out) if isinstance(out, list) else '?'}")
        # validação ANTES de submeter (zero thread, zero rede)
        try:
            decide_batch(url2, [], {"q": {"type": "noul", "instructions": "x"}})
            check("batch-states-vazio", False, "não levantou ValueError")
        except ValueError as e:
            check("batch-states-vazio", True, str(e))
        try:
            decide_batch(url2, ["s"], {"q": {"instructions": "sem type"}})
            check("batch-questions-invalidas", False, "não levantou ValueError")
        except ValueError as e:
            check("batch-questions-invalidas", True, str(e))
    finally:
        httpd2.shutdown()
        httpd2.server_close()
    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if "--selftest" in argv:
        return _selftest()
    print(__doc__.strip(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
