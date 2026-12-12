# Crivo de custo — modelos de geração de vídeo (Vega Pro VII 16GB, 2026-10-13)

Pergunta do dono: **qual o mais barato que entrega?** Régua: wall/frame + pico VRAM + coerência.

## Medidos HOJE (esta mesa)
| Modelo | Geo | Custo medido | Prova |
|---|---|---|---|
| **MiniMax-H3 Ref2VA Q4_K_M (ClipProj)** | 608×352×56f | bounce ~80-90min (1x) + ~15-20min/shot após quente; pico ~11,4GB VRAM alocados; RAM 21GB wedge com debris | projeto dj-jhow (13/10): RELATORIO + py-spy `nodes.py:85`; segA-D = cronometragem por shot |
| Wan 2.2 TI2V-5B (fp16 canon) | 832×480×97f | 18,03 min total, pico 8,10 GB, 655KB mp4 | skill aprimoro-video (canon, 30/09) |
| MiniMax-H3 Q2_K (merge) | 608×352 | MORTO n=3 (ruído) | skill aprimoro-video (beco) |
| MiniMax-H3 int8_convrot | idem | MORTO (mensurado) | idem |

## Conclusão preliminar (custo)
- **Custo marginal por shot (depois de quente)**: H3-Q4 ~15-20min → 900-1200s/56f ≈ **0,27-0,36 s/frame**
- **Wan TI2V-5B**: 18min/97f ≈ **0,186 s/frame** e ~5GB menos pico VRAM.
- O canon (Wan) segue **mais barato por frame**; H3 paga o bounce MAS entrega identidade/animação
  de personagem — o preço é sobre a persona, não o frame.

## Provas pendentes (rodada assim que destravar)
- **P1** H3 Ref2VA Q4_K_M 3s/608×352 ×granularidade por shot (engatilhado no supervisor)
- **P2** H3-Singularity Q4_K_M / Q3_K_M MESMO prompt/seed/geometry (variável isolada)
- **P3** LTX-2.5-Distilled Q2_K (GGUF no disco; skill ltx-25 = patterns-only; provável beco Q2 mas
  medir custa minutos e a resposta empírica vale o delta)
Para P2/P3: comparar contra segA (mesmo seed 20261012 = variável isolada por construção)
