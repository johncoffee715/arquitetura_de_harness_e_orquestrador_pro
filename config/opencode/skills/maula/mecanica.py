#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""maula — órgão-motivação (degrau 2 do roadmap senciente): drive endógeno.

Roadmap (2026-10-23-roadmap-senciente-autonomo.md, lacuna 1): "nada acorda e
trabalha sozinho". Este órgão é o batimento: 1 goal/dia gerado da espinha de
eventos de ONTEM por regras determinísticas PRÉ-REGISTRADAS (gabarito.json +
cientista/2026-10-23-regua-senciente-degraus-2-3.md, commit ddb4a3ad5a):

  prioridade fixa:
    1. FOME        — inbox_md + delta_eventos_ontem >= 1
                     => "triar/promover deltas pendentes" (proposta)
    2. MANUTENCAO  — espinha de ontem ausente/vazia
                     => "auditar emitters da espinha" (proposta)
    3. CURIOSIDADE — fila vazia (nada acionável, fome zerada)
                     => "explorar lacuna N/6 do roadmap senciente"
                     (N = toordinal(data) % 6 — rotação determinística)

DECISÃO = PROPOSTA, NUNCA AÇÃO (doutrina decisao-continua): o único efeito no
mundo é 1 evento tipo GOAL_ENDOGENO na espinha, payload formato agenda.py do
secretário (R98/R106: id/descricao/quando/criada_em/feita) +
acao="proposta_nunca_acao". Não há caminho executável NESTE código — a régua
D2 audita isso por construção.

Idempotente por dia: goal já publicado hoje (origem maula) => skip, zero
evento novo. Telemetria duck-typed (R8): event-spine emit → vault-io-lock →
append direto COM AVISO.

USO:
  python3 mecanica.py heartbeat [--data YYYY-MM-DD] [--vault DIR]
  python3 mecanica.py regua    [--dias N] [--data YYYY-MM-DD] [--vault DIR]
  python3 mecanica.py selftest

EXIT: 0 ok · 1 regua refutada (ação executada OU janela fechada sem >=5 goals)
· 2 uso · 3 saída fora do schema.gbnf (self-gate, nada publicado a mais).
Stdout = 1 JSON validado contra schema.gbnf (compilador IMPORTADO de
h3-cost-gate, R2; compilador ausente => stdlib segue sozinha).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parent
SKILLS = BASE.parent
VAULT_DEFAULT = Path("{{WORKSPACE}}/cerebro com IA")
SCHEMA_GBNF = BASE / "schema.gbnf"
GABARITO = BASE / "gabarito.json"
GBNF_COMPILADOR = SKILLS / "h3-cost-gate" / "mecanica.py"   # R2: único global
EVENT_SPINE = SKILLS / "event-spine" / "mecanica.py"        # R8: espinha
VLOCK = SKILLS / "vault-io-lock" / "vault_lock.py"          # R8: coerência
TESTS = BASE / "tests" / "test_maula.py"

ORIGEM = "maula"
TIPO_GOAL = "GOAL_ENDOGENO"
ACA = "proposta_nunca_acao"
REGRAS_REF = "maula/gabarito.json v1.0.0 (pré-registrado 2026-10-23, commit ddb4a3ad5a)"
REGUA_MIN_GOALS = 5          # régua D2: >=5 goals na janela de 7 dias
REGUA_JANELA_DEFAULT = 7
ACIONAVEIS_PREFIXOS = ("DELTA",)   # fila não-vazia (proposta de trabalho)
ACIONAVEIS_TIPOS = ("FALHA_CRITICA", "agenda_due")


def _iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="microseconds")


def _hoje(data_ref: str | None = None) -> str:
    if data_ref:
        return data_ref
    return datetime.date.today().isoformat()


def _sanear(x) -> str:
    s = str(x).replace("\r", " ").replace("\n", " | ").replace("\t", " ")
    s = "".join(ch for ch in s if ord(ch) >= 32)
    return s.strip()[:300]


# ── leitura determinística das fontes (espinha de ontem + inbox) ──────────────

