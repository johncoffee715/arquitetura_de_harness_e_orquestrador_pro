---
name: buzz
description: "Offline audio transcription — backend Parakeet Redux (ONNX/CPU, 178MB."
category: skill
model: local-forge/proposer
---

# buzz

Pipeline de transcrição offline: áudio → separação → backend Whisper → diarização →
pontuação → SRT/VTT/TXT, com watch-folder, CLI e plugins. Helenizado de
`chidiwilliams/buzz` (origem: https://github.com/chidiwilliams/buzz).

## Quando usar

- Transcrever/traduzir áudio/vídeo/YouTube sem upload (privacidade local)
- Legendas com speakers (diarização) e pontuação
- Automação via pasta observada ou CLI

## Escolha do backend (2026-09-25, medido)

| Situação | Backend | Porquê |
|---|---|---|
| **Velocidade importa** (vídeo longo, lote) | **Parakeet Redux** | 178 MB, ONNX, **CPU puro**, 13-113× tempo real |
| Diarização (quem falou) / pontuação | Whisper | Parakeet Redux não separa speakers |
| GPU ociosa disponível | Whisper CUDA/Vulkan | Parakeet não usa GPU |

**Medido nesta máquina** (Vega Pro VII, CPU): 650,8 s de áudio em 49,9 s = **13× tempo real**.
O Whisper `small` no mesmo CPU levou **~1 h para 112 min** de áudio (≈ 0,5× tempo real).
**A troca de backend mudou o gargalo de 1 hora para 3 minutos.**

### Parakeet Redux (backend novo)

Modelo NVIDIA, licença CC-BY-4.0, 20+ idiomas (inclui **pt**). 1,58 bits de estrutura
comprimida, 178 MB (o Parakeet original tinha 1,2 GB — 85% menor). 113× mais rápido que
o Parakeet base (45×), que por sua vez é muito mais rápido que Whisper.

```bash
# 1x (instalação — 416 MB; pesos em {{WORKSPACE}}/programas de apoio/parakeet/)
D={{WORKSPACE}}/programas de apoio/parakeet
B=https://huggingface.co/eschmidbauer/parakeet-redux-onnx/resolve/main
mkdir -p $D/onnx
for f in preprocessor vad-model decoder_joint-model encoder-model; do
  curl -fL -C - -o $D/onnx/$f.onnx $B/$f.onnx
done
for f in transcribe.py config.json vocab.txt; do curl -fL -o $D/$f $B/$f; done
```

```bash
# uso — ferramenta do harness (ffmpeg embutido, aceita áudio OU vídeo)
python harness/tooling/transcrever.py video.mp4 -o saida/
python harness/tooling/transcrever.py a.mp3 b.mp4 --timestamps word -o saida/
cat urls.txt | python harness/tooling/transcrever.py -o saida/   # lote via stdin
```

Sem diarização. Saída com **timestamp por segmento** (`--timestamps segment`) ou por
palavra (`--timestamps word`, vira SRT). Converte de qualquer mídia via ffmpeg para
WAV 16 kHz mono.

**Pegadinha**: `config.json` e `vocab.txt` precisam ficar **dentro** do `--model-dir`
(junto dos `.onnx`), não na raiz. Sem eles o `transcribe.py` oficial falha com
`FileNotFoundError` — e a mensagem de erro não diz qual arquivo.

**Não reescreva o pipeline**: o repo traz o `transcribe.py` oficial, que já resolve
VAD, segmentação e decodificação de tokens. Usar o código do autor foi o atalho certo.

## Como usar

1. **Backend**: escolher por hardware (CUDA / Apple Silicon / Vulkan-whisper.cpp / HF)
2. **Pipeline**: separação → whisper → diarização → pontuação → export (TXT/SRT/VTT)
3. **Live**: mic em tempo real; **Batch**: watch-folder p/ arquivos novos
4. **Plugins**: resumo IA, resize de transcript

## Princípio

Offline-first: modelo local, nada sai da máquina; backend pelo hardware, não pelo hype.
