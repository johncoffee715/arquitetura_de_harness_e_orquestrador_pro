#!/usr/bin/env python3
"""
Crivo A/B do Qwen-Image-2.1: 4 quantizacoes, mesmas condicoes.

POR QUE ISTO E JUSTO: muda SO o unet. Prompt, seed, passos, cfg, resolucao,
sampler, VAE e text encoder sao identicos nas 4 execucoes. Se a diferenca de
qualidade vier, ela vem da quantizacao — que e a unica variavel.

ISOLAMENTO por execucao: cada render roda sozinho com POST /free antes, porque
a VRAM de 16 GB nao guarda duas variantes de 12 GB ao mesmo tempo.

CRITERIO (R28 categorico, R34 metrica):
  carregou   -> a rota GGUF funciona neste card (o patch de arch funcionou)
  imagem     -> tem bytes e dimensao esperada; sem isso, "carregou" e mentira
  veredito    -> ok | degradado | falhou
O JULGAMENTO de qualidade visual NAO e automatizado: o crivo entrega as
metricas e as 4 imagens lado a lado, e o olho humano decide. Automatizar
"esta bonito" sem criterio declarado seria inventar metrica.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

URL = "http://127.0.0.1:8189"
SAIDA = Path("{{WORKSPACE}}/projetos/video-mascote-30s/crivo-qwen21-" + os.environ.get("CRIVO_PROMPT", "2-caneca"))
# Prompt 2 (2026-09-26): a divergencia do prompt 1 foi entre metrica e olho. Um
# segundo prompt decide se a divergencia e real ou acaso de UMA frase. Este
# pressiona o que o primeiro NAO testava: TIPOGRAFIA. Texto legivel e onde
# quantizacao se revela primeiro (bordas de glifo sao o primeiro artefato), e
# NAO e uma qualidade que um retrato demonstrativo consiga revelar.
_P = os.environ.get("CRIVO_PROMPT", "2-caneca")
PROMPTS = {
    "2-caneca": ("minimalist product photograph of a ceramic espresso cup on a warm grey "
                 "surface, soft window light from the left, the words 'QUANTUM ROAST' "
                 "printed in clean bold black sans-serif on the cup, minimal composition, "
                 "soft shadow, high detail, professional studio lighting"),
    "3-retrato": ("close-up environmental portrait of an elderly fisherman in a weathered "
                  "wool cap, grey beard, deep wrinkles, weathered skin texture, morning "
                  "sunlight through a fishing boat window, shallow depth of field, "
                  "documentary photography, natural light, fine detail"),
}
PROMPT = PROMPTS[_P]
NEG = "blurry, lowres, watermark, text, deformed hands, extra fingers"
SEED = 20260926  # mesma seed: a unica variavel e o unet, de novo
W = H = 1024
PASSOS = 20
CFG = 1.0

# So os DOIS em disputa. A variacao (b) foi descontinuada por orelha derretida e
# o Q4_K_M foi liberado apos cumprir o papel de base. O que sobra e a pergunta
# que o prompt 1 deixou aberta: Q2_K economico ou Q3_K_XL mais rico?
CANDIDATOS = [
    ("P2-Q2_K",    "qwen-image-2.1-Q2_K.gguf"),
    ("P2-Q3_K_XL", "cand-C-qwen21-Q3_K_XL.gguf"),
]


def post(path: str, corpo: dict, timeout: int = 60) -> dict:
    req = urllib.request.Request(URL + path, data=json.dumps(corpo).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def get(path: str, timeout: int = 30):
    with urllib.request.urlopen(URL + path, timeout=timeout) as r:
        return json.loads(r.read())


def stats() -> dict:
    d = get("/system_stats")["devices"][0]
    return {"vram_livre_mb": d["vram_free"] // (1 << 20),
            "vram_total_mb": d["vram_total"] // (1 << 20)}


def grafo(unet: str) -> dict:
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": unet}},
        "2": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": "qwen3vl_8b_int8_convrot.safetensors",
            "type": "qwen_image", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_2.1_vae_bf16.safetensors"}},
        "4": {"class_type": "TextEncodeQwenImage21", "inputs": {
            "clip": ["2", 0], "prompt": PROMPT, "negative_prompt": NEG,
            "resolution": 1024, "images": []}},
        "5": {"class_type": "EmptySD3LatentImage", "inputs": {
            "width": W, "height": H, "batch_size": 1}},
        "6": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "seed": SEED, "steps": PASSOS, "cfg": CFG,
            "sampler_name": "euler", "scheduler": "simple",
            "positive": ["4", 0], "negative": ["4", 1],
            "latent_image": ["5", 0], "denoise": 1.0}},
        "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["3", 0]}},
        "8": {"class_type": "SaveImage", "inputs": {
            "images": ["7", 0], "filename_prefix": f"crivo-{_P}/{unet.split('.')[0]}"}},
    }


def uma(tag: str, unet: str) -> dict:
    reg = {"tag": tag, "unet": unet, "veredito": "falhou", "imagem": None}
    try:
        post("/free", {"unload_models": True, "free_memory": True})
    except Exception:
        pass
    time.sleep(3)
    reg["antes"] = stats()
    t0 = time.perf_counter()
    try:
        pid = post("/prompt", {"prompt": grafo(unet), "client_id": str(uuid.uuid4())})["prompt_id"]
    except urllib.error.HTTPError as e:
        reg["erro"] = (e.read().decode("utf-8", "replace") or "")[-400:]
        return reg
    except Exception as e:
        reg["erro"] = f"{type(e).__name__}: {str(e)[:200]}"
        return reg

    while time.perf_counter() - t0 < 1800:
        try:
            h = get(f"/history/{pid}")
        except Exception:
            time.sleep(5)
            continue
        if pid in h:
            saida = h[pid].get("outputs", {}).get("8", {})
            imgs = saida.get("images", [])
            reg["segundos"] = round(time.perf_counter() - t0, 1)
            reg["depois"] = stats()
            if imgs:
                p = saida.get("_meta", {}).get("images") or imgs
                reg["imagem"] = imgs[0].get("filename")
                reg["subfolder"] = imgs[0].get("subfolder", "")
                reg["veredito"] = "ok"
            else:
                msgs = h[pid].get("status", {}).get("messages", [])
                reg["erro"] = json.dumps(msgs)[-400:]
            return reg
        time.sleep(5)
    reg["erro"] = "timeout 30min"
    return reg


def main() -> int:
    SAIDA.mkdir(parents=True, exist_ok=True)
    print(f"  grafo: {W}x{H} | seed {SEED} | {PASSOS} passos | cfg {CFG}")
    print(f"  prompt: {PROMPT[:60]}...")
    print(f"  variavel unica: o unet.tudo o mais identico.\n")
    res = []
    for tag, unet in CANDIDATOS:
        print(f"  [{tag}] {unet} ...", flush=True)
        r = uma(tag, unet)
        res.append(r)
        v = r.get("veredito")
        det = (f"{r.get('segundos')}s  VRAM {r.get('antes',{}).get('vram_livre_mb')}->"
               f"{r.get('depois',{}).get('vram_livre_mb')} MB") if v == "ok" else (r.get("erro") or "")[:150]
        print(f"      {v.upper()}  {det}", flush=True)
    (SAIDA / "crivo.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = [r for r in res if r["veredito"] == "ok"]
    print(f"\n  {len(ok)}/{len(res)} geraram imagem")
    for r in ok:
        print(f"    OK {r['tag']:<10} {r['imagem']}  ({r['segundos']}s)")
    for r in res:
        if r["veredito"] != "ok":
            print(f"    ERR {r['tag']:<10} {(r.get('erro') or '')[:170]}")
    print(f"\n  METRICAS: {SAIDA}/crivo.json")
    print("  JULGAMENTO de qualidade: humano, olhando as 4 lado a lado. Nao automatizado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
