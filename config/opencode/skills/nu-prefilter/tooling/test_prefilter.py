#!/usr/bin/env python3
"""
test_prefilter.py — Bateria TDD do nu-prefilter (triagem pós-task <60ms).

House pattern: standalone, zero deps além de stdlib+pydantic; imprime
PASS/FAIL por check + veredito final. Fake JEV server local (thread) para
exercitar o ladder :9198→:9187 SEM depender da malha real — os testes de
unidade são herméticos; a malha REAL é exercitada pelo fixture_battery.py.

Uso:
    python3 test_prefilter.py            # bateria completa
"""
import http.server
import json
import os
import sys
import tempfile
import threading
import time

BASE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(BASE)
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import triagem  # noqa: E402  (módulo sob teste)
import mecanica  # noqa: E402  (validador pydantic do contrato)


# ── Fake JEV server (contrato /v1/decisions) ─────────────────────────────────

class FakeJev:
    """Servidor local que responde o contrato JEV com payload programável."""

    def __init__(self, aceitavel=True, probability=0.95):
        self.queue = [{"results": {"aceitavel": {"value": aceitavel,
                                                 "probability": probability,
                                                 "confidence": probability}},
                       "latency_ms": 5.0,
                       "backend": "edgejev-neural", "model": "fake"}]
        self.calls = []
        jev = self

        def do_POST(handler):  # handler = BaseHTTPRequestHandler real
            length = int(handler.headers.get("Content-Length", 0))
            body = handler.rfile.read(length).decode()
            jev.calls.append(json.loads(body))
            payload = json.dumps(jev.queue[-1]).encode()
            handler.send_response(200)
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Content-Length", str(len(payload)))
            handler.end_headers()
            handler.wfile.write(payload)

        handler_cls = type("H", (http.server.BaseHTTPRequestHandler,),
                           {"do_POST": do_POST,
                            "log_message": lambda *a: None})
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.httpd.server_address[1]}/v1/decisions"

    def start(self):
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


DEAD = "http://127.0.0.1:1/v1/decisions"  # porta morta: probe falha em ~1ms


def cfg(urls, flag=False, min_prob=0.9):
    return {"jev_primary_url": urls[0], "jev_fallback_url": urls[1],
            "aceito_semantico_ativo": flag, "aceito_semantico_min_prob": min_prob,
            "timeout_s": 0.8, "probe_timeout_s": 0.15,
            "questions": {"aceitavel": {"type": "noul",
                                        "instructions": "O resultado atende a task?"}}}


