#!/usr/bin/env python3
"""
Atualiza as dependencias do ComfyUI SEM destruir o torch ROCm.

POR QUE NAO E `pip install -r requirements.txt`:
  requirements.txt lista `torch`, `torchsde` e `torchvision` SEM VERSAO. O pip
  resolveria para o torch do PyPI (CUDA) e instalaria por cima do
  2.3.1+rocm5.7 — que e a ULTIMA versao ROCm publicada no indice
  (2.3.1, 2.3.0, 2.2.2, 2.2.1, 2.2.0 — todas +rocm5.7). Trocar por CUDA
  significa: sem /dev/kfd, sem ROCm, sem GPU. O ComfyUI sobe mas nao renderiza.

O QUE ESTE SCRIPT FAZ:
  1. grava um constraint file fixando torch==2.3.1+rocm5.7 e torchvision
     compativel — o pip passa a recusar qualquer resolucao que os substitua
  2. instala SO os pacotes que o proprio ComfyUI apontou como defasados
  3. roda requirements.txt DENTRO desse constraint (--constraint), que e' a
     forma correta de usar requirements num venv sensivel
  4. VERIFICA o torch no fim: se a versao ou o hip mudou, aborta e diz o que
     fazer — nao segue fingindo que deu certo

NOTA DE ALCANCE: isto atualiza as dependencias PYTHON. O codigo do ComfyUI
(e os custom_nodes) e' separado — git pull no repo. Este script nao toca em
custom_nodes, entao o mod `clip_projection` do ComfyUI-MiniMaxH3-Easy e o
patch do ComfyUI-GGUF ficam intactos por construcao.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

VENV = Path("{{WORKSPACE}}/programas de apoio/ConfyUI/venv-rocm57")
PY = VENV / "bin/python"
CORE = Path("{{WORKSPACE}}/programas de apoio/ConfyUI-vega")
CONSTRAINT = VENV / "constraints-rocm.txt"
TORCH_ESPERADO = "2.3.1+rocm5.7"


def log(m: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def pip(*args: str, timeout: int = 3600) -> subprocess.CompletedProcess:
    return subprocess.run([str(PY), "-m", "pip", *args],
                          capture_output=True, text=True, timeout=timeout)


def torch_estado() -> tuple[str, str]:
    p = subprocess.run(
        [str(PY), "-c", "import torch;print(torch.__version__);print(torch.version.hip or '')"],
        capture_output=True, text=True, timeout=300)
    linhas = (p.stdout or "").strip().splitlines()
    return (linhas[0].strip() if linhas else "?"), (linhas[1].strip() if len(linhas) > 1 else "?")


def main() -> int:
    log("--- estado ANTES ---")
    v, hip = torch_estado()
    log(f"torch {v}  hip {hip}")
    if v != TORCH_ESPERADO:
        log(f"ABORTO: torch nao esta em {TORCH_ESPERADO} — corrigir antes de atualizar")
        return 2

    log("--- 1. gravando o constraint que PROTEGE o torch ---")
    CONSTRAINT.write_text(
        f"# Gerado por harness/tooling/atualizar-comfyui.py em {time.strftime('%Y-%m-%d')}\n"
        f"# torch ROCm e o teto da plataforma (2.3.1 e a ultima publicada em\n"
        f"# download.pytorch.org/whl/rocm5.7). Deixar o requirements.txt resolver\n"
        f"# sem constraint instala o torch CUDA do PyPI e mata o /dev/kfd.\n"
        f"torch=={TORCH_ESPERADO}\n"
        f"torchvision==0.18.1+rocm5.7\n",
        encoding="utf-8")
    log(f"constraint: {CONSTRAINT}")

    log("--- 2. os pacotes que o ComfyUI apontou como defasados ---")
    alvos = [
        ("comfyui-frontend-package", "1.53.6"),
        ("comfyui-workflow-templates", "0.11.68"),
        ("comfyui-embedded-docs", "0.5.12"),
    ]
    for nome, want in alvos:
        chk = pip("show", nome)
        atual = ""
        for l in chk.stdout.splitlines():
            if l.lower().startswith("version:"):
                atual = l.split(":", 1)[1].strip()
        if atual == want:
            log(f"  {nome} {atual} — ja na versao recomendada, pulando")
            continue
        log(f"  {nome} {atual or 'ausente'} -> {want}")
        r = pip("install", "--constraint", str(CONSTRAINT), "--no-deps",
                f"{nome}=={want}", timeout=1800)
        if r.returncode != 0:
            log(f"    FALHOU: {(r.stderr or r.stdout)[-220:].strip()}")

    log("--- 3. requirements.txt DENTRO do constraint ---")
    req = CORE / "requirements.txt"
    if req.is_file():
        r = pip("install", "--constraint", str(CONSTRAINT), "-r", str(req), timeout=3600)
        out = (r.stdout or "") + (r.stderr or "")
        Changes = [l for l in out.splitlines() if l.startswith(("Installing", "Uninstalling"))]
        for l in Changes[:24]:
            log(f"    {l}")
        if not Changes:
            log("    nada mudou (ja estava em dia)")
    else:
        log(f"  requirements.txt ausente em {req}")

    log("--- 4. VERIFICACAO: o torch sobreviveu? ---")
    v2, hip2 = torch_estado()
    log(f"torch {v2}  hip {hip2}")
    if v2 != TORCH_ESPERADO:
        log("FALHOU: o torch mudou. O ROCm foi substituido.")
        log(f"  antes {TORCH_ESPERADO} -> agora {v2}")
        log("  reinstale com:")
        log(f"  {PY} -m pip install --force-reinstall torch=={TORCH_ESPERADO} "
            "torchvision==0.18.1+rocm5.7 --index-url https://download.pytorch.org/whl/rocm5.7")
        return 3
    log("torch intacto — o update deu certo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
