---
name: snn-conectoma
description: "Motor LIF user-space (kiaza) do conectoma Drosophila REAL: FlyWire v783 (138.639 neurônios) + extract MaleCNS — reflexos emergentes, correções por chave NT, apoio cognitivo ao sexteto R111."
mode: skill
tags: "snn, conectoma, drosophila, flywire, malecns, lif, kiaza, spike, event-loop, orgao-f, loteF"
origin: "helenizado:loteF-2026-10-22 (v2: fly-brain/philshiu/cerebro-mosca/desktop-fly/awesome-fly/mujoco/flytok; v1: male-cns-v1.0)"
metadata:
  category: feature
  version: 2.1.0
  date: 2026-10-23
  author: Hefesto (dispatcher loteF — FORJA ÓRGÃO F)
  motor: zero-LLM (numpy determinístico CPU user-space)
---

# SNN-CONECTOMA v2.1 — o cérebro sintético REAL (órgão F, lote F)

Motor **kiaza**: simulação LIF user-space do conectoma *Drosophila* **FlyWire v783**
(138.639 neurônios, 15.091.983 sinapses, ~122MB CSR medidos) em CPU — GPU ZERO
(invariante da casa, kernel 7.2.11-1). DUAL: extract locomotor **MaleCNS v1.0**
(1.045 neurônios, desktop-fly) declarado para a ponte cérebro→corpo (follow-up).

## v2.1 (2026-10-23, E-306): o degrau "senciente" — plasticidade Hige
- Regra de 3 fatores (Hige 2015): traço pré KC + sinal DA global + traço pós MBON
  → sinapse KC→MBON deprime (62.261 sinapses). Aprendido persiste: salvar/carregar
  flytok.save.v2 (RNG + buf_t + estado plástico; bug buf_t da v2.0 corrigido).
- Experimento E-306 pré-registrado (R117): régua |Δresposta MBON| ≥ 20%, κ ≥ 0,4,
  n ≥ 30, controles sem-DA/conectoma-shuffled/eligibilidade-shuffled — veredito
  e números em `cerebro com IA/transcricoes/loteF/E306-RECEIPT.md`.
- Gates 5/5 re-auditados pós-mudança: PASSOU_CATEGORICO, números idênticos.

## O que mudou da v1 para v2 (lote F, ordem do dono 22/10)
- v1 era esqueleto Rust contra dump hipotético; **v2 é motor REAL executável**
  contra o conectoma REAL local, com modelo canônico Shiu et al. Nature 2024
  (91% acurácia) e **5/5 gates PASSOU_CATEGÓRICO** (evidência em mecanica.md).
- Correções de dados por CHAVE (helenizadas do cerebro-mosca, sem hardcode):
  `nt_ground_truth` (9.666 neurônios de sinal corrigido — cura o bug il3LN6;
  paridade L/R 18,6×→1,8×) e `moduladores` (146.444 sinapses de DA/5HT/OA fora
  da transmissão rápida).
- Reflexos EMERGEM do wiring (medidos na casa): LPLC2→113 descendentes (shuffled→4);
  açúcar→13 motoneuronas de probóscide (baseline 0).
- CLI `simular` (cortex_step) consumível como subprocess JSON — padrão BioReservoir
  para apoio cognitivo ao sexteto R111 e ao JEV :9198 (o "tálamo-do-conectoma").

## Arquitetura (4 camadas)
```text
[FlyWire v783 parquet + TSV anotações]      [MaleCNS extract — follow-up]
        │  (1) EXTRATOR — funções puras, chaves de correção, sha256
        ▼
[CSR: row_ptr/col/w COM SINAL ×w_syn]  → cache npz 49MB (~1% da RAM de 64GB)
        │  (2) MOTOR LIF kiaza — dt=0,1ms · delay 18 steps · refratário 22 steps
        ▼
[spikes → (3) READOUT: descendentes/MN/populações → (4) decisão consultiva JEV]
```

## Quarteto (R85/R91)
- `conceito.md` — ontologia + equações canônicas + provenance das 7 fontes.
- `gabarito.json` — firewall de tipos do CLI (R77) + allow/deny.
- `mecanica.md` — ignição, evidência fresca dos gates, usos, LIMITES honestos.
- `mecanica.py` — o motor (extrair/simular/gates/salvar/carregar).

## Ignição rápida
```bash
python3 mecanica.py extrair   # 1ª vez (~3s)
python3 mecanica.py gates     # 5/5 PASSOU_CATEGÓRICO (~60s, evidência R29)
python3 mecanica.py simular '{"estimulos":[{"populacao":"sugar_left","taxa_hz":150}],"duracao_ms":250,"readout":["proboscis"]}'
```

## Restrições duras
- **user-space only** · GPU ZERO · OMP≤6 threads · slots 8083-9198 intocados.
- Determinismo R84: seed explícita, spikes bitwise reproduzíveis.
- Nunca mutar os parquet/TSV originais; correções só por chave no extrator.
- v1 legada preservada: `esqueleto/event_loop.rs` (referência Rust zero-cost),
  `parser/csr.py` (parser CSV genérico), `spec-parser-csr.md`.

## Ver também
- `cerebro com IA/transcricoes/loteF/` — decompilação/autofagia das 7 fontes.
- `cerebro com IA/aprendizados/2026-10-22-supra-sumo-loteF-cerebro-sintetico.md`.
- Follow-ups declarados: punição (PPL1/aversivo — o E-306 mediu só recompensa),
  numba/event-driven (tempo real), ponte locomotor MaleCNS, medula BANC v888
  (~1GB, fora de escopo).
