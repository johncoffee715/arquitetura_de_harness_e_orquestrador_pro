#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""prd-ticket-acceptance-mapper - matriz deterministica ticket<->criterio de aceitacao.

GAP que fecha (c-meth.json 2026-09-30, video alpdj8zvtnE):
  catalogo TEM onp-spec-driven/spec-kit/openspec/bmad-method (loop spec-driven,
  change folders, agile), mas NENHUM cobre a matriz ticket<->criterio-de-aceite
  como artefato obrigatorio (delta 2026-09-30-cmeth-ticket-criterio-map [L-e]:
  "cada ticket consegue mapear para um criterio de aceite especifico, validando
  sempre de olho no PRD"; trecho: "cada ticket consegue mapear para um criterio
  de aceite especifico"). Alimenta planejador-f23 (F2/F3): "todo criterio tem
  ticket => ticket tem teste cobrindo criterio".

PARSING DETERMINISTICO, NAO LLM: regex sobre marcadores de nomenclatura fixa.
  - criterio: AC[-# ]n  (ex: "AC-1", "AC #2", "[AC-3]")
  - ticket:   T-n       (ex: "T-1", "[T-2]")
  - mapeamento: linha que contem T-n E AC-m vincula ticket->criterio
    (ex: "T-1 cobre AC-1, AC-2" ou "| T-1 | AC-1 |").

Fail-closed: PRD sem nenhum marcador claro (zero AC e zero T) => exit 2 com
  motivo "sem marcadores nomenclatura fixa" (nunca inventa matriz do nada).

Exit codes:
  0 = cobertura total (todo criterio tem ticket E todo ticket tem criterio)
  2 = invariante quebrado (sem marcadores | criterio_sem_ticket | ticket_sem_criterio)
  3 = saida JSON invalida (self-check; nunca deve acontecer - defensivo)

Stdlib pura. Sem dependencia externa. Sem rede. Sem LLM.
Uso:
  mecanica.py --prd <arquivo.md>   # parseia PRD markdown, imprime JSON tabular
  mecanica.py --smoke              # fixture embutida (cobertura total, exit 0)
"""
from __future__ import annotations

import argparse
import json
import re
import sys

# =============================================================================
# 1. Marcadores de nomenclatura fixa (fail-closed fora deles)
# =============================================================================
# AC[-# ]n: "AC-1", "AC 1", "AC#1", "AC #02", "[AC-3]" (case-insensitive).
_RE_AC = re.compile(r"AC\s*[#\-]?\s*0*(\d+)", re.IGNORECASE)
# T-n: "T-1", "[T-02]", "t-3" (case-insensitive; \b evita casar "AT-1").
_RE_TICKET = re.compile(r"\bT\s*-\s*0*(\d+)\b", re.IGNORECASE)

SEM_MARCADORES = "sem marcadores nomenclatura fixa"

CHAVES_SAIDA = (
    "veredito",
    "motivo",
    "criterios",
    "tickets",
    "matriz",
    "criterio_sem_ticket",
    "ticket_sem_criterio",
)


# =============================================================================
# 2. Parsing deterministico
# =============================================================================
def parse_prd(texto: str) -> dict:
    """Extrai criterios (AC-n), tickets (T-n) e monta a matriz ticket->criterios.

    Mapeamento: qualquer linha contendo >=1 ticket E >=1 criterio vincula
    cada ticket da linha a cada criterio da linha (vale p/ checkbox, tabela
    markdown, lista "T-1 cobre AC-1, AC-2", link "[T-1](#ac-1)" etc.).
    """
    criterios: dict[str, str] = {}   # AC-n -> texto da primeira linha onde aparece
    tickets: dict[str, str] = {}     # T-n  -> texto da primeira linha onde aparece
    vinculos: dict[str, set[str]] = {}

    for linha_raw in texto.splitlines():
        linha = linha_raw.strip()
        if not linha:
            continue
        acs = [f"AC-{m.group(1)}" for m in _RE_AC.finditer(linha)]
        tks = [f"T-{m.group(1)}" for m in _RE_TICKET.finditer(linha)]
        for ac in acs:
            criterios.setdefault(ac, linha[:200])
        for tk in tks:
            tickets.setdefault(tk, linha[:200])
            vinculos.setdefault(tk, set())
        for tk in tks:
            for ac in acs:
                vinculos[tk].add(ac)

    criterio_sem_ticket = sorted(
        [ac for ac in criterios if not any(ac in v for v in vinculos.values())],
        key=lambda x: int(x.split("-")[1]),
    )
    ticket_sem_criterio = sorted(
        [tk for tk in tickets if not vinculos.get(tk)],
        key=lambda x: int(x.split("-")[1]),
    )
    matriz = [
        {"ticket": tk, "criterios": sorted(vinculos[tk], key=lambda x: int(x.split("-")[1]))}
        for tk in sorted(tickets, key=lambda x: int(x.split("-")[1]))
    ]

    if not criterios and not tickets:
        return {
            "veredito": "GAP",
            "motivo": SEM_MARCADORES,
            "criterios": [],
            "tickets": [],
            "matriz": [],
            "criterio_sem_ticket": [],
            "ticket_sem_criterio": [],
        }

    if criterio_sem_ticket or ticket_sem_criterio:
        partes = []
        if criterio_sem_ticket:
            partes.append("criterio sem ticket: " + ", ".join(criterio_sem_ticket))
        if ticket_sem_criterio:
            partes.append("ticket sem criterio: " + ", ".join(ticket_sem_criterio))
        return {
            "veredito": "GAP",
            "motivo": "; ".join(partes),
            "criterios": sorted(criterios, key=lambda x: int(x.split("-")[1])),
            "tickets": sorted(tickets, key=lambda x: int(x.split("-")[1])),
            "matriz": matriz,
            "criterio_sem_ticket": criterio_sem_ticket,
            "ticket_sem_criterio": ticket_sem_criterio,
        }

    return {
        "veredito": "OK",
        "motivo": (
            f"cobertura total: {len(criterios)} criterios x {len(tickets)} tickets, "
            "1-ticket-1-PR liberado"
        ),
        "criterios": sorted(criterios, key=lambda x: int(x.split("-")[1])),
        "tickets": sorted(tickets, key=lambda x: int(x.split("-")[1])),
        "matriz": matriz,
        "criterio_sem_ticket": [],
        "ticket_sem_criterio": [],
    }


# =============================================================================
# 3. Self-check fail-closed (saida fora do contrato => exit 3)
# =============================================================================
def self_check(saida: dict) -> str | None:
    """Retorna descricao do problema ou None se a saida casa com o contrato."""
    if not isinstance(saida, dict):
        return "saida nao e objeto"
    for chave in CHAVES_SAIDA:
        if chave not in saida:
            return f"chave ausente: {chave}"
    if saida["veredito"] not in ("OK", "GAP"):
        return "veredito fora do enum OK|GAP"
    for chave in ("criterios", "tickets", "matriz", "criterio_sem_ticket", "ticket_sem_criterio"):
        if not isinstance(saida[chave], list):
            return f"campo nao-lista: {chave}"
    try:
        json.dumps(saida, ensure_ascii=True)
    except (TypeError, ValueError) as exc:
        return f"JSON nao-serializavel: {exc}"
    return None


def emitir(saida: dict) -> int:
    """Imprime JSON (ensure_ascii=True: casa com schema.gbnf) e retorna exit code."""
    problema = self_check(saida)
    if problema is not None:
        sys.stdout.write(json.dumps({"erro": problema}, ensure_ascii=True))
        return 3
    sys.stdout.write(json.dumps(saida, ensure_ascii=True, indent=2))
    sys.stdout.write("\n")
    return 0 if saida["veredito"] == "OK" else 2


# =============================================================================
# 4. Fixture embutida (smoke: cobertura total deterministica)
# =============================================================================
FIXTURE_SMOKE = """\
# PRD: player de video via Cloudflare

## Problema
Usuarios nao conseguem assistir aulas no mobile.

## Solucao
- Player embarcado com retomada de posicao.

## Constraints
- Player sera via Cloudflare (convenio, inegociavel).

## Criterios de aceite
- [ ] AC-1: video carrega em <3s no 4G.
- [ ] AC-2: retomada de posicao apos fechar o app.
- [ ] AC-3: legenda sincronizada PT-BR.

## Tickets
- T-1 cobre AC-1: loader + preload Cloudflare.
- T-2 cobre AC-2: persistir posicao local.
- T-3 cobre AC-3: trilha de legenda PT-BR.
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="matriz ticket<->criterio de aceitacao do PRD")
    ap.add_argument("--prd", help="arquivo PRD markdown a parsear")
    ap.add_argument("--smoke", action="store_true", help="fixture embutida (cobertura total)")
    args = ap.parse_args(argv)

    if args.smoke:
        return emitir(parse_prd(FIXTURE_SMOKE))
    if not args.prd:
        ap.error("--prd <arquivo.md> ou --smoke")
    try:
        with open(args.prd, encoding="utf-8") as fh:
            texto = fh.read()
    except OSError as exc:
        sys.stdout.write(json.dumps({"erro": f"leitura: {exc}"}, ensure_ascii=True))
        return 2
    return emitir(parse_prd(texto))


if __name__ == "__main__":
    sys.exit(main())
