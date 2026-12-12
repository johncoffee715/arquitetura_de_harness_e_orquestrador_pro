---
setor: skills
tipo: mecanica
data: 2026-09-22
---

# Mecânica: Batch no ComfyUI

## Fluxo batch de edições

1. **Instalar**: WAS Node Suite + Yet Another (via GUI Extensões → reinicia backend).
2. **Montar**: Load Image Batch (incremental, pasta/*) → modelo de edição → Save
   "Yet Another" (file name text ← nome original).
3. **Batch count**: N (ex: 8) → rodar 1×.
4. **Verificar**: imagens na pasta; regenerar manualmente as que falharam (trocar seed).

## Fluxo batch com máscara automática

1. SAM3 (prompt: "olhos"/"face") → máscara automática por imagem.
2. Grow Mask (20-60px; de lado precisa de mais).
3. Inpaint Crop and Stitch → edição só na região.
4. Batch N → rodar 1×.

## Fluxo prompts em arquivo

1. Nó leitor de arquivo texto (linha a linha = 1 prompt).
2. 100 prompts no arquivo + batch 100 + run 1×.
3. Ideal para testes de LoRA.

## Decisões por cenário

| Cenário | Escolha |
|---|---|
| N variações da mesma imagem | Batch count |
| N imagens diferentes | Load Image Batch (incremental) |
| Preservar nome original | Save "Yet Another" + file name text |
| Máscara sem trabalho manual | SAM3 + Grow Mask |
| Testes de LoRA em massa | Prompts em arquivo texto |

## Armadilhas

- Windows: pasta via filename_prefix com barra é chato (salvar na raiz e mover).
- Extensão instalada via GUI pode precisar de restart manual.
- SAM3 de lado sem grow suficiente = máscara incompleta.
