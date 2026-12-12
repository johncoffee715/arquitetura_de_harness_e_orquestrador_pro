# pre-compact-gate — build.md

## Decisão tomada: PLUGIN TS (justificativa explícita)

Lido o `opencode.jsonc` ANTES de escolher: `hooks` = `{session.start,
task.finish}` apenas. Sem hook pre-compact exposto, hook python seria
esquema inválido. Plugin TS consome `ctx.session.hook("context")`
(padrão provado por `context-bm25.ts` e `trajectory-export.ts`).

## Arquivos

| Artefato | Path | Papel |
|---|---|---|
| plugin.ts | `plugins/pre-compact-gate.ts` | executável (único código) |
| SKILL.md | `skills/pre-compact-gate/SKILL.md` | biblioteca/docs (fora do autoload) |
| build.md | `skills/pre-compact-gate/build.md` | este arquivo |

`opencode.jsonc` NÃO tocado (DISALLOWED grant).

## Mecanismo determinístico (sem LLM)

`classify(role, text) -> {decisao, score, razao}`:

1. `system` head → `manter/100/system-intocavel`.
2. cauda quente (últimas N) → `manter/90/cauda-quente`.
3. 6 regex de bloco-chave → `preservar-blocos-chave/55–85` com razão
   nomeada (falha, decisão, evidência, pergunta, planejamento, ferramenta).
4. 2 regex triviais (ack curto, vazio) → `descartar/10`.
5. bloco > 400 chars sem sinal → `preservar-blocos-chave/50/no-limiar`.
6. default → `manter/55/default-fail-safe`.

Só descarta se `decisao=descartar AND score < 50`. Piso: frio nunca
esvazia (mantém último + log `piso-fail-safe-ultimo-frio`).

## Decision log (anti-padrão: hook discreto sem log)

`state/watcher/pre-compact-gate.jsonl`: 1 linha por bloco frio
`{bloco, role, decisao, score, limiar, razao, bytes}` + 1
`resumo-invocacao` por disparo. Plugin sem razão = proibido; toda
decisão carrega `razao`.

## Verificação

- `sha256sum` dos 3 arquivos (evidência abaixo).
- Smoke do classificador espelhado em node (lógica copiada 1:1 do .ts).
- `grep -c opencode.jsonc`: confirma jsonc intocado (sem diff).
