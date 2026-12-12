#!/usr/bin/env python3
"""
Fixture de hwmon sintética para testes do vigia-gpu.

Copia a árvore /sys/class/drm/card*/device/hwmon/hwmon*/ para um diretório
/tmp/opencode/vigia-gpu-fixture-<pid> com arquivos editáveis, permitindo
injetar valores para cada detector e provar o caminho inteiro:

  find_hwmon(fixture) → leitura → classify → donos → envelope → schema → emitida.

Uso:
  fix = FixtureHwmon()                       # cria árvore sintética em /tmp
  fix.set("temp2_input", "105000")           # junction 105°C → thermal crítico
  fix.set("power1_input", "345000000")       # 345W → power_vs_cap crítico
  fix.set("freq1_input", "400000000")        # 400 MHz → vcore_dip (com power ≥50W)
  fix.set("power1_cap", "350000000")
  fix.set("power1_input", "26000000")
  hwmon_dir = fix.dir                        # passar para vigia_gpu / mecanica
  fix.cleanup()                              # remove o diretório
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

# Valores padrão saudáveis (Vega Pro VII, repouso)
DEFAULT_VALUES = {
    "name": "amdgpu",
    "temp1_input": "37000",      # edge 37°C
    "temp2_input": "45000",      # junction 45°C
    "temp3_input": "37000",      # mem 37°C
    "freq1_input": "1314000000", # sclk 1314 MHz
    "freq2_input": "1000000000", # mclk 1000 MHz
    "in0_input": "856",          # vddgfx 0.856V
    "power1_input": "26000000",  # 26W
    "power1_cap": "350000000",   # 350W
    "fan1_input": "0",
}

ARQUIVOS_NUMERICOS = {
    "temp1_input", "temp2_input", "temp3_input",
    "freq1_input", "freq2_input", "in0_input",
    "power1_input", "power1_cap", "fan1_input",
}


class FixtureHwmon:
    """Árvore hwmon sintética em /tmp/opencode."""

    def __init__(self, valores: dict[str, str] | None = None):
        self.dir = Path(tempfile.mkdtemp(prefix="vigia-gpu-fixture-"))
        hwmon_dir = self.dir / "hwmon0"
        hwmon_dir.mkdir(parents=True, exist_ok=True)
        dados = dict(DEFAULT_VALUES)
        if valores:
            dados.update(valores)
        for chave, valor in dados.items():
            (hwmon_dir / chave).write_text(str(valor), encoding="utf-8")

    def set(self, chave: str, valor: str | int) -> None:
        """Define/reescreve um valor de arquivo hwmon."""
        (self.dir / "hwmon0" / chave).write_text(str(valor), encoding="utf-8")

    def remover(self, chave: str) -> None:
        """Remove um arquivo hwmon (simula campo ausente ⇒ omitido, não zero)."""
        p = self.dir / "hwmon0" / chave
        if p.exists():
            p.unlink()

    def cleanup(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)
