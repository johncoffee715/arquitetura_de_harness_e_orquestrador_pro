---
name: gauntlet-loop
description: "Refatorar Dev Loop → Grafo em Diamante (Gauntlet Loop) com 6 fases."
author: "local-forge/proposer"
category: "dev-loop"
version: "1.0"
date: 2026-09-30
tags: ["dev-loop", "gauntlet", "diamante", "dev-loop-refatoracao"]
---

# Gauntlet Loop - Dev Loop em Diamante

Refatorar o Dev Loop para Grafo em Diamante (Gauntlet Loop) conforme R25, R40, R84, R84 quarteto, Dev Loop N3, Hefesto MIX.

## Objetivo
Implementar o Gauntlet Loop como um loop de desenvolvimento em diamante com 6 fases:
1. Segmentação inicial (bite-sized)
2. Execução paralela dos subtasks
3. Críticos cegos avaliação
4. Refutação incansável (R40) até impressão genuína
5. Loop até impressão genuína
6. Validação final e diagrama diamante

## Contrato de Planejamento v2 (Forja R8 — 2026-09-30)

O diamante ganha portão de entrada e gate de triangulação — trava o "pular direto pro
plano" (fontes: gm-hA_nD-nB3pY D1/D2, gm-yKdyDmUBIt8 D2, gm-LbP1OUCOTZQ D1/D4,
gm-6ZmphgDm5KA D3, gm-_BLcKahtIKA D2):

- **Phase 0 (antes da Segmentação) — Menu arquitetural**: 2-3 abordagens A/B/C com
  prós/contras + **recomendação justificada**; escolha explícita ANTES de redigir o plano.
- **Gate de clareza na entrada**: ambiguidade ⇒ ≤5 perguntas (tool `question` via
  orquestrador); não-respondidas ⇒ `claim_sem_evidencia` no plano — nunca pressuposto invisível.
- **Phase 1 (Segmentação) = artefatos persistidos**: `docs/plans/design.md` +
  `docs/plans/plan.md` com frontmatter `roteador: <papel-executor>` — o documento roteia
  quem executa cada subtask (worker novo lê o header e sabe o modo).
- **F3.5 Triangulação (entre Phase 1 e Phase 2)**: cada subtask ↔ plano ↔ contrato;
  subtask não-rastreada ⇒ veredito tipado `{bloqueia | ajusta+edições | custo_de_atraso}`
  com edição concreta. Gate determinístico: `python3 skills/gran-mestre/contrato_gate.py
  triangula <dir>` (PASSOU_CATEGORICO/NAO_PASSOU, zero LLM).
- **Prompt-rewriter no despacho (Phase 2)**: prompt bruto ⇒ rewriter barato (N1.5/jev)
  adiciona contexto e critério de pronto ANTES de acordar o worker caro.

Fases continuam invocáveis standalone: plano já persistido entra direto na Phase 2
(retomada pós-compactação sem re-planejar).

## Referência
- Path: /dev/loop/diamante/path/SHA (referência de estado)
- Criticador: granite :9088 (granite 9088)
- Onda aninhada: ondas aninhadas (nested waves)

## Diagrama Diamante (no SKILL.md)

```
    [Phase 1: Segmentação]
      ↓
    [Phase 2: Execução paralela]
      ↓
    [Phase 3: Críticos cegos]
      ↓
    [Phase 4: Refutação incansável]
      ↓
    [Phase 5: Loop até impressão genuina]
      ↓
    [Phase 6: Validação final]
```

## Estrutura de arquivos
- conceito.md: 50-100 linhas de conceito (50-100 linhas conforme requisito)
- gabarito.json: esquema JSON válido
- mecanica.md: descrição da mecânica de ignição e fluxo
- mecanica.py: Pydantic model para validação
- schema.gbnf: GBNF para geração restrita
