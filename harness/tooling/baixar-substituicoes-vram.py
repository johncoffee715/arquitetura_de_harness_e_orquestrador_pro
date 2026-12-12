#!/usr/bin/env python3
"""
Baixa as substituicoes mais baratas que o crivo indicou. Nao apaga nada —
so materializa o candidato novo. Quem apaga o velho e o crivo, depois do render.

Criterio de escolha: mesmo DiT, quant menor, e o repo com mais downloads
(unsloth: 1.2M no H3, 141k no Wan). A diferenca em relacao ao incumbent:
  Wan 2.2 Ti2V 5B  FP16  9536 MB  ->  Q4_K_M  3280 MB   (economiza ~6.1 GiB)
  H3 fl2va         w4a8  11960 MB  ->  UD-Q2_K_XL 7690 MB  (economiza ~4.2 GiB e
                                                      sai do formato quebrado)
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

DEST = Path("{{HOME}}/pesos confyui/diffusion_models")

ALVOS = [
    ("Wan2.2-TI2V-5B-Q4_K_M.gguf",
     "https://huggingface.co/unsloth/Wan2.2-TI2V-5B-GGUF/resolve/main/Wan2.2-TI2V-5B-Q4_K_M.gguf",
     "Wan 2.2 Ti2V 5B GGUF Q4_K_M", "wan2.2_ti2v_5B_fp16.safetensors", 9536),
    ("minimax_h3_fl2va_pruned-UD-Q2_K_XL.gguf",
     "https://huggingface.co/unsloth/MiniMax-H3-GGUF/resolve/main/minimax_h3_fl2va_pruned-UD-Q2_K_XL.gguf",
     "H3 fl2va GGUF UD-Q2_K_XL", "minimax_h3_fl2va_pruned_w4a8_mixed.safetensors", 11960),
]


def log(m: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def um(fname: str, url: str, rotulo: str, velho: str, velho_mb: int) -> dict:
    alvo = DEST / fname
    reg = {"rotulo": rotulo, "arquivo": fname, "ok": False, "economia_mb": None}
    if alvo.exists() and alvo.stat().st_size > (1 << 30):
        log(f"{rotulo}: ja existe ({alvo.stat().st_size/(1<<30):.2f} GiB)")
        reg["ok"] = True
        reg["economia_mb"] = velho_mb - alvo.stat().st_size // (1 << 20)
        return reg
    log(f"{rotulo}: baixando {fname} ...")
    p = subprocess.run(
        ["curl", "-sL", "--fail", "--retry", "3", "--retry-delay", "5", "-C", "-",
         "-o", str(alvo), url],
        capture_output=True, text=True, timeout=7200)
    if p.returncode != 0 or not alvo.exists() or alvo.stat().st_size < (1 << 28):
        log(f"{rotulo}: FALHOU rc={p.returncode} {(p.stderr or '')[:140]}")
        reg["erro"] = (p.stderr or p.stdout)[-200:]
        return reg
    mb = alvo.stat().st_size // (1 << 20)
    magic = alvo.open("rb").read(4)
    reg["mb"] = mb
    reg["magic_ok"] = magic == b"GGUF"
    reg["economia_mb"] = velho_mb - mb
    reg["ok"] = magic == b"GGUF"
    log(f"{rotulo}: {mb} MB  GGUF={reg['magic_ok']}  economia vs {velho}: "
        f"{reg['economia_mb']} MB")
    return reg


def main() -> int:
    DEST.mkdir(parents=True, exist_ok=True)
    res = [um(*a) for a in ALVOS]
    ok = [r for r in res if r["ok"]]
    log(f"CONCLUIDO: {len(ok)}/{len(res)}")
    tot = sum(r.get("economia_mb") or 0 for r in ok)
    log(f"economia total se os incuments forem descontinuados: {tot} MB ({tot/1024:.1f} GiB)")
    return 0 if len(ok) == len(res) else 1


if __name__ == "__main__":
    sys.exit(main())
