#!/usr/bin/env python3
"""rito-guard — L0 DETERMINÍSTICO de gatilhos de ritos obrigatórios (fix pós-incidente
2026-10-21: gari pulado porque a compressão R110 truncou o gatilho e o roteamento é
attention-based). Filosofia roteador-hibrido: sintático (regex) ANTES de semântico.

Contrato (idêntico ao fase0.py): stdin = {"sessionID","directory","prompt"};
stdout = JSON de emissão; exit 0 SEMPRE (fail-open, nunca bloqueia a sessão).

Este hook NÃO reescreve a entrada: INJETA uma diretiva de rito no campo "directive"
quando o prompt casa um gatilho de rito obrigatório. O orquestrador lê a diretiva e
executa o rito ANTES de responder.

Registro: cada casamento acumula 1 linha em cerebro com IA/benchmarks/rito-guard.jsonl
(state truncado — R63). Sem match = sem linha (zero ruído).

selfcheck: python3 rito-guard.py --selfcheck → JSON com resultado dos casos-golden.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone

# ----------------------------------------------------------- tabela de ritos
# skill → (regex do gatilho, diretiva de execução obrigatória)
RITOS = [
    (
        "aprendizado",
        re.compile(
            r"o\s+que\s+(voc[êe]|vc|v[ôo]s)?\s*aprendeu|o\s+que\s+aprendeu|aprendizad[oô]s?\s+da\s+sess"
            r"|[p pé]rolas\s+do\s+dia|oq\s+(vc|voc[êe])\s+aprendeu",
            re.IGNORECASE,
        ),
        "RITO R113 (APRENDIZADO — dever do GM, não do gari): terminar a resposta com o bloco "
        "'O que aprendi nesta rodada' — aprendizados com paths de evidência + refatoração própria "
        "aplicada (nunca só proposta). Se a pergunta pedir 'com a dupla', citar os deltas dos "
        "subagents (S-ca/H-e/L-e/A-m).",
    ),
    (
        "gari",
        re.compile(
            r"(posso|podemos|pode[m]?|ja\s+posso)[^.\n]{0,30}(reiniciar|reboot|desligar|shutdown)"
            r"|\b(reinicia|reinicie|reiniciar|reboot[ea]?r?)\b[^.\n]{0,25}(tudo|sistema|m[áa]quina|agora|pra mim)?"
            r"|(ainda\s+)?(existe|ha|há|tem)\s+(alguma?[s]?)?\s*pend[êe]ncia"
            r"|existe[m]?\s+(alguma[s]?)?\s*pend[êe]ncia"
            r"|cade\s+o\s+gari|cadê\s+o\s+gari",
            re.IGNORECASE,
        ),
        "RITO GARI OBRIGATÓRIO ANTES DE RESPONDER: 1) snapshot cerebro com IA/decisoes/"
        "<hoje>-sessao-encerrada.md com as pérolas da sessão; 2) python3 "
        "~/.config/opencode/skills/gari/mecanica.py --ignicao; 3) silver.py propor "
        "(só --arquivo OU --nota, nunca ambos); 4) emitir o bloco gari: COMPLETO "
        "(trigger+referencia_direta+verdict+saved+stored+cleaned+note). "
        "NUNCA responder o fecho de cabeça (anti-padrão: veredito sem corpo).",
    ),
    (
        "modo-autonomo",
        re.compile(r"modo\s+aut[oô]nomo", re.IGNORECASE),
        "Verificar state/modo-autonomo.json antes de pedir qualquer permissão "
        "(ON = agir sem gates humanos; OFF = fail-closed).",
    ),
    (
        "auditor-config",
        re.compile(r"auditoria\s+de\s+config|fuga\s+do\s+(opencode\.)?jsonc", re.IGNORECASE),
        "auditor-config: FASE 1 somente-leitura → relatório GBNF; FASE 2 = o HUMANO "
        "aplica. NUNCA mutar config automaticamente.",
    ),
]

LOG = "{{WORKSPACE}}/cerebro com IA/benchmarks/rito-guard.jsonl"


def detectar(prompt: str):
    """Retorna [(skill, diretiva)] cujos gatilhos casam o prompt."""
    achados = []
    for skill, rx, directive in RITOS:
        m = rx.search(prompt)
        if m:
            achados.append((skill, directive, m.group(0)[:60]))
    return achados


def registrar(achados, session_id):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            for skill, _, trecho in achados:
                f.write(json.dumps({
                    "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "skill": skill, "trecho": trecho[:200],
                    "sessionID": session_id,
                }, ensure_ascii=False) + "\n")
    except OSError:
        pass  # fail-open: log é best-effort


def selfcheck():
    casos = [
        ("ainda existem pendencias ou ja posso reiniciar", "gari", True),
        ("posso reiniciar?", "gari", True),
        ("cade o gari", "gari", True),
        ("ainda existe alguma pendência", "gari", True),
        ("o que vc aprendeu", "aprendizado", True),
        ("o que aprendeu com a dupla", "aprendizado", True),
        ("pérolas do dia", "aprendizado", True),
        # anti-mis-association: gatilho de UM rito não deve disparar o OUTRO
        ("o que vc aprendeu", "gari", False),
        ("posso reiniciar?", "aprendizado", False),
        ("melhore o compressor", "gari", False),
        ("qual a origem do universo", "gari", False),
        ("modo autonomo ativo", "modo-autonomo", True),
        ("auditoria de config agora", "auditor-config", True),
    ]
    resultados = []
    ok_total = True
    for prompt, esperado_skill, deve_casar in casos:
        achados = detectar(prompt)
        skills = [a[0] for a in achados]
        passou = (esperado_skill in skills) == deve_casar
        ok_total = ok_total and passou
        resultados.append({"prompt": prompt, "casou": skills, "esperado": deve_casar, "ok": passou})
    return {"selfcheck": "ok" if ok_total else "failed", "casos": resultados,
            "n_casos": len(casos), "n_ok": sum(1 for r in resultados if r["ok"])}


def main(argv):
    if "--selfcheck" in argv:
        print(json.dumps(selfcheck(), ensure_ascii=False))
        return 0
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
    session_id = data.get("sessionID") or data.get("session_id") or "unknown"
    achados = detectar(prompt or "")
    if achados:
        registrar(achados, session_id)
    r = {
        "rito_guard": {
            "acionado": bool(achados),
            "ritos": [{"skill": s, "diretiva": d} for s, d, _ in achados],
        },
        "sessionID": session_id,
    }
    print(json.dumps(r, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
