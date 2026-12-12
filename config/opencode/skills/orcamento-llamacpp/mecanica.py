#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""orcamento-llamacpp — orçamento determinístico de VRAM/RAM p/ slots llama.cpp.

Espelho textual do comfyui-jev (orçamento de DIFUSÃO): o lado TEXTUAL da casa
não tinha orçamento — fit de 27B-class se descobria no OOM (forja R4,
ranking 2026-09-30 #4). Aritmética OFFLINE stdlib pura, ZERO LLM no veredito,
ZERO tensor carregado: GGUF local => header real (técnica do
merge-lora-gguf.py:123-129 — 8 bytes de tamanho + header, sem tocar data);
sem arquivo => spec {params_B, quant, ctx, kv_quant, mtp} com tabela de
bytes/param documentada (menos exata; o envelope marca a fonte).

Termos do orçamento (cada um com fonte no gabarito.json):
  pesos   = bytes exatos do header GGUF | params_B x bpw[quant]
  kv      = 2 x kv_layers x n_embd_kv x ctx x bytes_kv
            (híbrida Gated DeltaNet: só camadas full-attention têm KV O(ctx);
             kv_layers do HEADER via full_attention_interval quando existe)
  mtp     = n_camadas_draft x (pesos / n_layers)   [ESTIMATIVA conservadora]
  overhead= compute buffers + runtime              [ESTIMATIVA calibrada]

Doutrinas medidas (comentários vivos, provas no gabarito):
  D3  b4-m6vE0iLzDec: KV Q8 vs Q4 = +2% score por +13% VRAM => Q4 default.
  D6  b4-m6vE0iLzDec: veredito de fit usa o PICO TOTAL da placa (board
      peak), não o delta — aqui: budget útil = vram_total - reserve - baseline.
  D7  b4-m6vE0iLzDec: MTP é alavanca de fit com custo de decode medido.
  D4  gm-vWGhX3aeFcg: oversize/offload NUNCA é slot System-1 (TTFT ~45s;
      medição da casa: prefill 86K ~9min no 27B IQ2_XXS CPU).
  D5  gm-vWGhX3aeFcg: modelo+KV+MTP deve caber na RAM COM headroom ANTES
      de subir o job (gate de admissão = par VRAM+RAM).
  R60-v3 (casa, 24/08): compute buffers DINÂMICOS estouram headroom mesmo
      quando KV+pesos cabem — "teoria KV+pesos sem margem de compute = OOM
      escondido". Piso de margem 2048 MB absorve o erro do overhead estimado.
  D4b b4-m6vE0iLzDec: quant menor != mais rápido (IQ2XS: -0.6 GB, -10.4 pts,
      +21 min) — downgrade que economiza <1 GB deve provar wall-time.

Saída: envelope GBNF (schema.gbnf) — veredito cabe|cabe_com_offload|
cabe_margem_estreita|nao_cabe + classe_slot reflexo|throughput|dense +
justificativa com a conta. O CLI valida a PRÓPRIA saída contra a
gramática antes de imprimir (fail-closed: exit 3, nada de JSON solto).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import struct
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# Constantes da casa — CADA UMA com fonte no gabarito.json (drift-gate nos
# testes). Unidades: MB = 1e6 bytes (os board peaks medidos em GB decimal).
# ---------------------------------------------------------------------------
PISO_MARGEM_MB = 2048.0
#  llama_budget.py HEADROOM_GB=2.0 ("sistema + compute buffers não
#  modelados") + R60-v3 (OOM escondido sem margem de compute).

RAM_HEADROOM_MB = 2048.0
#  gm-vWGhX3aeFcg D5: RAM COM headroom; R60-v3: "RAM 29/31GB + swap 16GB
#  usado" — sem headroom é thrash (thrash-guard é rede pós-fato, não orçamento).

DEFAULTS_BOARD = {
    "vram_total_mb": 16368.0,        # Vega Pro VII 16GB (comfyui-jev)
    "reserve_mb": 2500.0,            # intocável: o GPU dirige o monitor KDE
    "baseline_desktop_mb": 913.0,    # MEDIDO 2026-09-29, Firefox fechado
    "ram_disponivel_mb": 29000.0,    # R60-v3: RAM 29/31GB com pressão de swap
    "overhead_mb": 900.0,            # ESTIMATIVA (ver calibração abaixo)
}

# Calibração do overhead (falsificável — teste F3): no vídeo b4-m6vE0iLzDec,
# Qwen3.8-27B IQ3XXS @32k/Q4-KV/MTP3 mediu delta-acima-do-baseline de
# 12.31 GB. Pesos 27e9 x 3.0625/8 = 10.336 GB + KV 0.604 + MTP 0.485 =>
# overhead implícito ~0.89 GB (runtime + compute buffers @32k single-slot).
# DEFAULT 900 MB fecha a conta em <0.2% da medição de terceiro.

# Piso de tamanho p/ slot REFLEXO (System-1): maior reflexo VIVO da casa é
# granite-4.2-3b Q4_K_M = 2.24 GB (manifesto_llm.json); teto 2400 MB exclui
# 4B+ com folga. Em spec, vale também params_B <= 4.
REFLEXO_PESOS_TETO_MB = 2400.0
REFLEXO_PARAMS_B = 4.0

# ---------------------------------------------------------------------------
# Tabela ggml: id -> (block_elems, block_bytes) — fonte ggml.c GGML_TYPE_STATS.
# VALIDADA contra 3 GGUFs reais da casa (2026-09-30, drift <= 0.13%):
#   qwen35moe 35B IQ2_XXS (tipos 0,8,10,12,13,14,16,17,30), llama 3B
#   IQ3_XXS (13,17,18,21,22,23), qwen3 0.6B Q8_0 (0,8).
# ---------------------------------------------------------------------------
GGML_TIPOS = {
    0: (1, 4),       # F32
    1: (1, 2),       # F16
    2: (32, 18),     # Q4_0
    3: (32, 20),     # Q4_1
    6: (32, 22),     # Q5_0
    7: (32, 24),     # Q5_1
    8: (32, 34),     # Q8_0
    9: (32, 36),     # Q8_1
    10: (256, 84),   # Q2_K
    11: (256, 110),  # Q3_K
    12: (256, 144),  # Q4_K
    13: (256, 176),  # Q5_K
    14: (256, 210),  # Q6_K
    15: (256, 292),  # Q8_K
    16: (256, 66),   # IQ2_XXS
    17: (256, 74),   # IQ2_XS
    18: (256, 98),   # IQ3_XXS
    19: (256, 50),   # IQ1_S
    20: (32, 24),    # IQ4_NL
    21: (256, 110),  # IQ3_S
    22: (256, 80),   # IQ2_S
    23: (256, 136),  # IQ4_XS
    25: (256, 56),   # IQ1_M
    26: (1, 2),      # BF16
    27: (256, 69),   # TQ1_0
    28: (256, 82),   # TQ2_0
}

# bytes/elem p/ cache (derivados da MESMA tabela ggml — fonte única):
#   q4_0: 18/32 = 0.5625 · q4_1: 20/32 · q5_0: 22/32 · q5_1: 24/32
#   q8_0: 34/32 = 1.0625 · f16/bf16: 2.0
BYTES_KV = {
    "q4_0": 18 / 32, "q4_1": 20 / 32, "q5_0": 22 / 32, "q5_1": 24 / 32,
    "q8_0": 34 / 32, "f16": 2.0, "bf16": 2.0,
}

# Tabela bytes/param do modo spec: bpw puro do tipo = block_bytes*8/block_elems
# (fonte: mesma tabela ggml). Âncora da casa: IQ3_XXS 3.0625 bpw CONFIRMADO
# no manifesto_llm.json (substituicoes_2026_09_04: "IQ3_XXS 3.0625bpw") e
# IQ3_S 3.44 bpw ("IQ3_S 3.44bpw"). Misturas K_M/K_S: média documentada
# llama.cpp (arquivo real => header exato, sempre preferível).
BPW = {
    "IQ1_S": 50 * 8 / 256, "IQ1_M": 56 * 8 / 256,
    "IQ2_XXS": 66 * 8 / 256, "IQ2_XS": 74 * 8 / 256,
    "IQ2_S": 80 * 8 / 256, "IQ2_M": 2.7,
    "IQ3_XXS": 98 * 8 / 256, "IQ3_XS": 106 * 8 / 256,
    "IQ3_S": 110 * 8 / 256, "IQ3_M": 3.66,
    "IQ4_XS": 136 * 8 / 256, "IQ4_NL": 24 * 8 / 32,
    "Q2_K": 84 * 8 / 256, "Q3_K": 110 * 8 / 256,
    "Q4_K_S": 4.58, "Q4_K_M": 4.85, "Q5_K_S": 5.54, "Q5_K_M": 5.69,
    "Q6_K": 210 * 8 / 256, "Q8_0": 34 * 8 / 32,
    "Q4_0": 18 * 8 / 32, "Q4_1": 20 * 8 / 32, "Q5_0": 22 * 8 / 32,
    "Q5_1": 24 * 8 / 32, "BF16": 16.0, "F16": 16.0, "F32": 32.0,
}

# Arquiteturas conhecidas — CADA campo com fonte (ver gabarito.json).
# qwen3.8-27b: config.json OFICIAL Qwen/Qwen3.8-27B: num_hidden_layers=64,
#   full_attention_interval=4 (=> 64/4 = 16 camadas full-attn com KV;
#   as 48 Gated DeltaNet são estado recorrente, não O(ctx)),
#   num_key_value_heads=4 x head_dim=256 => n_embd_kv=1024.
# qwen3.6-35b-a3b: HEADER REAL do arquivo local (2026-09-30):
#   block_count=41, full_attention_interval=4 => kv_layers=ceil(41/4)=11,
#   head_count_kv=2 x key_length=256 => n_embd_kv=512.
ARQUITETURAS = {
    "qwen3.8-27b": {"n_layers": 64, "kv_layers": 16, "n_embd_kv": 1024},
    "qwen3.6-35b-a3b": {"n_layers": 41, "kv_layers": 11, "n_embd_kv": 512},
}


# ---------------------------------------------------------------------------
# Parser de header GGUF (v2/v3) — ZERO tensor carregado: lê só o cabeçalho
# (técnica merge-lora-gguf.py:123-129: tamanho no prólogo + parse estrutural,
# sem nunca buscar os dados). pesos exatos = file_size - data_start.
# ---------------------------------------------------------------------------
def _r_str(f):
    (n,) = struct.unpack("<Q", f.read(8))
    return f.read(n).decode("utf-8", "replace")


def _r_val(f, t):
    if t == 0:
        return struct.unpack("<B", f.read(1))[0]
    if t == 1:
        return struct.unpack("<b", f.read(1))[0]
    if t == 2:
        return struct.unpack("<H", f.read(2))[0]
    if t == 3:
        return struct.unpack("<h", f.read(2))[0]
    if t == 4:
        return struct.unpack("<I", f.read(4))[0]
    if t == 5:
        return struct.unpack("<i", f.read(4))[0]
    if t == 6:
        return struct.unpack("<f", f.read(4))[0]
    if t == 7:
        return bool(f.read(1)[0])
    if t == 8:
        return _r_str(f)
    if t == 9:
        et, = struct.unpack("<I", f.read(4))
        n, = struct.unpack("<Q", f.read(8))
        if et in (0, 1):          # bulk: bytes crus (vocabulários enormes)
            f.read(n)
            return []
        out = []
        for i in range(n):
            v = _r_val(f, et)
            if i < 4:
                out.append(v)
        return out
    if t == 10:
        return struct.unpack("<Q", f.read(8))[0]
    if t == 11:
        return struct.unpack("<q", f.read(8))[0]
    if t == 12:
        return struct.unpack("<d", f.read(8))[0]
    raise ValueError(f"tipo de metadado GGUF desconhecido: {t}")


def ler_header_gguf(path):
    """Lê o header de um GGUF real. Fail-closed: magic errada => ValueError."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"GGUF nao encontrado: {path}")
    file_size = path.stat().st_size
    with open(path, "rb") as f:
        magic = f.read(4)
        if magic != b"GGUF":
            raise ValueError(f"nao e' GGUF (magic {magic!r}): {path}")
        f.read(4)  # version (2/3 — layout do header identico p/ este leitor)
        (n_tensors,) = struct.unpack("<Q", f.read(8))
        (n_kv,) = struct.unpack("<Q", f.read(8))
        md = {}
        for _ in range(n_kv):
            k = _r_str(f)
            (t,) = struct.unpack("<I", f.read(4))
            md[k] = _r_val(f, t)
        soma_tabela = 0
        tipos = {}
        for _ in range(n_tensors):
            _r_str(f)  # nome do tensor (nao precisamos)
            (nd,) = struct.unpack("<I", f.read(4))
            ne = 1
            for d in struct.unpack("<" + "Q" * nd, f.read(8 * nd)):
                ne *= d
            (tt,) = struct.unpack("<I", f.read(4))
            f.read(8)  # offset
            tipos[tt] = tipos.get(tt, 0) + 1
            if tt in GGML_TIPOS:
                be, bb = GGML_TIPOS[tt]
                soma_tabela += math.ceil(ne / be) * bb
        data_start = (f.tell() + 31) // 32 * 32  # general.alignment=32
        align = md.get("general.alignment", 32)
        if align != 32:
            data_start = (f.tell() + align - 1) // align * align
        pesos_bytes = file_size - data_start  # EXATO: data section = pesos
        drift = abs(soma_tabela - pesos_bytes) / max(pesos_bytes, 1)

    arq = md.get("general.architecture", "")
    block_count = md.get(f"{arq}.block_count", 0)
    intervalo = md.get(f"{arq}.full_attention_interval", 0)
    # hibrido: so camadas full-attn pagam KV O(ctx); sem evidencia de
    # hibrido => TODAS as camadas (conservador, fail-closed).
    kv_layers = math.ceil(block_count / intervalo) if intervalo >= 1 \
        else block_count
    head_kv = md.get(f"{arq}.attention.head_count_kv", 0)
    key_len = md.get(f"{arq}.attention.key_length", 0)
    return {
        "arquitetura": arq,
        "nome": md.get("general.name", ""),
        "block_count": block_count,
        "kv_layers": kv_layers,
        "n_embd_kv": head_kv * key_len,   # GQA: total = heads x head_dim
        "context_length": md.get(f"{arq}.context_length", 0),
        "pesos_bytes": pesos_bytes,
        "soma_tabela_bytes": soma_tabela,
        "drift_tabela": drift,
        "tipos": tipos,
    }


# ---------------------------------------------------------------------------
# Aritmética
# ---------------------------------------------------------------------------
def kv_bytes(kv_layers, n_embd_kv, ctx, kv_quant):
    """KV = 2 x kv_layers x n_embd_kv x ctx x bytes_kv (contrato R4)."""
    if kv_quant not in BYTES_KV:
        raise ValueError(f"kv_quant desconhecido: {kv_quant!r} "
                         f"(validos: {sorted(BYTES_KV)})")
    if kv_layers <= 0 or n_embd_kv <= 0 or ctx <= 0:
        raise ValueError("kv_layers, n_embd_kv e ctx devem ser > 0")
    return 2 * kv_layers * n_embd_kv * ctx * BYTES_KV[kv_quant]


def _spec_arch(arch, n_layers, n_embd_kv, kv_layers=None):
    """Resolve camadas: arquitetura conhecida > explicito > ERRO (fail-closed)."""
    if arch:
        if arch not in ARQUITETURAS:
            raise ValueError(f"arch desconhecida: {arch!r} "
                             f"(conhecidas: {sorted(ARQUITETURAS)})")
        return ARQUITETURAS[arch]
    if n_layers is None or n_embd_kv is None:
        faltando = [n for n, v in (("n_layers", n_layers),
                                  ("n_embd_kv", n_embd_kv)) if v is None]
        raise ValueError(f"spec sem arch exige: {faltando} "
                         "(ou use --arch conhecida)")
    return {"n_layers": n_layers, "n_embd_kv": n_embd_kv,
            "kv_layers": kv_layers if kv_layers else n_layers}


def _classe_slot(veredito, params_b, pesos_mb):
    """classe_slot — doutrina D4 gm-vWGhX3aeFcg: oversize/offload NUNCA e'
    System-1 (TTFT ~45s; prefill 86K ~9min medido na casa no 27B IQ2_XXS).
    reflexo: residente com piso de margem coberto E pequeno (params_B<=4 ou
    pesos<=2400 MB — maior reflexo vivo: granite-4.2-3b 2.24 GB).
    dense: residente grande com folga (fused: 'dense models always resolve
    to the fused mechanism' — D6 do mesmo vídeo).
    throughput: margem estreita ou offload => slot de batch/deep-read."""
    if veredito in ("cabe_margem_estreita", "cabe_com_offload"):
        return "throughput"
    pequeno = (params_b is not None and params_b <= REFLEXO_PARAMS_B) \
        or (params_b is None and pesos_mb <= REFLEXO_PESOS_TETO_MB)
    return "reflexo" if pequeno else "dense"


def _alavanca(kv_quant, mtp, mtp_mb, ctx, veredito):
    """Alavanca de MENOR custo de qualidade por byte (ordem doutrinária)."""
    if veredito == "cabe":
        return ("cabe com piso de margem coberto; nenhuma alavanca obrigatoria")
    if kv_quant != "q4_0":
        return (f"trocar KV para q4_0 (D3 b4-m6vE0iLzDec: Q8=+2% score por "
                f"+13% VRAM; compra ruim. Q4 e' default canonico R66)")
    if mtp and mtp > 0:
        return (f"desligar MTP economiza {mtp_mb:.0f} MB (D7: alavanca de "
                f"fit com perda de decode especulativo)")
    if ctx > 8192:
        return ("baixar ctx (KV e' linear em ctx; D4b: quant menor nao e' "
                "atalho: IQ2XS perdeu 10.4 pts E ficou +21 min mais lento)")
    return ("quant step-down so com prova de wall-time nao-pior (D4b: "
            "economia <1 GB nao compensa)")


def orcamentar(pesos_mb, kv_layers, n_embd_kv, ctx, kv_quant, mtp, n_layers,
               params_b=None, vram_total_mb=DEFAULTS_BOARD["vram_total_mb"],
               reserve_mb=DEFAULTS_BOARD["reserve_mb"],
               baseline_desktop_mb=DEFAULTS_BOARD["baseline_desktop_mb"],
               ram_disponivel_mb=DEFAULTS_BOARD["ram_disponivel_mb"],
               overhead_mb=DEFAULTS_BOARD["overhead_mb"], fonte_pesos="spec_bpw"):
    """Motor puro: devolve o envelope tipado (formato travado por schema.gbnf)."""
    # C1+C2 (cientista 17/10): board declarado sem fonte inverte o veredito em
    # silencio. Fail-closed: board <=0 ou <1000 MB e' auto-contradicao; util
    # negativo e' impossivel (reserve+baseline > total). Nenhum texto, erro.
    if vram_total_mb is None or vram_total_mb <= 0 or vram_total_mb < 1000:
        raise ValueError(
            f"vram_total_mb invalido: {vram_total_mb!r} (precisa ser >1000 MB; "
            f"board declarado sem fonte e' auto-contradicao — use rocm-smi/"
            f"nvidia-smi medido)")
    util_mb = vram_total_mb - reserve_mb - baseline_desktop_mb  # D6: budget útil
    if util_mb < 0:
        raise ValueError(
            f"util_mb negativo ({util_mb:.1f}): reserve ({reserve_mb:.0f}) + "
            f"baseline ({baseline_desktop_mb:.0f}) > total ({vram_total_mb:.0f}) "
            f"— board inconsistente")
    if kv_quant not in BYTES_KV:
        raise ValueError(f"kv_quant desconhecido: {kv_quant!r}")
    kv_mb = kv_bytes(kv_layers, n_embd_kv, ctx, kv_quant) / 1e6
    if mtp and mtp > 0:
        if not n_layers or n_layers <= 0:
            raise ValueError("mtp>0 exige n_layers (camada draft ~= pesos/n_layers)")
        mtp_mb = mtp * (pesos_mb / n_layers)
    else:
        mtp_mb = 0.0
    total_mb = pesos_mb + kv_mb + mtp_mb + overhead_mb
    margem_mb = util_mb - total_mb
    sem_overhead = pesos_mb + kv_mb + mtp_mb
    ram_gate = "passa" if sem_overhead <= ram_disponivel_mb - RAM_HEADROOM_MB \
        else "estoura"   # D5: RAM COM headroom — sem headroom e' thrash

    if margem_mb >= PISO_MARGEM_MB:
        veredito = "cabe"
    elif margem_mb >= 0:
        veredito = "cabe_margem_estreita"
    elif ram_gate == "passa":
        veredito = "cabe_com_offload"
    else:
        veredito = "nao_cabe"

    classe = _classe_slot(veredito, params_b, pesos_mb)
    alavanca = _alavanca(kv_quant, mtp, mtp_mb, ctx, veredito)

    just = (f"pesos {pesos_mb:.1f} MB ({fonte_pesos}) + KV {kv_mb:.1f} MB "
            f"(2 x {kv_layers} camadas-KV x {n_embd_kv} n_embd_kv x {ctx} "
            f"ctx x {BYTES_KV[kv_quant]} B/elem {kv_quant}) + MTP {mtp_mb:.1f} MB"
            f" + overhead {overhead_mb:.0f} MB [ESTIMATIVA] = {total_mb:.1f} MB "
            f"vs util {util_mb:.1f} MB ({vram_total_mb:.0f} total - "
            f"{reserve_mb:.0f} reserve - {baseline_desktop_mb:.0f} baseline; "
            f"D6: veredito no board, nao no delta) => margem {margem_mb:.1f} MB "
            f"vs piso {PISO_MARGEM_MB:.0f} MB (R60-v3: teoria KV+pesos sem "
            f"margem de compute = OOM escondido) => {veredito}; "
            f"RAM gate {ram_gate} (D5: pesos+KV+MTP {sem_overhead:.1f} MB vs "
            f"{ram_disponivel_mb - RAM_HEADROOM_MB:.0f} MB com headroom); "
            f"classe {classe}"
            + (" (D4 gm-vWGhX3aeFcg: oversize/estreita NUNCA e' System-1: "
               "TTFT ~45s; prefill 86K ~9min medido na casa no 27B IQ2_XXS)"
               if classe == "throughput" else ""))

    avisos = ["overhead e' ESTIMATIVA (compute buffers dinamicos + runtime; "
              "R60-v3: nao existe margem de compute sem piso)"]
    claims = []
    if fonte_pesos == "spec_bpw":
        avisos.append("pesos por spec_bpw (+-8% vs arquivo: embeddings em "
                      "precisao maior e misturas K_M; arquivo real => "
                      "header exato, sempre preferivel)")
    if mtp and mtp > 0:
        claims.append(f"MTP{mtp} = {mtp} camadas draft (~1 camada "
                      f"transformer cada) e' ESTIMATIVA conservadora; custo de "
                      f"VRAM do MTP nao medido na casa (D7: alavanca com "
                      f"custo de decode medido por terceiro)")
    if veredito == "cabe_com_offload":
        avisos.append("offload = slot throughput: decode sobrevive, TTFT "
                      "nao (D4: TTFT ~45s oversize)")

    return {
        "veredito": veredito,
        "classe_slot": classe,
        "pesos_mb": round(pesos_mb, 2),
        "kv_mb": round(kv_mb, 2),
        "mtp_mb": round(mtp_mb, 2),
        "overhead_mb": round(float(overhead_mb), 2),
        "total_mb": round(total_mb, 2),
        "vram_util_mb": round(float(util_mb), 2),
        "margem_mb": round(margem_mb, 2),
        "ram_gate": ram_gate,
        "fonte_pesos": fonte_pesos,
        "alavanca_recomendada": alavanca,
        "justificativa": just,
        "avisos": avisos,
        "claims_sem_evidencia": claims,
    }


def orcamentar_spec(params_b, quant, ctx, kv_quant="q4_0", mtp=0,
                    arch=None, n_layers=None, n_embd_kv=None, kv_layers=None,
                    **board):
    """Modo spec: {params_B, quant, ctx, kv_quant, mtp} + tabela bytes/param."""
    if params_b is None or params_b <= 0:
        raise ValueError("spec exige params_B > 0")
    if quant not in BPW:
        raise ValueError(f"quant desconhecido: {quant!r} "
                         f"(validos: {sorted(BPW)})")
    a = _spec_arch(arch, n_layers, n_embd_kv, kv_layers)
    pesos_mb = params_b * 1e9 * BPW[quant] / 8 / 1e6
    env = orcamentar(pesos_mb=pesos_mb, kv_layers=a["kv_layers"],
                     n_embd_kv=a["n_embd_kv"], ctx=ctx, kv_quant=kv_quant,
                     mtp=mtp, n_layers=a["n_layers"], params_b=params_b,
                     fonte_pesos="spec_bpw", **board)
    env["justificativa"] = (
        f"pesos = {params_b}e9 x {BPW[quant]} bpw ({quant}) / 8 = "
        f"{pesos_mb:.1f} MB; " + env["justificativa"])
    return env


def orcamentar_gguf(path, ctx, kv_quant="q4_0", mtp=0, **board):
    """Modo GGUF real: bytes exatos do header, zero tensor carregado."""
    h = ler_header_gguf(path)
    if h["kv_layers"] <= 0 or h["n_embd_kv"] <= 0:
        raise ValueError(f"header sem camadas KV legiveis "
                         f"(arch={h['arquitetura']!r}) — fail-closed")
    pesos_mb = h["pesos_bytes"] / 1e6
    env = orcamentar(pesos_mb=pesos_mb, kv_layers=h["kv_layers"],
                     n_embd_kv=h["n_embd_kv"], ctx=ctx, kv_quant=kv_quant,
                     mtp=mtp, n_layers=h["block_count"], params_b=None,
                     fonte_pesos="gguf_header", **board)
    env["justificativa"] = (
        f"header real {h['arquitetura']} block_count={h['block_count']} "
        f"kv_layers={h['kv_layers']} n_embd_kv={h['n_embd_kv']} "
        f"(drift tabela {h['drift_tabela']*100:.2f}%); "
        + env["justificativa"])
    if h["drift_tabela"] > 0.02:
        env["avisos"].append(
            f"drift tabela ggml {h['drift_tabela']*100:.2f}% > 2%: tipos "
            f"nao mapeados: {sorted(h['tipos'])} (pesos exatos do data "
            f"section continuam validos)")
    return env


# ---------------------------------------------------------------------------
# Caso default = contrato exato da forja R4 (o que o packet pede).
# ---------------------------------------------------------------------------
CASO_CONTRATO = dict(params_b=27.0, quant="IQ3_XXS", arch="qwen3.8-27b",
                     ctx=32768, kv_quant="q4_0", mtp=3)


def selftest() -> int:
    """Checks do contrato de forja — stdout, zero LLM."""
    env = orcamentar_spec(**CASO_CONTRATO)
    checks = [
        ("F1 27B IQ3XXS @32k/Q4/MTP3 Vega => cabe_margem_estreita",
         env["veredito"] == "cabe_margem_estreita"),
        ("F1b classe throughput (nunca reflexo)",
         env["classe_slot"] == "throughput"),
        ("F3 conta fecha na ancora 12.31 GB (+-5%)",
         abs(env["total_mb"] - 12310) / 12310 <= 0.05),
        ("F3b KV exato 603.98 MB (2x16x1024x32768x0.5625)",
         abs(env["kv_mb"] - 603.98) < 0.5),
        ("alavanca aponta MTP (D7)", "MTP" in env["alavanca_recomendada"]),
    ]
    print("SELFTEST orcamento-llamacpp — caso contrato:")
    for rotulo, ok in checks:
        print(f"  [{'OK' if ok else 'FALHOU'}] {rotulo}")
    if not all(ok for _, ok in checks):
        return 1
    print(f"  envelope: {json.dumps(env, ensure_ascii=True)[:120]}...")
    return 0


# ---------------------------------------------------------------------------
# CLI — fail-closed em 3 niveis: entrada (exit 2), gramatica (exit 3),
# veredito negativo (exit 1). Saidas sempre ASCII (schema.gbnf sem \u).
# ---------------------------------------------------------------------------
def _carregar_compilador_gbnf():
    """R2 recurso unico global: importa o compilador de ../h3-cost-gate."""
    h3 = SKILL_DIR.parent / "h3-cost-gate" / "mecanica.py"
    if not h3.is_file():
        raise RuntimeError("compilador R2 indisponivel: h3-cost-gate/mecanica.py")
    spec = importlib.util.spec_from_file_location("h3_cost_gate_mecanica", h3)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.compilar_grammar


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="orcamento-llamacpp — orçamento determinístico de slots "
                    "llama.cpp (espelho textual do comfyui-jev)")
    ap.add_argument("--gguf", help="GGUF real local (bytes exatos do header)")
    ap.add_argument("--spec", help="JSON spec {params_B,quant,arch|n_layers,"
                                   "n_embd_kv,ctx,kv_quant,mtp}")
    ap.add_argument("--spec-file", help="arquivo com o JSON spec")
    ap.add_argument("--ctx", type=int, help="contexto (tokens)")
    ap.add_argument("--kv-quant", default="q4_0", choices=sorted(BYTES_KV),
                    help="precisao do cache (default q4_0 — D3: Q4 canonico)")
    ap.add_argument("--mtp", type=int, default=0,
                    help="camadas/tokens draft MTP (ex.: 3)")
    ap.add_argument("--vram-total-mb", type=float,
                    default=DEFAULTS_BOARD["vram_total_mb"])
    ap.add_argument("--reserve-mb", type=float,
                    default=DEFAULTS_BOARD["reserve_mb"])
    ap.add_argument("--baseline-desktop-mb", type=float,
                    default=DEFAULTS_BOARD["baseline_desktop_mb"])
    ap.add_argument("--ram-disponivel-mb", type=float,
                    default=DEFAULTS_BOARD["ram_disponivel_mb"])
    ap.add_argument("--overhead-mb", type=float,
                    default=DEFAULTS_BOARD["overhead_mb"],
                    help="ESTIMATIVA compute+runtime (default 900 calibrado)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()

    try:
        if args.gguf:
            if not args.ctx:
                print("erro: --gguf exige --ctx", file=sys.stderr)
                return 2
            env = orcamentar_gguf(
                args.gguf, ctx=args.ctx, kv_quant=args.kv_quant, mtp=args.mtp,
                vram_total_mb=args.vram_total_mb, reserve_mb=args.reserve_mb,
                baseline_desktop_mb=args.baseline_desktop_mb,
                ram_disponivel_mb=args.ram_disponivel_mb,
                overhead_mb=args.overhead_mb)
        elif args.spec or args.spec_file:
            if args.spec_file:
                spec = json.loads(Path(args.spec_file).read_text(encoding="utf-8"))
            else:
                spec = json.loads(args.spec)
            if args.ctx:
                spec["ctx"] = args.ctx
            if "ctx" not in spec:
                print("erro: spec sem ctx", file=sys.stderr)
                return 2
            spec.setdefault("kv_quant", args.kv_quant)
            spec.setdefault("mtp", args.mtp)
            board = {k: v for k, v in (
                ("vram_total_mb", args.vram_total_mb),
                ("reserve_mb", args.reserve_mb),
                ("baseline_desktop_mb", args.baseline_desktop_mb),
                ("ram_disponivel_mb", args.ram_disponivel_mb),
                ("overhead_mb", args.overhead_mb)) if v is not None}
            env = orcamentar_spec(**spec, **board)
        else:
            # caso default = contrato exato da forja (Qwen3.8-27B na Vega)
            env = orcamentar_spec(**CASO_CONTRATO)
    except (ValueError, FileNotFoundError, KeyError, json.JSONDecodeError) as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2

    saida = json.dumps(env, ensure_ascii=True)
    try:
        compilar = _carregar_compilador_gbnf()
        grammar = compilar((SKILL_DIR / "schema.gbnf").read_text(encoding="utf-8"))
    except (RuntimeError, OSError) as e:
        print(f"erro: {e}", file=sys.stderr)
        return 3
    if not grammar.match(saida):  # a saida do gate tb e' gateada
        print("erro: saida violou schema.gbnf — bug no motor, nada enviado",
              file=sys.stderr)
        return 3
    print(saida)
    return 1 if env["veredito"] == "nao_cabe" else 0


if __name__ == "__main__":
    sys.exit(main())
