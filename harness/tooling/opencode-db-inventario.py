#!/usr/bin/env python3
"""Inventario de sessoes do opencode.db — o suco extraivel ANTES de podar.

O rito do Gari roda em sessao VIVA (evidencia fresca). Para sessoes antigas o que
sobe da base e metadado: titulo, data, volume de mensagens, custo, tokens e modelo.
Isso e juice de verdade — nao e o jogo todo, mas e o indice que sobrevive.
"""
from __future__ import annotations

import sqlite3
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

DB = Path.home() / ".local/share/opencode/opencode.db"
TZ = timezone(timedelta(hours=-3))


def model_nome(bruto: str | None) -> str:
    """A coluna `model` guarda um JSON {"id":..,"providerID":..}; o que importa ler."""
    if not bruto:
        return "?"
    try:
        d = json.loads(bruto)
        return str(d.get("id", "?"))[:26]
    except (ValueError, TypeError):
        return str(bruto)[:26]


def main() -> int:
    out = sys.argv[1] if len(sys.argv) > 1 else "-"
    if not DB.exists():
        print(f"{DB} nao encontrado", file=sys.stderr)
        return 1
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)

    linhas = ["# Inventario de sessoes do opencode — antes da poda", ""]
    linhas += [
        "Metadados extraidos da base (titulo, data, volume, custo, tokens, modelo).",
        "O rito completo do Gari exige sessao viva; para sessoes ja encerradas o que",
        "sobe e este indice. As perolas de verdade estao em",
        "`cerebro com IA/decisoes/*-sessao-encerrada.md` e `cerebro com IA/aprendizados/`.",
        "",
        "| Data | Sessão |_msgs_ | Modelo | Tokens in/out | Custo | Título |",
        "|---|---|---|---|---|---|---|",
    ]
    tot_msgs = tot_in = tot_out = 0
    custo = 0.0
    sessoes = list(c.execute(
        "select id, title, time_created, cost, tokens_input, tokens_output, model"
        " from session order by time_created desc"
    ))
    for sid, title, ts, cst, tin, tout, model in sessoes:
        n = c.execute("select count(*) from session_message where session_id=?", (sid,)).fetchone()[0]
        data = datetime.fromtimestamp(ts / 1000, TZ).strftime("%Y-%m-%d") if ts else "?"
        tot_msgs += n
        tot_in += tin or 0
        tot_out += tout or 0
        custo += cst or 0.0
        tit = (title or "").replace("|", "/").replace("\n", " ")[:60]
        linhas.append(f"| {data} | `{sid[:22]}` | {n} | {model_nome(model)} | "
                      f"{(tin or 0)//1000}k/{(tout or 0)//1000}k | ${cst or 0:.4f} | {tit} |")
    linhas += [
        "",
        f"**Total:** {len(sessoes)} sessões · {tot_msgs} mensagens · "
        f"{tot_in/1e6:.1f}M tokens in · {tot_out/1e6:.1f}M tokens out · ${custo:.2f}",
    ]
    texto = "\n".join(linhas) + "\n"
    if out == "-":
        sys.stdout.write(texto)
    else:
        Path(out).write_text(texto, encoding="utf-8")
        print(f"  {len(sessoes)} sessoes -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
