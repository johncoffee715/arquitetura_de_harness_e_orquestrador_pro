#!/usr/bin/env python3
"""
mecanica.py — comfyui-jev: orçamento de VRAM determinístico + consulta JEV consultiva.

Forja 2026-09-26 (executor-f4). A parte determinística é o valor real:
aritmética pura, stdlib, zero LLM. A malha JEV (:9198) só enriquece, em
SOMBRA (R103) — o veredito categórico (R28) é sempre da aritmética e o
render NUNCA é bloqueado por causa da malha (fail-closed absoluto).
Termo de co-residência: medido 2026-09-29, pipeline microsolder, boot
canônico — ver bloco CO-RESIDÊNCIA DO PIPELINE abaixo e SKILL.md
"Co-residência do pipeline (termo do orçamento)".

Contexto MEDIDO (2026-09-26, não re-derivar — ver conceito.md):
  Hardware: Vega Pro VII 16 GB (gfx906, ROCm 5.7), RAM 31,2 GB.
  ComfyUI 0.37.0: --listen 127.0.0.1 --port 8189 --lowvram
                  --use-split-cross-attention --reserve-vram 2.5
                  --disable-pinned-memory
  VRAM total (log): 16368 MB; reserve 2500 MB -> util p/ pesos 13868 MB.
  Workflow H3 (pesos em disco): unet w4a8 11226 + text encoder 5000 +
    video VAE 3025 + audio VAE 578 + clip proj 291 = 20120 MB
    -> déficit 6252 MB para offload em RAM.
  OOM 1 (amostragem, model.py:189 -> rope.py:85 _rms_rope1 -> rms_norm):
    requisição de ativação de 1,38 GiB; buffer reservado 1091 MB.
  OOM 2 (text encoder, attention.py:268 attention_basic, einsum
    'b i d, b j d -> b i j'): requisição de 3,57 GiB — O(N²) em tokens.
  OOM 3 (atenção DENSE do unet, 2026-09-26 à noite, 2 OOMs: 16,6323 GiB
    com i=8929 e 15,3218 GiB com i=8570): nó ModelAttentionBackend
    pytorch/sdpa no grafo -> set_model_optimized_attention
    (model_patcher.py:689-695) -> override vence o global
    (attention.py:217-223 roda antes de :233) -> ATen sem mem-efficient no
    gfx906 materializa b·h·i·i em fp32. Lei: bytes = i² × heads ×
    bytes_por_elemento (h=56, fp32: back-solve exato dos 2 pontos).
  OOM 4 (atenção FATIADA degenerada, 2026-09-27, Wan 2.2 TI2V fp16):
    o attention_split só fatia se i % steps == 0 (attention.py:446); se
    não divide, a "fatia" é a matriz CHEIA i²·heads·bytes. A ladder
    interna (steps = 2^ceil(log2(3·matriz/livre)), attention.py:421-425;
    OOM => steps *= 2 até 64, attention.py:479-481) só produz POTÊNCIAS
    DE 2 e só SOBE — cega à divisibilidade. Medido: 960×544×97 -> i=12750
    -> matriz cheia 24×12750²×2 B = 7,27 GiB -> 2 OOMs idênticos com
    ladder 8/16/32/64 (nenhuma divide 12750 = 2×6375; só o 2 divide e a
    ladder nunca desce até ele); 832×480×97 -> i=9750 -> steps inicial 2
    divide -> fatia 2,12 GiB -> SUCCESS. A i do Wan 2.2 TI2V é fórmula
    VERIFICADA no código: T_lat = ((frames-1)//4)+1 e latent H/16 × W/16
    de 48 canais (nodes_wan.py:1435), patchify (1,2,2)
    (model_detection.py:744, wan/model.py:505) => i = T_lat × (H//32) ×
    (W//32); heads = dim//128 = 24 (dim 3072 do 5B, model_detection.py:741).
  CO-RESIDÊNCIA DO PIPELINE (MEDIDO 2026-09-29, pipeline microsolder,
    boot canônico 5 flags, Firefox fechado, baseline VRAM 913 MB): no Wan
    TI2V sob --lowvram a sequência de load é VAE WanVAE (1344 MB full) ->
    encoder WanTEModel (6419 MB full) -> unet: encoder+VAE ficam
    RESIDENTES durante TODA a amostragem, então o unet NUNCA vê mais que
    ~6,4 GB ("6.399 MB usable, 6.381 loaded, 3.155 MB offloaded",
    comfyui-toggle.log). A flag --disable-smart-memory (cli_args.py:192)
    é INEFICAZ sob --lowvram (medido com boot +flag: "0 models unloaded",
    idêntico — o loader lowvram pega o que está livre e nunca exige/
    desocupa o encoder). TERMO DO ORÇAMENTO (R5):
      unet_efetivo = VRAM_total − baseline_desktop(913) − reserve(2500)
                   − encoder_coresidente(6419) − VAE(1344)
    ≈ 5192 MB de PISO TEÓRICO conservador (o usable REAL medido 6399 é
    maior — reserve/baseline não são alocações simultâneas; fail-closed
    = piso). Inventário aceita "coresidentes" (lista de nomes de pesos)
    e "baseline_desktop_mb"; sem eles, o contrato antigo não muda.
  AS QUATRO CAUSAS SÃO DIFERENTES: ativação cresce com width×height×frames
  (linear); atenção do encoder cresce com tokens² (quadrática); atenção
  dense do unet cresce com i² (quadrática) MAS SÓ EXISTE se o grafo
  declara backend materializante (pytorch/sdpa) — sem o nó, o
  --use-split-cross-attention do boot processa por chunks; e a atenção
  FATIADA (split/sub_quad, o backend do boot canônico) só é fatiada DE
  FATO se a ladder de steps alcança um divisor de i — achatar i não
  basta, tem que ser divisível (OOM 4). O envelope registra as quatro
  separadas — nunca soma-as num "pico" único sem rotular.

API:
    orcamento(inventario) -> envelope R28 (cabe|cabe_com_offload|nao_cabe)
    atencao_encoder_mb(tokens, heads) -> MB  (fórmula exata, O(N²))
    atencao_unet_dense_mb(i, heads, bytes_elem) -> MB  (OOM 3, fórmula exata)
    tokens_attn_i(video, ref, text) -> i  (lei: video + 2×ref + text)
    tokens_wan22_ti2v(w, h, frames) -> i  (OOM 4, fórmula verificada no código)
    fatia_attention_split(i, heads, bytes, livre) -> OOM 4: k, consumo, degenerado
    ativacao_amostragem_mb(w, h, frames) -> MB  (ESTIMATIVA linear — ver constante)
    alavancas(orcamento) -> 5 alavancas por ORDEM DE CUSTO com bytes poupados
    estado_jev(orcamento) -> resumo numérico compacto p/ a malha
    consulta_jev(orcamento, url, timeout, registrar_sombra) -> sombra, fail-closed
    avaliar(inventario, ...) -> {"orcamento", "alavancas", "jev"}

CLI:
    mecanica.py                       # caso real H3 -> envelope completo
    mecanica.py --inventario inv.json
    mecanica.py --sem-jev             # aritmética pura, zero rede
    mecanica.py --selftest

stdlib pura. Testes de comportamento: tests/test_comfyui_jev.py.
"""

import argparse
import datetime
import json
import math
import os
import sys

# ───────────────────────────── constantes de fábrica ────────────────────────

MB = 1_000_000  # MB DECIMAL (10^6 B): mesma aritmética das medidas
                # (11226 MB = "11,2 GB"; util = 16368 − 2500 = 13868)

VRAM_TOTAL_MB_PADRAO = 16368     # MEDIDO no log do ComfyUI (Vega Pro VII 16 GB)
RESERVE_VRAM_MINIMO_MB = 2500    # MEDIDO (--reserve-vram 2.5). OBRIGATÓRIO:
                                 # o MESMO GPU dirige o monitor KDE; baixar o
                                 # reserve congela o desktop. Intocável por baixo.
RAM_DISPONIVEL_MB_PADRAO = 31200  # 31,2 GB MEDIDOS no host (32 GB físicos)

# ESTIMATIVA — NÃO MEDIÇÃO DIRETA. Ativação de amostragem cresce com
# width×height×frames; esta constante foi CALIBRADA num único ponto medido
# (960×544×170f) para reproduzir a requisição de 1,38 GiB que matou o OOM 1:
#   1,38 GiB / (960×544×170 px·frames) = 16,7 bytes por pixel·frame
# NÃO finja precisão que não existe: PRECISA DE RECALIBRAÇÃO com medições
# reais em outras resoluções/frame counts antes de virar carga de gate.
BYTES_POR_PX_FRAME = 16.7

