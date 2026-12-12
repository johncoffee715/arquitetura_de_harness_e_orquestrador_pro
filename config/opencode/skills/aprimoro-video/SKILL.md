---
name: aprimoro-video
description: "Aprimora o output de VÍDEO por pipeline com backbone PROVADO nesta máquina: **Wa."
version: 1.5.0
tags: [ops-stack, R28, R34, R61, R85, R2, R8, R91, R75]
origin: "forja executor-f4 2026-09-26 (quarto de quartetos) + 2026-09-27 (OOM 4 medido, Wan canonizado 832×480, H3 beco fechado; +3 classes de falha do dia: boot argv, latent rank, lora namespace) + 2026-09-29 (medido 2026-09-29, pipeline microsolder, boot canônico: 118 s/it medidos na geometria mascote 1280×704×121 = esperado pela razão de tokens 2,8×; discrepância vs ~20 min histórico registrada como pergunta aberta) + 2026-09-30 (pipeline microsolder-producao, E1-E5: beco H3-vídeo REABERTO COM CONDIÇÕES — Q4_K_M PROVADO no teto 608×352 (E2, render success 585s, JUZ 3/3 coerentes); teto geométrico medido (E1/E3: 672×384 = OOM 4,95 GiB na fatia de atenção); lição ref_image_size (E5); a antiga parede aritmética era co-residência mal modelada (R5))"
motor: "mecanica.py stdlib pura + comfyui-jev IMPORTADO (R2) para orçamento e OOM 4"
---

# aprimoro-video — backbone canônico provado + recusas honestas

## O que É

A skill de pipeline de vídeo que só liga o que **foi provado nesta
máquina** e recusa o resto até haver prova:

