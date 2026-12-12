---
name: dev-loop
description: "Loop de desenvolvimento em 3 níveis com escalonamento automático — N1 ReAct (thi."
mode: skill
tags: "dev-loop, react, tdd, spec-driven, escalonamento, maquina-de-estados, deterministico, sem-llm, hefesto-mix"
origin: helenizado:dev-loop (3 níveis de iteração) — forja MIX 2026-09-23
metadata:
  category: methodology
  version: 1.0.0
  date: 2026-09-23
  author: Gran-Mestre
  motor: nenhum no núcleo (determinístico, stdlib pura — json+sys)
---

# DEV-LOOP — 3 Níveis de Iteração

Nunca "tentar de novo" sem estrutura. Todo trabalho de dev roda numa máquina
de estados determinística com **escalonamento automático one-way**:
N1 falha → sobe N2; N2 encontra incerteza → sobe N3 (humano decide).
Nunca desce de nível. Zero LLM no núcleo — a decisão de escalonar é
determinística, auditável e barata.

## Os 3 níveis

| Nível | Nome | Ciclo | Morte |
|---|---|---|---|
| N1 | ReAct | `think → act → observe → (think\|done)` | task commitada |
| N2 | Mini Loop | `setup → [red → green → refactor → commit]* → verify → (done\|red)` | feature mergeada |
| N3 | Human | `human → (resolved\|abandoned)` | decisão humana registrada |

- **N1** para tasks pequenas (1-3 arquivos, 1-3 tool calls): debug rápido,
  ajuste pontual, exploração.
- **N2** para features locais bem definidas: spec de 1-3 sentenças de aceite,
  decomposição em 3-5 tasks atômicas, TDD obrigatório.
- **N3** para o que a máquina não decide: arquitetura, escopo, prioridade.

## Escalonamento (gates categóricos)

- **N1→N2**: 3 falhas consecutivas · task cresceu acima de 3 arquivos ·
  rollback · sem hipótese clara.
- **N2→N3**: spec mudou · 2 ciclos TDD sem completar · rollback ·
  incerteza arquitetural.
- Cada escalonamento vira registro auditável
  `{from, to, reason, step}` no snapshot — nada acontece em sombra.

## TDD obrigatório (N2)

`red` (teste falhando) vem ANTES de `green` (mínimo para passar);
`commit` só com teste verde. Spec fora de 1-3 sentenças e decomposição fora
de 3-5 tasks são rejeitadas na entrada (`SpecError`/`TaskDecompositionError`).

## Limites (circuit breaker R18)

| Limite | Valor | Gate |
|---|---|---|
| `MAX_CONSECUTIVE_FAILURES` | 3 | N1→N2 |
| `MAX_FILES_N1` | 3 | N1→N2 |
| `MAX_TDD_CYCLES` | 2 | N2→N3 |
| `MIN_TASKS`/`MAX_TASKS` | 3/5 | decomposição |
| `MAX_STEPS` | 64 | anti-hang: bloqueia (`LoopLimitError`) |

Counters (`steps`, `consecutive_failures`, `files_touched`, `tdd_cycles`,
`task_index`, `tasks_total`) nunca resetam para postergar escalonamento.

## Uso

```bash
# Demo determinística (N1 caminho feliz) — saída é o contrato snapshot
python3 skills/dev-loop/mecanica.py feature-x
```

```python
import sys; sys.path.insert(0, "skills/dev-loop")
from mecanica import DevLoop

loop = DevLoop("feature-x")            # N1/think
loop.think("hipótese: ajuste pontual resolve")
loop.act(files=1)
loop.observe(True)                      # -> done, exit ok

loop = DevLoop("feature-y", level=2)    # entra direto no Mini Loop
loop.setup("Feature com aceite claro.", ["task 1", "task 2", "task 3"])
for _ in range(3):
    loop.red(); loop.green(); loop.refactor(); loop.commit()
loop.verify(True)                       # -> done
print(loop.to_json())                   # snapshot auditável
```

## Output contract

```yaml
dev_loop:
  skill: "dev-loop"            # fixa
  slug: "feature-x"
  level: 1|2|3
  state: think|act|observe|done|setup|red|green|refactor|commit|verify|human|resolved|abandoned
  status: running|done|blocked
  counters: {steps, consecutive_failures, files_touched, tdd_cycles, task_index, tasks_total}
  escalations: [{from, to, reason, step}]
  exit_status: running|ok|failed   # ok=done/resolved; failed=blocked/abandoned
```

Barreira física: `schema.gbnf` (R85) trava a forma exata do snapshot;
`gabarito.json` é o contrato legível (níveis, limites, permissões, reasons
canônicos de escalonamento).

## Integração — Hefesto MIX e Gran-Mestre

- **Hefesto (R74)**: a Forja (fase 4) executa tasks TDD dentro de N2; specs
  produzidas na Decomposição/Helenização alimentam `setup()`. O dev-loop é o
  loop de execução padrão das ondas do MIX.
- **Gran-Mestre**: task packets (W1, W2, …) mapeiam 1:1 para as tasks atômicas
  do N2; o `exit_status` do snapshot alimenta o contrato de retorno do
  orquestrador; `escalations` é a evidência de por que o trabalho subiu de nível.
- **Watchdog/guard (R9, R18)**: `steps` e `consecutive_failures` são o sinal
  anti-stall; `MAX_STEPS` é o circuit breaker que bloqueia em vez de pendurar.
- **jev-mesh**: opcional — o núcleo NÃO consulta malha nem LLM; quem quiser
  enriquecer a decisão de escalonamento lê `escalations` depois do fato.

## Anti-padrões

- "Tentar de novo" sem contar falha (counter existe para escalar, não para ser ignorado).
- Pular RED: implementar antes do teste que falha.
- Commit sem teste verde; branch sem spec (1-3 sentenças) ou com 6+ tasks.
- Reset de counters para adiar escalonamento.
- Descer de nível "porque agora vai" — escalonamento é one-way.
- Chamar LLM para decidir escalonamento — os gates são determinísticos.
- Loop sem `max_steps` — sempre com circuit breaker.

## Quarteto R77

`SKILL.md` (doutrina) · `conceito.md` (os 3 níveis) · `mecanica.md`+`mecanica.py`
(motor) · `gabarito.json`+`schema.gbnf` (contrato). Testes:
`tests/test_dev_loop.py` (topologia, counters, escalonamento, JSON/GBNF, sem hang).
