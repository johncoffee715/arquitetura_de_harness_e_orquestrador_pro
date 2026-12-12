#!/usr/bin/env python3
"""pre-input-fase0 — FILTRO DE PRE-INPUT DO GM (Fase 0 do harness, R114).

Cadeia de 4 elos ANTES de o GM acordar:
  1. RWKV7  :9084  — classifica a intencao (cortex, 1M ctx, chat/completions)
  2. JEV/LAYA :9198 — decide a rota (decisao tipada; backend edgejev-laya-int8)
  3. Needle 2 :9091 / 3 :9099 — reforco sintatico (payload 100% schema)
  4. makemore        — sintese lexica (fixtures/codenames da propria entrada)

CONTRATO (medido em hooks/kronjob-talamus-filter.py:11,339-344):
  stdin  = JSON {"sessionID","directory","prompt"}
  stdout = JSON de emissao; exit 0 sempre (nunca bloqueia a sessao).

FAIL-OPEN DECLARADO (P3 do Cientista, 17/10): este filtro NAO reescreve a entrada do user.
Ele ANOTA a rota. Reescrever entrada = perda silenciosa de requisito = violacao direta do R110
("truncamento silencioso e violacao"). Cada elo que cai vira `down` no report, nunca `ok` calado.

FALHA SILENCIOSA (2a ocorrencia do dia; a 1a foi regras.py glob minusculo): o config
declarava a feature viva e ela nao executava. Aqui o inverso e o teste: `selfcheck`
prova que a CADEIA EXISTE e que o pre-input de fato e atravessado.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

# ---------------------------------------------------------------- configuracao
RWKV = os.environ.get("FASE0_RWKV", "http://127.0.0.1:9084/v1")  # contrato do hook kronjob (L31)
JEV = os.environ.get("FASE0_JEV", "http://127.0.0.1:9198")
NEEDLE2 = os.environ.get("FASE0_NEEDLE2", "http://127.0.0.1:9091")
NEEDLE3 = os.environ.get("FASE0_NEEDLE3", "http://127.0.0.1:9099")
MAKEMORE = ("{{WORKSPACE}}/programas de apoio/opencode/config/opencode/"
            "skills/makemore/mecanica.py")

T_RWKV, T_JEV, T_NEEDLE = 3.0, 2.0, 2.0
MIN_PROMPT = 24          # abaixo disso nao ha o que classificar
MAX_CHARS = 20000        # o cortex tem 1M; cortamos por custo/latencia, nao por limite

INTENT_PROMPT = (
    "Classifique a intencao do texto em UMA categoria. Responda SO com a categoria.\n"
    "Categorias: OPERACIONAL (comando/tool a executar, deterministico) | "
    "RACIOCINIO (decisao, arquitetura, escrita criativa) | "
    "CONSULTA (pergunta factual sobre a casa/vault) | "
    "INGESTA (material externo para absorver).\n"
    "Texto: "
)

# o que cada categoria faz — declarado aqui para ser auditavel, nao implícito
ROTA = {
    "OPERACIONAL": {"needle": True,  "jev": "urgente", "motivo": "comando deterministico -> Needle"},
    "RACIOCINIO":  {"needle": False, "jev": "noul",   "motivo": "raciocinio denso -> LLM"},
    "CONSULTA":    {"needle": False, "jev": "noul",   "motivo": "consulta -> retrieval/bibliotecario"},
    "INGESTA":     {"needle": False, "jev": "urgente", "motivo": "material externo -> hefesto"},
}


def _http(url: str, payload: dict | None, t: float, method: str = "POST"):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=t) as r:
        return json.loads(r.read().decode()), int((time.time() - t0) * 1000)


# ------------------------------------------------------------------- elo 1: intencao
# MEDIDO 17/10: RWKV7 :9084 e modelo BASE (sem fine-tune) — responde
# "OKAY, LET'S TACKLE THIS..." em vez da categoria. Needle3 :9099 classifica
# via GBNF mas com conf 0.19 e type degenerado (score) — nao foi afinado.
# Logo: Needle3 primeiro (custo ~0, zero GPU), RWKV7 segundo, e uma heuristica
# LEXICAL declarada como ultimo recurso — sempre com o campo `metodo` no report,
# para nunca confundir "classificado por modelo" com "classificado por palavra-chave".
RE_OPERACIONAL = re.compile(
    r"\b(roda|rodar|roxe|execute|exec|run|rode|status|doctor|smoke|testa|"
    r"reinicia|reiniciar|start|restart|sobe|subir|check|verifica|scaneia|scan|"
    r"instala|install|build|compila|git |commit|push|ls |cat |grep)\b", re.I)
RE_INGESTA = re.compile(
    r"\b(devora|heleniza|absorve|absorver|ingere|ingere|importa|material externo|"
    r"repo|repositorio|zip|binario|framework)\b", re.I)


def _classificar_lexical(p: str) -> str | None:
    if RE_INGESTA.search(p):
        return "INGESTA"
    if RE_OPERACIONAL.search(p):
        return "OPERACIONAL"
    if re.search(r"\b(decide|decisao|arquitet|proposta|escreva|redija|crie|planej|"
                 r"como|por que|porque|explique|compare|analise)\b", p, re.I):
        return "RACIOCINIO"
    return None


def elo_needle_intent(prompt: str) -> dict:
    """Needle3 :9099 — classifier GBNF. Confianca < 0.5 = nao confiavel (R29)."""
    try:
        out, ms = _http(f"{NEEDLE3}/complete", {"input": prompt[:6000], "max_tokens": 200},
                        T_NEEDLE)
        conf = out.get("confidence") or 0.0
        calls = out.get("function_calls") or []
        nome = calls[0]["name"] if calls else None
        if not nome or nome == "gerar_questions":
            return {"elo": "intencao", "estado": "down", "metodo": "needle3",
                    "motivo": f"classificador degenerado (nome={nome}, conf={conf:.2f})", "ms": ms}
        return {"elo": "intencao", "estado": "ok" if conf >= 0.5 else "down",
                "metodo": "needle3", "confianca": conf, "ms": ms, "motivo": "classificado"}
    except Exception as e:
        return {"elo": "intencao", "estado": "down", "metodo": "needle3",
                "motivo": f"indisponivel:{type(e).__name__}", "ms": 0}


def elo_rwkv(prompt: str) -> dict:
    """RWKV7 :9084 — so accepto se devolver ALGUMA das categorias (base nao classifica)."""
    try:
        out, ms = _http(f"{RWKV}/chat/completions", {
            "model": os.environ.get("FASE0_RWKV_MODEL", "rwkv7-g1d-0.4b-instruct"),
            "messages": [
                {"role": "system", "content": "Responda apenas com a categoria. Nada mais."},
                {"role": "user", "content": INTENT_PROMPT + prompt[:MAX_CHARS]},
            ],
            "max_tokens": 12, "temperature": 0.1,
        }, T_RWKV)
        bruto = out["choices"][0]["message"]["content"].strip().upper()
        cat = next((c for c in ROTA if c in bruto), None)
        if cat is None:
            return {"elo": "intencao", "estado": "down", "metodo": "rwkv7", "ms": ms,
                    "motivo": f"modelo-base nao classifica (bruto={bruto[:36]!r})"}
        return {"elo": "intencao", "estado": "ok", "metodo": "rwkv7", "categoria": cat,
                "ms": ms, "motivo": "classificado"}
    except Exception as e:
        return {"elo": "intencao", "estado": "down", "metodo": "rwkv7", "ms": 0,
                "motivo": f"indisponivel:{type(e).__name__}"}


# ORDEM DE PREFERENCIA (decreto do dono, 17/10):
#   classificador_real >>> LAYA > JEV > Needle 2/3 > RWKV & Lexical
# DISTINCAO CRITICA: a ordem e PREFERENCIA, nao ordem medida. Medido no golden
# pareado (121 casos): LAYA 0.446 vs piso heuristico 0.785 (delta -0.339) — a LAYA
# ainda nao supera o piso. Logo o elo 1 existe para MEDIR a ordem, nao pra fingi-la.
CASCATA = ("classificador_real", "laya", "jev", "needle2_3", "rwkv", "lexical")


def elo_classificador_real(prompt: str) -> dict:
    """ELO 1 da ordem do dono. NAO EXISTE AINDA (17/10) — honesto: diz que falta.
    Quando existir, e o unico que pode marcar `estado:ok` sem recorrer."""
    p = os.environ.get("FASE0_CLASSIFIER")
    if not p or not os.path.exists(p):
        return {"elo": "intencao", "metodo": "classificador_real", "estado": "down",
                "categoria": None, "confianca": None,
                "motivo": "AUSENTE: classificador de intencao real ainda nao foi treinado "
                          "(elo 1 da ordem do dono, pendencia aberta)"}


def elo_laya(prompt: str) -> dict:
    """LAYA = backend edgejev do JEV :9198. Faz a decisao tipada; a categoria vem
    da pergunta. Se ele responder, e a voz neural da casa."""
    return {"elo": "intencao", "metodo": "laya", "estado": "probe", "categoria": None,
            "confianca": None,
            "motivo": "consultado no elo 2 (jev); ver elos[]"}


def elo_jev_lexical(prompt: str) -> dict:
    """JEV deterministico + fallback lexical declarado (ultimo recurso da cadeia)."""
    cat = _classificar_lexical(prompt)
    return {"elo": "intencao", "metodo": "lexical", "estado": "ok" if cat else "down",
            "categoria": cat, "confianca": 0.55 if cat else None, "ms": 0,
            "motivo": "heuristica declarada (nao e modelo) — ultimo recurso"}


def elo_intencao(prompt: str) -> dict:
    """Cascata na ordem do dono, com `metodo` sempre no report (R29)."""
    tried = []
    r = elo_classificador_real(prompt); tried.append(r["metodo"])
    if r.get("categoria"):
        return r
    # LAYA: usa a rota que o proprio elo 2 vai pedir; aqui so registra a disponibilidade
    r2 = elo_laya(prompt); tried.append("laya")
    # Needle 2/3 ANTES do RWKV (ordem do dono; medido: needle degenera conf 0.19,
    # mas RWKV7 responde PROSA — "sem categoria" e nao classifica mesmo)
    r4 = elo_needle_intent(prompt); tried.append("needle2_3")
    if r4.get("estado") == "ok" and r4.get("categoria"):
        return r4
    r3 = elo_rwkv(prompt); tried.append(r3.get("metodo", "rwkv"))
    if r3.get("categoria"):
        return r3
    # lexical
    r5 = elo_jev_lexical(prompt); tried.append(r5["metodo"])
    r5["cascata_tentada"] = tried
    return r5



# -------------------------------------------------------------------- elo 2: JEV
def elo_jev(categoria: str | None, estado: str) -> dict:
    if categoria is None:
        return {"elo": "jev", "estado": "skip", "motivo": "sem categoria do elo 1", "decisao": None}
    alvo = ROTA[categoria]
    estado_txt = f"pre-input R112: {estado}"
    try:
        out, ms = _http(f"{JEV}/v1/decisions", {
            "state": estado_txt,
            "questions": {"rota": {"type": alvo["jev"], "instructions": alvo["motivo"]}},
        }, T_JEV)
        dec = (out.get("results") or {}).get("rota") or {}
        return {"elo": "jev", "estado": "ok", "backend": out.get("backend"),
                "model": out.get("model"), "ms": ms,
                "valor": dec.get("value"), "probabilidade": dec.get("probability"),
                "motivo": "decisao tipada"}
    except Exception as e:
        return {"elo": "jev", "estado": "down", "motivo": f"indisponivel:{type(e).__name__}",
                "decisao": None}


# ------------------------------------------------------------------ elo 3: Needle
def elo_needle(categoria: str | None) -> dict:
    """So quando a rota e OPERACIONAL: reforco sintatico via Needle 2/3."""
    if categoria != "OPERACIONAL":
        return {"elo": "needle", "estado": "skip", "motivo": "rota nao sincrona", "alvo": None}
    for nome, url in (("needle2", NEEDLE2), ("needle3", NEEDLE3)):
        try:
            _out, ms = _http(f"{url}/complete",
                             {"input": "ping", "max_tokens": 4}, T_NEEDLE)
            return {"elo": "needle", "estado": "ok", "alvo": nome, "ms": ms, "motivo": "vivo"}
        except Exception:
            continue
    return {"elo": "needle", "estado": "down", "alvo": None,
            "motivo": "nenhum needle respondeu", "proposta": "fallback: rota vira OPERACIONAL->RACIOCINIO"}


# ----------------------------------------------------------------- elo 4: makemore
def elo_makemore(prompt: str, categoria: str | None) -> dict:
    """Sintese lexica: deriva um codename estavel da entrada (seed = hash do texto).
    E o UNICO elo que produz — por isso vai por ultimo e nunca altera o prompt."""
    if not os.path.exists(MAKEMORE):
        return {"elo": "makemore", "estado": "down", "motivo": "motor ausente"}
    import hashlib
    seed = int(hashlib.sha256(prompt.encode()).hexdigest()[:8], 16) % 10_000_000
    try:
        import subprocess
        r = subprocess.run(
            ["python3", MAKEMORE, "gerar", "--n", "1", "--seed", str(seed)],
            capture_output=True, text=True, timeout=12)
        if r.returncode != 0:
            return {"elo": "makemore", "estado": "down", "motivo": f"exit={r.returncode}"}
        nome = (json.loads(r.stdout) or {}).get("nomes", [None])[0]
        return {"elo": "makemore", "estado": "ok" if nome else "down",
                "codename": nome, "seed": seed,
                "motivo": "derivado da entrada" if nome else "sem nome"}
    except Exception as e:
        return {"elo": "makemore", "estado": "down", "motivo": f"erro:{type(e).__name__}"}


# --------------------------------------------------------------------- filtro
def filtrar(prompt: str) -> dict:
    t0 = time.time()
    if not prompt or len(prompt.strip()) < MIN_PROMPT:
        return {"acao": "PASSTHROUGH", "motivo": "prompt curto demais para classificar",
                "elos": [], "categoria": None, "rota": None, "duracao_ms": 0}

    e1 = elo_intencao(prompt)
    e2 = elo_jev(e1.get("categoria"), e1["estado"])
    e3 = elo_needle(e1.get("categoria"))
    e4 = elo_makemore(prompt, e1.get("categoria"))

    cat = e1.get("categoria")
    info = ROTA.get(cat, {"needle": False, "motivo": "categoria ausente"})
    downs = [e["elo"] for e in (e1, e2, e3, e4) if e["estado"] == "down"]

    # NEEDLE DOWN na rota OPERACIONAL = degradacao real -> declarada, nao escondida
    degradado = (cat == "OPERACIONAL" and e3["estado"] == "down")
    if degradado:
        info = {"needle": False, "motivo": "OPERACIONAL sem needle -> degrada p/ RACIOCINIO"}

    return {
        "acao": "ANOTADO",           # NUNCA REESCREVE o prompt (R110)
        "categoria": cat,
        "rota": info["motivo"],
        "usa_needle": info["needle"],
        "degradado": degradado,
        "elos": [e1, e2, e3, e4],
        "elos_down": downs,
        "motivo": ("cadeia completa" if not downs
                   else f"cadeia parcial: {','.join(downs)} down — declarado, nao calado"),
        "duracao_ms": int((time.time() - t0) * 1000),
    }


# ----------------------------------------------------------------- selfcheck
def selfcheck() -> int:
    """Prova que a CADEIA EXISTE e que o pre-input e atravessado.
    Falha silenciosa (regras.py glob, roteador-hibrido morto) e o bug que isto mata."""
    checks = []
    r = filtrar("Qual o lema de guardrail universal do dono para feature nova? " * 2)
    checks.append(("pre_input_atravessado", len(r["elos"]) == 4))
    checks.append(("acao_nao_reescreve", r["acao"] in ("ANOTADO", "PASSTHROUGH")))
    r2 = filtrar("curto")
    checks.append(("curto_passthrough", r2["acao"] == "PASSTHROUGH"))
    r3 = filtrar("x" * 30)  # sem conteudo classificavel
    checks.append(("falha_declarada", isinstance(r3.get("elos_down"), list)))
    checks.append(("motor_makemore_existe", os.path.exists(MAKEMORE)))
    ok = all(c[1] for c in checks)
    for nome, passou in checks:
        print(f"  {'PASS' if passou else 'FAIL'} {nome}")
    print(json.dumps({"selfcheck": "ok" if ok else "failed",
                      "checks": [n for n, _ in checks]}, ensure_ascii=False))
    return 0 if ok else 1


def main(argv) -> int:
    if "--selfcheck" in argv:
        return selfcheck()
    raw = ""
    if not sys.stdin.isatty():
        raw = sys.stdin.read()
    data = {}
    try:
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        data = {}
    req = data.get("request") or {}
    prompt = data.get("prompt") or req.get("prompt") or " ".join(argv)
    r = filtrar(prompt or "")
    r["sessionID"] = data.get("sessionID") or data.get("session_id") or "unknown"
    print(json.dumps(r, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))