1. **`receita(mod, cenario, ...)`** — grafo ComfyUI API-format por cenário,
   com sampling por papel (R61). Cenários espelho de workflow com render
   real:
   - **`canonico_wan22_ti2v`** — O CANÔNICO DE VÍDEO (3ª prova do fp16,
     2026-09-27, boot canônico): `UNETLoader wan2.2_ti2v_5B_fp16` +
     `umt5_xxl` (type wan) + `wan2.2_vae` + `Wan22ImageToVideoLatent
     832×480×97` + `ModelSamplingSD3 shift 8` + `KSampler
     euler/simple/20/cfg 6.0` + **`VAEDecodeTiled 256/32/32/8` EXPLÍCITO**
     + CreateVideo 24 fps. Medido: **38,84 s/it, 12:56 de amostragem,
     18,02 min totais, pico 8,10 GB, mp4 h264 655.410 B**
     (`comfyui_8189.log:579-590`). Frames inspecionados: robô humanóide
     branco articulado em push-in sobre preto, junta metálica especular,
     coluna de fumaça no 3º frame — subject coerente, sem colapso.
     **AVISO OOM 4: 960×544×97 é NÃO** — i=12750 sem divisor na ladder ⇒
     matriz cheia 7,27 GiB ⇒ 2 OOMs medidos (`attention.py:446`); a
     receita RECUSA a geometria antes de montar o grafo.
      **38,84 s/it é a REFERÊNCIA desta geometria (832×480×97, i=9750)**:
      o custo geométrico é LINEAR em tokens — a razão de tokens prevê
      geometrias maiores (1280×704×121 tem i=27280, razão 2,8× ⇒ ~118
      s/it medidos em 2026-09-29 — ver `mascote_i2v_wan`).
   - **`mascote_i2v_wan`** — espelha `02-wan22-ti2v-mascote-andando.json`
     (provado 2×, ~20 min/4 s, pico 9,3 GB, boot seco): fp16 + umt5 +
     `Wan22ImageToVideoLatent 1280×704×121` + uni_pc/simple/20/cfg 6.0 +
     shift 8. i=27280 é divisível por 16 — o OOM 4 não morde aqui.
     Desvio DECLARADO: 02 usava `control_after_generate=randomize`; a
     receita usa `fixed`.
      **RECIBO 2026-09-29 (medido 2026-09-29, pipeline microsolder, boot
      canônico 5 flags, Firefox fechado): 118 s/it medidos nesta geometria
      — EXPECTADO, não bug**: 38,84 s/it canônicos × 2,8 (razão de tokens
      i=27280/9750) ≈ 109 + tax de streaming do offload de 3,2 GB ≈ 118
      medidos (3 resets: v2 116,97; v3 116,97→118,61; v4 118,61; v5
      idêntico a v4). O offload custa SEGUNDOS por passo — **o dominante
      é COMPUTA na geometria 2,8×** (custo geométrico LINEAR em tokens).
      ETA real: ~40 min de amostragem + decode tiled. **PERGUNTA ABERTA
      (não canonizar número novo sem reprodução): o ~20 min histórico do
      mascote NÃO reproduziu em condição Firefox-fechado/boot canônico**
      — hipóteses a testar: boot seco vs canônico (offload diferente),
      co-residência do encoder (ver comfyui-jev "Co-residência do
      pipeline").
   - **`h3_hybrid_i2v`** — wiring do híbrido provado (saída real
     `h3-hybrid-teste_00001_.mp4`) — **REVOGADO como backbone de vídeo**
     (o plano Q2_K é o beco MORTO n=3 e a geometria 672×384 é OOM medido
     com Q4_K_M, E1/E3 — recusa_escopo com a conta reaberta; ver RECUSAS).
     O wiring fica documentado no gabarito e acessível como ESTUDO via
     `livre_h3` (plano explícito).
   - **`livre_h3` / `livre_wan`** — escape hatches: exigem o plano de
     sampling inteiro explícito (o livre_h3 é o caminho de estudo do H3 —
     e desde 2026-09-30 o CAMINHO DA ROTA REABERTA: Q4_K_M + geometria
     ≤608×352-class + ref_image_size controlado, E2 provado).
2. **`plano_de_uso(mb_pesos, util_mb, cenario=...)`** — veredito R28
   **importado do comfyui-jev** (R2), com geometria DO CENÁRIO (canônico
   832×480×97; mascote 1280×704×121; h3 672×384×72).
3. **`o_que_foi_isolado(cenario)`** — plano fixado por backbone (canônico:
   geometria divisível é a variável livre) ou **confissão de nada
   isolado** (cenários livres, comparações entre famílias).

## RECUSAS (fail-closed — o núcleo da skill)

| Recusa | Motivo medido/verificado |
|---|---|
| **H3 EM VÍDEO — REABERTO COM CONDIÇÕES** (2026-09-30, pipeline microsolder-producao, E1-E5; o cenário `h3_hybrid_i2v` segue recusado: `recusa_escopo:h3_video_beco_medido`) | **O BECO CAIU POR MEDIÇÃO (E2)**: H3-vídeo = **VIÁVEL** via `MiniMax-H3-Ref2VA-Pruned-Q4_K_M.gguf` (10,76 GB, UnetLoaderGGUF) + wiring híbrido ClipProj+heretic-4B (livre_h3) + geometria **≤608×352-class** + `ref_image_size` controlado — 512×288→snap 608×352, 2,33 s (56f), 20 passos euler/simple cfg 1.0 = **render success 585 s**, PERFIL NOVO laplaciano 9,80–11,06 (7–8× o máx 1,99 do beco)/var_blocos 384–407 (25–50× o máx 18,7); JUZ (VLM :9188): 3/3 frames COERENTES ("robô manipulando placa de circuito" — a cena do prompt). **Teto geométrico (E1/E3)**: 672×384×3s (72f) = OOM 4,95 GiB na FATIA de atenção (einsum q[:,i:end]×k), idêntico com VAE fp16 e int8_convrot ⇒ o VAE NÃO é co-residente no sampling — o termo faltante era a FATIA vs headroom do unet 10,76 GB. **Lição ref_image_size (E5)**: mode=reference + media/media_1 + `ref_image_size="match"` herda a resolução da referência (1344×768) → i fora da ladder → matriz CHEIA 4,95 GiB → OOM com retries 32/64 cegos; usar "1k" e/ou referência pré-redimensionada ~0,5–1MP (ref-cena-0.5mp.png na casa). **O Q2_K SEGUE MORTO com a conta n=3** — três perfis distintos, **NENHUM deles uma imagem** (folha de frames `projetos/video-mascote-30s/renders/2026-09-27-h3-video-beco/`, 9 frames + 3 mp4 — **a FOLHA DE FRAMES é o veredito; a métrica é só separador de perfis, NÃO decide qualidade**): (1) **ruído** — Q2_K 4 passos sem LoRA efetivo (h3-nolora-01..03.png): gradiente azul + mancha marrom; (2) **campo lavado** — Q2_K 20 passos (h3-20steps-01..03.png): bolha laranja lisa; laplaciano 4,0–5,4 vs 4,8–7,6 do ruído, contraste 21 vs 29, variância de blocos 433–470 vs 845–955 — **mais passos NÃO resgatam a quantização**; (3) **granulado** — Q2_K + LoRA taomate **fundido offline** a 4 passos (h3-merged-01..03.png + `h3_hybrid_i2v_00003_.mp4`): render success 240,79 s, 4/4 it a 35,28 s/it (+4,9% vs 33,61 baseline), `lora key not loaded`=0, unet 6.305,31 MB (−148 MB); frames por visão = gradiente de céu + massa marrom granulada, MAIS alta frequência que o ruído, mas **zero sujeito/silhueta/braço** — o mesmo base com granulado. **ACHADO DE CAUSA (fecha o beco): merge offline LoRA→GGUF é numericamente correto (208/208 chaves casadas, saída 6.678.171.744 B sha256 8a35f2be…, `--validate 3` rel 2,16/2,66/2,61% vs ~29% de erro intrínseco do Q2_K) e ainda assim não salva ⇒ o gargalo é a quantização, não o LoRA.** Métricas dos 3 perfis (mesma implementação, comparação interna): ruído contraste 29,20–31,06/entropia 6,70–6,79/laplaciano 1,46–1,70/var_blocos 7,2–9,2; lavado 20,97–21,99/6,27–6,38/1,25–1,53/5,9–13,8; granulado 27,73–31,88/6,67–6,86/1,63–1,99/12,1–18,7 — a métrica separa os perfis; **a inspeção visual decide, e disse não**. **A conta revisada (R5)**: o antigo "(c) Q4_K_M ~11–12 GB + VAE vídeo 5,21 GB MEDIDOS (5.207.808.496 B) + reserve 2,5 GB = 18,9–19,9 GB > 16 GB — **aritmeticamente impossível**" era **co-residência mal modelada** (somava encoder+unet+VAE durante TODAS as fases); o sampling precisa de unet + FATIA DE ATENÇÃO — orçamento LINEAR em tokens (geometria × duração; duração maior ⇒ resolução menor, mesmo budget — o vídeo Skill Destiny UM5-YZDXBxQ formaliza). **Runtime LoRA sobre GGUF segue morto**: `ComfyUI-GGUF/nodes.py:44-48` (patch pendurado), `ops.py:186` (torch.mm out×in fp32 **por forward por camada**), `nodes.py:97` (`force_patch_weights=True` mata o LowVramPatch) — medido: taomate (181,7 MB) roda 977 s sem fechar a 1ª iteração, GPU 0%; turbo (1,956 GB) nem carrega; o merge offline re-quantiza p/ Q2_K (caminho turbo futuro = port do quantize_row_q4_K_ref no merge-lora-gguf.py, hoje só sai Q2_K). **Por que o cenário h3_hybrid_i2v SEGUE recusado**: é o plano Q2_K morto na geometria 672×384 (OOM medido com Q4_K_M, E1/E3) — a rota reaberta mora no `livre_h3` com plano explícito. H3 segue válido também como imagem/áudio acoplado (aprimoro-audio). |
| **OOM 4 — geometria wan com i INDIVISÍVEL** (recusa de grafo) | `attention.py:446`: `slice_size = q.shape[1] // steps if (q.shape[1] % steps) == 0 else q.shape[1]` — sem divisor, a fatia É a matriz cheia i²·24·2. A ladder (`:421-425` inicial, `:479-481` ×2 até 64) só potências de 2, só para cima, **CEGA**: 960×544×97 ⇒ i=12750 (só o 2 divide; ladder inicial 4 + retries 8/16/32/64) ⇒ **7,27 GiB cheios** ⇒ 2 OOMs idênticos com VRAM limpa (`comfyui_8189.prev.log:180-186`). 832×480×97 ⇒ i=9750 %2==0 com steps inicial 2 ⇒ fatia 2,12 GiB ⇒ SUCCESS. **Achatar i não basta: TEM que ser divisível.** |
| `minimax_h3_fl2va_pruned-UD-Q2_K_XL.gguf` e `-Q2_K.gguf` | pesos no disco, mas o modo FL2VA **não existe** no `MiniMaxH3Easy` desta instalação — modos verificados ao vivo 2026-09-26: `image/reference/digital_human`. Sem nó de condicionamento provado, ligar = inventar wiring. |
| VAE vídeo int8_convrot | rota MORTA: `unexpected keyword argument 'input_act_weight'` no VAEDecode (comfy_kitchen 0.2.35 × ComfyUI b5cc883). Negado na receita E no envelope (`campo_invalido:vae_video`) E ausente da gramática. |
| unet int8/w4a8 | `missing value for argument 'input_act'` / `cat_cuda` fp8 sob `--lowvram` — medidos. GGUF é a rota. |
| prompt H3 com linha vazia | parágrafos separados por linha em branco viram **vídeos diferentes** — aprendido. A receita recusa ANTES de renderizar. |
| mod × cenário de famílias diferentes | H3 no cenário Wan e vice-versa = recusa. |
| **backend de atenção materializante** (OOM 3) | nó `ModelAttentionBackend` (attention pytorch/sdpa/comfy kitchen) ou `attention_override=sdpa` => `recusa_escopo` ANTES do render. **2 OOMs medidos 2026-09-26**: a atenção dense materializa `i²×heads×bytes` — 16,6323 GiB (i=8929) e 15,3218 GiB (i=8570), h=56 fp32, contra 16 GB. O override do nó vence o global (`attention.py:217-223` antes de `:233`): o `--use-split-cross-attention` do boot NUNCA roda. |
| **LoRA no-op pós-run** | `veredito_do_run`: ≥1 `lora key not loaded` no log => veredito **lixo** mesmo com `status=success` e mp4 válido. Medido: 2160 chaves `transformer_blocks.0..59` (Qwen-Image-2512-Lightning) × 50 blocos `diffusion_model.blocks.0..49` (H3) = 0 casam — 4 passos sem LoRA efetivo é ruído, não evidência. |
| **boot sem as 5 flags canônicas** (`recusa_escopo:boot_sem_args_canonicos`) | O envelope EXIGE o `argv` do servidor (`/system_stats` → `system.argv`, server.py:739); sem as 5 flags do restart-comfy.sh => recusa com QUAIS faltam + o caminho do restart; **sem argv => negativo** (fail-closed, nunca assume). Medido 2026-09-27: boot 08:23:45 SEM flags (prev2.log:30 `async weight offloading` + :31 `Enabled pinned memory` = as duas flags de boot ausentes visíveis no log); às 16:56 o servidor estava caído e o render-2shots morreu de URLError 111 DEPOIS do setup — cada flag é um fix MEDIDO (restart-comfy.sh:5-43): async-offload=deadlock 17 min, pinned=trava ROCm 5.7 gfx906, reserve 2,5=o KDE no mesmo GPU, split-cross-attention=OOM 2, lowvram=full-load morre. |
| **rank de latent incompatível** (`recusa_escopo:latent_rank_incompativel`) | unet × class_type do nó que alimenta `latent_image`: Wan 2.2 (WAN22) **só aceita 5D** — `comfy/ldm/wan/model.py:693` `bs, c, t, h, w = x.shape` (`ValueError: not enough values to unpack (expected 5, got 3)` MEDIDO 2×, 113,51 s perdidos até descobrir). Latent de áudio é **3D** (`nodes_audio.py:34` `[b,64,t]` — é IO.Latent e liga em qualquer latent_image), de imagem **4D** (`nodes.py:1273`), H3 exige o **par** (video 5D + audio 3D, `minimax/model.py:605-606`). O nó que produz 5D é o `Wan22ImageToVideoLatent` (`nodes_wan.py:1435` — o do render de referência que passou). Nó fora do catálogo ou unet sem rank comprovado => **NAO_VERIFICADO => recusa** (Bow-tie fail-closed). Nenhum ajuste de VRAM/steps/quantização resolve: é FORMATO de tensor. |
| **LoRA de namespace que não casa** (`recusa_escopo:lora_namespace_nao_casa`) | Quando o envelope traz `lora`: lê **SÓ o header** do safetensors (8B u64 LE + JSON — a técnica provada do `merge-lora-gguf.py:123-129`, zero tensor carregado) e conta os módulos que casam com o inventário do unet (prefixo runtime `diffusion_model.` + blocos + sufixos — a regra do runtime, `comfy/lora.py:188-198`). **0 casadas => recusa com a contagem exata ANTES do render.** Medido 4× em 2026-09-27: 2160 chaves `transformer_blocks.0..59` do Qwen-Image-2512-Lightning × wan (blocks.0..29 cross_attn/self_attn/ffn) e × H3 (blocks.0..49 attn.qkv_proj/out_proj/mlp.fc1/fc2) = **0 casadas** = no-op total com status=success. Caso bom no mesmo dia: turbo H3 624 chaves = **208/208** no Q2_K (a contagem do merge-lora-gguf). |

## Uso

```bash
# O CANÔNICO de vídeo (832×480×97, euler, VAEDecodeTiled) — a 3ª prova
python3 ~/.config/opencode/skills/aprimoro-video/mecanica.py \
    --receita wan2.2_ti2v_5B_fp16.safetensors canonico_wan22_ti2v \
    --prompt "o mascote anda pelo estúdio" --seed 101 --start-image mascote-walk-16x9.png

# o mascote 1280×704 (histórico, i=27280 divisível por 16)
python3 ~/.config/opencode/skills/aprimoro-video/mecanica.py \
    --receita wan2.2_ti2v_5B_fp16.safetensors mascote_i2v_wan \
    --prompt "o mascote anda" --seed 1 --start-image mascote-walk-16x9.png

# H3 em vídeo no cenário do plano Q2_K => recusa com a conta reaberta
# (plano Q2_K MORTO n=3 + geometria 672×384 = OOM medido com Q4_K_M, E1/E3)
python3 ~/.config/opencode/skills/aprimoro-video/mecanica.py \
    --receita minimax_h3_ref2va_pruned-Q2_K.gguf h3_hybrid_i2v \
    --prompt "x" --seed 42

# a rota REABERTA (E2, 2026-09-30): Q4_K_M no livre_h3 com plano explícito
# e geometria ≤608×352-class — via API (o CLI não expõe width/height):
# receita("MiniMax-H3-Ref2VA-Pruned-Q4_K_M.gguf", "livre_h3", prompt=...,
#         seed=..., sampler="euler", scheduler="simple", steps=20,
#         cfg=1.0, width=608, height=352)

# orçamento (comfyui-jev importado): geometria DO cenário
python3 ~/.config/opencode/skills/aprimoro-video/mecanica.py --plano 18145 13868 --cenario canonico_wan22_ti2v

# declaração de isolamento
python3 ~/.config/opencode/skills/aprimoro-video/mecanica.py --isolados canonico_wan22_ti2v

python3 ~/.config/opencode/skills/aprimoro-video/mecanica.py --selftest
python3 ~/.config/opencode/skills/aprimoro-video/tests/test_aprimoro_video.py -v
```

## Doutrina do crivo (compartilhada com as skills irmãs)

> Toda medição declara a variável isolada. Número sem variável isolada
> declarada **não é atribuível**. Os planos 4-passos/cfg-1.0 (H3) e
> 20-passos/cfg-6.0 (Wan) são **os planos provados** — não promessas de
> qualidade. `Wan2.2-TI2V-5B-Q4_K_M.gguf` segue SEM medição de qualidade
> (20/20 passos a 135,96 s/it + OOM no VAE decode). O H3 Q4_K_M foi
> MEDIDO (E2, 2026-09-30: render success 585 s com qualidade no teto
> 608×352 — o datum antigo "CPU-bound 1 h+" era da era da co-residência
> mal modelada); `minimax_h3_ref2va_pruned-Q3_K.gguf` não tem medição
> nenhuma — agora **CANDIDATO-GEOMETRIA-MAIOR** (8,72 GB deixam mais
> headroom de fatia que o Q4_K_M 10,76 GB). É a pergunta que a skill
> instrumentaliza — não responde.

## Mods (allow-list do gabarito.json)

| Mod | MB dec | Família | Status |
|---|---|---|---|
| `wan2.2_ti2v_5B_fp16.safetensors` | 10000 | wan | **PROVADO 3×** (2× 1280×704 boot seco + 1× 832×480 CANÔNICO no boot canônico) — o BACKBONE DE VÍDEO |
| `minimax_h3_ref2va_pruned-Q2_K.gguf` | 6678 | h3 | RECUSADO p/ vídeo (beco medido n=3 — SEGUE MORTO pós-reabertura); wiring documentado como estudo |
| `MiniMax-H3-Ref2VA-Pruned-Q4_K_M.gguf` | 10760 | h3 | **PROVADO (E2, 2026-09-30)**: 608×352, render success 585 s, JUZ 3/3 coerentes — o caminho REABERTO; CONDIÇÕES: geometria ≤608×352-class + ref_image_size controlado |
| `minimax_h3_ref2va_pruned-Q3_K.gguf` | 8716 | h3 | CANDIDATO-GEOMETRIA-MAIOR (nunca medido — agora RELEVANTE: 8,72 GB deixam mais headroom de fatia que o Q4_K_M 10,76 GB) |
| `Wan2.2-TI2V-5B-Q4_K_M.gguf` | 3433 | wan | NAO_PROVADO (20/20 passos a 135,96 s/it + OOM no VAE decode) |

## Quarteto R85 (R91 — não ignita incompleto)

`SKILL.md` + `gabarito.json` (contrato allow/deny, fonte única R77 — o motor
lê tudo daqui: nós, samplers, mods, cenários, rotas mortas) + `mecanica.py`
(motor determinístico fail-closed) + `schema.gbnf` (barreira física: VAE int8
e FL2VA não existem na gramática). Orçamento: **importado** de comfyui-jev
(R2) — nada duplicado.

Sexteto v9.3: .mjs/.css N/A — sem superfície de cliente.

## O que ainda precisa de MEDIÇÃO HUMANA (sem número aqui)

- `Wan2.2-TI2V-5B-Q4_K_M.gguf` sob o backbone wan (wiring espelha o
  provado, zero render limpo até agora — o orçamento diz que CABE:
  11578 MB pesos + ~1821 MB ativação ≈ 13399 ≤ 13868 util; o único run
  medido deu 135,96 s/it + OOM no VAE decode).
- `seed fixed` vs `randomize` no Wan (desvio declarado do 02).
- Qualquer sampler além de euler (canônico) e uni_pc (mascote histórico).
- Geometrias wan novas: cada width/height/length exige re-checar a
  DIVISIBILIDADE (OOM 4) — a skill recusa as indivisíveis, mas só a
  MEDIÇÃO humana diz se a divisível nova renderiza com qualidade.
- `ref2va-Q3_K` sob o backbone h3: CANDIDATO-GEOMETRIA-MAIOR — nunca
  medido; com o orçamento LINEAR da fatia de atenção, os 8,72 GB podem
  comprar geometria acima do teto 608×352 do Q4_K_M (10,76 GB). É a
  pergunta que a skill instrumentaliza — não responde.
- `ref_image_size="1k"` no modo reference (E5b — em voo ao escrever a
  reabertura; a lição E5 está registrada, a confirmação ainda não).
- Os mods FL2VA: bloqueados até existir nó de condicionamento FL2VA
  verificado/provado nesta instalação — depois de medição, entra no allow.
