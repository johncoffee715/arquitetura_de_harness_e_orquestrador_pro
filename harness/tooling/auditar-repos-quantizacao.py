#!/usr/bin/env python3
"""
Auditoria de repos de quantizacao: o que existe, quanto custa, e o que ja temos.

POR QUE: o crivo de 2026-09-26 provou que a escada de quantizacao NAO e
monotonica — o mais barato (Q2_K) venceu. Entao "escolher pelo peso" sem medir
e chutar. Este script nao escolhe: ele INVENTARIA. A escolha continua sendo do
crivo (R103) e do olho humano.

Le a API do huggingface (tamanhos reais em bytes) e cruza com o que esta em
disco. Nenhum download aqui — so metadados.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

PESOS = Path("{{HOME}}/pesos confyui")
FILTRAGEM = Path("{{WORKSPACE}}/modelos LLM/filtragem")
UTIL_MB = 16368 - 2500   # VRAM 16368 - reserve 2500, do log do ComfyUI

REPOS = {
    "H3": [
        ("unsloth/MiniMax-H3-GGUF", "1207647"),
        ("Abiray/MiniMax-H3-GGUF", "933037"),
        ("vantagewithai/MiniMax-H3-comfyUI-GGUF", "?"),
    ],
    "WAN": [
        ("QuantStack/Wan2.2-TI2V-5B-GGUF", "114739"),
        ("QuantStack/Wan2.2-I2V-A14B-GGUF", "?"),
        ("QuantStack/Wan2.2-T2V-A14B-GGUF", "651366"),
    ],
    "LTX": [
        ("Abiray/LTX-2.5-Distilled-GGUF", "?"),
        ("realrebelai/LTX-2.5_GGUFs", "?"),
        ("molbal/LTX-2.5-GGUF", "?"),
    ],
}


def tem_local(nome: str) -> str:
    for r in (PESOS / "diffusion_models", FILTRAGEM):
        p = r / nome
        if p.is_file():
            return f"{p.stat().st_size // (1 << 20)} MB"
    return ""


def api(repo: str) -> dict | None:
    url = f"https://huggingface.co/api/models/{repo}?blobs=true"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "crivo/1"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except Exception as e:                                  # noqa: BLE001
        print(f"    (api falhou: {type(e).__name__})")
        return None


def main() -> int:
    for familia, repos in REPOS.items():
        print(f"\n{'=' * 78}\n  {familia}\n{'=' * 78}")
        for repo, dl in repos:
            d = api(repo)
            if not d or "id" not in d:
                print(f"\n  {repo}  -> NAO EXISTE ou api indisponivel")
                continue
            sib = [s for s in d.get("siblings", []) if str(s.get("rfilename", "")).endswith(".gguf")]
            sib.sort(key=lambda s: s.get("size") or 0)
            print(f"\n  {repo}   downloads={d.get('downloads', dl)}  "
                  f"modificado={str(d.get('lastModified'))[:10]}  {len(sib)} .gguf")
            for s in sib[:14]:
                nome = s["rfilename"].split("/")[-1]
                mb = (s.get("size") or 0) // (1 << 20)
                marca = ""
                if tem_local(nome):
                    marca = f"  <-- JA TEMOS: {tem_local(nome)}"
                print(f"    {mb:>6} MB  {nome}{marca}")
            if len(sib) > 14:
                print(f"    ... e mais {len(sib) - 14}")
    print(f"\n{'=' * 78}")
    print(f"  orcamento util de VRAM: {UTIL_MB} MB (unet + TE + VAE tem de caber)")
    print(f"  Nenhum download foi feito. Este script so inventaria.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
