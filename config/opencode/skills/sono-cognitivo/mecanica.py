#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sono-cognitivo — órgão E da mente-coletiva-vault: cognição INERTE (SPEC-SONO.md).

O cérebro bio-natural consolida quando dorme: replay hipocampal, ligação de
órfãos, promoção de memórias, sincronia de índices — SEM estímulo externo e SEM
roubar energia da casa acordada. Este órgão roda quando ninguém vê:

  1. idle-gate (guarda-costas): casa quente (opencode ativo, CPU, render
     ComfyUI, thrash) => NÃO dorme, sai em <5s. Dado ausente => NÃO-ocioso
     (o sono espera — fail-closed). EXCEÇÃO documentada: ComfyUI morto => livre.
  2. ciclo de sono: replay (vault-reactor --once) → mineração da espinha do dia
     → proposta de links p/ notas órfãs → promoção inbox→delta (R108) → sync
     (drift de bundle => evento ESPELHO) → dial (precision-dial) → relatório.
     TUDO que produz = PROPOSTA em pending_review/ ou fila em inbox/ ou
     telemetria em events/ — mutação produtiva = ZERO (homeostase).
  3. sonho estruturado: pares de notas contraditórias da semana (grep simples
     de marcadores: recusa/beco/morto vs reaberto/vivo) => MAX 5 pares com
     quotes ≤20 palavras, paths reais. NUNCA conclui — apresenta ao humano.
  4. energia: os.nice(19), teto duro de tempo (time.monotonic), checkpoint por
     etapa, 1 thread, ZERO GPU (replay delega ao vault-reactor, R8).

USO:
  python3 mecanica.py gate   [--fixture DIR] [--limiar-cpu F] [--comfy-url U]
                             [--thrash-limiar N] [--swap-max F]
  python3 mecanica.py ciclo  [--budget S] [--forca] [--fixture DIR] [--vault DIR]
                             [--relatorio-dir D] [--data YYYY-MM-DD]
                             [--etapas replay,mineracao,orfaos,inbox_promocao,sync,dial]
                             [--idade-min D] [--max-orfaos N] [--dial-dry-run]
  python3 mecanica.py sonho  [--dias N] [--max-pares N] [--data YYYY-MM-DD]
                             [--vault DIR] [--relatorio-dir D] [--budget S]
  python3 mecanica.py selftest

FIXTURE (gate determinístico em teste): processes.txt (1 comm/linha) ·
loadavg.txt · nproc.txt · comfy-queue.json | comfy-dead.txt · vmstat-1.txt +
vmstat-2.txt ("pswpin N\\npswpout M") · meminfo.txt (SwapTotal/SwapFree kB).

EXIT: gate 0=ocioso/1=não-ocioso · ciclo|sonho 0=corrida limpa (qualquer
status_corrida), 1=falha operacional, 2=uso, 3=self-gate GBNF violado ·
selftest 0=passou/1=falhou. Stdout = 1 JSON validado contra schema.gbnf
(compilador IMPORTADO de h3-cost-gate, R2; falha de compilação => exit 3).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parent
SKILLS = BASE.parent
VAULT_DEFAULT = Path("{{WORKSPACE}}/cerebro com IA")
SCHEMA_GBNF = BASE / "schema.gbnf"
GBNF_COMPILADOR = SKILLS / "h3-cost-gate" / "mecanica.py"      # R2: único global
REACTOR = SKILLS / "vault-reactor" / "mecanica.py"             # R8: reusa
EVENT_SPINE = SKILLS / "event-spine" / "mecanica.py"           # R8: espinha
VLOCK = SKILLS / "vault-io-lock" / "vault_lock.py"             # R8: coerência
LLMS = SKILLS / "llms-harness" / "mecanica.py"                 # R8: índice
DIAL = SKILLS / "precision-dial" / "mecanica.py"               # R8: órgão D
CKPT = BASE / "data" / "checkpoint.json"
COMFY_URL = "http://127.0.0.1:8189/queue"
COMFY_TIMEOUT = 2.0
VMSTAT_SLEEP = 1.0
THRASH_LIMIAR = 2048.0        # páginas/s de swap-in+out => thrash
SWAP_MAX = 0.85               # fração de swap usada => pressão
ETAPAS = ("replay", "mineracao", "orfaos", "inbox_promocao", "sync", "dial")
CAPS = {"replay": 600.0, "mineracao": 60.0, "orfaos": 300.0,
        "inbox_promocao": 30.0, "sync": 300.0, "dial": 120.0}
MIN_ETAPA = 2.0               # budget restante p/ INICIAR etapa; senão pulada
ORFAO_CAP_FILE = 512 * 1024    # lê no máx 512KB por arquivo do corpus
ORFAO_CAP_TOTAL = 400 * 1024 * 1024
STOPWORDS = {"sem", "com", "de", "da", "do", "das", "dos", "para", "uma", "que",
             "por", "no", "na", "em", "a", "o", "e", "the", "and", "dos"}
NEG_MARKERS = ["beco sem saida", "sem saida", "refutado", "recusa", "recusado",
               "inviavel", "invalido", "impossivel", "nao viavel", "nao_cabe",
               "morto", "mortos", "mortas", "falhou", "abortado", "fechada",
               "fechado", "dead", "lixo"]
POS_MARKERS = ["reaberto", "reaberta", "reabriu", "sucesso", "success",
               "viavel", "vivo", "viva", "funciona", "funcionando",
               "resolvido", "validado"]


def _iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="microseconds")


def _hoje() -> str:
    return datetime.date.today().isoformat()


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.lower()


def _sanear(x) -> str:
    s = str(x).replace("\r", " ").replace("\n", " | ").replace("\t", " ")
    s = "".join(ch for ch in s if ord(ch) >= 32)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:300] + ("..." if len(s) > 300 else "")


def _sha12(p: Path) -> str:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()[:12]
    except OSError:
        return ""


