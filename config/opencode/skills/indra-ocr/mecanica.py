#!/usr/bin/env python3
"""indra-ocr mecanica — OCR CPU puro com cap de VCORES (default 4; nunca all-cores
para não roubar CPU dos slots llama/ComfyUI). Saída JSON tipada."""
import json, subprocess, sys, os

VENV = "{{WORKSPACE}}/tools/indra/venv/bin/indra-ocr"
VCORES_DEFAULT = 4

def ocr(caminho, cores=VCORES_DEFAULT, fmt="text", mode="auto"):
    r = subprocess.run([VENV, caminho, "--cores", str(cores), "--format", fmt,
                        "--mode", mode], capture_output=True, text=True, timeout=600)
    return {"arquivo": caminho, "exit": r.returncode, "stdout": r.stdout.strip(),
            "stderr_tail": r.stderr.strip()[-200:], "cores": cores}

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(json.dumps({"erro": "uso: mecanica.py <arquivo> [cores=4]"})); sys.exit(1)
    cores = int(sys.argv[2]) if len(sys.argv) > 2 else VCORES_DEFAULT
    out = ocr(sys.argv[1], cores=cores)
    print(json.dumps(out, ensure_ascii=False))
    sys.exit(0 if out["exit"] == 0 else 1)
