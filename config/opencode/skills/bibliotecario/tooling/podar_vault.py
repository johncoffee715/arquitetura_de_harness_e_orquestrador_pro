#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""podar_vault.py — poda HITL: SÓ PROPÕE candidatos, NUNCA deleta.

FORJA R10 onda 2, sub-feature 4 (ranking R10; fonte gm-hyunklF0Xps.md D1 —
"processar é triagem com destruição", mas em casa o ciclo era 100% aditivo:
grep delet|prune|podar nos 9 scripts = 0 hits). O ato de DELETAR é humano —
esta ferramenta não contém NENHUMA primitiva de remoção (o teste do quarteto
grepa o próprio fonte pelas primitivas canônicas de remoção e exige 0 hits).

Candidatos (determinísticos, evidência por item):
  * orfã    — zero backlinks ([[wikilink]] para o stem) E zero menções do stem
              em qualquer index.md do vault;
  * estale  — mtime mais velho que --stale-dias;
  * ruido   — frontmatter tags contendo rascunho/draft/scratch/ruido.
  CANDIDATO = orfã AND (estale OR ruido). Hits no Qdrant não são medíveis sem
  log de consulta (declarado honestamente no output).

Saída: JSON tipado no stdout + proposta legível em --saida (default
pending_review/poda-proposta-YYYY-MM-DD.md — convenção HITL do vault), escrita
via vault-io-lock duck-typed (ausente ⇒ escrita direta).

Uso: podar_vault.py [--stale-dias 180] [--max-candidatos 50] [--saida PATH]
Exit: 0 proposta emitida (mesmo com zero candidatos) · 1 erro operacional.
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

VAULT = Path("{{WORKSPACE}}/cerebro com IA")
EXCLUDE_DIRS = {"raw", "events", ".locks", ".obsidian", ".git", "Templates",
                "pipeline", "sessions", "memory", "queue"}  # infra/imutáveis
_RUIDO = re.compile(r"rascunho|draft|scratch|ruido", re.IGNORECASE)
_WIKILINK = re.compile(r"\[\[([^\]|#]+)")
_LOCK_CANDIDATOS = [
    os.environ.get("VAULT_LOCK_PATH"),
    "{{WORKSPACE}}/programas de apoio/opencode/config/opencode/skills/vault-io-lock/vault_lock.py",
    "{{HOME}}/.config/opencode/skills/vault-io-lock/vault_lock.py",
]


def _carregar_lock():
    for cand in _LOCK_CANDIDATOS:
        if not cand:
            continue
        try:
            spec = importlib.util.spec_from_file_location("vault_lock_poda", cand)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                if hasattr(mod, "escrever_bytes"):
                    return mod
        except Exception:
            continue
    return None


def _tags_frontmatter(texto):
    fm = texto.split("---", 2)
    if len(fm) < 3:
        return []
    m = re.search(r"tags\s*:\s*\[(.*?)\]", fm[1], re.IGNORECASE | re.DOTALL)
    if not m:
        m = re.search(r"tags\s*:\s*\n((?:\s*-\s*.+\n?)+)", fm[1], re.IGNORECASE)
        if m:
            return [t.strip("- \n") for t in m.group(1).splitlines() if t.strip()]
        return []
    return [t.strip() for t in m.group(1).split(",") if t.strip()]


