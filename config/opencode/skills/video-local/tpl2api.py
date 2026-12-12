#!/usr/bin/env python3
"""tpl2api.py — converte template UI-graph do ComfyUI em prompt API usando o
esquema real de inputs de cada nó (/object_info), não a ordem dos widgets."""
import json, sys, urllib.request
from pathlib import Path

HOST = "http://127.0.0.1:8189"
_obj = json.loads(urllib.request.urlopen(f"{HOST}/object_info", timeout=90).read())

def input_order(class_type: str):
    spec = _obj.get(class_type)
    if not spec:
        return [], []
    inp = spec.get("input", {})
    req = [k for k in inp.get("required", {})]
    opt = [k for k in inp.get("optional", {})]
    return req, opt

def ui_to_api(graph):
    nodes = {n["id"]: n for n in graph["nodes"] if n.get("type") != "Note"}
    links = {l[0]: (l[1], l[2]) for l in graph["links"]}
    out = {}
    for nid, n in nodes.items():
        ct = n.get("type", "")
        if ct in ("MarkdownNote", "Note", "PrimitiveNote"):
            continue
        inputs = {}
        # 1) conexões (links) primeiro — nome vem do input da UI
        for inp in n.get("inputs", []):
            lid = inp.get("link")
            if lid is None:
                continue
            src_id, src_slot = links[lid]
            inputs[inp["name"]] = [str(src_id), src_slot]
        # 2) widgets: mapear pela ordem do esquema /object_info, ignorando os já conectados
        req, opt = input_order(ct)
        schema = req + opt
        wv = n.get("widgets_values", [])
        wi = 0
        for name in schema:
            if name in inputs:
                continue  # já conectado
            if wi < len(wv):
                val = wv[wi]; wi += 1
                if val is not None:
                    inputs[name] = val
        out[str(nid)] = {"class_type": ct, "inputs": inputs}
    return out

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
api = ui_to_api(json.loads(src.read_text(encoding="utf-8")))
dst.write_text(json.dumps(api, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"{len(api)} nós -> {dst}")
