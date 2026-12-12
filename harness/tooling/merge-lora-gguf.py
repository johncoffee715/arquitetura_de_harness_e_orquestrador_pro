#!/usr/bin/env python3
"""
Funde um LoRA DENTRO de um unet GGUF, tensor a tensor, offline.

MEDIÇÕES REAIS (2026-09-27, LoRA taomate -> minimax_h3_ref2va_pruned-Q2_K):
  - 208/208 chaves casadas; saída 6.678.171.744 B
    (minimax_h3_ref2va_pruned-Q2_K.merged.gguf, sha256 8a35f2be
    b856a40594206ac285f54ad636b830f49a429ac196339009849e4291)
  - 99,4 min a 1,07 MiB/s; RSS do dispatcher 0,06 GB
    (12 workers somaram ~2,4 GB)
  - --validate 3: rel_err_L2 2,16% / 2,66% / 2,61% (mesma ordem do
    2,02% de re-quantização; contra ~29% de erro intrínseco do Q2_K)
  - numericamente correto, mas não recuperou qualidade de vídeo:
    o gargalo é Q2_K de 20B, não o LoRA.

POR QUE ISSO EXISTE (diagnóstico fechado 2026-09-27, não re-litigar):
  - custom_nodes/ComfyUI-GGUF/nodes.py:44-48: no load, peso quantizado NÃO é
    desquantizado — os patches ficam pendurados em out_weight.patches.
  - custom_nodes/ComfyUI-GGUF/ops.py:186 (get_weight, chamado por
    cast_bias_weight:209 no forward_ggml_cast_weights:243): paga
    comfy.lora.calculate_weight POR FORWARD, POR CAMADA, POR ITERAÇÃO.
  - comfy/weight_adapter/lora.py:268: torch.mm materializa o delta out×in em
    fp32 a cada chamada; :283 soma ao peso desquantizado.
  - ComfyUI-GGUF/nodes.py:97 força force_patch_weights=True e mata o
    LowVramPatch do core (model_patcher.py:1028-1031).
  - MEDIDO: LoRA rank19 (181,7 MB, 624 chaves) carrega em 25 s e trava:
    977 s sem completar a 1ª iteração, GPU 0%, 1 thread CPU 101%.
  - Consequência: 4 passos sem LoRA no H3 Q2_K => ruído. LoRA em runtime é
    inviável nesta máquina => fundir offline é o caminho estrutural.

MATEMÁTICA (provada em código, não assumida):
  comfy/weight_adapter/lora.py:160-176  A_name = {x}.lora_B.weight (mat1/up,
    [out,rank]); B_name = {x}.lora_A.weight (mat2/down, [rank,in]).
  comfy/weight_adapter/lora.py:268      lora_diff = mat1 @ mat2
  comfy/weight_adapter/lora.py:273      alpha = v[2] / mat2.shape[0]  (= alpha/rank)
  comfy/weight_adapter/lora.py:283      weight += ((strength * alpha) * lora_diff)
  =>  W' = W + strength * (alpha/rank) * (lora_B @ lora_A)
  Sem renormalização, sem recálculo de scale — byte-a-byte o que o runtime faria.

MAPEAMENTO DE NOMES (provado):
  comfy/lora.py:187-198 (model_lora_keys_unet): key_map["diffusion_model.<p>"]
    -> "<model sd key>"; o estado do modelo H3 carrega prefixo diffusion_model.
    (ComfyUI-GGUF/loader.py:70 gguf_sd_loader com handle_prefix
    "model.diffusion_model." — unet bare fica sem prefixo).
  =>  tensor GGUF "  <p>.weight"  <->  módulo LoRA "diffusion_model.<p>"
  Evidência runtime: o LoRA carrega (25 s, 624 chaves) — se não casasse,
    ComfyUI logaria NOT LOADED (comfy/sd.py:135-137). Ele casa e trava no
    forward — o problema é o custo por iteração, não o casamento.

REQUANTIZAÇÃO Q2_K: o pacote gguf do venv só implementa DEquantize p/
K-quants (site-packages/gguf/quants.py:404 — Q2_K só tem dequantize_blocks).
O encoder aqui é port fiel do quantize_row_q2_K_ref + make_qkx2_quants
(llama.cpp ggml/src/ggml-quants.c:799-953), vetorizado em numpy, validado
contra o dequantize do próprio gguf (roundtrip no teste sintético e no
tensor real do unet).

CONTRATO:
  - stdlib + numpy + gguf (venv). SEM torch. LoRA safetensors é parseado à mão
    porque o backend numpy do safetensors não lê BF16 (TypeError no get_tensor).
  - Originais são SÓ LEITURA. Saída é sempre arquivo NOVO (--out).
  - Fail-closed: qualquer erro => aborta e APAGA o temporário; nunca existe
    GGUF meio fundido com cara de bom. Interrupção abrupta (kill/SIGINT) deixa
    temporário+journal para --resume; qualquer exceção interna remove tudo.
  - Guards: --max-tensor-bytes (working set fp32 estimado por tensor),
    teto de RSS (--max-rss-gb) e piso de memória disponível
    (--min-available-gb), pollados a cada tensor e no mínimo a cada 30 s.

Uso:
  merge-lora-gguf.py --unet U.gguf --lora L.safetensors --out OUT.gguf
      [--strength 1.0] [--qtype Q2_K] [--max-tensor-bytes B] [--report R.json]
      [--dry-run] [--resume] [--max-rss-gb 6.0] [--min-available-gb 3.0]
      [--validate N]   # pós-merge: confere N tensores fundidos vs delta esperado

Exit codes: 0 ok | 1 erro fail-closed | 2 dry-run com casamento < 100% |
            3 merge recusado (casamento < 100% ou guard violado).
"""
from __future__ import annotations

import os as _os
_os.environ.setdefault("OMP_NUM_THREADS", "2")   # antes do numpy: BLAS sem oversubscription nos workers

import argparse
import collections
import json
import os
import struct
import sys
import time
from dataclasses import dataclass, field

import numpy as np

try:
    import gguf
    from gguf import GGMLQuantizationType, GGUFReader, GGUFWriter
except ImportError:  # pragma: no cover
    sys.exit("ERRO: pacote 'gguf' não encontrado — rode com o python do venv do ComfyUI")

