# Decisão Contínua — Mecânica

Mecânica da skill decisao-continua: loop de decisão tipada sobre stream
append-only. Implementação: `mecanica.py` (stdlib pura — argparse, datetime,
json, os, sys, time, urllib; zero LLM no núcleo, zero dependência externa).

## Fluxo

```
chunk ──> feed() ──> [gate tokens: novos >= slide_tokens?]
                        │ não ──> return None (só acumula)
                        ▼ sim
                   [gate temporal: agora - última >= debounce_ms?]
                        │ não ──> suppressed_debounce++; return None
                        │         (tokens ficam pendentes)
                        ▼ sim
                   DISPARO: janela = últimos window_tokens
                        │
                   para cada template: POST malha (questions do template)
                        │ offline/incompleto ──> offline_skips++
                        ▼
                   histerese por template (estado neutro|proposto):
                        p >= θ+δ ──> PROPOR: evento {acao: "propor"}
                        p <= θ-δ (proposto) ──> silencia (transicao sem evento)
                        banda morta ──> suppressed_histerese++
                        │
                   zera pendências, marca última consulta, trim da janela
```

`feed(chunk)` devolve o **primeiro** evento do disparo (ou `None`); o
histórico completo do disparo fica em `loop.eventos` (com múltiplos
templates, vários podem soar no mesmo disparo).

## Parâmetros

| Parâmetro | Default | Papel |
|---|---|---|
| `window_tokens` | 1200 | Janela deslizante: só os últimos N tokens votam |
| `slide_tokens` | 300 | Coalescing: tokens novos mínimos p/ disparar consulta |
| `debounce_ms` | 1500 | Coalescing temporal: janela mínima entre consultas |
| `hysteresis` | 0.05 | Banda morta δ: soa em θ+δ, silencia em θ-δ |
| `templates` | [watchdog.urgency] | Lâminas da malha: template + questions + threshold |
| `jev_url` | `$JEV_MESH_URL` (:9198) | POST consultivo da malha |
| `consultar` | POST real | Injeção p/ testes (stub determinístico) |
| `clock` | monotônico | Injeção p/ debounce determinístico em teste |

Threshold θ é **setting da aplicação** (vem do custo do erro — Laya/aiidelist):
risco alto => θ alto; a casa usa 0.90 + δ=0.05 para escalação.

## Histerese (anti-oscilação)

Estado por template: `neutro` → `proposto` → `neutro`…

- **soa**: `neutro` e `p >= θ+δ` → evento `acao: "propor"`, transicoes++
- **silencia**: `proposto` e `p <= θ-δ` → transicoes++ (SEM evento — a
  proposta caiu; o consumidor infere pela próxima proposta)
- **banda morta**: todo o resto → `suppressed_histerese++`

Oscilação 0.96/0.94 com θ=0.90/δ=0.05: soa uma vez (0.97), depois a
oscilação inteira vive na banda morta — zero transição, zero evento novo.

## Evidência pinada

`evidencia_trecho` = últimos 200 chars da janela no momento do disparo.
A decisão nunca viaja sem a fonte (invariante do caso clínico do LinkedIn:
"evidência-fonte pinada ao lado de cada rota").

## Evento (contrato)

```json
{"seq": 1, "ts": "2026-09-25T14:03:22.481", "template": "watchdog.urgency",
 "decisao": "notificar", "prob": 0.96, "evidencia_trecho": "...",
 "acao": "propor"}
```

- `seq` monotônico; `ts` wall-clock (fora do contrato de idempotência —
  precedente golden_eval).
- `acao` é SEMPRE `"propor"` — o motor nunca executa ação.

## Contadores (auditoria — nunca resetam)

| Counter | Quando incrementa |
|---|---|
| `feed_calls` | cada `feed()` (chunk vazio conta, não acumula) |
| `malha_calls` | cada POST à malha (1 por template por disparo) |
| `transicoes` | cada mudança de estado (soar OU silenciar) |
| `suppressed_debounce` | gate temporal segurou o disparo |
| `suppressed_histerese` | prob caiu na banda morta (não transitou) |
| `offline_skips` | malha morta/resposta incompleta (fail-closed) |

Razão de auditoria: `malha_calls / feed_calls` mede o quanto o coalescing
economizou; `eventos / transicoes` mede proporções vs silenciamentos.

## Snapshot (contrato de saída)

```json
{"skill": "decisao-continua", "counters": {...}, "estados": {...},
 "eventos": 2, "exit_status": "ok"}
```

`exit_status: failed` se qualquer invariante de sanidade quebrar
(seq ≠ len(eventos), counter negativo, estado fora de neutro|proposto).

## Fail-closed offline

`_consultar_malha` (POST real) e qualquer `consultar` injetado passam pelo
mesmo gate `_resposta_valida`: precisa de `decisao` não-None e `prob`
numérico em [0,1]. Qualquer coisa incompleta = `offline_skips++`, zero
evento, zero traceback — o loop segue vivo e auditável.

## CLI

```
mecanica.py [--stream FILE] [--janela N] [--selftest]
```

- `--stream FILE`: 1 chunk por linha; sem a flag, lê stdin.
- Eventos saem como JSONL no **stdout**; o snapshot de auditoria vai no
  **stderr** (a fila fica limpa para pipes).
- `--selftest`: bateria 100% offline (stubs injetados + url morta para o
  fail-closed real); imprime `PASS` por check + `SELFTEST OK`, exit 0.

## Regras de validação

- `ConfigError` (ValueError): window/slide <= 0, debounce < 0, histerese
  fora de (0,1), templates vazio/malformado, threshold fora de [0,1].
- `TypeError`: `feed()` de não-str.
- Testes: `tests/test_decisao_continua.py` — coalescing, debounce,
  histerese, evidência, fail-closed, idempotência, contadores, contrato,
  CLI e higiene (stdlib pura, frontmatter, quarteto, R8 no conceito).
