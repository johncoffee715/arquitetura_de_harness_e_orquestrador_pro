---
name: comfyui-jev
description: "Orçamento de VRAM ComfyUI determinístico + decisão JEV consultiva em sombra: diz."
version: 1.4.0
tags: [ops-stack, R28, R34, R85, R103, R2, R75]
origin: "forja executor-f4 2026-09-26 (2 OOMs H3) + 2026-09-27 (OOM 4: 2 OOMs + 1 SUCCESS no Wan 2.2 TI2V, Vega Pro VII 16GB, ComfyUI 0.37.0; nota de fronteira: rank de latent não é OOM nem VRAM) + 2026-09-29 (co-residência do pipeline Wan TI2V MEDIDA — medido 2026-09-29, pipeline microsolder, boot canônico: 6.399 MB usable/6.381 loaded/3.155 MB offloaded, --disable-smart-memory ineficaz; termo coresidentes+baseline_desktop_mb no orçamento) + 2026-09-30 (pipeline microsolder-producao, E1-E5: a fatia de atenção é o termo do orçamento no sampling — 672×384 Q4_K_M = OOM 4,95 GiB na fatia com VAE fp16 e int8 idênticos; teto medido 608×352-class; lição ref_image_size E5; o beco H3-vídeo reabriu por medição)"
motor: "aritmética stdlib pura + jev-mesh :9198 (consultivo, sombra)"
---

# comfyui-jev — orçamento de VRAM + decisão JEV (sombra)

A aritmética é o valor real: stdlib, zero LLM, fail-closed. A malha JEV só
enriquece em **sombra** (R103) — o veredito é sempre da aritmética e o
render **nunca** é bloqueado por causa da malha.

## Uso

```bash
# caso real H3 (inventário medido embutido) -> envelope completo
python3 ~/.config/opencode/skills/comfyui-jev/mecanica.py

# inventário arbitrário + aritmética pura (zero rede)
python3 ~/.config/opencode/skills/comfyui-jev/mecanica.py --sem-jev
python3 ~/.config/opencode/skills/comfyui-jev/mecanica.py --inventario inv.json

# contrato da forja (5 checks) e testes de comportamento
python3 ~/.config/opencode/skills/comfyui-jev/mecanica.py --selftest
python3 ~/.config/opencode/skills/comfyui-jev/tests/test_comfyui_jev.py -v
```

Inventário (campos obrigatórios: `vram_total_mb`, `reserve_vram_mb`, `pesos`
(mapa arquivo→MB), `width`, `height`, `frames`; opcionais: `prompt_tokens`,
`attn_heads`, `ram_disponivel_mb`, e para o OOM 3: `attn_backend`
(`"pytorch attention"`/`"pytorch"`/`"sdpa"`/`"comfy kitchen attention"` =
materializa; `"split attention"`/`"sub quadratic attention"`/`"optimized"`
= chunks), `attn_tokens_video`, `attn_tokens_ref`, `attn_tokens_text`
(lei `i = video + 2×ref + text`), `attn_heads_unet` (default 56, back-solve
exato), `attn_dtype_bytes` (default 4 = fp32 medido; 2 = bf16); para o
OOM 4: `familia_unet` (`"wan22_ti2v"` — deriva i da geometria:
`i = T_lat × (H//32) × (W//32)`, T_lat `((frames-1)//4)+1`, heads 24 =
dim//128 do 5B, fp16) OU `attn_tokens_unet` (i explícito; informe
`attn_heads_unet`/`attn_dtype_bytes` senão vale o default do H3), e
`vram_livre_atencao_mb` (default 7502 = MEDIÇÃO: util 13868 − 6366
usable do lowvram — a livre NA atenção, não a util inteira)):

```json
{"vram_total_mb": 16368, "reserve_vram_mb": 2500,
 "pesos": {"unet_w4a8": 11226, "text_encoder_fp8": 5000},
 "width": 960, "height": 544, "frames": 170, "prompt_tokens": 7742}
```

## Veredito (R28 — categórico, 3 saídas)

| Veredito | Quando | No caso real H3 |
|---|---|---|
| `cabe` | tudo cabe sem offload | — |
| `cabe_com_offload` | déficit > 0 **e** cabe na RAM 31,2 GB | ✓ déficit **6252 MB**, pressão 100 (bateu no teto — OOM-ou 2×) |
| `nao_cabe` | entrada incompleta (fail-closed), déficit > RAM, ativação/atenção > VRAM útil inteira, **ou OOM 3: backend materializante (pytorch/sdpa) no grafo** — tokens ausentes também (i² não se prova por ausência de evidência) — **ou OOM 4: i sem divisor na ladder de steps** (motivo `attn_split_degenerado_i_indivisivel`; a fatia degenera para a matriz cheia e ela não cabe na VRAM livre NA atenção) | ✓ 2 OOMs medidos com `ModelAttentionBackend`: 16,6323 e 15,3218 GiB (i=8929/8570, h=56, fp32) |

