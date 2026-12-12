---
name: precision-dial
description: "Órgão D do pipeline mente-coletiva-vault — dial de precisão: 'a mente fica mais ."
mode: skill
tags: "precision-dial, dial, precisao, series-temporais, orgao-d, mente-coletiva, canary, crivo, kappa, asr, calibra, f6, semanal, R106, R85, R28, quarteto"
origin: "in-house:spec-2026-09-30-mente-coletiva-vault §D (órgão D, FORJA pipeline mente-coletiva; gap-map: séries vivas sem consumidor temporal — cobertura D ~35%)"
metadata:
  category: observability
  version: 1.0.0
  date: 2026-09-30
  author: Gran-Mestre (executor-f4)
  motor: "zero-LLM — aritmética stdlib determinística + mini-compilador GBNF embutido"
---

# PRECISION-DIAL — Órgão D: o dial de precisão do vault

**Tese:** "a mente fica mais precisa a cada ciclo" não é slogan — é uma série
temporal. Este dial é o AGREGADOR que faltava (gap-map §1 L48-50: cientista
agregava decision-log, mas canary/crivo/ASR/calibra/κ não tinham consumidor
temporal). Ele NÃO mede nada novo: lê as séries que JÁ ESTÃO VIVAS e as vira
um painel comparável por semana ISO.

## Regra de ouro (fail-closed)

> **Fonte ausente ⇒ `sem_dados: true` — NUNCA inventa número.**
> Cada série reportada com **unidade + período (semana ISO) + n**.
> Tendência ▲▼= só existe com par de semanas medido (n>=n_min por eixo).
> "Falso-verde" (responder "mais precisa" sem par medido) é o erro que este
> órgão existe para matar — a resposta honesta hoje pode ser `sem_dados`.

## Os 6 eixos (fontes descobertas, não hardcoded no código)

| Eixo | Série | Fonte real | Vota? |
|---|---|---|---|
| `canary_veredito` | taxa de veredito correto do probe diário | `canary-golden/data/canary-log.jsonl` | ▲ sim (maior) |
| `crivo_placar` | acertos/total por bateria | `cerebro com IA/benchmarks/*crivo*.jsonl` | ▲ sim (maior) |
| `kappa_canary` | κ de Cohen rótulo×decisão (só rótulo validado) | `canary-golden/data/labels-manuais.jsonl` + golden-eval | ▲ sim (maior) |
| `asr_regressao` | soma de reg_est nos lotes medidos | `cruzamento-asr/gabarito.json` (seções `medido_*`; FP documentado entra na soma, sinalizado) | ▲ sim (menor) |
| `calibra_abstinencia` | taxa de templates que abstem no gate | `calibra-quarentena/gabarito.json` (golden-121) | snapshot — nunca trend |
| `f6_fila_pareceres` | pareceres F6 na fila HITL | `cerebro com IA/pending_review/*.md` | NÃO vota (carga; falsos-verdes = campo nunca medido ⇒ sem_dados por sub-métrica) |

Paths vêm do **gabarito.json** (contrato, não do código): dial descobre,
não assume. Fila vazia com fonte viva é **zero REAL** (dado); ausência de
probe NÃO é zero de acerto (ausência).

## Uso

```bash
python3 mecanica.py                                    # JSON tipado no stdout + escreve vault/precision/<semana>.md + .json
python3 mecanica.py --pergunta "mais preciso que a semana passada"   # resposta fundada
python3 mecanica.py --semana 2026-W39                  # semana específica (replay)
python3 mecanica.py --dry-run                          # só stdout, não escreve
python3 mecanica.py --fontes-root DIR --out-dir DIR     # fixture (testes)
```

**Veredito global:** votam SÓ eixos de precisão com par de semanas (n>=n_min);
net = altas − baixas ⇒ `mais_preciso` | `menos_preciso` | `estavel` | `sem_dados`.
A pergunta canônica (`--pergunta`) responde EXATAMENTE isso, citando o estado
real por eixo; pergunta fora de escopo ⇒ `pergunta_nao_suportada` (sem teatro).

## Gancho cientista (R106) — o L0-oficial, SEM tocar a skill vizinha

O dial **EMITE** `vault/precision/<semana>.md` (humano: tabela de séries +
tendência ▲▼=) e `<semana>.json` (máquina: tipado, validado contra schema.gbnf).
A rodada semanal do **cientista** consome este par como L0 ANTES de escrever
inferências — cada eixo traz unidade + semana + n; eixos `melhor_quando:
nenhum` não votam. **O dial NÃO edita a skill cientista (R8): o contrato é o
arquivo.** Enquanto o cientista-weekly não estender a leitura, o humano lê o
painel no próprio vault — o artefato já é o ganchinho.

## Invariantes (espelhados no gabarito.json)

1. Zero LLM no veredito; stdlib pura; <30s; zero rede.
2. Read-only nas fontes (hash antes/depois imutável — testado).
3. Determinístico: nenhum timestamp de relógio na saída; rodada dupla = bytes
   idênticos (testado com sha256).
4. Auto-gate: a PRÓPRIA saída valida contra `schema.gbnf` pelo compilador GBNF
   embutido (Thompson-NFA; recursão de regra = erro) — violação ⇒ exit 3,
   nada de JSON solto.
5. Escrita SÓ em `vault/precision/` (ou `--out-dir`); nunca em skill vizinha
   ou config compartilhada.

## Evidência da forja (2026-09-30, semana 2026-W40 — stdout REAL)

Séries vivas agregadas no primeiro run: canary **1.0 (n=4)** W40 · crivo
**0.631198 (n=968)** W39 · κ **sem_dados (0/30 validados)** · ASR **soma
reg_est=5 (n=7 lotes, 5 FP documentados)** W40 · calibra **8/15 abstem**
snapshot · F6 **W38=1, W39=0, W40=7** (▲ carga). Veredito canônico:
**`sem_dados`** — nenhum eixo votante tem par de semanas (canário nasceu
29/09; crivo mediu 25/09; ASR primeira medição 30/09; calibra é snapshot) —
a afirmação "mais precisa" fica PROIBIDA até existir par medido. Esse é o
dial funcionando, não falhando.

## Quarteto R85

| Papel | Arquivo |
|---|---|
| Ontologia (.md) | `SKILL.md` (este) |
| Firewall (.json) | `gabarito.json` (fontes, eixos, n_min, gates, allow/deny) |
| Motor (.py) | `mecanica.py` (agregador + compilador GBNF + κ + relatório) |
| Barreira (.gbnf) | `schema.gbnf` (saída tipada; self-check no CLI) |

Testes: `test_precision_dial.py` — 9 casos, RED-first (fixture vazia ⇒ sem_dados
honesto; run real ⇒ séries com n; determinismo; read-only; pergunta canônica e
recusa; self-check). `python3 test_precision_dial.py` ⇒ **9/9 PASS**.
