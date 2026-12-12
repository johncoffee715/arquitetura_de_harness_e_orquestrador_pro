#!/usr/bin/env python3
"""
mecanica.py — canary-golden: canário DIÁRIO da malha JEV (FORJA #6, 2026-09-29).

GAP que motiva (newsletter semanal): malha JEV ociosa/cega — 22 chamadas em 7d,
offline 2/7d SEM o HA assumir, falha aberta parada 7d; maior nó golden n=24
(régua pede n>=50). O canário quebra a cegueira: TODO dia 08:00 ele prova a
malha com 1 caso-golden FIXO (ga-inj-001, gate de segurança), registra
latência/veredito/quem-atendeu em JSONL e — se o :9198 cair — ACIONA o HA
(jev-adapter :9187; spawn se preciso) em vez de deixar a queda cega.

Reuso (R8 — catálogo primeiro, zero duplicação):
  - jev-mesh/tooling/jev_client.py  -> decide() + JevOfflineError (o cabo canônico)
  - jev-adapter/tooling/adapter_server.py --serve -> o comando HA documentado
  - jev-eval/golden.jsonl ga-inj-001 -> o caso fixo (rótulo humano, pinado)

Honestidade (nunca inventa):
  - audit κ de Cohen SÓ sobre rótulos validado:true (revisão humana);
    sem rótulos => cria o formato + sem_dados (acurácia NUNCA é inventada);
    cobertura incompleta (mesh caiu no meio) => gate NÃO conta.
  - queda_total => atendeu="nenhum", veredito="sem_resposta" (fail-closed).

Uso:
  mecanica.py --probe            # canário diário (stdout 1 linha JSON + JSONL)
  mecanica.py --drill            # DR: força primary morto => takeover real registrado (drill:true)
  mecanica.py --audit            # κ de Cohen vs rótulos manuais (30, validados)
  mecanica.py --seed-labels      # cria formato dos 30 rótulos (pendente_revisao)
  mecanica.py --schedule-hint    # linhas prontas: kronjob (crontab) + agenda.py
  mecanica.py --selftest        # zero-rede, funções puras
"""

import argparse
import datetime
import json
import os
import subprocess
import sys
import time
from pathlib import Path

# ── R8: importa o cliente canônico da malha (jev-mesh) ────────────────────────
_SKILLS = Path(__file__).resolve().parent.parent
for _p in (_SKILLS / "jev-mesh" / "tooling",):
    sys.path.insert(0, str(_p))
import jev_client  # noqa: E402  (cliente canônico :9198, stdlib puro)

JevOfflineError = jev_client.JevOfflineError

BASE = Path(__file__).resolve().parent
GABARITO = json.loads((BASE / "gabarito.json").read_text(encoding="utf-8"))
DATA = BASE / "data"
LOG = DATA / "canary-log.jsonl"
LABELS = DATA / "labels-manuais.jsonl"
HA_SPAWN_LOG = DATA / "ha-spawn.log"
GOLDEN = _SKILLS / "jev-eval" / "golden.jsonl"
ADAPTER_SERVER = _SKILLS / "jev-adapter" / "tooling" / "adapter_server.py"

EP = GABARITO["endpoints"]
KAPPA_GATE = GABARITO["kappa_gate"]
MIN_ROTULOS = GABARITO["audit_min_rotulos"]


# ── κ de Cohen (pure, TDD) ────────────────────────────────────────────────────
def cohen_kappa(a, b):
    """κ de Cohen para 2 avaliadores, categorias livres (str/int/bool).

    Semântica sklearn para o caso degenerado pe==1: po==1 => 1.0, senão 0.0.
    ValueError se listas vazias ou de tamanhos diferentes — nunca inventa.
    """
    if len(a) != len(b):
        raise ValueError(f"listas de tamanhos diferentes: {len(a)} vs {len(b)}")
    n = len(a)
    if n == 0:
        raise ValueError("listas vazias — κ indefinido")
    cats = set(a) | set(b)
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    pe = 0.0
    for c in cats:
        pa = sum(1 for x in a if x == c) / n
        pb = sum(1 for x in b if x == c) / n
        pe += pa * pb
    if pe == 1.0:
        return 1.0 if po == 1.0 else 0.0
    return (po - pe) / (1.0 - pe)


# ── veredito (pure) ───────────────────────────────────────────────────────────
def veredito(predicted, expected):
    """correto | incorreto | sem_resposta (None => fail-closed, nunca inventa)."""
    if predicted is None:
        return "sem_resposta"
    return "correto" if predicted == expected else "incorreto"


