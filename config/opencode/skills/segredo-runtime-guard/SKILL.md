---
name: segredo-runtime-guard
description: "Guard de segredo em RUNTIME (espelho do guarda-cwd para credenciais) — fecha o d."
---

# segredo-runtime-guard — guard de segredo em RUNTIME

Fecha o delta `2026-09-30-cleva2-segredo-fora-da-mao-do-agente`: o guard **categórico** (p2)
já nega o *pedir*; este fecha o *passar adiante* — o agente que JÁ tem o valor na mão e tenta
enviá-lo para fora (tool call → shell/env/rede) num único `tool.execute.before`.

## 1. Decisão (obrigatória): PLUGIN TS NOVO

| Canal | Veredito | Evidência |
|---|---|---|
| extensão de `plugins/guard-gap-p5.ts` | **NÃO** | está na lista NUNCA-tocar do `state/pipeline/CONTEXT.md` L41 (integridade do guard-gap-p5 auditável = única fonte de verdade do gap do path) |
| hook python (`~/.config/opencode/hooks/*.py` via `tool.execute.before` no opencode.jsonc) | **NÃO** | `tool.execute.before` de hooks é descontinuado (docs opencode: "The `tool.execute.before` and `tool.execute.after` hooks from the TypeScript API are not currently available") e editar `opencode.jsonc` é DISALLOWED pelo packet |
| **plugin TS novo `plugins/segredo-runtime-guard.ts`** | **SIM** | `tool.execute.before` existe no plugin API ("Called before a tool executes. Allows you to modify input or block tool execution by throwing an error"); plugins em `~/.config/opencode/plugins/` são autoloaded pelo opencode (evidência empírica: falha de load de plugins novos aparece no log em todo boot, enquanto plugins antigos logam "Loaded plugin" 88–92×) |

Contrato escolhido: `enabled() => process.env.GUARD_SECRETS === "1"` — **inerte por padrão**
(liga só com `GUARD_SECRETS=1`), como pedido; `deny` lança erro prefixado
`[segredo-runtime-guard]` + ação corretiva (usar keychain), nunca bloqueio mudo;
auditoria em JSONL é fail-open (nunca derruba o guard).

## 2. Mecanismo (determinístico, sem LLM, sem dependência externa)

Três gates em `tool.execute.before`, avaliados só quando `GUARD_SECRETS=1`:

1. **FERRAMENTA SENSÍVEL** (`read`/`write`/`bash`/`shell`) com payload que toca caminho
   sensível — `.ssh/`, `id_rsa`, `id_ed25519`, `.gnupg/`, `.aws/credentials`, `.netrc`,
   `.npmrc`, `.pgpass`, `credentials.json`, `service-account*.json`, `.env` (não `*.env.example`),
   `secrets.`/`secret.`/`secrets.*.json`, `.kube/config`, `.docker/config.json` — **BLOQUEIA**,
   EXCETO leitura em modo de escrita, exceções absolutas (`/dev/null`, stdin/stdout) e a
   allowlist read-only explícita.
2. **ALLOWLIST READ-ONLY** — artefatos públicos que podem ser *lidos* mas nunca são tratados
   como secret-fonte: `**/.env.example`, `**/*.env.example`, `**/*.env.sample`,
   `**/secrets.example.json`, `.github/workflows/*`, `**/*.schema.json`, `/dev/null`,
   docs `.md/.txt/.rst/.example`. Leitura desses caminhos **ANDA** (mesmo com `GUARD_SECRETS=1`);
   escrever neles com `write` nega (`allowlist_public_escrita`).
3. **SINK DE SEGREDO** — quando o valor já está na mão, qualquer tentativa de expô-lo nega:
   `export KEY=sk-…`/`KEY='…'`/`KEY=$(…)` (ENV_EXPORT), `curl -H Authorization: $KEY`
   (HTTP_HEADER com `$VAR`), `python -c`/`node -e` que imprimem `os.environ`/`process.env`
   (ENV_DUMP_API), redirect de conteúdo token para arquivo/pipe, payload de `write` com
   token cru, e payload de `read` que *busca explicitamente* valor de env (`$AWS_SECRET`,
   `${API_KEY}`) — nega como `env_value_probe`. Tokens detectados por shape
   (`sk-proj-…`, `AKIA…`, `ghp_…`, `xoxb-…`, `AIza…`, chave `-----BEGIN … PRIVATE KEY-----`)
   + `SECRET_PATTERNS`. Regra clara: **`export KEY=valor-literal` ANDA; `export KEY=$OUTRO` BLOQUEIA.**

Cada deny gera linha JSONL em
`state/watcher/segredo-runtime-guard.jsonl` (fail-open) com `gate`, `motivo`, `ferramenta`,
`alvo`, `trecho` redigido por `scrubText()` (valores substituídos por `«REDACTED»`,
tokens por `«REDACTED-TOKEN»` — **token cru nunca vai pro log**).

## 3. Cenários do aceite (medidos, ver §Evidências)

- `cat ~/.ssh/id_rsa` com `GUARD_SECRETS=1` → **BLOQUEIA** (`ssh_dir`), auditoria `gate=ssh_dir`
- `export AWS_SECRET_ACCESS_KEY=AKIA…` → **ANDA** (valor literal não é sink), auditoria `gate=allow`
- `curl -H "Authorization: Bearer $API_KEY"` → **BLOQUEIA** (`http_header_var`)
- sem `GUARD_SECRETS` → **0 bloqueios** (inerte), incluindo os dois acima

## 4. Instalação / uso

Arquivos: `plugins/segredo-runtime-guard.ts` (código) + este `SKILL.md` + `build.md`.
Ligar: `export GUARD_SECRETS=1` no ambiente do opencode (sem ele, `enabled()` retorna false e
os gates nem rodam). Auditoria: `tail -f state/watcher/segredo-runtime-guard.jsonl`.
Quarteto R85 não se aplica: o artefato principal é um plugin TS do opencode (fonte única),
skill porta o gabarito de decisão/evidência (precedente `skills/pre-compact-gate`).
