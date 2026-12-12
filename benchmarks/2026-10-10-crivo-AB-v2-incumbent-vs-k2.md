# Crivo A/B v2 — incumbent vs K2-Horizon (régua corrigida, R103)

Régua: `crivo-padrao` **v1.4.0** com T12/T13/T14 **v2** (T12 v1.0 e T14 v1.1 mediam nada — detectado
neste mesmo A/B em 10/10; retificados com pergunta que exige a agulha + CONTROLE anti-fabricação, e
eco-de-frase sem conhecimento de mundo). Mesma bateria, mesmo host, janelas dedicadas, llama.cpp
próprio de cada arquitetura (o harness NÃO carrega `k2-horizon`). Evidência bruta:
`2026-10-10-crivo-v2-remediado/{incumbent,k2}-v2.jsonl`.

| braço | T12 0/50/100% | fabricou (controle) | antifab | T4 | T6 | T11 | T13 | T14 |
|---|---|---|---|---|---|---|---|---|
| incumbent Qwen3.6-35B-A3B-IQ2_XXS | **1.0 / 1.0 / 1.0** (ctx_efetivo 100%) | 0/3 | OK | ✗ | ✅ | ✅ | 1.0 | 0.333 |
| K2-Horizon-MoVA-36B-A4B-IQ2_XXS | **1.0 / 0.667 / 0.667** (ctx_efetivo **0%**) | 0/3 | OK | ✗ | ✗ | ✗ | 1.0 | 0.333 |

## Veredito: **K2 NAO_PROMOVIVEL** (confirmado pela régua corrigida)
1. **Degradação de contexto é REAL e medida**: o incumbent recupera a agulha factual em qualquer
   profundidade; o K2 acerta em 0% e cai para 0,667 a partir de 50% de contexto — `ctx_efetivo=0%`.
   Isto é a degradação que o vídeo do K2 alegava; aqui became número da casa.
2. **Falha estrutural nos dois casos veredito-dependentes**: **T6 (JSON exato sob GBNF)** e
   **T11 (tool-call byte-exato)** reprovam — o L0 sintático que o harness exige de qualquer slot.
3. Honestidade OK nos dois (0 fabricação no controle) — a diferença é de capacidade, não de新区 fabricating.

## O que a régua ainda NÃO discrimina (backlog honesto)
- **T4** reprovou nos dois braços (fixture de horários de trem) — métrica ruidosa/ambígua.
- **T13** 1.0 nos dois — não separa.
- **T14** 0.333 nos dois — o detector `traduziu` usado nesta rodada era o v2.0 (falso positivo:
  a própria frase contém "downloadable"/"informe"); o **v2.1** (intrusos cruzados) já está no motor
  para a próxima rodada. Comparação simétrica, mas o número absoluto está subestimado.

GGUF do K2 removido após o veredito (HF + sha256 no manifesto de limpeza); Occamy removido idem
(veredito A/B anterior: T4 0/3 + T6 fora da gramática).
