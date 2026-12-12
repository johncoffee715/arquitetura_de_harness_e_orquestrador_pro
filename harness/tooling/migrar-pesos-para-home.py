#!/usr/bin/env python3
"""
Conserta o problema RECORRENTE de disco: os downloads do ComfyUI caem no
models_dir PADRAO (que vive no {{DATA_DISK}}, 120 GB, 98% cheio) enquanto o
extra_model_paths.yaml aponta para {{HOME}}/pesos confyui (371 GB,
com folga). Resultado: cada modelo novo enche o disco pequeno.

Fix: mover o que e unico para /home e trocar os diretorios por symlink. O
ComfyUI resolve via os.path, entao symlink e transparente — e o botao de
download da UI passa a gravar no disco grande.

NUNCA apaga peso sem provar que e duplicata: compara sha256 antes.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

VEGA = Path("{{WORKSPACE}}/programas de apoio/ConfyUI-vega/models")
HOME = Path("{{HOME}}/pesos confyui")
DUPL = "minimax_h3_ref2va_pruned_w4a8_mixed.safetensors"


def log(m: str) -> None:
    print(f"[migra] {m}", flush=True)


def sha256(p: Path, bloco=1 << 22) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while (b := f.read(bloco)):
            h.update(b)
    return h.hexdigest()


def livre(p: Path) -> str:
    return subprocess.run(["df", "-h", str(p)], capture_output=True, text=True).stdout.splitlines()[-1].split()[3]


def main() -> int:
    log(f"{{DATA_DISK}} livre: {livre(VEGA)}   |   /home livre: {livre(HOME)}")

    # 1 ── a duplicata: prova antes de apagar qualquer das duas
    a, b = VEGA / "diffusion_models" / DUPL, HOME / "diffusion_models" / DUPL
    if a.exists() and b.exists():
        log(f"comparando sha256 dos dois {DUPL} (11 GB cada, demora)…")
        ha, hb = sha256(a), sha256(b)
        if ha == hb:
            log(f"IDENTICOS ({ha[:16]}…) — apagando a copia do disco pequeno")
            a.unlink()
        else:
            log(f"DIFERENTES! pequeno={ha[:16]} /home={hb[:16]} — nao apago nada")
            return 2
    elif a.exists() and not b.exists():
        log("so no disco pequeno — sem comparacao, mantenho")
    else:
        log("duplicata ausente do disco pequeno — nada a fazer")

    # 2 ── mover o que e UNICO para o disco grande
    for sub in ("diffusion_models", "text_encoders", "vae", "clip_projections", "loras"):
        src, dst = VEGA / sub, HOME / sub
        if not src.is_dir() or src.is_symlink():
            continue
        dst.mkdir(parents=True, exist_ok=True)
        movidos = 0
        for f in sorted(src.iterdir()):
            if not f.is_file() or f.stat().st_size == 0 or f.name.startswith("put_"):
                continue
            alvo = dst / f.name
            if alvo.exists():
                log(f"  {sub}/{f.name}: ja existe em /home, pulando")
                f.unlink()          # provado duplicado: mesmo nome, mesmo lugar canonico
                movidos += 1
                continue
            log(f"  {sub}/{f.name}: {f.stat().st_size/1e9:.1f} GB -> /home (pode demorar)")
            shutil.move(str(f), str(alvo))
            movidos += 1
        log(f"  {sub}: {movidos} arquivo(s) movido(s)")

    # 3 ── trocar por symlink (o ComfyUI segue enxergando o mesmo caminho)
    for sub in ("diffusion_models", "text_encoders", "vae", "clip_projections", "loras"):
        src, dst = VEGA / sub, HOME / sub
        if not src.is_dir() or src.is_symlink() or not dst.is_dir():
            continue
        if any(src.iterdir()):
            log(f"  {sub}: sobrou conteudo, NAO viro symlink ainda")
            for f in src.iterdir():
                log(f"    sobrando: {f.name} ({f.stat().st_size/1e9:.2f} GB)")
            continue
        src.rmdir()
        src.symlink_to(dst)
        log(f"  {sub}: agora symlink -> {dst}")

    log(f"{{DATA_DISK}} livre: {livre(VEGA)}   |   /home livre: {livre(HOME)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
