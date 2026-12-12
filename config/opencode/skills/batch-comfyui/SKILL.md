---
name: batch-comfyui
description: "Automação em batch no ComfyUI 2026 — rodar workflows para múltiplas imagens sem ."
mode: skill
tags: batch,comfyui,automacao,sam3,segmentacao,grow-mask,load-image-batch,prompts-arquivo
origin: absorvido de curso "ComfyUI 2026" (canal Hoje na IA, vídeo 7_rD7U-Pftg, 2026-09-22)
metadata:
  videos: [7_rD7U-Pftg]
  fonte: transcrição pt-orig em projetos/hefesto-comfy2026/
  helenizacao: R74/R77/R80
---

# Batch no ComfyUI

## Batch count vs Load Image Batch

| Mecanismo | O que faz | Quando usar |
|---|---|---|
| **Batch count** (no botão rodar) | roda N vezes com MESMOS parâmetros (mesma imagem/prompt) | Variações da mesma geração |
| **Load Image Batch** (WAS Node Suite) | varre pasta com `*`, modo "incremental image" itera a cada rodada | Processar N imagens diferentes |

## Workflow automatizado (edição em massa)

```
Load Image Batch (incremental, pasta/*) → modelo de edição (Flux 2 Kontext)
Save Image "Yet Another" (file name text ← nome do original) → salva com o mesmo nome
Batch count: N (ex: 8) → roda N vezes automaticamente
```

- **Save com nome original**: extensão "Yet Another" tem input `file name text` —
  puxe o nome do arquivo original para o `file name optional` do save.
- **filename_prefix com barra**: `teste/imagem` = cria pasta `teste` (no Linux fácil;
  no Windows o instrutor não conseguiu — salvou na raiz e moveu manualmente).
- **2 imagens de referência** (Flux 2 Kontext): pessoa da pasta (itera) + óculos
  Ray-Ban fixo — prompt: "coloque o óculos de sol da imagem 2 no homem da imagem 1".

## Máscara automática (SAM3)

- **SAM3 (Segment Anything 3)**: IA de segmentação — identifica e marca automaticamente.
  Prompt de busca: "olhos", "face", "woman" → marca na imagem.
- **Grow Mask**: expande a máscara em pixels (10 → 30 → 100 → 200). De frente funciona
  bem; de lado precisa de mais grow (senão a máscara não cobre).
- **"face"** pega o rosto inteiro (mais rápido que grow grande).
- Pipeline: SAM3 (máscara automática por imagem) → Grow Mask → Inpaint Crop and Stitch
  → edição só na região mascarada, automatizada para N imagens.

## Prompts em arquivo texto

- Nós que leem arquivo texto linha a linha (cada linha = 1 prompt) → 100 prompts em
  arquivo + batch 100 + run 1× só.
- **Ótimo para testes de LoRA** (variações de prompt em massa).

## SAM3 vídeo

- Segmentação de vídeo: máscara POR FRAME (subgráfico SAM3 de vídeo).
- Permite substituir objeto do vídeo (ex: mulher → alien) via modelo de edição de vídeo
  com máscara por frame.

## Armadilhas

- Batch count com imagem única = N variações (não itera imagens).
- Máscara manual + batch = não automatiza (parar/mascarar/parar).
- Grow Mask pequeno + pessoa de lado = máscara não cobre.
- Instalar extensão via GUI reinicia o backend (às vezes precisa reiniciar na mão).
