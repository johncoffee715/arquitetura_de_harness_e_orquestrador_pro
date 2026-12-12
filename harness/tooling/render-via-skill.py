#!/usr/bin/env python3
"""
POSTa no /prompt o grafo que a skill aprimoro-video MONTOU.

POR QUE ESTE SCRIPT EXISTE: a skill e um instrumento — ela devolve o grafo
API-format, validado contra o /object_info vivo, mas NAO renderiza (por desenho
do executor: nao ocupar a GPU do agente pai). Entao o caminho de medicao tem
duas metades: a skill monta, este script executa. Sem ele, "provado" e uma
afirmacao sem render.

O QUE ESTA MEDINDO: o Wan 2.2 Ti2V 5B no mod GGUF Q4_K_M contra a mesma receita
que o FP16 provou 2x. Variavel isolada declarada: o unet. Prompt, seed 1,
121 frames, uni_pc/simple/20/cfg 6.0, shift 8, umt5 e wan2.2_vae identicos.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

URL = "http://127.0.0.1:8189"
SKILL = Path.home() / ".config/opencode/skills/aprimoro-video/mecanica.py"
# ComfyUI 0.37 RESTRINGE LoadImage ao diretorio de input (validacao de node, nao
# de assinatura): um path absoluto fora de input/ e rejeitado com
# 'prompt_outputs_failed_validation' — e isso NAO aparece no /object_info, que so
# valida a assinatura. Por isso o nome, e o arquivo ja copiado para input/.
START = "mascote-walk-16x9.png"
INPUT_DIR = Path("{{WORKSPACE}}/programas de apoio/ConfyUI-vega/input")
FONTE = Path("{{WORKSPACE}}/projetos/video-mascote-30s/mascote-caminhando-16x9.png")
MOD = sys.argv[1] if len(sys.argv) > 1 else "Wan2.2-TI2V-5B-Q4_K_M.gguf"


def post(path: str, corpo: dict, timeout: int = 60):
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


def main() -> int:
    if not (INPUT_DIR / START).exists():
        INPUT_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(FONTE, INPUT_DIR / START)
        print(f"  imagem copiada para o input dir do ComfyUI: {START}")

    p = subprocess.run(
        ["python3", str(SKILL), "--receita", MOD, "mascote_i2v_wan",
         "--prompt", "o mascote anda pelo estúdio", "--seed", "1",
         "--start-image", "mascote-walk-16x9.png"],
        capture_output=True, text=True, timeout=600)
    if p.returncode != 0:
        print("  skill falhou:", (p.stderr or p.stdout)[-300:])
        return 1
    try:
        saida = json.loads(p.stdout)
    except ValueError:
        print("  a skill nao devolveu JSON:", p.stdout[-300:])
        return 1
    grafo = saida.get("grafo")
    if not grafo:
        print("  a skill nao devolveu grafo:", json.dumps(saida)[:200])
        return 1

    nos = len(grafo)
    saida_nos = [v["class_type"] for v in grafo.values()
                 if v["class_type"] in ("SaveVideo", "VHS_VideoCombine", "SaveWEBM")]
    print(f"  grafo: {nos} nos | saida: {saida_nos or 'NENHUM (vazamento!)'}")
    print(f"  mod: {MOD} | frames {saida.get('frames')} | seed {saida.get('seed')} | "
          f"variavel_livre: {saida.get('variavel_livre')}")
    if not saida_nos:
        print("  ABORT: grafo sem no de saida — nao ha para onde o video ir")
        return 2

    post("/free", {"unload_models": True, "free_memory": True})
    time.sleep(3)
    antes = stats()
    print(f"  VRAM antes: {antes['vram_livre_mb']} MB livres")
    print("  POSTando no /prompt ...", flush=True)

    t0 = time.perf_counter()
    try:
        pid = post("/prompt", {"prompt": grafo, "client_id": "crivo-wan-q4km"})["prompt_id"]
    except Exception as e:                                   # noqa: BLE001
        print(f"  REJEITADO: {type(e).__name__}: {str(e)[:400]}")
        if hasattr(e, "read"):
            print("  corpo:", e.read().decode("utf-8", "replace")[:600])
        return 1
    print(f"  prompt_id: {pid}", flush=True)

    ultimo = ""
    while time.perf_counter() - t0 < 3600:
        h = get(f"/history/{pid}")
        if pid in h:
            dt = time.perf_counter() - t0
            outs = h[pid].get("outputs", {})
            arqs = [i for o in outs.values() for i in o.get("images", [])]
            arqs += [v for o in outs.values() for v in ([o["gifs"][k]] for k in [] if "gifs" in o)]
            print(f"  CONCLUIDO em {dt:.1f}s")
            print(f"  outputs: {json.dumps(outs, ensure_ascii=False)[:500]}")
            print(f"  status : {json.dumps(h[pid].get('status', {}))[:300]}")
            return 0 if outs else 2
        # imprime o progresso do log sem inundar
        try:
            log = Path("{{WORKSPACE}}/programas de apoio/ComfyUI-vega/"
                       "user/comfyui_8189.log")
        except OSError:
            log = Path("{{WORKSPACE}}/programas de apoio/ConfyUI-vega/"
                       "user/comfyui_8189.log")
        if log.exists():
            ult = log.read_text(encoding="utf-8", errors="replace").splitlines()[-1][:110]
            if ult != ultimo:
                print(f"    {ult}", flush=True)
                ultimo = ult
        time.sleep(10)
    print("  TIMEOUT 60min")
    return 3


if __name__ == "__main__":
    sys.exit(main())