def varrer(stale_dias, max_candidatos):
    agora = datetime.datetime.now().timestamp()
    notas = {}           # path -> texto
    for p in VAULT.rglob("*.md"):
        if any(part in EXCLUDE_DIRS for part in p.relative_to(VAULT).parts):
            continue
        try:
            notas[str(p)] = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
    # 1 passe: alvos de wikilink + textos de index.md
    wikilinks = {}       # alvo-casefold -> [paths que citam]
    index_texts = []
    for path, txt in notas.items():
        for m in _WIKILINK.finditer(txt):
            wikilinks.setdefault(m.group(1).strip().casefold(), set()).add(path)
        if os.path.basename(path) == "index.md":
            index_texts.append(txt.casefold())

    candidatos = []
    for path, txt in notas.items():
        p = Path(path)
        stem = p.stem.casefold()
        citantes = wikilinks.get(stem, set())
        citantes = {c for c in citantes if c != path}
        n_index = sum(1 for t in index_texts if stem in t)
        if citantes or n_index:
            continue  # tem rede — não é órfã
        idade = (agora - p.stat().st_mtime) / 86400.0
        tags = _tags_frontmatter(txt)
        ruido = bool(_RUIDO.search(" ".join(tags)))
        estale = idade > stale_dias
        if not (estale or ruido):
            continue
        criterios = ["orfa_registral"]
        just = (f"zero backlinks [[{stem}]] e zero menções em index.md "
                f"(varridos {len(notas)} notas); ")
        if estale:
            criterios.append(f"estale_{int(idade)}d>{stale_dias}d")
            just += f"mtime há {idade:.0f} dias (--stale-dias {stale_dias}); "
        if ruido:
            criterios.append("tags_ruido")
            just += f"tags {tags}; "
        just += ("hits no Qdrant: não medível sem log de consulta (critério "
                 "do ranking declarado não-aplicável). Deletar é decisão do dono.")
        candidatos.append({"path": path, "idade_dias": round(idade, 1),
                           "n_backlinks": len(citantes), "mencoes_index": n_index,
                           "tags": tags, "criterios": criterios,
                           "justificativa": just})
    candidatos.sort(key=lambda c: -c["idade_dias"])
    return candidatos[:max_candidatos], len(notas)


def proposta_md(candidatos, stale_dias, hoje):
    linhas = [f"# Proposta de poda do vault — {hoje} (HITL, R10 #4)", "",
              "**Esta ferramenta NÃO deleta nada.** A deleção é ato humano:",
              "revise, confirme item a item e execute você mesmo (ou despache",
              "ao bibliotecário com o path EXATO). Nada abaixo foi removido.", "",
              f"Critério: órfã registral (zero backlinks + zero index) AND "
              f"(estale >{stale_dias}d OR tags ruido). Fonte: gm-hyunklF0Xps.md D1.", ""]
    for i, c in enumerate(candidatos, 1):
        linhas += [f"## {i}. {Path(c['path']).name}", f"- path: `{c['path']}`",
                   f"- idade: {c['idade_dias']}d · backlinks: {c['n_backlinks']} · "
                   f"index: {c['mencoes_index']}",
                   f"- critérios: {', '.join(c['criterios'])}",
                   f"- justificativa: {c['justificativa']}",
                   f"- [ ] confirmo a deleção (assinatura do dono): ____", ""]
    linhas += ["---", "Gerado por podar_vault.py (FORJA R10 onda 2) — "
               "proposta, nunca execução.", ""]
    return "\n".join(linhas)


def main(argv=None):
    ap = argparse.ArgumentParser(description="poda HITL do vault — só propõe (R10 #4)")
    ap.add_argument("--stale-dias", type=int, default=180)
    ap.add_argument("--max-candidatos", type=int, default=50)
    ap.add_argument("--saida", default=None,
                    help="path da proposta MD (default pending_review/poda-proposta-<data>.md)")
    args = ap.parse_args(argv)
    hoje = datetime.date.today().isoformat()
    saida = Path(args.saida) if args.saida else \
        VAULT / "pending_review" / f"poda-proposta-{hoje}.md"

    candidatos, n_notas = varrer(args.stale_dias, args.max_candidatos)
    md = proposta_md(candidatos, args.stale_dias, hoje)
    lock = _carregar_lock()
    if lock is not None:
        res = lock.escrever_bytes(str(saida), md.encode("utf-8"), origem="podar-vault")
        rota = "vault_lock"
    else:
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(md, encoding="utf-8")
        res, rota = {"sha256": None}, "escrita_direta"

    out = {"acao": "proposta_poda", "deletados": 0,
           "aviso_ao_dono": ("NADA foi deletado — esta ferramenta só propõe; "
                             "a deleção é ato humano (HITL). Zero primitivas de "
                             "remoção no código."),
           "criterios": {"orfã_registral": "zero backlinks + zero index",
                         "estale": f">{args.stale_dias}d de mtime",
                         "ruido": "tags rascunho/draft/scratch/ruido",
                         "qdrant_hits": "não medível sem log de consulta (declarado)"},
           "candidatos": candidatos, "total_candidatos": len(candidatos),
           "notas_varridas": n_notas, "saida": str(saida), "rota_escrita": rota,
           "sha256_proposta": res.get("sha256"), "ts": hoje,
           "exit_status": "ok"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