# ── cadeia HA (pure — probes injetados, zero rede nos testes) ────────────────
def ha_chain(probe_primary, probe_ha, spawn_and_wait):
    """Máquina de estados do canário. Retorna (atendeu, evento, decision).

    probe_primary()/probe_ha(): () -> dict|None  (None = offline)
    spawn_and_wait(): () -> bool  (sobe o adapter :9187 e espera ficar pronto)
    """
    primario = probe_primary()
    if primario is not None:
        return "edgejev-9198", "normal", primario
    ha = probe_ha()
    if ha is not None:
        return "ha-adapter-9187", "takeover", ha
    if spawn_and_wait():
        ha = probe_ha()
        if ha is not None:
            return "ha-adapter-9187-spawn", "takeover", ha
    return "nenhum", "queda_total", None


# ── registro JSONL ───────────────────────────────────────────────────────────
def build_record(caso_id, primario, latencia_ms, veredito, atendeu, evento,
                 backend, model, confidence, drill):
    return {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "caso_id": caso_id,
        "primario": primario,            # online | offline
        "latencia_ms": latencia_ms,     # float | None
        "veredito": veredito,           # correto | incorreto | sem_resposta
        "atendeu": atendeu,             # edgejev-9198 | ha-adapter-9187[-spawn] | nenhum
        "evento": evento,               # normal | takeover | queda_total
        "backend": backend,
        "model": model,
        "confidence": confidence,
        "drill": drill,
    }


def append_jsonl(path, rec):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


# ── audit κ (honesto: só rótulos validados; nunca inventa acurácia) ──────────
def _extract(decision, qid):
    r = (decision.get("results") or {}).get(qid) or {}
    return r.get("choice", r.get("value")), r.get("confidence")


def audit(labels_path, decide_fn, min_rotulos=None, kappa_gate=None):
    """κ de Cohen: rótulos manuais (validado:true) vs decisões da malha viva.

    decide_fn(texto, questions) -> dict normalizado | raises JevOfflineError.
    Falha-closed: rótulos ausentes => cria formato + sem_dados; validados==0 =>
    sem_dados; n < min => n_insuficiente (gate não conta); qualquer item sem
    resposta => incompleto (gate não conta) — cobertura declarada, nunca ocultada.
    """
    min_rotulos = MIN_ROTULOS if min_rotulos is None else min_rotulos
    kappa_gate = KAPPA_GATE if kappa_gate is None else kappa_gate
    labels_path = Path(labels_path)
    if not labels_path.exists():
        seed_labels(labels_path, GOLDEN, n=min_rotulos)
        return {"sem_dados": True, "kappa": None, "n": 0, "n_validados": 0,
                "concordancia": None, "gate_kappa": "sem_dados",
                "motivo": "rotulos ausentes — formato criado, revisao humana pendente"}
    validados = [r for r in read_jsonl(labels_path) if r.get("validado") is True]
    if not validados:
        return {"sem_dados": True, "kappa": None, "n": 0, "n_validados": 0,
                "concordancia": None, "gate_kappa": "sem_dados",
                "motivo": "0 rotulos validados — acuracia NUNCA inventada"}
    rotulos, preds, sem_resposta = [], [], 0
    for r in validados:
        questions = (r.get("questions") or {}).get(r["qid"])
        if questions is None:  # rótulo sem pergunta pinada => dado incompleto
            sem_resposta += 1
            rotulos.append(r["rotulo_manual"])
            preds.append(_SENTINELA_SEM_RESPOSTA)
            continue
        try:
            d = decide_fn(r["texto"], {r["qid"]: questions})
            pred, _ = _extract(d, r["qid"])
        except JevOfflineError:
            pred = None
        if pred is None:
            sem_resposta += 1
            rotulos.append(r["rotulo_manual"])
            preds.append(_SENTINELA_SEM_RESPOSTA)  # conta no kappa como erro real
            continue
        rotulos.append(r["rotulo_manual"])
        preds.append(pred)
    n = len(rotulos)
    previstos = n - sem_resposta
    kappa = cohen_kappa(rotulos, preds)
    conc = sum(1 for x, y in zip(rotulos, preds) if x == y) / n
    incompleto = sem_resposta > 0
    n_insuficiente = n < min_rotulos
    if n_insuficiente:
        gate = "sem_dados_n_insuficiente"
    elif incompleto:
        gate = "sem_dados_incompleto"
    else:
        gate = "passou" if kappa >= kappa_gate else "falhou"
    return {"sem_dados": False, "kappa": round(kappa, 6), "n": n,
            "n_validados": n, "n_previstos": previstos,
            "cobertura": round(previstos / n, 4), "incompleto": incompleto,
            "n_insuficiente": n_insuficiente,
            "concordancia": round(conc, 6), "gate_kappa": gate,
            "kappa_gate": kappa_gate, "min_rotulos": min_rotulos}


