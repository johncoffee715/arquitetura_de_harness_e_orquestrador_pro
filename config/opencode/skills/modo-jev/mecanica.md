# Mecânica de ignição — modo-jev

## Pipeline operacional (pseudo-contrato)

```
INPUT:  { instructions, schema: {field: [opções]}, context: texto }
1. Tokenize cada linha `<field>: <option>` completa; ache o índice onde divergem.
2. Monta prompt único: instruções+schema (prefixo KV) + todas as linhas `<field>:` em batch.
3. Forward ÚNICO; lê logits na posição de divergência de cada campo.
4. Softmax restrito às opções → (value, confidence) por campo.
OUTPUT: {field: {value, confidence}}  — JSON montado pelo MOTOR, não pelo LLM.
```

## Ponto de divergência (armadilha #1 do fork original)

- ERRADO: cortar após `": "` (dois-pontos+espaço) e pontuar `true`.
- CERTO: tokenizar o par completo `campo:valor` e cortar no token onde as opções DIVERGEM de fato
  (ex.: "muito negativo" vs "muito positivo" divergem só no 2º token — ler ali).

## Checagens obrigatórias antes de adotar um modelo no slot

1. Arquitetura pura-attention? (híbrida recorrente → batch quebra em runs; latência sobe)
2. Pesos cabem na VRAM do slot? (MoE em RAM: batch >~30 força cópia PCIe ~12GB — cliff)
3. t/s medido no tamanho de batch REAL (bench sintético de 1000 tokens não descreve batch pequeno)
4. Crivo R103 A/B: modo-jev vs JSON-generativo no MESMO hardware, latência e acurácia.

## Integrações

- roteador-hibrido (L0 → decisão); extrator-gliner (contexto enriquecido); jev-eval (done-gate).
- Gate de escalação: confiança < threshold → System-2 (LLM denso:9088/:9090...).

## Status: CONCEITO validado por evidência de vídeo (Codacus 2026-09-21); implementação do harness
##   pendente (fork llama.cpp parallel-decision NÃO verificado — só padrão absorvido, R74).
