---
setor: skills
tipo: mecanica
data: 2026-09-22
---

# Mecânica: Inpaint/Outpaint (ComfyUI)

## Fluxo inpaint (preservação total)

1. **Instalar**: Extensões → Missing nodes → Inpaint Crop and Stitch → reiniciar.
2. **Carregar**: LoadImage com a imagem original.
3. **Mascarar**: ícone de máscara no LoadImage → desenhar a região → opacity 1 → salvar.
4. **Prompt**: só o que muda na região (ex: "add Ray-Ban sunglasses", "without logo").
5. **Rodar**: Crop gera só o pedaço (1MP) → Stitch cola de volta.
6. **Verificar**: compare images (fora da máscara deve estar idêntico).

## Fluxo outpaint (estender bordas)

1. **Pad Image for Out Painting**: left/right em pixels (ex: 200 cada).
2. **Prompt**: "fill in the black space to complete this image".
3. **Rodar** → completa as bordas (centro muda levemente de cor — aceitável).
4. Alternativa simples: EmptyLatent maior + prompt (recria tudo — inventa no meio).

## Decisões por cenário

| Cenário | Escolha |
|---|---|
| Preservação total fora da região | Inpaint Crop and Stitch |
| Imagem grande (2MP+) + edição pequena | Inpaint (preserva resolução) |
| Mudança pequena sem requisito | Edição Flux 2 Kontext (CFG 1, 4-8 passos) |
| Estender bordas | Pad Image + prompt preencher |
| Compartilhar workflow | Salvar o PNG gerado (carrega o workflow) |

## Armadilhas

- get image size derruba a resolução para 1MP (é o vilão da perda).
- Extend for out painting = stretch esquisito (não usar).
- Compare lado-a-lado vs em cima-embaixo (nós diferentes).
