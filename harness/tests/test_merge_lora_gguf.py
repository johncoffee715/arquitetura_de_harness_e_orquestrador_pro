#!/usr/bin/env python3
"""
Teste sintético do merge-lora-gguf.py — TDD real, sem GPU, sem torch.

Cria um GGUF minúsculo (3 F32/F16 + 2 Q2_K + 1 BF16) com o próprio
gguf.GGUFWriter, um LoRA safetensors BF16 com chaves CASADAS, roda o merge
via CLI (subprocess) e prova NUMERICAMENTE que W' ≈ W + A@B·(alpha/rank)·strength
dentro da tolerância declarada. Também prova:
  (a) LoRA com 1 chave sem par => ABORTA e não deixa arquivo (fail-closed);
  (b) --dry-run não escreve NADA;
  (c) encoder Q2_K casa com o dequantize do gguf (roundtrip) e com a
      distribuição de erro do tensor REAL do unet H3;
  (d) cópia bruta byte-a-byte dos tensores não-alvo.

Roda com o python do venv do ComfyUI (tem gguf + numpy).
"""
import importlib.util
import json
import os
import struct
import subprocess
import sys
import tempfile

import numpy as np

VENV_PY = "{{WORKSPACE}}/programas de apoio/ConfyUI/venv-rocm57/bin/python"
SCRIPT = "{{DATA_DISK}}/harness/tooling/merge-lora-gguf.py"
UNET_REAL = "{{HOME}}/pesos confyui/diffusion_models/minimax_h3_ref2va_pruned-Q2_K.gguf"
LORA_REAL = "{{HOME}}/pesos confyui/loras/minimax_h3_taomate_3step_lora_avg_rank_19_bf16.safetensors"

spec = importlib.util.spec_from_file_location("mlg", SCRIPT)
mlg = importlib.util.module_from_spec(spec)
sys.modules["mlg"] = mlg  # dataclass precisa do módulo registrado antes do exec
spec.loader.exec_module(mlg)

import gguf  # noqa: E402  (vem do venv)
from gguf import GGMLQuantizationType, GGUFReader, GGUFWriter  # noqa: E402

TOL_Q2K = 0.06      # ||err||/||W'|| — Q2_K ~2.56 bits/elem (declarado)
TOL_F16 = 2e-3
TOL_F32 = 2e-6


def f32_to_bf16_bytes(arr: np.ndarray) -> bytes:
    """Mesma matemática de gguf/quants.py BF16.quantize_blocks (RTNE)."""
    n = arr.astype(np.float32).view(np.uint32)
    n = np.where((n & np.uint32(0x7FFFFFFF)) > np.uint32(0x7F800000),
                 (n & np.uint32(0xFFFF0000)) | np.uint32(64 << 16), n)
    r = (n.astype(np.uint64) + (np.uint64(0x7FFF) + ((n >> np.uint32(16)) & np.uint64(1)))) >> np.uint64(16)
    return r.astype(np.uint16).tobytes()


def bf16_roundtrip(arr: np.ndarray) -> np.ndarray:
    """O que o runtime vê: valores bf16 do arquivo, decodados em fp32."""
    raw = f32_to_bf16_bytes(arr)
    u = np.frombuffer(raw, np.uint16).astype(np.uint32)
    return (u << np.uint32(16)).view(np.float32).reshape(np.asarray(arr).shape)


def write_safetensors_bf16(path: str, tensors: dict) -> None:
    """safetensors mínimo: header JSON + payloads BF16 (igual ao LoRA real)."""
    header, offset, blob = {}, 0, b""
    for k, arr in tensors.items():
        raw = f32_to_bf16_bytes(np.asarray(arr, dtype=np.float32))
        header[k] = {"dtype": "BF16", "shape": list(np.asarray(arr).shape),
                     "data_offsets": [offset, offset + len(raw)]}
        blob += raw
        offset += len(raw)
    hb = json.dumps(header).encode()
    with open(path, "wb") as f:
        f.write(struct.pack("<Q", len(hb)) + hb + blob)


