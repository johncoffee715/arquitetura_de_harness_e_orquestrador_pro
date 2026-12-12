#!/usr/bin/env python3
"""
POSTa um grafo ja montado pela skill no /prompt e espera a saida.

POR QUE: a skill aprimoro-video MONTA o grafo e valida estaticamente contra o
/object_info, mas nao renderiza (por desenho do executor). Este e o executor.
Sem ele, "provado" e afirmacao sem render.

O QUE ISSO JA PEGOU (e por isso existe):
  - LoadImage com path absoluto -> 400 prompt_outputs_failed_validation, porque
    o ComfyUI 0.37 restringe LoadImage ao input dir. Isso NAO aparece no
    /object_info, que so valida assinatura. Assinatura != arquivo.
  - socket timeout no poll: o poll usa timeout alto e trata URLError como
    "ainda rodando" em vez de morrer, porque o render pode levar 30 min.

A recipe vem por arquivo, gerada pela skill — nao ha grafo escrito a mao aqui.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = "http://127.0.0.1:8189"
LOG = Path("{{WORKSPACE}}/programas de apoio/ConfyUI-vega/user/comfyui_8189.log")


def post(path: str, corpo: dict, timeout: int = 90):
    req = urllib.request.Request(URL + path, data=json.dumps(corpo).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def get(path: str, timeout: int = 120):
    with urllib.request.urlopen(URL + path, timeout=timeout) as r:
        return json.loads(r.read())




def stats() -> dict:
    d = get("/system_stats")["devices"][0]
    return {"vram_livre_mb": d["vram_free"] // (1 << 20),
            "vram_total_mb": d["vram_total"] // (1 << 20)}


def main() -> int:
    if len(sys.argv) < 2:
        print("uso: render-recipe.py <recipe.json> [rotulo]")
        return 64
    receita = Path(sys.argv[1])
    rotulo = sys.argv[2] if len(sys.argv) > 2 else receita.stem
    d = json.loads(receita.read_text(encoding="utf-8"))
    grafo = d.get("grafo")
    if not grafo:
        print("  a receita nao tem 'grafo'")
        return 2

    saida = [v["class_type"] for v in grafo.values()
             if v["class_type"] in ("SaveVideo", "VHS_VideoCombine", "SaveWEBM")]
    print(f"  [{rotulo}] {len(grafo)} nos | saida: {saida or 'NENHUMA (vazamento!)'}")
    if not saida:
        return 2
    for k in ("prompt", "seed", "status_mod", "o_que_foi_isolado", "variavel_livre"):
        if d.get(k) is not None:
            print(f"    {k}: {str(d[k])[:104]}")

    post("/free", {"unload_models": True, "free_memory": True})
    time.sleep(4)
    print(f"  VRAM antes: {stats()['vram_livre_mb']} MB livres", flush=True)

    t0 = time.perf_counter()
    try:
        pid = post("/prompt", {"prompt": grafo, "client_id": f"crivo-{rotulo}"})["prompt_id"]
    except urllib.error.HTTPError as e:
        print(f"  REJEITADO HTTP {e.code}: {e.read().decode('utf-8','replace')[:700]}")
        return 1
    except Exception as e:                                    # noqa: BLE001
        print(f"  REJEITADO: {type(e).__name__}: {str(e)[:300]}")
        return 1
    print(f"  prompt_id {pid}  -> renderizando", flush=True)

    ultimo = ""
    while time.perf_counter() - t0 < 7200:
        try:
            h = get(f"/history/{pid}")
        except Exception:                                     # noqa: BLE001
            # poll caido NAO e fim de render: pode ser socket, nao o ComfyUI
            time.sleep(12)
            if LOG.exists():
                t = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-1][:104]
                if t != ultimo:
                    print(f"    {t}", flush=True)
                    ultimo = t
            continue
        if pid in h:
            dt = time.perf_counter() - t0
            outs = h[pid].get("outputs", {})
            st = h[pid].get("status", {})
            print(f"  CONCLUIDO em {dt:.1f}s")
            print(f"  status : {json.dumps(st, ensure_ascii=False)[:400]}")
            print(f"  outputs: {json.dumps(outs, ensure_ascii=False)[:700]}")
            return 0 if outs else 2
        time.sleep(12)
        if LOG.exists():
            t = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-1][:104]
            if t != ultimo:
                print(f"    {t}", flush=True)
                ultimo = t
    print("  TIMEOUT 2h")
    return 3


if __name__ == "__main__":
    sys.exit(main())
