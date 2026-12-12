---
setor: skills
tipo: conceito
data: 2026-09-22
---

# Conceito: Treinar LoRA (AI-Toolkit)

**Proteína lógica**: fine-tuning de LoRA por dataset de imagens + caption com token
único; config rank/passos/quantização; save intermediário anti-overcooked; integração
no ComfyUI via LoraLoaderModelOnly.

**Invariantes**:
1. AI-Toolkit lê diffusers, NÃO safetensors (modelos base duplicados em 2 formatos).
2. Token único inventado no caption — nome comum confunde com pessoas famosas.
3. Caption descreve só o que MUDA; características fixas ficam de fora.
4. Treino sempre no modelo BASE (destilado não treina).
5. 100 passos por imagem do dataset (regra prática para personagem).
6. Save intermediário a cada 250-500 passos — proteção contra overcooked.

**Anti-padrões**:
- Descrever características fixas da pessoa no caption.
- Treinar em cima do destilado.
- Sem save intermediário (overcooked irreversível sem re-treinar).
- Nome comum como token (colisão com pessoas famosas).
