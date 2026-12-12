# comfyui-jev — conceito

> Orçamento de VRAM **determinístico** (aritmética pura, stdlib, zero LLM) +
> consulta JEV **consultiva em sombra**. O veredito categórico (R28) é sempre
> da aritmética; a malha só enriquece; o render **nunca** é bloqueado por
> causa da malha. Forja 2026-09-26 (executor-f4).

## 1. Contexto MEDIDO (2026-09-26 — base empírica, não re-derivar)

Hardware: **Vega Pro VII 16 GB** (gfx906, ROCm 5.7), RAM **31,2 GB**.
ComfyUI 0.37.0 sobe com:

```
--listen 127.0.0.1 --port 8189 --lowvram --use-split-cross-attention \
--reserve-vram 2.5 --disable-pinned-memory
```

| Medida | Valor | Natureza |
|---|---|---|
| VRAM total (log do ComfyUI) | 16368 MB | MEDIDO |
| `--reserve-vram` (display KDE no MESMO GPU) | 2500 MB | MEDIDO, **intocável** |
| **util para pesos** (16368 − 2500) | 13868 MB | aritmética |
| RAM disponível p/ offload | 31,2 GB (31200 MB) | MEDIDO (32 GB físicos) |
| Pesos do workflow H3 (em disco) | 20120 MB | MEDIDO |
| **Déficit** (20120 − 13868) | **6252 MB** | aritmética |

Pesos (tamanhos reais em disco): unet `minimax_h3_ref2va_pruned_w4a8` **11226** +
text encoder `qwen3vl_4b_fp8` **5000** + video VAE int8 **3025** + audio VAE
fp32 **578** + clip proj **291** = **20120 MB**.

### Os 4 OOM medidos (relato do usuário — não inventar além disto)

- **OOM 1 — amostragem** (`comfy/ldm/minimax/model.py:189` → `rope.py:85`
  `_rms_rope1` → `torch.nn.functional.rms_norm`): requisição de ativação de
  **1,38 GiB**. Log: `loaded partially; 6378.40 MB usable, 5287.26 MB loaded,
  6073.70 MB offloaded, 1091.14 MB buffer reserved, lowvram patches: 144`.
- **OOM 2 — text encoder** (`comfy/ldm/modules/attention.py:268`
  `attention_basic` → `einsum('b i d, b j d -> b i j', q, k)`): requisição de
  **3,57 GiB**. Log: `loaded completely; 9631.06 MB usable, 4999.47 MB loaded`.
- **OOM 3 — atenção dense do unet materializada** (2026-09-26 à noite, H3
  ref2va Q2_K, `comfyui_8189.log:2299` e `:4678`): 2 OOMs seguidos —
  **16,63 GiB** com i=8929 (4 refs) e **15,32 GiB** com i=8570 (3 refs).
  Cadeia medida: nó `ModelAttentionBackend` (workflow 04,
  `comfy_extras/nodes_model_advanced.py:374-411`) chama
  `set_model_optimized_attention` (`comfy/model_patcher.py:689-695`); o
  override **vence o global** (`comfy/ldm/modules/attention.py:217-223` roda
  antes de `:233`), logo o `--use-split-cross-attention` do boot
  (`attention.py:906-908`) NUNCA roda; `attention_pytorch` (`attention.py:600`)
  → `F.scaled_dot_product_attention` (`comfy/ops.py:63`) sem mem-efficient no
  ROCm 2.3.1 gfx906 (`sdp_utils.cpp:505`) usa o backend MATH e materializa
  `b·h·i·i` inteira em **fp32** (unet GGUF `manual cast: torch.float32` +
  `ClipProj` `h.float()` em `custom_nodes/ComfyUI-ClipProj/clipproj_nodes.py:463`).