GGUF_MAGIC = b"GGUF"
QK_K = 256                 # elems por bloco Q2_K (ggml-quants.c)
Q2K_TYPE_SIZE = 84         # bytes por bloco Q2_K (16 scales + 64 qs + 2 d + 2 dmin)
DATA_ALIGN = 32             # GGUF_DEFAULT_ALIGNMENT (gguf/constants.py:12)

# qtypes que o gguf do venv sabe quantizar (site-packages/gguf/quants.py);
# K-quants (Q2_K..Q6_K) NÃO têm quantize_blocks — Q2_K é implementado aqui.
GGUF_NATIVE_QUANTIZABLE = {
    GGMLQuantizationType.F32, GGMLQuantizationType.F16, GGMLQuantizationType.BF16,
    GGMLQuantizationType.Q4_0, GGMLQuantizationType.Q4_1, GGMLQuantizationType.Q5_0,
    GGMLQuantizationType.Q5_1, GGMLQuantizationType.Q8_0,
}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# --------------------------------------------------------------------------- #
# safetensors mínimo (stdlib) — backend numpy do safetensors não lê BF16
# --------------------------------------------------------------------------- #
class SafeTensorsFile:
    """Parser safetensors read-only; decoda BF16/F16/F32/F64 -> float32."""

    def __init__(self, path: str):
        self.path = path
        self._f = open(path, "rb")
        (hdr_len,) = struct.unpack("<Q", self._f.read(8))
        self.header = json.loads(self._f.read(hdr_len))
        self.header.pop("__metadata__", None)
        self.data_start = 8 + hdr_len

    def keys(self):
        return self.header.keys()

    def get(self, key: str) -> tuple[np.ndarray, str]:
        info = self.header[key]
        dtype, shape = info["dtype"], info.get("shape", [])
        b0, b1 = info["data_offsets"]
        self._f.seek(self.data_start + b0)
        raw = self._f.read(b1 - b0)
        if dtype == "BF16":
            arr = np.frombuffer(raw, np.uint16).astype(np.uint32)
            arr = (arr << np.uint32(16)).view(np.float32).astype(np.float32, copy=True)
        elif dtype == "F16":
            arr = np.frombuffer(raw, np.float16).astype(np.float32)
        elif dtype == "F32":
            arr = np.frombuffer(raw, np.float32).astype(np.float32, copy=True)
        elif dtype == "F64":
            arr = np.frombuffer(raw, np.float64).astype(np.float32)
        else:
            raise ValueError(f"dtype safetensors não suportado: {dtype} (chave {key})")
        return arr.reshape(shape), dtype

    def close(self):
        self._f.close()


# --------------------------------------------------------------------------- #
# Q2_K encoder — port fiel de ggml-quants.c:799-953 (make_qkx2_quants +
# quantize_row_q2_K_ref), vetorizado. Layout do bloco provado contra o
# dequantize do próprio gguf (quants.py:404-432: scales[16]|qs[64]|d|dmin).
# --------------------------------------------------------------------------- #
def _nearest_int(f: np.ndarray) -> np.ndarray:
    """ggml-quants.c:621-626 — bit trick de arredondamento, idêntico ao C."""
    f = np.clip(f, -4194303.0, 4194303.0).astype(np.float32)
    val = f + np.float32(12582912.0)
    i = val.view(np.int32)
    return (i & np.int32(0x007FFFFF)) - np.int32(0x00400000)


def _nearest_int_fast(f: np.ndarray) -> np.ndarray:
    """ggml-quants.c:621-626 SEM clip — só para entradas comprovadamente
    limitadas (|f| <= ~5 no loop nstep de make_qkx2). 2 passes a menos."""
    val = f + np.float32(12582912.0)
    return (val.view(np.int32) & np.int32(0x007FFFFF)) - np.int32(0x00400000)


