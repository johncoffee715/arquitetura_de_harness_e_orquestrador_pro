---
name: auditor-config
description: "Auditoria TWO-PHASE das fugas de config do opencode (FORJA #10): FASE 1 escaneia opencode.jsonc somente-leitura (segredos, permissões contornáveis, rotas EOL) e emite relatório GBNF; FASE 2 = o HUMANO aplica. Gatilhos: auditoria de config, fuga do opencode.jsonc, segredo em config, auditor-config."
version: 1.0.0
date: 2026-09-29
origem: "newsletter semanal 22-29set/2026 proposta 10 (FORJA #10) — fugas medidas e não corrigidas; evidência: skills/guarda-cwd/SKILL.md (2026-09-25), dossier modos-plan-build (2026-09-29)"
tags: [seguranca, guardrail, auditoria, two-phase, kronjob, R85, R28]
---

# auditor-config

Auditor de config **two-phase**: detecta → propõe → **humano aplica**.

## O gap (medido, não suposto)

As fugas do `opencode.jsonc` foram medidas em 2026-09-25 (guarda-cwd) e **não
forrigidas**: `edit: "allow"` plano sem escopo, deny-list contornável no bash
(`rm -rf /*` nega mas `rm -rf {{DATA_DISK}}/*` passa), deny-list no read
(`*.env` negado mas lido com `cat`), `external_directory` liberando o USB
Ventoy. E o dossier modos-plan-build (2026-09-29) mediu rotas pinando modelo
deprecated (`muse-spark-1.3-contributor-free`). **Fix a quente = risco**: errar
o schema de `permission` tira a escrita do agente no meio da sessão. Logo:
dois tempos — a máquina acha e propõe, o humano aplica.

## Uso (FASE 1 — scan somente-leitura)

```bash
# audit REAL (defaults: opencode.jsonc + session-cloud-route.json do harness)
python3 skills/auditor-config/mecanica.py
# exit 0 = zero achados | exit 2 = tem achado | config alvo NUNCA é tocado

# alvos customizados
python3 skills/auditor-config/mecanica.py --config X.jsonc --route Y.json --raiz {{DATA_DISK}}

# FASE 2 (kronjob): linha de agendamento PRONTA — não aplica nada
python3 skills/auditor-config/mecanica.py --kronjob
```

Relatório: `auditor-config/v1` tipado (forçado por `schema.gbnf`) — achados
`{id, regra, severidade, arquivo, linha, evidencia, proposta_fix}`,
`mutou_config` sempre `false`, segredos **redigidos** (o relatório nunca ecoa a
credencial — senão ele próprio vira fuga).

## O que ele detecta (e a evidência de cada regra)

| regra | sev | evidência da fuga |
|---|---|---|
| segredo-texto-claro | critica | apiKey/Bearer literal (não `{env:}`); sentinela `llamacpp` é isca benigna |
| permissao-edit-sem-escopo | alta | `edit: "allow"` plano — guarda-cwd 2026-09-25 |
| permissao-bash-denylist | alta | `bash {"*": "allow", "rm -rf /*": "deny"}` — contornável |
| permissao-read-denylist | alta | `read {"*": "allow", "*.env": "deny"}` — `cat` lê o negado |
| mcp-sem-namespace | alta | `permission.mcp {"*": "allow"}` — todos os servidores de uma vez |
| external-directory-fora-da-raiz | media | gravação liberada fora de `{{DATA_DISK}}` (USB Ventoy medido) |
| path-fora-da-raiz | media | instructions/hooks/watchers fora da raiz canônica |
| rota-modelo-eol | alta | pino em modelo do registro EOL **com dossier datado** (muse-spark-1.3 — 2026-09-29) |
| rota-provedor-inexistente | alta | provedor não declarado em `providers` (classe fix-omo) |

Registro EOL é curado: modelo só entra com evidência (dossier/decisão) — nunca
por palpite. Contenção de path reutiliza `guarda-cwd` (resolve/contido, R8).

## O que ele NÃO é

**Não corrige nada.** A proposta_fix de cada achado é o máximo que a máquina
faz — aplicar é do humano, com sessão fechada quando tocar `permission`.
`mutou_config: false` é invariant: a fonte não contém UMA primitiva de escrita
(verificado por inspeção de fonte no teste).

## FASE 2 — kronjob semanal (linha pronta, formato da casa)

`mecanica.py --kronjob` emite (não aplica):

```
python3 ".../skills/secretario/tooling/agenda.py" add "auditor-config: scan two-phase semanal do opencode.jsonc + session-cloud-route.json (relatório tipado no stdout — HUMANO aplica os fixes; reagendar toda semana)" --em <próximo domingo ISO>
```

Padrão da casa: gate semanal dom 20h (R106), re-agendado pelo secretário
(`agenda.py add ... --em`), mesmo formato do cronograma do cientista e da
newsletter. O dono confirma o agendamento — two-phase até no kronjob.

## Registro da skill (two-phase: o humano aplica no opencode.jsonc)

```jsonc
"skills": { /* ... */, "auditor-config": {} }
```

## Testes

`tests/test_auditor_config.py` — o teste falsificável da newsletter:
fixture com **10 fugas plantadas + 5 iscas benignas ⇒ ≥9 confirmadas E 0
falso-confirmed**; two-phase (mtime + inspeção de fonte sem primitivas de
mutação); GBNF conforme; fail-closed; e 1 scan REAL somente-leitura
(integração — este inverte quando o humano aplicar os fixes).