- **OOM 4 — atenção FATIADA degenerada** (2026-09-27, Wan 2.2 TI2V fp16,
  `comfyui_8189.prev.log:180-186` e `:393-397`): 2 OOMs idênticos —
  **7,27 GiB** com i=12750 (960×544×97), MESMO com VRAM limpa (15,55 GiB
  livres no boot). Cadeia medida: `wan/model.py:90` →
  `attention.py:233` (wrapper, global split do boot) → `attention_split`:
  steps inicial 4 (silencioso; 3×7803/7502 = 3,12), "out of memory error,
  emptying cache and trying again" (retry no MESMO 4), depois
  "increasing steps and trying again **8/16/32/64**" — nenhuma divide
  12750 = 2×6375, e a ladder nunca desce ao 2 → `slice_size =
  q.shape[1]` (a matriz CHEIA, `attention.py:446`) no einsum da `:453`
  → `raise e` (`:481`). O contraponto PROVADO no mesmo dia: i=9750
  (832×480×97), steps inicial 2 divide, fatia 2,12 GiB → SUCCESS
  (38,84 s/it, 18,03 min, pico 8,10 GB, zero avisos no log).
- Picos: `Allocated peak 13605 MiB`, `GPU reserved peak 15002 MiB` de 16368 —
  batendo no teto.

**A informação que importa: as quatro causas são DIFERENTES.**

| | OOM 1 (amostragem) | OOM 2 (text encoder) | OOM 3 (dense do unet) | OOM 4 (fatiada degenerada) |
|---|---|---|---|---|
| Cresce com | `width × height × frames` (LINEAR) | `tokens²` (QUADRÁTICO) | `i²` (QUADRÁTICO) | `i² × heads × bytes` **÷ fatia alcançável** |
| Fórmula | `px·frames × BYTES_POR_PX_FRAME` | `tokens² × heads × 2 bytes` | `i² × heads × bytes_por_elemento` | `i² × heads × bytes / k` (k=1 sem divisor) |
| Existe sempre? | sim | sim | **NÃO — só com backend pytorch/sdpa no grafo** | **NÃO — só se a ladder não alcança divisor de i** (i ímpar ⇒ sempre) |
| Mitigação ativa | offload (parcial — buffer+pico estoura) | `--use-split-cross-attention` (reduz, não zera) | **remover o nó** (override vence o global: 217-223 > 233) | **geometria divisível** (i % 2^k == 0 com steps inicial alcançável) |
| Alavanca certa | baixar frames/resolução | encurtar prompt | remover `ModelAttentionBackend` / `attention_override=sdpa` | mudar width/height/frames até `tokens_wan22_ti2v` ser divisível (ex.: 832×480×97) |

O envelope registra as quatro **separadas** (`ativacao_amostragem_mb`,
`atencao_encoder_mb`, `atencao_unet_mb` e o bloco `attn_split_*` com k,
matriz cheia e livre na atenção) — nunca colapsa num "pico" único
sem rotular.

## 2. O modelo determinístico

```
util_mb      = vram_total_mb − reserve_efetivo_mb   (reserve NUNCA < 2500)
deficit_mb   = max(0, pesos_mb − util_mb)           (o que TEM que ir p/ offload)
ativacao_mb  = width × height × frames × 16.7 B / 10⁶      [ESTIMATIVA]
atencao_mb   = tokens² × heads × 2 B / 10⁶                [FÓRMULA EXATA]
atencao_unet = i² × heads_unet × bytes_elem / 10⁶         [FÓRMULA EXATA, OOM 3]
               i = tokens_video + 2×tokens_ref + tokens_text
               (SÓ computada se o grafo declara backend pytorch/sdpa)
```

### A regra de decisão do OOM 3 (a que fechou a classe de falha)

Se o grafo contém `ModelAttentionBackend` com attention
pytorch/sdpa/comfy kitchen (sem kernel no gfx906 → fallback pytorch,
`nodes_model_advanced.py:407-409`) ou `GGUFLoaderKJ.attention_override="sdpa"`,
o veredito de `cabe` é **`nao_cabe` independentemente de px/frames**:

1. a alocação é `i²` — nos 2 OOMs medidos, 16,63/15,32 GiB contra 16 GB de
   VRAM; a geometria (360P, 5 s) era a MENOR da família e não salvou;
2. **tokens ausentes não provam nada**: com backend materializante e sem
   `attn_tokens_*`, o orçamento não pode prometer `cabe` (fail-closed,
   motivo `attn_backend_materializante_sem_tokens`);
3. e o porquê de o boot não salvar: o override do nó vence o global —
   `attention.py:217-223` roda ANTES de `:233` — com o nó no grafo o
   `--use-split-cross-attention` do boot NUNCA executa.

### A regra de decisão do OOM 4 (2026-09-27 — a lei da divisibilidade)

