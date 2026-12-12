#!/usr/bin/env python3
"""orcamento-sistema.py — mede o INPUT DE SISTEMA REAL (R110 ampliaca).

POR QUE EXISTE: o R110 original media UM ARQUIVO POR INVOCACAO e a casa passou anos
declarando "1-shot < 5k" com base em gran-mestre.md + AGENTS.md. Isso e MENTIRA
UTIL: o input real de cada sessao tem tres partes, e so uma delas era medida.

  1. constitution  — AGENTS.md + corpo do system prompt do agente
  2. catalogo      — descricao de TODAS as skills injetadas a cada sessao
  3. ferramentas   — o catalogo de tools do host (Code Mode etc.)

Este script mede 1 e 2 (o que a casa controla). O 3 depende do host e e DECLARADO,
nunca estimado em silencio.

Stdlib pura. Zero LLM. Saida 1 linha JSON auto-gateada (R85/R91).

Uso:
  python3 orcamento-sistema.py
  python3 orcamento-sistema.py --teto-catalogo 8000
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent  # .../config/opencode
NOME_CAMPO = re.compile(r"^(\w+):\s*(.*?)(?=^\w+:|\Z)", re.S | re.M)


def frontmatter(txt: str) -> str:
    m = re.match(r"^---\n(.*?)\n---", txt, re.S)
    return m.group(1) if m else ""


def campo(fm: str, chave: str) -> str:
    m = NOME_CAMPO.search(fm)
    # re busca por ancora de linha
    mm = re.search(rf"^{re.escape(chave)}:\s*(.*?)(?=^\w[\w-]*:|\Z)", fm, re.S | re.M)
    return " ".join(mm.group(1).split()) if mm else (m.group(2) if False else "")


def medir_constitution() -> dict:
    partes = {}
    total = 0
    for rel in ("AGENTS.md", "agent/gran-mestre.md", "agent/aprendiz.md", "agent/cientista.md"):
        p = RAIZ / rel
        if p.exists():
            txt = p.read_text(encoding="utf-8", errors="replace")
            # o frontmatter (permission/model/tools) NAO vai no prompt como texto:
            # e metadata do harness. O que vai e o corpo.
            corpo = txt
            if txt.startswith("---"):
                m = re.match(r"^---\n.*?\n---\n?", txt, re.S)
                if m:
                    corpo = txt[m.end():]
            partes[rel] = len(corpo)
            total += len(corpo)
    return {"chars": total, "partes": partes}


def medir_catalogo() -> dict:
    skills = RAIZ / "skills"
    if not skills.is_dir():
        return {"chars": 0, "skills": 0, "maiores": []}
    linhas, maiores = 0, []
    total = 0
    for d in sorted(skills.iterdir()):
        sm = d / "SKILL.md"
        if not d.is_dir() or not sm.exists():
            continue
        txt = sm.read_text(encoding="utf-8", errors="replace")
        fm = frontmatter(txt)
        nome = campo(fm, "name") or d.name
        desc = campo(fm, "description")
        # o host injeta id + name + description; ~20 chars de overhead por entrada
        custo = len(d.name) + len(nome) + len(desc) + 20
        total += custo
        linhas += 1
        maiores.append({"skill": d.name, "chars": custo, "desc": len(desc)})
    maiores.sort(key=lambda x: -x["chars"])
    return {"chars": total, "skills": linhas, "maiores": maiores[:10]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--teto-catalogo", type=int, default=8000)
    args = ap.parse_args()

    const = medir_constitution()
    cat = medir_catalogo()
    # PARTE 3: o host. Nao estimamos — declaramos.
    ferramentas = None

    dentro_const = const["chars"] <= 5000
    dentro_cat = cat["chars"] <= args.teto_catalogo
    total = const["chars"] + cat["chars"]

    veredito = "PASS" if (dentro_const and dentro_cat) else "FAIL"
    out = {
        "exit_status": "ok",
        "veredito": veredito,
        "constitution_chars": const["chars"],
        "constitution_dentro_5k": dentro_const,
        "catalogo_chars": cat["chars"],
        "catalogo_skills": cat["skills"],
        "catalogo_teto": args.teto_catalogo,
        "catalogo_dentro_teto": dentro_cat,
        "total_controlavel_chars": total,
        "ferramentas_host_chars": ferramentas,
        "maiores": cat["maiores"][:5],
        "motivo": ("PARTE 3 (ferramentas do host) NAO e medida aqui: depende do host e "
                   "nao da casa. Este numero e o que a casa CONTROLA, nao o system "
                   "context inteiro — medir so isto e o erro que produziu '1-shot "
                   "<5k' sem lastro."),
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0 if veredito == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())