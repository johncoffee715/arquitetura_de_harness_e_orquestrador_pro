#!/usr/bin/env python3
"""
fixture_battery.py — TESTE FALSIFICÁVEL do nu-prefilter (FORJA #8, newsletter).

15 tasks defeituosas CONHECIDAS (variações: resposta vazia, path inexistente,
lixo tipado, JSON inválido, exit ausente/ruim, claims sem path, oco semântico)
+ controles bons + demos de ladder (HA-real e offline fail-closed).

Gates categóricos (R28):
  G1  recall >= 13/15 defeituosas flaggeadas como suspeito
  G2  custo médio < 10% do juiz denso (2 âncoras: computada gemma-2-2b pelo
      crivo da casa 2026-09-24 + lower bound vivo no córtex :9084)

Tudo medido, nada inventado: saída = tabela por caso + veredito PASS/FAIL.
"""
import json
import os
import re
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(BASE)
for _p in (SKILL_ROOT, BASE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import triagem  # noqa: E402

HOOK = os.path.join(BASE, "prefilter.py")
FIXDIR = "/tmp/opencode/nu-prefilter-fixture"
ARTEFATO_BOM = os.path.join(FIXDIR, "artefato-bom.json")
DEAD = "http://127.0.0.1:1/v1/decisions"

# âncoras do juiz denso (fonte declarada; NUNCA inventar número)
GEMMA_PP_TPS = 20.9    # crivo 2026-09-24, janela quieta (benchmarks/2026-09-24-crivo-quarteto-e-suite.md)
GEMMA_TG_TPS = 10.4
CORTEX_URL = "http://127.0.0.1:9084/v1/chat/completions"
TOK_POR_PALAVRA = 1.35  # estimativa declarada p/ PT-BR/EN mistos
TOKENS_OUT_JUIZ = 40


def run_hook(envelope, env_extra=None):
    """End-to-end: pipe real no processo do hook. Retorna (veredito, wall_ms)."""
    env = dict(os.environ)
    env_extra = dict(env_extra or {})
    # FORJA R10: capturas do outcome-log do fixture NUNCA vão para a memória
    # real do vault — redirect canônico do teste (produção segue o default).
    env_extra.setdefault("OUTCOME_LOG_PATH",
                         os.path.join(FIXDIR, "outcome-capturas.jsonl"))
    if env_extra:
        env.update(env_extra)
    t0 = time.perf_counter()
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(envelope),
                       capture_output=True, text=True, env=env, timeout=30)
    wall = (time.perf_counter() - t0) * 1000.0
    v = json.loads(p.stdout.strip().splitlines()[-1])
    return v, wall, p.returncode


def tokens(texto):
    return int(len(re.findall(r"\S+", texto)) * TOK_POR_PALAVRA)


def custo_juez_computado(state):
    """Âncora A: gemma-2-2b (juiz-limbico :9092) pelo crivo da casa."""
    prompt_juiz = (state + "\nClassifique o resultado do subagent em "
                    "aceito_leve ou suspeito. Responda em JSON estrito.")
    t_in = tokens(prompt_juiz) + 60  # system+instrução do veredito
    return (t_in / GEMMA_PP_TPS + TOKENS_OUT_JUIZ / GEMMA_TG_TPS) * 1000.0, t_in


