---
name: jev-mesh
description: "Malha JEV (Hefesto MIX 2026-09-23): estatística e probabilidade determinística e."
mode: skill
tags: "jev, mesh, probabilidade, triagem, sombra, cognicao, hefesto-mix"
origin: forja hefesto-mix 2026-09-23 (malha universal JEV)
metadata:
  category: methodology
  version: 1.0.0
  date: 2026-09-23
  author: Gran-Mestre
  motor: JEV :9198 (edgejev neural, CPU-only) + fallback nunca-silencioso
---

# JEV-MESH — Malha Probabilística Determinística

Um cabo (`POST :9198/v1/decisions`), N lâminas (1 template por necessidade de
cada componente). A malha NÃO gera prosa, NÃO inventa fatos, NÃO decide em
sombra.

## Como usar

```bash
python3 ~/.config/opencode/skills/jev-mesh/tooling/mesh.py secretario.enrich "me lembra de revisar o plano amanhã"
python3 ~/.config/opencode/skills/jev-mesh/tooling/mesh.py watchdog.urgency "Slot :9095 DOWN persistente apos 2 restarts."
python3 ~/.config/opencode/skills/jev-mesh/tooling/mesh.py aprendiz.actionable "delta: documentar o timer novo"
python3 ~/.config/opencode/skills/jev-mesh/tooling/mesh.py --list
python3 ~/.config/opencode/skills/jev-mesh/tooling/mesh.py --selftest
# Calibração (W2-JEV-CALIB-GOLD): métricas por template a partir de sombra/golden
python3 ~/.config/opencode/skills/jev-mesh/tooling/calibrate.py --shadow "{{WORKSPACE}}/cerebro com IA/benchmarks/mesh-shadow.jsonl" --out-md calib.md
python3 ~/.config/opencode/skills/jev-mesh/tooling/calibrate.py --selftest
```

## Doutrina universal (taxa ms)

Todo nó do ecossistema que exige probabilidade, escolha ou estatística
consulta a malha (ms, CPU-only) em vez de chutar, gerar prosa ou acordar LLM
denso. Nó novo sem template = sombra por padrão; decisão sem calibração = off.

## Nós substituíveis por JEV (W3-JEV-NODES, 2026-09-24)

O JEV pode substituir um LLM **somente quando o nó é pequeno, enumerável e
calibrado**. Todos os templates abaixo nascem em **sombra**; nenhum deles
substitui raciocínio longo, escrita final, refatoração, auditoria de
segurança profunda ou decisão humana.

| Nó | Template | O que o JEV decide | Por que substitui LLM |
|---|---|---|---|
| Tálamo / entrada | `gatea.route` | rota inicial da requisição (`faq`, `simple`, `kb`, `tool`, `llm`) | decisão fechada e barata; evita acordar modelo denso para input trivial |
| Roteamento de custo | `custo.rota` | camada `barato` / `denso` / `humano` | reduz chamadas de LLM denso e mantém CPU-first |
| Secretário | `secretario.intencao` | intenção (`responder`, `registrar`, `agendar`, `pesquisar`, `despachar`) | substitui triagem de prompt por escolha tipada |
| Watchdog / alertas | `watchdog.acao` | ação (`ignorar`, `logar`, `notificar`, `agir`) | decide escalação sem gerar texto |
| Estado: RAG | `estado.rag` | se precisa buscar em base/vault | evita LLM apenas para decidir consulta |
| Estado: Tool | `estado.tool` | se precisa rodar ferramenta/comando | decide branch sem texto livre |
| Estado: Memória | `estado.memoria` | se precisa de histórico/precedente | separa “preciso lembrar?” de “preciso raciocinar?” |

Regra dura: **JEV decide; LLM entende; código executa; humano supervisiona alto risco.**

## Output contract

```yaml
mesh:
  template: "componente.nome"
  status: "validado|sombra"
  results: {...}              # Choice/Score/Noul com confidence
  latency_ms: float
  backend: "edgejev-neural|heuristico*|offline"
  decisao: {...}|null         # null em sombra ou offline
  exit_status: ok|failed
```

Exit codes: `0` ok (inclusive sombra e offline gracioso) · `1` failed
(template inexistente, erro real).

## Regra de promoção sombra → validado

1. ≥50 amostras em `benchmarks/mesh-shadow.jsonl`
2. Acurácia top-1 ≥80% (choice) ou calibração conf×acerto (noul/score)
3. Revisão humana registrada no template (`desde`)
Sem os 3: sombra para sempre. Sem placebo.

### Régua W2 (gates A/B, 2026-09-23) — medida por `tooling/calibrate.py`

- **risco low** (gatea.route, gatea.faq_hit): n ≥ 50 E top-1 ≥ 0.8
- **risco high/tool-gate** (gatea.injection, gateb.done, gateb.policy, gateb.grounded):
  n ≥ 200 E ECE ≤ 0.05 E blocked == false
- Métricas por template: n, top-1, acurácia, Brier, ECE (bins configurável), bins de
  confiança, p50/p95, blocked — a partir de sombra (mesh-shadow.jsonl) e/ou golden
  (2026-09-23-jev-golden-eval.jsonl), rótulos reais quando existirem.
- `pronto` = pronto para **revisão humana** — calibrate NUNCA promove (R103).
- Urgência dos gates: reusa a lâmina validada `watchdog.urgency` (nunca duplicar).
- Golden dataset vivo: `jev-eval/golden.jsonl` (60 exemplos PT-BR/EN rotulados) +
  `jev-eval/golden_eval.py` (A/B baseline vs JEV, fail-closed offline).

## Ativa × passiva

- **Passiva**: chamadas inline (secretario triagem, guard escalação) + sombra.
- **Ativa**: `cognicao_diaria.py` (timer 06:30) — varre deltas/decisões do dia,
  alimenta stats em `benchmarks/` (comida do cientista) e eventos em
  `sessions/sense.jsonl` (comida do hebb).
