#!/usr/bin/env python3
"""
Crivo de VRAM do ComfyUI — memória primeiro, qualidade depois.

POR QUE EXISTE: no ecossistema LLM a memoria é auditada antes de canonizar
(R87 small-first, R103 régua justa, R104 criva de piso de quantização). No
ComfyUI isso nunca foi feito: os pesos foram escolhendo por "o vídeo falou que
funciona" e o resultado é um workflow (`01-qwen-image-21-t2i-BF16`) com 8,6 GB
de déficit que só funciona empurrando quase tudo pra CPU.

ESTE CRIVO NÃO MEDE QUALIDADE. Mede o orçamento, e é reversível: se um modelo
cabe, ele é candidato; se a qualidade depois reprovar, o modelo volta. Ordem
deliberada — memoria é critério determinístico, qualidade exige olho humano.

COMO A CONTA É FEITA (tudo medido em disco, nada chutado):
    util  = vram_total_mb - reserve_vram_mb      (reserve: o mesmo GPU dirige
                                                   o monitor do KDE)
    peso  = unet + text_encoder + vae_video [+ vae_audio]
    folga = util - peso
    veredito:
        folga >= 0                 -> cabe                (sem offload)
        folga < 0 e |folga| <= RAM -> cabe_com_offload    (funciona, lento)
        folga < 0 e |folga| >  RAM -> nao_cabe            (ofload nao segura)

    ATENÇÃO: `folga` negativo não é o custo do offload. Offload custa LATÊNCIA
    (PCIe) a cada passo, não MemAvailable. O teste é `|folga| <= MemAvailable
    no instante do load` — se o que falta não couber na RAM livre, não há para
    onde descarregar. Os dois números são lidos do sistema, não estimados.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

PESOS = Path("{{HOME}}/pesos confyui")
FILTRAGEM = Path("{{WORKSPACE}}/modelos LLM/filtragem")

# do log do ComfyUI: "Total VRAM 16368 MB"; --reserve-vram 2.5 do restart-comfy.sh
VRAM_TOTAL_MB = 16368
RESERVE_MB = 2500
UTIL_MB = VRAM_TOTAL_MB - RESERVE_MB


def tamanho_mb(p: Path) -> int:
    try:
        return p.stat().st_size // (1 << 20)
    except OSError:
        return 0


def achar(nome: str, raizes: list[Path] | None = None) -> Path | None:
    raizes = raizes or [PESOS / "diffusion_models", PESOS / "clip", PESOS / "vae",
                        PESOS / "text_encoders", PESOS / "clip_projections", FILTRAGEM]
    for r in raizes:
        if not r.is_dir():
            continue
        alvo = r / nome
        if alvo.is_file():
            return alvo
    return None


def ram_livre_mb() -> int:
    try:
        for l in Path("/proc/meminfo").read_text().splitlines():
            if l.startswith("MemAvailable:"):
                return int(l.split()[1]) // 1024
    except OSError:
        pass
    return 0


# ── o inventário: combos REAIS que existem na máquina ──────────────────────
# (unet, text_encoder, vae_video, vae_audio) — o par é o que define o workflow.
COMBOS = [
    # Qwen-Image 2.1 — a curva de quantização, que é o objeto do crivo
    # CANÔNICO: Q2_K (vencedor do crivo A/B de 2026-09-26 — melhor detalhe
    # 98,85% e maior contraste 33,2 das 4; escada NÃO é monotônica)
    ("qwen-image-2.1 Q2_K  (CANONICO)", "qwen-image-2.1-Q2_K.gguf",
     "qwen3vl_8b_int8_convrot.safetensors", "qwen_image_2.1_vae_bf16.safetensors", None),
    # SEGUNDA TIER: o user julguou o Q3_K_XL visualmente melhor em riqueza.
    # Mantido por decisao humana, nao por metrica — e a metrica discordou
    # (detalhe 98,62% e contraste 26,0, os MENORES das 4). Duas configuracoes
    # para dois papeis: economia e qualidade.
    ("qwen-image-2.1 Q3_K_XL (qualidade)", "qwen-image-2.1-Q3_K_XL.gguf",
     "qwen3vl_8b_int8_convrot.safetensors", "qwen_image_2.1_vae_bf16.safetensors", None),
    # descartado no crivo: qwen-image-2.1-Q2_K (variante b, orelha derretida)
    # Qwen-Image 2512 (o outro diT de imagem que você tem)
    ("qwen-image-2512 FP8", "qwen_image_2512_fp8_e4m3fn.safetensors",
     "qwen3vl_8b_int8_convrot.safetensors", "qwen_image_2.1_vae_bf16.safetensors", None),
    # MiniMax H3 — vídeo, a rota já provada
    ("H3 ref2va Q2_K  (CANONICO video)", "minimax_h3_ref2va_pruned-Q2_K.gguf",
     "qwen3-vl-4b-heretic_fp8_e4m3fn.safetensors", "minimax_h3_video_vae_int8_convrot.safetensors",
     "minimax_h3_audio_vae_fp32.safetensors"),
    ("H3 fl2va UD-Q2_K_XL (1o->ultimo frame)", "minimax_h3_fl2va_pruned-UD-Q2_K_XL.gguf",
     "qwen3-vl-4b-heretic_fp8_e4m3fn.safetensors", "minimax_h3_video_vae_int8_convrot.safetensors",
     "minimax_h3_audio_vae_fp32.safetensors"),
    ("H3 ref2va Q3_K  (tier qualidade)", "minimax_h3_ref2va_pruned-Q3_K.gguf",
     "qwen3-vl-4b-heretic_fp8_e4m3fn.safetensors", "minimax_h3_video_vae_int8_convrot.safetensors",
     "minimax_h3_audio_vae_fp32.safetensors"),
    # Wan 2.2 Ti2V 5B — a variante de UM SÓ modelo. A T2V-A14B precisa de
    # HighNoise + LowNoise (16.320 MB) e estoura o orcamento antes de qualquer
    # text encoder: nao_cabe por aritmetica, nao por aperto.
    ("Wan 2.2 Ti2V 5B Q4_K_M", "Wan2.2-TI2V-5B-Q4_K_M.gguf",
     "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "wan2.2_vae.safetensors", None),
    # LTX 2.5 e 2.3 FORA: o text encoder Gemma4-12B int8 tem 14.660 MB contra
    # um orcamento util INTEIRO de 13.868. O 2.3 ja estoura sem ele.
]


def avaliar() -> list[dict]:
    ram = ram_livre_mb()
    out = []
    for nome, unet, te, vae, vae_a in COMBOS:
        partes = {"unet": achar(unet), "text_encoder": achar(te), "vae": achar(vae),
                  "vae_audio": achar(vae_a) if vae_a else None}
        if not partes["unet"] or not partes["text_encoder"]:
            out.append({"nome": nome, "veredito": "ausente",
                        "falta": [k for k, v in partes.items() if k in ("unet", "text_encoder") and not v]})
            continue
        mb = {k: tamanho_mb(v) for k, v in partes.items() if v}
        total = sum(mb.values())
        folga = UTIL_MB - total
        if folga >= 0:
            ver, motivo = "cabe", f"sobra {folga} MB de folga na VRAM"
        elif abs(folga) <= ram:
            ver, motivo = "cabe_com_offload", f"faltam {abs(folga)} MB → RAM livre {ram} MB segura"
        else:
            ver, motivo = "nao_cabe", f"faltam {abs(folga)} MB > RAM livre {ram} MB"
        out.append({"nome": nome, "veredito": ver, "motivo": motivo,
                    "componentes_mb": mb, "total_mb": total,
                    "folga_mb": folga, "economia_vs_bf16": None})
    base = next((r for r in out if r["nome"].startswith("qwen-image-2.1 BF16")), None)
    if base and base.get("total_mb"):
        for r in out:
            if r.get("total_mb"):
                r["economia_vs_bf16"] = base["total_mb"] - r["total_mb"]
    return out


def main() -> int:
    linhas = avaliar()
    cabem = [r for r in linhas if r["veredito"] == "cabe"]
    print(f"  VRAM {VRAM_TOTAL_MB} MB  - reserve {RESERVE_MB} MB  =  UTIL {UTIL_MB} MB")
    print(f"  RAM livre agora: {ram_livre_mb()} MB\n")
    print(f"  {'modelo':<34} {'unet':>7} {'TE':>7} {'vae':>6} {'total':>7} {'folga':>8}  veredito")
    print("  " + "-" * 84)
    for r in sorted(linhas, key=lambda x: (x["veredito"] == "nao_cabe",
                                           x["veredito"] == "cabe_com_offload",
                                           x.get("total_mb") or 0)):
        if r["veredito"] == "ausente":
            print(f"  {r['nome']:<34} {'—':>7} {'—':>7} {'—':>6} {'—':>7} {'—':>8}  AUSENTE {r['falta']}")
            continue
        c = r["componentes_mb"]
        g = r.get("economia_vs_bf16")
        eco = f"  (-{g} MB)" if g and g > 0 else ""
        print(f"  {r['nome']:<34} {c.get('unet',0):>7} {c.get('text_encoder',0):>7} "
              f"{c.get('vae',0):>6} {r['total_mb']:>7} {r['folga_mb']:>+8}  {r['veredito']}{eco}")
    print(f"\n  CABEM sem offload: {len(cabem)}")
    for r in cabem:
        print(f"    ✓ {r['nome']}  (folga {r['folga_mb']} MB)")
    print("\n  NOTA: este crivo mede SÓ memória. Qualidade é rodada seguinte, com olho humano.")
    print("  NOTA: 'cabe_com_offload' funciona, mas o custo é latência PCIe por passo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
