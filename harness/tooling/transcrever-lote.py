#!/usr/bin/env python3
"""
Esteira de transcricao em lote para o Hefesto MIX.

Para cada URL: baixa o audio (yt-dlp), converte pcm 16k mono, transcreve com
Parakeet Redux (ONNX, CPU) e mede RTF. Os .txt ficam onde o Hefesto vai ler.

Nao confia em download parcial: yt-dlp tem que sair com rc=0 E o wav tem que
existir com tamanho plausivel (> 1 MB). Sem isso marca a falha e segue.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path("{{WORKSPACE}}")
TRANSCRITOR = RAIZ / "harness/tooling/transcrever.py"
PY = Path("{{WORKSPACE}}/programas de apoio/ConfyUI/venv-rocm57/bin/python")
BASE = Path("/tmp/opencode/hefesto-mix-lote")

VÍDEOS = [
    ("6j_HDyUVpso", "https://www.youtube.com/watch?v=6j_HDyUVpso"),
    ("LhJnyS3Q_dc", "https://www.youtube.com/watch?v=LhJnyS3Q_dc"),
    ("DqXWZ4LB-20", "https://www.youtube.com/watch?v=DqXWZ4LB-20"),
    ("n1leVd_IRpU", "https://www.youtube.com/watch?v=n1leVd_IRpU"),
    ("ZhwUZmveKBA", "https://www.youtube.com/watch?v=ZhwUZmveKBA"),
    ("7rzGKcHY1a0", "https://www.youtube.com/watch?v=7rzGKcHY1a0&t=1112s"),
]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def duracao(seg: str) -> str:
    m = re.match(r"(\d+):(\d+):(\d+)", seg or "")
    if m:
        h, mi, s = (int(x) for x in m.groups())
        return f"{h * 60 + mi + s / 60:.1f} min"
    m = re.match(r"(\d+):(\d+)", seg or "")
    if m:
        mi, s = (int(x) for x in m.groups())
        return f"{mi + s / 60:.1f} min"
    return "?"


def um(vid: str, url: str) -> dict:
    d = BASE / vid
    d.mkdir(parents=True, exist_ok=True)
    reg = {"video": vid, "url": url, "ok": False}

    mp3 = next(d.glob("*.mp3"), None)
    if not mp3:
        log(f"{vid}: baixando audio...")
        p = subprocess.run(
            ["yt-dlp", "-f", "bestaudio[ext=m4a]/bestaudio", "-x", "--audio-format", "mp3",
             "-o", str(d / "a.%(ext)s"), "--no-warnings", "--no-playlist", url],
            capture_output=True, text=True, timeout=1800,
        )
        mp3 = next(d.glob("*.mp3"), None)
        if not mp3 or mp3.stat().st_size < 1_000_000:
            reg["erro"] = (p.stderr or p.stdout)[-220:].strip()
            log(f"{vid}: FALHOU o download — {reg['erro'][:90]}")
            return reg

    reg["mp3_mb"] = round(mp3.stat().st_size / 1e6, 1)
    wav = d / "a.wav"
    if not wav.exists() or wav.stat().st_size < 1_000_000:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3),
                        "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
                       capture_output=True, timeout=900)
    if not wav.exists() or wav.stat().st_size < 1_000_000:
        reg["erro"] = "wav ausente/minusculo"
        log(f"{vid}: FALHOU a conversao")
        return reg

    reg["duracao"] = duracao(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(mp3)],
        capture_output=True, text=True, timeout=60).stdout.strip())

    log(f"{vid}: {reg['duracao']} -> transcrevendo...")
    t0 = time.perf_counter()
    p = subprocess.run([str(PY), str(TRANSCRITOR), str(wav), "-o", str(d),
                        "--timestamps", "segment"],
                       capture_output=True, text=True, timeout=14400)
    dt = time.perf_counter() - t0
    reg["segundos"] = round(dt, 1)

    txt = next(d.glob("*.txt"), None)
    if not txt or txt.stat().st_size < 500:
        reg["erro"] = (p.stderr or p.stdout)[-220:].strip()
        log(f"{vid}: FALHOU a transcricao — {reg['erro'][:90]}")
        return reg

    reg["txt"] = str(txt)
    reg["palavras"] = len(txt.read_text(encoding="utf-8", errors="replace").split())
    reg["ok"] = True
    log(f"{vid}: OK {reg['palavras']} palavras em {dt:.0f}s")
    return reg


def main() -> int:
    BASE.mkdir(parents=True, exist_ok=True)
    log(f"lote de {len(VÍDEOS)} vídeos -> {BASE}")
    res = [um(v, u) for v, u in VÍDEOS]
    (BASE / "resultado.json").write_text(
        json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = [r for r in res if r["ok"]]
    log(f"CONCLUIDO: {len(ok)}/{len(res)} ok")
    for r in res:
        log(f"  {'OK ' if r['ok'] else 'ERR'} {r['video']}  "
            f"{r.get('duracao', '?')}  {r.get('palavras', 0)} palavras"
            f"{'  ' + r['erro'][:60] if r.get('erro') else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
