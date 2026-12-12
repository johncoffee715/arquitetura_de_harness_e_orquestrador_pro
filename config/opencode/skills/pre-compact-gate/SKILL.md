---
name: pre-compact-gate
tags: "contexto, compactacao, gate, deterministico, decision-log, plugin"
description: "Gate pre-compactacao: classifica cada bloco do contexto (manter|preservar-blocos."
---

# Pre-Compact Gate

Helenizado do delta `2026-09-30-cjev-compactacao-classificada` (fonte: vídeo
wCrJFltsIbg — "o Jav selecione o que vai ser guardado no contexto").

## Propósito

Interceptar a montagem do contexto **antes** da compactação nativa e decidir
BLOCO A BLOCO o que preservar, com log determinístico auditável.

## Por que plugin TS e não hook python

O `opencode.jsonc` observado expõe em `hooks` SOMENTE `session.start` e
`task.finish`. Não existe hook pre-compact exposto; hook python fora dessas
keys seria esquema inválido. O ponto real de intercepção é o hook de plugin
V2 `ctx.session.hook("context")` sobre `event.messages` (prova viva:
`plugins/context-bm25.ts`). Grant respeitado: `opencode.jsonc` NÃO tocado.

## Como usar (fora do autoload por desenho)

1. Ativar explicitamente: `PRE_COMPACT_GATE=1` (inerte por padrão, PoLP).
2. Opcional: `PRE_COMPACT_GATE_BUDGET=40`, `PRE_COMPACT_GATE_TAIL=8`.
3. Auditoria: `state/watcher/pre-compact-gate.jsonl` (1 linha por bloco +
   1 linha-resumo por invocação).
4. Esta skill NÃO entra no bloco `skills` do `opencode.jsonc`
   (biblioteca fora do autoload — ativação só via env).

## Features 2026-10-01 (deltas Hermes — cada uma atrás da própria flag)

Todas **inertes por padrão**: `PRE_COMPACT_GATE=1` segue o único gatilho
mestre; sem a env da feature, o caminho é o lote original byte-compatível.

| Flag | O que liga |
|---|---|
| `PRE_COMPACT_MICRO_COMPACTION=1` | absorção **incremental**: 1 batch pequeno/turno (`PRE_COMPACT_MICRO_BATCH`, default 3) em vez do frio inteiro — custo amortizado; cursor recuperável por **scan do último marker no próprio JSONL** (marker guarda cursor+fp do próximo candidato; fp = hash do conteúdo, sobrevive ao shift de índice); telemetria `occupancy_pct` (proxy `msgs/orçamento`, `occupancy_basis` declarado) |
| `PRE_COMPACT_COOLDOWN=1` | cooldown **anti-reativação** de falha de resumo: escada `60s → 300s → 900s` (`COOLDOWN_LADDER_S`), persistido por marker no JSONL (restart-safe); falha recente ⇒ log `cooldown-ativo` e o turno não re-classifica; **sucesso zera a escada** |
| `PRE_COMPACT_PRUNE=1` | fase 1 **barata sem LLM**: payload de tool >200 chars vira stub de 1 linha **antes** da classificação; parte estruturada de tool nunca é mutada (schema não é nosso — só loga `prune-pulado-shape-estruturado`) |
| `PRE_COMPACT_PROTECT_SOURCE=1` | assimetria fonte vs derivado: `user` (e `system` fora do head) **nunca** compactados — razão `fonte-intocavel-<role>`; head system e cauda quente já são intocáveis por construção (independe da flag) |

Seams de teste (não mudam comportamento): `PRE_COMPACT_GATE_AUDIT` (arquivo
de auditoria) e `PRE_COMPACT_NOW_MS` (timestamp sintético p/ provar a escada).

Shape público inalterado: decisões `manter|preservar-blocos-chave|descartar`,
log bloco-a-bloco + 1 linha `resumo-invocacao` por invocação. Campos novos são
**aditivos**: `fase`, `cursor`, `fp`, `occupancy_pct`, `occupancy_basis`,
`cooldown_s`, `consecutive`, `restante_s`. Nenhuma dependência nova.

Fixture de teste (Deno): `/tmp/opencode/pcg-test/test.ts` — 5 baterias
(A default 45→39 inerte · B micro+cursor por scan · C protect · D prune ·
E cooldown 60/300/900 com timestamps sintéticos).

## Contrato de decisão

- Tipo: `manter | preservar-blocos-chave | descartar` + `score` + `razao`.
- Limiar no código: `SCORE_KEEP = 50` (sem gate humano).
- Fail-safe: dúvida ⇒ manter; piso nunca esvazia o frio.
- Fail-open: erro ⇒ contexto intacto + linha `gate-error`.

## Fonte

- Delta: `/tmp/opencode/hefesto-mix-2026-09-30/deltas/c-jev.json` (locked)
- Executável: `plugins/pre-compact-gate.ts`
- Build: `skills/pre-compact-gate/build.md`
