---
name: sono-cognitivo
description: "Órgão E do pipeline mente-coletiva-vault — cognição INERTE: o sono cognitivo tra."
mode: skill
tags: "sono-cognitivo, sono, orgao-e, mente-coletiva, idle-gate, homeostase, consolidacao, orfaos, sonho, contradicoes, hitl, r85, r108, r8, quarteto"
origin: "in-house:spec cerebro com IA/pipeline/2026-09-30-mente-coletiva-vault/SPEC-SONO.md (órgão E, AUTORIZADO modo-autônomo 2026-10-01) — órgãos A-D forjados 2026-09-30 e reusados (R2/R8)"
metadata:
  category: eventos
  version: 1.0.0
  date: 2026-10-01
  author: Gran-Mestre (executor-f4)
  motor: "zero-LLM — stdlib determinística + subprocess duck-typed nos órgãos A-D"
---

# SONO-COGNITIVO — Órgão E: a cognição que trabalha quando ninguém vê

**Tese (dono, 2026-10-01):** cérebro bio-natural tem cognição inerte (default-mode
network / sono): consolida, liga órfãos, repete padrões, poda — SEM estímulo
externo. O vault-brain até agora só REAGE. Este órgão é a cognição de fundo:
roda quando a casa está ociosa, **nunca enquanto há trabalho quente**.

## Regras de ouro (homeostase — o que torna "inerte" seguro)

1. **Idle-gate primeiro** (`gate`): 4 sondas em <5s — processos opencode
   (`/proc/*/comm`), carga CPU (`/proc/loadavg` ≥ max(2, cpus×0,25)), fila
   ComfyUI (`GET :8189/queue`; **servidor morto ⇒ livre** — nada renderizando),
   thrash (`/proc/vmstat` pswpin/pswpout >2048 pg/s ou swap >85%).
   **Fail-closed à toa nunca: dado ausente ⇒ NÃO-ocioso — o sono espera.**
2. **Energia**: `os.nice(19)`; teto duro de tempo (`time.monotonic`, default
   20min) — estourou ⇒ checkpoint e sai limpo (`budget_excedido`, exit 0);
   1 thread; zero GPU direto.
3. **Mutação produtiva = ZERO**: tudo que produz é PROPOSTA em
   `pending_review/`, fila em `aprendizados/inbox/` ou telemetria em `events/`.
   Nunca edita nota de conteúdo; nunca deleta; nunca registra cron/daemon
   (agendamento é registro MANUAL do dono no cronjobs.json do cron-guard).
4. **Self-gate R85**: a própria saída JSON é validada contra `schema.gbnf`
   (compilador importado de h3-cost-gate, R2); violação ⇒ exit 3, nada solto.

## CLI (quarteto completo: SKILL.md · gabarito.json · mecanica.py · schema.gbnf)

```
python3 mecanica.py gate    [--fixture DIR]            # {ocioso, motivos[]} <5s; exit 0=ocioso/1=não
python3 mecanica.py ciclo   [--budget S] [--forca] [--etapas ...] [--dial-dry-run] [--data D]
python3 mecanica.py sonho   [--dias N] [--max-pares N] [--data D]
python3 mecanica.py selftest
```

### Ciclo (6 etapas, checkpoint após cada uma, caps por etapa no gabarito)
| etapa | o que faz | escreve |
|---|---|---|
| replay | `vault-reactor --once` (dreno da espinha, R8) | (domínio do reactor) |
| mineracao | freq por origem/tipo da espinha do dia | nada (vai pro relatório) |
| orfaos | 0 backlinks no vault ⇒ proposta de ≤3 links/nota, máx 10 | `pending_review/sono-links-*.md` |
| inbox_promocao | `fonte:` citada + idade ⇒ fila de promoção R108 | `aprendizados/inbox/fila-promocao.jsonl` |
| sync | `llms-harness build --forcar` em /tmp; drift de sha ⇒ **evento SYNC_ESPELHO** | `events/` (+humano decide rebuild) |
| dial | `precision-dial --semana atual` | `vault/precision/` (ou `--dry-run`) |

Relatório da corrida: `pending_review/sono-YYYY-MM-DD.md` (corridas do mesmo
dia = seções append). Checkpoint: `data/checkpoint.json` (privado da skill).

### Sonho (síntese criativa barata, 1/semana)
Grep simples de marcadores nas notas da semana (`aprendizados/*.md`):
NEG `recusa/beco sem saída/refutado/morto/inválido/...` × POS
`reaberto/vivo/viável/sucesso/...` — polaridade stem×2 + corpo; par = nota
POS **posterior** × NEG **anterior** com ≥1 token de título comum (bônus 1000
se `supersedes:` declara o link — o caso canon da casa: **H3 beco 27/09 morto
× 30/09 reaberto**). Saída: `pending_review/sonho-YYYY-MM-DD.md`, máx 5 pares,
quotes ≤20 palavras com path:linha reais, idempotente por dia.
**O sonho NUNCA conclui — apresenta ao HUMANO.**

## Telemetria (espinha, órgão A)
1 evento por corrida, duck-typed: `event-spine emit` → `vault-io-lock evento`
→ append direto COM AVISO. Tipos: `SLEEP_CICLO`, `SLEEP_SONHO`, `SYNC_ESPELHO`
(drift de bundle). Origem: `sono-cognitivo`.

## Agendamento (registro MANUAL do dono — a skill NUNCA se auto-registra)

No `scripts/cron-guard/cronjobs.json` (manifesto do cron-guard, fonte única):

```json
"sono-diario":  {"schedule": "0 3 * * *",  "command": "cd '<skills>/sono-cognitivo' && python3 mecanica.py gate && python3 mecanica.py ciclo", "timeout_s": 1500}
"sono-sonho":   {"schedule": "30 3 * * 0", "command": "cd '<skills>/sono-cognitivo' && python3 mecanica.py gate && python3 mecanica.py sonho", "timeout_s": 900}
```

## Prova viva (2026-10-01, forja)
13/13 testes reais (`tests/test_sono.py`): gate quente/frio/fail-closed/<5s/GBNF;
budget=1s sai limpo com checkpoint; adiação por gate; inbox com dedupe; telemetria
rota event_spine; sonho canon dentro/fora da janela + idempotência. Corrida real
no vault: `pending_review/sono-2026-10-01.md` + `sonho-2026-10-01.md`.
%%llms-harness: fim%%

---

## [eventos] vault-reactor