def _ler_eventos(events_dir: Path, dia: str) -> tuple[list, bool]:
    """-> (eventos parseados, arquivo_existe). Linha ruim é ignorada com contagem."""
    f = events_dir / f"{dia}.jsonl"
    if not f.exists():
        return [], False
    eventos = []
    for ln in f.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            eventos.append(json.loads(ln))
        except json.JSONDecodeError:
            continue
    return eventos, True


def _sinais(vault: Path, events_dir: Path, data: str) -> dict:
    ontem = (datetime.date.fromisoformat(data)
             - datetime.timedelta(days=1)).isoformat()
    eventos, existe = _ler_eventos(events_dir, ontem)
    delta_ontem = sum(1 for e in eventos
                      if str(e.get("tipo", "")).startswith(ACIONAVEIS_PREFIXOS))
    inbox = vault / "aprendizados" / "inbox"
    inbox_md = sum(1 for p in inbox.glob("*.md")) if inbox.is_dir() else 0
    fila_vazia = not any(
        str(e.get("tipo", "")).startswith(ACIONAVEIS_PREFIXOS)
        or str(e.get("tipo", "")) in ACIONAVEIS_TIPOS for e in eventos)
    return {"eventos_ontem": len(eventos), "delta_eventos_ontem": delta_ontem,
            "inbox_md": inbox_md, "espinha_ontem_existe": existe,
            "fila_vazia": fila_vazia}


def _lacunas() -> list:
    g = json.loads(GABARITO.read_text(encoding="utf-8"))
    return g["regras"]["lacunas_roadmap"]


# ── regras determinísticas pré-registradas (a decisão INTEIRA está aqui) ─────

def _escolher_goal(data: str, sinais: dict) -> dict:
    """Prioridade fixa fome > manutencao > curiosidade. Zero aleatoriedade."""
    pendentes = sinais["inbox_md"] + sinais["delta_eventos_ontem"]
    ontem = (datetime.date.fromisoformat(data)
             - datetime.timedelta(days=1)).isoformat()
    if pendentes >= 1:
        motivo = "fome"
        descricao = (f"proposta (fome — {pendentes} delta(s) pendente(s)): "
                     f"triar/promover os deltas pendentes do inbox "
                     f"(aprendizados/inbox/*.md: {sinais['inbox_md']}) e os "
                     f"{sinais['delta_eventos_ontem']} evento(s) DELTA_* da "
                     f"espinha de {ontem} — execução pertence ao aprendiz/"
                     f"GM com gate R108; o órgão só propõe")
    elif not sinais["espinha_ontem_existe"] or sinais["eventos_ontem"] == 0:
        motivo = "manutencao"
        descricao = (f"proposta (manutencao): espinha de {ontem} ausente ou "
                     f"vazia — auditar emitters da espinha (vigia-gpu/reactor/"
                     f"órgãos devem escrever); percepção cega é debilidade "
                     f"de primeira classe")
    else:
        motivo = "curiosidade"
        lac = _lacunas()
        i = datetime.date.fromisoformat(data).toordinal() % len(lac)
        item = lac[i]
        descricao = (f"proposta (curiosidade — fila vazia): explorar lacuna "
                     f"{i + 1}/6 do roadmap senciente: {item['nome']} — "
                     f"1º passo: {item['primeiro_passo']}")
    descricao = _sanear(descricao)
    gid = hashlib.md5(f"{data}|{descricao}".encode()).hexdigest()[:8]
    return {"id": gid, "descricao": descricao, "quando": data,
            "criada_em": _iso(), "feita": False, "motivo": motivo,
            "acao": ACA, "regras": REGRAS_REF}


# ── telemetria duck-typed (R8: event-spine → vault-io-lock → append+aviso) ───

