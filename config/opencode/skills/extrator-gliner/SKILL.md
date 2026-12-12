---
name: extrator-gliner
description: "Extração NER/relações/classificação LOCAL CPU-first via GLiNER2."
origin: >
  hefesto-mix 2026-09-21: vídeo Ray Codes GLiNER 2.5 (youtube.com/watch?v=9cFVkLX69-0) +
  paste de LLM externo verificado contra PyPI/HF (gliner2 2.0.0 Apache-2.0; binário Go/ONNX
  do paste descartado por UNVERIFIED).
mode: skill
tags: [gliner, ner, extracao, cpu-first, apache2, pii, guardrails]
metadata:
  category: runtime
  version: 1.0.0
  date: 2026-09-21
  evidence:
    - "https://pypi.org/project/gliner2/ (2.0.0, 2026-08-24, Apache-2.0)"
    - "vault: aprendizados/2026-09-21-hefesto-mix-jev-gliner25.md"
---

# extrator-gliner — Aresta System-1 de extração estruturada

## Ontologia

GLiNER2.5 = encoder (mDeBERTa-v3-base 287M multilíngue / DeBERTa-v3-base 194M EN) que faz
**named entity recognition, classificação, extração de records JSON e extração de relações num único
forward**. Arquitetura boundary: prevê pares (start, end) esparsos em vez de varrer grade de spans —
escala a spans de qualquer comprimento dentro da janela codificada. O texto de saída é sempre
SUBSTRING DO INPUT (nunca inventado), com confiança — adequado a PII, guardrails e pré-processamento
determinístico.

## Instalação pinada (R76 onboarding, R102 path canônico)

```bash
pip install "gliner2[local]"      # inference local (torch)
# checkpoints (HF Hub, baixados sob demanda):
#   fastino/gliner2.5-multi-v1      # 287M multilíngue (DEFAULT p/ vault PT/EN)
#   fastino/gliner2.5-base-v1       # 194M English (mais leve)
#   fastino/gliner2.5-small-v1      #  74M English edge
#   fastino/gliguard-LLMGuardrails-300M                # guardrails safe/unsafe
#   fastino/gliner2-privacy-filter-PII-multi             # PII 42 tipos multilingual
#   fastino/GLiNER2-Guardrails-PII-Multi                 # guardrails+PII combinado
```

## API essencial (AutoExtractor despacha por arquitetura)

```python
from gliner2 import AutoExtractor
model = AutoExtractor.from_pretrained("fastino/gliner2.5-multi-v1")  # CPU ok

# Entidades (+confiança, +spans)
model.extract_entities(text, ["empresa","pessoa","produto"], include_confidence=True, include_spans=True)

# Classificação (single / multi-label / constrained)
model.classify_text(text, {"sentimento": ["positivo","negativo","neutro"]})

# JSON estruturado (records)
model.extract_json(text, {"produto": ["name::str", "price::str", "cores::list"]})

# Relações (tuplas tipadas)
model.extract_relations(text, ["works_for","located_in"], include_confidence=True)

# Documentos longos (chunks sobrepostos remapeados p/ offsets globais)
model.extract_entities_long(long_text, labels, chunk_size=384, chunk_overlap=64)

# Schema composto multi-task (1 passe)
schema = (model.create_schema()
          .entities(["person","organization"])
          .classification("categoria", ["tec","saude","fin"])
          .relations({"founded":"...","located_in":"..."}))
model.extract(text, schema)
```

## Escolha de checkpoint por papel (R75 categoria)

| Papel | Checkpoint |
|---|---|
| Extração geral vault (PT/EN) | gliner2.5-multi-v1 |
| Edge fast EN | gliner2.5-small-v1 |
| PII (anonimização pré-LLM) | gliner2-privacy-filter-PII-multi |
| Guardrail de prompt/tooling | gliguard-LLMGuardrails-300M |

## Aceleradores (opcionais)

- `quantize=True` (fp16), `compile=True` (torch.compile) no from_pretrained.
- `word_splitter="char"` para idiomas sem espaço (CN); whitespace é o default dos checkpoints.
- FlashDeBERTa em NVIDIA CUDA (pip flashdeberta; map_location="cuda").

## Anti-padrões

- Tratar "extraiu só o que existe" como "classificou certo" — confiança ≠ acurácia; rotular exige
  validação no crivo quando o domínio é novo.
- Usar NER para decisões (isso é modo-jev); usar extração quando a saída deve ser span do texto.
- Substituir LLM de raciocínio; GLiNER é PRÉ-processamento System-1 (R71), não System-2.
- Chunking sem overlap em doc longo (perde entidades no corte; usar `*_long` com overlap ≥64).

## Integrações nativas

- **bibliotecario (R94)**: auto-catalogar notas do vault (pessoas/orgs/conceitos) sem GPU.
- **secretario**: triagem de intent + entidades do pedido antes de despachar.
- **aprendiz**: deltas estruturados (entidades/relações) de vídeos/ebooks ingeridos.
- **visao-guardrail / segurança**: PII-filter antes de mandar para qualquer LLM externo.
- **modo-jev**: GLiNER fornece contexto span-ancorado; modo-jev decide sobre enums em cima.