def _make_qkx2(x: np.ndarray, weights: np.ndarray, nmax: int = 3,
               rmin: float = -0.5, rdelta: float = 0.1, nstep: int = 15,
               use_mad: bool = True) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """ggml-quants.c:799-867 make_qkx2_quants, vetorizado sobre (N,16) com
    somas SEQUENCIAIS float32 — bit-exatas ao loop C via np.add.accumulate
    (uma passada C, sem overhead python). Paridade byte-a-byte provada no
    teste sintético.

    x, weights: (N,16) float32. Retorna (scale (N,), the_min (N,), L (N,16) uint8).
    """
    p = np.empty_like(x)        # buffer de produtos
    a = np.empty_like(x)        # buffer de prefixos (accumulate)
    xmin = x.min(axis=1).astype(np.float32)
    xmax = x.max(axis=1).astype(np.float32)
    xmin = np.minimum(xmin, np.float32(0.0))            # if (min > 0) min = 0
    degenerate = xmax == xmin                           # max == min => L=0, scale=0
    span = np.where(degenerate, np.float32(1.0), xmax - xmin).astype(np.float32)

    np.add.accumulate(weights, axis=1, out=a)
    sum_w = a[:, -1].copy()                             # sum_w sequencial i=0..15
    np.multiply(weights, x, out=p)
    np.add.accumulate(p, axis=1, out=a)
    sum_x = a[:, -1].copy()

    xc = x - xmin[:, None]                              # x - min (cacheado; muda só se min mudar)
    iscale0 = (np.float32(nmax) / span).astype(np.float32)
    L = np.clip(_nearest_int_fast(iscale0[:, None] * xc), 0, nmax).astype(np.uint8)
    scale = np.where(degenerate, np.float32(0.0), np.float32(1.0) / iscale0).astype(np.float32)
    # diff = ((scale*L) + min) - x ; best_error = soma w*|diff| (sequencial)
    np.multiply(L.astype(np.float32), scale[:, None], out=p)
    p += xmin[:, None]
    np.subtract(p, x, out=p)
    if use_mad:
        np.abs(p, out=p)
    np.multiply(p, weights, out=p)
    np.add.accumulate(p, axis=1, out=a)
    best_error = a[:, -1].copy()

    for is_ in range(nstep + 1):
        # iscale C: (rmin + rdelta*is + nmax)/(max-min) — float32 escalar
        isc = ((np.float32(rmin) + np.float32(rdelta) * np.float32(is_) + np.float32(nmax))
               / span).astype(np.float32)
        laf = np.clip(_nearest_int_fast(isc[:, None] * xc), 0, nmax).astype(np.float32)
        Laux = laf.astype(np.uint8)
        np.multiply(weights, laf, out=p)                 # w*l
        np.add.accumulate(p, axis=1, out=a)
        wsum_l = a[:, -1].copy()
        np.multiply(p, laf, out=p)                      # (w*l)*l
        np.add.accumulate(p, axis=1, out=a)
        wsum_l2 = a[:, -1].copy()
        np.multiply(weights, laf, out=p)                # w*l (de novo — C: w*l*x)
        np.multiply(p, x, out=p)                        # (w*l)*x
        np.add.accumulate(p, axis=1, out=a)
        wsum_xl = a[:, -1].copy()
        D = (sum_w * wsum_l2 - wsum_l * wsum_l).astype(np.float32)
        with np.errstate(divide="ignore", invalid="ignore"):
            this_scale = np.where(D > 0, (sum_w * wsum_xl - sum_x * wsum_l) / D, np.float32(0.0)).astype(np.float32)
            this_min = np.where(D > 0, (wsum_l2 * sum_x - wsum_l * wsum_xl) / D, np.float32(0.0)).astype(np.float32)
        fix = this_min > 0
        if fix.any():
            # if (this_min > 0) { this_min = 0; this_scale = sum_xl / sum_l2; }
            safe_l2 = np.where(wsum_l2 > 0, wsum_l2, np.float32(1.0))
            this_scale = np.where(fix, (wsum_xl / safe_l2).astype(np.float32), this_scale)
            this_min = np.where(fix, np.float32(0.0), this_min).astype(np.float32)
        # cur_error = soma w*|((this_scale*l) + this_min) - x| (sequencial)
        np.multiply(laf, this_scale[:, None], out=p)
        p += this_min[:, None]
        np.subtract(p, x, out=p)
        if use_mad:
            np.abs(p, out=p)
        np.multiply(p, weights, out=p)
        np.add.accumulate(p, axis=1, out=a)
        cur_error = a[:, -1].copy()
        better = (~degenerate) & (D > 0) & (cur_error < best_error)
        if better.any():
            L = np.where(better[:, None], Laux, L)
            scale = np.where(better, this_scale, scale).astype(np.float32)
            xmin = np.where(better, this_min, xmin).astype(np.float32)
            best_error = np.where(better, cur_error, best_error).astype(np.float32)
            xc = x - xmin[:, None]                      # min mudou: recalcula o cache
            # C recalcula iscale com (max - min) ATUAL a cada iteração (ggml-quants.c:838)
            span = (xmax - xmin).astype(np.float32)
            span = np.where(degenerate, np.float32(1.0), span).astype(np.float32)

    the_min = (-xmin).astype(np.float32)                # *the_min = -min
    return scale, the_min, L


Q2K_CHUNK_BLOCKS = 16384   # 4.2M elems/batch — temporários ~16 MB, sem thrash


def _q2k_quant_blocks(flat_chunk: np.ndarray) -> np.ndarray:
    """Quantiza um range CONTÍGUO de blocos Q2_K (chunk de elems, múltiplo de
    256). Toda a matemática do Q2_K é block-local (ggml-quants.c:874-953),
    então qualquer partição em blocos inteiros é exata."""
    flat = flat_chunk
    nb = flat.size // QK_K
    nsub = QK_K // 16
    xsub = flat.reshape(nb * nsub, nsub)

    scales_sb = np.empty((nb, nsub), np.float32)
    mins_sb = np.empty((nb, nsub), np.float32)
    L = np.empty((nb, QK_K), np.uint8)
    s_all, m_all, l_all = _make_qkx2(xsub, np.abs(xsub))
    scales_sb = s_all.reshape(nb, nsub)
    mins_sb = m_all.reshape(nb, nsub)
    L = l_all.reshape(nb, QK_K)

    max_scale = scales_sb.max(axis=1)                     # always positive (min deducted)
    max_min = mins_sb.max(axis=1)

    pos = max_scale > 0
    with np.errstate(divide="ignore", invalid="ignore"):
        iscale = (np.float32(15.0) / np.where(pos, max_scale, 1.0)).astype(np.float32)
    l_sc = np.where(pos[:, None],
                    np.clip(_nearest_int(iscale[:, None] * scales_sb), 0, 15), 0)
    d = np.where(pos, max_scale / np.float32(15.0), np.float32(0.0)).astype(np.float16)

    mpos = max_min > 0
    with np.errstate(divide="ignore", invalid="ignore"):
        iscale_m = (np.float32(15.0) / np.where(mpos, max_min, 1.0)).astype(np.float32)
    l_mn = np.where(mpos[:, None],
                    np.clip(_nearest_int(iscale_m[:, None] * mins_sb), 0, 15), 0)
    dmin = np.where(mpos, max_min / np.float32(15.0), np.float32(0.0)).astype(np.float16)

    scales_byte = (l_sc.astype(np.uint8) | (l_mn.astype(np.uint8) << 4))   # scales[j] |= (l << 4)

    # re-derivação final do L (ggml-quants.c:940-950): usa d/dmin JÁ quantizados,
    # por SUB-BLOCO (nb,16) aplicado aos 16 elementos de cada um
    d_f = (d.astype(np.float32)[:, None] * (scales_byte & np.uint8(0xF)).astype(np.float32))      # (nb,16)
    dm_f = (dmin.astype(np.float32)[:, None] * (scales_byte >> 4).astype(np.float32))             # (nb,16)
    active = d_f != 0                                                                             # if (!d) continue
    xsb = xsub.reshape(nb, nsub, nsub)
    with np.errstate(divide="ignore", invalid="ignore"):
        l_new = np.clip(_nearest_int((xsb + dm_f[:, :, None]) /
                                     np.where(active[:, :, None], d_f[:, :, None], np.float32(1.0))), 0, 3)
    L = np.where(active[:, :, None], l_new, L.reshape(nb, nsub, nsub)).reshape(nb, QK_K)

    # pack (ggml-quants.c:952-955): qs[j/4+l] = L|L<<2|L<<4|L<<6 sobre 4 chunks de 32
    g = L.reshape(nb, 2, 4, 32)
    qs = (g[:, :, 0, :] | (g[:, :, 1, :] << 2) | (g[:, :, 2, :] << 4) | (g[:, :, 3, :] << 6))
    qs = qs.reshape(nb, 64)

    out = np.empty((nb, Q2K_TYPE_SIZE), np.uint8)
    out[:, :16] = scales_byte
    out[:, 16:80] = qs
    out[:, 80:82] = d.view(np.uint8).reshape(nb, 2)     # host LE == GGUF LE
    out[:, 82:84] = dmin.view(np.uint8).reshape(nb, 2)
    return out


