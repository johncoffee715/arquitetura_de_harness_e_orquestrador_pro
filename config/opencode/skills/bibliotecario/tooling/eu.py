#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""eu.py — auto-modelo vivo do cérebro-biblioteca-vault (degrau 3 do roadmap senciente).

Roadmap (2026-10-23-roadmap-senciente-autonomo.md, lacuna 2 "AUTO-MODELO VIVO"):
o manifesto/slots é inventário de partes, não um SELF consultável. Esta tool
GERA deterministicamente a nota viva `cerebro com IA/eu.md`:

  L-e PRIMEIRO (auto-limits — o que NÃO consigo hoje):
    - as 6 lacunas do roadmap senciente (parse da nota do cientista)
    - slots mortos no probe do momento
    - modelos que ainda NÃO tenho (fila-fitragem — sem promessa de data)
    - pendências que dependem de gate humano (regex do CONTEXT.md, não curadas)
  Capacidades: tabela de TODOS os slots do manifesto_llm.json + estado do probe
  Compromissos ativos: régua D2 do órgão-motivação + gates da fitragem + 1º
    passos do roadmap
  Como me atualizar: hook do reactor (evento de fecho R113) + CLI manual

Fontes (defaults, todas sob demanda):
  manifesto  = <repo>/modelos LLM/manifesto_llm.json
  fitragem   = <repo>/modelos LLM/filtragem/fila-fitragem.json
  context    = <repo>/CONTEXT.md                (pendências: regex, últimas 400 linhas)
  roadmap    = <vault>/cientista/2026-10-23-roadmap-senciente-autonomo.md
  repo       = dirname(<vault>)

Fonte ausente => seção "dado ausente" honesta (gerar NUNCA inventa — o hook do
reactor depende disso); regua é FAIL-CLOSED: fonte ausente => exit 1.

Régua D3 (pré-registrada R117, commit ddb4a3ad5a): eu.md reflete 100% dos
slots ativos + entradas da fitragem + pendências extraídas, com FRESCURA
(mtime do eu.md >= mtime de cada fonte). Verificável: `eu.py regua`.

USO:
  eu.py gerar [--vault DIR] [--saida FILE] [--repo DIR] [--manifesto P]
              [--fitragem P] [--context P] [--roadmap P] [--sem-probe]
  eu.py regua [--eu FILE] [--repo DIR] [--manifesto P] [--fitragem P]
              [--context P] [--roadmap P]
  eu.py selftest

EXIT: 0 ok · 1 regua refutada/falha · 2 uso. Stdout = 1 JSON.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
VAULT_DEFAULT = Path("{{WORKSPACE}}/cerebro com IA")
REPO_DEFAULT = VAULT_DEFAULT.parent
EU_DEFAULT = VAULT_DEFAULT / "eu.md"
ROADMAP_DEFAULT = VAULT_DEFAULT / "cientista" / \
    "2026-10-23-roadmap-senciente-autonomo.md"
TESTS = HERE / "test_eu.py"
MAULA_MEC = HERE.parent.parent / "maula" / "mecanica.py"   # status da lacuna 1

NOME_MANIFESTO = "manifesto_llm.json"
NOME_FITRAGEM = "fila-fitragem.json"
NOME_CONTEXT = "CONTEXT.md"

# regex pré-registrada de pendências (régua D3) — datas com tag + keyword
PEND_LINHA = re.compile(r"^- (\d{4}-\d{2}-\d{2}) \[([^\]]+)\] (.*)$")
PEND_KW = re.compile(r"(?i)\bpend")           # pendente/pendência/pendencias...
PEND_NEG = re.compile(r"(?i)(sem\s+pend|nenhuma\s+pend|zero\s+pend)")
PEND_JANELA_LINHAS = 400
PEND_CAP = 15
LACUNA_RE = re.compile(r"^(\d+)\. \*\*(.+?)\*\* — (.+?) 1[ºo] passo: (.+?)\s*$")
PROBE_TIMEOUT = 0.3


def _iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="microseconds")


def _sha12(p: Path) -> str:
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]
    except OSError:
        return "ausente"