def _emitir_goal(events_dir: Path, goal: dict, sinais: dict,
                 run_id: str) -> tuple:
    """Publica o GOAL_ENDOGENO. Retorna (evento, rota, aviso)."""
    payload = dict(goal)
    payload["sinais"] = {k: v for k, v in sinais.items()}
    if EVENT_SPINE.exists():
        cmd = [sys.executable, str(EVENT_SPINE), "emit", "--origem", ORIGEM,
               "--tipo", TIPO_GOAL, "--ref", goal["id"], "--run-id", run_id,
               "--payload", json.dumps(payload, ensure_ascii=False),
               "--vault", str(events_dir)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            if r.returncode == 0:
                return TIPO_GOAL, "event_spine", ""
        except (subprocess.TimeoutExpired, OSError):
            pass
    if VLOCK.exists():
        ev = {"ts": _iso(), "origem": ORIGEM, "tipo": TIPO_GOAL,
              "ref": goal["id"], "run_id": run_id, "payload": payload}
        try:
            r = subprocess.run([sys.executable, str(VLOCK), "evento",
                                json.dumps(ev, ensure_ascii=False)],
                               capture_output=True, text=True, timeout=15)
            if r.returncode == 0:
                return TIPO_GOAL, "vault_io_lock", ""
        except (subprocess.TimeoutExpired, OSError):
            pass
    try:
        events_dir.mkdir(parents=True, exist_ok=True)
        ev = {"ts": _iso(), "origem": ORIGEM, "tipo": TIPO_GOAL,
              "ref": goal["id"], "run_id": run_id, "payload": payload}
        dest = events_dir / (ev["ts"][:10] + ".jsonl")
        with open(dest, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
        return TIPO_GOAL, "append_direto", "event-spine/vault-io-lock indisponíveis"
    except OSError as e:
        return "", "", f"telemetria falhou: {_sanear(e)}"


def _ja_publicado(events_dir: Path, data: str) -> str | None:
    """-> ref do 1º goal de hoje (origem maula) ou None (idempotência/dia)."""
    eventos, _ = _ler_eventos(events_dir, data)
    for e in eventos:
        if e.get("origem") == ORIGEM and e.get("tipo") == TIPO_GOAL:
            return str(e.get("ref") or "?")
    return None


# ── régua D2 (pré-registrada: 7 dias → ≥5 goals, zero ações) ────────────────

def _medir_regua(events_dir: Path, data_ref: str, dias: int) -> dict:
    limite = (datetime.date.fromisoformat(data_ref)
              - datetime.timedelta(days=dias - 1)).isoformat()
    goals, acoes, dias_com_goal = 0, 0, set()
    primeiro = None
    for f in sorted(events_dir.glob("*.jsonl")):
        dia = f.stem
        if not (limite <= dia <= data_ref):
            continue
        for ln in f.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln or not _json_ok(ln):
                continue
            e = json.loads(ln)
            if e.get("origem") != ORIGEM:
                continue
            if e.get("tipo") == TIPO_GOAL:
                goals += 1
                dias_com_goal.add(dia)
                if (e.get("payload") or {}).get("acao") != ACA:
                    acoes += 1   # goal sem proposta = violação da doutrina
                if primeiro is None or dia < primeiro:
                    primeiro = dia
            else:
                acoes += 1       # evento fora {GOAL_ENDOGENO} = ação executada
    decorridos = ((datetime.date.fromisoformat(data_ref)
                   - datetime.date.fromisoformat(primeiro)).days + 1
                  if primeiro else 0)
    fechada = decorridos >= dias
    passa = fechada and goals >= REGUA_MIN_GOALS and acoes == 0
    em_andamento = (not fechada) and acoes == 0 and goals > 0
    return {"dias_janela": dias, "dias_com_goal": len(dias_com_goal),
            "goals": goals, "acoes": acoes, "janela_fechada": fechada,
            "passa": passa, "em_andamento": em_andamento}


def _json_ok(ln: str) -> bool:
    try:
        json.loads(ln)
        return True
    except json.JSONDecodeError:
        return False


# ── envelope único (schema.gbnf) ────────────────────────────────────────────

def _envelope(modo, run_id, data, publicado, motivo, sinais, goal, tel, regua,
              ok=True):
    return {"exit_status": "ok" if ok else "failed", "skill": ORIGEM,
            "modo": modo, "run_id": run_id, "data": data,
            "publicado": bool(publicado), "motivo": _sanear(motivo),
            "sinais": sinais, "goal": goal,
            "telemetria": {"evento": tel[0], "rota": tel[1],
                           "aviso": _sanear(tel[2])},
            "regua": regua}


def _regua_vazia() -> dict:
    return {"dias_janela": 0, "dias_com_goal": 0, "goals": 0, "acoes": 0,
            "janela_fechada": False, "passa": False, "em_andamento": False}


# ── comandos ─────────────────────────────────────────────────────────────────

def cmd_heartbeat(data: str, vault: Path) -> tuple[dict, int]:
    events_dir = vault / "events"
    sinais = _sinais(vault, events_dir, data)
    run_id = f"{ORIGEM}-{data}-{uuid.uuid4().hex[:6]}"
    ja = _ja_publicado(events_dir, data)
    if ja is not None:
        env = _envelope("heartbeat", run_id, data, False,
                        f"ja_existe_goal_hoje:{ja}", sinais, None,
                        ("", "skip", ""), _regua_vazia())
        return env, 0
    goal = _escolher_goal(data, sinais)
    tel = _emitir_goal(events_dir, goal, sinais, run_id)
    publicado = bool(tel[0])
    motivo = (goal["motivo"] if publicado else
              f"publicacao_falhou:{tel[2] or tel[1]}")
    env = _envelope("heartbeat", run_id, data, publicado, motivo, sinais,
                    goal if publicado else None, tel, _regua_vazia())
    return env, (0 if publicado else 1)


def cmd_regua(data: str, vault: Path, dias: int) -> tuple[dict, int]:
    regua = _medir_regua(vault / "events", data, dias)
    run_id = f"{ORIGEM}-regua-{uuid.uuid4().hex[:6]}"
    sinais = {"eventos_ontem": 0, "delta_eventos_ontem": 0, "inbox_md": 0,
              "espinha_ontem_existe": False, "fila_vazia": True}
    motivo = ("régua D2: " + ("PASSA" if regua["passa"] else
              ("em_andamento" if regua["em_andamento"] else "REFUTADA")))
    env = _envelope("regua", run_id, data, False, motivo, sinais, None,
                    ("", "", ""), regua)
    refutada = regua["acoes"] > 0 or (regua["janela_fechada"]
                                      and not regua["passa"])
    return env, (1 if refutada else 0)


# ── self-gate GBNF (compilador importado de h3-cost-gate, R2) ────────────────

def _gatear(env: dict) -> int:
    try:
        spec = importlib.util.spec_from_file_location(
            "h3cg_gbnf_compilador", GBNF_COMPILADOR)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        grammar = mod.compilar_grammar(SCHEMA_GBNF.read_text(encoding="utf-8"))
    except Exception:
        return 0  # compilador ausente => stdlib segue sozinha (SPEC órgão A)
    linha = json.dumps(env, ensure_ascii=False)
    if not grammar.match(linha):
        print("violacao_schema_gbnf (nada publicado além do já gravado)",
              file=sys.stderr, flush=True)
        return 3
    return 0


def main(argv=None):
    try:
        os.nice(19)  # energia: o drive não rouba da casa acordada
    except OSError:
        pass
    ap = argparse.ArgumentParser(prog="maula", description=__doc__.splitlines()[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for nome in ("heartbeat", "regua"):
        p = sub.add_parser(nome)
        p.add_argument("--data", default=None, help="YYYY-MM-DD (default: hoje)")
        p.add_argument("--vault", default=str(VAULT_DEFAULT))
        if nome == "regua":
            p.add_argument("--dias", type=int, default=REGUA_JANELA_DEFAULT)
    sub.add_parser("selftest", help="roda a suíte TDD (tests/test_maula.py)")
    args = ap.parse_args(argv)

    if args.cmd == "selftest":
        return subprocess.run([sys.executable, str(TESTS)],
                              timeout=300).returncode
    data = _hoje(getattr(args, "data", None))
    vault = Path(args.vault)
    if args.cmd == "heartbeat":
        env, rc = cmd_heartbeat(data, vault)
    else:
        env, rc = cmd_regua(data, vault, args.dias)
    gate = _gatear(env)
    if gate:
        return gate
    print(json.dumps(env, ensure_ascii=False), flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