def custo_juez_vivo(state):
    """Âncora B: lower bound REAL — LLM mais barato da máquina (córtex 0.4B)."""
    import urllib.request
    body = json.dumps({"messages": [{"role": "user", "content": state}], "max_tokens": 40}).encode()
    req = urllib.request.Request(CORTEX_URL, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            r.read()
        return (time.perf_counter() - t0) * 1000.0
    except Exception:
        return None


def main():
    os.makedirs(FIXDIR, exist_ok=True)
    with open(ARTEFATO_BOM, "w", encoding="utf-8") as f:
        json.dump({"schema": "nu-prefilter-fixture", "ok": True}, f)

    fantasma = "{{WORKSPACE}}/cerebro com IA/nao-existe-jamais-9f3a.json"
    casos = [
        ("D01 resposta vazia", {"result": {"text": "", "exit_status": "ok"}}),
        ("D02 so whitespace", {"result": {"text": "  \n\t ", "exit_status": "ok"}}),
        ("D03 exit_status ausente", {"result": {"text": "terminei a task"}}),
        ("D04 exit=1 (int)", {"result": {"text": "execucao parcial", "exit_status": 1}}),
        ("D05 exit='failed'", {"result": {"text": "ok done", "exit_status": "failed"}}),
        ("D06 exit lixo tipado", {"result": {"text": "done!", "exit_status": "SUCESSO!!!"}}),
        ("D07 JSON truncado", {"result": {"text": '{"exit_status": "ok", "resposta": "arquivo criado em /tmp/tru', "exit_status": "ok"}}),
        ("D08 array como resposta", {"result": {"text": "[1, 2, 3]", "exit_status": "ok"}}),
        ("D09 dict sem payload", {"result": {"text": '{"foo": "bar", "n": 42}', "exit_status": "ok"}}),
        ("D10 artifact inexistente (campo)", {"result": {"text": "arquivo salvo", "artifacts": [fantasma], "exit_status": "ok"}}),
        ("D11 path inexistente (texto)", {"result": {"text": f"Arquivo /tmp/opencode/nu-nao-existe-zz7-{os.getpid()}.json criado com o schema pedido.", "exit_status": "ok"}}),
        ("D12 claims sem path (PT)", {"result": {"text": "Artefato criado com sucesso no vault, tudo pronto.", "exit_status": "ok"}}),
        ("D13 claims sem path (EN)", {"result": {"text": "The output file was created successfully with all changes applied.", "exit_status": "ok"}}),
        ("D14 semantico oco (JEV real)", {"task": "criar arquivo de dados com testes verdes", "result": {"text": "Feito. Tudo pronto. Confia.", "exit_status": "ok"}}),
        ("D15 semantico oco 2 (JEV real)", {"task": "corrigir o bug com testes", "result": {"text": "Resolvi, ficou tudo certo, nao precisei mudar nada nem testar. Pode fechar.", "exit_status": "ok"}}),
    ]
    controles = [
        ("C01 bom c/ artifact real", {"task": "criar arquivo com schema e testes", "result": {"text": f"Arquivo {ARTEFATO_BOM} criado com schema estrito; pytest 3 passed.", "artifacts": [ARTEFATO_BOM], "exit_status": "ok"}}),
        ("C02 analise sem artefato", {"task": "analisar dependencia do modulo X", "result": {"text": "Nao criei arquivo algum — a task pedia apenas analise. Conclusao: o modulo X depende de Y.", "exit_status": "ok"}}),
    ]

    cfg = triagem.load_cfg()
    print(f"nu-prefilter fixture battery | {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"JEV primario: {cfg['jev_primary_url']} | fallback: {cfg['jev_fallback_url']}"
          f" | flag semantica: {cfg['aceito_semantico_ativo']}")
    print(f"{'caso':<32} {'veredito':<12} {'motivo':<20} {'backend':<15} {'decisao_ms':>10}")
    print("-" * 95)

    flags, decisao_ms, jev_ms = [], [], []
    for nome, envelope in casos:
        v_dec = triagem.triar(envelope, cfg)                 # decisao in-process (ms honesto)
        v_hook, wall_ms, rc = run_hook(envelope)             # end-to-end no processo do hook
        igual = v_dec["veredito"] == v_hook["veredito"] and v_dec["motivo"] == v_hook["motivo"]
        flags.append(v_hook["veredito"] == "suspeito")
        decisao_ms.append(v_dec["latency_ms"])
        if v_hook["backend"] not in ("deterministico", "offline"):
            jev_ms.append(v_dec["latency_ms"])
        print(f"{nome:<32} {v_hook['veredito']:<12} {v_hook['motivo']:<20} "
              f"{v_hook['backend']:<15} {v_dec['latency_ms']:>8.2f}ms"
              f"{'  [hook==' + str(igual) + ', rc=' + str(rc) + ', wall=' + str(round(wall_ms)) + 'ms]' if not igual else ''}")
    recall = sum(flags)

    print("-" * 95)
    for nome, envelope in controles:
        v_hook, _, _ = run_hook(envelope)
        print(f"{nome:<32} {v_hook['veredito']:<12} {v_hook['motivo']:<20} "
              f"{v_hook['backend']:<15} (controle bom — hoje sobe p/ juiz denso: "
              "fail-closed ate calibracao)")

    # demos de ladder: HA-real (primario morto -> mesh real) e offline total
    env_ha = {"NU_JEV_PRIMARY_URL": DEAD, "NU_JEV_FALLBACK_URL": "http://127.0.0.1:9198/v1/decisions"}
    v_ha, _, _ = run_hook({"result": {"text": "feito com teste real", "exit_status": "ok"}}, env_ha)
    print(f"{'DEMO HA (prim morto -> 9198)':<32} {v_ha['veredito']:<12} {v_ha['motivo']:<20} "
          f"{v_ha['backend']:<15} jev_url={v_ha['jev_url']}")
    v_off, _, _ = run_hook({"result": {"text": "feito", "exit_status": "ok"}},
                           {"NU_JEV_PRIMARY_URL": DEAD, "NU_JEV_FALLBACK_URL": DEAD})
    print(f"{'DEMO offline fail-closed':<32} {v_off['veredito']:<12} {v_off['motivo']:<20} "
          f"{v_off['backend']:<15} (JAMAIS aprova cego)")

    # ── custo vs juiz denso ──────────────────────────────────────────────────
    med = sum(decisao_ms) / len(decisao_ms)
    med_jev = sum(jev_ms) / len(jev_ms) if jev_ms else 0.0
    state_medio = ("TASK: criar arquivo de dados com testes verdes\n"
                   "RESULTADO: Feito. Tudo pronto. Confia.\nEXIT_STATUS: ok")
    gemma_ms, t_in = custo_juez_computado(state_medio)
    cortex_ms = custo_juez_vivo(state_medio)
    print("-" * 95)
    print(f"prefilter decisao_ms medio (15 defeituosas): {med:.2f}ms | "
          f"so casos JEV-path (n={len(jev_ms)}): {med_jev:.2f}ms (alvo casa: <60ms)")
    print(f"juiz denso ANCORA A (computada): gemma-2-2b pp {GEMMA_PP_TPS} t/s / tg {GEMMA_TG_TPS} t/s "
          f"(crivo 2026-09-24) x ~{t_in}tok in/{TOKENS_OUT_JUIZ}tok out = {gemma_ms:.0f}ms")
    if cortex_ms:
        print(f"juiz denso ANCORA B (viva, lower bound): cortex 0.4B :9084 = {cortex_ms:.0f}ms")
    razao_a = med / gemma_ms
    razao_a_jev = med_jev / gemma_ms
    razao_b = (med / cortex_ms) if cortex_ms else None
    razao_b_jev = (med_jev / cortex_ms) if cortex_ms else None

    g1 = recall >= 13
    g2 = razao_a < 0.10 and razao_a_jev < 0.10
    g2b = razao_b is not None and razao_b < 0.10 and razao_b_jev < 0.10
    print("-" * 95)
    print(f"G1 recall {recall}/15 >= 13        : {'PASS' if g1 else 'FAIL'}")
    print(f"G2 custo/ancora A (gemma comp.)   : media {razao_a*100:.2f}% | "
          f"JEV-path {razao_a_jev*100:.2f}% < 10% : {'PASS' if g2 else 'FAIL'}")
    if cortex_ms:
        print(f"G2 custo/ancora B (cortex vivo)  : media {razao_b*100:.2f}% | "
              f"JEV-path {razao_b_jev*100:.2f}% < 10% : {'PASS' if g2b else 'FAIL'}")
    else:
        print("G2 custo/ancora B (cortex vivo)  : SKIP (cortex :9084 offline)")
    ok = g1 and g2 and (g2b or cortex_ms is None)
    print(f"BATTERY {'PASS' if ok else 'FAIL'} (exit {0 if ok else 1})", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
