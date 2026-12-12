---
setor: skills
tipo: conceito
data: 2026-09-22
---

# Conceito: ControlNet no ComfyUI

**Proteína lógica**: controle de geração por imagem de referência em 3 arquiteturas
(controlnet real com peso / model patch / embutido no modelo), workflow
resize→preprocessor→geração, peso e thresholds como knobs de flexibilidade.

**Invariantes**:
1. ControlNet real = arquivo separado em `controlnet/` + peso ajustável — o único que
   segue poses difíceis com confiabilidade.
2. Model patch (Z-Image) = imita controlnet, carrega via ModelPatchLoader — qualidade menor.
3. Embutido (Flux 2 Kontext) = sem arquivo, sem peso — mais fraco para poses difíceis.
4. Resize para 1.6MP antes do preprocessor (tamanho de treino — resoluções discrepantes
   fazem o modelo se perder).
5. Peso menor = mais liberdade; threshold maior = menos detalhes capturados.

**Anti-padrões**:
- Usar controlnet sem resize (resolução discrepante do treino).
- Termos conflitantes no prompt (token bleeding).
- Comparar arquiteturas sem seed lock.
- Esperar que Flux 2 Kontext siga poses complexas (falha estrutural).
