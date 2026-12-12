---
name: thrash-guard
description: "Watcher de ABORTO <10min em swap-thrash (FORJA #4): monitora taxa swap-in/out (vmstat)."
version: 1.0.0
tags: [segurança, watcher, fail-closed, R28, R21, R70, R77, R81, R85, forja4, swap-thrash]
origin: newsletter-10-forjas-2026-09-29
date: 2026-09-30
---

# thrash-guard — abordo <10min em swap-thrash

**Categoria R75**: segurança · **Origem**: forja própria (newsletter semanal, proposta 4)
**Fundamento empírico**: `cerebro com IA/aprendizados/2026-08-31-35b-swap-thrash.md` —
3× >1h perdidos: o 35B em swap-thrash (si≈4MB/s, so pico 69MB/s, RSS 213MB com pesos
18GB+KV 8.6GB NÃO residentes) degradou decode a ~0.1-0.5 t/s, ALUCINOU diffs de
subagentes (backend em swap) e só morreu no crash. O custo do erro era >1h; este
watcher reduz para <10min.

## Decisão (os 3 sinais, todos na linha causal)

| Sinal | Fonte | Limiar default |
|---|---|---|
| taxa swap-in+out | `/proc/vmstat` (pswpin/pswpout) | ≥ 4 MB/s combinado |
| %mem do alvo | `(VmRSS+VmSwap)/MemTotal` do `/proc/<pid>/status` | ≥ 20% (footprint — na lição real o RSS era 213MB porque os pesos estavam TODOS em swap) |
| tempo desde início do swap intenso | relógio do watcher | janela ≥ 240s sustentada |

**Bound matemático**: abordo no pior caso = `window + 2×poll` = 240+30 = **270s < budget 600s**
(<10min). Um único poll abaixo do limiar encerra o episódio (viés fail-closed: preferir não matar).

## Perfis

- **audit (DEFAULT, seguro)**: só reporta (`would_abort_audit` no JSONL). NUNCA mata. Perfil de hook de sessão e observação.
- **execute**: vive junto ao job pesado. Satisfeita a janela → **re-verifica a tag no instante da decisão** → SIGTERM (nunca SIGKILL, sem escalada).

## Fail-closed por identidade (5 camadas)

1. Default audit — sem `--profile execute` explícito, ninguém morre.
2. Tag obrigatória: `THRASH_GUARD_TAG=1` no `/proc/<pid>/environ`, **re-lida no instante do kill** (TOCTOU).
3. Sem conseguir ler environ → recusa (43), nunca mata às cegas.
4. Piso: pid ≤ 1 e o próprio watcher são inabortáveis.
5. Toda decisão JSONL validada por pydantic ANTES de tocar disco (linha sem os 3 sinais não existe).

Exit codes: `0` normal · `2` sem alvo/inválido · `42` abort_execute · `43` refused_no_tag.

## Uso

```bash
# PERFIL EXECUTE — junto ao job pesado (ex.: 35B CPU com offload):
THRASH_GUARD_TAG=1 llama-server -m 35B.gguf --ctx 32768 &
python3 .../skills/thrash-guard/thrash_guard.py --profile execute --pid $! &

# PERFIL AUDIT — observação de sessão (nunca mata):
python3 .../skills/thrash-guard/thrash_guard.py --profile audit --scan
```

### Snippet de hook (opencode.jsonc — APLICAR MANUALMENTE, a skill NÃO toca configs compartilhadas)

```jsonc
"hooks": {
  "session.start": [
    "python3 {{WORKSPACE}}/programas de apoio/opencode/config/opencode/skills/thrash-guard/thrash_guard.py --hook-session-start"
  ]
}
```

O modo `--hook-session-start` sobe daemon **audit** (nunca mata), não bloqueia o boot da
sessão (retorna imediato), é idempotente (re-executar = no-op) e escreve em
`/tmp/opencode/thrash-guard/session-audit.jsonl` com coleira de 3600s.

## Teste falsificável (newsletter, exato)

```bash
cd .../skills/thrash-guard && python3 -m pytest tests/ -v
```

1. **GGUF em thrash ⇒ aborta <10min**: replay das medidas de 2026-08-31 → SIGTERM REAL
   no alvo, `thrash_duration_s ∈ [240, 600)`, exit 42.
2. **Wan canônico ⇒ NUNCA aborta**: replay integral de 1080s (`vigia-wan9.log`,
   status=success) → alvo VIVO, zero decisões, pico swap 1.2MB/s << 4MB/s.
3. Sem tag ⇒ recusa 43, ninguém morre. · 4. audit ⇒ would_abort, ninguém morre.

**Fixture BOUNDED (a opção mais segura)**: simulação dirigida por /proc FALSO injetado
via env (`THRASH_GUARD_VMSTAT/MEMINFO/PROC_ROOT/CLOCK`) + relógio virtual — ZERO bytes
alocados na máquina real (orçamento do packet: 512MB; uso: ~0).

## Quarteto (R85)

`SKILL.md` (este) · `gabarito.json` (contrato allow/deny + defaults — fonte única) ·
`mecanica.py` (DecisionRecord pydantic estrito) · `schema.gbnf` (gramática byte-exato) ·
motor `thrash_guard.py` · `tests/` (bateria falsificável + fixture replay).

## Limitações v1

- SIGTERM apenas (llama.cpp/ComfyUI tratam; escalada SIGKILL fora de escopo).
- `--scan` elege UM alvo (maior footprint com tag) por execução.
- O hook de sessão vigia o que já nasceu com tag; job iniciado DEPOIS exige o wrapper execute.
