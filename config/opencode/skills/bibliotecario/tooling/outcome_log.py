#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""outcome_log.py — outcome-log consultável: falhas recuperáveis viram memória.

FORJA R10 onda 2, sub-feature 1 (ranking 2026-09-30-forja-ranking-do-dia.md #10;
fonte gm-9kEQrWJU5Uc.md D2 — "esse comando já falhou" é memória de 1ª classe).

Contrato:
  * registro tipado  {ts, task_ref, falha, recuperada_em?, rota_morta?}  em
    <vault>/memory/outcome-log.jsonl (formato do packet; campos extras:
    resultado: "falha"|"ok"|"recuperada", tags, origem).
  * consulta "isso já falhou antes?" devolve SÓ registros de falha (registros
    ok que casam os termos são contados em ok_ignorados, nunca retornados).
  * escrita via vault-io-lock (import duck-typed — presente, anexa com lock +
    dedupe; ausente, append direto segue). Plug na mente-coletiva: emite evento
    OUTCOME_FALHA/OUTCOME_RECUPERADA na espinha (via vault_lock.emitir_evento,
    duck-typed, best-effort — exceção NUNCA quebra o registro).
  * capturar_hook(envelope, veredito): ponto de captura do nu-prefilter (D2 —
    "ele JÁ lê o result do subagent, só falta persistir quando falhou").

Uso:
  outcome_log.py registrar --task-ref X --falha "desc" [--rota-morta] [--recuperada-em ISO] [--tags a,b]
  outcome_log.py registrar --task-ref X --ok
  outcome_log.py recuperada --task-ref X [--quando ISO]
  outcome_log.py consultar "query" [--log PATH] [--top-n N]

Exit: 0 ok · 2 entrada/uso inválido. Env OUTCOME_LOG_PATH sobrepõe o alvo.
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import sys
from pathlib import Path

VAULT = Path("{{WORKSPACE}}/cerebro com IA")
LOG_CANONICO = VAULT / "memory" / "outcome-log.jsonl"
_LOCK_CANDIDATOS = [
    os.environ.get("VAULT_LOCK_PATH"),
    "{{WORKSPACE}}/programas de apoio/opencode/config/opencode/skills/vault-io-lock/vault_lock.py",
    "{{HOME}}/.config/opencode/skills/vault-io-lock/vault_lock.py",
]


def _agora() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _carregar_lock():
    """Import duck-typed do vault-io-lock (órgão B). Ausente ⇒ None (fallback direto)."""
    for cand in _LOCK_CANDIDATOS:
        if not cand:
            continue
        try:
            spec = importlib.util.spec_from_file_location("vault_lock_r10", cand)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                if all(hasattr(mod, f) for f in ("anexar_linha", "emitir_evento")):
                    return mod
        except Exception:
            continue
    return None


def _resolver_log(log_path=None) -> Path:
    p = log_path or os.environ.get("OUTCOME_LOG_PATH") or str(LOG_CANONICO)
    return Path(p)


def _anexar(log: Path, registro: dict, origem="outcome-log"):
    """Append da linha via vault-lock quando disponível; senão append direto
    (duck-typing documentado — a emenda não pode exigir o órgão B)."""
    linha = json.dumps(registro, ensure_ascii=False, sort_keys=True)
    lock = _carregar_lock()
    if lock is not None:
        res = lock.anexar_linha(str(log), linha, origem=origem)
        res["rota"] = "vault_lock"
        return res
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(linha + "\n")
    return {"acao": "append_direto", "alvo": str(log), "dup": False,
            "anexos": 1, "rota": "fallback"}


def _evento(tipo: str, payload: dict):
    """Emitir na espinha (órgão A) via órgão B — best-effort, nunca quebra."""
    lock = _carregar_lock()
    if lock is None:
        return
    try:
        lock.emitir_evento({"ts": _agora(), "origem": "outcome-log", "tipo": tipo,
                             "path": "memory/outcome-log.jsonl",
                             "payload": payload}, origem="outcome-log")
    except Exception:
        pass


def registrar(task_ref, falha=None, ok=False, recuperada_em=None, rota_morta=False,
              tags=None, log_path=None, emitir=True, origem="outcome-log"):
    """Grava 1 registro tipado. `falha` preenchida ⇒ resultado falha; --ok ⇒ ok."""
    if not task_ref or not isinstance(task_ref, str):
        return {"acao": "outcome_registrar", "erro": "task_ref obrigatório",
                "exit_status": "failed"}, 2
    if not ok and not falha and not recuperada_em:
        return {"acao": "outcome_registrar",
                "erro": "registro de falha exige --falha (ou --ok explícito)",
                "exit_status": "failed"}, 2
    reg = {"ts": _agora(), "task_ref": task_ref,
           "falha": (falha or None), "resultado": "ok" if ok else "falha",
           "rota_morta": bool(rota_morta), "origem": origem,
           "tags": tags or []}
    if recuperada_em:
        reg["recuperada_em"] = recuperada_em
        if not ok and not falha:
            reg["resultado"] = "recuperada"   # linha de UPDATE; falha c/ recuperada_em seguem "falha"
    log = _resolver_log(log_path)
    res = _anexar(log, reg, origem=origem)
    if emitir and reg["resultado"] == "falha":
        _evento("OUTCOME_FALHA", {"task_ref": task_ref, "falha": (falha or "")[:200],
                                  "rota_morta": bool(rota_morta)})
    elif emitir and reg["resultado"] == "recuperada":
        _evento("OUTCOME_RECUPERADA", {"task_ref": task_ref,
                                        "recuperada_em": recuperada_em})
    out = {"acao": "outcome_registrar", "task_ref": task_ref,
           "resultado": reg["resultado"], "alvo": str(log),
           "rota": res["rota"], "dup": res.get("dup", False),
           "linhas": res.get("linhas", res.get("anexos", 0)),
           "ts": reg["ts"], "exit_status": "ok"}
    return out, 0


