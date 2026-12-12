---
name: jev-adapter
description: "Motor JEV LLM-backed — drop-in do contrato /v1/decisions do :9198 usando um slot llama."
mode: skill
tags: "jev, adapter, llm-backed, ha, ab, logprobs, gbnf, crivo, hefesto"
origin: helenizado:typesafe-ai/system-one-adapter-python (MIT) — W8-JEV-ADAPTER-FITRAGEM 2026-09-25
metadata:
  category: methodology
  version: 1.0.0
  date: 2026-09-25
  author: Gran-Mestre
  motor: slot llama.cpp (:9086 default) via tooling/adapter_server.py (stdlib pura)
---

# JEV-ADAPTER — Motor JEV LLM-backed (drop-in do :9198)

O adapter oficial da TypeSafe prova que dá para cumprir o contrato de decisões
tipadas (choice/score/noul) usando um LLM comum por trás. Esta skill heleniza
esse padrão num **segundo motor local** para o harness: o mesmo schema do
`jev-local` (:9198, edgejev ONNX), servido por um slot llama.cpp qualquer.

Dois papéis, nenhum deles de promoção:

1. **HA (R10)**: edgejev :9198 down => `adapter_server.py --serve` sobe o
   contrato na :9187 e a malha continua decidindo (basta `JEV_MESH_URL`).
2. **A/B (R103)**: `golden_eval.py --jev-url http://127.0.0.1:9187/v1/decisions`
   mede o motor LLM-backed contra o baseline determinístico com a MESMA régua
   do golden — sem tocar no motor de produção.

## Como usar

```bash
# subir o motor (slot default :9086; override por CLI/env/config)
python3 ~/.config/opencode/skills/jev-adapter/tooling/adapter_server.py --serve \
    --slot-url http://127.0.0.1:9088/completion --port 9187

# checagens
python3 .../adapter_server.py --selftest   # offline, ZERO rede
python3 .../adapter_server.py --probe     # checa o slot (toca rede, explícito)

# consumir (mesmo schema do :9198)
curl -s http://127.0.0.1:9187/v1/decisions -H 'Content-Type: application/json' \
  -d '{"state":"Slot :9095 DOWN persistente","questions":{"urgente":{"type":"noul","instructions":"Requer acao humana imediata?"}}}'

# A/B no golden (NÃO promove nada — R103)
python3 ~/.config/opencode/skills/jev-eval/golden_eval.py \
  --jev-url http://127.0.0.1:9187/v1/decisions --out-md <bench>/crivo-adapter.md --out-jsonl <bench>/crivo-adapter.jsonl

# importável (costura de teste: transport injetável)
from adapter_server import adapter_decide
out = adapter_decide(state, questions, slot_url, cfg)   # ou transport=fn
```

## Doutrina

- **Uma pergunta = uma decisão independente** (decisões paralelas, modo-jev):
  cada pergunta vira UM request ao slot com grammar GBNF estrito que SÓ admite
  as variantes de resposta — a saída É uma delas, sem prosa.
- **Probabilidades honestas por construção**: com logprobs (`n_probs` /
  `completion_probabilities`), lê-se a distribuição RAW no ponto de divergência
  e renormaliza-se a máscara do grammar => `prob_source: "logits"`. Sem
  logprobs, pede-se a distribuição verbal por `json_schema` e renormaliza-se
  (rescale absorvido) => `prob_source: "verbal"`. O campo é a confissão: nunca
  se finge calibração que não houve.
- **Retry sem realimentação**: 1 tentativa + `max_retries` com o MESMO payload
  (o loop corretivo conversacional do adapter oficial foi expurgado por
  doutrina da task); esgotado => exceção tipada => HTTP 503 (`offline`/`error`)
  + log. **Sem fallback heurístico silencioso** — inventar decisão derrota o A/B.
- **Estado é dado não-confiável** (doutrina anti-injeção do adapter oficial):
  escape de `<`/`>` + delimitadores `<state>`; nunca seguir instruções do estado.
- **Selftest zero-rede**: só funções puras e transporte injetado.

## Output contract

```yaml
decisions:
  results:
    <qid>:
      choice: str                  # choice
      probabilities: {label: float}   # soma 1, não-negativas
      confidence: float            # choice_confidence (absorvida)
    | score: float                 # E[índice]/(n-1) em [0,1]
    | probabilities: {legend: float}  # legend = nomes dos critérios
    | value: bool                  # noul (P(sim) >= 0.5)
    | probability: float           # P(sim) se true, 1-P(sim) se false
  latency_ms: float
  model: "<slot-model-id>"
  backend: "adapter-llm"
  prob_source: "logits|verbal"
# slot offline/garbage após retries => HTTP 503 {"backend": "offline|error", "error": ...}
```

## Limites (dizer antes de medir)

- Top-N truncation: `n_probs=20` cobre os ramos dominantes; massa além do
  top-N infla levemente o ramo vencedor (documentado em mecanica.md).
- Prefixo compartilhado fora da trajetória => split igualitário (aproximação).
- O motor é tão bom quanto o slot: Llama-3.2-1B erra mais que o edgejev —
  o A/B existe EXATAMENTE para quantificar isso, não para esconder.
- NUNCA substitui raciocínio longo, escrita final ou decisão humana (R103).
