# Dev Loop Mecânica

Mecânica de execução da skill dev-loop: máquina de estados determinística em
3 níveis com escalonamento automático. Implementação: `mecanica.py` (stdlib
pura — só `json` e `sys`; zero LLM no núcleo).

## Topologia

Transições válidas por nível (fonte única de verdade: `TRANSITIONS` em
`mecanica.py`; o motor valida cada aresta contra ela):

```
N1 ReAct:       think -> act -> observe -> (think | done)
N2 Mini Loop:   setup -> red -> green -> refactor -> commit -> (red | verify)
                         ^                                        |
                         +---- verify -> (done | red) <-----------+
N3 Human:       human -> (resolved | abandoned)
```

- `commit -> red`: próxima task atômica (`task_index++`).
- `commit -> verify`: última task (`task_index == tasks_total - 1`).
- `verify -> red`: novo ciclo TDD (`tdd_cycles++`, `task_index = 0`).
- Escalonamento é **one-way** (N1→N2→N3, nunca desce) e cruza níveis:
  N1→N2 pousa em `setup`; N2→N3 pousa em `human`.

## Eventos (API)

| Evento | Válido em | Efeito |
|---|---|---|
| `think(hipótese)` | N1/think | → `act`; hipótese vazia escala N2 (`sem-hipotese-clara`) |
| `act(files)` | N1/act | → `observe`; acumula `files_touched`; >3 escala N2 |
| `observe(ok)` | N1/observe | ok → `done`; falha conta; 3 seguidas escalam N2 |
| `setup(spec, tasks)` | N2/setup | valida spec (1-3 sentenças) e tasks (3-5); → `red` |
| `red/green/refactor()` | N2/… | ciclo TDD da task corrente |
| `commit()` | N2/commit | → `red` (próxima task) ou `verify` (última) |
| `verify(ok)` | N2/verify | ok → `done`; falha → novo ciclo; 2 ciclos escalam N3 |
| `spec_changed()` | N2 | escala N3 (`spec-mudou`) |
| `flag_uncertainty(reason)` | N2 | escala N3 (`incerteza-arquitetural` por padrão) |
| `rollback()` | N1/N2 | escala um nível (`rollback`) |
| `human_resolve()` | N3/human | → `resolved` (exit ok) |
| `human_abandon()` | N3/human | → `abandoned` (exit failed) |

Evento fora do nível/estado levanta `InvalidTransitionError`; loop terminado
rejeita novos eventos.

## Gates de escalonamento

- **N1→N2**: 3 falhas consecutivas · task cresceu acima de 3 arquivos ·
  rollback · sem hipótese clara.
- **N2→N3**: spec mudou · 2 ciclos TDD sem completar · rollback ·
  incerteza arquitetural.
- **N3**: humano decide — `resolved` ou `abandoned` (terminal).

## Limites (circuit breaker R18)

| Limite | Valor | Papel |
|---|---|---|
| `MAX_CONSECUTIVE_FAILURES` | 3 | gate N1→N2 |
| `MAX_FILES_N1` | 3 | gate N1→N2 |
| `MAX_TDD_CYCLES` | 2 | gate N2→N3 |
| `MIN_TASKS`/`MAX_TASKS` | 3/5 | decomposição atômica |
| `MAX_STEPS` | 64 | anti-hang: exceder bloqueia (`LoopLimitError`, status `blocked`) |

O construtor aceita `max_steps` customizado (`DevLoop(slug, max_steps=N)`) —
útil em sessões curtas; o padrão 64 cobre a jornada completa N1→N2→N3.

Counters (`steps`, `consecutive_failures`, `files_touched`, `tdd_cycles`,
`task_index`, `tasks_total`) são a trilha de auditoria — nunca resetam para
postergar escalonamento.

## Saída (contrato)

`snapshot()`/`to_json()` devolvem o contrato travado por `gabarito.json` +
`schema.gbnf` (R85):

```json
{"skill": "dev-loop", "slug": "feature-x", "level": 1, "state": "think",
 "status": "running", "counters": {"steps": 0, "consecutive_failures": 0,
 "files_touched": 0, "tdd_cycles": 0, "task_index": 0, "tasks_total": 0},
 "escalations": [], "exit_status": "running"}
```

`exit_status`: `running` em curso · `ok` terminou com trabalho completo
(`done`/`resolved`) · `failed` bloqueado ou abandonado.

## Regras de validação

- TDD obrigatório: `red` (teste falhando) antes de `green` (mínimo para
  passar); commit só com teste verde.
- Spec: 1-3 sentenças de aceite (`SpecError` fora disso).
- Decomposição: 3-5 tasks com título não-vazio (`TaskDecompositionError`).
- Branch `feature/<slug>` e commits `task-N` são executados pelo **agente**;
  o motor só governa estado, counters e escalonamento.
