# JEV-ADAPTER — Mecânica (motor)

`tooling/adapter_server.py` (stdlib pura: json, math, urllib, http.server,
threading, logging, argparse) + `tooling/adapter.json` (config).

## Fluxo de uma decisão

```
POST /v1/decisions {state, questions}
  └─ adapter_decide(state, questions, slot_url, cfg, transport=None)
       └─ para CADA pergunta (decisões paralelas, modo-jev):
            1. grammar GBNF estrito (R81/R82) com as variantes de resposta
               (com e sem espaço: " faq" | "faq" | ...) — alinha o grammar
               aos tokens NATURAIS do modelo pós "Answer:"; sem isso a
               distribuição RAW quase não contém tokens permitidos.
            2. POST <slot>/completion {prompt, n_predict, temperature=0.0,
               grammar, n_probs} — n_predict = calc_max_tokens(variants)
               = max(4, len(label_mais_longo)//2 + 3)  [calculado do schema]
            3. valida: content casa com UMA variante (senão SlotGarbageError
               → retry mesmo payload)
            4. probabilidades:
               a. slot devolve completion_probabilities → WALK modo-jev
                  (logits) → prob_source="logits"
               b. slot NÃO devolve → request verbal com json_schema
                  {label: number ∈ [0,1]} → rescale → prob_source="verbal"
            5. monta o resultado por primitiva (contrato :9198)
```

## Walk modo-jev (leitura de logits no ponto de divergência)

llama.cpp devolve `completion_probabilities[i] = {token, logprob,
top_logprobs[N]}` — distribuição **RAW, não mascarada pelo grammar**. A máscara
é reconstruída por consistência de prefixo:

1. **Posição 0** (primeiro token da resposta): cada token `t` do top-N credita
   o candidato `c` se `c.startswith(t)` e nenhum outro candidato também
   (token consistente com NINGUÉM é ilegal — fica fora da soma; é isso que
   reconstrói a máscara, ex.: `' não'` não casa com `notificar`).
2. **Prefixo compartilhado** (`t` prefixo de ≥2 candidatos):
   - se `t` é o token ATUAL → recursão de 1 nível: a posição 1 (condicionada
     ao `t` real) divide o grupo; subgrupos ainda ambíguos → split igual.
   - se `t` NÃO é o atual → split igualitário (fora da trajetória não existe
     leitura condicional — aproximação documentada, rara na prática).
3. **Renormalização da máscara**: `P(c) = massa(c) / Σ massa` — equivale à
   distribuição pós-máscara do sampler (a massa ilegal some do denominador).
4. Variantes fundem-se por label (`" faq"` + `"faq"` → `faq`).

Truncamento do top-N (`n_probs=20`): massa além do top-N infla levemente o
ramo vencedor (o complemento). Com labels curtos da malha o efeito é <1e-3.

## Fórmulas por primitiva (contrato :9198)

| Primitiva | choice | score | noul |
|---|---|---|---|
| discreto | variante casada pelo grammar | índice `i` (0..n-1) | `true`/`false` |
| probabilities | `{label: P}` soma 1 | `{legend[i]: P}` soma 1 | `P(sim)` |
| valor | `choice` | `E[idx]/(n-1)` ∈ [0,1] | `value = P(sim) ≥ 0.5` |
| confidence | `choice_confidence` | `score_confidence` | `choice_confidence([P,1-P])` |
| noul extra | — | — | `probability = P se true senão 1-P` |

- `choice_confidence(p) = (max − 1/n)/(1 − 1/n)` (pico escalado; 1 opção → 1.0)
- `score_confidence(p) = max(0, 1 − MAD_mode/MAD_uniforme)` (concentração)
- zero-total → uniforme (doutrina absorvida) em qualquer renormalização
- **sem arredondamento** de probabilities/confidence: o adapter é instrumento
  de medida (Brier/ECE do golden); quantizar degradaria a calibração.
  Exceções: `score` (4 casas, compat produção) e `latency_ms` (1 casa).

## Config (`tooling/adapter.json`, defaults < arquivo < cfg < env)

| chave | default | env | efeito |
|---|---|---|---|
| slot_url | `http://127.0.0.1:9086/completion` | `JEV_ADAPTER_SLOT_URL` | POST alvo do slot llama.cpp |
| host / port | `127.0.0.1` / `9187` | `JEV_ADAPTER_HOST/PORT` | onde o servidor ouve |
| temperature | `0.0` | `JEV_ADAPTER_TEMPERATURE` | greedy determinístico |
| timeout_s | `20` | `JEV_ADAPTER_TIMEOUT_S` | por request ao slot |
| max_retries | `3` | `JEV_ADAPTER_MAX_RETRIES` | retries APÓS a 1ª tentativa (total = 1+3 = 4; semântica oficial `budget+1`) |
| logprobs_requested | `true` | `JEV_ADAPTER_LOGPROBS` | pede `n_probs`; false → verbal direto |
| n_probs | `20` | `JEV_ADAPTER_N_PROBS` | top-N logprobs por posição |

## Falhas (exceção + fallback; nunca traceback ao cliente)

| evento | exceção | HTTP | corpo |
|---|---|---|---|
| refused/timeout/HTTP≠200 | `SlotOfflineError` | 503 | `{"backend":"offline","error":...}` + log WARNING |
| enum/schema/alcance violado (após 4 tentativas) | `SlotGarbageError` | 503 | `{"backend":"error","error":...}` + log WARNING |
| questions/state inválidos | `ValueError` | 400 | `{"error":...}` |

Sem fallback heurístico: inventar decisão derrotaria o A/B (R103). O
consumidor decide (mesh trata offline como `decisao:null`; golden fail-closed).

## Endpoints

- `POST /v1/decisions` — contrato idêntico ao :9198 (mesmos campos).
- `GET /health` — `{"status":"ok","backend":"adapter-llm","model",...,
  "slot_online":<probe em cache TTL 30s, timeout 1s>}` (o /health nunca trava).
- `GET /` — cartão do motor.

## Verificação

```bash
python3 -m pytest tests/test_jev_adapter.py -q          # 16 testes (RED-first)
python3 .../adapter_server.py --selftest                # 9 checks, zero rede
python3 .../adapter_server.py --probe                  # rede explícita
python3 .../adapter_server.py --serve --port 9187 --slot-url http://127.0.0.1:9088/completion
```
