---
tags: "conceito, snn-conectoma, kiaza, loteF, orgao-f"
data: 2026-10-22
---

# CONCEITO — kiaza: motor LIF do conectoma Drosophila (órgão F v2)

## Ontologia
- **Neurônio** (138.639, FlyWire v783): índice 0..N; estado `v` (membrana, mV), `g`
  (condutância sináptica, mV), `refr` (steps refratários restantes).
- **Sinapse** (15.091.983): aresta (pre→post) com peso = `Excitatory × Connectivity ×
  w_syn` — **com sinal**; `Excitatory` é previsão FlyWire, corrigível pela literatura.
- **Spike**: evento discreto em step dt=0,1ms; entrega às sinapses de saída após
  delay global 18 steps (1,8ms); `g += w` no alvo.
- **Refratário** (unless-refractory, 22 steps/2,2ms): spikes que chegam no período
  são DESCARTADOS — fidelidade Brian2 (Shiu 2024).
- **Estímulo**: PoissonInput por população (rate Hz) — soma `w_syn×f_poi` direto em
  `v` do alvo (optogenética simulada, como o paper).
- **Populações nomeadas** (do TSV oficial flyconnectome): `sugar_left/right`
  (GRNs doces: cell_class=gustatory, sub_class startswith sugar — LB3b/c),
  `LPLC2_left/right` (detecção de looming), `il3LN6_left/right` (o neurônio do
  bug histórico), `proboscis` (24 motoneuronas MN1-13 equivalentes), `descending`
  (1.303), `ascending`, índices livres.
- **Reflexo**: padrão estímulo→readout que EMERGA do wiring (não programado).
  Medidos na casa: LPLC2→113 descendentes ativos (vs 4 no wiring shuffled);
  sugar→13 probóscide MN (vs 0 baseline).
- **Correção de dados (chave)**: transformação idempotente ligável no extrator.
  `nt_ground_truth`: sinal de saída ditado pelo `known_nt` da literatura (corrige
  9.666 neurônios, incluindo o bug il3LN6 — assimetria L/R 18,6×→1,8×).
  `moduladores`: dopamina/serotonina/octopamina fora da transmissão rápida
  (146.444 sinapses zeradas).
- **Estado cerebral**: (v, g, refr, buf) + RNG seed — serializável (salvar/carregar),
  padrão flytok.save.v1.

## Equações (canônicas, Shiu et al. Nature 2024 — 91% acurácia)
dv/dt = (v₀−v+g)/t_mbr · dg/dt = −g/τ (unless refractory) · spike: v>v_th → v=v_rst, g=0
v₀=v_rst=−52mV · v_th=−45mV · t_mbr=20ms (Kakaria&deBivort 2017) · τ=5ms (Jürgensen)
refratário 2,2ms (Lazar 2021) · delay 1,8ms (Paul 2015) · w_syn=0,275mV (free param
calibrado do paper) · f_poi=250 · dt=0,1ms (delay=18 steps exatos).

## Plasticidade Hige (v2.1, E-306 — pré-registrado 2026-10-22)
3 fatores: traço pré da KC (decai exp, τ=40ms, +1/spike) × sinal DA global escalar
(a recompensa; gate, sem efeito dinâmico direto) × traço pós do MBON (idem pré).
Com DA>0, a cada 10 steps as 62.261 sinapses KC→MBON deprimem aditivamente em
direção a zero (nunca invertem sinal): Δw = −sign(w)·η·DA·tr_pre·tr_post·Δt_ms.
Regra sem RNG (determinismo R84); estado plástico serializável (flytok.save.v2
com RNG + buf_t). Populações: 5.177 KCs · 96 MBONs · 206 DA.

## Invariantes
1. GPU ZERO; CPU user-space; OMP_NUM_THREADS≤6 default (slots vivos intocados).
2. Determinismo (R84): seed explícita; mesma seed ⇒ spikes bitwise idênticos.
3. Extrator é função PURA: parquet+TSV → npz cache com sha256 no meta.json.
4. Fail-closed: população desconhecida ⇒ erro; budget de tempo no gates (30s).
5. Correções são CHAVES auditáveis — nunca hardcode de IDs.

## Fontes (provenance)
- Conectoma: FlyWire v783 (Dorkenwald et al. 2024) — parquet local do repo
  eonsystemspbc/fly-brain (MIT-licensed companion data).
- Anotações: flyconnectome/flywire_annotations Supplemental_file1 (Schlegel 2024).
- Modelo: philshiu/Drosophila_brain_model (MIT) — Shiu et al. Nature 2024.
- Correções helenizadas de: amthedev/cerebro-mosca (DOI 10.5281/zenodo.23005090)
  — regra estrutural por NT, sem copiar implementação nem IDs.
- Gates replicam padrões de: awesome-fly (controles shuffled), fly-connectome-mujoco
  (E-602), desktop-fly (MaleCNS extract para follow-up locomotor).