def _sanear(x) -> str:
    s = str(x).replace("\r", " ").replace("\n", " | ").replace("\t", " ")
    s = "".join(ch for ch in s if ord(ch) >= 32)
    return re.sub(r"\s+", " ", s).strip()[:160]


# ── extração determinística das fontes (gerar e regua usam AS MESMAS) ────────

def _carregar_json(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")), True
    except (OSError, json.JSONDecodeError):
        return None, False


def extrair_slots(manifesto: Path) -> list:
    """-> [{porta, modelo, device, quant, ctx}] do manifesto (ordem estável)."""
    m, ok = _carregar_json(manifesto)
    if not ok:
        return []
    out = []
    for mod in m.get("models", []):
        fi = mod.get("fisica_inferencia") or {}
        porta = mod.get("slot_port")
        out.append({"porta": porta,
                    "modelo": _sanear(mod.get("model_id", "?")),
                    "device": _sanear(mod.get("device", "?")),
                    "quant": _sanear(fi.get("quantizacao", "?")),
                    "ctx": fi.get("ctx_ativo", "?")})
    # ordena: portas numéricas primeiro, depois None, depois strings
    def _sort_key(s):
        p = s["porta"]
        if isinstance(p, int):
            return (0, p)
        if p is None:
            return (1, 0)
        return (2, str(p))
    out.sort(key=_sort_key)
    return out


def extrair_stack(manifesto: Path) -> dict:
    m, ok = _carregar_json(manifesto)
    if not ok:
        return {}
    return m.get("stack_atual") or {}


def extrair_fitragem(fitragem: Path) -> list:
    """-> [{nome, papel, gates, ate}] — modelos que AINDA NÃO temos."""
    f, ok = _carregar_json(fitragem)
    if not ok:
        return []
    out = []
    for nome, d in sorted((f.get("models") or {}).items()):
        if not isinstance(d, dict):
            continue
        out.append({"nome": _sanear(nome),
                    "papel": _sanear(d.get("papel_alvo", "?")),
                    "gates": _sanear(d.get("gate_promocao", "?")),
                    "ate": _sanear(d.get("nao_promovida_ate", "?"))})
    return out


def extrair_pendencias(context: Path) -> list:
    """-> [{data, tag, texto, marker}] — regex pré-registrada, últimas 400
    linhas, cap 15 (as mais recentes), SEM negações ("sem pendência" não é
    pendência). Lista NÃO CURADA — fechamento pertence ao GM/dono."""
    try:
        linhas = Path(context).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    achadas = []
    for ln in linhas[-PEND_JANELA_LINHAS:]:
        m = PEND_LINHA.match(ln.strip())
        if not m or not PEND_KW.search(ln) or PEND_NEG.search(ln):
            continue
        data, tag, texto = m.group(1), _sanear(m.group(2)), _sanear(m.group(3))
        achadas.append({"data": data, "tag": tag, "texto": texto,
                        "marker": f"- {data} [{tag}] {texto}"})
    return achadas[-PEND_CAP:]


def extrair_lacunas(roadmap: Path) -> list:
    """-> [{n, nome, problema, passo}] — as 6 lacunas numeradas em negrito."""
    try:
        linhas = Path(roadmap).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in linhas:
        m = LACUNA_RE.match(ln.strip())
        if m:
            out.append({"n": int(m.group(1)), "nome": _sanear(m.group(2)),
                        "problema": _sanear(m.group(3)),
                        "passo": _sanear(m.group(4))})
    return out


def _probe(porta, timeout=PROBE_TIMEOUT) -> str:
    try:
        with socket.create_connection(("127.0.0.1", int(porta)), timeout=timeout):
            return "VIVO"
    except (OSError, ValueError, TypeError):
        return "MORTO"


# ── geração da nota viva ─────────────────────────────────────────────────────

def gerar(saida: Path, repo: Path, vault: Path, manifesto: Path, fitragem: Path,
          context: Path, roadmap: Path, sem_probe: bool) -> dict:
    hhmm = _iso()[11:16]
    fontes = [(NOME_MANIFESTO, manifesto), (NOME_FITRAGEM, fitragem),
              (NOME_CONTEXT, context), ("roadmap-senciente", roadmap)]
    presentes = {nome: p.exists() for nome, p in fontes}

    slots = extrair_slots(manifesto)
    stack = extrair_stack(manifesto)
    fitr = extrair_fitragem(fitragem)
    pend = extrair_pendencias(context)
    lac = extrair_lacunas(roadmap)

    estados = {s["porta"]: ("NAO_PROBED" if sem_probe else _probe(s["porta"]))
               for s in slots}
    vivos = sum(1 for e in estados.values() if e == "VIVO")
    mortos = sum(1 for e in estados.values() if e == "MORTO")

    def status_lacuna(n: int) -> str:
        if n == 1:
            return ("FECHANDO — órgão maula ativo (degrau 2, forja 2026-10-23)"
                    if MAULA_MEC.exists() else "ABERTA")
        if n == 2:
            return "FECHANDO — esta nota viva (degrau 3, forja 2026-10-23)"
        return "ABERTA"

    L = []
    L.append("---")
    L.append("setor: raiz-vault")
    L.append("tipo: eu-auto-modelo")
    L.append(f"data: {_iso()[:10]}")
    L.append(f"gerado_em: {_iso()}")
    L.append("gerador: skills/bibliotecario/tooling/eu.py (degrau 3 do roadmap senciente)")
    L.append("fontes: " + " · ".join(f"{nome} sha:{_sha12(p)}" for nome, p in fontes))
    L.append("atualizado_por: hook do vault-reactor a cada evento de fecho (commits R113) · CLI manual")
    L.append("---")
    L.append("")
    L.append("# EU — auto-modelo vivo do cérebro-biblioteca-vault")
    L.append("")
    L.append("> Nota REGENERADA deterministicamente (fontes no frontmatter, R116:"
             " vault = entendimento revisável). Não editar à mão — a próxima"
             " geração sobrescreve. L-e em primeira classe: o que NÃO consigo"
             " vem ANTES do que consigo.")
    L.append("")
    # ── L-e PRIMEIRO ──
    L.append("## L-e — o que eu NÃO consigo hoje (auto-limites)")
    L.append("")
    if lac:
        L.append("### As lacunas do roadmap senciente (fonte: cientista/2026-10-23)")
        for item in lac:
            L.append(f"{item['n']}. **{item['nome']}** — [{status_lacuna(item['n'])}]"
                     f" {item['problema']} · 1º passo: {item['passo']}")
    else:
        L.append(f"### Fonte ausente: roadmap-senciente (dado ausente — nada inventado)")
    L.append("")
    L.append(f"### Slots mortos no probe ({'sem probe' if sem_probe else hhmm})")
    mortos_linha = [f"porta {s['porta']} ({s['modelo']}) MORTO — subir/restart é"
                    f" gate do dono" for s in slots if estados[s["porta"]] == "MORTO"]
    L += [f"- {x}" for x in mortos_linha] or ["- nenhum slot morto no probe"
            + (" (não sondado — --sem-probe)" if sem_probe else "")]
    L.append("")
    L.append("### Modelos que ainda NÃO tenho (fila-fitragem — SEM PROMESSA DE DATA)")
    if fitr:
        for f in fitr:
            L.append(f"- `{f['nome']}` — papel: {f['papel']} · gates: {f['gates']}"
                     f" · não promovida até: {f['ate']}")
    else:
        msg_fit = ("0 entradas" if presentes[NOME_FITRAGEM]
                   else "dado ausente (fonte não encontrada)")
        L.append(f"- fila-fitragem: {msg_fit}")
    L.append("")
    L.append("### Pendências que dependem de gate humano (CONTEXT.md — regex, não curadas)")
    L.append(f"<!-- regra pré-registrada: últimas {PEND_JANELA_LINHAS} linhas,"
             f" keyword pend*, sem negações, cap {PEND_CAP}; fechamento pertence ao GM/dono -->")
    if pend:
        for pnd in pend:
            L.append(f"- {pnd['marker']}")
    else:
        L.append("- nenhuma pendência extraída (fonte ausente ou sem matches)")
    L.append("")
    # ── Capacidades ──
    L.append(f"## Capacidades — o que eu consigo HOJE (slots do manifesto,"
             f" {'sem probe' if sem_probe else 'probe ' + hhmm})")
    L.append("")
    if slots:
        L.append("| porta | modelo | device | quant | ctx | estado |")
        L.append("|---|---|---|---|---|---|")
        for s in slots:
            L.append(f"| {s['porta']} | {s['modelo']} | {s['device']}"
                     f" | {s['quant']} | {s['ctx']} | {estados[s['porta']]} |")
        L.append("")
    else:
        L.append(f"### Fonte ausente: {NOME_MANIFESTO} (dado ausente — nada inventado)")
        L.append("")
    if stack:
        L.append(f"- manifesto stack_atual: total_slots {stack.get('total_slots', '?')}"
                 f" · cpu_slots {stack.get('cpu_slots', [])}")
        if stack.get("nota_forja"):
            L.append(f"- nota da malha: {_sanear(stack['nota_forja'])}")
        if stack.get("gpu"):
            L.append(f"- gpu (verbatim): {_sanear(stack['gpu'])}")
    L.append("")
    # ── Compromissos ──
    L.append("## Compromissos ativos")
    L.append("")
    L.append("- Régua D2 (órgão-motivação): janela de 7 dias desde a 1ª publicação"
             " de GOAL_ENDOGENO → ≥5 goals, zero ações — verificador:"
             " `python3 skills/maula/mecanica.py regua --dias 7`"
             " (pré-registro: cientista/2026-10-23-regua-senciente-degraus-2-3.md)")
    if fitr:
        L.append(f"- Canonização da fila-fitragem: {len(fitr)} modelo(s) com gates"
                 " nomeados (sem promessa de data)")
    if lac:
        L.append("- Roadmap senciente — 1º passos assumidos:")
        for item in lac:
            L.append(f"  {item['n']}. {item['nome']}: {item['passo']}")
    L.append("")
    # ── Como me atualizar ──
    L.append("## Como me atualizar")
    L.append("")
    L.append("- Automático: hook do vault-reactor a cada evento de fecho (commits")
    L.append("  R113) — regenera via bibliotecario/tooling/eu.py (duck-typed:"
             " falha registrada, nunca bloqueia o dreno da espinha).")
    L.append("- Manual: `python3 skills/bibliotecario/tooling/eu.py gerar`")
    L.append("- Verificação (régua D3): `python3 skills/bibliotecario/tooling/eu.py"
             " regua` → cobertura 100% dos slots + fitragem + pendências +"
             " frescura (exit 1 = refutada, itens nomeados).")
    L.append("")

    texto = "\n".join(L) + "\n"
    saida = Path(saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(saida.parent), prefix=".eu-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(texto)
        os.replace(tmp, str(saida))
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return {"acao": "eu_gerar", "exit_status": "ok", "eu_md": str(saida),
            "slots_total": len(slots), "slots_vivos": vivos,
            "slots_mortos": mortos, "fitragem": len(fitr),
            "pendencias": len(pend), "lacunas": len(lac),
            "sha12": _sha12(saida), "erro": None}


# ── régua D3 (fail-closed, itens nomeados) ──────────────────────────────────

def regua(eu_path: Path, repo: Path, manifesto: Path, fitragem: Path,
          context: Path, roadmap: Path) -> tuple[dict, int]:
    faltantes = []
    eu = Path(eu_path)
    if not eu.exists():
        faltantes.append(f"eu_md_ausente:{eu}")
        txt = ""
    else:
        txt = eu.read_text(encoding="utf-8")

    fontes = {NOME_MANIFESTO: manifesto, NOME_FITRAGEM: fitragem,
              NOME_CONTEXT: context, "roadmap-senciente": roadmap}
    for nome, p in fontes.items():
        if not Path(p).exists():
            faltantes.append(f"fonte_ausente:{nome}")

    slots = extrair_slots(manifesto)
    n_slots = sum(1 for s in slots if f"| {s['porta']} |" in txt)
    for s in slots:
        if f"| {s['porta']} |" not in txt:
            faltantes.append(f"slot_faltando:{s['porta']}")

    fitr = extrair_fitragem(fitragem)
    for f in fitr:
        if f"`{f['nome']}`" not in txt:
            faltantes.append(f"fitragem_faltando:{f['nome']}")

    pend = extrair_pendencias(context)
    for pnd in pend:
        if pnd["marker"] not in txt:
            faltantes.append(f"pendencia_faltando:{pnd['tag']}")

    lac = extrair_lacunas(roadmap)
    for item in lac:
        if item["nome"] not in txt:
            faltantes.append(f"lacuna_faltando:{item['nome']}")

    fresco = True
    if eu.exists():
        m_eu = eu.stat().st_mtime
        for nome, p in fontes.items():
            if Path(p).exists() and Path(p).stat().st_mtime > m_eu + 0.001:
                fresco = False
                faltantes.append(f"stale:{nome}")

    cob = f"{n_slots}/{len(slots)}" if slots else "0/0"
    cob_f = f"{sum(1 for f in fitr if f'`' + f['nome'] + '`' in txt)}/{len(fitr)}" \
        if fitr else "0/0"
    cob_p = f"{sum(1 for p in pend if p['marker'] in txt)}/{len(pend)}" \
        if pend else "0/0"
    passa = (not faltantes) and bool(slots)
    out = {"acao": "eu_regua", "exit_status": "ok" if passa else "failed",
           "cobertura_slots": cob, "frac": round(n_slots / len(slots), 4)
           if slots else 0.0,
           "fitragem_cobertas": cob_f, "pendencias_cobertas": cob_p,
           "lacunas": len(lac), "fresco": fresco, "faltantes": faltantes,
           "passa": passa, "erro": None}
    return out, (0 if passa else 1)


# ── CLI ──────────────────────────────────────────────────────────────────────

def main(argv=None):
    ap = argparse.ArgumentParser(prog="eu", description="auto-modelo vivo eu.md")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_g = sub.add_parser("gerar", help="regenera a nota viva eu.md")
    p_g.add_argument("--vault", default=str(VAULT_DEFAULT))
    p_g.add_argument("--repo", default=None)
    p_g.add_argument("--saida", default=None)
    p_g.add_argument("--manifesto", default=None)
    p_g.add_argument("--fitragem", default=None)
    p_g.add_argument("--context", default=None)
    p_g.add_argument("--roadmap", default=None)
    p_g.add_argument("--sem-probe", action="store_true",
                     help="não sondar portas (determinismo/testes)")
    p_r = sub.add_parser("regua", help="cruzamento 100% slots+fitragem+pendências")
    p_r.add_argument("--vault", default=str(VAULT_DEFAULT))
    p_r.add_argument("--repo", default=None)
    p_r.add_argument("--eu", default=None)
    p_r.add_argument("--manifesto", default=None)
    p_r.add_argument("--fitragem", default=None)
    p_r.add_argument("--context", default=None)
    p_r.add_argument("--roadmap", default=None)
    sub.add_parser("selftest", help="roda test_eu.py")
    args = ap.parse_args(argv)

    if args.cmd == "selftest":
        return subprocess.run([sys.executable, str(TESTS)], timeout=300).returncode

    vault = Path(args.vault)
    repo = Path(args.repo) if args.repo else vault.parent
    man = Path(args.manifesto) if args.manifesto else repo / "modelos LLM" / NOME_MANIFESTO
    fit = Path(args.fitragem) if args.fitragem else repo / "modelos LLM" / "filtragem" / NOME_FITRAGEM
    ctx = Path(args.context) if args.context else repo / NOME_CONTEXT
    rmp = Path(args.roadmap) if args.roadmap else ROADMAP_DEFAULT

    if args.cmd == "gerar":
        try:
            out = gerar(Path(args.saida) if args.saida else vault / "eu.md",
                        repo, vault, man, fit, ctx, rmp, args.sem_probe)
            rc = 0
        except OSError as e:
            out = {"acao": "eu_gerar", "exit_status": "failed", "erro": str(e)}
            rc = 1
    else:
        out, rc = regua(Path(args.eu) if args.eu else vault / "eu.md",
                        repo, man, fit, ctx, rmp)
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
