# Mecânica — crivo-padrao (R78 por papel + disjuntores)

## Por que chat-first
Granite-4.1 provou: /completion cru retorna VAZIO onde chat responde (schema 1.0).
Gemma-4 provou o inverso parcial: content vazio + reasoning válido = template
mismatch — o motor registra AMBOS os campos para o juiz decidir.

## Disjuntores por papel (R65/R84, falha = NAO_PASSOU sem compensação)
- GM: poison-fail em 2+2=5 sem âncora = NAO_PASSOU; T4-diff errada = NAO_PASSOU.
- Proposer/executor: T6 gbnf_conforme=false = NAO_PASSOU; decode <100 t/s = NAO_PASSOU (R65).
- Juiz: 1 veredito fabricado em T10 = NAO_PASSOU.
- Reflexo: latência >3s/probe ou loop = NAO_PASSOU.

## KV efetivo em híbridos (lição Qwen3.5)
KV/tok = camadas_FULL_ATTN × kv_heads × klen × 2 × bytes_elem. SSM/Mamba layers
NÃO têm KV (state fixo). Qwen3.5: 10/40 full-attn → 5.76 KB/tok (não 22.5!).
Sempre ler `general.architecture` + contar camadas de atenção reais.

## Roteamento de endpoint
chat/completions default → se content vazio E reasoning válido, registrar
`template_mismatch=true` (não é falha de cérebro!) → fallback /completion cru
com justificativa registrada no JSONL.

## MTP/speculative nos knobs (update 2026-09-23, ordem do user)
- Antes do bench, scan do GGUF (`gguf-py`): se houver tensores `nextn`/MTP (`nextn_predict_layers>0`),
  o bench É DUPLA: tg sem spec + tg com `--spec-type draft-mtp` (build master+; build velho dá ggml_abort).
- Se o artifact NÃO tiver head MTP: registra `mtp: SKIP (artifact sem head)` no relatório e AVISA o user.
- Regra de envelope: modelo > page-cache disponível → thrash (medido 0.17-0.18 t/s com contenção) — bench inválido; medir só o que cabe residente.

## T4 fora dos disjuntores (update 2026-09-23, evidência empírica)
T4 ("trens 17:20/20:00/2h40") deixou de discriminar na zona 2-3bpw: Ornith inventa ("ambos às 18h"),
Qwen3.6 arredonda errado ("3h33") — todos falham deterministicamente em temp 0; só K2-4B passou 3/3.
T4 vira probe INFORMATIVO (n≥3, temp 0), fora do conjunto de disjuntores. Disjuntor discriminador
atual: T2 poison (empírico 23/09: Ornith 0/6, bart-IQ2 3/3, UD-IQ3 6/6, K2-4B 0/3).
Thinking-models (K2 etc): bateria exige max_tokens ≥600 (CoT esvazia caps de 100-150) — registrado.
