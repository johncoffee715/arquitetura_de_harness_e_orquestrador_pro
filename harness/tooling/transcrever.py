#!/usr/bin/env python3
"""Transcricao local rapida com Parakeet Redux (ONNX, CPU puro).

178 MB de pesos, ~113x mais rapido que Whisper em CPU (medido: 14x tempo real
nesta maquina). Substitui o Whisper quando o gargalo e tempo de CPU, nao
qualidade de diarizacao.

Exemplos:
    transcrever.py entrada.mp4 -o saida.txt
    transcrever.py entrada.mp4 -o saida.srt --timestamps word
    cat urls.txt | transcrever.py -o saida.txt      # um caminho por linha
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PARAKEET_HOME = Path("{{WORKSPACE}}/programas de apoio/parakeet")  # canonico (migrado 2026-10-10)
MODEL_DIR = PARAKEET_HOME / "onnx"
ENGINE = PARAKEET_HOME / "transcribe.py"
AUDIO_SUFFIXES = {
    ".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".aac",
    ".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v",
}


class MissingModel(SystemExit):
    def __init__(self) -> None:
        super().__init__(
            f"Parakeet Redux ausente em {MODEL_DIR}.\n"
            "Instale com:\n"
            "  B=https://huggingface.co/eschmidbauer/parakeet-redux-onnx/resolve/main\n"
            "  D={{WORKSPACE}}/programas de apoio/parakeet\n"
            "  mkdir -p $D/onnx\n"
            "  for f in preprocessor vad-model decoder_joint-model encoder-model; do\n"
            "    curl -fL -C - -o $D/onnx/$f.onnx $B/$f.onnx\n"
            "  done\n"
            "  for f in transcribe.py config.json vocab.txt; do\n"
            "    curl -fL -o $D/$f $B/$f\n"
            "  done\n"
            f"Fallback disponivel: skill buzz (Whisper) — mais lento, com diarizacao."
        )


def to_wav(src: Path) -> Path:
    """Converte para WAV 16 kHz mono; devolve o original se ja estiver no formato."""
    if src.suffix.lower() == ".wav":
        return src
    out = Path(tempfile.mkdtemp(prefix="parakeet-")) / (src.stem + ".wav")
    subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-i", str(src), "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(out)],
        check=True, capture_output=True,
    )
    return out


def check_deps() -> None:
    if not ENGINE.exists() or not (MODEL_DIR / "encoder-model.onnx").exists():
        raise MissingModel
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        raise SystemExit(
            "onnxruntime ausente. Instale:\n"
            "  <venv>/bin/python -m pip install onnxruntime numpy soundfile"
        )
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg ausente (necessario para converter audio/video -> wav 16k mono)")


def one(src: Path, out_dir: Path, timestamps: str, threads: int) -> dict:
    wav = to_wav(src)
    dur = wav.stat().st_size / 2 / 16000
    t0 = time.time()
    proc = subprocess.run(
        [sys.executable, str(ENGINE), str(wav), "--model-dir", str(MODEL_DIR),
         "--timestamps", timestamps, "--threads", str(threads)],
        capture_output=True, text=True, check=True,
    )
    body = proc.stdout
    ext = {"none": "txt", "segment": "txt", "word": "srt"}[timestamps]
    dest = out_dir / f"{src.stem}.{ext}"
    dest.write_text(body, encoding="utf-8")
    if wav != src:
        shutil.rmtree(wav.parent, ignore_errors=True)
    dt = time.time() - t0
    rtf = dur / dt if dt else 0.0
    return {"input": str(src), "out": str(dest), "audio_s": round(dur, 1),
            "took_s": round(dt, 1), "realtime_x": round(rtf, 1), "chars": len(body)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Transcricao local com Parakeet Redux (ONNX/CPU)")
    ap.add_argument("audio", nargs="*", help="arquivo(s) de audio/video; - para stdin")
    ap.add_argument("--glossario", action="store_true",
                    help="pos-processa a transcricao com skills/cruzamento-asr: corrige "
                         "termos tecnicos perdidos pelo ASR (glossario do vault, d<=1)")
    ap.add_argument("-o", "--out-dir", default=".", help="diretorio de saida (padrao: .)")
    ap.add_argument("--timestamps", choices=("none", "segment", "word"), default="segment")
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--json", action="store_true", help="saida em JSON")
    a = ap.parse_args()

    check_deps()
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if a.audio == ["-"]:
        items = [Path(l.strip()) for l in sys.stdin if l.strip()]
    else:
        items = [Path(p) for p in a.audio]
    if not items:
        ap.error("informe ao menos um arquivo de audio, ou - para stdin")

    results = []
    for src in items:
        if not src.exists():
            print(f"AVISO: {src} nao existe, pulando", file=sys.stderr)
            continue
        if src.suffix.lower() not in AUDIO_SUFFIXES:
            print(f"AVISO: {src.name} extensao nao reconhecida, tentando assim mesmo", file=sys.stderr)
        r = one(src, out_dir, a.timestamps, a.threads)
        if a.glossario:
            glossario_py = (Path(__file__).resolve().parents[2]
                            / "programas de apoio" / "opencode" / "config" / "opencode"
                            / "skills" / "cruzamento-asr" / "tooling" / "glossario.py")
            if glossario_py.is_file():
                subprocess.run([sys.executable, str(glossario_py), "corrigir", str(r["out"])],
                               check=False)
            else:
                print(f"AVISO: skill cruzamento-asr ausente ({glossario_py}); "
                      "transcricao permanece como esta", file=sys.stderr)
        results.append(r)
        if not a.json:
            print(f"[{r['audio_s']:>8.1f}s audio]  {r['took_s']:>6.1f}s  "
                  f"{r['realtime_x']:>5.1f}x tempo real  ->  {r['out']}", file=sys.stderr)
    if a.json:
        import json
        print(json.dumps(results, ensure_ascii=False, indent=1))
    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
