#!/usr/bin/env python3
"""Fixture BOUNDED de replay para thrash-guard (FORJA #4).

Escolha de segurança (a mais segura das duas opções do packet): simulação dirigida
por /proc/meminfo + /proc/vmstat + /proc/<pid>/{status,environ} + relógio FALSOS,
injetados via env (THRASH_GUARD_VMSTAT/MEMINFO/PROC_ROOT/CLOCK).

ORÇAMENTO DE MÁQUINA REAL: ZERO bytes de memória alocados. A fixture só escreve
arquivos de texto < 1MB no total e um processo `sleep` (~2MB RSS) como alvo —
muito abaixo do teto de 512MB exigido pelo packet.

Cenários com proveniência real (nada inventado):
- GGUF_THRASH  : medidas da sessão 2026-08-31 (cerebro com IA/aprendizados/
  2026-08-31-35b-swap-thrash.md): si ≈4MB/s, so pico 69MB/s, RSS 213MB com pesos
  18GB+KV 8.6GB NÃO residentes (em swap), RAM física 31GB. Aqui: sustained
  combinado 20MB/s (conservador vs. pico medido 73MB/s) e footprint
  (VmRSS+VmSwap) ≈ 65% da RAM.
- WAN_CANONICO : /tmp/opencode/render-microsolder2/vigia-wan9.log ->
  "status=success em 1080s" (= 18.03 min do boot canônico Wan 2.2 TI2V
  832×480×97, pico 8.10GB VRAM — cabe na Vega 16GB ⇒ swap host ~fundo,
  footprint ~8.6% da RAM, taxa swap < 1.2MB/s sempre).

Relógio virtual (THRASH_GUARD_CLOCK = arquivo com float de segundos virtuais)
torna o replay determinístico e acelerado: speed=80 ⇒ 1080s de run real do Wan
são re-jogados em ~13.5s de parede, SEM pressionar a máquina.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

PAGE = 4096
MB = 1024 * 1024


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="ascii")


GGUF_THRASH = {
    "name": "gguf-35b-thrash-2026-08-31",
    "duration_vt": 700.0,          # vt suficiente p/ abordo na janela 240s + folga
    "mem_total_kb": 32505856,       # RAM física 31GB (lição 2026-08-31)
    "swap_total_kb": 8388608,      # zram 8GB
    "vmrss_kb": 218112,            # ~213MB residentes (lição: pesos NÃO residentes)
    "vmswap_kb": 20971520,         # ~20GB de pesos+KV paginados em swap (lição)
    "proc_name": "llama-server",
    "rate_in_mb_s": lambda vt: 4.0,    # si medido ≈4MB/s
    "rate_out_mb_s": lambda vt: 16.0,  # so medido pico 69MB/s; 16 sustentado (conservador)
}

WAN_CANONICO = {
    "name": "wan22-ti2v-832x480x97-canonico",
    "duration_vt": 1080.0,         # vigia-wan9.log: success em 1080s
    "mem_total_kb": 32505856,
    "swap_total_kb": 8388608,
    "vmrss_kb": 2560000,           # ~2.5GB host (UNET + VAE vivem na VRAM 16GB)
    "vmswap_kb": 204800,           # ~200MB zram de fundo
    "proc_name": "python-comfyui",
    "rate_in_mb_s": lambda vt: 0.20,
    "rate_out_mb_s": lambda vt: (1.0 if vt < 60.0 else 0.25),  # carga leve, depois fundo
}


class Director(threading.Thread):
    """Diretor de replay: avança relógio virtual e contadores cumulativos de
    pswpin/pswpout em tempo acelerado, escrevendo os arquivos /proc FALSOS.

    Tudo em taxa fiel: contadores são integrais exatos das funções de taxa —
    qualquer par de amostras (vt, contadores) observado pelo watcher reproduz
    a taxa verdadeira do cenário, sem depender de jitter.
    """

    def __init__(self, root, scenario, pid, tagged=True,
                 tag_env="THRASH_GUARD_TAG", tag_value="1",
                 speed=80.0, tick_s=0.05):
        super().__init__(daemon=True)
        self.root = Path(root)
        self.sc = scenario
        self.pid = int(pid)
        self.tagged = tagged
        self.tag_env = tag_env
        self.tag_value = tag_value
        self.speed = float(speed)
        self.tick_s = tick_s
        self._stop_evt = threading.Event()
        self._vt = 0.0
        self._in_pages = 0
        self._out_pages = 0

        self.proot = self.root / "proc" / str(self.pid)
        self.proot.mkdir(parents=True, exist_ok=True)

        # arquivos estáticos de identidade + footprint do processo-alvo
        _write(self.proot / "status",
               f"Name:\t{scenario['proc_name']}\n"
               f"VmRSS:\t{scenario['vmrss_kb']} kB\n"
               f"VmSwap:\t{scenario['vmswap_kb']} kB\n")
        items = [b"PATH=/usr/bin:/bin", b"HOME=/root", b"LANG=C"]
        if tagged:
            items.append(f"{tag_env}={tag_value}".encode())
        (self.proot / "environ").write_bytes(b"\0".join(items) + b"\0")

        self._write_state()  # snapshot vt=0 ANTES da thread (sem corrida de existência)

    def _write_state(self) -> None:
        swap_used_kb = int(self._out_pages * PAGE / 1024)
        swap_free_kb = max(0, self.sc["swap_total_kb"] - min(swap_used_kb, self.sc["swap_total_kb"]))
        _write(self.root / "vmstat",
               f"pswpin {self._in_pages}\npswpout {self._out_pages}\n")
        _write(self.root / "meminfo",
               f"MemTotal:       {self.sc['mem_total_kb']} kB\n"
               f"SwapTotal:      {self.sc['swap_total_kb']} kB\n"
               f"SwapFree:       {swap_free_kb} kB\n")
        _write(self.root / "clock", f"{self._vt:.3f}\n")

    def run(self) -> None:
        last = time.monotonic()
        while not self._stop_evt.is_set():
            time.sleep(self.tick_s)
            now = time.monotonic()
            dt = (now - last) * self.speed
            last = now
            if self._vt + dt >= self.sc["duration_vt"]:
                dt = max(0.0, self.sc["duration_vt"] - self._vt)
                self._vt = self.sc["duration_vt"]  # congela o replay no fim
            else:
                self._vt += dt
            if dt > 0:
                self._in_pages += int(self.sc["rate_in_mb_s"](self._vt) * dt * MB / PAGE)
                self._out_pages += int(self.sc["rate_out_mb_s"](self._vt) * dt * MB / PAGE)
            self._write_state()

    def stop(self) -> None:
        self._stop_evt.set()
        self.join(timeout=5)
