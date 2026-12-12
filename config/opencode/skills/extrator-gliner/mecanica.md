# Mecânica de ignição — extrator-gliner

## Onboarding mínimo

```bash
pip install "gliner2[local]"
python3 -c "from gliner2 import AutoExtractor; \
m = AutoExtractor.from_pretrained('fastino/gliner2.5-multi-v1'); \
print(m.extract_entities('Tim Cook anunciou o iPhone 15 em Cupertino.',\
 ['pessoa','produto','local'], include_confidence=True))"
```
Dependências: Python ≥3.10; torch; nenhuma chave/API externa; pesos baixados do HF Hub sob demanda.

## Rotas de uso

1. **CLI curto** (smoke): linha acima.
2. **Lib interna**: import direto nas skills (bibliotecario/secretario/aprendiz).
3. **Servidor** (opcional, infra): FastAPI `/extract` (text+labels → entities) — mesma camada do
   exemplo do paste original; rodar COMO SERVIÇO LOCAL, nunca exposto.

## Long docs (janela >4096 tokens de encoder)

`extract_entities_long(text, labels, chunk_size=384, chunk_overlap=64)` — overlapping-chunk + remap
de offsets globais; `overlap_policy em {allow, nested, flat, longest}` controla spans cruzados.

## Gates de qualidade

- Extrair com `include_spans=True` e VALIDAR: `text[s:e] == span.text` para todo item.
- Confiar só com threshold >0.5 quando o domínio não foi visto (defaults do checkpoint).
- Rodar crivo A/B do domínio antes de autoplay (R103) — entidades médicas ≠ jurídicas.
- PII flow SEMPRE antes de LLM externo (privacidade R-linha de defesa).

## Falha conhecida absorvida do paste original

- O paste afirmava binário Go/ONNX; não verificado — NÃO documentado como rota aqui. Rota Python
  pinada é a única fonte aprovada nesta skill.
