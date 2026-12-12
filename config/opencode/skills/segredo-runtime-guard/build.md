# build — segredo-runtime-guard

## Arquivos

| Arquivo | Papel |
|---|---|
| `plugins/segredo-runtime-guard.ts` | guard de runtime (plugin opencode, `tool.execute.before`) |
| `skills/segredo-runtime-guard/SKILL.md` | gabarito: decisão de canal, mecanismo, cenários, evidências |
| `skills/segredo-runtime-guard/build.md` | este arquivo |

`opencode.jsonc`, `hooks/`, `CONTEXT`, `decision-log`: **intocados** (verificação `git status`).

## Verificação (executada)

```bash
cd /tmp/opencode/segredo-smoke && node smoke.mjs   # 28/28 PASS
sha256sum <plugin> <SKILL.md> <build.md>
```

- Smoke roda os **bytes reais** do disco (cópia sha256-igual do plugin) contra um host stub
  `Plugin.define` — não é espelho inline.
- Gates registrados: 3 (`tool.execute.before` ×1, `enabled` ×1, `plugin:loaded` ×1).
- Auditoria do run: 27 linhas JSON, `deny=18 allow=9`, `token_cru_no_log=false`.

## Achado de carga — causa isolada: arquivo criado APÓS o start do processo serve

Todo `reload` (disparado por `touch` num plugin existente) loga `INFO msg="loading plugin"`
para os 7 arquivos e, para os criados **depois** do start do processo
`opencode serve --service` (PID 607398, iniciado **2026-09-30 16:35:04 -0300** = run
`efe80c88`, primeiro evento 19:35:05Z), emite `WARN failed to load plugin ...
ResolveMessage: Cannot find module '{{WORKSPACE}}/…/plugins/<arquivo>' from ''`:

| Plugin | Criado | Start do processo | Resultado |
|---|---|---|---|
| `talamus-preflight.ts`, `tracer.js`, `context-bm25.ts`, `guard-gap-p5.ts`, `trajectory-export.ts` | ≤ 26 set | 30 set 16:35 | **carrega** (5/5 em todo reload, 92/92 no histórico) |
| `pre-compact-gate.ts` | 30 set (após 16:35) | idem | **falha** (49/49) |
| `segredo-runtime-guard.ts` | 1 out | idem | **falha** (20/20 + bursts 22:07/22:09) |
| `zz-copy.ts` (cópia byte-idêntica de `guard-gap-p5.ts`) | 1 out (probe) | idem | **falha** (2/2) ← conteúdo exonerado |

Correlação 100% (7 arquivos). Hipóteses refutadas por experimento: conteúdo/estrutura
(`zz-copy` = bytes de um plugin bom e falha), mtime (retroagido para 2026-09-25 → falha),
tamanho (`talamus-preflight.ts` 12,5 KB carrega; `pre-compact-gate.ts` 21 KB falha),
snapshot git (blobs presentes no index). Comportamento em processo NOVO = **NAO_VERIFICADO**:
`opencode serve` sobe (log `server listening`) mas não emite linhas de plugin, `opencode run`
falha com `Error: User not found`, e reiniciar o serviço mataria esta sessão (fora de alcance).
Provável correção: restart do serviço + re-verificação — próximo passo registrado no relatório.

## Compensação

Nenhum arquivo temporário é mantido: o smoke vive em `/tmp/opencode/segredo-smoke/` e o
auditor de teste usado no debug (`state/watcher/zz-audit-test.jsonl`) foi removido
(`rm` executado).