O OOM 3 cobria o backend que MATERIALIZA. O OOM 4 cobre o oposto: o
backend **fatiado** do boot canônico (`attention_split`) — que também
pode virar matriz cheia, por uma razão ARITMÉTICA e não de backend. A
linha que decide tudo é a `attention.py:446` (VERIFICADA, quote do código):

```
slice_size = q.shape[1] // steps if (q.shape[1] % steps) == 0 else q.shape[1]
```

Sem divisor, a "fatia" É a matriz cheia `i²·heads·bytes`, alocada no
einsum da `:453` (a linha dos OOMs medidos). E a ladder interna é **cega**:

1. `mem_required = 3 × matriz` (modifier=3, `attention.py:419-420`);
2. steps inicial = `2^ceil(log2(mem_required/mem_free))` (`:421-425`) —
   POTÊNCIA DE 2 determinada pela pressão de memória;
3. OOM ⇒ `steps *= 2` até 64 (`:479-481`) — só sobe, nunca desce;
4. steps inicial > 64 ⇒ RuntimeError imediato (`:429-432`).

**O caso medido (Wan 2.2 TI2V fp16, boot canônico)**: `i=12750 = 2×6375`
é divisível por 2 — mas a ladder começou no **4** (3×7803/7502 = 3,12 ⇒
`2^2`) e subiu para 8/16/32/64; **nenhuma** dessas divide 12750, e a
ladder NUNCA desce ao 2 que dividiria. Resultado: 2 OOMs idênticos com o
alloc exato de 7,27 GiB (matriz cheia) mesmo com VRAM limpa
(`comfyui_8189.prev.log:180-186` — a ladder visível "8, 16, 32, 64" é o
dobro do steps inicial 4 silencioso). Já `i=9750` com a MENOR pressão da
geometria 832×480: steps inicial **2** ⇒ divide ⇒ fatia de 2,12 GiB ⇒
SUCCESS (38,84 s/it, 18,03 min, pico 8,10 GB). E o palco histórico
1280×704×121 ⇒ `i=27280` **divisível por 16** ⇒ fatiada ⇒ as 2 provas
históricas. A MESMA máquina, três destinos — decididos só pela
divisibilidade de i por potências de 2 alcançáveis pela ladder.

**Consequências para o crivo**:
- achatar `i` (menos frames/resolução) **não basta** — o novo `i` tem que
  ser divisível por uma potência de 2 que a ladder alcance na pressão
  da própria geometria;
- `i` **ímpar** é degenerado por construção (nenhuma potência de 2 ≥ 2
  divide) — mas só é FATAL se a matriz cheia não couber na livre;
- o gate compara contra a **VRAM livre NA ATENÇÃO** (7502 MB medidos =
  util 13868 − 6366 "usable" do lowvram, 3 loads), NÃO contra a util
  inteira — é contra a livre que a `attention.py:408` decide os steps;
- motivo novo no envelope: `attn_split_degenerado_i_indivisivel` (e
  `attn_split_steps_iniciais_excedem_64` para o raise imediato da
  `:429-432`).

### Natureza de cada constante (o núcleo da honestidade)

