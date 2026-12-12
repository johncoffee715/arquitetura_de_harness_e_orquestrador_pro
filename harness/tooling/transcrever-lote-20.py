#!/usr/bin/env python3
"""
Esteira de transcricao em lote (20 videos) — Hefesto MIX Universal, pipeline A.

Adaptado de harness/tooling/transcrever-lote.py (padrao provado; o original
permanece intocado). Fluxo por video, sequencial, um por vez:

  yt-dlp -f bestaudio[ext=m4a]/bestaudio -x --audio-format mp3  (rc=0 E >1 MB)
  ffmpeg pcm_s16le 16000 Hz mono                                (wav >1 MB)
  Parakeet Redux ONNX/CPU via transcrever.py, 8 threads           (txt >500 B)
  glossario.py corrigir (skill cruzamento-asr) — pos-processo fail-open

Diferencas vs transcrever-lote.py:
- arquivos nomeados pelo ID canonico do video ({vid}.mp3/.wav/.txt), nao "a.*"
- registro resultado.json com campos travados {video, ok, duracao, palavras,
  txt, erro} + extras; reescrito (atomico) apos CADA video — progresso nunca
  se perde
- falha de um video NUNCA aborta o lote: try/except por video, erro bruto
  (tail de stderr/stdout) no registro
- glossario por chamada direta com PYTHONPATH=raiz da skill: a flag
  --glossario do transcrever.py invoca o mesmo comando, mas o `import mecanica`
  do glossario.py so resolve com a raiz da skill no sys.path (mecanica.py vive
  na raiz, nao em tooling/) — verificado em smoke 30/09; fail-open garantido:
  erro no glossario NUNCA derruba a transcricao
- idempotente: mp3 (>1 MB), wav (>1 MB) e txt (>500 B) existentes nao sao
  refeitos; corrigido pre-existente nao regenera o diff

Saida: /tmp/opencode/hefesto-mix-2026-09-30/{vid}/... + resultado.json
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

RAIZ = Path("{{WORKSPACE}}")
TRANSCRITOR = RAIZ / "harness/tooling/transcrever.py"
PY = RAIZ / "programas de apoio/ConfyUI/venv-rocm57/bin/python"
BASE = Path("/tmp/opencode/hefesto-mix-2026-09-30")

SKILL_CRUZAMENTO = Path("{{HOME}}/.config/opencode/skills/cruzamento-asr")
GLOSSARIO_PY = SKILL_CRUZAMENTO / "tooling/glossario.py"

VÍDEOS = [
    "g_-lzsK02Ek", "wCrJFltsIbg", "X5VzpDabwnk", "-Sn-Q0RDpp0",
    "alpdj8zvtnE", "ayZH40L9S3k", "dUQlzzBkG_o", "M5KOgtk9VfI",
    "6trAkQY5_kc", "u5Z19eo9gOQ", "eP5vWPrx1MM", "Caya_Qd4Q9Q",
    "qrcF7gOPmXo", "u12Erz_5EXI", "hp6kG1bLMc4", "D9UgsYO53ek",
    "CWaBCAoEq7I", "acPS3TGflXU", "tq8jHXC8Ujc", "EOoU2clKIbc",
]

MIN_MP3 = 1_000_000
MIN_WAV = 1_000_000
MIN_TXT = 500
T_DL = 1800     # yt-dlp
T_FFMPEG = 900   # conversao wav
T_ASR = 14400    # Parakeet por video
T_GLOSS = 1800   # pos-processo glossario


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def tail(p: subprocess.CompletedProcess | None, n: int = 300) -> str:
    if p is None:
        return ""
    return ((p.stderr or "") or (p.stdout or ""))[-n:].strip()


def duracao_fmt(seg: float | None) -> str:
    return f"{seg / 60:.1f} min" if seg else "?"


def probe_s(mp3: Path) -> float | None:
    """Duracao do mp3 em segundos (ffprobe devolve float, ex. '683.120000')."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(mp3)],
            capture_output=True, text=True, timeout=60).stdout.strip()
        return float(out)
    except Exception:
        return None


