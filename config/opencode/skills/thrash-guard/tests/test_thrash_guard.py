#!/usr/bin/env python3
"""Testes FALSIFICÁVEIS — thrash-guard (FORJA #4, newsletter, exatos).

Critérios do packet:
  1. Cenário GGUF em thrash  => watcher EXECUTE aborta (SIGTERM real) com
     'tempo desde início do swap intenso' < 10min (600s) no relógio do replay.
  2. Wan canônico (cabe na VRAM) => NUNCA aborta: replay completo de 1080s
     (vigia-wan9.log), processo-alvo VIVO no fim, zero decisões de abordo.
  3. Fail-closed por identidade: sem THRASH_GUARD_TAG=1 => NUNCA mata (43).
  4. Perfil audit (DEFAULT) => só reporta (would_abort), NUNCA mata.
  5. Invariante de orçamento: defaults garantem abordo < 600s (window+2*poll).

Fixture: 100% fake-/proc via env — ZERO estresse real de máquina (<< 512MB).
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL_DIR))
sys.path.insert(0, str(TESTS_DIR))

import fixture_replay as fx  # noqa: E402
import thrash_guard as tg  # noqa: E402
from mecanica import load_defaults, validate_record  # noqa: E402

MOTOR = SKILL_DIR / "thrash_guard.py"


# ---------------------------------------------------------------- helpers

def spawn_victim(tagged: bool):
    """Processo-alvo REAL (sleep) — a morte/vida dele é o sinal falsificável."""
    env = {k: v for k, v in os.environ.items() if k != "THRASH_GUARD_TAG"}
    env["PATH"] = os.environ.get("PATH", "/usr/bin:/bin")
    if tagged:
        env["THRASH_GUARD_TAG"] = "1"
    return subprocess.Popen(["sleep", "600"], env=env)


def run_guard(tmp_path, pid, profile=None, window=None, max_runtime="25",
              timeout=90, extra_env=None):
    """Roda o watcher como subprocesso REAL apontando para o /proc falso."""
    env = os.environ.copy()
    env.update({
        "THRASH_GUARD_PROC_ROOT": str(tmp_path / "proc"),
        "THRASH_GUARD_VMSTAT": str(tmp_path / "vmstat"),
        "THRASH_GUARD_MEMINFO": str(tmp_path / "meminfo"),
        "THRASH_GUARD_CLOCK": str(tmp_path / "clock"),
        "THRASH_GUARD_LOG": str(tmp_path / "decisions.jsonl"),
        "THRASH_GUARD_POLL_SEC": "0.4",
        "THRASH_GUARD_MAX_RUNTIME_SEC": max_runtime,
    })
    if window is not None:
        env["THRASH_GUARD_WINDOW_SEC"] = str(window)
    if extra_env:
        env.update(extra_env)
    cmd = [sys.executable, str(MOTOR), "--pid", str(pid)]
    if profile:
        cmd += ["--profile", profile]
    return subprocess.run(cmd, env=env, capture_output=True,
                          text=True, timeout=timeout)


def load_log(tmp_path):
    p = tmp_path / "decisions.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


# ---------------------------------------------------------------- cenário 1

def test_gguf_thrash_aborts_under_10min(tmp_path):
    """GGUF em thrash => SIGTERM real <10min (vt), com linha causal completa."""
    victim = spawn_victim(tagged=True)
    try:
        d = fx.Director(tmp_path, fx.GGUF_THRASH, pid=victim.pid,
                        tagged=True, speed=80.0)
        d.start()
        time.sleep(0.3)
        r = run_guard(tmp_path, victim.pid, profile="execute", timeout=60)
        d.stop()

        assert r.returncode == tg.EXIT_ABORT, f"stdout={r.stdout} stderr={r.stderr}"
        victim.wait(timeout=10)
        assert victim.returncode == -signal.SIGTERM, "alvo não morreu por SIGTERM"

        lines = load_log(tmp_path)
        events = [l["event"] for l in lines]
        assert "thrash_start" in events, "sem marcação do início do swap intenso"
        aborts = [l for l in lines if l["event"] == "abort_execute"]
        assert len(aborts) == 1
        a = aborts[0]
        assert a["tag_verified"] is True
        assert a["action"] == "SIGTERM"
        assert a["profile"] == "execute"
        assert a["lesson_ref"].endswith("2026-08-31-35b-swap-thrash.md")
        assert a["budget_s"] == 600.0
        ev = a["evidence"]
        # newsletter EXATO: abordo < 10min desde o início do swap intenso
        assert 240.0 <= ev["thrash_duration_s"] < 600.0, ev["thrash_duration_s"]
        assert ev["swap_rate_mb_s"] >= ev["threshold_swap_mb_s"]
        assert ev["mem_pct"] >= ev["threshold_mem_pct"]
        assert ev["thrash_started_vt"] is not None
        # todos os 3 sinais monitorados presentes na linha causal
        for k in ("swap_rate_mb_s", "mem_pct", "thrash_duration_s"):
            assert k in ev
    finally:
        if victim.poll() is None:
            victim.kill()
            victim.wait(timeout=5)


# ---------------------------------------------------------------- cenário 2

def test_wan_canonico_never_aborts(tmp_path):
    """Replay integral do Wan canônico (1080s vt) => NUNCA aborta; alvo vivo."""
    victim = spawn_victim(tagged=True)
    try:
        d = fx.Director(tmp_path, fx.WAN_CANONICO, pid=victim.pid,
                        tagged=True, speed=80.0)  # 1080/80 ≈ 13.5s reais
        d.start()
        time.sleep(0.3)
        r = run_guard(tmp_path, victim.pid, profile="execute",
                      max_runtime="25", timeout=60)
        d.stop()

        assert r.returncode == 0, f"stdout={r.stdout} stderr={r.stderr}"
        assert victim.poll() is None, "alvo foi morto — Wan NUNCA aborta (falsificado!)"

        lines = load_log(tmp_path)
        events = {l["event"] for l in lines}
        forbidden = {"thrash_start", "would_abort_audit", "abort_execute",
                     "refused_no_tag", "invalid_target"}
        assert not (events & forbidden), f"decisão indevida: {events & forbidden}"

        obs = [l for l in lines if l["event"] == "obs" and l["evidence"]]
        assert len(obs) >= 8, "replay insuficiente"
        peak = max(o["evidence"]["swap_rate_mb_s"] for o in obs)
        assert peak < 4.0, f"taxa swap do Wan canônico acima do limiar? {peak}"
        assert max(o["evidence"]["mem_pct"] for o in obs) < 20.0
        assert max(l["vt"] for l in lines) >= 1000.0, "replay não cobriu os 1080s"
    finally:
        if victim.poll() is None:
            victim.terminate()
            victim.wait(timeout=5)


# ---------------------------------------------------------------- fail-closed

def test_execute_refuses_untagged_fail_closed(tmp_path):
    """Thrash idêntico, mas alvo SEM tag => recusa (43) e NINGUÉM morre."""
    victim = spawn_victim(tagged=False)
    try:
        d = fx.Director(tmp_path, fx.GGUF_THRASH, pid=victim.pid,
                        tagged=False, speed=80.0)
        d.start()
        time.sleep(0.3)
        r = run_guard(tmp_path, victim.pid, profile="execute", timeout=60)
        d.stop()

        assert r.returncode == tg.EXIT_REFUSED, f"stdout={r.stdout} stderr={r.stderr}"
        assert victim.poll() is None, "matou processo SEM tag — fail-closed quebrado!"

        lines = load_log(tmp_path)
        refusals = [l for l in lines if l["event"] == "refused_no_tag"]
        assert len(refusals) == 1
        rf = refusals[0]
        assert rf["tag_verified"] is False
        assert rf["action"] == "none"
        assert rf["evidence"]["thrash_duration_s"] >= 240.0  # tinha gatilho, recusou
        assert not any(l["event"] == "abort_execute" for l in lines)
    finally:
        if victim.poll() is None:
            victim.terminate()
            victim.wait(timeout=5)


def test_audit_profile_default_never_kills(tmp_path):
    """Sem --profile => audit (default SEGURO): would_abort no log, alvo vivo."""
    victim = spawn_victim(tagged=True)
    try:
        d = fx.Director(tmp_path, fx.GGUF_THRASH, pid=victim.pid,
                        tagged=True, speed=80.0)
        d.start()
        time.sleep(0.3)
        # SEM --profile e janela curta p/ provar o comportamento rápido
        r = run_guard(tmp_path, victim.pid, window=100, max_runtime="8",
                      timeout=30)
        d.stop()

        assert r.returncode == 0, f"stdout={r.stdout} stderr={r.stderr}"
        assert victim.poll() is None, "audit matou — default não é seguro!"

        lines = load_log(tmp_path)
        would = [l for l in lines if l["event"] == "would_abort_audit"]
        assert len(would) == 1
        w = would[0]
        assert w["profile"] == "audit"
        assert w["action"] == "none"
        assert w["evidence"]["window_s"] == 100.0
        assert not any(l["event"] in ("abort_execute", "refused_no_tag")
                       for l in lines)
    finally:
        if victim.poll() is None:
            victim.terminate()
            victim.wait(timeout=5)


# ---------------------------------------------------------------- invariantes

def test_default_bound_abort_under_10min():
    """Defaults do gabarito garantem abordo < 600s: window + 2*poll < budget."""
    d = load_defaults()
    worst = d["window_s"] + 2 * d["poll_s"]
    assert worst < d["budget_s"], f"pior caso {worst}s viola o orçamento de 600s"
    assert d["profile"] == "audit", "default tem que ser audit (seguro)"
    assert d["budget_s"] == 600.0


def test_mecanica_validates_causal_line_and_rejects_drift():
    rec = {
        "ts": "2026-09-29T00:00:00+00:00", "vt": 240.0, "event": "abort_execute",
        "profile": "execute", "pid": 4242, "tag_env": "THRASH_GUARD_TAG",
        "tag_verified": True, "reason": "sustained_swap_thrash",
        "evidence": {"swap_in_mb_s": 4.0, "swap_out_mb_s": 16.0,
                     "swap_rate_mb_s": 20.0, "threshold_swap_mb_s": 4.0,
                     "footprint_mb": 20675.0, "mem_pct": 65.3,
                     "threshold_mem_pct": 20.0, "thrash_started_vt": 0.0,
                     "thrash_duration_s": 240.0, "window_s": 240.0},
        "budget_s": 600.0,
        "lesson_ref": "cerebro com IA/aprendizados/2026-08-31-35b-swap-thrash.md",
        "action": "SIGTERM",
    }
    out = validate_record(rec)
    assert out.action == "SIGTERM"

    bad = dict(rec); bad.pop("action")  # campo OBRIGATÓRIO (tag_verified é opcional por design)
    with pytest.raises(Exception):
        validate_record(bad)
    bad = dict(rec); bad["campo_inventado"] = 1
    with pytest.raises(Exception):
        validate_record(bad)


def test_gbnf_contract():
    gbnf = (SKILL_DIR / "schema.gbnf").read_text()
    assert "root ::=" in gbnf
    for f in ("ts", "vt", "event", "profile", "pid", "tag_env", "tag_verified",
              "reason", "evidence", "budget_s", "lesson_ref", "action",
              "swap_rate_mb_s", "mem_pct", "thrash_duration_s"):
        assert f'\\"{f}\\"' in gbnf, f"campo {f} ausente na gramática"  # GBNF exige \"aspas escapadas\"


# ---------------------------------------------------------------- parsers

def test_parsers_unit():
    assert tg.parse_vmstat_text("pswpin 10\npswpout 20\n") == (10, 20)
    mi = tg.parse_meminfo_text(
        "MemTotal:       32505856 kB\nSwapTotal:      8388608 kB\nSwapFree:     123 kB\n")
    assert mi == {"mem_total_kb": 32505856, "swap_total_kb": 8388608, "swap_free_kb": 123}
    st = tg.parse_status_text("Name:\tllama-server\nVmRSS:\t  218112 kB\nVmSwap:\t 20971520 kB\n")
    assert st == {"name": "llama-server", "vmrss_kb": 218112, "vmswap_kb": 20971520}
    env = tg.read_env_dict_bytes(b"PATH=/usr/bin\0THRASH_GUARD_TAG=1\0")
    assert env.get("THRASH_GUARD_TAG") == "1"


def test_real_environ_path(tmp_path):
    """Caminho REAL de produção: /proc/<pid>/environ do próprio subprocesso."""
    victim = spawn_victim(tagged=True)
    try:
        env = tg.read_env_dict_bytes(Path(f"/proc/{victim.pid}/environ").read_bytes())
        assert env.get("THRASH_GUARD_TAG") == "1"
    finally:
        victim.kill(); victim.wait(timeout=5)


def test_scan_selects_largest_footprint_tagged(tmp_path, monkeypatch):
    root = tmp_path / "proc"; root.mkdir()
    for pid, tagged, rss_kb in ((90001, True, 5 * 1024 * 1024),
                                (90002, False, 20 * 1024 * 1024),
                                (90003, True, 15 * 1024 * 1024)):
        d = root / str(pid); d.mkdir()
        (d / "environ").write_bytes(
            (b"PATH=/usr/bin\0" + (b"THRASH_GUARD_TAG=1\0" if tagged else b"")))
        (d / "status").write_text(f"Name:\tp{pid}\nVmRSS:\t{rss_kb} kB\nVmSwap:\t0 kB\n")
    monkeypatch.setenv("THRASH_GUARD_PROC_ROOT", str(root))  # scan lê o /proc FALSO
    cfg = tg.Config()
    got = tg.scan_tagged(cfg)
    assert got == 90003, "scan tem que eleger o MAIOR footprint COM tag (90002 é sem tag)"


def test_kill_refuses_pid1_and_self(monkeypatch):
    """Piso de segurança: nunca pid<=1, nunca o próprio watcher."""
    calls = []
    monkeypatch.setattr(os, "kill", lambda *a: calls.append(a))
    cfg = tg.Config()
    ev = {"swap_in_mb_s": 4.0, "swap_out_mb_s": 16.0, "swap_rate_mb_s": 20.0,
          "threshold_swap_mb_s": 4.0, "footprint_mb": 1.0, "mem_pct": 50.0,
          "threshold_mem_pct": 20.0, "thrash_started_vt": 0.0,
          "thrash_duration_s": 240.0, "window_s": 240.0}
    rc1, _ = tg.execute_abort(1, cfg, ev)
    rc0, _ = tg.execute_abort(0, cfg, ev)
    rcs, _ = tg.execute_abort(os.getpid(), cfg, ev)
    assert (rc1, rc0, rcs) == (tg.EXIT_NO_TARGET,) * 3
    assert calls == [], "os.kill foi chamado para pid inválido!"
