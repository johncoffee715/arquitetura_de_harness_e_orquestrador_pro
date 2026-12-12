---
name: controlnet-comfyui
description: "ControlNet no ComfyUI 2026 — 3 arquiteturas de controle por imagem de referência."
mode: skill
tags: controlnet,comfyui,canny,depth,openpose,peso,pose,composicao,preprocessor
origin: absorvido de curso "ComfyUI 2026" (canal Hoje na IA, vídeos 55cavEuBon0 + Sy7DDbsmKzo, 2026-09-22)
metadata:
  videos: [55cavEuBon0, Sy7DDbsmKzo]
  fonte: transcrições pt-orig em projetos/hefesto-comfy2026/
  helenizacao: R74/R77/R80
---

# ControlNet no ComfyUI

## As 3 arquiteturas (escolha pela categoria — R75)

| Arquitetura | Exemplo | Como carrega | Peso ajustável | Qualidade p/ poses |
|---|---|---|---|---|
| **ControlNet real** | Qwen Image 2512 Fun Controlnet Union | arquivo safetensors na pasta `controlnet/` | SIM (0-1) | Melhor (segue pose exata) |
| **Model patch** | Z-Image Turbo Fun Controlnet Union | ModelPatchLoader (NÃO é controlnet real apesar do nome) | SIM | Intermediária |
| **Embutido no modelo** | Flux 2 Kontext | sem arquivo separado (nativo) | NÃO (mas thresholds do Canny ajustam) | Mais fraca (poses difíceis falham) |

## Workflow padrão (nodes ComfyUI)

```
LoadImage → ImageResize (para 1.6MP — tamanho de treino do modelo)
         → Canny/Depth/OpenPose preprocessor (extrai bordas/profundidade/esqueleto)
         → alimenta o modelo de geração (via ControlNet real OU model patch OU nativo)
```

## Regras práticas

- **Peso do ControlNet**: 1.0 = segue pose 100% (pode "colar" textura da referência);
  0.5 = flexibilidade ("jogo de cintura"); 0.8-0.9 = intermediário. Ajuste por tentativa.
- **Canny thresholds**: aumentar threshold = MENOS detalhes capturados (útil quando a
  referência tem textura indesejada — ex: roupa do referência vazando na geração).
- **Token bleeding**: termos conflitantes no prompt (ex: "Egyptian Clothes + Amazon
  Forest") → o modelo esquece a roupa e liga no fundo. Separe conceitos ou remova o termo.
- **Seed lock**: fixe a seed para comparações justas entre arquiteturas/pesos.
- **Turbo mode**: menos passos (4-8 vs 40) — ligue para iterações rápidas.
- **Poses difíceis** (ginasta, Michael Jackson): 3 tentativas + ajuste de força →
  encaixa no ControlNet real; Flux 2 Kontext falha (pé ao contrário, sem conserto).
- **Depth vs Canny**: Depth NÃO captura textura (só profundidade: escuro=longe,
  claro=perto) → melhor para trocar roupa sem vazar textura; Canny captura bordas+textura.
- **OpenPose/DW Pose**: extrai esqueleto (DW pega mãos e rosto); melhor para poses
  comuns — poses complexas confundem o estimador.
- **Preprocessors de Depth/OpenPose exigem extensão** (ComfyUI ControlNet Auxiliary,
  lllyasviel) — Canny é nativo.
- **Second pass anti-plastificado**: gere, depois passe de novo com denoise baixo para
  recuperar textura da pele.