def quantize_q2_k(w: np.ndarray) -> np.ndarray:
    """ggml-quants.c:874-953 quantize_row_q2_K_ref. w: fp32 C-contiguous
    com última dim múltipla de 256. Retorna uint8 (rows, bytes_per_row)."""
    w = np.ascontiguousarray(w, dtype=np.float32)
    if w.shape[-1] % QK_K != 0:
        raise ValueError(f"última dim {w.shape[-1]} não é múltipla de {QK_K} (Q2_K)")
    flat = w.reshape(-1)
    nb = flat.size // QK_K
    parts = []
    for c0 in range(0, nb, Q2K_CHUNK_BLOCKS):
        c1 = min(c0 + Q2K_CHUNK_BLOCKS, nb)
        parts.append(_q2k_quant_blocks(flat[c0 * QK_K: c1 * QK_K]))
    out = np.concatenate(parts) if len(parts) > 1 else parts[0]
    # layout (rows, bytes_per_row) — mesma convenção do gguf.quants.quantize
    # (quants.py:186 __shape_to_bytes), não (nb_blocos, 84)
    if w.ndim == 2:
        return out.reshape(w.shape[0], w.shape[1] // QK_K * Q2K_TYPE_SIZE)
    return out.reshape(-1)


def requantize(w32: np.ndarray, qtype: GGMLQuantizationType) -> np.ndarray:
    """Re-quantiza fp32 -> bytes no qtype pedido (layout igual ao gguf)."""
    if qtype == GGMLQuantizationType.Q2_K:
        return quantize_q2_k(w32)
    if qtype in GGUF_NATIVE_QUANTIZABLE:
        return gguf.quants.quantize(np.ascontiguousarray(w32), qtype)
    raise NotImplementedError(
        f"requantize para {qtype.name} não disponível (gguf só dequantiza K-quants; "
        f"implementado aqui: Q2_K)")


# --------------------------------------------------------------------------- #
# Plano de leitura do GGUF
# --------------------------------------------------------------------------- #
@dataclass
class TensorPlan:
    name: str
    qtype: GGMLQuantizationType
    file_dims: tuple                # dims como estão no arquivo (reversas da lógica)
    logical: tuple                  # shape torch/numpy (reverso de file_dims)
    n_bytes: int
    data: np.ndarray = field(repr=False, default=None)   # mmap-backed

    @property
    def n_elem(self) -> int:
        n = 1
        for d in self.logical:
            n *= d
        return n


def read_plan(unet_path: str) -> list:
    reader = GGUFReader(unet_path)
    plan = []
    for t in reader.tensors:
        plan.append(TensorPlan(
            name=str(t.name),
            qtype=t.tensor_type,
            file_dims=tuple(int(v) for v in t.shape),
            logical=tuple(int(v) for v in reversed(t.shape)),
            n_bytes=int(t.n_bytes),
            data=t.data,
        ))
    return plan


# --------------------------------------------------------------------------- #
# Casamento LoRA <-> GGUF (com prova em cada entrada)
# --------------------------------------------------------------------------- #
# prioridade = mesma do runtime (comfy/weight_adapter/lora.py:160-176: regular antes de diffusers2)
LORA_DOWN_SUFFIXES = (".lora_down.weight", ".lora_A.weight")   # mat2 [rank, in]
LORA_UP_SUFFIXES = (".lora_up.weight", ".lora_B.weight")       # mat1 [out, rank]
UNET_PREFIX = "diffusion_model."


@dataclass
class Match:
    module: str            # módulo LoRA (ex: diffusion_model.blocks.0.attn.qkv_proj)
    gguf_name: str         # tensor GGUF (ex: blocks.0.attn.qkv_proj.weight)
    down_key: str          # chave exata do safetensors (mat2, [rank, in])
    up_key: str            # chave exata do safetensors (mat1, [out, rank])
    rank: int
    alpha: float | None
    scale: float           # (alpha/rank) * strength — fator do delta
    up_shape: tuple
    down_shape: tuple
    logical: tuple


def build_matches(lora: SafeTensorsFile, plan: list, strength: float):
    """Casamento 100% ou nada. Retorna (matches, unmatched, unconsumed_keys).

    Regra (comfy/lora.py:187-198 + loader.py:70): tensor GGUF '<p>.weight' <->
    módulo LoRA 'diffusion_model.<p>'. Formato diffusers2 (lora_A/lora_B) tem
    prioridade de prova em weight_adapter/lora.py:172-176.
    """
    keys = set(lora.keys())
    modules = set()
    for k in keys:
        for suf in LORA_DOWN_SUFFIXES + LORA_UP_SUFFIXES:
            if k.endswith(suf):
                modules.add(k[: -len(suf)])

    by_name = {t.name: t for t in plan}
    matches, unmatched = [], []
    consumed = set()
    for m in sorted(modules):
        # chaves EXATAS (dict lookup determinístico; startswith solto casaria módulos errados)
        down_key = next((m + s for s in LORA_DOWN_SUFFIXES if (m + s) in keys), None)
        up_key = next((m + s for s in LORA_UP_SUFFIXES if (m + s) in keys), None)
        alpha_key = f"{m}.alpha"
        if down_key is None or up_key is None:
            unmatched.append({"module": m, "motivo": f"par A/B incompleto (down={down_key}, up={up_key})"})
            continue
        consumed.update({down_key, up_key})
        if alpha_key in keys:
            consumed.add(alpha_key)
        if not m.startswith(UNET_PREFIX):
            unmatched.append({"module": m, "motivo": f"módulo sem prefixo '{UNET_PREFIX}'"})
            continue
        gname = m[len(UNET_PREFIX):] + ".weight"
        t = by_name.get(gname)
        if t is None:
            unmatched.append({"module": m, "motivo": f"tensor GGUF '{gname}' não existe"})
            continue
        if len(t.logical) != 2:
            unmatched.append({"module": m, "motivo": f"tensor GGUF '{gname}' não é 2D: {t.logical}"})
            continue
        down, _ = lora.get(down_key)
        up, _ = lora.get(up_key)
        alpha = None
        if alpha_key in keys:
            av, _ = lora.get(alpha_key)
            alpha = float(av.reshape(-1)[0])
        if down.ndim != 2 or up.ndim != 2:
            unmatched.append({"module": m, "motivo": f"up/down não são 2D: {up.shape}/{down.shape}"})
            continue
        rank = down.shape[0]
        if up.shape[1] != rank or up.shape[0] != t.logical[0] or down.shape[1] != t.logical[1]:
            unmatched.append({"module": m, "motivo":
                f"shape: up{tuple(up.shape)} down{tuple(down.shape)} vs gguf{t.logical} "
                f"(esperado up[{t.logical[0]},{rank}] down[{rank},{t.logical[1]}])"})
            continue
        scale = ((alpha if alpha is not None else 1.0) / rank) * strength
        matches.append(Match(m, gname, down_key, up_key, rank, alpha, scale,
                             tuple(up.shape), tuple(down.shape), t.logical))

    unconsumed = sorted(k for k in keys - consumed
                        if not k.endswith((".alpha", ".dora_scale", ".lora_mid.weight",
                                           ".reshape_weight", ".w_norm", ".b_norm")))
    return matches, unmatched, unconsumed


# --------------------------------------------------------------------------- #
# Guards de recurso (fail-closed)
# --------------------------------------------------------------------------- #
class ResourceGuard:
    def __init__(self, max_rss_gb: float, min_avail_gb: float, max_tensor_bytes: int):
        self.max_rss = int(max_rss_gb * (1 << 30))
        self.min_avail = int(min_avail_gb * (1 << 30))
        self.max_tensor_bytes = max_tensor_bytes
        self.rss_peak = 0
        self.avail_min = None
        self._last_poll = 0.0

    @staticmethod
    def _rss() -> int:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
        return 0

    @staticmethod
    def _avail() -> int:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
        return 0

    def check(self, force: bool = False):
        now = time.time()
        if not force and now - self._last_poll < 30.0:
            return
        self._last_poll = now
        rss = self._rss()
        self.rss_peak = max(self.rss_peak, rss)
        avail = self._avail()
        if self.avail_min is None or avail < self.avail_min:
            self.avail_min = avail
        if rss > self.max_rss:
            raise RuntimeError(f"FAIL-CLOSED: RSS {rss/2**30:.2f} GiB > teto {self.max_rss/2**30:.1f} GiB")
        if avail < self.min_avail:
            raise RuntimeError(f"FAIL-CLOSED: MemAvailable {avail/2**30:.2f} GiB < piso {self.min_avail/2**30:.1f} GiB")

    def check_tensor(self, t: TensorPlan):
        ws = t.n_elem * 4 * 3 + t.n_bytes   # W fp32 + delta fp32 + |W| no requant + saída
        if ws > self.max_tensor_bytes:
            raise RuntimeError(
                f"FAIL-CLOSED: working set de {t.name} (~{ws/2**30:.2f} GiB) > "
                f"--max-tensor-bytes ({self.max_tensor_bytes/2**30:.2f} GiB); aumente a flag se a RAM permitir")


# --------------------------------------------------------------------------- #
# Merge
# --------------------------------------------------------------------------- #
def merged_fp32(t: TensorPlan, match: Match, lora: SafeTensorsFile) -> np.ndarray:
    """W' = W + scale * (lora_B @ lora_A) — espelho de lora.py:268,273,283."""
    w32 = gguf.quants.dequantize(t.data, t.qtype).reshape(t.logical)
    if w32.dtype != np.float32:
        w32 = w32.astype(np.float32)
    down, _ = lora.get(match.down_key)
    up, _ = lora.get(match.up_key)
    delta = (up.astype(np.float32) @ down.astype(np.float32)) * np.float32(match.scale)
    if not np.isfinite(delta).all():
        raise RuntimeError(f"FAIL-CLOSED: delta não finito em {match.gguf_name} (alpha={match.alpha})")
    merged = w32 + delta
    if not np.isfinite(merged).all():
        raise RuntimeError(f"FAIL-CLOSED: merged não finito em {match.gguf_name}")
    del w32, delta
    return merged


def tensor_out_bytes(t: TensorPlan, merged: np.ndarray, qtype: GGMLQuantizationType) -> np.ndarray:
    """Re-quantiza e valida o tamanho — bytes finais prontos p/ arquivo."""
    out = requantize(merged, qtype)
    if out.nbytes != t.n_bytes:
        raise RuntimeError(f"FAIL-CLOSED: {t.name}: requant deu {out.nbytes} B, esperado {t.n_bytes} B")
    return out


# --------------------------------------------------------------------------- #
# Pool de processos — merge por CHUNK DE BLOCOS (toda a matemática Q2_K é
# block-local, então o chunk é a unidade de paralelismo exata). O worker lê
# a fatia QUANTIZADA do arquivo original (mmap), dequanta só o chunk, soma o
# delta (matmul só das linhas cobertas) e re-quantiza: ~100 MB de RAM por
# worker, independentemente do tamanho do tensor.
# --------------------------------------------------------------------------- #
_W_READER = None
_W_LORA = None
_W_BY_NAME = None
_W_MAT_LRU = {}          # module -> (up_f32, down_f32), LRU pequeno


def _pool_init(unet_path: str, lora_path: str):
    global _W_READER, _W_LORA, _W_BY_NAME
    _W_READER = GGUFReader(unet_path)
    _W_LORA = SafeTensorsFile(lora_path)
    _W_BY_NAME = {str(t.name): t for t in _W_READER.tensors}


def _pool_merge_chunk(task: tuple) -> tuple:
    """task = (name, block_lo, block_hi, module, down_key, up_key, scale, in_dim, out_dim)
    Retorna (name, block_lo, block_hi, bytes_quantizados)."""
    name, blo, bhi, module, dkey, ukey, scale, in_dim, out_dim = task
    t = _W_BY_NAME[name]
    mat = _W_MAT_LRU.get(module)
    if mat is None:
        down, _ = _W_LORA.get(dkey)
        up, _ = _W_LORA.get(ukey)
        mat = (up.astype(np.float32), down.astype(np.float32))
        if len(_W_MAT_LRU) >= 8:                      # LRU: rank<=101 => ~11 MB/entrada
            _W_MAT_LRU.pop(next(iter(_W_MAT_LRU)))
        _W_MAT_LRU[module] = mat
    up, down = mat

    raw = t.data.reshape(-1)[blo * Q2K_TYPE_SIZE: bhi * Q2K_TYPE_SIZE].reshape(bhi - blo, Q2K_TYPE_SIZE)
    deq = gguf.quants.dequantize(raw, GGMLQuantizationType.Q2_K)     # (nchunk, 256) fp32

    row_lo = blo * QK_K // in_dim
    row_hi = min(out_dim, ((bhi * QK_K) + in_dim - 1) // in_dim)
    delta = (up[row_lo:row_hi] @ down) * np.float32(scale)           # (linhas, in_dim)
    off0 = blo * QK_K - row_lo * in_dim
    n = (bhi - blo) * QK_K
    merged = deq.reshape(-1) + delta.reshape(-1)[off0: off0 + n]
    if not np.isfinite(merged).all():
        raise RuntimeError(f"FAIL-CLOSED: merged não finito em {name}[{blo}:{bhi}]")
    return name, blo, bhi, _q2k_quant_blocks(merged).tobytes()


def merge_chunk_tasks(t: TensorPlan, m: Match) -> list:
    """Lista de tarefas (uma por chunk de blocos) para o tensor casado."""
    nb = t.n_bytes // Q2K_TYPE_SIZE
    in_dim, out_dim = t.logical[1], t.logical[0]
    tasks = []
    for c0 in range(0, nb, Q2K_CHUNK_BLOCKS):
        c1 = min(c0 + Q2K_CHUNK_BLOCKS, nb)
        tasks.append((t.name, c0, c1, m.module, m.down_key, m.up_key, m.scale, in_dim, out_dim))
    return tasks


def write_padding(fout, n: int, align: int = DATA_ALIGN) -> int:
    pad = ((n + align - 1) // align) * align - n
    if pad:
        fout.write(b"\x00" * pad)
    return pad


# --------------------------------------------------------------------------- #
# Pós-merge: validação numérica (deliverable 4)
# --------------------------------------------------------------------------- #
def validate(out_path: str, unet_path: str, lora_path: str, n_tensors: int, strength: float) -> dict:
    plan_out = {t.name: t for t in read_plan(out_path)}
    plan_in = {t.name: t for t in read_plan(unet_path)}
    lora = SafeTensorsFile(lora_path)
    matches, unmatched, unconsumed = build_matches(lora, list(plan_in.values()), strength)
    if unmatched or unconsumed:
        raise RuntimeError(f"validação: casamento deixou de ser 100%?! {unmatched[:2]} {unconsumed[:2]}")
    results = []
    by_mod = {}
    for m in matches:
        by_mod.setdefault(m.module, m)
    for m in list(by_mod.values())[:n_tensors]:
        t_in, t_out = plan_in[m.gguf_name], plan_out[m.gguf_name]
        assert t_in.logical == t_out.logical and t_in.qtype == t_out.qtype, f"{m.gguf_name}: header divergiu"
        w_in = gguf.quants.dequantize(t_in.data, t_in.qtype).reshape(t_in.logical)
        w_out = gguf.quants.dequantize(t_out.data, t_out.qtype).reshape(t_out.logical)
        down, _ = lora.get(m.down_key)
        up, _ = lora.get(m.up_key)
        expected = (up.astype(np.float32) @ down.astype(np.float32)) * np.float32(m.scale)
        got_delta = w_out.astype(np.float32) - w_in.astype(np.float32)
        cos = float(np.dot(got_delta.ravel(), expected.ravel()) /
                    (np.linalg.norm(got_delta) * np.linalg.norm(expected) + 1e-30))
        rel_err = float(np.linalg.norm(w_out - (w_in + expected)) / (np.linalg.norm(w_in + expected) + 1e-30))
        results.append({"tensor": m.gguf_name, "cos_delta": round(cos, 6),
                        "rel_err_L2": round(rel_err, 6),
                        "media_delta_esperado": float(np.abs(expected).mean()),
                        "media_delta_obtido": float(np.abs(got_delta).mean())})
        del w_in, w_out, expected, got_delta
    return {"validados": len(results), "tensores": results}


# --------------------------------------------------------------------------- #
# Journal (resume)
# --------------------------------------------------------------------------- #
def journal_load(journal_path: str):
    if not os.path.exists(journal_path):
        return None
    last = None
    with open(journal_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            last = json.loads(line)
    return last


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="Funde LoRA dentro de unet GGUF (offline, fail-closed)")
    ap.add_argument("--unet", required=True)
    ap.add_argument("--lora", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--strength", type=float, default=1.0)
    ap.add_argument("--qtype", default=None,
                    help="qtype dos tensores fundidos (default: mantém o do unet, tensor a tensor)")
    ap.add_argument("--max-tensor-bytes", type=int, default=4 * (1 << 30),
                    help="teto do working set fp32 por tensor fundido (default 4 GiB)")
    ap.add_argument("--report", default=None, help="caminho p/ JSON de relatório")
    ap.add_argument("--dry-run", action="store_true",
                    help="só imprime o plano de casamento; não escreve GGUF (nem journal)")
    ap.add_argument("--resume", action="store_true",
                    help="retoma de --out.tmp-merge usando o journal, se existirem")
    ap.add_argument("--max-rss-gb", type=float, default=6.0)
    ap.add_argument("--min-available-gb", type=float, default=3.0)
    ap.add_argument("--workers", type=int, default=12,
                    help="processos de merge paralelo (chunk de blocos Q2_K); 1 = single-process")
    ap.add_argument("--inflight", type=int, default=64,
                    help="máx. de chunks em voo no dispatcher (RAM de resultados ~1.4 MB/chunk)")
    ap.add_argument("--validate", type=int, default=None, metavar="N",
                    help="modo pós-merge: valida N tensores do --out contra o delta esperado")
    args = ap.parse_args()

    t0 = time.time()
    if args.validate is not None:
        res = validate(args.out, args.unet, args.lora, args.validate, args.strength)
        log(json.dumps(res, indent=2))
        return 0

    if os.path.exists(args.out) and not args.dry_run:
        sys.exit(f"ERRO: --out já existe ({args.out}); saída é sempre arquivo NOVO")

    plan = read_plan(args.unet)
    lora = SafeTensorsFile(args.lora)
    matches, unmatched, unconsumed = build_matches(lora, plan, args.strength)
    by_gguf = {m.gguf_name: m for m in matches}
    report = {
        "unet": os.path.abspath(args.unet), "lora": os.path.abspath(args.lora),
        "out": os.path.abspath(args.out), "strength": args.strength,
        "pares_casados": len(matches), "pares_totais": len(matches) + len(unmatched),
        "nao_casados": unmatched, "chaves_nao_consumidas": unconsumed,
        "mapeamento_prova": [
            "comfy/lora.py:187-198 (model_lora_keys_unet: key_map[diffusion_model.<p>] = sd key)",
            "comfy/weight_adapter/lora.py:160-176 (load: lora_B=mat1/up, lora_A=mat2/down)",
            "comfy/weight_adapter/lora.py:268,273,283 (delta = (mat1@mat2)*(alpha/rank)*strength)",
            "custom_nodes/ComfyUI-GGUF/loader.py:70 (handle_prefix model.diffusion_model.)",
            "comfy/ldm/minimax/model.py:165,168,207,208 (qkv/out_proj/fc1/fc2 = Linear)",
            "ggml-quants.c:799-953 (quantize_row_q2_K_ref — port vetorizado deste script)",
        ],
    }

    if args.dry_run:
        for m in matches:
            print(f"MATCH {m.gguf_name}: logical={m.logical} rank={m.rank} "
                  f"alpha={m.alpha} scale=(alpha/rank)*strength={m.scale:.6g} "
                  f"up{m.up_shape} down{m.down_shape}")
        for u in unmatched:
            print(f"UNMATCHED {u['module']}: {u['motivo']}")
        for k in unconsumed:
            print(f"UNCONSUMED {k}")
        print(f"pares casados: {len(matches)}/{len(matches) + len(unmatched)}")
        # dry-run NÃO escreve arquivo algum — nem journal, nem relatório
        return 0 if not unmatched and not unconsumed else 2

    if unmatched or unconsumed:
        report["abort"] = "casamento < 100% — merge recusado"
        if args.report:
            with open(args.report, "w") as f:
                json.dump(report, f, indent=2)
        log(f"ERRO: casamento incompleto — {len(unmatched)} sem par, {len(unconsumed)} chaves não consumidas")
        return 3

    guard = ResourceGuard(args.max_rss_gb, args.min_available_gb, args.max_tensor_bytes)
    qtype_override = GGMLQuantizationType[args.qtype] if args.qtype else None

    # espaço em disco: saída ~= unet (mesmos tensors/qtypes)
    need = os.path.getsize(args.unet) + (1 << 20)
    st = os.statvfs(os.path.dirname(os.path.abspath(args.out)) or "/")
    free = st.f_bavail * st.f_frsize
    if free < need:
        sys.exit(f"ERRO: livres {free/2**30:.1f} GiB < necessários ~{need/2**30:.1f} GiB")

    tmp = args.out + ".tmp-merge"
    journal_path = args.out + ".journal.jsonl"
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)

    start_idx = 0
    boundary = None
    resume_blocks = None
    resume_entry = journal_load(journal_path) if args.resume else None
    if resume_entry is not None:
        start_idx = resume_entry["i"]
        if resume_entry.get("b") is not None:
            resume_blocks = resume_entry["b"]      # mesmo tensor: chunks até b já escritos
        else:
            start_idx += 1
        boundary = resume_entry["end"]
        if not os.path.exists(tmp):
            sys.exit("ERRO: --resume mas temporário não existe; rode sem --resume")
        if os.path.getsize(tmp) < boundary:
            sys.exit(f"ERRO: temporário ({os.path.getsize(tmp)} B) menor que boundary do journal ({boundary} B); journal corrompido")
        log(f"RESUME: tensor {start_idx}/{len(plan)}"
            + (f", blocos até {resume_blocks}" if resume_blocks else "") + f" (boundary {boundary} B)")

    tmp_removed = [False]

    def cleanup_tmp():
        if tmp_removed[0]:
            return
        for p in (tmp, journal_path):
            if os.path.exists(p):
                os.remove(p)
        tmp_removed[0] = True

    padded = lambda nb: ((nb + DATA_ALIGN - 1) // DATA_ALIGN) * DATA_ALIGN
    expected_data_bytes = sum(padded(t.n_bytes) for t in plan)

    # fail-closed: trocar qtype mudaria o tamanho do arquivo/offsets — recusa
    if qtype_override:
        for t in plan:
            if t.name in by_gguf and qtype_override != t.qtype:
                sys.exit(f"ERRO: --qtype {qtype_override.name} != {t.qtype.name} de {t.name}; "
                         f"troca de qtype muda o tamanho e não é suportada (fail-closed)")

    # data_start real = alinhamento do fim da seção ti — o writer registra no journal
    journal_f = None
    writer = None
    try:
        if start_idx == 0:
            writer = GGUFWriter(tmp, arch=None)  # arch=None => add_string no-op => kv_count=0 (bare, igual ao original)
            for t in plan:
                qt = t.qtype  # info de cabeçalho: dims/qtype preservados do original
                writer.add_tensor_info(t.name, t.logical, np.float16, t.n_bytes, raw_dtype=qt)
            writer.write_header_to_file()
            writer.write_kv_data_to_file()
            writer.write_ti_data_to_file()
            fout = writer.fout[0]
            write_padding(fout, fout.tell())
            data_start = fout.tell()
        else:
            fout = open(tmp, "r+b")
            fout.truncate(boundary)
            fout.seek(boundary)
            data_start = resume_entry["data_start"]

        done_bytes0 = fout.tell() - data_start if start_idx else 0
        journal_f = open(journal_path, "a")
        merge_stats = {}  # kind -> [n_itens, s, bytes]
        t_loop = time.time()
        n_drained = 0

        # ---- dispatcher: submissão à frente (in-order) + drenagem na cabeça ----
        use_pool = (args.workers > 1 and any(
            t.name in by_gguf and t.qtype == GGMLQuantizationType.Q2_K for t in plan))
        pool = None
        if use_pool:
            import multiprocessing as _mp
            _ctx = _mp.get_context("fork")
            pool = _ctx.Pool(args.workers, initializer=_pool_init,
                             initargs=(os.path.abspath(args.unet), os.path.abspath(args.lora)))
            log(f"pool: {args.workers} workers, chunk de {Q2K_CHUNK_BLOCKS} blocos "
                f"(~{Q2K_CHUNK_BLOCKS*QK_K*4/2**20:.0f} MiB fp32/tarefa)")

        pending = collections.deque()   # ("chunk"|"slow"|"copy", tensor_idx, t, fut, bhi)
        i = start_idx
        rb = resume_blocks
        last_log = 0.0

        def submit_tensor(idx, t):
            nonlocal rb
            m = by_gguf.get(t.name)
            if m is None:
                pending.append(("copy", idx, t, None, None))
            elif pool is not None and t.qtype == GGMLQuantizationType.Q2_K:
                for task in merge_chunk_tasks(t, m):
                    if rb is not None and task[2] <= rb:
                        continue                      # chunk já escrito (resume)
                    pending.append(("chunk", idx, t,
                                   pool.apply_async(_pool_merge_chunk, (task,)), task[2]))
                rb = None
            else:
                pending.append(("slow", idx, t, None, None))

        try:
            while i < len(plan) or pending:
                while i < len(plan) and len(pending) < args.inflight:
                    submit_tensor(i, plan[i])
                    i += 1
                kind, ti, t, fut, bhi = pending.popleft()
                tt0 = time.time()
                if kind == "chunk":
                    _, blo, bhi_got, chunk_bytes = fut.get()
                    assert bhi_got == bhi and len(chunk_bytes) == (bhi - blo) * Q2K_TYPE_SIZE, \
                        f"chunk {t.name}[{blo}:{bhi}] com tamanho errado"
                    fout.write(chunk_bytes)
                    wrote = len(chunk_bytes)
                    label = "merge:Q2_K"
                elif kind == "slow":
                    m = by_gguf[t.name]
                    guard.check_tensor(t)
                    qt = qtype_override or t.qtype
                    merged = merged_fp32(t, m, lora)
                    out = tensor_out_bytes(t, merged, qt)
                    del merged
                    fout.write(out.tobytes())
                    wrote = out.nbytes
                    label = f"merge:{t.qtype.name}"
                else:
                    fout.write(t.data.tobytes())
                    wrote = t.n_bytes
                    label = f"copy:{t.qtype.name}"
                # padding SÓ no fim do tensor (offsets do header são por tensor)
                if not pending or pending[0][1] != ti:
                    write_padding(fout, fout.tell())
                st_kind = merge_stats.setdefault(label, [0, 0.0, 0])
                st_kind[0] += 1
                st_kind[1] += time.time() - tt0
                st_kind[2] += wrote
                n_drained += 1

                journal_f.write(json.dumps({"i": ti, "n": t.name, "kind": label,
                                            "b": bhi if kind == "chunk" else None,
                                            "end": fout.tell(), "data_start": data_start}) + "\n")
                journal_f.flush()
                if n_drained % 8 == 0:
                    os.fsync(journal_f.fileno())

                now = time.time()
                if now - last_log >= 30.0 or not pending and i >= len(plan):
                    last_log = now
                    done_all = fout.tell() - data_start
                    el = now - t_loop
                    rate = (done_all - done_bytes0) / el if el > 0 else 0.0
                    rem = expected_data_bytes - done_all
                    eta = rem / rate if rate > 0 else float("inf")
                    log(f"{ti+1}/{len(plan)} [{label}] {t.name} "
                        f"| {done_all/2**30:.2f}/{expected_data_bytes/2**30:.2f} GiB "
                        f"| {rate/2**20:.1f} MiB/s | ETA {int(eta//60):02d}:{int(eta%60):02d} "
                        f"| rss_pico {guard.rss_peak/2**30:.2f} GiB")
                guard.check()
        finally:
            if pool is not None:
                pool.terminate()
                pool.join()

        fout.flush()
        os.fsync(fout.fileno())
        final_size = fout.tell()
        expected_size = data_start + expected_data_bytes
        if final_size != expected_size:
            raise RuntimeError(f"FAIL-CLOSED: tamanho final {final_size} != esperado {expected_size}")
        if writer is not None:
            writer.close()
        else:
            fout.close()
        journal_f.close()
        journal_f = None
        os.replace(tmp, args.out)     # atômico: só existe GGUF completo
        os.remove(journal_path)
        tmp_removed[0] = True
    except Exception:
        if journal_f is not None:
            journal_f.close()
        cleanup_tmp()
        raise

    # sha256 final streaming (prova de integridade, lê 1 MiB por vez)
    import hashlib
    h = hashlib.sha256()
    with open(args.out, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)

    total_t = time.time() - t0
    report.update({
        "executado": True, "saida": os.path.abspath(args.out),
        "bytes": os.path.getsize(args.out), "sha256": h.hexdigest(),
        "tempo_s": round(total_t, 1),
        "taxa_mib_s": round(expected_data_bytes / 2**20 / total_t, 2),
        "taxa_tensors_s": round(len(plan) / total_t, 3),
        "pico_rss_gb": round(guard.rss_peak / 2**30, 2),
        "min_mem_available_gb": round((guard.avail_min or 0) / 2**30, 2),
        "tempo_por_tipo": {k: {"n": v[0], "s": round(v[1], 2),
                               "mib_s": round(v[2] / 2**20 / v[1], 1) if v[1] else 0}
                           for k, v in merge_stats.items()},
        "merged_bytes": sum(m2[2] for k, m2 in merge_stats.items() if k.startswith("merge")),
    })
    if args.report:
        with open(args.report, "w") as f:
            json.dump(report, f, indent=2)
    log(f"OK: {args.out} ({report['bytes']} B) em {total_t:.0f}s — sha256 {h.hexdigest()[:16]}…")
    return 0


if __name__ == "__main__":
    sys.exit(main())
