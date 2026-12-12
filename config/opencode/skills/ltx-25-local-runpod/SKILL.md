---
name: ltx-25-local-runpod
description: "Receita pattern-only do LTX 2. Gatilhos: \\\"ltx\\\", \\\"ltx 2.5\\\", \\\"runpod video\\\"."
origin: "delta c-h3.json real (2026-09-30): 2026-09-30-c-h3-ltx25-velocidade-doutrina + 2026-09-30-c-h3-ltx25-escada-vram, fonte video -Sn-Q0RDpp0"
category: video
mode: skill
metadata:
  version: 1.0.0
  date: 2026-09-30
  quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
  depends_on: skills/video-local (doutrina distilled-first, sem acoplamento em runtime)
---

# ltx-25-local-runpod — receita LTX 2.5 (pattern, nao run)

Pattern pesquisado de video aberto. NAO executa render. NAO baixa pesos.
Se os pesos nao estao no disco local, a mecanica RECUSA (fail-closed).

## 1. Base auditavel (delta real, sem invencao)

- `2026-09-30-c-h3-ltx25-velocidade-doutrina` (confianca 0.9, claim COM
  evidencia): "ele gera os videos ... 8 passos muito rapido ... mais tempo
  decodificando do que gerando ... 2.032 segundos para gerar" — 8s-video em
  ~8 passos, qualidade 0.9, gargalo vira o DECODE nao o sampling.
- `2026-09-30-c-h3-ltx25-escada-vram` (confianca 0.7, claim SEM evidencia =
  hipotese ate medicao local): "minimo de 48G de VRAM ... modelo 28 ...
  menor que o modelo cheio ... cheio acima de 80 Gigas ... L40S 1 dolar/h".
- Contraexemplos registrados: velocidade varia com qualidade (0.9 vs 1.2 vs
  2MP); decode pode dominar wall time; precos RunPod e do autor, nao medidos
  no harness; site oficial tem vies de vendedor.

## 2. Escada de hardware (do delta, status honesto)

| degrau | requisito (claim do autor) | status |
|---|---|---|
| destilado (~28, qualidade boa) | 48GB-class (L40S ~US$1/h) | HIPOTESE ate medicao local |
| full BF16 | 80GB+ | HIPOTESE ate medicao local |
| Vega Pro VII 16GB local | NAO_VERIFICADO (nenhum numero LTX medido aqui) | recusa_escopo por padrao |

Regra: numero de VRAM do autor NUNCA vira veredito local. O orcamento segue
a doutrina distilled-first de `video-local`: sampling e decode orcados como
termos SEPARADOS (no LTX o decode domina).

## 3. Os 3 workflows canonicos (receita, nao execucao)

1. **T2V** — texto -> video (prototipagem rapida, latencia manda).
2. **I2V** — imagem + texto -> video (1 frame ancora).
3. **first-last-frame** — frame inicial + frame final + texto (shot controlado).

`mecanica.py --modo <t2v|i2v|first-last-frame>` valida o modo e CHECA os
pesos antes de qualquer receita: sem pesos no disco => `recusa_escopo`
"pesos fora do disco local" (exit 1), nunca receita cega.

## 4. Alavanca de tempo: ~8 passos de difusao (onde aplicar)

- Aplicar NO estagio de sampling (difusao), nao no decode nem no upscale.
- ~8 passos e alavanca de LATENCIA (prototipagem rapida); fidelidade maxima
  continua com H3/Wan 2.2 TI2V (criterio: latencia manda => LTX; fidelidade
  manda => H3/Wan).
- Se o wall time nao cair com menos passos, o gargalo e o DECODE — medir os
  dois termos separados antes de culpar o sampler.

## 5. Prompt-enhancer LLM (OPCIONAL, nunca obrigatorio)

- Flag on/off na receita. Template do autor propoe `HF_TOKEN` env +
  prompt-enhancer LLM opcional + flag BF16/full.
- Sem o enhancer a receita continua valida; com o enhancer, o custo de
  latencia do LLM entra no orcamento como termo proprio.

## 6. Template RunPod (receita OPCIONAL, nao dependencia)

- GPU sugerida pelo autor: L40S (~US$1/h, claim do autor).
- Env: `HF_TOKEN` (pesos gated). Flags: destilado vs full BF16,
  enhancer on/off, workflow (t2v/i2v/first-last-frame).
- Esta skill NAO depende de RunPod, NAO chama API, NAO sobe pod — e apenas
  o espelho do template para quando o repo entrar no inventario.

## UI

N/A (skill pattern-only, sem UI).

## Uso

```bash
cd skills/ltx-25-local-runpod
python3 mecanica.py --selfcheck          # exit 0: gabarito+schema validos
python3 mecanica.py --modo t2v           # checa pesos; sem pesos => recusa_escopo exit 1
python3 mecanica.py --modo i2v --weights-path /path/pesos-ltx25
python3 mecanica.py --modo first-last-frame --steps 8
```

Decisao tipada (schema.gbnf): `{veredito, modo, pesos_ok, motivo}` onde
`veredito ∈ {receita_ok, recusa_escopo}`.