def carregar_grammar():
    """Compila schema.gbnf no compilador da casa (R2). Ausente => None.
    Erro de COMPILAÇÃO propaga (bug desta skill => exit 3, fail-closed)."""
    if not GBNF_COMPILADOR.exists():
        return None
    spec = importlib.util.spec_from_file_location("h3cg_gbnf_compilador",
                                                  GBNF_COMPILADOR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.compilar_grammar(SCHEMA_GBNF.read_text(encoding="utf-8"))


def _checkpoint(ck: dict) -> None:
    CKPT.parent.mkdir(parents=True, exist_ok=True)
    tmp = CKPT.with_suffix(".tmp")
    tmp.write_text(json.dumps(ck, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, CKPT)


def _emitir_spine(vault: Path, tipo: str, run_id: str, path: str,
                  payload: dict) -> tuple:
    """Telemetria duck-typed (SPEC §A): event-spine → vault-io-lock → append
    direto COM AVISO. Cada corrida = 1 evento SLEEP_*."""
    ev = {"ts": _iso(), "origem": "sono-cognitivo", "tipo": tipo}
    if path:
        ev["path"] = path
    if run_id:
        ev["ref"] = run_id
        ev["run_id"] = run_id
    ev["payload"] = payload
    events_dir = Path(vault) / "events"
    if EVENT_SPINE.exists():
        cmd = [sys.executable, str(EVENT_SPINE), "emit", "--origem",
               ev["origem"], "--tipo", tipo, "--run-id", run_id,
               "--payload", json.dumps(payload, ensure_ascii=False),
               "--vault", str(events_dir)]
        if path:
            cmd += ["--path", path]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            if r.returncode == 0:
                return tipo, "event_spine", ""
        except (subprocess.TimeoutExpired, OSError):
            pass
    if VLOCK.exists():
        try:
            r = subprocess.run([sys.executable, str(VLOCK), "evento",
                                json.dumps(ev, ensure_ascii=False)],
                               capture_output=True, text=True, timeout=15)
            if r.returncode == 0:
                return tipo, "vault_io_lock", ""
        except (subprocess.TimeoutExpired, OSError):
            pass
    try:
        events_dir.mkdir(parents=True, exist_ok=True)
        dest = events_dir / (ev["ts"][:10] + ".jsonl")
        with open(dest, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        return tipo, "append_direto", "event-spine/vault-io-lock indisponiveis"
    except OSError as e:
        return "", "", "telemetria falhou: %s" % _sanear(e)


def _envelope(modo, run_id, ocioso, motivos, duracao, budget, status, etapas,
              rel_md, tel, pares, motivo, ok=True):
    return {"exit_status": "ok" if ok else "failed", "skill": "sono-cognitivo",
            "modo": modo, "run_id": run_id, "ocioso": bool(ocioso),
            "motivos": [_sanear(m) for m in motivos],
            "duracao_s": round(duracao, 2), "budget_s": budget,
            "status_corrida": status, "etapas": etapas,
            "relatorio_md": str(rel_md),
            "telemetria": {"evento": tel[0], "rota": tel[1], "aviso": _sanear(tel[2])},
            "pares_sonho": pares, "motivo": _sanear(motivo)}


def _digest_stdout(stdout: str) -> str:
    """Última linha JSON do subprocesso => poucos k=v; senão tail."""
    for ln in reversed(stdout.strip().splitlines()):
        if ln.startswith("{"):
            try:
                obj = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                kv = []
                for k, v in list(obj.items())[:4]:
                    if isinstance(v, (str, int, float, bool)):
                        kv.append("%s=%s" % (k, _sanear(v)[:60]))
                return " ".join(kv) if kv else _sanear(stdout)[-120:]
    return _sanear(stdout)[-120:]


# ═══════════════════════════════════════════════════════════════════════════
# IDLE-GATE — guarda-costas (SPEC-SONO: homeostase). <5s.
# Qualquer sinal quente => NÃO-ocioso. Dado ausente => NÃO-ocioso (o sono
# espera), EXCETO ComfyUI: servidor morto => livre (nada renderizando).
# ═══════════════════════════════════════════════════════════════════════════
def _vmstat_snap(texto: str):
    """"pswpin N\npswpout M" => (in, out) | None."""
    if texto is None:
        return None
    val = {}
    for ln in texto.splitlines():
        partes = ln.split()
        if len(partes) == 2 and partes[0] in ("pswpin", "pswpout"):
            try:
                val[partes[0]] = int(partes[1])
            except ValueError:
                return None
    if "pswpin" not in val or "pswpout" not in val:
        return None
    return val["pswpin"], val["pswpout"]


def _processos_opencode(fixture: Path | None) -> int:
    if fixture is not None:
        p = fixture / "processes.txt"
        if not p.exists():
            return -1                       # dado ausente
        return sum(1 for l in p.read_text("utf-8", errors="replace").splitlines()
                   if l.strip() == "opencode")
    n = 0
    for d in Path("/proc").iterdir():
        if d.name.isdigit():
            try:
                if (d / "comm").read_text().strip() == "opencode":
                    n += 1
            except OSError:
                continue
    return n


def _gate(fixture=None, limiar_cpu=None, comfy_url=None,
          thrash_limiar=None, swap_max=None):
    motivos: list[str] = []
    fx = Path(fixture) if fixture else None
    if thrash_limiar is None:
        thrash_limiar = THRASH_LIMIAR
    if swap_max is None:
        swap_max = SWAP_MAX
    url = comfy_url or COMFY_URL

    # (1) processos opencode
    n = _processos_opencode(fx)
    if n < 0:
        motivos.append("dado_ausente:processos_opencode")
    elif n > 0:
        motivos.append("processos_opencode_ativos:%d" % n)

    # (2) carga CPU (loadavg 1min)
    if fx is not None:
        p = fx / "loadavg.txt"
        carga_txt = p.read_text("utf-8") if p.exists() else None
        pn = fx / "nproc.txt"
        cpus = int(pn.read_text().strip()) if pn.exists() else (os.cpu_count() or 4)
    else:
        try:
            carga_txt = Path("/proc/loadavg").read_text()
        except OSError:
            carga_txt = None
        cpus = os.cpu_count() or 4
    if carga_txt is None:
        motivos.append("dado_ausente:loadavg")
    else:
        try:
            carga = float(carga_txt.split()[0])
        except (ValueError, IndexError):
            motivos.append("dado_ausente:loadavg")
        else:
            limiar = limiar_cpu if limiar_cpu is not None \
                else max(2.0, round(cpus * 0.25))
            if carga >= limiar:
                motivos.append("carga_cpu:%.2f>=%.0f" % (carga, limiar))

    # (3) ComfyUI ocupada (fila :8189; morto => LIVRE por spec)
    if fx is not None:
        pj = fx / "comfy-queue.json"
        if pj.exists():
            try:
                j = json.loads(pj.read_text("utf-8"))
                r, q = len(j.get("queue_running", [])), len(j.get("queue_pending", []))
                if r + q:
                    motivos.append("comfyui_ocupada:%d+%d" % (r, q))
            except (json.JSONDecodeError, TypeError):
                motivos.append("comfyui_resposta_ilegivel")
        # sem comfy-queue.json => servidor morto => livre
    else:
        try:
            with urllib.request.urlopen(url, timeout=COMFY_TIMEOUT) as resp:
                j = json.loads(resp.read().decode("utf-8", errors="replace"))
            r, q = len(j.get("queue_running", [])), len(j.get("queue_pending", []))
            if r + q:
                motivos.append("comfyui_ocupada:%d+%d" % (r, q))
        except (json.JSONDecodeError, TypeError):
            motivos.append("comfyui_resposta_ilegivel")   # vivo mas ilegível
        except (urllib.error.URLError, OSError, TimeoutError):
            pass                                            # morto => livre

    # (4) thrash (vmstat swap-in/out por segundo + pressão de swap)
    if fx is not None:
        s1 = _vmstat_snap((fx / "vmstat-1.txt").read_text("utf-8")
                          if (fx / "vmstat-1.txt").exists() else None)
        s2 = _vmstat_snap((fx / "vmstat-2.txt").read_text("utf-8")
                          if (fx / "vmstat-2.txt").exists() else None)
        dt = 1.0
        mem_txt = (fx / "meminfo.txt").read_text("utf-8") \
            if (fx / "meminfo.txt").exists() else None
    else:
        try:
            s1 = _vmstat_snap(Path("/proc/vmstat").read_text())
            time.sleep(VMSTAT_SLEEP)
            s2 = _vmstat_snap(Path("/proc/vmstat").read_text())
            dt = VMSTAT_SLEEP
        except OSError:
            s1 = s2 = None
            dt = 1.0
        try:
            mem_txt = Path("/proc/meminfo").read_text()
        except OSError:
            mem_txt = None
    if s1 is None or s2 is None:
        motivos.append("dado_ausente:vmstat")
    else:
        taxa = (abs(s2[0] - s1[0]) + abs(s2[1] - s1[1])) / max(dt, 0.001)
        if taxa > thrash_limiar:
            motivos.append("thrash_swap:%.0fpg/s>%.0f" % (taxa, thrash_limiar))
    if mem_txt is None:
        motivos.append("dado_ausente:meminfo_swap")
    else:
        m = {}
        for ln in mem_txt.splitlines():
            partes = ln.split(":")
            if len(partes) == 2:
                m[partes[0]] = partes[1].strip().split()[0]
        try:
            total, livre = int(m["SwapTotal"]), int(m["SwapFree"])
        except (KeyError, ValueError):
            motivos.append("dado_ausente:meminfo_swap")
        else:
            if total > 0 and (total - livre) / total > swap_max:
                motivos.append("pressao_swap:%.0f%%" % (100 * (total - livre) / total))
    return (len(motivos) == 0), motivos

# ═══════════════════════════════════════════════════════════════════════════
# ETAPAS DO CICLO — cada uma (status, resumo, extra); subprocess sempre com
# timeout = min(restante, CAP). PROPOSTAS nunca mutam conteúdo direto.
# ═══════════════════════════════════════════════════════════════════════════
def _etapa_replay(ctx, cap):
    if not REACTOR.exists():
        return "falha_etapa", "vault-reactor ausente (R8)", {}
    cmd = [sys.executable, str(REACTOR), "--once"]
    if ctx["fixture_mode"]:
        cmd += ["--spine-dir", str(ctx["vault"] / "events"),
                "--state-file", str(ctx["vault"] / ".sono" / "reactor-state.json"),
                "--inbox-dir", str(ctx["vault"] / "aprendizados" / "inbox")]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=cap)
    except subprocess.TimeoutExpired:
        return "interrompida_budget", "replay: timeout %.0fs (dreno parcial)" % cap, {}
    dig = _digest_stdout(r.stdout) or _digest_stdout(r.stderr)
    return ("ok" if r.returncode == 0 else "falha_etapa",
            "replay: exit=%d %s" % (r.returncode, dig), {"replay_exit": r.returncode})


def _etapa_mineracao(ctx, cap):
    spine = ctx["vault"] / "events" / ("%s.jsonl" % ctx["data"])
    if not spine.exists():
        ontem = (datetime.date.fromisoformat(ctx["data"])
                 - datetime.timedelta(days=1)).isoformat()
        fo = ctx["vault"] / "events" / ("%s.jsonl" % ontem)
        n_ontem = (len([l for l in fo.read_text("utf-8", errors="replace")
                        .splitlines() if l.strip()]) if fo.exists() else 0)
        return "ok", "eventos_hoje=0 (spine %s.jsonl inexistente; ontem=%d)" % (
            ctx["data"], n_ontem), {"eventos_hoje": 0, "eventos_ontem": n_ontem}
    origem, tipo, invalidos, total = {}, {}, 0, 0
    with open(spine, encoding="utf-8", errors="replace") as f:
        for ln in list(f.readlines()[:20000]):
            if not ln.strip():
                continue
            total += 1
            try:
                ev = json.loads(ln)
                origem[ev.get("origem", "?")] = origem.get(ev.get("origem", "?"), 0) + 1
                tipo[ev.get("tipo", "?")] = tipo.get(ev.get("tipo", "?"), 0) + 1
            except json.JSONDecodeError:
                invalidos += 1
    top_o = max(origem, key=origem.get) if origem else "-"
    top_t = max(tipo, key=tipo.get) if tipo else "-"
    extra = {"eventos_hoje": total, "top_origem": top_o, "top_tipo": top_t}
    res = "eventos_hoje=%d top_origem=%s:%d top_tipo=%s:%d invalidos=%d" % (
        total, top_o, origem.get(top_o, 0), top_t, tipo.get(top_t, 0), invalidos)
    if total > 50 and origem.get(top_o, 0) / total > 0.8:
        res += " anomalia:origem_dominante"
    return "ok", res, extra


def _tokens_stem(stem: str) -> set:
    toks = set()
    for t in re.split(r"[^0-9a-zA-Z]+", _norm(stem)):
        if len(t) >= 3 and not t.isdigit() and t not in STOPWORDS:
            toks.add(t)
    return toks


def _etapa_orfaos(ctx, cap):
    vault = ctx["vault"]
    t_end = time.monotonic() + cap
    cand = sorted((vault / "aprendizados").glob("*.md"))
    if (vault / "wiki").exists():
        cand += sorted((vault / "wiki").rglob("*.md"))
    if not cand:
        return "ok", "orfaos=0 (sem candidatos)", {"orfaos": 0}
    formas = {}
    for p in cand:
        stem = p.stem
        formas[p] = (stem,) if len(stem) >= 8 else ("[[%s" % stem, "%s.md" % stem)
    backlinks = {p: 0 for p in cand}
    stems_toks = {}
    nfiles = nbytes = 0
    parcial = False
    for f in vault.rglob("*.md"):
        if time.monotonic() > t_end or nbytes > ORFAO_CAP_TOTAL:
            parcial = True
            break
        if "pending_review" in f.parts:
            continue                     # propostas HITL não são backlinks reais
        try:
            txt = f.read_text("utf-8", errors="replace")[:ORFAO_CAP_FILE]
        except OSError:
            continue
        nfiles += 1
        nbytes += len(txt)
        if f.stem not in stems_toks:
            stems_toks[f.stem] = _tokens_stem(f.stem)
        try:
            rp = f.resolve()
        except OSError:
            rp = f
        for p, fls in formas.items():
            try:
                if p.resolve() == rp:
                    continue
            except OSError:
                pass
            for form in fls:
                if form in txt:
                    backlinks[p] += 1
                    break
    orfaos = sorted([p for p in cand if backlinks[p] == 0],
                    key=lambda p: p.name)[:ctx["max_orfaos"]]
    propostas = []
    for p in orfaos:
        toks = _tokens_stem(p.stem)
        cands = []
        for stem, st in stems_toks.items():
            if stem == p.stem:
                continue
            n_comum = len(toks & st)
            if n_comum >= 2:
                cands.append((-n_comum, stem))
        top = [s for _, s in sorted(cands)[:3]]
        propostas.append((p, toks, top))
    dest = Path(ctx["rel_dir"]) / ("sono-links-%s.md" % ctx["data"])
    escreveu = False
    if dest.exists():
        resumo_extra = "ja_existe"
    else:
        linhas = ["# Sono — proposta de links para notas orfãs (%s)" % ctx["data"],
                  "> PROPOSTA HITL: NADA foi editado. Varredura: %d arquivos .md "
                  "(%d MB%s). O humano aplica os links ou descarta." % (
                      nfiles, nbytes // 1048576, ", PARCIAL" if parcial else ""), ""]
        for p, toks, top in propostas:
            linhas.append("## [[%s]]" % p.stem)
            jus = "0 backlinks na varredura de %d arquivos" % nfiles
            if top:
                jus += "; tokens {%s} compartilham titulo com %d notas" % (
                    ", ".join(sorted(toks)[:4]), len(top))
            else:
                jus += "; nenhum candidato com >=2 tokens comuns — revisao manual"
            linhas.append("- justificativa: %s." % jus)
            linhas.append("- links sugeridos: %s" % (", ".join(
                "[[%s]]" % t for t in top) if top else "nenhum confiavel"))
            linhas.append("")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("\n".join(linhas), encoding="utf-8")
        escreveu = True
        resumo_extra = str(dest.name)
    resumo = "orfaos=%d/%d candidatos; proposta=%s (varredura %d arq/%dMB%s)" % (
        len(orfaos), len(cand), resumo_extra, nfiles, nbytes // 1048576,
        " PARCIAL" if parcial else "")
    return "ok", resumo, {"orfaos": len(orfaos), "arquivo": resumo_extra,
                           "escreveu": escreveu}


def _etapa_inbox(ctx, cap):
    inbox = ctx["vault"] / "aprendizados" / "inbox"
    if not inbox.exists():
        return "ok", "inbox inexistente: 0 notas", {"promocoes": 0}
    fila = inbox / "fila-promocao.jsonl"
    existentes = set()
    if fila.exists():
        for l in fila.read_text("utf-8", errors="replace").splitlines():
            try:
                e = json.loads(l)
                existentes.add((e.get("nota"), e.get("proposta")))
            except json.JSONDecodeError:
                continue
    agora = time.time()
    novas, n = [], 0
    for p in sorted(inbox.glob("*.md")):
        n += 1
        try:
            txt = p.read_text("utf-8", errors="replace")
        except OSError:
            continue
        if not re.search(r"(?m)^\s*fonte\s*:\s*\S", txt):
            continue                       # sem fonte citada => não promove (R108)
        idade = int((agora - p.stat().st_mtime) // 86400)
        if idade < ctx["idade_min"]:
            continue
        nota = p.relative_to(ctx["vault"]).as_posix()
        chave = (nota, "promover_a_delta")
        if chave in existentes:
            continue                       # idempotente
        novas.append({"ts": _iso(), "nota": nota, "proposta": "promover_a_delta",
                      "idade_dias": idade, "fonte_citada": True})
    if novas:
        with open(fila, "a", encoding="utf-8") as f:
            for e in novas:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
    return "ok", "inbox: %d notas, %d promocoes appendidas (fonte citada, idade>=%dd)" % (
        n, len(novas), ctx["idade_min"]), {"promocoes": len(novas), "notas": n}


def _etapa_sync(ctx, cap):
    if not LLMS.exists():
        return "falha_etapa", "llms-harness ausente (R8)", {}
    outdir = Path("/tmp/opencode/sono-sync") / ctx["run_id"]
    shutil_err = ""
    import shutil
    shutil.rmtree(outdir, ignore_errors=True)
    outdir.mkdir(parents=True, exist_ok=True)
    shas_antes = {n: _sha12(SKILLS / "llms-harness" / n)
                  for n in ("llms.txt", "llms-full.txt")}
    cmd = [sys.executable, str(LLMS), "--saida-dir", str(outdir),
           "build", "--forcar"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=cap)
    except subprocess.TimeoutExpired:
        return "interrompida_budget", "sync: timeout %.0fs" % cap, {}
    if r.returncode != 0:
        return "falha_etapa", "sync: build exit=%d %s" % (
            r.returncode, _digest_stdout(r.stdout)), {}
    shas_depois = {n: _sha12(outdir / n) for n in ("llms.txt", "llms-full.txt")}
    drifts = [n for n in shas_antes
              if shas_depois[n] and shas_depois[n] != shas_antes[n]]
    if drifts:
        arq = drifts[0]
        ev, rota, aviso = _emitir_spine(
            ctx["vault"], "SYNC_ESPELHO", ctx["run_id"], "",
            {"arquivo": arq, "sha_antes": shas_antes[arq],
             "sha_depois": shas_depois[arq]})
        resumo = ("DRIFT %s %s->%s: evento SYNC_ESPELHO (%s); humano decide "
                  "rebuild (llms-harness build --forcar)" % (
                      arq, shas_antes[arq] or "ausente", shas_depois[arq],
                      rota or "falhou"))
        return "ok", resumo, {"sync_drift": True, "shas": shas_depois}
    return "ok", "sha_estavel (llms.txt %s, llms-full %s)" % (
        shas_depois["llms.txt"], shas_depois["llms-full.txt"]), {
        "sync_drift": False, "shas": shas_depois}


def _etapa_dial(ctx, cap):
    if not DIAL.exists():
        return "falha_etapa", "precision-dial ausente (R8)", {}
    dry = ctx["dial_dry"] or ctx["fixture_mode"]
    cmd = [sys.executable, str(DIAL), "--semana", "atual"] + \
        (["--dry-run"] if dry else [])
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=cap)
    except subprocess.TimeoutExpired:
        return "interrompida_budget", "dial: timeout %.0fs" % cap, {}
    veredito = "?"
    m = re.search(r"\"veredito_global\"\s*:\s*\"([^\"]+)\"", r.stdout or "")
    if m:
        veredito = m.group(1)
    return ("ok" if r.returncode == 0 else "falha_etapa",
            "dial:%s exit=%d (%s)" % (veredito, r.returncode,
                                      "dry-run" if dry else "emitiu precision/"),
            {"dial_veredito": veredito})

# ═══════════════════════════════════════════════════════════════════════════
# RELATÓRIO DA CORRIDA — pending_review/sono-YYYY-MM-DD.md (múltiplas corridas
# do mesmo dia = seções append; arquivo do sono, nunca nota de conteúdo).
# ═══════════════════════════════════════════════════════════════════════════
def _escrever_corrida(ctx, status, duracao, etapas, detalhes, ocioso, motivos):
    dest = Path(ctx["rel_dir"]) / ("sono-%s.md" % ctx["data"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    L = []
    if not dest.exists():
        L += ["# Sono-cognitivo — relatório de corridas (%s)" % ctx["data"],
              "> Órgão E (SPEC-SONO.md). Cognição inerte: roda só quando a casa",
              "> está ociosa; produz PROPOSTAS (HITL), nunca mutação direta.",
              "> Zonas de escrita: pending_review/ · aprendizados/inbox/ ·",
              "> events/ · estado privado da skill (data/checkpoint.json).", ""]
    L += ["---", "", "## corrida %s — %s" % (ctx["run_id"], ctx["inicio_iso"]),
          "", "- status: **%s** · duração %.0fs · budget %.0fs" % (
              status, duracao, ctx["budget"]),
          "- gate: %s%s" % ("OCIOSO" if ocioso else "NÃO-OCIOSO (bypass --forca)",
                            (" — motivos: " + ", ".join(motivos[:6])) if motivos else ""),
          "- energia: nice(19) · 1 thread · 0 GPU · checkpoint: data/checkpoint.json",
          "", "| etapa | status | duração | resumo |", "|---|---|---|---|"]
    for e in etapas:
        L.append("| %s | %s | %.1fs | %s |" % (
            e["nome"], e["status"], e["duracao_s"],
            e["resumo"].replace("|", "/")))
    L.append("")
    L.append("### Propostas ao humano (HITL)")
    d = detalhes
    if d.get("orfaos", {}).get("escreveu"):
        L.append("- **links p/ órfãs**: %s (%d notas com 0 backlinks, "
                 "justificativa por nota)" % (d["orfaos"]["arquivo"],
                                              d["orfaos"]["orfaos"]))
    elif "orfaos" in d:
        L.append("- **links p/ órfãs**: %d órfãs detectados; %s" % (
            d["orfaos"].get("orfaos", 0),
            d["orfaos"].get("arquivo") or "sem arquivo (ja existia?)"))
    if "inbox_promocao" in d:
        L.append("- **inbox→promoção (R108)**: %s" % _sanear(
            [v for k, v in d["inbox_promocao"].items()] or {}))
    if d.get("sync", {}).get("sync_drift"):
        L.append("- **sync DRIFT**: bundle llms.txt/llms-full.txt divergiu do "
                 "canônico — evento SYNC_ESPELHO emitido; rebuild é decisão "
                 "humana (`llms-harness build --forcar`).")
    if "dial" in d:
        L.append("- **dial (órgão D)**: veredito `%s`" % d["dial"].get(
            "dial_veredito", "?"))
    if not any(k in d for k in ("orfaos", "inbox_promocao", "sync", "dial")):
        L.append("- nenhuma etapa produtiva rodou (seleção vazia ou budget).")
    L.append("")
    with open(dest, "a", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return dest


# ═══════════════════════════════════════════════════════════════════════════
# SONHO — pares contraditórios (grep simples de marcadores; nunca conclui)
# ═══════════════════════════════════════════════════════════════════════════
def _contar(texto_norm: str, marcador: str) -> int:
    n = idx = 0
    while True:
        i = texto_norm.find(marcador, idx)
        if i < 0:
            return n
        if marcador == "viavel" and i >= 2 and texto_norm[i - 2:i] == "in":
            idx = i + 1
            continue                     # "inviável" não conta como "viável"
        n += 1
        idx = i + 1


def _corpo_linhas(texto: str):
    lns = texto.splitlines()
    ini = 0
    if lns and lns[0].strip() == "---":
        for i in range(1, min(len(lns), 120)):
            if lns[i].strip() == "---":
                ini = i + 1
                break
    return lns, ini


def _polaridade(stem_norm: str, texto_norm: str):
    neg = sum(2 * _contar(stem_norm, m) + _contar(texto_norm, m)
              for m in NEG_MARKERS)
    pos = sum(2 * _contar(stem_norm, m) + _contar(texto_norm, m)
              for m in POS_MARKERS)
    return pos - neg


def _quote(linhas, ini, marcadores):
    """Primeira linha do corpo com o marcador (prioridade da lista) ≤20 palavras."""
    for m in marcadores:
        mn = _norm(m)
        for i in range(ini, len(linhas)):
            if mn in _norm(linhas[i]):
                toks = " ".join(linhas[i].strip().split()).split()
                return " ".join(toks[:20]).replace('"', "'"), i + 1
    for i in range(ini, len(linhas)):
        if linhas[i].strip():
            toks = " ".join(linhas[i].strip().split()).split()
            return " ".join(toks[:20]).replace('"', "'"), i + 1
    return "", 0


def _notas_janela(vault: Path, data: str, dias: int):
    fim = datetime.date.fromisoformat(data)
    ini = fim - datetime.timedelta(days=dias)
    notas = []
    ap = vault / "aprendizados"
    if not ap.exists():
        return notas, ini, fim
    for p in sorted(ap.glob("*.md")):
        m = re.match(r"^(\d{4}-\d{2}-\d{2})", p.name)
        if m:
            try:
                d = datetime.date.fromisoformat(m.group(1))
            except ValueError:
                continue
        else:
            d = datetime.date.fromtimestamp(p.stat().st_mtime)
        if ini <= d <= fim:
            notas.append((p, d))
    return notas, ini, fim


def _pares_sonho(notas, max_pares):
    info = []
    for p, d in notas:
        try:
            texto = p.read_text("utf-8", errors="replace")[:8192]
        except OSError:
            continue
        stem_n = _norm(p.stem)
        texto_n = _norm(texto)
        pol = _polaridade(stem_n, texto_n)
        if pol == 0:
            continue
        sup = re.search(r"(?im)^\s*supersedes\s*:\s*\[?\[?\s*([^\]\n]+)",
                        texto_n)
        sup_stem = re.sub(r"^[\s\"\[\']+|[\s\"\[\']+$", "",
                          sup.group(1)).strip().lower() if sup else ""
        lns, ini = _corpo_linhas(texto)
        info.append({"p": p, "data": d, "pol": pol, "sup": sup_stem,
                     "toks": _tokens_stem(p.stem), "lns": lns, "ini": ini})
    negs = [x for x in info if x["pol"] < 0]
    poss = [x for x in info if x["pol"] > 0]
    pares = []
    for pos in poss:
        for neg in negs:
            if pos["data"] <= neg["data"]:
                continue                 # contradição = nota POSTERIOR contradiz
            comum = pos["toks"] & neg["toks"]
            if not comum:
                continue
            bonus = 1000 if pos["sup"] and pos["sup"] == _norm(neg["p"].stem) else 0
            qn, ln_n = _quote(neg["lns"], neg["ini"], NEG_MARKERS)
            qp, ln_p = _quote(pos["lns"], pos["ini"], POS_MARKERS)
            pares.append({
                "score": bonus + 10 * len(comum),
                "neg": neg["p"], "neg_data": neg["data"], "neg_q": qn,
                "neg_ln": ln_n, "pos": pos["p"], "pos_data": pos["data"],
                "pos_q": qp, "pos_ln": ln_p, "comum": sorted(comum),
                "sup": bool(bonus)})
    pares.sort(key=lambda x: (-x["score"], x["neg"].name, x["pos"].name))
    return pares[:max_pares]

# ═══════════════════════════════════════════════════════════════════════════
# COMANDOS
# ═══════════════════════════════════════════════════════════════════════════
STAGES = {"replay": _etapa_replay, "mineracao": _etapa_mineracao,
          "orfaos": _etapa_orfaos, "inbox_promocao": _etapa_inbox,
          "sync": _etapa_sync, "dial": _etapa_dial}


def cmd_gate(args):
    t0 = time.monotonic()
    ocioso, motivos = _gate(args.fixture, args.limiar_cpu, args.comfy_url,
                           args.thrash_limiar, args.swap_max)
    out = _envelope("gate", "", ocioso, motivos, time.monotonic() - t0, 0,
                    "na", [], "", ("", "", ""),
                    0, "ocioso" if ocioso else "casa ocupada — sono adiado")
    return out, (0 if ocioso else 1)


def _ctx_de(args, run_id, data, inicio_iso):
    vault = Path(args.vault)
    fixture_mode = str(vault.resolve()) != str(VAULT_DEFAULT.resolve())
    return {"vault": vault, "data": data, "run_id": run_id,
            "inicio_iso": inicio_iso, "budget": args.budget,
            "fixture_mode": fixture_mode,
            "rel_dir": Path(args.relatorio_dir) if args.relatorio_dir
            else vault / "pending_review",
            "idade_min": args.idade_min, "max_orfaos": args.max_orfaos,
            "dial_dry": args.dial_dry_run}


def cmd_ciclo(args):
    t0 = time.monotonic()
    run_id = uuid.uuid4().hex[:12]
    try:
        os.nice(19)
    except OSError:
        pass
    data = args.data or _hoje()
    inicio_iso = _iso()
    ctx = _ctx_de(args, run_id, data, inicio_iso)
    ck = {"run_id": run_id, "modo": "ciclo", "inicio_iso": inicio_iso,
          "budget_s": args.budget, "etapas": [], "status": ""}
    _checkpoint(ck)
    ocioso, motivos = _gate(args.fixture, args.limiar_cpu, args.comfy_url,
                            args.thrash_limiar, args.swap_max)
    if not args.forca and not ocioso:
        ck["status"] = "adiado_nao_ocioso"
        _checkpoint(ck)
        return _envelope("ciclo", run_id, ocioso, motivos,
                         time.monotonic() - t0, args.budget,
                         "adiado_nao_ocioso", [], "", ("", "", ""), 0,
                         "guarda-costas adiou: casa ocupada"), 0
    deadline = t0 + args.budget
    selecao = ETAPAS if args.etapas is None else tuple(
        e for e in ETAPAS if e in [x.strip() for x in args.etapas.split(",")])
    etapas, detalhes = [], {}
    for nome in selecao:
        restante = deadline - time.monotonic()
        if restante <= MIN_ETAPA:
            etapas.append({"nome": nome, "status": "pulada_budget",
                           "duracao_s": 0.0,
                           "resumo": "budget restante %.1fs < %.0fs" % (
                               restante, MIN_ETAPA)})
            ck["etapas"] = etapas
            _checkpoint(ck)
            continue
        te = time.monotonic()
        cap = min(restante, CAPS[nome])
        try:
            st, resumo, extra = STAGES[nome](ctx, cap)
            detalhes[nome] = extra or {}
        except subprocess.TimeoutExpired:
            st, resumo = "interrompida_budget", "%s: timeout %.0fs" % (nome, cap)
        except Exception as e:                                  # noqa: BLE001
            st, resumo = "falha_etapa", "%s: %s" % (nome, _sanear(e))
        etapas.append({"nome": nome, "status": st,
                       "duracao_s": round(time.monotonic() - te, 2),
                       "resumo": _sanear(resumo)})
        ck["etapas"] = etapas
        _checkpoint(ck)
    excedido = any(e["status"] in ("pulada_budget", "interrompida_budget")
                   for e in etapas)
    falhas = sum(1 for e in etapas if e["status"] == "falha_etapa")
    status = ("budget_excedido" if excedido else
              "completa_com_falhas" if falhas else "completa")
    rel_path = ""
    try:
        rel_path = _escrever_corrida(ctx, status, time.monotonic() - t0,
                                     etapas, detalhes, ocioso, motivos)
    except OSError as e:
        status = "falha_operacional"
        motivo = "relatorio nao escrito: %s" % _sanear(e)
    else:
        motivo = "corrida %s" % status
    ev, rota, aviso = _emitir_spine(
        ctx["vault"], "SLEEP_CICLO", run_id, str(rel_path),
        {"status": status, "etapas": len(etapas),
         "orfaos": detalhes.get("orfaos", {}).get("orfaos", 0),
         "promocoes": detalhes.get("inbox_promocao", {}).get("promocoes", 0),
         "sync_drift": detalhes.get("sync", {}).get("sync_drift", False),
         "dial": detalhes.get("dial", {}).get("dial_veredito", ""),
         "forca": bool(args.forca), "motivos_gate": motivos[:4]})
    ck["status"] = status
    _checkpoint(ck)
    out = _envelope("ciclo", run_id, ocioso, motivos, time.monotonic() - t0,
                    args.budget, status, etapas, str(rel_path),
                    (ev, rota, aviso), 0, motivo,
                    ok=(status != "falha_operacional"))
    return out, (1 if status == "falha_operacional" else 0)


def cmd_sonho(args):
    t0 = time.monotonic()
    run_id = uuid.uuid4().hex[:12]
    try:
        os.nice(19)
    except OSError:
        pass
    data = args.data or _hoje()
    vault = Path(args.vault)
    rel_dir = Path(args.relatorio_dir) if args.relatorio_dir \
        else vault / "pending_review"
    notas, ini, fim = _notas_janela(vault, data, args.dias)
    pares = _pares_sonho(notas, args.max_pares) if notas else []
    dest = rel_dir / ("sonho-%s.md" % data)
    escreveu = False
    if dest.exists():
        motivo = "sonho-%s.md ja existe — nao reescrito (idempotente)" % data
    else:
        L = ["# Sonho estruturado — pares contraditórios (%s)" % data, "",
             "> Órgão E (sono-cognitivo). Síntese barata por marcadores",
             "> (grep simples): recusa/beco/morto vs reaberto/vivo. Janela:",
             "> %d dias (%s..%s) · %d notas vasculhadas · %d pares." % (
                 args.dias, ini.isoformat(), fim.isoformat(), len(notas),
                 len(pares)), "> **O sonho NUNCA conclui — apresenta ao HUMANO.**",
             ""]
        for i, pr in enumerate(pares, 1):
            L += ["### Par %d — [[%s]] (%s) × [[%s]] (%s)" % (
                i, pr["neg"].stem, pr["neg_data"].isoformat(),
                pr["pos"].stem, pr["pos_data"].isoformat()),
                "- contra: \"%s\" — `%s`:L%d" % (
                    pr["neg_q"], pr["neg"].as_posix(), pr["neg_ln"]),
                "- contra-peso: \"%s\" — `%s`:L%d" % (
                    pr["pos_q"], pr["pos"].as_posix(), pr["pos_ln"]),
                "- tokens compartilhados: %s%s" % (
                    ", ".join(pr["comum"][:6]),
                    " · supersedes declarado" if pr["sup"] else ""),
                "- **decisão: HUMANO** — qual versão vale? (o vault não decide)",
                ""]
        if not pares:
            L += ["Nenhum par contraditório na janela — a semana está coerente "
                  "(ou os marcadores não viram nada).", ""]
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("\n".join(L), encoding="utf-8")
            escreveu = True
            motivo = "%d pares apresentados" % len(pares)
        except OSError as e:
            motivo = "relatorio nao escrito: %s" % _sanear(e)
    ev, rota, aviso = _emitir_spine(vault, "SLEEP_SONHO", run_id, str(dest),
                                    {"pares": len(pares), "data": data,
                                     "janela_dias": args.dias})
    out = _envelope("sonho", run_id, False, [], time.monotonic() - t0,
                    args.budget, "completa", [], str(dest),
                    (ev, rota, aviso), len(pares), motivo)
    return out, 0


def _fixture_selftest(quente: bool) -> Path:
    nome = "gate-%s" % ("quente" if quente else "frio")
    fx = Path("/tmp/opencode/sono-selftest-fx")
    d = fx / nome
    d.mkdir(parents=True, exist_ok=True)
    (d / "processes.txt").write_text("opencode\n" if quente else "",
                                     encoding="utf-8")
    (d / "loadavg.txt").write_text("0.42 0.50 0.49 1/900 1\n", encoding="utf-8")
    (d / "nproc.txt").write_text("36\n", encoding="utf-8")
    (d / "comfy-dead.txt").write_text("morto\n", encoding="utf-8")
    (d / "vmstat-1.txt").write_text("pswpin 10\npswpout 10\n", encoding="utf-8")
    (d / "vmstat-2.txt").write_text("pswpin 10\npswpout 11\n", encoding="utf-8")
    (d / "meminfo.txt").write_text(
        "SwapTotal: 32663548 kB\nSwapFree: 32000000 kB\n", encoding="utf-8")
    return d


def cmd_selftest(args):
    t0 = time.monotonic()
    run_id = uuid.uuid4().hex[:12]
    checks = []
    ocioso_q, mot_q = _gate(str(_fixture_selftest(True)))
    checks.append(("gate_quente_nao_ocioso", not ocioso_q and bool(mot_q)))
    ocioso_f, mot_f = _gate(str(_fixture_selftest(False)))
    checks.append(("gate_frio_ocioso", ocioso_f and not mot_f))
    vazio = Path("/tmp/opencode/sono-selftest-fx/gate-vazio")
    vazio.mkdir(parents=True, exist_ok=True)
    ocioso_v, mot_v = _gate(str(vazio))
    checks.append(("failclosed_dado_ausente", not ocioso_v))
    checks.append(("marcador_neg", _contar(_norm("H3 é beco sem saída — REFUTADO"),
                                           "beco sem saida") == 1))
    checks.append(("marcador_pos_inviavel_guard",
                   _contar(_norm("inviável"), "viavel") == 0
                   and _contar(_norm("viável e reaberto"), "viavel") == 1))
    ok = all(c[1] for c in checks)
    motivo = "selftest: %s — %s" % (
        "PASSOU" if ok else "FALHOU",
        "; ".join("%s:%s" % (n, "ok" if r else "FALHOU") for n, r in checks))
    out = _envelope("selftest", run_id, ocioso_f, mot_f, time.monotonic() - t0,
                    0, "na" if ok else "falha_operacional", [], "", ("", "", ""),
                    0, motivo, ok=ok)
    return out, (0 if ok else 1)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="sono-cognitivo",
        description="Órgão E — cognição inerte da mente-coletiva-vault "
                    "(idle-gate + ciclo de sono + sonho estruturado)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def _flags_gate(p):
        p.add_argument("--fixture", help="dir de fixture do gate (teste)")
        p.add_argument("--limiar-cpu", type=float)
        p.add_argument("--comfy-url", default=None)
        p.add_argument("--thrash-limiar", type=float)
        p.add_argument("--swap-max", type=float)

    pg = sub.add_parser("gate", help="veredito {ocioso, motivos[]} em <5s")
    _flags_gate(pg)

    pc = sub.add_parser("ciclo", help="ciclo de sono (budget duro default 20min)")
    _flags_gate(pc)
    pc.add_argument("--budget", type=float, default=1200.0)
    pc.add_argument("--forca", action="store_true",
                    help="roda mesmo sem ocioso (forja/teste — registra motivos)")
    pc.add_argument("--vault", default=str(VAULT_DEFAULT))
    pc.add_argument("--relatorio-dir", default=None)
    pc.add_argument("--data", default=None, help="YYYY-MM-DD (default: hoje)")
    pc.add_argument("--etapas", default=None,
                    help="subconjunto: replay,mineracao,orfaos,inbox_promocao,"
                         "sync,dial (default: todas; \"\" = nenhuma)")
    pc.add_argument("--idade-min", type=int, default=3)
    pc.add_argument("--max-orfaos", type=int, default=10)
    pc.add_argument("--dial-dry-run", action="store_true")

    pso = sub.add_parser("sonho", help="pares contraditórios da semana (HITL)")
    pso.add_argument("--dias", type=int, default=7)
    pso.add_argument("--max-pares", type=int, default=5)
    pso.add_argument("--vault", default=str(VAULT_DEFAULT))
    pso.add_argument("--relatorio-dir", default=None)
    pso.add_argument("--data", default=None)
    pso.add_argument("--budget", type=float, default=300.0)

    sub.add_parser("selftest", help="prova barata do contrato (sem vault)")
    args = ap.parse_args(argv)

    try:
        g = carregar_grammar()
    except Exception as e:                                  # noqa: BLE001
        print("erro: schema.gbnf nao compila — bug da skill: %s" % e,
              file=sys.stderr)
        return 3
    if args.cmd == "gate":
        out, code = cmd_gate(args)
    elif args.cmd == "ciclo":
        out, code = cmd_ciclo(args)
    elif args.cmd == "sonho":
        out, code = cmd_sonho(args)
    else:
        out, code = cmd_selftest(args)
    saida = json.dumps(out, ensure_ascii=False)
    if g is not None and not g.match(saida):
        print("erro: saida violou schema.gbnf — bug no sono-cognitivo, "
              "nada de JSON solto", file=sys.stderr)
        return 3
    print(saida, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