def recuperada(task_ref, quando="auto", log_path=None, emitir=True, origem="outcome-log"):
    """Marca a rota viva de novo: anexa registro 'recuperada' (append-only;
    a consulta junta por task_ref e preenche recuperada_em da falha)."""
    q = _agora() if quando in ("auto", None) else quando
    return registrar(task_ref, falha=None, ok=False, recuperada_em=q,
                      log_path=log_path, emitir=emitir, origem=origem)


def capturar_hook(envelope, veredito, log_path=None):
    """Ponto de captura do nu-prefilter: task com exit ruim vira memória.
    Best-effort total — o hook NUNCA falha por causa da captura. Evento só quando
    o alvo é o log canônico (fixtures redirecionados não poluem a espinha)."""
    try:
        texto, task = "", ""
        if isinstance(envelope, dict):
            res = envelope.get("result") if isinstance(envelope.get("result"), dict) else envelope
            task = envelope.get("task") or ""
            if isinstance(task, dict):
                task = str(task.get("description") or task.get("title") or "")
            texto = str(res.get("text") or res.get("texto") or res.get("output") or "")
        log = _resolver_log(log_path)
        emitir = str(log) == str(LOG_CANONICO)
        return registrar(task_ref=(task or "task-sem-ref")[:120],
                         falha=(f"exit_status ruim no hook pós-task — "
                                f"{(texto or 'sem texto')[:180]}"),
                         log_path=log, emitir=emitir, origem="nu-prefilter")
    except Exception as e:  # hook jamais quebra por causa da captura
        return {"acao": "outcome_capturar", "erro": str(e),
                "exit_status": "failed"}, 1


def _termos(q):
    return [t for t in str(q).lower().split() if len(t) > 2]


def consultar(query, log_path=None, top_n=5):
    """"isso já falhou antes?" — devolve SÓ falhas; ok que casou termos conta em
    ok_ignorados (transparência), mas NUNCA entra na resposta."""
    log = _resolver_log(log_path)
    try:
        linhas = [json.loads(l) for l in log.read_text(encoding="utf-8",
                errors="replace").splitlines() if l.strip()]
    except FileNotFoundError:
        linhas = []
    except Exception:
        linhas = []
    termos = _termos(query)
    recuperadas_por_ref = {}
    for r in linhas:  # junta recuperada_em (append-only ⇒ join por task_ref)
        if r.get("resultado") == "recuperada" and r.get("task_ref"):
            recuperadas_por_ref[r["task_ref"]] = r.get("recuperada_em") or r.get("ts")
    falhas, ok_ignorados = [], 0
    for r in linhas:
        if r.get("resultado") == "recuperada":
            continue  # linha de update, não de falha
        alvo = r.get("task_ref") or ""
        hay = " ".join([alvo, str(r.get("falha") or ""), " ".join(r.get("tags") or [])]).lower()
        score = sum(1 for t in termos if t in hay)
        if not score:
            continue
        if r.get("resultado") == "ok" or not r.get("falha"):
            ok_ignorados += 1  # casou os termos mas NÃO é falha — contada, nunca devolvida
            continue
        rec = r.get("recuperada_em") or recuperadas_por_ref.get(alvo)
        item = {"task_ref": alvo, "falha": r.get("falha"), "ts": r.get("ts"),
                "recuperada_em": rec, "rota_morta": bool(r.get("rota_morta")),
                "score": score}
        falhas.append(item)
    def _chave(x):
        try:
            ts = -datetime.datetime.fromisoformat(x["ts"]).timestamp()
        except Exception:
            ts = 0.0
        return (len(termos) - x["score"], ts)   # +score primeiro, mais novo primeiro
    falhas.sort(key=_chave)
    falhas = falhas[:top_n]
    return {"pergunta": f"isso já falhou antes? {query}",
            "ja_falhou_antes": bool(falhas),
            "falhas": falhas,
            "ok_ignorados": ok_ignorados,
            "total_falhas_no_log": sum(1 for r in linhas if r.get("falha")
                                        and r.get("resultado") == "falha"),
            "alvo": str(log),
            "estrategia": "scan local do outcome-log: termos sobre task_ref+falha; "
                          "só natureza=falha entra (recência só ordena, nunca filtra)"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="outcome-log consultável (R10 #1)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("registrar")
    r.add_argument("--task-ref", required=True)
    r.add_argument("--falha", default=None)
    r.add_argument("--ok", action="store_true")
    r.add_argument("--recuperada-em", default=None)
    r.add_argument("--rota-morta", action="store_true")
    r.add_argument("--tags", default="")
    r.add_argument("--log", default=None)
    r.add_argument("--sem-evento", action="store_true")
    c = sub.add_parser("recuperada")
    c.add_argument("--task-ref", required=True)
    c.add_argument("--quando", default="auto")
    c.add_argument("--log", default=None)
    q = sub.add_parser("consultar")
    q.add_argument("query")
    q.add_argument("--log", default=None)
    q.add_argument("--top-n", type=int, default=5)
    args = ap.parse_args(argv)

    if args.cmd == "registrar":
        out, code = registrar(args.task_ref, falha=args.falha, ok=args.ok,
                              recuperada_em=args.recuperada_em,
                              rota_morta=args.rota_morta,
                              tags=[t for t in args.tags.split(",") if t],
                              log_path=args.log, emitir=not args.sem_evento)
    elif args.cmd == "recuperada":
        out, code = recuperada(args.task_ref, quando=args.quando,
                               log_path=args.log)
    else:
        out = consultar(args.query, log_path=args.log, top_n=args.top_n)
        code = 0
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