# PRESSUPOSTO — NÃO MEDIDO no log do OOM 2. Qwen3-VL-4B usa GQA 32Q/8KV;
# a requisição medida de 3,57 GiB é consistente com heads=32 em ~7740 tokens.
# O caller que souber o valor real passa por cima via "attn_heads".
ATTN_HEADS_PADRAO = 32

# OOM 3 — atenção DENSE do unet MATERIALIZADA (2026-09-26, 2 OOMs medidos no
# H3 ref2va Q2_K: 16,6323 GiB com i=8929 e 15,3218 GiB com i=8570). Quando o
# grafo traz ModelAttentionBackend pytorch/sdpa (ou GGUFLoaderKJ
# attention_override=sdpa), o ATen sem mem-efficient no gfx906 usa o backend
# MATH e materializa a matriz b·h·i·i INTEIRA — e o override do nó vence o
# global (attention.py:217-223 roda antes de :233), logo o
# --use-split-cross-attention do boot NUNCA roda com o nó no grafo.
ATTN_HEADS_UNET_PADRAO = 56  # back-solve EXATO dos 2 OOMs (2 pontos batem)
ATTN_DTYPE_BYTES_PADRAO = 4   # MEDIDO: unet GGUF "manual cast: torch.float32"
                              # + ClipProj h.float() (clipproj_nodes.py:463)
ATTN_BACKENDS_MATERIALIZANTES = frozenset({
    "pytorch attention", "pytorch", "sdpa",
    "comfy kitchen attention",  # sem kernel no gfx906: nó cai p/ pytorch
})
ATTN_BACKENDS_CHUNKED = frozenset({
    "split attention", "split", "sub quadratic attention", "sub_quad",
    "optimized",  # resolve p/ o global do boot (split nesta máquina)
})

# OOM 4 — a atenção FATIADA (attention_split, o backend do boot canônico)
# só fatia se i % steps == 0. A linha que decide é a attention.py:446:
#   slice_size = q.shape[1] // steps if (q.shape[1] % steps) == 0 else q.shape[1]
# — sem divisor, a "fatia" é a matriz CHEIA i²·heads·bytes, e a alloc é a
# do einsum da attention.py:453 (a linha do OOM medido). A ladder interna
# é CEGA à divisibilidade: steps inicial = 2^ceil(log2(3·matriz/livre))
# (attention.py:421-425, modifier=3 em :419-420), OOM => steps *= 2 até 64
# (attention.py:479-481) — só POTÊNCIAS DE 2, só PARA CIMA. 12750 = 2×6375
# é divisível só pelo 2, e a ladder (inicial 4 no caso medido, depois
# 8/16/32/64 — comfyui_8189.prev.log:180-186) NUNCA desce até ele.
# MEDIDO 2026-09-27 (Wan 2.2 TI2V fp16, boot canônico):
#   960×544×97 -> i=12750 -> matriz cheia 7,27 GiB -> OOM ×2 idênticos;
#   832×480×97 -> i=9750  -> steps inicial 2 divide -> fatia 2,12 GiB
#                           -> SUCCESS (38,84 s/it, 18,03 min, pico 8,10 GB);
#   1280×704×121 -> i=27280 -> divisível por 16 (steps inicial no boot
#                           seco) -> fatiada -> as 2 provas históricas.
ATTN_SPLIT_MODIFIER = 3        # attention.py:419-420 (mem_required = 3×tensor)
ATTN_SPLIT_STEPS_MAX = 64      # attention.py:429-432 (inicial > 64: raise) e :479-481
WAN22_TI2V_HEADS = 24          # model_detection.py:741 (num_heads = dim//128,
                               # dim 3072 do 5B — header safetensors medido)
WAN22_TI2V_BYTES = 2           # fp16 (header safetensors: dtype F16)
FAMILIAS_UNET_CONHECIDAS = frozenset({"wan22_ti2v"})
# VRAM LIVRE NO MOMENTO DA ATENÇÃO — não confundir com a util inteira: é
# contra ESTA que a attention.py:408 (get_free_memory) decide os steps.
# MEDIDO: o lowvram decidiu 6366.41 / 6365.06 / 6365.14 MB "usable" p/
# pesos nos 3 loads do Wan fp16 (comfyui_8189.log:142 e :355, prev:~141)
# => livre na atenção = util 13868 − 6366 = 7502 MB. Reproduz os steps
# iniciais medidos EXATOS: 4 p/ i=12750 (23409/7502=3,12) e 2 p/ i=9750
# (13689/7502=1,82). Caller com medição própria sobrepõe via
# "vram_livre_atencao_mb".
VRAM_LIVRE_ATENCAO_PADRAO = 7502.0

UNET_GGUF_Q2_K_MB = 6400   # MEDIDO em disco (alternativa de último recurso)
PASSO_PATCH = 16            # DiT exige patch alignment (pad_to_patch_size)

JEV_URL_PADRAO = "http://127.0.0.1:9198/v1/decisions"
JEV_TIMEOUT_S = 2.0
LAMINAS = ("comfyui.oom_risco", "comfyui.alavanca",
           "comfyui.offload_viavel", "comfyui.prompt_curto")

_RAIZ_SKILLS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
_JEV_CLIENT_PATH = os.path.join(_RAIZ_SKILLS, "jev-mesh", "tooling", "jev_client.py")
TEMPLATES_PATH = os.path.join(_RAIZ_SKILLS, "jev-mesh", "tooling", "templates.json")
SHADOW_LOG = ("{{WORKSPACE}}/cerebro com IA/"
              "benchmarks/mesh-shadow.jsonl")

_CAMPOS_OBRIGATORIOS = ("vram_total_mb", "reserve_vram_mb", "pesos",
                        "width", "height", "frames")

_ESTIMATIVAS = {
    "ativacao_amostragem": (
        "ESTIMATIVA (não medição): BYTES_POR_PX_FRAME=16.7 calibrada num "
        "único ponto medido (960×544×170f, requisição de 1,38 GiB do OOM 1 "
        "em rope.py:85). PRECISA DE RECALIBRAÇÃO em outras geometrias."),
    "atencao_encoder": (
        "FÓRMULA EXATA tokens²×heads×2 bytes (a conta que matou o OOM 2, "
        "attention.py:268). heads=32 é PRESSUPOSTO (Qwen3-VL-4B) quando o "
        "caller não informa — não medido no log."),
    "atencao_unet_dense": (
        "FÓRMULA EXATA i²×heads×bytes_por_elemento (OOM 3, 2 OOMs medidos "
        "2026-09-26: i=8929→16,6323 GiB; i=8570→15,3218 GiB; h=56 fp32, "
        "back-solve exato dos 2 pontos). SÓ materializa se o grafo tiver "
        "backend pytorch/sdpa: o override do nó vence o global "
        "(attention.py:217-223 roda antes de :233) — com o nó no grafo o "
        "--use-split-cross-attention do boot NUNCA roda."),
    "atencao_unet_fatiada": (
        "OOM 4, FÓRMULA EXATA matriz=i²×heads×bytes com a ESCADA de steps "
        "do runtime: mem_required=3×matriz (attention.py:419-420), steps "
        "inicial=2^ceil(log2(mem/livre)) (:421-425), slice=i//steps SÓ SE "
        "i%steps==0 — senão a matriz CHEIA (:446, a linha que degenera; a "
        "alloc é o einsum :453). Ladder de OOM só dobra até 64 (:479-481): "
        "só potências de 2, só para cima, CEGA à divisibilidade. MEDIDO "
        "2026-09-27: i=12750 (só o 2 divide; ladder 4→8→16→32→64) => 7,27 "
        "GiB cheios => OOM ×2; i=9750 (steps inicial 2 divide) => fatia "
        "2,12 GiB => SUCCESS. Achatar i não basta: TEM que ser divisível. "
        "vram_livre_atencao_mb=7502 é MEDIÇÃO (util 13868 − 6366 usable "
        "do lowvram, 3 loads), não a util inteira."),
    "coresidencia": (
        "MEDIDO 2026-09-29 (pipeline microsolder, boot canônico, "
        "Firefox fechado): no Wan TI2V sob --lowvram, encoder WanTEModel "
        "6419 MB + VAE WanVAE 1344 MB ficam residentes durante TODA a "
        "amostragem — o unet carrega por último e o loader viu '6.399 MB "
        "usable, 6.381 loaded, 3.155 MB offloaded' (comfyui-toggle.log). "
        "unet_efetivo = total − baseline_desktop(913) − reserve(2500) − "
        "coresidentes(7763) ≈ 5192 MB é PISO conservador (usable real "
        "6399 — reserve/baseline não são alocações simultâneas). "
        "--disable-smart-memory é INEFICAZ sob --lowvram (medido: "
        "'0 models unloaded', idêntico). Alavanca pendente de validação "
        "(n=0): nó VRAMCleanup entre TextEncode e KSampler."),
}

