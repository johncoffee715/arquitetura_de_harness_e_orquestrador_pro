# Dev Loop — 3 Níveis de Iteração

## Propósito
Evitar que o modelo fique "tentando de novo" sem estrutura. Cada nível tem critérios de entrada, ciclo definido e condição de término (morte). O escalonamento entre níveis é **automático** e **one-way** — se N1 falha, sobe para N2. Se N2 encontra incerteza, sobe para N3 (humano decide). Nunca desce de nível.

```
N1 ReAct ──(3 falhas | 4+ arquivos | rollback | sem hipótese)──> N2 Mini Loop
N2 Mini Loop ──(spec mudou | 2 ciclos TDD | rollback | incerteza)──> N3 Human
N3 Human ──(resolved | abandoned)──> FIM
```

## Nível 1: ReAct (Think → Act → Observe → Repeat)

### Quando usar
- Tasks pequenas e isoladas (1-3 arquivos)
- Debug rápido, ajuste simples
- Exploração de código
- Tasks que cabem em 1-3 tool calls

### Ciclo
```
1. [THINK]  Analisa o problema e formula hipótese
2. [ACT]    Executa ação (edita código, roda comando, busca info)
3. [OBSERVE] Verifica resultado (teste, diff, erro, saída)
4. [REPEAT] Se falhou → volta ao passo 1 com novo insight
5. [DONE]    Se passou → commit atômico e encerra
```

### Escalonamento para N2
- 3 falhas consecutivas
- Task cresceu além de 3 arquivos
- Precisou de rollback
- Modelo não conseguiu formular hipótese clara

### Morte
- Task completa e commitada

## Nível 2: Mini Loop (Spec-Driven)

### Quando usar
- Features locais e bem definidas (1 módulo)
- Tasks que escalonaram do N1
- Features com requisitos claros (até 5 tasks)
- Refatorações de escopo médio

### Ciclo
```
FASE 0: [SETUP]
  ├── Cria branch nova: `feature/<slug>`
  ├── Define spec da feature (1-3 sentenças de aceite)
  └── Decompõe em 3-5 tasks atômicas

FASE 1: [TDD LOOP] Para cada task:
  ├── [TEST]  Escreve teste que falha (RED)
  ├── [CODE]  Implementa mínimo para passar (GREEN)
  ├── [REFACTOR] Limpa código (REFACTOR)
  └── [COMMIT] Commit atômico: `task-N: <descrição>`

FASE 2: [VERIFY]
  ├── Roda todos os testes
  ├── Verifica lint/type-check
  └── Se falhou → volta ao TDD LOOP

FASE 3: [DONE]
  ├── Roda testes integrados
  ├── QA básico (fumaça)
  ├── Merge branch
  └── Encerra
```

### Escalonamento para N3
- Spec mudou durante o ciclo
- Feature afeta múltiplos módulos
- Incerteza arquitetural detectada
- 2 ciclos de TDD LOOP sem completar
- Precisou de rollback

### Morte
- Feature completa e mergeada
- Branch deletada

## Nível 3: Human Loop (Humano Decide)

### Quando usar
- Tasks que escalonaram do N2
- Incerteza que a máquina não resolve sozinha
- Decisões de arquitetura, escopo ou prioridade

### Ciclo
```
1. [PERGUNTA] Máquina para e formula a decisão pendente
              (com snapshot: nível, estado, counters, escalonamentos)
2. [DECIDE]   Humano escolhe:
              ├── resolved → trabalho volta completo/ajustado (exit ok)
              └── abandoned → feature descartada (exit failed)
3. [REGISTRO] Decisão fica auditável no snapshot
```

### Morte
- Decisão humana registrada (`resolved` ou `abandoned`)
- N3 é terminal: não há N4, não há retorno a N1/N2

## Topologia completa (motor)

`mecanica.py` implementa os 3 níveis como máquina de estados determinística
(`TRANSITIONS` é a fonte única de verdade):

- **N1**: `think → act → observe → (think | done)`
- **N2**: `setup → red → green → refactor → commit → (red | verify)`;
  `verify → (done | red)`
- **N3**: `human → (resolved | abandoned)`

Limites/gates: 3 falhas consecutivas, 3 arquivos, 2 ciclos TDD, 3-5 tasks,
64 passos (anti-hang). Detalhe operacional em `mecanica.md`; contrato de
saída em `gabarito.json` + `schema.gbnf`.