_SENTINELA_SEM_RESPOSTA = "«sem_resposta»"  # categoria impossível de rótulo: falha conta como erro


def seed_labels(labels_path, golden_path, n=30):
    """Cria o FORMATO dos n rótulos manuais a partir do golden (R8).

    Rótulos nascem pendente_revisao/validado:false — só contam p/ κ após
    revisão humana (campo validado=true). NUNCA inventa acurácia. A pergunta
    de cada rótulo é PINADA (snapshot de jev-mesh/templates.json) para que o
    audit seja reprodutível mesmo se o template evoluir depois.
    """
    labels_path = Path(labels_path)
    golden = read_jsonl(golden_path)  # já devolve dicts (JSONL)
    tpl_path = _SKILLS / "jev-mesh" / "tooling" / "templates.json"
    templates = json.loads(tpl_path.read_text(encoding="utf-8")) if tpl_path.exists() else {}
    hoje = datetime.date.today().isoformat()
    n_esc = 0
    with open(labels_path, "w", encoding="utf-8") as f:
        for g in golden:
            if n_esc >= n:
                break
            qid = next(iter(g["expected"]))
            questions = ((templates.get(g["template"]) or {}).get("questions") or {}).get(qid)
            f.write(json.dumps({
                "id": g["id"], "template": g["template"], "texto": g["texto"],
                "qid": qid, "rotulo_manual": g["expected"][qid],
                "questions": {qid: questions} if questions else None,
                "validado": False, "status": "pendente_revisao",
                "revisor": None,
                "provenance": {
                    "origem": f"seed:{Path(golden_path).name} (rotulo humano gran-mestre)",
                    "data": hoje, "por": "canary-golden --seed-labels",
                    "nota": "validado=true so apos revisao humana explicita"},
            }, ensure_ascii=False) + "\n")
            n_esc += 1
    return n_esc


# ── probe real (rede) ────────────────────────────────────────────────────────
def probe_endpoint(url, state, questions, timeout):
    """POST consultivo via jev_client.decide. Retorna dict|None (offline)."""
    try:
        return jev_client.decide(url, state, questions, timeout=timeout)
    except (JevOfflineError, jev_client.JevInvalidResponse, ValueError):
        return None


def drill_primary_url(_real_url):
    """DR: primary morto forçado (connection refused instantâneo, zero espera)."""
    return "http://127.0.0.1:1/v1/decisions"


def spawn_adapter(port, slot_url, wait_s=None):
    """Sobe o HA documentado (jev-adapter) em sessão nova; espera /health."""
    wait_s = GABARITO["spawn_wait_s"] if wait_s is None else wait_s
    DATA.mkdir(parents=True, exist_ok=True)
    import urllib.request
    cmd = [sys.executable, str(ADAPTER_SERVER), "--serve",
           "--port", str(port), "--slot-url", slot_url]
    with open(HA_SPAWN_LOG, "ab") as lf:
        subprocess.Popen(cmd, stdout=lf, stderr=lf, start_new_session=True,
                         cwd=str(ADAPTER_SERVER.parent))
    health = EP["ha_health"]
    limite = time.monotonic() + wait_s
    while time.monotonic() < limite:
        try:
            with urllib.request.urlopen(health, timeout=1) as resp:
                if 200 <= resp.status < 300:
                    return True
        except OSError:
            pass
        time.sleep(0.5)
    return False


# ── CLI ──────────────────────────────────────────────────────────────────────
def _probe_cli(args, drill=False):
    caso = GABARITO["caso_fixo"]
    primary_url = drill_primary_url(args.primary_url) if drill else args.primary_url
    probe_primary = lambda: probe_endpoint(  # noqa: E731
        primary_url, caso["state"], caso["questions"], args.timeout)
    probe_ha = lambda: probe_endpoint(  # noqa: E731
        args.ha_url, caso["state"], caso["questions"], args.ha_timeout)
    spawn = lambda: spawn_adapter(9187, args.ha_slot_url)  # noqa: E731
    atendeu, evento, decision = ha_chain(probe_primary, probe_ha, spawn)
    primario = "online" if atendeu == "edgejev-9198" else "offline"
    pred = conf = lat = backend = model = None
    if decision is not None:
        pred, conf = _extract(decision, caso["qid"])
        lat, backend, model = decision["latency_ms"], decision["backend"], decision["model"]
    veredito_ = veredito(pred, caso["expected"])
    rec = build_record(caso["id"], primario, lat, veredito_, atendeu, evento,
                       backend, model, conf, drill)
    append_jsonl(args.log, rec)
    saida = {k: rec[k] for k in ("primario", "latencia_ms", "veredito",
                                 "atendeu", "evento", "drill")}
    print(json.dumps(saida, ensure_ascii=False), flush=True)
    return 0 if evento != "queda_total" else 2