| Constante | Valor | Natureza | Fonte |
|---|---|---|---|
| `BYTES_POR_PX_FRAME` | 16.7 | **ESTIMATIVA — 1 ponto de calibração** | back-solve da requisição medida de 1,38 GiB em 960×544×170f (88.780.800 px·frames). **PRECISA DE RECALIBRAÇÃO** com medições em outras geometrias. |
| `ATTN_HEADS_PADRAO` | 32 | **PRESSUPOSTO** | Qwen3-VL-4B (GQA 32Q/8KV); o log do OOM 2 **não** registra heads. Consistente com a requisição de 3,57 GiB em ~7740 tokens. Caller informa o real por cima. |
| fórmula da atenção | `tokens²×heads×2` | FÓRMULA EXATA | einsum `b i j` fp16 — a conta que matou o OOM 2 |
| `ATTN_HEADS_UNET_PADRAO` | 56 | **MEDIDO (back-solve exato)** | os 2 OOMs de 2026-09-26 batem com h=56: 8929²×56×4 B = 17.858.857.184 B = 16,6323 GiB e 8570²×56×4 B = 16.451.657.600 B = 15,3218 GiB — dois pontos independentes, zero graus de liberdade |
| `ATTN_DTYPE_BYTES_PADRAO` | 4 (fp32) | MEDIDO | unet GGUF `manual cast: torch.float32` no log do boot + `ClipProj` `h.float()` (`clipproj_nodes.py:463`); 2 (bf16) é hipótese p/ callers que controlam o dtype |
| fórmula do i (Wan 2.2 TI2V) | `T_lat×(H//32)×(W//32)` | FÓRMULA EXATA VERIFICADA | `nodes_wan.py:1435` (T_lat `((f-1)//4)+1`, latent H/16×W/16 de 48 canais) + patchify (1,2,2) (`model_detection.py:744`, `wan/model.py:505`); os DOIS pontos medidos batem: 17×30×25=12750, 15×26×25=9750 |
| `WAN22_TI2V_HEADS` | 24 | MEDIDO (derivado) | `model_detection.py:741` `num_heads = dim//128` com dim=3072 do 5B (header safetensors: `head.modulation [1,2,3072]`); consistente com o alloc medido 24×12750²×2 B |
| `WAN22_TI2V_BYTES` | 2 (fp16) | MEDIDO | header safetensors: dtype F16 |
| `VRAM_LIVRE_ATENCAO_PADRAO` | 7502 MB | MEDIDO | 3 loads do Wan fp16 com "usable" 6366.41/6365.06/6365.14 MB (`comfyui_8189.log:142/:355`); livre na atenção = util 13868 − 6366. Reproduz os steps iniciais medidos EXATOS (4 para i=12750, 2 para i=9750). Caller sobrepõe com medição própria |
| ladder do attention_split | só potências de 2, só para cima, teto 64 | FATO do código | `attention.py:421-425` (inicial), `:479-481` (×2 até 64), `:429-432` (raise se inicial > 64) |
| lei do i | `video + 2×ref + text` | LEI EMPÍRICA | os i TOTAIS (8929/8570) são medidos; a quebra por componente NÃO foi medida no log — ref pesa 2× por entrar duas vezes na atenção do unet |
| backend materializante | `pytorch attention`/`pytorch`/`sdpa`/`comfy kitchen attention` | MEDIDO | nó no grafo ⇒ override vence o global (attention.py:217-223 > :233) ⇒ materializa i²; `split`/`sub_quad` processam por chunks e NÃO materializam |
| `RESERVE_VRAM_MINIMO_MB` | 2500 | MEDIDO + DOUTRINA | `--reserve-vram 2.5`; o mesmo GPU dirige o monitor KDE — **baixar congela o desktop**. O `orcamento` clampa para cima e avisa. |
| `UNET_GGUF_Q2_K_MB` | 6400 | MEDIDO | arquivo GGUF Q2_K em disco |
| `PASSO_PATCH` | 16 | FATO do código | `comfy/ldm/common_dit.pad_to_patch_size` |
| MB | 10⁶ B | CONVENÇÃO | mesma aritmética das medidas (11226 MB = "11,2 GB") |

### Árvore de veredito (R28 — 3 saídas, nada mais)

```
entrada faltando/inválida                → nao_cabe   (fail-closed, nunca exceção)
util ≤ 0 (reserve ≥ vram)                 → nao_cabe
deficit > RAM disponível (31,2 GB)        → nao_cabe   (offload não cabe: não é honesto prometer)
backend materializante SEM tokens         → nao_cabe   (OOM 3: i² não se prova por ausência de evidência)
atencao_unet (i²) > util inteira          → nao_cabe   (OOM 3: matriz maior que a VRAM útil toda)
OOM 4: fatia degenerada (sem divisor na   → nao_cabe   (attn_split_degenerado_i_indivisivel; matriz cheia
  ladder) E matriz cheia > livre na atenção               > livre na atenção; steps iniciais > 64 é o
                                                         attn_split_steps_iniciais_excedem_64)
atencao > util inteira                    → nao_cabe   (matriz maior que a VRAM útil toda)
ativacao > util inteira                   → nao_cabe   (nem com TODOS os pesos offloaded)
deficit == 0 E pesos+pico ≤ util          → cabe
caso contrário (e deficit couber na RAM)  → cabe_com_offload
```

