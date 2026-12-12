---
name: orcamento-llamacpp
description: "Orçamento de VRAM/RAM determinístico para slots de TEXTO llama. Gatilhos: \\\\\\\"cabe na VRAM o LLM\\\\\\\"."
version: 1.0.0
tags: [serving-llama-cpp, R28, R59, R62, R66, R85, R103, R2, R75]
origin: "forja executor-f4 2026-09-30 (ranking do dia #4 — evidências: b4-m6vE0iLzDec D3/D6/D7 board peak 14,33 GB/Q4-KV default/MTP alavanca; b4-_TqziCObVAk D4 vLLM não cabe 8GB/16 tok/s inviável; gm-vWGhX3aeFcg D4/D5 TTFT 45s/gate RAM; casa: R60-v3 compute buffers, manifesto_llm.json auditoria KV por header, llama_budget.py headroom 2GB)"
motor: "aritmética stdlib pura — zero LLM no veredito"
---

# orcamento-llamacpp — orçamento de slots llama.cpp (espelho textual do comfyui-jev)

comfyui-jev é o orçamento determinístico de VRAM de **difusão**; o lado
TEXTUAL da casa não tinha equivalente — fit de 27B-class se descobria no
OOM (gap real do ranking 2026-09-30 #4). Aqui a conta é OFFLINE e vem ANTES
do serve: pesos + KV + MTP + overhead vs board útil, com veredito tipado.

## Uso

```bash
# caso do contrato (default): Qwen3.8-27B IQ3XXS @32k/Q4-KV/MTP3 na Vega 16GB
python3 skills/orcamento-llamacpp/mecanica.py

# GGUF real: bytes EXATOS do header (zero tensor carregado)
python3 skills/orcamento-llamacpp/mecanica.py \
  --gguf "{{WORKSPACE}}/modelos LLM/Qwen_Qwen3.6-35B-A3B-IQ2_XXS.gguf" \
  --ctx 32768 --kv-quant q4_0 --mtp 0

# spec (sem arquivo): tabela bytes/param documentada
python3 skills/orcamento-llamacpp/mecanica.py \
  --spec '{"params_B": 27, "quant": "IQ3_XXS", "arch": "qwen3.8-27b",
           "ctx": 32768, "kv_quant": "q4_0", "mtp": 3}'

# checks do contrato + testes
python3 skills/orcamento-llamacpp/mecanica.py --selftest
python3 skills/orcamento-llamacpp/tests/test_orcamento_llamacpp.py -v
```

Exit codes (fail-closed em 3 níveis): `0` cabe/estreita/offload ·
`1` nao_cabe · `2` entrada inválida (stderr nomeia o campo) ·
`3` saída violou schema.gbnf (bug no motor — nada de JSON solto).

## Veredito (R28 — categórico, 4 saídas)

| Veredito | Quando |
|---|---|
| `cabe` | margem ≥ piso 2048 MB |
| `cabe_margem_estreita` | 0 ≤ margem < 2048 MB |
| `cabe_com_offload` | margem < 0 **e** RAM gate passa (pesos+KV+MTP ≤ RAM − 2048) |
| `nao_cabe` | margem < 0 e RAM estoura; ou (exit 2) entrada incompleta |

Budget útil = `vram_total − reserve − baseline_desktop` (D6: veredito no
BOARD, não no delta). Piso de margem **2048 MB** = headroom da casa
(llama_budget.py: "sistema + compute buffers não modelados") — R60-v3
MEDIU que compute buffers DINÂMICOS estouram headroom mesmo quando
KV+pesos cabem: "teoria KV+pesos sem margem de compute = OOM escondido".

## classe_slot (elegibilidade, não rótulo bonito)

| Classe | Regra | Doutrina |
|---|---|---|
| `reflexo` | cabe + pequeno (params_B ≤ 4 ou pesos ≤ 2400 MB) | System-1 exige modelo residente e prefill ms-class (modo-jev <60ms; maior reflexo vivo: granite-4.2-3b 2,24 GB) |
| `dense` | cabe + grande | "dense models always resolve to the fused mechanism" (D6) — VRAM cheia obrigatória |
| `throughput` | estreita **ou** offload | D4: TTFT ~45s oversize NÃO qualifica reflexo/triagem; prefill 86K ~9min MEDIDO na casa (27B IQ2_XXS). Slot de batch/deep-read |

## Os 4 termos (cada um com fonte no gabarito.json)

1. **pesos** — GGUF real: bytes exatos do data section (`file_size −
   data_start`), header lido sem carregar 1 tensor (técnica
   merge-lora-gguf.py:123-129); tabela ggml cross-checka com drift ≤ 2%
   (validada em 3 GGUFs reais: 0,01%/0,13%/0,00%). Spec: `params_B ×
   bpw[quant]` (±8%, embeddings/misturas — envelope marca `spec_bpw` e
   avisa; arquivo real ⇒ header, sempre preferível).
2. **KV** — `2 × kv_layers × n_embd_kv × ctx × bytes_kv` (bytes_kv da
   MESMA tabela ggml: q4_0 0,5625 · q8_0 1,0625 · f16 2,0). Híbrida
   Gated DeltaNet: só camadas full-attention pagam KV O(ctx) —
   `kv_layers = ceil(block_count / full_attention_interval)` **lido do
   header quando existe** (35B-A3B real: 41 blocos / interval 4 = 11;
   Qwen3.8-27B oficial: 64/4 = 16). Sem evidência de híbrido ⇒ todas as
   camadas (conservador).
3. **MTP** — `n_camadas_draft × pesos/n_layers` [ESTIMATIVA conservadora;
   custo de VRAM não medido na casa — vai em claims_sem_evidencia].
   D7: MTP é alavanca de fit com perda de decode ("disable MTP and
   probably get it to fit, but your results are gonna be quite a bit
   slower").
4. **overhead** — compute buffers + runtime [ESTIMATIVA, default 900 MB].
   Calibrado e FALSIFICÁVEL (teste F3): no RTX 5090, 27B IQ3XXS
   @32k/Q4/MTP3 mediu delta 12,31 GB acima do baseline (board peak
   14,33 GB) — pesos 10,34 + KV 0,60 + MTP 0,49 + overhead 0,90 fecha a
   conta em <0,2%. R62: FIT transfere entre GPUs, velocidade não.

## Alavancas (ordem de custo de qualidade por byte)

1. KV q8→q4_0 (D3: +2% score por +13% VRAM é compra ruim — **Q4 é o
   default canônico R66**; só mude com A/B na carga real)
2. desligar MTP (D7: alavanca de fit, perde decode especulativo)
3. baixar ctx (KV linear em ctx)
4. quant step-down — D4b: quant menor ≠ mais rápido (IQ2XS: −0,6 GB,
   −10,4 pts, +21 min): economia <1 GB deve provar wall-time não-pior

## Doutrinas codificadas (medidas, com fonte viva)

- **KV Q4 default** — D3 b4-m6vE0iLzDec: "+2% improvement going Q8 versus
  Q4... roughly 13% more video memory" ⇒ default do CLI.
- **Board peak, não delta** — D6: "for a 16 gig candidate, the 14.33
  board peak is the more useful starting point".
- **Oversize ≠ System-1** — D4 gm-vWGhX3aeFcg: TTFT ~45s; casa: prefill
  86K ~9min no 27B IQ2_XXS ⇒ classe throughput, NUNCA reflexo.
- **Gate de RAM com headroom** — D5: "modelo+KV devem caber na RAM COM
  headroom ANTES de subir o job" (R60-v3: RAM 29/31 GB com swap 16 GB
  em uso — sem headroom é thrash; thrash-guard é rede pós-fato).
- **Serving de texto é a conta que ninguém fez** — D4 b4-_TqziCObVAk:
  vLLM não cabe no limite seguro de 8 GB; 16 tok/s plain = inviável —
  orçamento ANTES da adoção (R21: VRAM só ativo define a janela).
- **Strata — page-fault serial é LATÊNCIA no orçamento** (achados.json
  E-007; repo commit `c499bd1`, `ngram.cpp` L408-433): 16 leituras de
  4 KB espalhadas = **2.10–2.61 ms/token** a ~0.5 MB/s — não é banda, é
  latência (16 NVMe seriais × ~150 µs ≈ 2.4 ms), e *"had never been in
  the plan's budget"*. Correção: UM batch de faixas + braço A/B
  (`--no-ple-prefetch`) em vez de 16 faults seriais.
- **Strata — cache em BYTES, não em slots** (E-016, paper Finding 8):
  experts IQ3_XXS variam 1.3→2.3 MB conforme a camada; slot pela
  **própria** camada em vez do maior expert = 3556 vs 2673 experts ⇒
  **+13% decode @1K**. Alavanca de custo de qualidade por byte, ordem
  barata (antes de step-down de quant).
- **Strata — quem copia depende da aritmética da CPU** (E-012, Findings
  5/9): CPU aritmética-bound (i-quant, ~5 GB/s por core) ⇒ RAM livre ⇒
  **55% das faltas via copy engine/DMA** (IQ2_XS @4K 70→78 tok/s);
  CPU banda-bound (Q2_0 ~42 GB/s ≈ teto da RAM) ⇒ DMA só rouba banda ⇒
  **20% via copy kernel** (IQ3_XXS 56→65). **Overlap intra-camada mediu
  −7%** (85.8 vs 91.8 tok/s @4K) — nunca prometer overlap de matmul com
  streaming; o overlap que pagou foi o copy engine.
- **Strata — troca do cache sem espera** (E-012, Finding 10): evicta na
  hora, admite o novo só quando a cópia pousa (antes: até 96 experts /
  130–200 MB esperando o round seguinte) ⇒ **91.7 → 94.4 tok/s @4K**.
  Padrão: *nunca acople refill a round*.
- **R8 vizinhos**: comfyui-jev (difusão, o espelho), llama_budget.py
  (legacy MI50, 4 modelos hardcoded — absorveu o headroom 2 GB),
  scheduler-admission (política de fila, não fit), crivo-padrao (mede
  DEPOIS que existe; aqui é ANTES do serve), porta-modelo/fitragem
  (consumidores: 27B-class só sai da fitragem com veredito de fit +
  smoke tiny).

## Quarteto R85 (R91 — não ignita incompleto)

`SKILL.md` + `gabarito.json` (provenance de CADA constante + casos
falsificáveis) + `mecanica.py` (motor determinístico, header GGUF real,
self-check GBNF via compilador R2 importado de h3-cost-gate) +
`schema.gbnf` (envelope estrito) + `tests/` (23 testes, TDD
vermelho→verde, pinam as doutrinas). Prova de header contra GGUF REAL
local é obrigatória no teste F2 (fail se nenhum GGUF existir).

Sexteto v9.3: .mjs/.css N/A — sem superfície de cliente.

---
## Delta 2026-10-01 — strata-prefetch-arena (APLICADA 2026-10-01)
- fonte dos NÚMEROS: `Niko1221/Strata` @ commit `c499bd102e7a4135c0de389dcfe38c399759ccc8` (MIT, C++) —
  `Strata/README.md` L3 (modelo) e `README.md` L22-33 (tabela de TPS @ RTX 5070 12 GB / Ryzen 5 7600 /
  64 GB RAM) · evidência: `/tmp/opencode/hefesto-mix-leva2/strata/out/achados.json` (E-002/E-013/E-014).
- fonte do INSIGHT (não do número): https://youtu.be/g_-lzsK02Ek — as strings do vídeo (modelo e TPS)
  têm **0 ocorrências** neste repo (E-002/E-014 = UNKNOWN, não refutação) e por isso **não** entram
  aqui; procedência do vídeo vale pra ideia, nunca pra constante de orçamento.
- principio: MoE **125B total / 6B ativo** por token (`README.md` L3) servido com **tiering de experts em
  3 camadas — GPU (cache adaptativo, 4500 slots → 72% com hot da conversa) / RAM (arena pinned de 24.576
  experts) / disco (OS page cache + leitura direta do GGUF)**; mede **93 TPS Q2_0** e **79 TPS IQ2_XS**
  em chat curto (`README.md` L22-33). Quantização baixa só compensa quando a cadeia de ativação é barata
  (6B ativos) E a I/O esparso é batchada — senão a latência serial come o ganho.
- aplica-em: skills/orcamento-llamacpp/SKILL.md — §Doutrinas codificadas (knowledge) — **APLICADA**
  (4 linhas Strata novas no §Doutrinas acima; delta corrigida para os números do repo, nunca os do vídeo).
---
%%llms-harness: fim%%

---

## [sem-categoria] pre-compact-gate