def make_tiny_unet(path: str, rng) -> dict:
    """GGUF bare com shapes plausíveis de H3 em miniatura."""
    tensors = {
        # alvos de LoRA:
        "blocks.0.attn.qkv_proj.weight": (GGMLQuantizationType.Q2_K, rng.standard_normal((32, 512)) * 0.5),
        "blocks.0.attn.out_proj.weight": (GGMLQuantizationType.F16, rng.standard_normal((16, 32)) * 0.3),
        "blocks.0.mlp.fc1.weight": (GGMLQuantizationType.Q2_K, rng.standard_normal((64, 512)) * 0.2),
        "blocks.0.mlp.fc2.weight": (GGMLQuantizationType.F32, rng.standard_normal((16, 64)) * 0.1),
        # não-alvos (cópias brutas):
        "blocks.0.norm1.weight": (GGMLQuantizationType.BF16, rng.standard_normal((16,))),
        "adaln_t_table": (GGMLQuantizationType.F32, rng.standard_normal((8, 17))),
    }
    w = GGUFWriter(path, arch=None)  # bare, como o unet H3 real
    for name, (qt, arr) in tensors.items():
        arr32 = np.ascontiguousarray(arr, dtype=np.float32)
        data = mlg.requantize(arr32, qt)
        w.add_tensor(name, data, raw_dtype=qt)
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    return {k: np.ascontiguousarray(v[1], dtype=np.float32) for k, v in tensors.items()}


def make_lora(path: str, rng, extra_orphan: bool = False) -> dict:
    mods = {
        # module: (rank, out, in, alpha)
        "diffusion_model.blocks.0.attn.qkv_proj": (2, 32, 512, 4.0),
        "diffusion_model.blocks.0.attn.out_proj": (3, 16, 32, 6.0),
        "diffusion_model.blocks.0.mlp.fc1": (2, 64, 512, 2.0),
        "diffusion_model.blocks.0.mlp.fc2": (4, 16, 64, 8.0),
    }
    tensors = {}
    for m, (r, o, i, a) in mods.items():
        tensors[f"{m}.lora_A.weight"] = (rng.standard_normal((r, i)) * 0.05).astype(np.float32)
        tensors[f"{m}.lora_B.weight"] = (rng.standard_normal((o, r)) * 0.05).astype(np.float32)
        tensors[f"{m}.alpha"] = np.array([a], dtype=np.float32)
    if extra_orphan:
        tensors["diffusion_model.blocks.0.nope.proj.lora_A.weight"] = rng.standard_normal((2, 8)).astype(np.float32)
        tensors["diffusion_model.blocks.0.nope.proj.lora_B.weight"] = rng.standard_normal((8, 2)).astype(np.float32)
        tensors["diffusion_model.blocks.0.nope.proj.alpha"] = np.array([1.0], dtype=np.float32)
    write_safetensors_bf16(path, tensors)
    return {k: np.asarray(v, dtype=np.float32) for k, v in tensors.items()}


def dequant_file(path: str) -> dict:
    r = GGUFReader(path)
    return {str(t.name): (gguf.quants.dequantize(t.data, t.tensor_type)
                          .reshape(tuple(int(v) for v in reversed(t.shape))), t.tensor_type)
            for t in r.tensors}


def run_cli(args: list) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, SCRIPT] + args, capture_output=True, text=True)


