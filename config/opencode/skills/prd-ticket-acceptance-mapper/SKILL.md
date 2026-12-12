---
name: prd-ticket-acceptance-mapper
description: "Matriz deterministica ticket<->criterio de aceitacao do PRD (FORJA hefesto-mix 2."
version: 1.0.0
date: 2026-09-30
origin: "FORJA hefesto-mix 2026-09-30 (task prd-ticket-acceptance-mapper); fontes /tmp/opencode/hefesto-mix-2026-09-30/deltas/c-meth.json (5 deltas) + transcricao alpdj8zvtnE.txt"
category: planning
mode: skill
tags: [prd, ticket, acceptance-criteria, matriz-cobertura, 1-ticket-1-pr, planejador-f23, deterministico, r28, fail-closed]
metadata:
  quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
  depends_on: []
  ui: N/A (sexteto dispensado — skill CLI sem interface; conceito.md N/A por nao haver superficie visual)
---

# prd-ticket-acceptance-mapper — matriz ticket↔critério de aceitação

Fecha o GAP `c-meth gap_proposals[0]` (2026-09-30): o catálogo TEM
onp-spec-driven/spec-kit/openspec/bmad-method (loop spec-driven, change folders,
agile), mas NENHUM cobre a **matriz ticket↔critério-de-aceite como artefato
obrigatório** entre spec e execução (delta `2026-09-30-cmeth-ticket-criterio-map`
[L-e]: *"cada ticket consegue mapear para um critério de aceite específico,
validando sempre de olho no PRD"* — alpdj8zvtnE [436.64–446.64]).

Doutrina do vídeo (método PRD-enxuto): PRD pequeno e humano → 4 seções fixas
(problema, solução/user-stories, constraints inegociáveis, critérios em checkbox)
→ tickets, **1-ticket-1-PR isolado** (revisão por fatia, nunca 127 arquivos)
→ cada ticket aponta para critério específico → régua quando-usar-SDD por risco.

## Nomenclatura fixa (contrato de marcadores)

| Token | Regex | Exemplo |
|---|---|---|
| Critério | `AC\s*[#- ]?\s*n` (case-insensitive) | `AC-1`, `AC #2`, `[AC-3]` |
| Ticket | `\bT\s*-\s*n` (case-insensitive) | `T-1`, `[T-2]` |
| Mapeamento | linha com ≥1 ticket **E** ≥1 critério vincula todos↔todos | `T-1 cobre AC-1, AC-2`, `\| T-1 \| AC-1 \|` |

**Fail-closed:** PRD sem nenhum marcador claro (zero `AC-n` e zero `T-n`) ⇒
`GAP` exit 2, motivo `sem marcadores nomenclatura fixa`. A skill NUNCA inventa
matriz por similaridade semântica — **parsing determinístico, NÃO LLM**.

## Uso

```bash
mecanica.py --prd <arquivo.md>   # parseia PRD, imprime matriz JSON em stdout
mecanica.py --smoke              # fixture embutida (cobertura total, exit 0)
```

## Saída (casa 100% com `schema.gbnf`)

```json
{
  "veredito": "OK | GAP",
  "motivo": "<cobertura total | criterio sem ticket | ticket sem criterio | sem marcadores...>",
  "criterios": ["AC-1", "AC-2"],
  "tickets": ["T-1", "T-2"],
  "matriz": [{"ticket": "T-1", "criterios": ["AC-1"]}],
  "criterio_sem_ticket": [],
  "ticket_sem_criterio": []
}
```

| Exit | Significado | Consumidor (planejador-f23) |
|---|---|---|
| `0` | cobertura total | libera fila 1-ticket-1-PR |
| `2` | invariante quebrado (órfãos ou sem marcadores) | re-quebra antes de executar |
| `3` | JSON inválido (self-check) | bug interno, escalar |

## Regra de consumo (para planejador-f23 F2/F3)

> **Todo critério tem ticket ⇒ ticket tem teste cobrindo critério.**
> Ticket sem critério mapeado **não entra** na fila de execução.
> Critério sem ticket **volta** para re-quebra. PR fora da fatia (mistura
> critérios de tickets distintos) volta para re-quebra antes de executar.
