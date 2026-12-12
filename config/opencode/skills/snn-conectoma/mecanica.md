---
tags: "mecanica, snn-conectoma, ignicao, loteF"
data: 2026-10-22
---

# MECÂNICA — ignição da skill snn-conectoma v2

## Pré-requisitos (fail-closed)
1. Cache: `cache/conectoma_v783.npz` + `anotacoes.npz` + `meta.json` (se ausente →
   rodar `extrair` primeiro; depende de numpy+pyarrow).
2. Python 3.10+; CPU user-space; `OMP_NUM_THREADS=6` recomendado (slots vivos
   8083-9198 são intocados e o motor não os afeta).
3. GPU: PROIBIDA por invariantes da casa (kernel 7.2.11-1).

## Comandos (contrato completo no gabarito.json)
```bash
python3 mecanica.py extrair                 # 1ª vez: parquet+TSV → cache (2-3s)
python3 mecanica.py extrair --sem-correcoes # reproduz o bug do modelo original
python3 mecanica.py gates                   # 5 gates, veredito categórico (~60s)
python3 mecanica.py simular '{"estimulos":[{"populacao":"sugar_left","taxa_hz":150}],"duracao_ms":250,"seed":42,"readout":["proboscis"]}'
python3 mecanica.py simular '{"estimulos":[{"populacao":"kenyon","taxa_hz":150}],"plasticidade":{"tipo":"hige","eta":1e-6},"da_janelas":[{"inicio_ms":300,"fim_ms":600}],"duracao_ms":900}'  # v2.1
python3 mecanica.py salvar cache/estado.npz  # serializa o cérebro (flytok.save.v2: RNG+buf_t+plástico)
python3 mecanica.py e306 --analisar *.jsonl  # experimento E-306 (Hige) — ver E306-RECEIPT
```

## Evidência fresca da ignição (2026-10-22, R29)
`gates` → **5/5 PASSOU, PASSOU_CATEGÓRICO**:
- g1 looming: LPLC2→**113** descendentes ativos (wiring real) vs **4** (shuffled) —
  o reflexo de escape EMERGE do cableado; controle negativo calibra.
- g2 açúcar: **13** motoneuronas de probóscide disparam (baseline 0).
- g3 paridade L/R: 407 esq vs 226 dir, razão **1,8** (sem correções o bug original
  dava 8.323 vs 446 = razão 18,6 — a chave `nt_ground_truth` cura o il3LN6).
- g4 determinismo: 1.788 spikes = 1.788 spikes (bitwise, seeds iguais).
- g5 orçamento: 250ms de cérebro-completo em **2,87s** wall CPU (11,5× tempo real,
  motor denso numpy; numba/event-driven = follow-up declarado, ver LIMITES).

## Uso cognitivo (padrão BioReservoir — apoio ao sexteto R111)
Embedding/pergunta → `simular` com Poisson nas populações sensoriais (250ms) →
`ativos_readout` sobre `descending` (1.303) → bias lateral = decisão consultiva.
O JEV :9198 (auto-denominado "tálamo-do-conectoma") consome esse readout sem
acoplamento novo: o CLI é subprocess JSON in/out.

## LIMITES honestos (R29)
- Motor DENSO vectorizado: 11,5× mais lento que tempo real (suficiente para decisões
  consultivas de 250ms; tempo real exige numba/eventos — na fila, E-308).
- Plasticidade Hige (v2.1, E-306): IMPLEMENTADA e medida — ver
  `cerebro com IA/transcricoes/loteF/E306-RECEIPT.md` (régua, κ, veredito).
  É depressão DA-gated de 3 fatores nas 62.261 sinapses KC→MBON; a régua de
  aprendizado é a resposta MBON, não comportamento (o kiaza não tem corpo —
  os +1,88/−0,61 da receita de terceiros são referência provenance, não régua).
- MaleCNS locomotor (desktop-fly extract, 1.045 neurônios) declarado DUAL no
  frontmatter; a ponte cérebro→corpo (MuJoCo/legdynamics) é follow-up.
- FlyWire v783 é cérebro SEM medula — TTMn/GF do VNC não estão presentes; o
  gate de escape usa descendentes como readout (padrão FLY-NAF/doodle-fly).
- Save v2: arquivos v2.0 (flytok.save.v1) carregam sem RNG/estado plástico
  (legado); continuação bitwise exige arquivo v2.1 (bug buf_t corrigido).
