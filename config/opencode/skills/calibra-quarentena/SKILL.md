---
name: calibra-quarentena
description: "Middleware global de ABSTENÇÃO por template (FORJA #7."
mode: skill
tags: "calibracao, abstencao, quarentena, jev, malha, fail-closed, forja"
origin: forja #7 — newsletter semanal proposta 7 (2026-09-29)
metadata:
  category: methodology
  version: 1.0.0
  date: 2026-09-29
  author: Executor-F4 (FORJA #7)
  motor: determinístico, stdlib pura, offline (não precisa de :9198 para gate/replay)
---

# calibra-quarentena — Abstenção por template sobre a calibração medida

## O GAP (medido, não opinado)

A calibração da malha JEV foi medida na semana 22-29/09 (golden-121 + consolidada) mas
**ninguém consumia** na hora da decisão. Resultado em disco: 16 exemplos com confiança
≥0.9 errados no golden-121, pior com **conf 0.9984 errada**; bins medidos com conf média
0.9746 e **acurácia 0.0** (gateb.policy). Decisões mal-calibradas transitavam como se
calibradas fossem. Este middleware é o consumidor faltante.

## Regra do gate (fail-closed, ordem estrita)

| # | Condição | Veredito | Motivo |
|---|---|---|---|
| 1 | template fora da tabela | ABSTENCAO | `template_sem_calibracao` |
| 2 | entry com `rotulados == 0` | ABSTENCAO | `sem_calibracao_rotulada` |
| 3 | entry com `n < n_min` (5) | ABSTENCAO | `n_insuficiente` |
| 4 | entry com `acuracia_empirica < limiar` (0.5) | ABSTENCAO | `acuracia_abaixo_limiar` |
| 5 | senão | PROSSEGUE | `ok_calibrado` (track record anexado) |

- **Limiar 0.5**: abaixo de uma moeda justa o template é pior que aleatório — não transita
  como calibrado. Piso quantitativo, não gosto.
- Template com várias questions (ex.: aprendiz.actionable): o gate avalia TODAS as entries
  e falha se QUALQUER uma falhar (pior entry governa — conservador).
- **ABSTENCAO não silencia**: `decisao_original` sempre preservada no envelope; o
  consumidor decide o fallback (sombra/heurístico/humano) — jamais usa como autoritativa.
- PROSSEGUE = trânsito CALIBRADO: a decisão leva junto `acuracia_empirica` + `n` reais.

## Como usar

```bash
SKILL="programas de apoio/opencode/config/opencode/skills/calibra-quarentena"
python3 "$SKILL/mecanica.py" --gate gateb.policy --confianca 0.9746 --decisao '{"conforme": false}'
python3 "$SKILL/mecanica.py" --replay          # golden-121 REAL (bruto em disco)
python3 "$SKILL/mecanica.py" --fixture          # sintético seed 20260923, reproduzível
python3 "$SKILL/mecanica.py" --verify-table     # tabela x evidência bruta (anti-invenção)
python3 "$SKILL/mecanica.py" --selftest         # bateria TDD 14 checks
```

Consumo programático: `gate(template, decisao, confianca, config={"n_min": 20})` → envelope
(contrato físico: `schema.gbnf`).

## Ponto de encaixe exato (documentado; NADA mutado fora desta skill)

1. **jev-mesh/tooling/mesh.py::consultar() — linhas 70-72** (o encaixe principal): quando
   `spec["status"] == "validado"`, a malha retorna `decisao: results` direto. Encaixe:
   envolver esse retorno com `calibra_quarentena.gate(template, results, conf)` —
   PROSSEGUE transita; ABSTENCAO desce `decisao: null` + envelope no campo `aviso`
   (mesmo contrato `decisao:null` que a sombra já usa, exit 0). Sem mutação: enquanto a
   revisão humana não aprovar (R103), consumidores importam `gate()` explicitamente.
2. **jev-eval/golden_eval.py** — terceiro braço do A/B: `baseline | jev | jev+quarentena`
   (o `--replay` desta skill já reproduz o braço novo offline sobre o mesmo jsonl; a
   incorporação formal ao golden_eval é mudança de skill alheia — documentada, não feita).
3. **jev-mesh/tooling/calibrate.py** — PRODUTOR da tabela (n/acc/Brier/ECE/bins a partir de
   golden+shadow). Esta skill é o CONSUMIDOR. Fluxo vivo: calibrate.py mede → tabela
   `.json` atualizada (com provenance) → gate consome → `--verify-table` fecha o ciclo
   anti-drift.

Nenhum arquivo de jev-mesh/jev-eval foi tocado (auditável por git status).

## Tabela + anti-invenção

`gabarito.json`: números EXTRAÍDOS da evidência (claim_com_evidencia), cada fonte
com path+sha256: golden-121 (braço JEV, `2026-09-23-jev-golden-eval.jsonl`,
sha256 c57f7018…84ec) e consolidada (bins dos FPs + entries sem rótulo,
sha256 105246d3…2bde). `--verify-table` recomputa n/acurácia do bruto e FALHA se driftar.
Se a tabela não existisse: schema+fixture e `claim_sem_evidencia` (nunca inventar número).

## Resultado medido (stdout real, 2026-09-29)

REPLAY REAL golden-121 (bruto em disco, braço JEV):

- sinal puro: **0.4463** (54/121) — o baseline 0.446 da newsletter, confirmado
- quarentena: PROSSEGUE 57 (seletiva **0.5965**, cobertura 47.1%) | ABSTENCAO 64
- **delta seletiva +15.02pp · composto050 +9.92pp · abst→baseline +26.45pp** (braço
  baseline do MESMO run, id a id — medido, não estimado)
- FPs conf≥0.9 errados: **16 → 6** transitando (pior conf errada 0.9984)
- templates em quarentena: custo.rota, gatea.route, gateb.done, gateb.grounded, gateb.policy

FIXTURE SINTÉTICA (seed 20260923, n=2400, parâmetros REAIS da tabela): seletiva **+11.60pp**,
composto050 **+7.25pp**, digest reproduzível `f90d31b3…`. Teste da newsletter (≥5pp) PASSA
nos dois cenários e nos dois critérios (seletivo E composto — não é métrica gameada).

**DÉFICIT REAL**: estes números são replay da medição 2026-09-25T00:51 (golden-121) + fixture.
O déficit real exige RE-RUN DA MALHA ao golden vivo:

```bash
python3 "programas de apoio/opencode/config/opencode/skills/jev-eval/golden_eval.py"          # A/B golden
python3 "programas de apoio/opencode/config/opencode/skills/jev-mesh/tooling/calibrate.py" --shadow "{{WORKSPACE}}/cerebro com IA/benchmarks/mesh-shadow.jsonl" --out-md calib.md
python3 "programas de apoio/opencode/config/opencode/skills/calibra-quarentena/mecanica.py" --verify-table
```

Limitação honesta: cobertura cai para 47% — abstinência tem custo operacional (fallback por
decisão abstida); o braço abst→baseline (+26.45pp) mostra que o fallback determinístico já
supera o sinal puro. Resíduo: 6 FPs confiantes vêm de templates ACIMA de 0.5 (estado.*,
gatea.injection) — quarentena por BIN de confiança (bins já medidos) é a extensão natural.

## Quarteto (R85) + bateria

- `SKILL.md` — esta ontologia (regra, encaixe, números, re-run).
- `gabarito.json` — tabela de calibração REAL + schema + config + provenance.
- `mecanica.py` — motor: gate/replay/fixture/verify/selftest (offline, stdlib).
- `schema.gbnf` — barreira física do envelope (R81/R82).
- `test_calibra_quarentena.py` — bateria TDD write-first (14 checks; RED→GREEN registrado).

---
## Delta 2026-10-01 — quant-agentic-gate
- fonte: https://youtu.be/eP5vWPrx1MM
- principio: Quants baixos (IQ2_XXS) colapsam em tasks agênticas (testes 3/13/18/20 falharam) — o gate de calibração precisa de uma classe por quant quando a task é agêntica.
- aplica-em: skills/calibra-quarentena/SKILL.md — §Regra do gate (fail-closed, ordem estrita)
---