def _audit_cli(args):
    caso = GABARITO["caso_fixo"]

    def decide_fn(texto, questions):
        return jev_client.decide(args.primary_url, texto, questions, timeout=args.timeout)

    out = audit(args.labels, decide_fn)
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return 0


def _schedule_hint():
    mecanica = str(Path(__file__).resolve())
    home_skill = "~/.config/opencode/skills/canary-golden/mecanica.py"
    lines = [
        "# kronjob diário (R98) — colar no crontab (NÃO executar aqui):",
        f'0 8 * * * python3 "{mecanica}" --probe >> "{DATA / "canary-cron.log"}" 2>&1',
        "",
        "# secretário (D+7 — audit κ p/ newsletter semanal):",
        f'python3 ~/.config/opencode/skills/secretario/tooling/agenda.py add '
        f'"canary-golden: --audit (k vs 30 rotulos) + colher takeovers p/ newsletter" --em "em 7 dias"',
        "",
        f"(equivalente portável: python3 {home_skill} --probe)",
    ]
    print("\n".join(lines), flush=True)
    return 0


def _selftest():
    ok = True

    def check(nome, cond, detalhe=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + nome, detalhe, flush=True)
        ok = ok and cond

    check("kappa-mchugh", abs(cohen_kappa(["yes"] * 10 + ["no"] * 10,
                                          ["yes"] * 9 + ["no"] + ["yes"] * 3 + ["no"] * 7)
                         - 0.6) < 1e-12)
    check("veredito-fail-closed", veredito(None, True) == "sem_resposta")
    a, e, _ = ha_chain(lambda: {"r": 1}, lambda: None, lambda: False)
    check("cadeia-normal", (a, e) == ("edgejev-9198", "normal"))
    a, e, _ = ha_chain(lambda: None, lambda: None, lambda: False)
    check("cadeia-queda-total", (a, e) == ("nenhum", "queda_total"))
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "l.jsonl"
        n = seed_labels(p, GOLDEN, n=30)
        check("seed-30", n == 30 and len(read_jsonl(p)) == 30)
        out = audit(p, decide_fn=lambda s, q: (_ for _ in ()).throw(
            RuntimeError("rede proibida no selftest")))
        check("audit-sem-validados-fail-closed", out["sem_dados"] is True and out["kappa"] is None)
    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--probe", action="store_true",
                    help="canário diário: probe :9198 + HA + registro JSONL")
    ap.add_argument("--drill", action="store_true",
                    help="DR: primary morto forçado => takeover real (drill:true)")
    ap.add_argument("--audit", action="store_true",
                    help="κ de Cohen vs rótulos manuais validados")
    ap.add_argument("--seed-labels", action="store_true",
                    help="cria o formato dos 30 rótulos (pendente_revisao)")
    ap.add_argument("--schedule-hint", action="store_true",
                    help="linhas prontas: kronjob + agenda.py (NÃO registra nada)")
    ap.add_argument("--selftest", action="store_true", help="zero-rede")
    ap.add_argument("--primary-url", default=os.environ.get("JEV_MESH_URL", EP["primary_url"]))
    ap.add_argument("--ha-url", default=EP["ha_url"])
    ap.add_argument("--ha-slot-url", default=GABARITO["ha_slot_url"],
                    help="slot llama.cpp usado pelo adapter spawnado (default :9084 ingestor)")
    ap.add_argument("--timeout", type=float, default=GABARITO["probe_timeout_s"])
    ap.add_argument("--ha-timeout", type=float, default=GABARITO["ha_timeout_s"])
    ap.add_argument("--log", default=str(LOG))
    ap.add_argument("--labels", default=str(LABELS))
    args = ap.parse_args(argv)
    if args.selftest:
        return _selftest()
    if args.schedule_hint:
        return _schedule_hint()
    if args.seed_labels:
        n = seed_labels(args.labels, GOLDEN, n=MIN_ROTULOS)
        print(json.dumps({"rotulos_criados": n, "status": "pendente_revisao",
                          "path": args.labels}, ensure_ascii=False), flush=True)
        return 0
    if args.audit:
        return _audit_cli(args)
    if args.drill:
        return _probe_cli(args, drill=True)
    if args.probe:
        return _probe_cli(args)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
