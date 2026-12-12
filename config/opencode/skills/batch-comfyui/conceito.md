---
setor: skills
tipo: conceito
data: 2026-09-22
---

# Conceito: Batch no ComfyUI

**Proteína lógica**: automação de workflows em massa — iteração de imagens (Load Image
Batch incremental), preservação de nomes (Save com file name text), máscara automática
(SAM3 + Grow Mask), prompts em arquivo texto.

**Invariantes**:
1. Batch count = N× MESMOS parâmetros; Load Image Batch = itera N imagens diferentes.
2. Save "Yet Another" com file name text preserva o nome do original (proveniência).
3. SAM3 marca automaticamente (olhos/face/objeto); Grow Mask expande a cobertura.
4. Inpaint + máscara automática = edição em massa com preservação de região.
5. Prompts em arquivo texto + batch N = N gerações com 1 clique.

**Anti-padrões**:
- Clicar rodar N vezes manualmente (o que o batch resolve).
- Máscara manual em pipeline batch (quebra a automação).
- Grow Mask pequeno para pessoas de lado.
- Perder o nome do original no save (sem file name text).
