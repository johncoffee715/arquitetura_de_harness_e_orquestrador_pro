---
setor: skills
tipo: conceito
data: 2026-09-22
---

# Conceito: Inpaint/Outpaint (ComfyUI)

**Proteína lógica**: edição localizada por máscara (crop→gerar→stitch) com preservação
total fora da máscara E da resolução original; outpainting por pad+prompt; PNG como
container de workflow.

**Invariantes**:
1. Inpaint com máscara = único jeito com preservação TOTAL fora da máscara.
2. Inpaint preserva a RESOLUÇÃO (gera só a região em 1MP, cola de volta na original).
3. Edição Flux 2 Kontext = quase pixel-perfect mas textura muda (CFG 1, 4-8 passos).
4. Regenerar do zero = muda o resto todo (mesmo com seed fixa).
5. Outpainting funcional = Pad Image (nó padrão) + prompt preencher; Extend for out
   painting não funciona (stretch, doc desatualizada).
6. PNG gerado carrega o workflow (arrastar de volta abre).

**Anti-padrões**:
- Editar imagem grande sem máscara (perde resolução via get image size → 1MP).
- Máscara com opacity baixa (geração transparente).
- Usar Extend for out painting esperando borda preta (faz stretch).
- Esperar preservação 100% do centro no outpainting (desafio aberto).