OOM 4 (a lei da divisibilidade, MEDIDA 2026-09-27 no Wan 2.2 TI2V): a
linha que decide a fatia é a `attention.py:446` —
`slice_size = q.shape[1] // steps if (q.shape[1] % steps) == 0 else q.shape[1]`
— sem divisor, a "fatia" é a matriz CHEIA no einsum da `:453`. A ladder
interna (`steps = 2^ceil(log2(3·matriz/livre))`, `attention.py:421-425`;
OOM ⇒ `steps *= 2` até 64, `:479-481`) só produz **potências de 2** e só
**sobe**: `12750 = 2×6375` é divisível por 2, mas a ladder começou no 4
(pressão) e foi a 8/16/32/64 — **nenhuma** dividiu ⇒ matriz cheia
**7,27 GiB** ⇒ 2 OOMs idênticos com VRAM limpa. Já `9750 % 2 == 0` com
steps inicial 2 ⇒ fatia **2,12 GiB** ⇒ SUCCESS. Achatar `i` não basta:
tem que ser **divisível**.

**Fronteira de escopo (2026-09-27):** rank de latent incompatível com a
arch do unet **não é OOM e não é VRAM** — não move um byte do orçamento.
Exemplo medido 2× no dia: latent de áudio `[b,64,t]` (rank 3,
`nodes_audio.py:34`) no Wan 2.2 (espera 5D) morre em
`comfy/ldm/wan/model.py:693` (`bs, c, t, h, w = x.shape`) com
`ValueError: not enough values to unpack (expected 5, got 3)` — com a
VRAM limpa. Este veredito não opina sobre FORMATO de tensor: o gate
`recusa_escopo:latent_rank_incompativel` é da skill **aprimoro-video**
(e o mesmo vale para LoRA de namespace que não casa: é no-op, não byte).

## Co-residência do pipeline (termo do orçamento)

**MEDIDO 2026-09-29, pipeline microsolder, boot canônico 5 flags, Firefox
fechado, baseline VRAM 913 MB** (`comfyui-toggle.log`): no Wan TI2V sob
`--lowvram` a sequência de load é VAE WanVAE **1344 MB full** → encoder
WanTEModel **6419 MB full** → unet. Encoder+VAE ficam **RESIDENTES durante
TODA a amostragem** — o unet (último da fila de load) nunca vê mais que
~6,4 GB: o loader mediu **"6.399 MB usable, 6.381 loaded, 3.155 MB
offloaded"**.

A conta orçamentária CORRETA (o termo que faltava):

    unet_efetivo = VRAM_total − baseline_desktop(~0,9 GB) − reserve(2,5)
                 − encoder_coresidente(6,42) − VAE(1,34)
                 ≈ 5,2 GB de PISO teórico na Vega 16 GB

(o usable REAL medido é 6,4 GB — reserve/baseline não são alocações
simultâneas; o piso é conservador, fail-closed). O beco do Q4_K_M do H3
e os déficits de offload devem considerar o termo de co-residência.

- **Implementado no mecanica.py**: o inventário aceita `coresidentes`
  (lista de nomes de pesos) + `baseline_desktop_mb`; o envelope devolve
  `coresidencia_mb`, `unet_efetivo_mb`, `deficit_coresidencia_mb` e o
  gate de RAM usa `max(deficit_mb, deficit_coresidencia_mb)`. Sem os
  campos, o contrato antigo não muda (66 testes + selftest 16 checks
  verdes em 2026-09-29).
- **`--disable-smart-memory` (cli_args.py:192) é INEFICAZ sob
  `--lowvram`** — medido com boot +flag: "0 models unloaded" + 6.399 MB
  usable + 3.155 MB offloaded, idêntico. O loader lowvram pega o que
  está livre e NUNCA exige/desocupa o encoder. Não repetir o teste.
- **Alavanca pendente de validação (n=0)**: nó `VRAMCleanup`
  (custom_nodes.Comfyui-Memory_Cleanup, inputs `offload_model`/
  `offload_cache` BOOLEAN default true) — inserível entre o TextEncode e
  o KSampler para desocupar o encoder antes do load do unet. HIPÓTESE
  TESTÁVEL: ganho esperado modesto (~5-10% — o streaming de 3,2 GB
  custa segundos por passo; o dominante é COMPUTE na geometria 2,8×).

## A fatia de atenção é o termo do orçamento no sampling

