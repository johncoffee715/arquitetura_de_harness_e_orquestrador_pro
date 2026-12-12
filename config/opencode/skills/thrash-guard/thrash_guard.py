#!/usr/bin/env python3
"""
thrash-guard — watcher de ABORTO <10min em swap-thrash (FORJA #4).

GAP (2026-08-31, 3× >1h perdidos): swap-thrash silencioso degradou o 35B a
~0.1-0.5 t/s por mais de 1h antes do crash, ALUCINOU diffs de subagentes com
backend em swap e só morreu no timeout. Este watcher encurta o preço do erro
de >1h para <10min: detecta swap intenso sustentado + alvo asfixiando a RAM
e emite UM SIGTERM — só no perfil execute e só em processo com
THRASH_GUARD_TAG=1 no environ (fail-closed por identidade, 5 camadas).

Sinais (os 3 do packet):
  1. taxa swap-in+swap-out (pswpin/pswpout de /proc/vmstat) >= 4 MB/s;
  2. %mem do processo-alvo = (VmRSS+VmSwap)/MemTotal >= 20%
     (footprint, não RSS cru — na lição real o RSS era 213MB porque os pesos
      estavam TODOS em swap);
  3. tempo desde o início do swap intenso >= janela (240s default).
Bound: abordo pior caso = window + 2*poll = 270s < 600s (budget_s).

Perfis:
  audit (DEFAULT, seguro): só reporta (would_abort_audit no JSONL), NUNCA mata.
  execute: vive junto ao job pesado; ao satisfazer a janela re-verifica a tag
           NO INSTANTE da decisão e manda SIGTERM no alvo.

Uso:
  THRASH_GUARD_TAG=1 llama-server ... &
  python3 thrash_guard.py --profile execute --pid $! &
  python3 thrash_guard.py --profile audit --scan          # hook de sessão
  python3 thrash_guard.py --hook-session-start            # auto-daemon audit

Exit codes: 0 normal · 1 erro · 2 no_target/invalido · 42 abort_execute ·
43 refused_no_tag · 44 would_abort_audit (--once-verify)
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
if str(SKILL_DIR) not in sys.path:
    sys.path.insert(0, str(SKILL_DIR))

from mecanica import Evidence, DecisionRecord, load_defaults, validate_record  # noqa: E402

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_TARGET = 2
EXIT_ABORT = 42
EXIT_REFUSED = 43
EXIT_WOULD_ABORT = 44

PAGE = 4096
MB = 1024 * 1024


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


# ------------------------------------------------------------------ parsers

def parse_vmstat_text(text: str) -> tuple[int, int]:
    """(pswpin, pswpout) em PÁGINAS de /proc/vmstat."""
    pin = pout = 0
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2:
            if parts[0] == "pswpin":
                pin = int(parts[1])
            elif parts[0] == "pswpout":
                pout = int(parts[1])
    return pin, pout


def parse_meminfo_text(text: str) -> dict:
    out = {"mem_total_kb": 0, "swap_total_kb": 0, "swap_free_kb": 0}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in ("MemTotal:", "SwapTotal:", "SwapFree:"):
            key = {"MemTotal:": "mem_total_kb", "SwapTotal:": "swap_total_kb",
                   "SwapFree:": "swap_free_kb"}[parts[0]]
            out[key] = int(parts[1])
    return out


def parse_status_text(text: str) -> dict:
    out = {"name": "?", "vmrss_kb": 0, "vmswap_kb": 0}
    for line in text.splitlines():
        if line.startswith("Name:"):
            out["name"] = line.split(":", 1)[1].strip()
        elif line.startswith("VmRSS:"):
            out["vmrss_kb"] = int(line.split()[1])
        elif line.startswith("VmSwap:"):
            out["vmswap_kb"] = int(line.split()[1])
    return out


def read_env_dict_bytes(raw: bytes) -> dict:
    env = {}
    for item in raw.split(b"\0"):
        if b"=" in item:
            k, _, v = item.partition(b"=")
            try:
                env[k.decode("utf-8", "replace")] = v.decode("utf-8", "replace")
            except Exception:
                continue
    return env


# ------------------------------------------------------------------ config

class Config:
    """Defaults do gabarito.json < env THRASH_GUARD_* < flags (flags vencem)."""

    def __init__(self, **overrides):
        d = load_defaults()
        self.profile = overrides.get("profile") or os.environ.get(
            "THRASH_GUARD_PROFILE", d["profile"])
        self.poll_s = float(overrides.get("poll_s") or os.environ.get(
            "THRASH_GUARD_POLL_SEC", d["poll_s"]))
        self.window_s = float(overrides.get("window_s") or os.environ.get(
            "THRASH_GUARD_WINDOW_SEC", d["window_s"]))
        self.swap_rate_mb_s = float(overrides.get("swap_rate_mb_s") or os.environ.get(
            "THRASH_GUARD_SWAP_RATE_MB", d["swap_rate_mb_s"]))
        self.mem_pct = float(overrides.get("mem_pct") or os.environ.get(
            "THRASH_GUARD_MEM_PCT", d["mem_pct"]))
        self.tag_env = str(overrides.get("tag_env") or os.environ.get(
            "THRASH_GUARD_TAG_ENV", d["tag_env"]))
        self.tag_value = str(overrides.get("tag_value") or os.environ.get(
            "THRASH_GUARD_TAG_VALUE", d["tag_value"]))
        self.log = str(overrides.get("log") or os.environ.get(
            "THRASH_GUARD_LOG", d["log"]))
        self.budget_s = float(overrides.get("budget_s") or os.environ.get(
            "THRASH_GUARD_BUDGET_S", d["budget_s"]))
        self.max_runtime_s = float(overrides.get("max_runtime") or os.environ.get(
            "THRASH_GUARD_MAX_RUNTIME_SEC", d.get("max_runtime_s", 0)))
        self.lesson_ref = d["lesson_ref"]

        root = os.environ.get("THRASH_GUARD_PROC_ROOT", "/proc")
        self.proc_root = Path(root)
        self.vmstat_path = Path(os.environ.get("THRASH_GUARD_VMSTAT",
                                              str(self.proc_root / "vmstat")))
        self.meminfo_path = Path(os.environ.get("THRASH_GUARD_MEMINFO",
                                                str(self.proc_root / "meminfo")))
        self.clock_file = os.environ.get("THRASH_GUARD_CLOCK")  # None => relógio real

    def status_path(self, pid: int) -> Path:
        return self.proc_root / str(pid) / "status"

    def environ_path(self, pid: int) -> Path:
        return self.proc_root / str(pid) / "environ"

    def bound_worst_case_s(self) -> float:
        return self.window_s + 2 * self.poll_s


def read_clock(cfg: Config) -> float:
    if cfg.clock_file:
        try:
            return float(Path(cfg.clock_file).read_text().strip())
        except Exception:
            return time.time()
    return time.time()


# ------------------------------------------------------------------ logging

class JsonlLog:
    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, record: dict) -> DecisionRecord:
        rec = validate_record(record)  # R77: sem validação não escreve
        with self.path.open("a", encoding="utf-8") as f:
            f.write(rec.model_dump_json() + "\n")
        return rec


def make_evidence(cfg: Config, *, swap_in, swap_out, footprint_mb, mem_pct,
                  thrash_started_vt, thrash_duration_s) -> dict:
    return {
        "swap_in_mb_s": round(swap_in, 2),
        "swap_out_mb_s": round(swap_out, 2),
        "swap_rate_mb_s": round(swap_in + swap_out, 2),
        "threshold_swap_mb_s": cfg.swap_rate_mb_s,
        "footprint_mb": round(footprint_mb, 1),
        "mem_pct": round(mem_pct, 1),
        "threshold_mem_pct": cfg.mem_pct,
        "thrash_started_vt": (round(thrash_started_vt, 3)
                              if thrash_started_vt is not None else None),
        "thrash_duration_s": (round(thrash_duration_s, 1)
                              if thrash_duration_s is not None else None),
        "window_s": cfg.window_s,
    }


def base_record(cfg: Config, pid, event, reason, evidence, action="none",
                tag_verified=None) -> dict:
    return {
        "ts": now_iso(), "vt": 0.0, "event": event, "profile": cfg.profile,
        "pid": pid, "tag_env": cfg.tag_env, "tag_verified": tag_verified,
        "reason": reason, "evidence": evidence, "budget_s": cfg.budget_s,
        "lesson_ref": cfg.lesson_ref, "action": action,
    }


# ------------------------------------------------------------------ core

class Obs:
    __slots__ = ("vt", "pswpin", "pswpout", "footprint_mb", "mem_pct",
                 "rate_in_mb_s", "rate_out_mb_s")


def sample(cfg: Config, pid: int, prev: Obs | None) -> Obs | None:
    """Lê os sinais e deriva taxas; None se relógio congelado (replay parado)."""
    o = Obs()
    o.vt = read_clock(cfg)
    try:
        o.pswpin, o.pswpout = parse_vmstat_text(cfg.vmstat_path.read_text())
        mi = parse_meminfo_text(cfg.meminfo_path.read_text())
        st = parse_status_text(cfg.status_path(pid).read_text())
    except OSError:
        return None
    o.footprint_mb = (st["vmrss_kb"] + st["vmswap_kb"]) / 1024.0
    mem_total_mb = mi["mem_total_kb"] / 1024.0
    o.mem_pct = (o.footprint_mb / mem_total_mb * 100.0) if mem_total_mb > 0 else 0.0

    if prev is None:
        o.rate_in_mb_s = 0.0
        o.rate_out_mb_s = 0.0
        return o
    dt = o.vt - prev.vt
    if dt <= 0:
        return None  # relógio congelado — sem amostra nova de taxa
    din = o.pswpin - prev.pswpin
    dout = o.pswpout - prev.pswpout
    if din < 0 or dout < 0:  # reboot/contador resetado
        din = dout = 0
    o.rate_in_mb_s = max(0.0, din * PAGE / MB / dt)
    o.rate_out_mb_s = max(0.0, dout * PAGE / MB / dt)
    return o


def scan_tagged(cfg: Config) -> int | None:
    """Elege o processo COM tag e MAIOR footprint (o job pesado)."""
    best_pid, best_fp = None, -1
    try:
        entries = list(cfg.proc_root.iterdir())
    except OSError:
        return None
    for d in entries:
        if not d.name.isdigit():
            continue
        try:
            env = read_env_dict_bytes((d / "environ").read_bytes())
            if env.get(cfg.tag_env) != cfg.tag_value:
                continue
            st = parse_status_text((d / "status").read_text())
            fp = st["vmrss_kb"] + st["vmswap_kb"]
        except OSError:
            continue  # sem permissão/sem acesso => não consegue verificar => NUNCA elege
        if fp > best_fp:
            best_pid, best_fp = int(d.name), fp
    return best_pid


def execute_abort(pid: int, cfg: Config, evidence: dict):
    """Decisão EXECUTE com re-verificação de identidade no instante do kill.

    Camadas fail-closed: pid<=1 nunca; self nunca; tag re-lida AGORA (TOCTOU);
    sem tag => recusa 43 SEM matar; só então SIGTERM (nunca SIGKILL).
    """
    if pid is None or pid <= 1 or pid == os.getpid():
        rec = base_record(cfg, max(pid or 0, 1), "invalid_target",
                          "pid<=1 ou o próprio watcher — piso de segurança",
                          evidence, tag_verified=False)
        return EXIT_NO_TARGET, rec
    try:
        env = read_env_dict_bytes(cfg.environ_path(pid).read_bytes())
        tagged = env.get(cfg.tag_env) == cfg.tag_value
    except OSError:
        tagged = False  # não consegue ler => NÃO mata (fail-closed)
    if not tagged:
        rec = base_record(cfg, pid, "refused_no_tag",
                          f"sem {cfg.tag_env}={cfg.tag_value} no environ — "
                          "fail-closed por identidade, ninguém morre",
                          evidence, tag_verified=False)
        return EXIT_REFUSED, rec
    try:
        os.kill(pid, signal.SIGTERM)
        rec = base_record(cfg, pid, "abort_execute",
                          "swap intenso sustentado + alvo asfixiando a RAM "
                          "dentro do orçamento <10min",
                          evidence, action="SIGTERM", tag_verified=True)
        return EXIT_ABORT, rec
    except ProcessLookupError:
        rec = base_record(cfg, pid, "target_exit",
                          "alvo sumiu antes do SIGTERM", evidence)
        return EXIT_OK, rec
    except PermissionError as e:
        rec = base_record(cfg, pid, "invalid_target", f"sem permissão: {e}",
                          evidence, tag_verified=True)
        return EXIT_NO_TARGET, rec


def pid_alive(cfg: Config, pid: int) -> bool:
    return cfg.proc_root.joinpath(str(pid)).exists()


# ------------------------------------------------------------------ watcher

def watch(cfg: Config, pid: int) -> int:
    log = JsonlLog(cfg.log)
    log.emit(base_record(cfg, pid, "started",
                         f"perfis: audit=nunca mata; limiares "
                         f"swap>={cfg.swap_rate_mb_s}MB/s e mem>={cfg.mem_pct}%; "
                         f"pior caso abordo={cfg.bound_worst_case_s():.0f}s "
                         f"< budget={cfg.budget_s:.0f}s", None))
    prev: Obs | None = None
    thrash_started_vt: float | None = None
    audit_reported = False
    t0 = time.monotonic()

    while True:
        if cfg.max_runtime_s > 0 and (time.monotonic() - t0) > cfg.max_runtime_s:
            log.emit(base_record(cfg, pid, "max_runtime",
                                 "coleira de segurança do watcher", None))
            return EXIT_OK
        if not pid_alive(cfg, pid):
            log.emit(base_record(cfg, pid, "target_exit",
                                 "processo-alvo encerrou normalmente", None))
            return EXIT_OK

        o = sample(cfg, pid, prev)
        if o is not None:
            rate = o.rate_in_mb_s + o.rate_out_mb_s
            intense = (rate >= cfg.swap_rate_mb_s and o.mem_pct >= cfg.mem_pct)

            # 1. máquina de episódios: abre/fecha a janela de swap intenso
            episode_event = None
            if intense and thrash_started_vt is None:
                thrash_started_vt = o.vt
                audit_reported = False
                episode_event = ("thrash_start",
                                 "swap intenso detectado — janela aberta")
            elif not intense and thrash_started_vt is not None:
                thrash_started_vt = None  # alívio encerra episódio (viés: NÃO matar)
                audit_reported = False
                episode_event = ("thrash_relief",
                                 "taxa caiu abaixo do limiar — episódio encerrado")

            dur = (o.vt - thrash_started_vt) if thrash_started_vt is not None else None
            ev = make_evidence(cfg, swap_in=o.rate_in_mb_s, swap_out=o.rate_out_mb_s,
                               footprint_mb=o.footprint_mb, mem_pct=o.mem_pct,
                               thrash_started_vt=thrash_started_vt,
                               thrash_duration_s=dur)
            if episode_event is not None:
                rec = base_record(cfg, pid, episode_event[0], episode_event[1], ev)
                rec["vt"] = round(o.vt, 3)
                log.emit(rec)

            # 2. decisão: janela sustentada => abortar/reportar/recusar
            if intense and dur is not None and dur >= cfg.window_s:
                if cfg.profile == "audit":
                    if not audit_reported:
                        rec = base_record(cfg, pid, "would_abort_audit",
                                          "audit: teria abortado — "
                                          "perfil audit NUNCA mata",
                                          ev, tag_verified=True)
                        rec["vt"] = round(o.vt, 3)
                        log.emit(rec)
                        audit_reported = True
                    rec = base_record(cfg, pid, "obs", "audit_hold", ev)
                    rec["vt"] = round(o.vt, 3)
                    log.emit(rec)
                else:
                    rc, rec = execute_abort(pid, cfg, ev)
                    rec["vt"] = round(o.vt, 3)
                    log.emit(rec)
                    return rc
            else:
                reason = ("thrash_sustained" if thrash_started_vt is not None
                          else "swap_below_threshold")
                rec = base_record(cfg, pid, "obs", reason, ev)
                rec["vt"] = round(o.vt, 3)
                log.emit(rec)
            prev = o
        time.sleep(cfg.poll_s)


# ------------------------------------------------------------------ hook

def hook_session_start(cfg: Config) -> int:
    """Entry-point de hook opencode.jsonc (session.start): sobe daemon AUDIT
    (nunca mata) como watcher de sessão e retorna IMEDIATAMENTE (não bloqueia
    o boot da sessão). Re-executar quando já vivo é no-op."""
    run_dir = Path("/tmp/opencode/thrash-guard")
    run_dir.mkdir(parents=True, exist_ok=True)
    pidfile = run_dir / "audit-watcher.pid"
    if pidfile.exists():
        try:
            old = int(pidfile.read_text().strip())
            os.kill(old, 0)
            print(f"thrash-guard: audit watcher já vivo pid={old} (nada a fazer)")
            return EXIT_OK
        except (ValueError, ProcessLookupError, PermissionError):
            pass
    daemon_log = run_dir / "session-audit.jsonl"
    out = (run_dir / "daemon.out").open("ab")
    p = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--profile", "audit",
         "--scan", "--log", str(daemon_log), "--max-runtime", "3600"],
        stdout=out, stderr=out, start_new_session=True)
    pidfile.write_text(str(p.pid))
    print(f"thrash-guard: audit watcher pid={p.pid} profile=audit "
          f"(NUNCA mata) log={daemon_log}")
    return EXIT_OK


# ------------------------------------------------------------------ cli

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="thrash-guard",
                                 description="watcher de abordo <10min em swap-thrash")
    ap.add_argument("--profile", choices=["audit", "execute"],
                    help="audit (default, só reporta) | execute (mata alvo com tag)")
    ap.add_argument("--pid", type=int, help="pid do processo-alvo (com tag)")
    ap.add_argument("--scan", action="store_true",
                    help="elegir automaticamente o maior processo com tag")
    ap.add_argument("--poll", type=float, dest="poll_s")
    ap.add_argument("--window", type=float, dest="window_s")
    ap.add_argument("--log")
    ap.add_argument("--max-runtime", type=float,
                    help="coleira real em segundos (0 = sem coleira)")
    ap.add_argument("--hook-session-start", action="store_true",
                    help="entrada para hook opencode.jsonc (daemon audit)")
    args = ap.parse_args(argv)

    try:
        cfg = Config(profile=args.profile, poll_s=args.poll_s,
                     window_s=args.window_s, log=args.log,
                     max_runtime=args.max_runtime)
        if args.hook_session_start:
            return hook_session_start(cfg)
        pid = args.pid
        if args.scan or pid is None:
            pid = scan_tagged(cfg)
            if pid is None:
                log = JsonlLog(cfg.log)
                log.emit(base_record(cfg, None, "no_target",
                                     "nenhum processo com "
                                     f"{cfg.tag_env}={cfg.tag_value}", None))
                print(f"thrash-guard: nenhum processo marcado com "
                      f"{cfg.tag_env}={cfg.tag_value} — nada a vigiar")
                return EXIT_NO_TARGET
        if pid <= 1:
            print("thrash-guard: pid inválido (<=1) — recusado", file=sys.stderr)
            return EXIT_NO_TARGET
        return watch(cfg, pid)
    except KeyboardInterrupt:
        return EXIT_OK
    except Exception as e:  # erro bruto propagado no contrato
        print(f"thrash-guard ERRO: {e}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