def main() -> int:
    rng = np.random.default_rng(42)
    tmp = tempfile.mkdtemp(prefix="merge-test-", dir="/tmp/opencode/merge-test")
    unet = os.path.join(tmp, "tiny.gguf")
    lora = os.path.join(tmp, "tiny_lora.safetensors")
    out = os.path.join(tmp, "tiny_merged.gguf")

    orig = make_tiny_unet(unet, rng)
    lora_t = make_lora(lora, rng)
    print(f"GGUF sintético: {unet} ({os.path.getsize(unet)} B)")
    print(f"LoRA sintético BF16: {lora} ({os.path.getsize(lora)} B)")

    # ------------------------------------------------------------------ (b) dry-run
    n_files_before = set(os.listdir(tmp))
    p = run_cli(["--unet", unet, "--lora", lora, "--out", out, "--dry-run"])
    assert p.returncode == 0, f"dry-run falhou: {p.stdout} {p.stderr}"
    assert set(os.listdir(tmp)) == n_files_before, "dry-run escreveu algo!"
    assert not os.path.exists(out), "dry-run criou o arquivo de saída!"
    print("[b] dry-run não escreveu nada: OK")

    # ------------------------------------------------------------------ (a) fail-closed sem par
    orphan = os.path.join(tmp, "orphan_lora.safetensors")
    make_lora(orphan, rng, extra_orphan=True)
    out2 = os.path.join(tmp, "orphan_merged.gguf")
    p = run_cli(["--unet", unet, "--lora", orphan, "--out", out2])
    assert p.returncode == 3, f"esperava exit 3 (casamento<100%), veio {p.returncode}: {p.stderr}"
    assert not os.path.exists(out2), "fail-closed deixou arquivo de saída!"
    assert not os.path.exists(out2 + ".tmp-merge"), "fail-closed deixou temporário!"
    assert not os.path.exists(out2 + ".journal.jsonl"), "fail-closed deixou journal!"
    print("[a] chave sem par => abort (exit 3), nenhum arquivo: OK")

    # ------------------------------------------------------------------ merge de verdade
    p = run_cli(["--unet", unet, "--lora", lora, "--out", out,
                 "--report", os.path.join(tmp, "report.json")])
    assert p.returncode == 0, f"merge falhou: {p.stdout} {p.stderr}"
    assert os.path.exists(out), "merge não produziu saída"
    rep = json.load(open(os.path.join(tmp, "report.json")))
    assert rep["pares_casados"] == 4 and rep["pares_totais"] == 4, rep
    assert not os.path.exists(out + ".tmp-merge") and not os.path.exists(out + ".journal.jsonl")
    print(f"merge ok: {p.stdout.strip().splitlines()[-1]}")

    # ------------------------------------------------------------------ prova numérica
    merged = dequant_file(out)
    original = dequant_file(unet)
    strength = 1.0
    saida = []
    for m, (r, o, i, a) in {
        "diffusion_model.blocks.0.attn.qkv_proj": (2, 32, 512, 4.0),
        "diffusion_model.blocks.0.attn.out_proj": (3, 16, 32, 6.0),
        "diffusion_model.blocks.0.mlp.fc1": (2, 64, 512, 2.0),
        "diffusion_model.blocks.0.mlp.fc2": (4, 16, 64, 8.0),
    }.items():
        gname = m[len("diffusion_model."):] + ".weight"
        # referência em float64 — W original DEQUANTIZADO + delta do LoRA.
        # O delta usa os valores bf16 ARMAZENADOS (o que o runtime ComfyUI
        # efetivamente computa: carrega bf16 -> cast fp32 -> mm)
        W = original[gname][0].astype(np.float64)
        A = bf16_roundtrip(lora_t[f"{m}.lora_A.weight"]).astype(np.float64)  # down [rank, in]
        B = bf16_roundtrip(lora_t[f"{m}.lora_B.weight"]).astype(np.float64)  # up [out, rank]
        a_val = float(bf16_roundtrip(np.array([a], dtype=np.float32))[0])
        delta = (B @ A) * (a_val / r) * strength
        expected = W + delta
        got = merged[gname][0].astype(np.float64)
        rel = np.linalg.norm(got - expected) / np.linalg.norm(expected)
        tol = {GGMLQuantizationType.Q2_K: TOL_Q2K, GGMLQuantizationType.F16: TOL_F16,
               GGMLQuantizationType.F32: TOL_F32}[original[gname][1]]
        # amostra: valor antes/depois num elemento fixo (dentro do shape)
        sh = W.shape
        e0, e1 = min(7, sh[0] - 1), min(123, sh[1] - 1)
        linha = (f"{gname} [{original[gname][1].name}] W_antes={W[e0, e1]:.6f} "
                 f"delta_esperado={delta[e0, e1]:.6f} delta_obtido={got[e0, e1]-W[e0, e1]:.6f} "
                 f"rel_L2={rel:.5f} tol={tol}")
        print(linha)
        saida.append(linha)
        assert rel < tol, f"{gname}: rel_L2 {rel:.5f} >= tol {tol}"
        assert merged[gname][1] == original[gname][1], f"{gname}: qtype mudou!"
        # nomes/dims batem com o original
        assert set(merged.keys()) == set(original.keys()), "nomes de tensor divergiram"
    print("prova numérica W' ≈ W + A@B·(alpha/rank)·strength: OK")

    # ------------------------------------------------------------------ (d) cópia bruta
    for name in ("blocks.0.norm1.weight", "adaln_t_table"):
        r1 = {str(t.name): t for t in GGUFReader(unet).tensors}[name]
        r2 = {str(t.name): t for t in GGUFReader(out).tensors}[name]
        b1 = np.frombuffer(r1.data.tobytes(), np.uint8)
        b2 = np.frombuffer(r2.data.tobytes(), np.uint8)
        assert np.array_equal(b1, b2), f"{name}: bytes divergiram"
        assert r1.shape.tolist() == r2.shape.tolist() and r1.tensor_type == r2.tensor_type
    print("[d] tensores não-alvo copiados byte a byte (nome/dims/qtype preservados): OK")

    # ------------------------------------------------------------------ (c) encoder Q2_K
    # PROVA 1 (forte): byte-idêntico ao port literal do quantize_row_q2_K_ref
    # (ggml-quants.c:874-953) — duas implementações independentes, mesmo output.
    import struct as _struct

    def _ni_c(f):  # nearest_int C exato (float32)
        b = _struct.pack("<f", np.float32(np.float32(f) + np.float32(12582912.0)))
        return (_struct.unpack("<i", b)[0] & 0x7FFFFF) - 0x400000

    def _make_qkx2_c(x):  # literal de ggml-quants.c:799-867
        f32 = np.float32
        w = np.abs(x).astype(np.float32)
        mn, mx = f32(x[0]), f32(x[0])
        sum_w, sum_x = f32(w[0]), f32(w[0] * x[0])
        for i in range(1, 16):
            mn = f32(min(mn, x[i])); mx = f32(max(mx, x[i]))
            sum_w = f32(sum_w + w[i]); sum_x = f32(sum_x + w[i] * x[i])
        if mn > 0: mn = f32(0)
        L = [0] * 16
        if mx == mn:
            return f32(0), f32(-mn), L
        iscale = f32(3 / (mx - mn)); scale = f32(1 / iscale); best = f32(0)
        for i in range(16):
            l = max(0, min(3, _ni_c(f32(iscale * (x[i] - mn))))); L[i] = l
            best = f32(best + f32(w[i] * abs(f32(scale * l + mn - x[i]))))
        Laux = [0] * 16
        for is_ in range(16):
            isc = f32((f32(-0.5) + f32(0.1 * is_) + f32(3)) / (mx - mn))
            sl = sl2 = sxl = f32(0)
            for i in range(16):
                l = max(0, min(3, _ni_c(f32(isc * (x[i] - mn))))); Laux[i] = l
                sl = f32(sl + f32(w[i] * l)); sl2 = f32(sl2 + f32(w[i] * l * l))
                sxl = f32(sxl + f32(w[i] * l * x[i]))
            D = f32(sum_w * sl2 - sl * sl)
            if D > 0:
                tsc = f32((sum_w * sxl - sum_x * sl) / D)
                tmn = f32((sl2 * sum_x - sl * sxl) / D)
                if tmn > 0:
                    tmn = f32(0); tsc = f32(sxl / sl2)
                cur = f32(0)
                for i in range(16):
                    cur = f32(cur + f32(w[i] * abs(f32(tsc * Laux[i] + tmn - x[i]))))
                if cur < best:
                    L[:] = Laux[:]; best = cur; scale = tsc; mn = tmn
        return scale, f32(-mn), L

    def _quant_row_c(x):  # literal de ggml-quants.c:874-953; x: float32[256]
        f32 = np.float32
        L = [0] * 256; scales = [0.0] * 16; mins = [0.0] * 16
        mx_sc = f32(0); mx_mn = f32(0)
        for j in range(16):
            s, m, l = _make_qkx2_c(x[16 * j:16 * j + 16])
            scales[j] = s; mins[j] = m; L[16 * j:16 * j + 16] = l
            if s > mx_sc: mx_sc = s
            if m > mx_mn: mx_mn = m
        out = np.zeros(84, np.uint8)
        d = np.float16(0.0); dmin = np.float16(0.0)
        if mx_sc > 0:
            isc = f32(15 / mx_sc)
            for j in range(16):
                out[j] = max(0, min(15, _ni_c(f32(isc * scales[j]))))
            d = np.float16(f32(mx_sc / 15))
        if mx_mn > 0:
            isc = f32(15 / mx_mn)
            for j in range(16):
                out[j] |= (max(0, min(15, _ni_c(f32(isc * mins[j])))) << 4)
            dmin = np.float16(f32(mx_mn / 15))
        for j in range(16):
            dsub = f32(np.float32(d) * (out[j] & 0xF))
            if dsub == 0:
                continue
            dm = f32(np.float32(dmin) * (out[j] >> 4))
            for ii in range(16):
                L[16 * j + ii] = max(0, min(3, _ni_c(f32((x[16 * j + ii] + dm) / dsub))))
        qs = np.zeros(64, np.uint8)
        for j in (0, 128):
            for l in range(32):
                qs[j // 4 + l] = L[j + l] | (L[j + l + 32] << 2) | (L[j + l + 64] << 4) | (L[j + l + 96] << 6)
        out[16:80] = qs
        out[80:82] = np.frombuffer(_struct.pack("<e", float(d)), np.uint8)
        out[82:84] = np.frombuffer(_struct.pack("<e", float(dmin)), np.uint8)
        return out

    wproof = (np.random.default_rng(7).standard_normal((8, 512)) * 1.5).astype(np.float32)
    qv = mlg.quantize_q2_k(wproof).reshape(-1, 84)
    n_diff = 0
    for bi in range(wproof.size // 256):
        qc = _quant_row_c(wproof.reshape(-1, 256)[bi])
        n_diff += int(np.count_nonzero(qc != qv[bi]))
    print(f"[c1] {wproof.size//256} blocos: bytes divergentes vs port literal do C = {n_diff}")
    assert n_diff == 0, f"encoder divergiu do C em {n_diff} bytes"

    # PROVA 2 (sanidade numérica): roundtrip via dequant do gguf.
    # Q2_K tem ~2.56 bits/elem: erro ~29% em dados GAUSSIANOS FRESCOS é o
    # comportamento intrínseco do formato (o port C dá o mesmo) — não é bug.
    wtest = (rng.standard_normal((16, 512)) * 1.5).astype(np.float32)
    q = mlg.quantize_q2_k(wtest)
    back = gguf.quants.dequantize(q, GGMLQuantizationType.Q2_K).reshape(wtest.shape)
    rel_rt = np.linalg.norm(back - wtest) / np.linalg.norm(wtest)
    print(f"[c2] roundtrip Q2_K dados frescos: rel_L2={rel_rt:.5f} (teto 0.40 — intrínseco do 2-bit)")
    assert rel_rt < 0.40, f"roundtrip pior que o intrínseco do Q2_K: {rel_rt}"

    # idempotência contra o unet REAL: dequant -> meu quantize -> gguf dequant
    # (o caso de uso do merge: dado já próximo da lattice Q2_K deve requantizar
    # quase sem perda — é disso que vive o merge)
    if os.path.exists(UNET_REAL):
        plan = mlg.read_plan(UNET_REAL)
        t = next(x for x in plan if x.name == "blocks.0.attn.out_proj.weight")
        w_orig = gguf.quants.dequantize(t.data, t.qtype).reshape(t.logical)
        rq = mlg.quantize_q2_k(w_orig)
        w_rq = gguf.quants.dequantize(rq, GGMLQuantizationType.Q2_K).reshape(t.logical)
        rel_real = np.linalg.norm(w_rq - w_orig) / np.linalg.norm(w_orig)
        print(f"[c3] tensor REAL blocks.0.attn.out_proj {t.logical}: "
              f"requant-rel_L2={rel_real:.5f} | média|W|={np.abs(w_orig).mean():.5f} "
              f"| média|err|={np.abs(w_rq - w_orig).mean():.5f}")
        assert rel_real < TOL_Q2K, f"requant do tensor real pior que tolerância: {rel_real}"

    print("\nTUDO PASSOU — prova numérica acima é a entrega, não o 'passou'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