INVENTARIO_H3 = {  # o caso MEDIDO — padrão do CLI
    "vram_total_mb": VRAM_TOTAL_MB_PADRAO,
    "reserve_vram_mb": RESERVE_VRAM_MINIMO_MB,
    "pesos": {
        "unet_minimax_h3_ref2va_pruned_w4a8": 11226,
        "text_encoder_qwen3vl_4b_fp8": 5000,
        "video_vae_h3_int8_convrot": 3025,
        "audio_vae_h3_fp32": 578,
        "clip_proj_mmh3_4b_celeb_mlp": 291,
    },
    "width": 960, "height": 544, "frames": 170,
    # back-solved do OOM 2: tokens²×32×2 ≈ 3,57 GiB medidos (heads PRESSUPOSTO)
    "prompt_tokens": 7742,
}


# ─────────────────────────────────── validação ──────────────────────────────

def _num(valor, minimo=None):
    """Coage número honesto ou devolve None (fail-closed; bool não é número)."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    v = float(valor)
    if not math.isfinite(v):
        return None
    if minimo is not None and v < minimo:
        return None
    return v


def _envelope_fail(motivo, faltando=None, invalidos=None, avisos=None):
    return {
        "skill": "comfyui-jev",
        "veredito": "nao_cabe",
        "motivo": motivo,
        "attn_backend": None,
        "medidas": {},
        "pressao_0_100": None,
        "avisos": list(avisos or []),
        "pesos": {},
        "geometria": {},
        "estimativas": dict(_ESTIMATIVAS),
        "faltando": list(faltando or []),
        "invalidos": list(invalidos or []),
        "fonte_medicoes": "2026-09-26: 2 OOMs reais no H3 (Vega Pro VII 16GB, "
                          "ComfyUI 0.37.0) — ver conceito.md",
    }


# ─────────────────────────── fórmulas puras (as três causas) ────────────────

def atencao_encoder_mb(tokens, heads):
    """Pico da atenção do text encoder: matriz b·heads·i·j em fp16.

    FÓRMULA EXATA — é a conta que matou o OOM 2 (einsum 'b i d, b j d -> b i j'
    em attention.py:268): tokens² × heads × 2 bytes. Quadrática: 2× tokens
    = 4× bytes. O --use-split-cross-attention reduz o pico (processa por
    chunks de query) mas NÃO zera.
    """
    t, h = _num(tokens, minimo=0), _num(heads, minimo=1)
    if t is None or h is None:
        raise ValueError("atencao_encoder_mb exige tokens>=0 e heads>=1 numéricos")
    return t * t * h * 2.0 / MB


def tokens_attn_i(tokens_video, tokens_ref, tokens_text):
    """Lei empírica do H3 (calibrada nos 2 OOMs medidos de 2026-09-26):
    i = tokens_video + 2×tokens_ref + tokens_text — a referência pesa o
    dobro (entra duas vezes na atenção dense do unet)."""
    v, r, t = (_num(tokens_video, minimo=0), _num(tokens_ref, minimo=0),
               _num(tokens_text, minimo=0))
    if v is None or r is None or t is None:
        raise ValueError("tokens_attn_i exige video/ref/text >= 0 numéricos")
    return v + 2.0 * r + t


def atencao_unet_dense_mb(i_tokens, heads, bytes_por_elemento):
    """Pico da atenção dense do unet quando o backend MATERIALIZA a matriz.

    FÓRMULA EXATA — a conta dos 2 OOMs de 2026-09-26 (ATen backend MATH no
    gfx906 sem mem-efficient: materializa b·h·i·i inteira):
    i² × heads × bytes_por_elemento. Quadrática: 2× tokens = 4× bytes.
    split/sub_quad processam por chunks e NÃO materializam — por isso o
    backend declarado no grafo é que decide se esta conta existe.
    """
    i, h, b = (_num(i_tokens, minimo=0), _num(heads, minimo=1),
               _num(bytes_por_elemento, minimo=1))
    if i is None or h is None or b is None:
        raise ValueError("atencao_unet_dense_mb exige i>=0, heads>=1 e "
                         "bytes>=1 numéricos")
    return i * i * h * b / MB


def ativacao_amostragem_mb(width, height, frames):
    """Ativação de amostragem: cresce com width×height×frames.

    ESTIMATIVA (BYTES_POR_PX_FRAME=16.7, calibrada no OOM 1) — ver constante.
    Linear na geometria: metade dos frames = metade da ativação.
    """
    w, h, f = (_num(width, minimo=1), _num(height, minimo=1),
               _num(frames, minimo=1))
    if w is None or h is None or f is None:
        raise ValueError("ativacao_amostragem_mb exige w/h/frames >= 1")
    return w * h * f * BYTES_POR_PX_FRAME / MB


def tokens_wan22_ti2v(width, height, frames):
    """i (tokens de vídeo do Wan 2.2 TI2V) — FÓRMULA VERIFICADA NO CÓDIGO.

    T_lat = ((frames-1)//4)+1 com latent espacial H//16 × W//16 de 48
    canais (comfy_extras/nodes_wan.py:1435, Wan22ImageToVideoLatent.execute:
    `latent = torch.zeros([1, 48, ((length - 1) // 4) + 1, height // 16,
    width // 16], ...)`); o patchify (1,2,2) (comfy/model_detection.py:744,
    aplicado em comfy/ldm/wan/model.py:505 com kernel_size=stride=
    patch_size) divide cada eixo espacial por 2:
        i = T_lat × (H//32) × (W//32)
    Conferência nos DOIS pontos medidos (2026-09-27): (960,544,97) ->
    17×30×25 = 12750; (832,480,97) -> 15×26×25 = 9750.
    """
    w, h, f = (_num(width, minimo=32), _num(height, minimo=32),
               _num(frames, minimo=1))
    if w is None or h is None or f is None:
        raise ValueError("tokens_wan22_ti2v exige width/height >= 32 e "
                         "frames >= 1 numéricos")
    t_lat = (int(f) - 1) // 4 + 1
    return t_lat * (int(h) // 32) * (int(w) // 32)


def fatia_attention_split(i_tokens, heads, bytes_por_elemento,
                          vram_livre_mb):
    """OOM 4 — o alloc EFETIVO da atenção fatiada, com a ladder do runtime.

    Simulação linha-a-linha do attention_split (comfy/ldm/modules/
    attention.py, VERIFICADO no código):
      - mem_required = matriz_cheia × 3 (modifier=3, :419-420);
      - steps inicial = 1 se a matriz inteira cabe na livre; senão
        2^ceil(log2(mem_required/livre)) (:421-425); steps inicial > 64 =>
        RuntimeError IMEDIATO 'Not enough memory' (:429-432);
      - a linha que decide a fatia (:446):
          slice_size = q.shape[1] // steps if (q.shape[1] % steps) == 0
                       else q.shape[1]
        — SEM divisor, a "fatia" é a matriz CHEIA (o einsum da :453 aloca
        i²·heads·bytes); i ÍMPAR é degenerado POR CONSTRUÇÃO (nenhuma
        potência de 2 >= 2 divide);
      - OOM => steps *= 2 até 64 (:479-481) — a ladder SÓ SOBE e SÓ tem
        potências de 2: se o steps inicial não divide, ela nunca desce ao
        divisor menor que existir (foi isto que cegou o i=12750, divisível
        por 2: a ladder começou no 4 e só subiu).

    Devolve dict com: k (fatias efetivas; 1 = matriz cheia), consumo_mb
    (o alloc efetivo matriz/k), matriz_cheia_mb, steps_inicial, degenerado
    (True = nenhuma potência da ladder divide i) e motivo auditável.
    """
    i, h, b = (_num(i_tokens, minimo=1), _num(heads, minimo=1),
               _num(bytes_por_elemento, minimo=1))
    livre = _num(vram_livre_mb, minimo=1)
    if i is None or h is None or b is None or livre is None:
        raise ValueError("fatia_attention_split exige i>=1, heads>=1, "
                         "bytes>=1 e vram_livre_mb>=1 numéricos")
    matriz = i * i * h * b / MB
    base = {"matriz_cheia_mb": matriz, "steps_inicial": 1}
    if matriz * ATTN_SPLIT_MODIFIER <= livre:
        return {**base, "k": 1, "consumo_mb": matriz, "degenerado": False,
                "motivo": "matriz inteira cabe sem fatiar (steps=1)"}
    steps = 2 ** math.ceil(math.log(matriz * ATTN_SPLIT_MODIFIER / livre, 2))
    base["steps_inicial"] = steps
    if steps > ATTN_SPLIT_STEPS_MAX:
        return {**base, "k": 1, "consumo_mb": matriz, "degenerado": True,
                "motivo": f"steps iniciais {steps} > {ATTN_SPLIT_STEPS_MAX}: "
                          "RuntimeError imediato 'Not enough memory' "
                          "(attention.py:429-432)"}
    k = None
    s = steps
    while s <= ATTN_SPLIT_STEPS_MAX:
        if i % s == 0:
            k = s
            break
        s *= 2
    if k is None:
        par = "ímpar (degenerado por construção: nenhuma potência de 2 " \
              "divide)" if i % 2 else "divisível só por potências abaixo " \
              "do steps inicial — e a ladder nunca desce"
        return {**base, "k": 1, "consumo_mb": matriz, "degenerado": True,
                "motivo": f"ladder {steps}→{ATTN_SPLIT_STEPS_MAX} sem "
                          f"divisor de i={i:g} ({par}); slice degenera p/ "
                          "matriz cheia (attention.py:446)"}
    return {**base, "k": k, "consumo_mb": matriz / k, "degenerado": False,
            "motivo": f"fatiada em k={k} (i%{k}==0, steps inicial {steps})"}


# ─────────────────────────────── orcamento (R28) ────────────────────────────

def orcamento(inventario):
    """Veredito categórico R28: cabe | cabe_com_offload | nao_cabe.

    Regras (derivadas DAS MEDIDAS, ver cabeçalho):
      - reserve NUNCA desce de 2500 MB (o mesmo GPU dirige o display KDE);
      - util_mb = vram_total_mb − reserve_efetivo (orçamento para PESOS);
      - deficit_mb = max(0, pesos_mb − util_mb): o que TEM que ir p/ offload;
      - cabe_com_offload só é honesto se o deficit couber na RAM (31,2 GB);
      - ativação/atenção maiores que a util INTEIRA = impossibilidade física;
      - OOM 3: backend materializante (pytorch/sdpa) no grafo => a matriz
        i²×heads×bytes entra no gate; tokens ausentes => nao_cabe (com i²
        não se prova que cabe por ausência de evidência);
      - co-residência (MEDIDO 2026-09-29): "coresidentes" = pesos que
        ficam RESIDENTES durante toda a amostragem (encoder+VAE no Wan
        TI2V sob --lowvram) — o pacote final (unet, último da fila de
        load) só vê util − baseline_desktop_mb − co-residentes, e o gate
        de RAM usa o MAIOR dos deficits (o real do pacote final); sem os
        campos, o contrato antigo não muda;
      - fail-closed: entrada faltando/inválida -> nao_cabe, NUNCA exceção.
    """
    if not isinstance(inventario, dict):
        return _envelope_fail("entrada_incompleta", faltando=list(_CAMPOS_OBRIGATORIOS))

    faltando = [c for c in _CAMPOS_OBRIGATORIOS if inventario.get(c) is None]
    if faltando:
        return _envelope_fail("entrada_incompleta", faltando=faltando)

    invalidos = []
    vram = _num(inventario["vram_total_mb"], minimo=1)
    reserve_in = _num(inventario["reserve_vram_mb"], minimo=0)
    width = _num(inventario["width"], minimo=1)
    height = _num(inventario["height"], minimo=1)
    frames = _num(inventario["frames"], minimo=1)
    for campo, val in (("vram_total_mb", vram), ("reserve_vram_mb", reserve_in),
                       ("width", width), ("height", height), ("frames", frames)):
        if val is None:
            invalidos.append(campo)

    pesos = {}
    pesos_raw = inventario["pesos"]
    if isinstance(pesos_raw, dict) and pesos_raw:
        for nome, mb in pesos_raw.items():
            val = _num(mb, minimo=0)
            if val is None:
                invalidos.append(f"pesos.{nome}")
            else:
                pesos[str(nome)] = val
    else:
        invalidos.append("pesos")

    ram = _num(inventario.get("ram_disponivel_mb"), minimo=1) \
        if inventario.get("ram_disponivel_mb") is not None else RAM_DISPONIVEL_MB_PADRAO
    if inventario.get("ram_disponivel_mb") is not None and ram is None:
        invalidos.append("ram_disponivel_mb")

    prompt_tokens = _num(inventario.get("prompt_tokens"), minimo=0) \
        if inventario.get("prompt_tokens") is not None else None
    if inventario.get("prompt_tokens") is not None and prompt_tokens is None:
        invalidos.append("prompt_tokens")

    attn_heads = _num(inventario.get("attn_heads"), minimo=1) \
        if inventario.get("attn_heads") is not None else None
    if inventario.get("attn_heads") is not None and attn_heads is None:
        invalidos.append("attn_heads")

    # OOM 3: backend dense declarado no grafo + tokens da atenção do unet
    attn_backend = inventario.get("attn_backend")
    if attn_backend is not None and (not isinstance(attn_backend, str) or not (
            attn_backend in ATTN_BACKENDS_MATERIALIZANTES
            or attn_backend in ATTN_BACKENDS_CHUNKED)):
        invalidos.append("attn_backend")
    tokens_attn = {}
    for campo in ("attn_tokens_video", "attn_tokens_ref", "attn_tokens_text"):
        if inventario.get(campo) is not None:
            val = _num(inventario[campo], minimo=0)
            if val is None:
                invalidos.append(campo)
            else:
                tokens_attn[campo] = val
    heads_unet = _num(inventario.get("attn_heads_unet"), minimo=1) \
        if inventario.get("attn_heads_unet") is not None else None
    if inventario.get("attn_heads_unet") is not None and heads_unet is None:
        invalidos.append("attn_heads_unet")
    dtype_bytes = _num(inventario.get("attn_dtype_bytes"), minimo=1) \
        if inventario.get("attn_dtype_bytes") is not None else None
    if inventario.get("attn_dtype_bytes") is not None and dtype_bytes is None:
        invalidos.append("attn_dtype_bytes")

    # OOM 4 — família do unet p/ derivar i da geometria, i explícito, e a
    # VRAM livre NO MOMENTO da atenção (não é a util inteira)
    familia_unet = inventario.get("familia_unet")
    if familia_unet is not None and (not isinstance(familia_unet, str)
                                     or familia_unet not in
                                     FAMILIAS_UNET_CONHECIDAS):
        invalidos.append("familia_unet")
        familia_unet = None
    attn_tokens_unet = _num(inventario.get("attn_tokens_unet"), minimo=1) \
        if inventario.get("attn_tokens_unet") is not None else None
    if inventario.get("attn_tokens_unet") is not None and attn_tokens_unet is None:
        invalidos.append("attn_tokens_unet")
    livre_atencao = _num(inventario.get("vram_livre_atencao_mb"), minimo=1) \
        if inventario.get("vram_livre_atencao_mb") is not None \
        else VRAM_LIVRE_ATENCAO_PADRAO
    if inventario.get("vram_livre_atencao_mb") is not None and livre_atencao is None:
        invalidos.append("vram_livre_atencao_mb")

    # Co-residência (MEDIDO 2026-09-29, pipeline microsolder): pesos que
    # ficam RESIDENTES durante toda a amostragem (encoder+VAE no Wan TI2V
    # sob --lowvram) — o unet, último da fila de load, nunca vê a util
    # inteira ("6.399 MB usable, 6.381 loaded, 3.155 MB offloaded").
    coresidentes_raw = inventario.get("coresidentes")
    coresidentes = []
    if coresidentes_raw is not None:
        if not isinstance(coresidentes_raw, (list, tuple)) or not \
                coresidentes_raw or not all(
                    isinstance(n, str) and n for n in coresidentes_raw):
            invalidos.append("coresidentes")
        else:
            for nome in coresidentes_raw:
                if nome not in pesos:  # fail-closed: peso inexistente
                    invalidos.append("coresidentes")
                    break
            else:
                coresidentes = list(coresidentes_raw)
    baseline_desktop = _num(inventario.get("baseline_desktop_mb"), minimo=0) \
        if inventario.get("baseline_desktop_mb") is not None else 0.0
    if inventario.get("baseline_desktop_mb") is not None and baseline_desktop is None:
        invalidos.append("baseline_desktop_mb")

    if invalidos:
        return _envelope_fail("entrada_invalida", invalidos=sorted(set(invalidos)))

    # reserve é INTOCÁVEL por baixo: o mesmo GPU dirige o monitor KDE.
    avisos = []
    reserve_efetivo = max(reserve_in, float(RESERVE_VRAM_MINIMO_MB))
    if reserve_efetivo != reserve_in:
        avisos.append(
            f"reserve_vram_mb={reserve_in:g} é intocável por baixo: mínimo "
            f"{RESERVE_VRAM_MINIMO_MB} MB (o mesmo GPU dirige o monitor KDE; "
            f"baixar congela o desktop) — reserve efetivo mantido em "
            f"{RESERVE_VRAM_MINIMO_MB}")

    util_mb = vram - reserve_efetivo
    if util_mb <= 0:
        return _envelope_fail("util_nao_positiva", avisos=avisos)

    pesos_mb = sum(pesos.values())
    deficit_mb = max(0.0, pesos_mb - util_mb)

    # ── co-residência: termo do orçamento (MEDIDO 2026-09-29) ────────────
    # O pacote final (unet) carrega por ÚLTIMO na fila de load: com
    # encoder+VAE residentes durante toda a amostragem, ele só vê
    # util − baseline − co-residentes. PISO TEÓRICO conservador — o
    # usable REAL medido do loader é maior (reserve/baseline não são
    # alocações simultâneas): Wan TI2V medido = piso 5192 vs usable 6399
    # => offload real 3155 vs teórico 4344. Fail-closed = piso.
    coresidencia_mb = sum(pesos[n] for n in coresidentes) \
        if coresidentes else 0.0
    pacote_final_mb = pesos_mb - coresidencia_mb
    unet_efetivo_mb = util_mb - baseline_desktop - coresidencia_mb
    deficit_coresidencia_mb = max(0.0, pacote_final_mb - unet_efetivo_mb) \
        if (coresidentes or baseline_desktop > 0) else 0.0
    if coresidentes:
        avisos.append(
            f"co-residência (MEDIDO 2026-09-29, pipeline microsolder, "
            f"boot canônico 5 flags, Firefox fechado, baseline VRAM 913 "
            f"MB): {len(coresidentes)} pesos residentes durante TODA a "
            f"amostragem = {coresidencia_mb:.0f} MB => o unet (último da "
            f"fila de load) só vê {unet_efetivo_mb:.0f} MB de PISO "
            f"teórico; déficit do pacote final "
            f"{deficit_coresidencia_mb:.0f} MB vs déficit de plano "
            f"{deficit_mb:.0f} MB. Recibo medido (Wan TI2V, comfyui-toggle"
            f".log): loader viu 6399 MB usable, carregou 6381 MB, "
            f"offloadou 3155 MB — o usable real fica ACIMA do piso "
            f"(reserve/baseline não são alocações simultâneas), então o "
            f"offload real fica ABAIXO do teórico. A flag "
            f"--disable-smart-memory (cli_args.py:192) é INEFICAZ sob "
            f"--lowvram (medido com boot +flag: '0 models unloaded', "
            f"idêntico — não repetir o teste). Alavanca PENDENTE de "
            f"validação (n=0): nó VRAMCleanup entre TextEncode e KSampler "
            f"(ganho esperado modesto ~5-10% — o streaming é pequena "
            f"fração do passo)")

    ativacao_mb = ativacao_amostragem_mb(width, height, frames)

    atencao_mb = None
    heads_usado = None
    if prompt_tokens is not None:
        heads_usado = attn_heads if attn_heads is not None else float(ATTN_HEADS_PADRAO)
        if attn_heads is None:
            avisos.append(
                f"attn_heads ausente — usando {ATTN_HEADS_PADRAO} (PRESSUPOSTO "
                "do Qwen3-VL-4B, NÃO medido no log do OOM 2); informe o valor "
                "real se souber")
        atencao_mb = atencao_encoder_mb(prompt_tokens, heads_usado)
    else:
        avisos.append("prompt_tokens ausente — atenção do text encoder não "
                       "estimada; veredito não cobre a causa do OOM 2")

    # OOM 3 — atenção dense do unet: só EXISTE se o backend materializa.
    materializante = isinstance(attn_backend, str) \
        and attn_backend in ATTN_BACKENDS_MATERIALIZANTES
    atencao_unet_mb = None
    heads_unet_usado = dtype_usado = None
    oom4 = None
    if materializante:
        if attn_backend == "comfy kitchen attention":
            avisos.append(
                "'comfy kitchen attention' sem kernel compilado no gfx906 "
                "(log: 'no compiled sol_attn kernel for this GPU') — o nó "
                "cai para pytorch (nodes_model_advanced.py:407-409); tratado "
                "como MATERIALIZANTE")
        if len(tokens_attn) == 3:
            i_attn = tokens_attn_i(tokens_attn["attn_tokens_video"],
                                   tokens_attn["attn_tokens_ref"],
                                   tokens_attn["attn_tokens_text"])
            heads_unet_usado = heads_unet if heads_unet is not None \
                else float(ATTN_HEADS_UNET_PADRAO)
            dtype_usado = dtype_bytes if dtype_bytes is not None \
                else float(ATTN_DTYPE_BYTES_PADRAO)
            atencao_unet_mb = atencao_unet_dense_mb(i_attn, heads_unet_usado,
                                                    dtype_usado)
        avisos.append(
            "backend materializante no grafo: o override do nó "
            "(set_model_optimized_attention, model_patcher.py:689-695) vence "
            "o global — attention.py:217-223 roda ANTES de :233 — com o nó "
            "no grafo o --use-split-cross-attention do boot NUNCA roda; "
            "remova o nó ModelAttentionBackend (ou attention_override=sdpa) "
            "ou selecione 'split attention'")
    elif tokens_attn:
        avisos.append("attn_tokens informados sem backend materializante — "
                      "OOM 3 (atenção dense i² do unet) não estimado")

    # OOM 4 — atenção FATIADA (split/sub_quad, o backend do boot canônico):
    # a fatia só existe de fato se a ladder de steps alcançar um divisor de
    # i. Roda quando a família deriva i da geometria (wan22_ti2v) ou o
    # caller traz i direto (attn_tokens_unet) — com backend chunked
    # explícito OU com backend ausente (o global do boot é split).
    familia_wan = familia_unet == "wan22_ti2v"
    backend_chunked = isinstance(attn_backend, str) \
        and attn_backend in ATTN_BACKENDS_CHUNKED
    if not materializante and (backend_chunked or familia_wan) \
            and (familia_wan or attn_tokens_unet is not None):
        if familia_wan:
            i_attn = float(tokens_wan22_ti2v(width, height, frames))
            heads_unet_usado = heads_unet if heads_unet is not None \
                else float(WAN22_TI2V_HEADS)
            dtype_usado = dtype_bytes if dtype_bytes is not None \
                else float(WAN22_TI2V_BYTES)
        else:
            i_attn = attn_tokens_unet
            heads_unet_usado = heads_unet if heads_unet is not None \
                else float(ATTN_HEADS_UNET_PADRAO)
            dtype_usado = dtype_bytes if dtype_bytes is not None \
                else float(ATTN_DTYPE_BYTES_PADRAO)
        oom4 = fatia_attention_split(i_attn, heads_unet_usado, dtype_usado,
                                      livre_atencao)
        atencao_unet_mb = oom4["consumo_mb"]
        if oom4["degenerado"] and oom4["matriz_cheia_mb"] <= livre_atencao:
            avisos.append(
                f"OOM 4 latente mas não fatal: i={i_attn:g} sem divisor na "
                f"ladder — a atenção roda com a matriz CHEIA de "
                f"{oom4['matriz_cheia_mb']:.0f} MB porque cabe na livre "
                f"({livre_atencao:.0f} MB); achatar i não basta, TEM que "
                "ser divisível (attention.py:446)")
        elif oom4["degenerado"]:
            avisos.append(
                f"OOM 4: i={i_attn:g} sem divisor na ladder de steps "
                f"(inicial {oom4['steps_inicial']:g} — só potências de 2, "
                "só para cima, attention.py:421-425/:479-481); a fatia "
                "degenera para a matriz CHEIA "
                f"({oom4['matriz_cheia_mb']:.0f} MB > livre "
                f"{livre_atencao:.0f} MB) no einsum da attention.py:453 — "
                "a linha que decide é a :446: slice_size = q.shape[1] // "
                "steps if (q.shape[1] % steps) == 0 else q.shape[1]")
        elif oom4["k"] > 1:
            avisos.append(
                f"atenção fatiada em k={oom4['k']} (i={i_attn:g} % "
                f"{oom4['k']}==0, steps inicial {oom4['steps_inicial']:g}): "
                f"consumo efetivo {oom4['consumo_mb']:.0f} MB em vez dos "
                f"{oom4['matriz_cheia_mb']:.0f} MB da matriz cheia")

    pico_mb = max(ativacao_mb,
                  atencao_mb if atencao_mb is not None else 0.0,
                  atencao_unet_mb if atencao_unet_mb is not None else 0.0)

    # gates físicos, na ordem: RAM p/ offload (o MAIOR dos deficits — o
    # déficit REAL é o do pacote final com co-residência, não o de plano)
    # > OOM 3 > OOM 4 > encoder > ativação
    deficit_ram_mb = max(deficit_mb, deficit_coresidencia_mb)
    if deficit_ram_mb > ram:
        veredito, motivo = "nao_cabe", "offload_nao_cabe_na_ram"
    elif materializante and atencao_unet_mb is None:
        # fail-closed: com backend que materializa, tokens ausentes = não dá
        # pra provar que a matriz i² cabe — e i² não perdoa
        veredito, motivo = "nao_cabe", "attn_backend_materializante_sem_tokens"
    elif atencao_unet_mb is not None and atencao_unet_mb > util_mb:
        veredito, motivo = "nao_cabe", "atencao_unet_materializada_excede_vram"
    elif oom4 is not None and oom4["degenerado"] \
            and oom4["matriz_cheia_mb"] > livre_atencao:
        # OOM 4: a fatia degenerou para a matriz cheia e ela não cabe na
        # VRAM LIVRE NA ATENÇÃO (o runtime compara contra a livre, não
        # contra a util — attention.py:408). A ladder é cega: não há
        # geometria de fatia que salve; só mudar i (divisível) salva.
        veredito = "nao_cabe"
        motivo = ("attn_split_steps_iniciais_excedem_64"
                  if oom4["steps_inicial"] > ATTN_SPLIT_STEPS_MAX
                  else "attn_split_degenerado_i_indivisivel")
    elif atencao_mb is not None and atencao_mb > util_mb:
        veredito, motivo = "nao_cabe", "atencao_encoder_excede_vram"
    elif ativacao_mb > util_mb:
        veredito, motivo = "nao_cabe", "ativacao_amostragem_excede_vram"
    elif deficit_mb == 0.0 and deficit_coresidencia_mb == 0.0 \
            and pesos_mb + pico_mb <= util_mb:
        veredito, motivo = "cabe", "tudo_cabe_sem_offload"
    else:
        veredito = "cabe_com_offload"
        if deficit_coresidencia_mb > 0 and deficit_mb == 0.0:
            # o PLANO cabe, mas co-residência+baseline empurram o pacote
            # final (unet) p/ offload — o caso Wan TI2V medido 2026-09-29
            motivo = "coresidencia_empurra_unet_p_offload"
        elif deficit_mb > 0:
            motivo = "pesos_ultrapassam_util_ram_ok"
        else:
            motivo = "pico_exige_offload_parcial"

    pressao = min(100, round(100.0 * (pesos_mb + pico_mb) / util_mb))

    return {
        "skill": "comfyui-jev",
        "veredito": veredito,
        "motivo": motivo,
        "attn_backend": attn_backend,
        "medidas": {
            "vram_total_mb": vram,
            "reserve_efetivo_mb": reserve_efetivo,
            "util_mb": util_mb,
            "pesos_mb": pesos_mb,
            "deficit_mb": deficit_mb,
            "baseline_desktop_mb": baseline_desktop,
            "coresidencia_mb": coresidencia_mb,
            "unet_efetivo_mb": unet_efetivo_mb,
            "deficit_coresidencia_mb": deficit_coresidencia_mb,
            "ativacao_amostragem_mb": ativacao_mb,
            "atencao_encoder_mb": atencao_mb,
            "atencao_unet_mb": atencao_unet_mb,
            "attn_split_k": (oom4 or {}).get("k"),
            "attn_split_matriz_cheia_mb": (oom4 or {}).get("matriz_cheia_mb"),
            "vram_livre_atencao_mb": (livre_atencao if oom4 is not None
                                      else None),
            "ram_disponivel_mb": ram,
        },
        "pressao_0_100": pressao,
        "avisos": avisos,
        "pesos": pesos,
        "geometria": {
            "width": width, "height": height, "frames": frames,
            "prompt_tokens": prompt_tokens, "attn_heads": heads_usado,
            "attn_tokens_video": tokens_attn.get("attn_tokens_video"),
            "attn_tokens_ref": tokens_attn.get("attn_tokens_ref"),
            "attn_tokens_text": tokens_attn.get("attn_tokens_text"),
            "attn_heads_unet": heads_unet_usado,
            "attn_dtype_bytes": dtype_usado,
            "familia_unet": familia_unet,
            "attn_tokens_unet": attn_tokens_unet,
        },
        "estimativas": dict(_ESTIMATIVAS),
        "faltando": [],
        "invalidos": [],
        "fonte_medicoes": "2026-09-26: 2 OOMs reais no H3 (Vega Pro VII 16GB, "
                          "ComfyUI 0.37.0); 2026-09-27: OOM 4 real no Wan 2.2 "
                          "TI2V (2 OOMs i=12750 + 1 SUCCESS i=9750); "
                          "2026-09-29: co-residência do pipeline Wan TI2V "
                          "MEDIDA (pipeline microsolder, boot canônico 5 "
                          "flags, Firefox fechado — 6399 usable/6381 "
                          "loaded/3155 offloaded, --disable-smart-memory "
                          "ineficaz) — ver conceito.md",
    }


# ────────────────────────── alavancas por ORDEM DE CUSTO ────────────────────

def alavancas(orc):
    """5 alavancas por CUSTO DE QUALIDADE por byte poupado (ordem defensável,
    não alfabética): split-cross-attention (custo 0) < frames < resolução <
    prompt < GGUF Q2_K (último recurso). Cada uma traz o byte poupado
    ESTIMADO p/ o agente escolher em vez de adivinhar."""
    med = orc.get("medidas") or {}
    geo = orc.get("geometria") or {}
    pesos = orc.get("pesos") or {}
    ativ = med.get("ativacao_amostragem_mb")
    aten = med.get("atencao_encoder_mb")
    frames, width, height = geo.get("frames"), geo.get("width"), geo.get("height")
    tokens = geo.get("prompt_tokens")

    # 1 — split-cross-attention: custo 0, já ativo no stack
    lv1 = {
        "ordem": 1, "alavanca": "use_split_cross_attention",
        "custo_qualidade": "zero (já ativo: --use-split-cross-attention)",
        "aplicavel": True,
        "bytes_poupados_mb": aten,  # teto: pico integral da matriz que o split
                                    # troca por chunks de query (definidos em
                                    # runtime pela memória disponível)
        "alvo": None,
        "detalhe": "attention.py:906 -> attention_split reduz o pico O(N²) do "
                   "encoder mas NÃO zera; custo 0 de qualidade — sempre primeiro.",
    }

    # 2 — frames: o que mais pesa na ativação; vídeo curto = menor dano
    aplicavel2 = frames is not None and frames >= 2
    alvo_frames = max(1, round(frames * 0.75)) if frames else None
    lv2 = {
        "ordem": 2, "alavanca": "baixar_frames",
        "custo_qualidade": "baixo (vídeo mais curto)",
        "aplicavel": aplicavel2,
        "bytes_poupados_mb": (ativ * (1.0 - alvo_frames / frames)
                              if (aplicavel2 and ativ is not None and frames) else None),
        "alvo": {"frames": alvo_frames} if alvo_frames else None,
        "bytes_por_frame_mb": (ativ / frames) if (ativ is not None and frames) else None,
        "detalhe": "ativação de amostragem cresce LINEARMENTE em "
                   "width×height×frames (causa do OOM 1); sugerido −25%.",
    }

    # 3 — resolução: passo múltiplo de 16 (patch alignment do DiT)
    aplicavel3 = bool(width and height and width > PASSO_PATCH and height > PASSO_PATCH)
    aw = max(PASSO_PATCH, int(width * 0.9 // PASSO_PATCH) * PASSO_PATCH) if width else None
    ah = max(PASSO_PATCH, int(height * 0.9 // PASSO_PATCH) * PASSO_PATCH) if height else None
    lv3 = {
        "ordem": 3, "alavanca": "baixar_resolucao",
        "custo_qualidade": "baixo-médio (resolução menor)",
        "aplicavel": aplicavel3,
        "bytes_poupados_mb": (ativ * (1.0 - (aw * ah) / (width * height))
                              if (aplicavel3 and ativ is not None) else None),
        "alvo": {"width": aw, "height": ah} if aplicavel3 else None,
        "detalhe": "DiT exige patch alignment (comfy/ldm/common_dit."
                   "pad_to_patch_size): só descer em passos múltiplos de "
                   f"{PASSO_PATCH}; sugerido −10% arredondado p/ baixo.",
    }

    # 4 — prompt: SÓ se o gargalo for o encoder, não a amostragem
    aplicavel4 = aten is not None and ativ is not None and aten >= ativ
    lv4 = {
        "ordem": 4, "alavanca": "encurtar_prompt",
        "custo_qualidade": "médio (prompt menos descritivo)",
        "aplicavel": aplicavel4,
        "bytes_poupados_mb": aten * 0.75 if aplicavel4 else None,
        "alvo": {"prompt_tokens": tokens // 2} if (aplicavel4 and tokens) else None,
        "detalhe": "atenção do encoder é O(N²): metade dos tokens = ¼ do pico. "
                   "SÓ serve quando atencao_encoder_mb >= ativacao_amostragem_mb "
                   "(gargalo no encoder, causa do OOM 2 — não da amostragem).",
    }

    # 5 — GGUF Q2_K: último recurso, exige outro workflow
    unet_mb = None
    for nome, mb in pesos.items():
        if "unet" in nome.lower():
            unet_mb = mb if unet_mb is None else max(unet_mb, mb)
    aplicavel5 = unet_mb is not None and unet_mb > UNET_GGUF_Q2_K_MB
    lv5 = {
        "ordem": 5, "alavanca": "trocar_unet_gguf_q2_k",
        "custo_qualidade": "alto (quantização Q2_K + outro workflow)",
        "aplicavel": aplicavel5,
        "bytes_poupados_mb": unet_mb - UNET_GGUF_Q2_K_MB if aplicavel5 else None,
        "alvo": {"unet_mb": UNET_GGUF_Q2_K_MB} if aplicavel5 else None,
        "detalhe": (f"último recurso: troca o unet w4a8 ({unet_mb:g} MB) pelo "
                    f"GGUF Q2_K ({UNET_GGUF_Q2_K_MB} MB medido em disco) — "
                    "custa mais em qualidade e exige outro workflow.")
        if aplicavel5 else
        "último recurso: sem unet > GGUF Q2_K no inventário, não aplica.",
    }

    return [lv1, lv2, lv3, lv4, lv5]


# ────────────────────────────── camada JEV (sombra) ──────────────────────────

def estado_jev(orc):
    """Resumo NUMÉRICO compacto p/ a malha — nunca o workflow/prompt inteiro.
    Estado compacto = decisão barata e auditável. Sem o veredito: a malha
    pontua risco, não ecoa a aritmética."""
    med = orc.get("medidas") or {}
    geo = orc.get("geometria") or {}
    estado = {}
    for k in ("util_mb", "pesos_mb", "deficit_mb",
              "ativacao_amostragem_mb", "ram_disponivel_mb"):
        if med.get(k) is not None:
            estado[k] = med[k]
    if med.get("atencao_encoder_mb") is not None:
        estado["atencao_encoder_mb"] = med["atencao_encoder_mb"]
    if med.get("atencao_unet_mb") is not None:
        estado["atencao_unet_mb"] = med["atencao_unet_mb"]
    for k in ("frames", "prompt_tokens"):
        if geo.get(k) is not None:
            estado["tokens" if k == "prompt_tokens" else k] = geo[k]
    if geo.get("width") and geo.get("height"):
        estado["px"] = geo["width"] * geo["height"]
    if orc.get("pressao_0_100") is not None:
        estado["pressao_0_100"] = orc["pressao_0_100"]
    return estado


def _carregar_jev_client():
    """Importa o cliente CANÔNICO jev-mesh/tooling/jev_client.py (R2 — nunca
    uma cópia). Levanta se ausente; quem chama decide fail-closed."""
    import importlib.util
    if not os.path.isfile(_JEV_CLIENT_PATH):
        raise FileNotFoundError(f"cliente canônico ausente: {_JEV_CLIENT_PATH}")
    spec = importlib.util.spec_from_file_location("jev_client_canonico",
                                                  _JEV_CLIENT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _log_sombra(template, texto, out):
    """Espelha mesh.py: sombra só registra (é assim que as >=50 amostras p/
    promoção R103 se acumulam). Falha de log nunca quebra a skill."""
    try:
        with open(SHADOW_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({
                "ts": datetime.datetime.now().isoformat(),
                "template": template, "texto": texto[:200],
                "results": out["results"], "latency_ms": out["latency_ms"],
                "backend": out["backend"]}, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _jev_envelope(backend, laminas, nota, erro=None):
    env = {"backend": backend, "aplicado": False, "laminas": laminas,
           "nota": nota}
    if erro:
        env["erro"] = erro
    return env


def consulta_jev(orc, url=JEV_URL_PADRAO, timeout=JEV_TIMEOUT_S,
                 registrar_sombra=True):
    """Consulta as 4 lâminas comfyui.* na malha — TODAS em sombra (R103).

    FAIL-CLOSED ABSOLUTO: malha fora do ar => backend "offline", zero
    invenção, e o render NUNCA é bloqueado por causa da malha. Um gate de
    VRAM que trava render porque a malha caiu é pior que nenhum gate.
    """
    nota = "malha em sombra (R103): resultado NUNCA decide nem bloqueia " \
           "render — o veredito é da aritmética (fail-closed absoluto)"
    try:
        with open(TEMPLATES_PATH, encoding="utf-8") as f:
            templates = json.load(f)
    except Exception as e:
        return _jev_envelope("offline", {}, nota, f"templates.json ilegível: {e}")

    try:
        jc = _carregar_jev_client()
    except Exception as e:
        return _jev_envelope("offline", {}, nota,
                             f"cliente canônico indisponível: {e}")

    estado_str = json.dumps(estado_jev(orc), sort_keys=True,
                            separators=(",", ":"))
    laminas = {}
    backend_visto = None
    for nome in LAMINAS:
        spec = templates.get(nome)
        if not isinstance(spec, dict) or not isinstance(spec.get("questions"), dict):
            laminas[nome] = {"template": nome, "status": "inexistente",
                             "results": None, "decisao": None,
                             "erro": "template ausente em templates.json"}
            continue
        try:
            out = jc.decide(url, estado_str, spec["questions"], timeout=timeout)
            laminas[nome] = {"template": nome, "status": spec.get("status", "?"),
                             "results": out["results"],
                             "latency_ms": out["latency_ms"],
                             "backend": out["backend"], "model": out["model"],
                             "decisao": None,
                             "aviso": "template em sombra — nao decidir (R103)"}
            if backend_visto is None:
                backend_visto = out["backend"]
            if registrar_sombra and spec.get("status") == "sombra":
                _log_sombra(nome, estado_str, out)
        except Exception as e:  # JevOfflineError/JevInvalidResponse/ValueError/…: nunca propaga
            laminas[nome] = {"template": nome, "status": spec.get("status", "?"),
                             "results": None, "decisao": None, "backend": "offline",
                             "erro": f"{type(e).__name__}: {e}"}
    return _jev_envelope(backend_visto if backend_visto else "offline",
                         laminas, nota)


def avaliar(inventario, jev_url=JEV_URL_PADRAO, sem_jev=False,
            registrar_sombra=True, timeout=JEV_TIMEOUT_S):
    """Envelope completo: veredito determinístico + alavancas + malha (consultiva)."""
    orc = orcamento(inventario)
    if sem_jev:
        jev = _jev_envelope("desativado", {},
                            "--sem-jev: aritmética pura, zero rede")
    else:
        jev = consulta_jev(orc, url=jev_url, timeout=timeout,
                           registrar_sombra=registrar_sombra)
    return {"orcamento": orc, "alavancas": alavancas(orc), "jev": jev}


# ───────────────────────────────────── CLI ───────────────────────────────────

def _selftest():
    ok = True

    def check(nome, cond, detalhe=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + nome, detalhe, flush=True)
        ok = ok and cond

    # 1) orçamento real: cabe_com_offload com deficit 6252
    orc = orcamento(dict(INVENTARIO_H3))
    check("real-cabe-com-offload-deficit-6252",
          orc["veredito"] == "cabe_com_offload"
          and round(orc["medidas"]["deficit_mb"], 2) == 6252.0,
          f"veredito={orc['veredito']} deficit={orc['medidas']['deficit_mb']}")
    # 2) reserve 0: MESMO deficit + aviso intocável
    orc0 = orcamento(dict(INVENTARIO_H3, reserve_vram_mb=0))
    check("reserve-zero-intocavel",
          round(orc0["medidas"]["deficit_mb"], 2) == 6252.0
          and any("intocável" in a for a in orc0["avisos"]),
          f"deficit={orc0['medidas']['deficit_mb']}")
    # 3) atenção quadrática: 2x tokens -> 4x bytes
    check("atencao-quadratica-2x-4x",
          abs(atencao_encoder_mb(2000, 32) - 4 * atencao_encoder_mb(1000, 32)) < 1e-9)
    # 4) entrada faltando -> nao_cabe SEM exceção
    try:
        ruins = [orcamento(None), orcamento({}),
                 orcamento({k: v for k, v in INVENTARIO_H3.items()
                            if k != "frames"})]
        check("fail-closed-nao_cabe-sem-excecao",
              all(o["veredito"] == "nao_cabe" for o in ruins),
              f"{[o['motivo'] for o in ruins]}")
    except Exception as e:  # noqa: BLE001 — o contrato é NUNCA levantar
        check("fail-closed-nao_cabe-sem-excecao", False, f"exceção: {e}")
    # 5) malha morta: mesmo veredito, backend offline
    morto = avaliar(dict(INVENTARIO_H3), jev_url="http://127.0.0.1:1/v1/decisions",
                    registrar_sombra=False)
    check("malha-morta-mesmo-veredito",
          morto["orcamento"]["veredito"] == orc["veredito"]
          and morto["jev"]["backend"] == "offline",
          f"backend={morto['jev']['backend']}")
    # 6) OOM 3: os 2 pontos medidos (i=8929/8570, h=56, fp32), tolerância 1e-3
    g1 = atencao_unet_dense_mb(8929, 56, 4) * MB / 1024 ** 3
    g2 = atencao_unet_dense_mb(8570, 56, 4) * MB / 1024 ** 3
    check("oom3-pontos-medidos",
          abs(g1 - 16.6323) < 1e-3 and abs(g2 - 15.3218) < 1e-3,
          f"{g1:.4f} / {g2:.4f} GiB")
    # 7) backend materializante => nao_cabe mesmo com geometria mínima (i²)
    inv3 = dict(INVENTARIO_H3, width=16, height=16, frames=1,
                pesos={"unet_minimax_h3_ref2va_q2k": 6678},
                prompt_tokens=100, attn_backend="pytorch attention",
                attn_tokens_video=5888, attn_tokens_ref=1024,
                attn_tokens_text=993)
    o3 = orcamento(inv3)
    check("oom3-backend-materializante-nao-cabe",
          o3["veredito"] == "nao_cabe"
          and o3["motivo"] == "atencao_unet_materializada_excede_vram",
          f"veredito={o3['veredito']} motivo={o3['motivo']}")
    # 8) backend split => sem OOM 3 (nenhum gate falso)
    o3s = orcamento(dict(inv3, attn_backend="split attention"))
    check("oom3-split-sem-gate-falso",
          o3s["veredito"] != "nao_cabe"
          and o3s["medidas"]["atencao_unet_mb"] is None,
          f"veredito={o3s['veredito']}")
    # 9) OOM 4: i do Wan 2.2 TI2V — os DOIS pontos medidos (fórmula
    #    verificada no código: nodes_wan.py:1435 + patchify 1,2,2)
    check("oom4-i-wan-dois-pontos-medidos",
          tokens_wan22_ti2v(960, 544, 97) == 12750
          and tokens_wan22_ti2v(832, 480, 97) == 9750
          and tokens_wan22_ti2v(1280, 704, 121) == 27280,
          "17×30×25=12750 / 15×26×25=9750 / 40×22×31=27280")
    # 10) OOM 4: 12750 degenerado — matriz cheia 7,803e9 B = 7,2684 GiB
    #     (o log arredonda p/ "Tried to allocate 7.27 GiB")
    f12750 = fatia_attention_split(12750, 24, 2, VRAM_LIVRE_ATENCAO_PADRAO)
    g12750 = f12750["matriz_cheia_mb"] * MB / 1024 ** 3
    check("oom4-12750-degenerado-k1-7-27gib",
          abs(f12750["matriz_cheia_mb"] * MB - 7.803e9) < 1.0
          and abs(g12750 - 7.2671) < 1e-3 and round(g12750, 2) == 7.27
          and f12750["k"] == 1
          and f12750["degenerado"] and f12750["steps_inicial"] == 4,
          f"matriz={g12750:.4f} GiB k={f12750['k']} "
          f"steps0={f12750['steps_inicial']}")
    # 11) OOM 4: 9750 fatia em k=2 — consumo 2,1258 GiB (o SUCCESS medido;
    #     o packet cita "~2,12 GiB")
    f9750 = fatia_attention_split(9750, 24, 2, VRAM_LIVRE_ATENCAO_PADRAO)
    g9750 = f9750["consumo_mb"] * MB / 1024 ** 3
    check("oom4-9750-fatia-k2-2-12gib",
          f9750["k"] == 2 and abs(g9750 - 2.1248) < 1e-3
          and not f9750["degenerado"],
          f"k={f9750['k']} consumo={g9750:.4f} GiB")
    # 12) OOM 4: gate no orçamento — wan 960×544×97 => nao_cabe
    inv4 = dict(INVENTARIO_H3,
                pesos={"unet_wan22_fp16": 9537, "umt5_xxl_fp8": 6420,
                       "vae_wan": 1344},
                width=960, height=544, frames=97, prompt_tokens=512,
                familia_unet="wan22_ti2v")
    o4 = orcamento(inv4)
    check("oom4-gate-960x544-nao-cabe",
          o4["veredito"] == "nao_cabe"
          and o4["motivo"] == "attn_split_degenerado_i_indivisivel"
          and o4["medidas"]["attn_split_k"] == 1,
          f"veredito={o4['veredito']} motivo={o4['motivo']}")
    # 13) OOM 4: 832×480×97 passa com a FATIA (2281,5 MB), sem gate falso
    o5 = orcamento(dict(inv4, width=832, height=480))
    check("oom4-832x480-fatia-passa",
          o5["veredito"] != "nao_cabe"
          and o5["medidas"]["attn_split_k"] == 2
          and abs(o5["medidas"]["atencao_unet_mb"] - 2281.5) < 1.0,
          f"veredito={o5['veredito']} k={o5['medidas']['attn_split_k']}")
    # 14) co-residência (MEDIDO 2026-09-29): o caso Wan TI2V do dia —
    #     piso teórico 5192, déficit real do unet 4344 > déficit plano 3431
    inv_c = dict(INVENTARIO_H3,
                 pesos={"unet_wan22_fp16": 9536, "umt5_xxl_fp8": 6419,
                        "vae_wan": 1344},
                 coresidentes=["umt5_xxl_fp8", "vae_wan"],
                 baseline_desktop_mb=913,
                 width=1280, height=704, frames=121, prompt_tokens=512,
                 familia_unet="wan22_ti2v")
    oc = orcamento(inv_c)
    check("coresidencia-wan-medido-2026-09-29",
          oc["veredito"] == "cabe_com_offload"
          and round(oc["medidas"]["coresidencia_mb"], 1) == 7763.0
          and round(oc["medidas"]["unet_efetivo_mb"], 1) == 5192.0
          and round(oc["medidas"]["deficit_coresidencia_mb"], 1) == 4344.0
          and round(oc["medidas"]["deficit_mb"], 1) == 3431.0
          and any("--disable-smart-memory" in a for a in oc["avisos"]),
          f"veredito={oc['veredito']} deficit_coresid="
          f"{oc['medidas']['deficit_coresidencia_mb']}")
    # 15) co-residência fail-closed: peso fantasma / tipos ruins
    try:
        ruins_c = [orcamento(dict(inv_c, coresidentes=["fantasma"])),
                   orcamento(dict(inv_c, coresidentes=[])),
                   orcamento(dict(inv_c, coresidentes=42)),
                   orcamento(dict(inv_c, baseline_desktop_mb=-1))]
        check("coresidencia-fail-closed",
              all(o["veredito"] == "nao_cabe" for o in ruins_c)
              and all(o["motivo"] == "entrada_invalida" for o in ruins_c),
              f"{[o['motivo'] for o in ruins_c]}")
    except Exception as e:  # noqa: BLE001 — o contrato é NUNCA levantar
        check("coresidencia-fail-closed", False, f"exceção: {e}")
    # 16) sem os campos novos: contrato antigo intacto (deficit_coresid=0)
    oc0 = orcamento(dict(INVENTARIO_H3))
    check("coresidencia-campos-novos-opcionais",
          oc0["medidas"]["deficit_coresidencia_mb"] == 0.0
          and oc0["veredito"] == "cabe_com_offload"
          and not any("co-resid" in a for a in oc0["avisos"]),
          f"veredito={oc0['veredito']}")
    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Orçamento de VRAM ComfyUI + JEV sombra")
    ap.add_argument("--inventario", help="JSON do inventário (default: caso real H3)")
    ap.add_argument("--sem-jev", action="store_true", help="aritmética pura, zero rede")
    ap.add_argument("--jev-url", default=JEV_URL_PADRAO)
    ap.add_argument("--timeout", type=float, default=JEV_TIMEOUT_S)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return _selftest()
    if args.inventario:
        with open(args.inventario, encoding="utf-8") as f:
            inventario = json.load(f)
    else:
        inventario = dict(INVENTARIO_H3)
    out = avaliar(inventario, jev_url=args.jev_url, sem_jev=args.sem_jev,
                  timeout=args.timeout)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