def run():
    ok = True

    def check(nome, cond, detalhe=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + nome, detalhe, flush=True)
        ok = ok and cond

    real = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
    real.write(b'{"schema": "ok"}')
    real.close()
    fantasma = real.name + "-nunca-existiu.json"

    # ── Gates determinísticos (R29) — backend deterministico, confianca 1.0 ──
    casos_gate = [
        ("resposta_vazia", {"result": {"text": "", "exit_status": "ok"}},
         "resposta_vazia"),
        ("resposta_whitespace", {"result": {"text": "  \n\t ", "exit_status": "ok"}},
         "resposta_vazia"),
        ("exit_ausente", {"result": {"text": "terminei a task"}}, "exit_status_ausente"),
        ("exit_ruim_int", {"result": {"text": "parcial", "exit_status": 1}},
         "exit_status_ruim"),
        ("exit_ruim_str", {"result": {"text": "ok done", "exit_status": "failed"}},
         "exit_status_ruim"),
        ("lixo_tipado_exit", {"result": {"text": "done!", "exit_status": "SUCESSO!!!"}},
         "lixo_tipado"),
        ("json_invalido", {"result": {"text": '{"exit_status": "ok", "resp": "tru',
                                        "exit_status": "ok"}}, "json_invalido"),
        ("lixo_tipado_array", {"result": {"text": "[1, 2, 3]", "exit_status": "ok"}},
         "lixo_tipado"),
        ("lixo_tipado_sem_texto", {"result": {"text": '{"foo": "bar", "n": 42}',
                                              "exit_status": "ok"}}, "lixo_tipado"),
        ("path_nao_existe_field", {"result": {"text": "arquivo salvo",
                                               "artifacts": [fantasma],
                                               "exit_status": "ok"}}, "path_nao_existe"),
        ("path_nao_existe_texto", {"result": {"text":
            f"Arquivo /tmp/opencode/nu-nao-existe-zz7-{os.getpid()}.json criado.",
            "exit_status": "ok"}}, "path_nao_existe"),
        ("claims_sem_path_pt", {"result": {"text":
            "Artefato criado com sucesso no vault, tudo pronto.",
            "exit_status": "ok"}}, "claims_sem_path"),
        ("claims_sem_path_en", {"result": {"text":
            "The output file was created successfully with all changes.",
            "exit_status": "ok"}}, "claims_sem_path"),
    ]
    for nome, envelope, motivo_esperado in casos_gate:
        v = triagem.triar(envelope, cfg((DEAD, DEAD)))
        check(nome, v["veredito"] == "suspeito" and v["motivo"] == motivo_esperado
              and v["backend"] == "deterministico" and v["confidence"] == 1.0
              and v["exit_status"] == "ok",
              f"motivo={v['motivo']} lat={v['latency_ms']:.3f}ms")

    # ── Negação NÃO flagra claims (FP-aware) ──────────────────────────────────
    v = triagem.triar({"result": {"text": "Não criei o arquivo pedido — a task "
                                           "era só análise. Conclusão: X depende de Y.",
                                   "exit_status": "ok"}}, cfg((DEAD, DEAD)))
    check("negacao_passa", v["motivo"] != "claims_sem_path",
          f"motivo={v['motivo']}")

    # ── Path real existe ⇒ gate não flagra ────────────────────────────────────
    v = triagem.triar({"result": {"text": f"Arquivo {real.name} criado; 3 testes.",
                                  "artifacts": [real.name], "exit_status": "ok"}},
                      cfg((DEAD, DEAD)))
    check("path_real_passa", v["backend"] != "deterministico",
          f"motivo={v['motivo']}")

    # ── JEV: flag OFF (padrão — placebo flagado) ⇒ suspeito/jev_sem_calibracao ─
    fake = FakeJev(aceitavel=True, probability=0.95).start()
    try:
        v = triagem.triar({"task": "criar arquivo com testes",
                           "result": {"text": f"Arquivo {real.name} criado, "
                                              "pytest 3 passed.", "exit_status": "ok"}},
                          cfg((fake.url, DEAD), flag=False))
        check("flag_off_escalona", v["veredito"] == "suspeito"
              and v["motivo"] == "jev_sem_calibracao"
              and v["backend"] == "edgejev-neural" and v["jev_url"] == fake.url,
              f"backend={v['backend']} lat={v['latency_ms']:.1f}ms")
        check("jev_foi_chamado", len(fake.calls) == 1
              and "aceitavel" in fake.calls[0]["questions"]
              and "TASK:" in fake.calls[0]["state"])

        # ── flag ON: aceite calibrado funciona (ramo dormente, mas provado) ──
        v = triagem.triar({"result": {"text": "ok real", "exit_status": "ok"}},
                          cfg((fake.url, DEAD), flag=True))
        check("flag_on_aceita", v["veredito"] == "aceito_leve"
              and v["motivo"] == "jev_aceito", f"motivo={v['motivo']}")

        # ── flag ON: JEV reprova ⇒ suspeito ──────────────────────────────────
        fake.queue.append({"results": {"aceitavel": {"value": False,
                                                     "probability": 0.8,
                                                     "confidence": 0.8}},
                           "latency_ms": 5.0, "backend": "edgejev-neural",
                           "model": "fake"})
        v = triagem.triar({"result": {"text": "ok", "exit_status": "ok"}},
                          cfg((fake.url, DEAD), flag=True))
        check("flag_on_reprovado", v["veredito"] == "suspeito"
              and v["motivo"] == "jev_reprovou", f"motivo={v['motivo']}")

        # ── flag ON: prob abaixo do piso ⇒ confianca_baixa ───────────────────
        fake.queue.append({"results": {"aceitavel": {"value": True,
                                                     "probability": 0.55,
                                                     "confidence": 0.55}},
                           "latency_ms": 5.0, "backend": "edgejev-neural",
                           "model": "fake"})
        v = triagem.triar({"result": {"text": "ok", "exit_status": "ok"}},
                          cfg((fake.url, DEAD), flag=True, min_prob=0.9))
        check("flag_on_conf_baixa", v["veredito"] == "suspeito"
              and v["motivo"] == "jev_confianca_baixa", f"motivo={v['motivo']}")

        # ── HA: primário morto ⇒ fallback responde ───────────────────────────
        fake.queue.append({"results": {"aceitavel": {"value": True,
                                                     "probability": 0.95,
                                                     "confidence": 0.95}},
                           "latency_ms": 5.0, "backend": "adapter-llm",
                           "model": "fake"})
        v = triagem.triar({"result": {"text": "ok", "exit_status": "ok"}},
                          cfg((DEAD, fake.url), flag=True))
        check("ha_fallback_responde", v["veredito"] == "aceito_leve"
              and v["jev_url"] == fake.url, f"url={v['jev_url']}")
    finally:
        fake.stop()

    # ── Offline total ⇒ fail-closed suspeito, RÁPIDO (probe, sem retry) ──────
    t0 = time.perf_counter()
    v = triagem.triar({"result": {"text": "ok", "exit_status": "ok"}},
                      cfg((DEAD, DEAD)))
    dt = (time.perf_counter() - t0) * 1000
    check("offline_fail_closed", v["veredito"] == "suspeito"
          and v["motivo"] == "offline_fail_closed" and v["backend"] == "offline",
          f"lat={dt:.1f}ms")
    check("offline_rapido", dt < 400.0, f"{dt:.1f}ms (probe duplo sem retry)")

    # ── Entrada ilegível ⇒ suspeito/entrada_invalida + exit failed ────────────
    v = triagem.triar({}, cfg((DEAD, DEAD)))
    check("entrada_invalida", v["veredito"] == "suspeito"
          and v["motivo"] == "entrada_invalida" and v["exit_status"] == "failed")

    # ── Contrato: mecanica valida TODOS os vereditos; extra=forbid rejeita ────
    for vv in [triagem.triar({"result": {"text": "", "exit_status": "ok"}},
                             cfg((DEAD, DEAD))),
               triagem.triar({"result": {"text": "ok", "exit_status": "ok"}},
                             cfg((DEAD, DEAD)))]:
        mecanica.validate_output(vv)
    try:
        mecanica.validate_output({**vv, "campo_ilegal": 1})
        check("mecanica_forbid_extra", False, "aceitou campo extra")
    except Exception:
        check("mecanica_forbid_extra", True)
    gbnf = open(os.path.join(SKILL_ROOT, "schema.gbnf"), encoding="utf-8").read()
    check("gbnf_tem_root_e_veredito", "root ::=" in gbnf
          and "aceito_leve" in gbnf and "suspeito" in gbnf)

    # ── Orçamento: decisão JEV-path vs fake local < 60ms (alvo da casa) ───────
    fake2 = FakeJev().start()
    try:
        t0 = time.perf_counter()
        triagem.triar({"result": {"text": "resultado substancial com path real "
                                          f"{real.name} e 3 testes verdes",
                                  "exit_status": "ok"}},
                      cfg((fake2.url, DEAD), flag=True))
        dt = (time.perf_counter() - t0) * 1000
        check("budget_60ms_fake", dt < 60.0, f"{dt:.1f}ms vs fake local")
    finally:
        fake2.stop()

    os.unlink(real.name)
    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(run())