**MEDIDO 2026-09-30 (pipeline microsolder-producao, E1-E5)** — o termo que
a antiga "parede aritmética" do Q4_K_M H3 (18,9–19,9 GB > 16 GB) somava
errado: assumia SOMA co-residente de encoder+unet+VAE durante TODAS as
fases. A verdade medida:

- **No sampling, o orçamento é unet + FATIA DE ATENÇÃO** — a fatia escala
  com tokens (geometria × duração) e o orçamento é LINEAR em tokens:
  duração maior ⇒ resolução menor, mesmo budget (o vídeo Skill Destiny
  UM5-YZDXBxQ formaliza). Fatia ≥ headroom do unet ⇒ OOM,
  **independente do VAE**.
- **E1/E3 (o A/B que prova)**: H3 Q4_K_M 672×384×3s (72f) = OOM
  **4,95 GiB na FATIA** (einsum `q[:, i:end] × k`) — **idêntico** com VAE
  fp16 e com int8_convrot: o VAE NÃO é co-residente no sampling do
  híbrido H3 (o int8 não mudou nada); o termo faltante era a fatia vs o
  headroom do unet 10,76 GB. Teto medido do Q4_K_M: **608×352-class**
  (E2: render success 585 s, JUZ 3/3 frames coerentes — o beco H3-vídeo
  REABRIU por medição).
- **E5 (a lição do modo referência)**: `mode=reference` + refs do usuário
  + `ref_image_size="match"` HERDA a resolução da referência (1344×768) →
  i fora da ladder → matriz CHEIA 4,95 GiB → OOM com retries 32/64 cegos.
  `ref_image_size ∈ [match, 1k, 1.5k, 2k, original]` — em VRAM apertada
  usar "1k" e/ou referência pré-redimensionada (~0,5–1MP).

Fronteira de pipeline: no Wan TI2V o quadro é o CONTRÁRIO — encoder+VAE
mediram RESIDENTES durante toda a amostragem (2026-09-29, seção acima).
O modelo de termos é **por-pipeline**: mensure antes de somar; a
co-residência de um não se transfere ao outro.

Doutrinas embutidas: **reserve 2500 MB é intocável** (o mesmo GPU dirige o
monitor KDE — `orcamento` clampa para cima e AVISA, nunca aceita 0); as três
causas de OOM (amostragem linear × encoder quadrático × atenção dense do unet
i², condicionada ao backend do grafo) vão **separadas** no envelope;
estimativas vêm marcadas como ESTIMATIVA/PRESSUPOSTO no campo
`estimativas` — a skill não finge precisão que não tem. **O override vence o
global**: `set_model_optimized_attention` (model_patcher.py:689-695) cria
`optimized_attention_override` e `wrap_attn` o testa ANTES do global
(attention.py:217-223 antes de :233) — com o nó ModelAttentionBackend no
grafo, o `--use-split-cross-attention` do boot NUNCA roda.

## Alavancas (ordem de CUSTO, com bytes poupados)

1. `--use-split-cross-attention` — custo zero (**já ativo NO BOOT** — mas só
   vale se o grafo NÃO trouxer nó ModelAttentionBackend/attention_override:
   o override do nó vence o global, attention.py:217-223 > :233)
2. baixar `frames` — o que mais pesa na ativação; vídeo curto dói menos
3. baixar resolução — só em **passo múltiplo de 16** (patch alignment do DiT)
4. encurtar prompt — **só se o gargalo for o encoder** (atenção ≥ ativação)
5. unet w4a8 → GGUF Q2_K — último recurso, exige outro workflow

## Malha JEV (4 lâminas, TODAS em sombra)

`comfyui.oom_risco` (score), `comfyui.alavanca`, `comfyui.offload_viavel`,
`comfyui.prompt_curto` (noul) — registradas em
`jev-mesh/tooling/templates.json`. Promoção exige R103 (≥50 amostras +
≥80% acurácia + revisão humana). Estado enviado = **resumo numérico**
(util, pesos, déficit, ativação, atenção, tokens, frames, px) — nunca o
workflow/prompt. **Fail-closed absoluto**: malha morta ⇒ `backend:
"offline"`, mesmo veredito, render segue. Sombra registra em
`benchmarks/mesh-shadow.jsonl` p/ acumular as amostras de promoção.

## Quarteto R85 (R91 — não ignita incompleto)

`SKILL.md` + `conceito.md` (modelo e honestidade) + `gabarito.json`
(contrato allow/deny) + `mecanica.py` (motor determinístico) +
`schema.gbnf` (envelope estrito). Modelo completo, classificação
MEDIDO/ESTIMATIVA/PRESSUPOSTO e o que a skill NÃO modela: ver `conceito.md`.

Sexteto v9.3: .mjs/.css N/A — sem superfície de cliente.
