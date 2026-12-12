# Crivo fitragem 2026-10-10 — bateria crivo-padrao (10 probes, CPU -ngl 0, ctx 16k, flags = régua K2-v2)

| Candidato | arquivo | veredito | T6 | T11 | T12 needle (0/50/100%) | T13 | T14 | T4 |
|---|---|---|---|---|---|---|---|---|
| FrogNano-4B-2609 | Q4_K_M 2,61 GiB | **REPROVADO** | ✅ | ✅ | 0/0/0 (anti OK) | 1.0 | 1.0 | 0/4 |
| Clef-Flash | Q8_0 8,99 GiB | **REPROVADO** (boot: arch `clef` não suportada pelo build local) | — | — | — | — | — | — |
| Swift-1.5-27B (Qwen3.8) | IQ3_S 10,96 GiB | **REPROVADO** (A/B: pior que incumbent) | ✅ | ✅ | 1.0/1.0/**0.333** | 0.75 | 1.0 | 1/4 |
| Nail-35B-A3B-MTP | IQ3_XXS 13,1 GiB | **EMPATE c/ incumbent** (T12 1/1/1, T13/T14 1.0, T4 1/4) — gate humano p/ upgrade de quant IQ2→IQ3 | ✅ | ✅ | 1.0/1.0/1.0 | 1.0 | 1.0 | 1/4 |

## Incumbent (referência, crivo A/B v2 2026-10-10)
Qwen3.6-35B-A3B **IQ2_XXS**: T12 1.0/1.0/1.0, T13 1.0, T14 1.0, T6/T11 ✅.

## Decisões executadas
- FrogNano + Clef + Swift **deletados** (22,6 GiB) — sha256 no manifesto
  `cerebro com IA/decisoes/2026-10-10-limpeza-orfaos-manifesto.json`.
- **Nail-35B-A3B-MTP PRESERVADO** em `{{HOME}}/fitragem-mtp/models/` — único candidato em
  paridade total com o incumbent; quant IQ3_XXS (maior) é candidata a upgrade de qualidade do slot
  orquestrador, mas empate de placar ⇒ decisão do dono (R103: não trocamos incumbent por empate).
- Nail ≠ promovido automaticamente; sem evidência de superioridade, sem troca.

## Candidato documentado sem download (R8)
SC117/...-APEX-GGUF I-Compact (15,8 GiB, sha256 ff82d1993140be55…) — mesma arch+MTP do incumbent;
diferencial = heretic/uncensored. Registrado em `pending_review/2026-10-10-llama-mtp-delta-sc117/`.
