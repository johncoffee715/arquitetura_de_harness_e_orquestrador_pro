# JEV-MESH — Mecânica (ignição)

## Chamar a malha
```bash
python3 tooling/mesh.py <componente.template> "<texto>"   # decisão ou sombra
python3 tooling/mesh.py --list                            # templates e status
python3 tooling/mesh.py --selftest                        # 5 verificações
```

## Adicionar lâmina (novo template)
1. Acrescentar em `tooling/templates.json` com `"status": "sombra"`.
2. Rodar `--selftest` (não pode quebrar).
3. Aguardar ≥50 amostras em `benchmarks/mesh-shadow.jsonl`.
4. Promover só com acurácia + revisão humana (`desde`).

## Varredura ativa (cron diário via Hefesto)
`scripts/cognicao_diaria.py` (timer 06:30): sense_digest + sweep sombra dos
deltas/decisões do dia + stats em `benchmarks/` + eventos em `sense.jsonl`.

## Calibração contínua
`benchmarks/mesh-shadow.jsonl` é a matéria-prima do cientista (allowlist +=
esse arquivo): taxa de acerto por template × confiança = régua da promoção.

## Calibração medida (W2-JEV-CALIB-GOLD, 2026-09-23)
```bash
python3 tooling/calibrate.py --shadow ../../../../../cerebro*/benchmarks/mesh-shadow.jsonl
python3 tooling/calibrate.py <golden-eval.jsonl> --bins 10 --out-json c.json --out-md c.md
python3 tooling/calibrate.py --selftest
```
Por template: n · top-1 · acurácia · Brier · ECE (bins configurável) · bins de
confiança · p50/p95 · blocked · promotion_readiness (low n≥50/top1≥0.8;
high/tool-gate n≥200/ECE≤0.05/blocked=false). Rótulos reais (`label`/`expected`)
quando existirem. `pronto` = pronto para revisão humana — NUNCA promove sozinho.
Golden: `jev-eval/golden.jsonl` + `jev-eval/golden_eval.py` (A/B vs JEV :9198,
fail-closed offline, zero promoção).
