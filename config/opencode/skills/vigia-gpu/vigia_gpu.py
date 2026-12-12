#!/usr/bin/env python3
"""
vigia-gpu — watchdog de GPU (hwmon + rocm-smi + journal/dmesg + donos).

GAP (17/10/2026): "hwmon existe no driver, mas ninguém lê". A GPU não tinha
NENHUM vigia no harness. Dois incidentes passaram sem alarme:
  - VRAM 93% (4 slots de benchmark, sem ninguém pedir)
  - vcore cut na madrugada (classe física, sem registro)

Este vigia fecha o gap: lê hwmon sysfs (temp, freq, power, voltage) + rocm-smi
(VRAM) + journalctl/dmesg (PCI/UMC/SMU errors), detecta 5 modos de falha
ANTES de causarem crash, atribui DONO (fuser /dev/dri × /proc × mapa slots),
emite envelope canônico event-spine com auto-gate schema.gbnf, e ingesta na
espinha real com fallback --jsonl. Perfil audit (DEFAULT, seguro): só reporta,
NUNCA mata — como thrash-guard.

Sinais lidos (hwmon sysfs = fonte canônica, rocm-smi suspeito):
  temp1_input (edge)   → °C (÷1000)
  temp2_input (junction) → °C (÷1000)  ← crítico (thermal)
  temp3_input (mem)    → °C (÷1000)
  freq1_input (sclk)   → MHz (÷1e6)    ← vcore cut detection
  freq2_input (mclk)   → MHz (÷1e6)
  in0_input (vddgfx)   → V (÷1000)
  power1_input (PPT)   → W (÷1e6)
  power1_cap           → W (÷1e6)     ← power_vs_cap
  fan1_input           → RPM
  VRAM used/total      → rocm-smi (bytes)
  PCI/UMC/SMU          → journalctl -k (fallback dmesg)

Modos de falha detectados:
  1. vcore_dip: sclk < 1000 MHz sob PPT ≥ 50W (crítico)
  2. thermal: junction ≥90 aviso / ≥100 crítico; edge ≥95; mem ≥90
  3. vram_saturation: VRAM > 80% com PPT < 50W (idle) (crítico)
  4. power_vs_cap: PPT ≥ 95% cap ⇒ aviso; ≥ cap ⇒ crítico
  5. pci_error: journal/dmesg contém "PCI error", "slot reset", ...
  6. umc_smu_journal: flood UMC/SMU ≥ limiar (crítico)
  7. fonte_secundaria_indisponível: journal+dmesg inacessíveis (aviso)
  8. fonte_primaria_indisponivel: hwmon ausente/ilegível (aviso) — GAP 18/10:
     iteração marca a fonte e SEGUE; silêncio nunca vira veredito "OK".

Perfis:
  audit  (DEFAULT): só reporta (would_alert no JSONL/espinha), NUNCA mata.
  execute: como audit, mas exit code 42 se alerta crítico.

Uso:
  python3 vigia_gpu.py --once                          # audit, stdout
  python3 vigia_gpu.py --once --jsonl /tmp/vg.jsonl    # fallback local
  python3 vigia_gpu.py --loop 5                        # loop audit (N segundos)
  python3 vigia_gpu.py --profile execute --once        # exit 42 se crítico
  python3 vigia_gpu.py --selftest                      # controle positivo

Exit codes: 0 normal · 1 erro · 2 no_hwmon (--once one-shot) · 3 violação
schema (--once; no loop a iteração é contada e o loop SEGUE — watchdog não
morre por elemento ruim) · 42 alerta crítico (execute)

Contrato do loop (GAP 18/10): o --loop roda o MESMO pipeline do --once por
iteração (ler hwmon/vram/journal → donos → classify → alertas → veredito →
auto-gate schema.gbnf → emitir envelope canônico); violação de schema no emit
=> NADA escrito na iteração (exit 3 só no --once); hwmon ruim => iteração
marcada fonte_primaria_indisponivel e o loop continua vivo.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
if str(SKILL_DIR) not in sys.path:
    sys.path.insert(0, str(SKILL_DIR))

from mecanica import (  # noqa: E402
    THRESHOLDS, classify,
    ler_pci_errors_de_texto, ler_umc_smu_de_texto,
)
from donos import apurar_donos, donos_para_payload  # noqa: E402

# Import opcional do event-spine (órgão A) — nunca bloqueia se ausente.
EVENT_SPINE_MECANICA = SKILL_DIR.parent / "event-spine" / "mecanica.py"
_event_spine_mod = None
if EVENT_SPINE_MECANICA.exists():
    try:
        _spec = importlib.util.spec_from_file_location(
            "vigia_event_spine", EVENT_SPINE_MECANICA)
        _event_spine_mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_event_spine_mod)
    except Exception:
        _event_spine_mod = None

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_HWMON = 2
EXIT_VIOLACAO_SCHEMA = 3
EXIT_ALERTA_CRITICO = 42

HWMON_PATH = Path("/sys/class/drm/card0/device/hwmon")
HWMON_FALLBACK = Path("/sys/class/drm/card1/device/hwmon")

ORIGEM = "vigia-gpu"
TIPO = "gpu_watchdog"
VAULT_EVENTS = Path("{{WORKSPACE}}/cerebro com IA/events")

# ---------------------------------------------------------------------------
# EVENTO REAL "vcore cut" #2 (2026-10-17 18:41–19:00, boot -1 18:59:21) —
# strings do kernel capturadas do journalctl -k -b -1 (fonte: briefing do
# dono). Usadas pelo selftest como controle positivo com o texto do crash;
# o flood UMC aparece repetido como apareceu no evento.
# ---------------------------------------------------------------------------
JOURNAL_EVENTO_REAL = "\n".join([
    "out 17 18:41:22 cachyos kernel: amdgpu: [powerplay] Failed to send message 0x2d, response 0xffffffff",
    "out 17 18:41:22 cachyos kernel: amdgpu: [powerplay] Failed to send message 0x2d, response 0xffffffff",
    "out 17 18:41:23 cachyos kernel: amdgpu: [powerplay] Failed to send message 0x10, response 0xffffffff",
    "out 17 18:41:23 cachyos kernel: amdgpu: [powerplay] Failed to send message 0x10, response 0xffffffff",
    "out 17 18:41:24 cachyos kernel: [12345.678901] amdgpu: 16776960 correctable hardware errors detected in umc block",
    "out 17 18:41:24 cachyos kernel: [12345.678902] amdgpu: 128 uncorrectable hardware errors detected in umc block",
    "out 17 18:41:25 cachyos kernel: amdgpu: [powerplay] Failed to export SMU metrics table!",
    "out 17 18:41:26 cachyos kernel: [12345.678903] amdgpu: 16776960 correctable hardware errors detected in umc block",
    "out 17 18:41:26 cachyos kernel: [12345.678904] amdgpu: 128 uncorrectable hardware errors detected in umc block",
    "out 17 18:41:27 cachyos kernel: [12345.678905] amdgpu: 16776960 correctable hardware errors detected in umc block",
    "out 17 18:41:27 cachyos kernel: [12345.678906] amdgpu: 128 uncorrectable hardware errors detected in umc block",
    "out 17 18:41:28 cachyos kernel: [12345.678907] amdgpu: 16776960 correctable hardware errors detected in umc block",
    "out 17 18:41:28 cachyos kernel: [12345.678908] amdgpu: 128 uncorrectable hardware errors detected in umc block",
    "out 17 18:55:02 cachyos kwin_wayland[912]: kwin_wayland: Pageflip timed out! This is a bug in the amdgpu kernel driver",
    "out 17 19:00:10 cachyos kernel: RAS: Correctable Errors collector initialized.",
])
TEXTO_LIMPO = "\n".join([
    "out 17 19:07:51 cachyos kernel: Linux version 6.17.0 boot ok",
    "out 17 19:07:52 cachyos kernel: amdgpu: Vega 20 authenticated successfully",
    "out 17 19:07:53 cachyos systemd[1]: Started Session 1 of user johncoffee.",
])


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def find_hwmon() -> Path | None:
    for base in (HWMON_PATH, HWMON_FALLBACK):
        if base.exists():
            for d in base.iterdir():
                if d.is_dir() and (d / "name").exists():
                    try:
                        name = (d / "name").read_text().strip()
                    except OSError:
                        continue
                    if name == "amdgpu":
                        return d
    return None


def read_vram_rocm() -> dict:
    """Lê VRAM via rocm-smi (bytes). Retorna {total_gb, used_gb, pct}."""
    try:
        r = subprocess.run(
            ["rocm-smi", "--showmeminfo", "vram"],
            capture_output=True, text=True, timeout=10,
        )
        if r.returncode == 0:
            total = used = None
            for line in r.stdout.splitlines():
                if "Total Memory" in line:
                    m = re.search(r":\s*(\d+)", line)
                    if m:
                        total = int(m.group(1))
                elif "Used Memory" in line:
                    m = re.search(r":\s*(\d+)", line)
                    if m:
                        used = int(m.group(1))
            if total and used is not None:
                return {
                    "total_gb": total / 1e9,
                    "used_gb": used / 1e9,
                    "pct": (used / total * 100) if total > 0 else 0,
                }
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return {"total_gb": 0, "used_gb": 0, "pct": 0}


def read_pci_errors() -> list[str]:
    """Lê journalctl/dmesg por erros PCI/amdgpu."""
    errors = []
    patterns = [
        r"PCI error", r"slot reset", r"Failed to send message",
        r"GPU.*reset", r"amdgpu.*hang", r"ring.*timeout",
    ]
    try:
        r = subprocess.run(
            ["journalctl", "-k", "-b", "0", "--no-pager", "-q"],
            capture_output=True, text=True, timeout=15,
        )
        if r.returncode == 0:
            for line in r.stdout.splitlines():
                for pat in patterns:
                    if re.search(pat, line, re.IGNORECASE):
                        errors.append(line.strip())
                        break
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    if not errors:
        try:
            r = subprocess.run(
                ["dmesg"], capture_output=True, text=True, timeout=10,
            )
            if r.returncode == 0:
                for line in r.stdout.splitlines():
                    for pat in patterns:
                        if re.search(pat, line, re.IGNORECASE):
                            errors.append(line.strip())
                            break
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            pass
    seen = set()
    unique = []
    for e in errors:
        if e not in seen:
            seen.add(e)
            unique.append(e)
    return unique[:20]


def read_umc_smu_count() -> int | None:
    """Conta eventos UMC/SMU no journal (fallback dmesg). None se inacessível."""
    texto = None
    try:
        r = subprocess.run(
            ["journalctl", "-k", "-b", "0", "--no-pager", "-q"],
            capture_output=True, text=True, timeout=15,
        )
        if r.returncode == 0:
            texto = r.stdout
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    if texto is None:
        try:
            r = subprocess.run(
                ["dmesg"], capture_output=True, text=True, timeout=10,
            )
            if r.returncode == 0:
                texto = r.stdout
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            return None
    return ler_umc_smu_de_texto(texto)


def _compilar_grammar():
    """Compila schema.gbnf via compilador da casa (h3-cost-gate, R2)."""
    compilador = SKILL_DIR.parent / "h3-cost-gate" / "mecanica.py"
    schema = SKILL_DIR / "schema.gbnf"
    if not compilador.exists() or not schema.exists():
        return None
    try:
        spec = importlib.util.spec_from_file_location(
            "vigia_gbnf_compilador", compilador)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.compilar_grammar(schema.read_text(encoding="utf-8"))
    except Exception:
        return None


def _linha_ok_gbnf(linha: str, grammar) -> bool:
    if grammar is None:
        return True  # stdlib é a barreira; gbnf é extra quando online
    return bool(grammar.match(linha))


def emitir_espinha(record: dict) -> str | None:
    """Tenta emitir na espinha real via event-spine mecanica.emit. Retorna path ou None."""
    if _event_spine_mod is None:
        return None
    try:
        ev = _event_spine_mod.envelope(
            origem=record["origem"], tipo=record["tipo"],
            ts=record["ts"], payload=record.get("payload"), run_id=record.get("run_id"),
        )
        # grava alertas/veredito/perfil dentro do payload se ainda não lá estão
        payload = dict(ev.get("payload") or {})
        payload.setdefault("alertas", record.get("alertas", []))
        payload.setdefault("veredito", record.get("veredito"))
        payload.setdefault("perfil", record.get("perfil"))
        payload.setdefault("evidence", record.get("evidence"))
        ev2 = _event_spine_mod.envelope(
            origem=record["origem"], tipo=record["tipo"],
            ts=record["ts"], payload=payload, run_id=record.get("run_id"),
        )
        destino = _event_spine_mod.anexar(ev2, events_dir=VAULT_EVENTS)
        return str(destino)
    except Exception:
        return None


def montar_record(profile: str, hwmon_dir: Path | None) -> dict:
    """Faz uma leitura completa e monta o record (envelope canônico).

    Elemento ruim NUNCA derruba a iteração (GAP 18/10): hwmon ausente/ilegível
    => evidence['hwmon_indisponivel']=True + motivo; o classify emite o alerta
    'fonte_primaria_indisponivel' e o veredito NUNCA sai "OK" sem evidência.
    """
    hw: dict = {}
    hwmon_indisponivel = False
    motivo_hwmon: str | None = None
    if hwmon_dir is None:
        hwmon_indisponivel = True
        motivo_hwmon = "hwmon não encontrado"
    else:
        try:
            if not Path(hwmon_dir).exists():
                hwmon_indisponivel = True
                motivo_hwmon = f"{hwmon_dir} inexistente"
            else:
                hw = read_hwmon_sysfs(Path(hwmon_dir))
                if not hw:
                    hwmon_indisponivel = True
                    motivo_hwmon = f"{hwmon_dir} sem campos legíveis"
        except Exception as e:  # watchdog não morre por elemento ruim
            hwmon_indisponivel = True
            motivo_hwmon = f"exceção na leitura hwmon: {e!r}"

    vram = read_vram_rocm()
    pci_errors = read_pci_errors()
    umc_count = read_umc_smu_count()
    fonte_indisp = umc_count is None and not pci_errors  # journal+dmesg cegos

    evidence = {
        "hwmon": hw,
        "vram": vram,
        "pci_errors": pci_errors,
        "umc_smu_count": umc_count,
        "fonte_indisponivel": fonte_indisp,
        "hwmon_indisponivel": hwmon_indisponivel,
        "gpu_use_pct": -1,  # rocm-smi --showuse suspeito; mantido -1 (não consumidor)
        "ts": now_iso(),
    }
    if motivo_hwmon:
        evidence["hwmon_motivo"] = motivo_hwmon
    donos = apurar_donos()
    alertas = classify(evidence)

    record = {
        "ts": now_iso(),
        "origem": ORIGEM,
        "tipo": TIPO,
        "perfil": profile,
        "alertas": alertas,
        "veredito": "CRITICO" if any(a["severidade"] == "critico" for a in alertas) else (
            "ALERTA" if alertas else "OK"),
        "payload": {
            "evidence": evidence,
            "donos": donos_para_payload(donos),
        },
    }
    return record


def read_hwmon_sysfs(hwmon_dir: Path) -> dict:
    def _read(key: str) -> int | None:
        p = hwmon_dir / key
        if p.exists():
            try:
                return int(p.read_text().strip())
            except (ValueError, OSError):
                return None
        return None

    out: dict = {}
    _t = _read("temp1_input")
    if _t is not None:
        out["temp_edge_c"] = _t / 1000.0
    _t = _read("temp2_input")
    if _t is not None:
        out["temp_junction_c"] = _t / 1000.0
    _t = _read("temp3_input")
    if _t is not None:
        out["temp_mem_c"] = _t / 1000.0
    _f = _read("freq1_input")
    if _f is not None:
        out["sclk_mhz"] = _f / 1e6
    _f = _read("freq2_input")
    if _f is not None:
        out["mclk_mhz"] = _f / 1e6
    _v = _read("in0_input")
    if _v is not None:
        out["vddgfx_v"] = _v / 1000.0
    _p = _read("power1_input")
    if _p is not None:
        out["power_w"] = _p / 1e6
    _c = _read("power1_cap")
    if _c is not None:
        out["power_cap_w"] = _c / 1e6
    _f = _read("fan1_input")
    if _f is not None:
        out["fan_rpm"] = _f
    # in1_input pode não existir na Vega ⇒ omitido, nunca zero falso (AC-1)
    return out


def linha_json(record: dict) -> str:
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"))


def emitir(record: dict, jsonl_path: Path | None, grammar) -> bool:
    """Emite o record: espinha primária, fallback jsonl, stdout. Auto-gate GBNF.

    Retorna False SOMENTE em violação de schema (NADA escrito) — sinal para o
    --once sair 3 e para o loop contar a iteração e seguir. True = emitido
    (stdout sempre; espinha/jsonl conforme disponíveis).
    """
    linha = linha_json(record)

    # Auto-gate contra schema.gbnf (fail-closed: violação => nada escrito)
    if not _linha_ok_gbnf(linha, grammar):
        print(json.dumps(
            {"exit_status": "erro", "motivo": "violacao_schema_gbnf",
             "nao_escrito": True},
            ensure_ascii=False), file=sys.stderr)
        return False

    # Primária: espinha real
    destino = emitir_espinha(record)
    if destino:
        print(f"anexado_espinha: {destino}", file=sys.stderr)
    # Fallback local (sempre grava também se jsonl solicitado)
    if jsonl_path:
        jsonl_path.parent.mkdir(parents=True, exist_ok=True)
        with open(jsonl_path, "a", encoding="utf-8") as f:
            f.write(linha + "\n")
    # Stdout sempre (visibilidade)
    print(linha)
    return True


def rodar_loop(profile: str, hwmon_dir: Path | None, jsonl_path: Path | None,
               grammar, intervalo: int, max_iter: int | None = None,
               sleep_fn=time.sleep, auto_hwmon: bool = True) -> int:
    """Loop do watchdog: o MESMO pipeline do --once por iteração (GAP 18/10 —
    o modo contínuo 24/7 agora vigia de verdade).

    Contrato por iteração:
      ler hwmon/vram/journal → donos → classify → alertas → veredito →
      auto-gate schema.gbnf → emitir envelope canônico (espinha + jsonl/stdout).
      - violação de schema => NADA escrito nessa iteração; no --once vira exit 3,
        no loop é CONTADA e o loop SEGUE (watchdog não morre por elemento ruim);
      - hwmon ausente/ilegível => iteração marcada fonte_primaria_indisponivel;
      - exceção inesperada na iteração => capturada e a iteração sai marcada.
    max_iter=None = infinito (produção); int = testes/smoke. sleep_fn injetável
    (testes passam no-op) e auto_hwmon=False desliga o self-heal de find_hwmon.
    Retorna o nº de iterações que violaram o schema.
    """
    violacoes = 0
    it = 0
    try:
        while max_iter is None or it < max_iter:
            it += 1
            if hwmon_dir is None and auto_hwmon:
                hwmon_dir = find_hwmon()  # self-heal: driver pode reaparecer
            try:
                record = montar_record(profile, hwmon_dir)
            except Exception as e:  # defesa extra: NENHUM elemento mata o loop
                print(f"vigia: iter {it}: montagem falhou ({e!r}) -> fonte indisponível",
                      file=sys.stderr)
                record = montar_record(profile, None)
            if not emitir(record, jsonl_path, grammar):
                violacoes += 1
                print(f"vigia: iter {it}: envelope violou schema.gbnf — NADA escrito "
                      f"(violações acumuladas={violacoes})", file=sys.stderr)
            if max_iter is not None and it >= max_iter:
                break
            sleep_fn(intervalo)
    except KeyboardInterrupt:
        pass
    return violacoes


def selftest() -> int:
    """Controle positivo: injeta leitura sintética no pipeline real e prova detecção."""
    print("=== SELFTEST vigia-gpu (controle positivo) ===")
    falhas = 0

    def caso(nome, cond, detalhe=""):
        nonlocal falhas
        if cond:
            print(f"  PASS {nome}")
        else:
            falhas += 1
            print(f"  FAIL {nome} {detalhe}")

    # 1. find_hwmon encontra hwmon real
    hw = find_hwmon()
    caso("hwmon_encontrado", hw is not None, f"caminho={hw}")

    # 2. Leitura hwmon real produz valores plausíveis (não zero falso)
    if hw:
        leitura = read_hwmon_sysfs(hw)
        caso("leitura_temp_valida",
             "temp_junction_c" in leitura and leitura["temp_junction_c"] > 0,
             f"{leitura.get('temp_junction_c')}")
        caso("leitura_power_valida",
             "power_w" in leitura and leitura["power_w"] > 0,
             f"{leitura.get('power_w')}W")
        caso("leitura_sclk_valido",
             "sclk_mhz" in leitura and leitura["sclk_mhz"] > 0,
             f"{leitura.get('sclk_mhz')}MHz")

    # 3. classify com evento injetado (vcore_dip sintético)
    ev_injetado = {
        "hwmon": {"sclk_mhz": 400.0, "power_w": 120.0},
        "vram": {"pct": 30.0},
        "gpu_use_pct": 50,
        "pci_errors": [],
        "umc_smu_count": 0,
        "fonte_indisponivel": False,
        "ts": now_iso(),
    }
    alertas_vcore = classify(ev_injetado)
    caso("detecta_vcore_dip_injetado",
         any(a["modo"] == "vcore_dip" and a["severidade"] == "critico"
             for a in alertas_vcore),
         f"alertas={alertas_vcore}")

    # 4. classify com thermal injetado
    ev_term = {
        "hwmon": {"temp_junction_c": 105.0},
        "vram": {"pct": 20.0},
        "gpu_use_pct": 50,
        "pci_errors": [],
        "umc_smu_count": 0,
        "fonte_indisponivel": False,
        "ts": now_iso(),
    }
    alertas_term = classify(ev_term)
    caso("detecta_thermal_injetado",
         any(a["modo"] == "thermal" and a["severidade"] == "critico"
             for a in alertas_term),
         f"alertas={alertas_term}")

    # 5. classify com VRAM saturation injetado
    ev_vram = {
        "hwmon": {"sclk_mhz": 1500.0, "power_w": 10.0},
        "vram": {"pct": 85.0, "used_gb": 14.0, "total_gb": 16.0},
        "gpu_use_pct": 5,
        "pci_errors": [],
        "umc_smu_count": 0,
        "fonte_indisponivel": False,
        "ts": now_iso(),
    }
    alertas_vram = classify(ev_vram)
    caso("detecta_vram_saturation_injetado",
         any(a["modo"] == "vram_saturation" and a["severidade"] == "critico"
             for a in alertas_vram),
         f"alertas={alertas_vram}")

    # 6. power_vs_cap injetado (PPT >= cap ⇒ crítico)
    ev_cap = {
        "hwmon": {"power_w": 350.0, "power_cap_w": 350.0},
        "vram": {"pct": 20.0},
        "gpu_use_pct": 50,
        "pci_errors": [],
        "umc_smu_count": 0,
        "fonte_indisponivel": False,
        "ts": now_iso(),
    }
    alertas_cap = classify(ev_cap)
    caso("detecta_power_vs_cap_injetado",
         any(a["modo"] == "power_vs_cap" and a["severidade"] == "critico"
             for a in alertas_cap),
         f"alertas={alertas_cap}")

    # 7. umc_smu flood injetado
    ev_umc = {
        "hwmon": {"power_w": 20.0},
        "vram": {"pct": 20.0},
        "gpu_use_pct": 50,
        "pci_errors": [],
        "umc_smu_count": 25,
        "fonte_indisponivel": False,
        "ts": now_iso(),
    }
    alertas_umc = classify(ev_umc)
    caso("detecta_umc_smu_flood_injetado",
         any(a["modo"] == "umc_smu_journal" and a["severidade"] == "critico"
             for a in alertas_umc),
         f"alertas={alertas_umc}")

    # 8. Nenhum alerta com leitura OK (sem falso-positivo)
    ev_ok = {
        "hwmon": {"sclk_mhz": 1400.0, "temp_junction_c": 45.0, "power_w": 26.0,
                  "power_cap_w": 350.0},
        "vram": {"pct": 25.0},
        "gpu_use_pct": 0,
        "pci_errors": [],
        "umc_smu_count": 0,
        "fonte_indisponivel": False,
        "ts": now_iso(),
    }
    alertas_ok = classify(ev_ok)
    caso("sem_falso_positivo_ok", alertas_ok == [], f"alertas={alertas_ok}")

    # 8b. EVENTO REAL "vcore cut" #2 (17/10, boot -1 18:59:21): strings do
    # journal capturadas no crash (fonte: briefing do dono). O flood UMC
    # aparece repetido como apareceu. Timestamps de linha sintetizados.
    pci_ev = ler_pci_errors_de_texto(JOURNAL_EVENTO_REAL)
    caso("evento_real_pci_extrai_smu_fail", len(pci_ev) == 2,
         f"pci={len(pci_ev)} linha(s) única(s)")
    umc_ev = ler_umc_smu_de_texto(JOURNAL_EVENTO_REAL)
    caso("evento_real_umc_conta_flood", umc_ev == 14, f"umc={umc_ev}")

    # 8c. Os 4 modos do evento 4/4 — por REGIME (fases do crash): vcore_dip
    # exige carga (PPT≥50W) e vram_saturation exige idle (<50W), regimes
    # opostos; journal real constante em todas as fases (R: variável isolada).
    base_ev = {
        "vram": {"pct": 25.0, "used_gb": 4.3, "total_gb": 17.0},
        "gpu_use_pct": 50, "pci_errors": pci_ev, "umc_smu_count": umc_ev,
        "fonte_indisponivel": False, "ts": "2026-10-17T18:59:21+00:00",
    }
    fase = {
        "vcore_dip": {**base_ev, "hwmon": {"sclk_mhz": 400.0, "power_w": 120.0}},
        "thermal": {**base_ev, "hwmon": {"sclk_mhz": 1314.0, "power_w": 120.0,
                                         "temp_junction_c": 105.0}},
        "vram_saturation": {**base_ev,
                            "hwmon": {"sclk_mhz": 1500.0, "power_w": 10.0},
                            "vram": {"pct": 85.0, "used_gb": 14.4,
                                     "total_gb": 17.0}},
        "pci_error": {**base_ev, "hwmon": {"sclk_mhz": 1314.0, "power_w": 26.0},
                      "gpu_use_pct": 0},
    }
    for modo, ev_fase in fase.items():
        alertas_fase = classify(ev_fase)
        modos = {a["modo"] for a in alertas_fase}
        caso(f"evento_real_detecta_{modo}", modo in modos,
             f"modos={sorted(modos)}")
    caso("evento_real_umc_smu_journal_tambem_dispara",
         "umc_smu_journal" in {a["modo"] for a in classify(fase["pci_error"])},
         "")

    # 8d. Controle NEGATIVO do evento: journal limpo ⇒ 0 pci, 0 umc, 0 alertas
    caso("evento_neg_texto_limpo_sem_pci",
         ler_pci_errors_de_texto(TEXTO_LIMPO) == [],
         f"pci={ler_pci_errors_de_texto(TEXTO_LIMPO)}")
    caso("evento_neg_texto_limpo_sem_umc",
         ler_umc_smu_de_texto(TEXTO_LIMPO) == 0,
         f"umc={ler_umc_smu_de_texto(TEXTO_LIMPO)}")

    # 9. Apuração de donos real — sem PID falso (bug vivo corrigido 17/10:
    # regex sobre stderr extraía 0/'1'=systemd/128 dos headers de path)
    donos = apurar_donos()
    caso("apura_donos_executa", isinstance(donos, list),
         f"{len(donos)} dono(s)")
    donos_reais = [d for d in donos if "estado" not in d]
    caso("donos_sem_pid_falso",
         all(d.get("pid", 0) >= 2 for d in donos_reais),
         f"pids={[d.get('pid') for d in donos_reais]}")
    caso("donos_todo_pid_tem_proc",
         all(Path(f"/proc/{d['pid']}").exists() for d in donos_reais),
         "")

    # 10. schema.gbnf existe e compila
    grammar = _compilar_grammar()
    caso("schema_gbnf_compila", grammar is not None,
         "compilador indisponível" if grammar is None else "")

    # 11. Envelope de OK casa no schema
    if grammar:
        rec_ok = montar_record("audit", hw or Path("/tmp"))
        linha_ok = linha_json(rec_ok)
        caso("envelope_ok_casa_gbnf", _linha_ok_gbnf(linha_ok, grammar),
             "fora do schema")

    # 12. Anti-falso-verde do modo contínuo (GAP 18/10): hwmon inacessível =>
    # fonte primária marcada, alerta emitido, veredito NUNCA "OK" sem evidência
    rec_indisp = montar_record("audit", None)
    caso("hwmon_inacessivel_nunca_ok",
         rec_indisp["payload"]["evidence"]["hwmon_indisponivel"] is True
         and rec_indisp["veredito"] != "OK"
         and any(a["modo"] == "fonte_primaria_indisponivel"
                 for a in rec_indisp["alertas"]),
         f"veredito={rec_indisp['veredito']} "
         f"alertas={[a['modo'] for a in rec_indisp['alertas']]}")

    print(f"\nSELFTEST {'OK' if falhas == 0 else f'FALHOU ({falhas})'}")
    return 0 if falhas == 0 else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="vigia-gpu: GPU watchdog")
    parser.add_argument("--profile", choices=["audit", "execute"],
                        default="audit")
    parser.add_argument("--once", action="store_true",
                        help="Uma leitura e sai")
    parser.add_argument("--loop", type=int, default=0,
                        help="Loop a cada N segundos (0 = sem loop)")
    parser.add_argument("--jsonl", type=str, default=None,
                        help="Path do JSONL de saída (fallback local)")
    parser.add_argument("--hwmon-dir", type=str, default=None,
                        help="Override do path hwmon")
    parser.add_argument("--selftest", action="store_true",
                        help="Controle positivo: injeta leitura sintética no pipeline real")
    args = parser.parse_args(argv)

    # --- SELFTEST (controle positivo) ---
    if args.selftest:
        return selftest()

    jsonl_path = Path(args.jsonl) if args.jsonl else None
    grammar = _compilar_grammar()
    loop_mode = not (args.once or args.loop == 0)

    hwmon_dir = Path(args.hwmon_dir) if args.hwmon_dir else find_hwmon()
    if hwmon_dir is None and not loop_mode:
        # One-shot sem hwmon: erro honesto (não há "próxima iteração" para
        # esperar o driver voltar); o loop, esse sim, segue vivo e marca.
        print(json.dumps({"exit_status": "erro", "motivo": "hwmon não encontrado",
                          "paths_tentados": [str(HWMON_PATH), str(HWMON_FALLBACK)]},
                          ensure_ascii=False))
        return EXIT_NO_HWMON

    def do_one(hwd: Path | None) -> bool:
        try:
            record = montar_record(args.profile, hwd)
        except Exception as e:  # watchdog não morre por elemento ruim
            print(f"vigia: montagem falhou ({e!r}) -> fonte indisponível",
                  file=sys.stderr)
            record = montar_record(args.profile, None)
        return emitir(record, jsonl_path, grammar)

    if not loop_mode:
        # --once: violação de schema => exit 3 (auto-gate fail-closed no emit)
        return EXIT_OK if do_one(hwmon_dir) else EXIT_VIOLACAO_SCHEMA

    # Loop: MESMO pipeline do --once por iteração; elemento ruim não mata.
    rodar_loop(args.profile, hwmon_dir, jsonl_path, grammar, args.loop,
               auto_hwmon=args.hwmon_dir is None)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