`pressao_0_100` = min(100, 100 × (pesos+pico)/util) — gauge monotônico
**consultivo**. No caso real satura em 100 — consistente com os 2 OOMs
medidos ("batendo no teto").

## 3. Alavancas por ORDEM DE CUSTO (qualidade por byte poupado)

Não é ordem alfabética nem gosto: é custo de qualidade por byte poupado, e
cada alavanca devolve o byte poupado estimado para o agente **escolher em
vez de adivinhar**:

| # | Alavanca | Custo | No caso real (medido) |
|---|---|---|---|
| 1 | `--use-split-cross-attention` | **zero** (já ativo) | teto do pico evitado: 3836 MB (chunks de query em runtime) |
| 2 | baixar `frames` (−25%: 170→128) | baixo (vídeo curto) | **366 MB** (8,7 MB/frame) |
| 3 | baixar resolução (passo de 16: 960×544→864×480) | baixo-médio | **305 MB** |
| 4 | encurtar prompt (metade dos tokens) | médio | **2877 MB** (O(N²): ½ tokens = ¼ pico) — SÓ se gargalo = encoder |
| 5 | unet w4a8 → GGUF Q2_K (11226→6400) | alto + outro workflow | **4826 MB** — último recurso |

Regras embutidas: resolução só desce em **múltiplo de 16** (patch alignment
do DiT); prompt só é alavanca quando `atencao ≥ ativacao` (gargalo no
encoder — se o problema for a amostragem, cortar prompt não salva nada).

## 4. Camada JEV — a malha, com honestidade sobre o estado

- **4 lâminas** registradas em `jev-mesh/tooling/templates.json`, **TODAS em
  `status: "sombra"`**: `comfyui.oom_risco` (score baixo/médio/alto),
  `comfyui.alavanca` (noul), `comfyui.offload_viavel` (noul),
  `comfyui.prompt_curto` (noul).
- **Promoção exige R103**: ≥50 amostras + ≥80% acurácia + revisão humana.
  Não existe amostra nenhuma hoje — as 4 primeiras foram registradas na
  forja (backend `edgejev-neural` vivo; `oom_risco` respondeu "medio" com
  confiança 0.50 — exatamente o que se espera de lâmina sem calibração).
- **Estado compacto**: o JEV recebe SÓ o resumo numérico (`util_mb`,
  `pesos_mb`, `deficit_mb`, ativação, atenção, `tokens`, `frames`, `px`,
  RAM, `pressao_0_100`) — nunca o workflow nem o prompt. Sem o veredito no
  estado: a malha pontua risco, não ecoa a aritmética.
- **FAIL-CLOSED ABSOLUTO**: malha fora do ar ⇒ `backend: "offline"`, a skill
  segue só com a aritmética, o veredito não muda, e o render **nunca** é
  bloqueado. Um gate de VRAM que trava render porque a malha caiu é pior
  que nenhum gate. Provado em teste: malha morta e malha viva (fake) dizendo
  "alto risco" → mesmo veredito `cabe_com_offload`.
- Sombra registra em `cerebro com IA/benchmarks/mesh-shadow.jsonl` (mesmo
  formato do `mesh.py`) — é assim que as amostras p/ promoção se acumulam.

## 5. O que a skill NÃO modela (e diz isso no envelope)

- O **buffer de lowvram** (1091 MB medidos) e o `usable 6378 MB` do log não
  entram na conta — são dinâmicos do allocator. A `pressao` saturada cobre
  o caso real empiricamente, mas o modelo não finge prever o allocator.
- `BYTES_POR_PX_FRAME` tem **um** ponto de calibração; outras geometrias
  precisam de re-calibração (medir a requisição de ativação em 2–3
  geometrias e refit linear).
- `heads=32` é **pressuposto** não medido (aviso no envelope quando usado).
- Processos concorrentes na VRAM (o display KDE disputa além do reserve
  declarado) não são modelados.

## 6. Parentes (R8 — catálogo primeiro)

- `jev-mesh` — malha, cliente canônico `jev_client.py`, templates, R103.
- `comfyui-ops` — operação do stack ComfyUI (placement, snapshots, SIGBUS).
- `video-local` — doutrina de render de vídeo local (distilled-first, offload).
- `crivo-padrao` — bateria de métricas R34 para LLMs (não confundir: aqui a
  métrica é VRAM, não t/s).