def rodar_glossario(txt: Path) -> tuple[str, str]:
    """Pos-processo cruzamento-asr. Devolve (status, resumo). Fail-open."""
    if not GLOSSARIO_PY.is_file():
        return "indisponivel", f"glossario.py ausente: {GLOSSARIO_PY}"
    corr = txt.with_name(txt.stem + ".corrigido.txt")
    env = {**os.environ, "PYTHONPATH": str(SKILL_CRUZAMENTO)}
    try:
        p = subprocess.run(
            [str(PY), str(GLOSSARIO_PY), "corrigir", str(txt)],
            capture_output=True, text=True, env=env, timeout=T_GLOSS)
    except subprocess.TimeoutExpired:
        return "erro", f"glossario: timeout {T_GLOSS}s"
    except Exception as e:
        return "erro", f"glossario: {e}"
    if p.returncode != 0 or not corr.is_file() or corr.stat().st_size < 1:
        return "erro", tail(p) or f"glossario rc={p.returncode} sem saida"
    resumo = next(
        (l for l in p.stderr.splitlines() if l.startswith("[glossario]")),
        f"glossario rc=0 -> {corr.name}")
    return "aplicado", resumo


def um(vid: str) -> dict:
    reg: dict = {"video": vid, "url": f"https://www.youtube.com/watch?v={vid}",
                 "ok": False, "duracao": None, "palavras": 0, "txt": None,
                 "erro": None}
    try:
        d = BASE / vid
        d.mkdir(parents=True, exist_ok=True)
        mp3 = d / f"{vid}.mp3"
        wav = d / f"{vid}.wav"
        txt = d / f"{vid}.txt"
        corr = txt.with_name(txt.stem + ".corrigido.txt")

        # 1) download — idempotente; so conta com rc=0 E mp3 >1 MB
        # (reaproveita a.mp3 de runner paralelo que usava nomes a.*, se valido)
        alt = d / "a.mp3"
        if not mp3.exists() and alt.exists() and alt.stat().st_size >= MIN_MP3:
            alt.replace(mp3)
            log(f"{vid}: mp3 reaproveitado do runner paralelo (a.mp3)")
        if mp3.exists() and mp3.stat().st_size >= MIN_MP3:
            log(f"{vid}: mp3 ja existe, pulando download")
        else:
            log(f"{vid}: baixando audio...")
            p = subprocess.run(
                ["yt-dlp", "-f", "bestaudio[ext=m4a]/bestaudio", "-x",
                 "--audio-format", "mp3", "-o", str(d / f"{vid}.%(ext)s"),
                 "--no-warnings", "--no-playlist", reg["url"]],
                capture_output=True, text=True, timeout=T_DL)
            if p.returncode != 0 or not mp3.exists() or mp3.stat().st_size < MIN_MP3:
                reg["erro"] = f"download: {tail(p) or ('rc=' + str(p.returncode))}"
                log(f"{vid}: FALHOU o download — {reg['erro'][:90]}")
                return reg
        reg["mp3_mb"] = round(mp3.stat().st_size / 1e6, 1)

        # 2) wav 16k mono — idempotente (idem a.wav de runner paralelo)
        alt_wav = d / "a.wav"
        if not wav.exists() and alt_wav.exists() and alt_wav.stat().st_size >= MIN_WAV:
            alt_wav.replace(wav)
            log(f"{vid}: wav reaproveitado do runner paralelo (a.wav)")
        if not (wav.exists() and wav.stat().st_size >= MIN_WAV):
            p = subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3),
                 "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
                capture_output=True, text=True, timeout=T_FFMPEG)
            if not (wav.exists() and wav.stat().st_size >= MIN_WAV):
                reg["erro"] = f"wav: {tail(p) or 'wav ausente/minusculo'}"
                log(f"{vid}: FALHOU a conversao")
                return reg

        dur_s = probe_s(mp3)
        reg["duracao_s"] = round(dur_s, 1) if dur_s else None
        reg["duracao"] = duracao_fmt(dur_s)

        # 3) ASR Parakeet (8 threads) — idempotente
        if txt.exists() and txt.stat().st_size >= MIN_TXT:
            reg["ja_existia"] = True
            log(f"{vid}: txt ja existe ({reg['duracao']}), pulando ASR")
        else:
            log(f"{vid}: {reg['duracao']} de audio -> transcrevendo (8 threads)...")
            t0 = time.perf_counter()
            p = subprocess.run(
                [str(PY), str(TRANSCRITOR), str(wav), "-o", str(d),
                 "--timestamps", "segment", "--threads", "8"],
                capture_output=True, text=True, timeout=T_ASR)
            dt = time.perf_counter() - t0
            reg["segundos_asr"] = round(dt, 1)
            reg["rtf"] = round(dur_s / dt, 1) if (dur_s and dt) else None
            if p.returncode != 0 or not txt.exists() or txt.stat().st_size < MIN_TXT:
                reg["erro"] = f"asr: {tail(p) or ('rc=' + str(p.returncode))}"
                log(f"{vid}: FALHOU a transcricao — {reg['erro'][:90]}")
                return reg
            log(f"{vid}: ASR em {dt:.0f}s ({reg['rtf']}x tempo real)")

        reg["palavras"] = len(txt.read_text(encoding="utf-8", errors="replace").split())

        # 4) pos-processo glossario — fail-open, nunca derruba o ok
        if corr.exists() and corr.stat().st_size >= 1:
            reg["glossario"] = "ja_aplicado (corrigido pre-existente)"
        else:
            status, resumo = rodar_glossario(txt)
            reg["glossario"] = resumo if status == "aplicado" else f"{status}: {resumo}"
        if corr.exists():
            reg["txt_corrigido"] = str(corr)

        reg["txt"] = str(txt)
        reg["ok"] = True
        log(f"{vid}: OK {reg['palavras']} palavras")
        return reg

    except Exception:
        reg["erro"] = "excecao: " + traceback.format_exc()[-280:]
        log(f"{vid}: EXCECAO — veja resultado.json")
        return reg


