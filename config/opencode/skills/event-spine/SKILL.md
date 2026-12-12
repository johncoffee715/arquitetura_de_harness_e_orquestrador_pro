---
name: event-spine
description: "Espinha de eventos do vault — SNC da mente-coletiva (FORJA órgão A): stream append-only de eventos que os órgãos (B reator, C reativo...) consomem. Gatilhos: evento do vault, espinha de eventos, append de evento, mente coletiva."
version: 1.0.0
tags: [eventos, espinha, jsonl, append-only, gbnf, R85, R28, forja, mente-coletiva]
origin: forja órgão A — pipeline 2026-09-30-mente-coletiva-vault (SPEC seção A + gap-map §3 GAP #2)
metadata:
  category: eventos
  date: 2026-09-30
  author: Executor-F4 (órgão A)
  motor: stdlib pura (json/datetime/argparse) + compilador GBNF Thompson-NFA importado de h3-cost-gate (R2)
---

# event-spine — espinha de eventos do vault (órgão A da mente coletiva)

## O GAP (medido, não opinado — gap-map §3 GAP #2)

7 ilhas logam eventos em formatos próprios e NUNCA se encontram: sense.jsonl,
decision-log, mesh-shadow, diario, canary-log, agenda, nu-prefilter. `vault/events/`
não existia. E o pior: o log do nu-prefilter (evidência de calibração da promoção
semântica) vivia em `/tmp/opencode/nu-prefilter.jsonl` — **morria a cada reboot**.
Cobertura medida do órgão A: ~15%.

## O que esta skill É (e o que NÃO é)

- **É**: o canal dorsal append-only — 1 arquivo por dia, envelope canônico único,
  adapters que ROTEIAM ilhas (R8: nunca reescrevem a fonte, leitura sempre livre).
- **NÃO é**: fila de escrita (órgão B `vault-io-lock`), reactor (órgão C
  `vault-reactor`), painel de precisão (órgão D `precision-dial`). Dedupe/merge
  idempotente é contrato do órgão B — re-ingestar a mesma ilha duplica eventos.

## Envelope canônico (fonte única: schema.gbnf + mecanica.py)

```json
{"ts": "2026-09-30T06:07:43-03:00", "origem": "canary-golden",
 "tipo": "probe_canary", "ref": "ga-inj-001",
 "payload": {"veredito": "correto", "latencia_ms": 92.0}}
```

- **Obrigatórios**: `ts` (ISO-8601; emit gera aware-local), `origem`, `tipo`.
- **Opcionais** (omitidos quando vazios): `path` (arquivo-alvo no vault), `ref`
  (id/caso/regra referenciada), `payload` (resto inteiro do registro de origem),
  `run_id` (two-phase da doutrina).
- **Campo estranho NUNCA no topo** — vai dentro de `payload`. Rejeição SEMPRE
  nomeia o campo: `campo_obrigatorio_faltando:tipo`, `campo_desconhecido:veredito`.
- **Registro sem ts => drop+log** — nunca inventa fonte (invariante 1 da spec).
- Profundidade do payload no schema.gbnf: 3 níveis de objeto (medido: ilha mais
  profunda = nu-prefilter `payload→jev_results→aceitavel→prims`). O compilador
  da casa é não-recursivo por design (fail-closed) — profundidade extra exige
  estender o schema com nível novo nomeado.

## Como usar

```bash
SKILL="programas de apoio/opencode/config/opencode/skills/event-spine"

# 1. emitir 1 evento (auto-gateia contra schema.gbnf; violação => exit 3, NADA escrito)
python3 "$SKILL/mecanica.py" emit --origem watcher --tipo arquivo_editado \
  --path "cerebro com IA/wiki/x.md" --ref R108 --payload '{"n": 3}'

# 2. ingerir 1 ilha REAL (adaptador por basename; campos estranhos => payload)
python3 "$SKILL/mecanica.py" ingest --de "skills/canary-golden/data/canary-log.jsonl"
python3 "$SKILL/mecanica.py" ingest --de "cerebro com IA/events/nu-prefilter.jsonl"
python3 "$SKILL/mecanica.py" ingest --de "skills/secretario/tooling/data/agenda.json"

# 3. validar 1 arquivo da espinha (stdlib + gbnf; exit 1 se qualquer linha ruim)
python3 "$SKILL/mecanica.py" validar --de "cerebro com IA/events/2026-09-30.jsonl"

# 4. prova do contrato (rejeição com campo nomeado; exit 0/1)
python3 "$SKILL/mecanica.py" selftest
```

Saída de `emit`: envelope na stdout (linha 1) + `anexado: <path>` na stderr.
Saída de `ingest`/`validar`: resumo JSON tipado. Exit: 0 ok · 1 rejeitado
(motivo nomeado) · 2 uso/fonte ausente · 3 violação do próprio schema.gbnf.

## Adapters (por basename EXATO — extensível em ADAPTERS no mecanica.py)

| Ilha (basename) | origem | tipo | ref |
|---|---|---|---|
| nu-prefilter.jsonl | nu-prefilter | triagem | template |
| canary-log.jsonl | canary-golden | probe_canary | caso_id |
| agenda.json | secretario-agenda | agenda_item | id |
| thrash-guard.jsonl / session-audit.jsonl | thrash-guard | thrash_evento / thrash_audit | — |
| *(qualquer outro .jsonl/.json)* | `<stem>` | registro_ingest | — |

Ts: primeira chave que casa em `ts, timestamp, criada_em, quando, data, hora, time`
(epoch numérico aceito); naive => fuso local; SÓ a chave que forneceu o ts sai
do payload (agenda: `criada_em` vira ts, `quando` permanece como dado).

## Acoplados desta mesma forja (autorizados pelo packet)

1. **Watcher renasce (bibliotecario/tooling/watcher.py)**: o lock legado era
   `touch()` vazio — processo morto deixava lock eterno e `main()` recusava
   restart PARA SEMPRE (stale desde 30 set 04:55, watcher cego por dias,
   gap-map §0). Agora o lock carrega **PID real**; `_lock_vivo()` exige
   processo vivo E cmdline casando com `watcher.py`: stale => removido+logado,
   watcher segue; vivo => respeitado (exit 1).
2. **Relocalização do log do nu-prefilter (skill nu-prefilter — ÚNICA mudança
   autorizada fora daqui)**: `tooling/triagem.py` `LOG_PATH` default mudou de
   `/tmp/opencode/nu-prefilter.jsonl` (volátil, morre no reboot) para
   `cerebro com IA/events/nu-prefilter.jsonl` (persistente, junto da espinha).
   Fallback compatível: vault não escrevível => `/tmp/opencode` legado.
   Env `NU_PREFILTER_LOG` continua vencendo (overrides preservados). O histórico
   de 110 linhas foi migrado por cópia simples (append): nada foi perdido.

## Evidência da forja (execução real de cada peça)

- 16/16 testes falsificáveis verdes: `python3 tests/test_event_spine.py`
  (critérios 1–10 do packet; ilha canary e nu-prefilter ingeridas do disco real).
- `selftest` prova a rejeição nomeada: `campo_obrigatorio_faltando:tipo`.
- Fix do watcher provado com lock stale plantado (PID morto), lock legado 0-byte
  (o estado REAL de /tmp) e lock vivo (cmdline casa => respeitado).

## Gatilhos

"event-spine", "espinha de eventos", "vault/events", "envelope canônico de
evento", "ingest de ilha", "adapter de log", "ilhas JSONL", "log volátil do
nu-prefilter", "onde ficam os eventos do vault", "stale lock do watcher",
"YYYY-MM-DD.jsonl".

## Delta 2026-10-01 — cron-bridge-contract

Contrato script-cron do Hermes (fonte: hermes-deep.json doc6; fold leva 2,
nota pending_review `2026-10-01_cron-bridge-fold-event-spine_ac8e12dc65bb.md`):
- **Tick loop**: um processo único varre `jobs.json` e dispara os jobs devidos
  num loop de ticks — sem cron do sistema por job (a mensageria do resultado vira
  evento na espinha, não stdout solto de script).
- **jobs.json atômico**: o catálogo de jobs é lido/escrito atomicamente (tmp +
  rename) — leitor nunca vê arquivo meio-escrito.
- **Lease 300s**: job em execução segura um lease de 300s; lease expirado =>
  ocorrência pode ser reexecutada sem medo de dupla execução eterna.
- **Ocorrência contada**: cada disparo conta uma ocorrência (executada | pulada
  com skip logado) — nunca roda 2× a mesma janela sem registro do porquê.
