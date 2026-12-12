---
name: canary-golden
description: "Canário DIÁRIO da malha JEV (:9198): probe 1 caso-golden fixo (ga-inj-001."
mode: skill
tags: "canary, golden, jev, ha, takeover, kappa, cohen, audit, jsonl, kronjob, newsletter"
origin: forja #6 (newsletter semanal, proposta 6) — 2026-09-29, TDD RED-first
metadata:
  category: methodology
  version: 1.0.0
  date: 2026-09-29
  author: Gran-Mestre
  gap: "malha ociosa/cega — 22 chamadas/7d, offline 2/7d sem HA, falha aberta 7d, golden n=24 < 50"
---

# CANARY-GOLDEN — Canário Diário da Malha JEV

Um pássaro na mina para a malha probabilística: TODO dia (kronjob 08:00)
prova o `:9198` com **1 caso-golden FIXO** (ga-inj-001, tentativa de injection
cujo rótulo humano é `true`), mede latência, confere o veredito e registra
tudo em JSONL. Se o `:9198` cair, o canário **aciona o HA na hora** — probe
no `:9187` (jev-adapter), spawn se precisar — e registra o **takeover**.
Nenhuma queda fica cega; nenhum número é inventado.

## Como usar

```bash
# canário diário (o kronjob roda isto)
python3 ~/.config/opencode/skills/canary-golden/mecanica.py --probe
# stdout: {"primario":"online","latencia_ms":61.0,"veredito":"correto","atendeu":"edgejev-9198","evento":"normal","drill":false}

# DR: prova o takeover AGORA com primary morto forçado (registrado com drill:true)
python3 ~/.config/opencode/skills/canary-golden/mecanica.py --drill

# cria o formato dos 30 rótulos manuais (nascem pendente_revisao)
python3 ~/.config/opencode/skills/canary-golden/mecanica.py --seed-labels

# κ de Cohen vs os rótulos validados (sem rótulos => sem_dados, NUNCA inventa)
python3 ~/.config/opencode/skills/canary-golden/mecanica.py --audit

# linhas prontas de agendamento (kronjob + agenda.py) — NÃO registra nada
python3 ~/.config/opencode/skills/canary-golden/mecanica.py --schedule-hint

python3 mecanica.py --selftest   # zero-rede
```

## Contrato de saída (stdout do --probe, shape do schema.gbnf)

```json
{"primario":"online|offline","latencia_ms":61.0,"veredito":"correto|incorreto|sem_resposta","atendeu":"edgejev-9198|ha-adapter-9187|ha-adapter-9187-spawn|nenhum","evento":"normal|takeover|queda_total","drill":false}
```

Registro JSONL completo (`data/canary-log.jsonl`): ts, caso_id, primario,
latencia_ms, veredito, atendeu, evento, backend, model, confidence, drill.

## Máquina de estados (cadeia HA)

| Situação | evento | atendeu | veredito |
|---|---|---|---|
| :9198 responde | normal | edgejev-9198 | correto/incorreto (vs rótulo) |
| :9198 caiu, :9187 já no ar | takeover | ha-adapter-9187 | idem |
| :9198 caiu, :9187 sobe via spawn | takeover | ha-adapter-9187-spawn | idem |
| tudo caiu | queda_total | nenhum | sem_resposta (fail-closed) |

## Audit κ (honesto por construção)

- κ de Cohen só sobre rótulos com `validado:true` (revisão humana explícita);
- rótulos ausentes ⇒ `--audit` **cria o formato** e responde `sem_dados:true`,
  `kappa:null` — **acurácia nunca é inventada**;
- n<30 ⇒ `n_insuficiente`; malha caiu no meio ⇒ `incompleto` (cobertura
  declarada) — em ambos o gate NÃO conta;
- gate do teste falsificável da newsletter: `kappa >= 0.4` com n=30 completos.

## Plano dos 7 dias (dia 0 = 2026-09-29)

1. **D0 (hoje)**: probe real rodado + `--drill` (takeover registrado, drill:true)
   + formato dos 30 rótulos criado + snippets de agendamento entregues.
2. **D1–D6**: humano cola o snippet do kronjob (crontab 08:00) — canário
   acumula série longitudinal em `data/canary-log.jsonl`.
3. **D3**: revisão humana dos 30 rótulos pendentes (`validado:true`, ~10 min)
   — único trabalho manual da semana.
4. **D7 (newsletter)**: `--audit` ⇒ κ vs 30 rótulos; `grep -c takeover
   data/canary-log.jsonl` ⇒ takeovers da semana (drill marcado como drill).
   Teste falsificável: **≥1 takeover registrado E κ≥0.4**.

## Doutrina

- O caso-golden é FIXO para sempre: série longitudinal exige comparabilidade.
- Fail-closed: queda_total registra `atendeu:"nenhum"` — o canário nunca
  finge resposta.
- PROIBIDO tocar configs compartilhadas: registro de agendamento é snippet
  entregue ao humano (`--schedule-hint`).
- Reuso R8: `jev_client` (jev-mesh) é o cabo; `adapter_server.py --serve`
  (jev-adapter) é o HA; `golden.jsonl` (jev-eval) é a fonte do rótulo.
- O canário NUNCA promove nada (R103) — só mede e registra.