def main() -> int:
    if len(VÍDEOS) != 20:
        print(f"ERRO: esperava 20 videos, encontrei {len(VÍDEOS)}", file=sys.stderr)
        return 2
    BASE.mkdir(parents=True, exist_ok=True)
    reg_path = BASE / "resultado.json"
    # preserva registro de runner paralelo (dict {vid: {...}}), se houver —
    # o formato deste lote e LISTA de entradas com campo "video"
    if reg_path.exists():
        try:
            velho = json.loads(reg_path.read_text(encoding="utf-8"))
        except Exception:
            velho = None
        if not isinstance(velho, list):
            reg_path.replace(BASE / "resultado-run-paralelo.json")
            log("resultado.json de runner paralelo preservado como "
                "resultado-run-paralelo.json")
    t0 = time.time()
    log(f"lote de {len(VÍDEOS)} videos -> {BASE}")
    res: list[dict] = []
    for i, vid in enumerate(VÍDEOS, 1):
        log(f"=== [{i}/{len(VÍDEOS)}] {vid} ===")
        res.append(um(vid))
        tmp = reg_path.parent / (reg_path.name + ".tmp")
        tmp.write_text(json.dumps(res, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        os.replace(tmp, reg_path)  # registro nunca fica pela metade
    dt = time.time() - t0
    ok = [r for r in res if r["ok"]]
    log(f"CONCLUIDO: {len(ok)}/{len(res)} ok em {dt / 60:.1f} min")
    for r in res:
        log(f"  {'OK ' if r['ok'] else 'ERR'} {r['video']}  "
            f"{r.get('duracao', '?'):>9}  {r.get('palavras', 0):>6} palavras"
            f"{'  ' + r['erro'][:60] if r.get('erro') else ''}")
    tot_audio = sum(r.get("duracao_s") or 0 for r in ok)
    tot_asr = sum(r.get("segundos_asr") or 0 for r in ok)
    if tot_asr:
        log(f"RTF do lote: {tot_audio / tot_asr:.1f}x tempo real "
            f"({tot_audio / 60:.0f} min de audio em {tot_asr / 60:.1f} min de ASR)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
