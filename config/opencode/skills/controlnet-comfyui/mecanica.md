---
setor: skills
tipo: mecanica
data: 2026-09-22
---

# Mecânica: ControlNet no ComfyUI

## Fluxo de execução

1. **Carregar referência**: LoadImage (imagens arrastadas ficam em ComfyUI/shared/input).
2. **Resize**: ImageResize para 1.6MP (megapixel — lado maior proporcional).
3. **Preprocess**: Canny (nativo) ou Depth/OpenPose (extensão ControlNet Auxiliary).
4. **Gerar**: modelo via ControlNet real (arquivo em controlnet/), model patch
   (ModelPatchLoader) ou nativo (Flux 2 Kontext).
5. **Ajustar**: peso (0-1) por tentativa; thresholds do Canny se textura vazar.

## Decisões por cenário

| Cenário | Escolha |
|---|---|
| Trocar roupa sem vazar textura | Depth (não captura textura) |
| Seguir pose exata | ControlNet real, peso 0.9-1.0 |
| Pose com liberdade | ControlNet real, peso 0.5 |
| Poses difíceis (ginasta) | ControlNet real + 3 tentativas + ajuste força |
| Iteração rápida | Turbo mode (4-8 passos) |
| Textura plastificada | Second pass com denoise baixo |

## Armadilhas

- Opacity da máscara baixa → geração transparente (aumentar para 1).
- Extensão desatualizada (2 anos sem update) → pé atrás.
- Instalar extensões indiscriminadamente → boot lento (+1-2s cada).
