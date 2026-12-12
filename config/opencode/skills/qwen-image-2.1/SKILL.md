---
name: qwen-image-2.1
description: "Motor LOCAL de geração/edição de imagem Qwen-Image-2."
origin: >
  hefesto-mix 2026-09-25: 2 transcrições integrais (R107) — "Qwen-Image-2.1 7B review"
  (gzGTtUZJJek) + "MiniMax H3 aberto" (WKu8OkFCjo0) — + 5 falhas medidas empiricamente
  na Vega Pro VII 16GB (R29, evidência fresca: cerebro com IA/aprendizados/
  2026-09-25-qwen-image-21-local-vega.md). v1.0.0 (2026-09-21, vídeo uMcEb7U0B3w) tinha
  6 claims refutados pela medição — expurgados na autofagia v2 (ver seção Autofagia).
mode: skill
tags: [qwen, image-gen, rgba, comfyui, difusao, local, vega-16gb, bf16, cfg-1, image1-base, kernel-bug, hefesto-v2]
metadata:
  category: motor
  version: 2.1.0
  date: 2026-09-30
  evidence:
    - "medição local Vega Pro VII 16GB: 1024x1024/25 steps/cfg 1.0 = 6.3 min; 1344x768 ≈ 6 min; pico 10.2 GB VRAM + 3.5 GB offload (--lowvram)"
    - "saída real: projetos/video-mascote-30s/output/qwen21-oficial_00001_.png (workflow qwen21-oficial.py, 7 nós)"
    - "spec oficial Comfy-Org/workflow_templates image_qwen_image_2_1_t2i.json: 7 nós, KSampler [0,'fixed',25,1,'euler','simple',1]"
    - "card Comfy-Org/Qwen-Image-2.1: modelos pe_* são prompt enhancer (TextGenerate); encoder real = qwen3vl_8b_*"
    - "transcrição gzGTtUZJJek L70-72/L773-780 (image 1 = base), L484-488 (cfg 1.0), L477-482 (2K nativo), L809-810 (ref ≤720p), L870-872 (prompt simples falha), L913-920 (licença de saídas)"
    - "transcrição WKu8OkFCjo0 L223-224 ($0.13/s), L215-217 (12 arquivos), L555-559 (~50 min/10s), L329-335 (cadeia Qwen→H3)"
    - "doc oficial tutorials/basic t2i+i2i (2026-09-30, forja R5 mídia-docs): control_after_generate (D4), PreviewImage (D12), batch_size no latent (D13), weight-syntax = regime CLIP NÃO portável (D3) — JSONs extraídos dos PNGs oficiais"
---

# qwen-image-2.1 — Motor de imagem local validado (v2, pós-autofagia)

## Ontologia

Modelo unificado de geração + edição (família Qwen): **7B params em 32 camadas
Single-Stream DiT** (a versão ANTERIOR tinha 20B — o 2.1 encolheu e melhorou), atenção de
granularidade mista e reuso de prefixo KV entre gerações encadeadas. O canal alpha é
cidadão de primeira classe: o modelo APRENDEU transparência, não pós-processa fundo.
Saídas: PNG RGBA direto, edição localizada, extração de sujeito, texto renderizado
legível, nativo até 2K sem upscale.

## Status do runtime (v2 — A5 resolvido)

**INSTALADO E VALIDADO** no ComfyUI local (:8189). DiT `qwen_image_2.1_bf16.safetensors`
(13.25 GiB), encoder `qwen3vl_8b_int8_convrot.safetensors` (8.71 GiB), VAE
`qwen_image_2.1_vae_bf16.safetensors` (0.63 GiB). Saída real em
`projetos/video-mascote-30s/output/qwen21-oficial_00001_.png`. A v1 dizia "nenhuma
instalada ainda" — refutado pela instalação + render.

## Workflow oficial t2i — 7 nós (o ÚNICO caminho correto)

Artefato executável: `workflows/qwen21_t2i_vega.json` (formato API, submetível a
`POST /prompt` do ComfyUI). Os 7 nós da spec oficial `image_qwen_image_2_1_t2i.json`:
`UNETLoader` · `CLIPLoader` (type `qwen_image`) · `VAELoader` ·
`TextEncodeQwenImage21` (gera positive/negative/**latent** — o KSampler pega o output 2;
é por isso que o node tem input `resolution`) · `KSampler` · `VAEDecode` · `SaveImage`.
Parâmetros oficiais: **25 passos, cfg 1.0, euler, simple** (KSampler
`[0,'fixed',25,1,'euler','simple',1]`).

> Nota de validação (R29): o render medido (6.3 min, saída real) usou a variante
> topologicamente equivalente com `EmptyLatentImage` explícito (8 nós,
> `projetos/video-mascote-30s/qwen21-oficial.py`) — o KSampler aceita latent externo
> 1024x1024 com o mesmo resultado. O artefato canônico segue a spec de 7 nós.

### Os 4 antipadrões que produzem ruído (cada um custou render real)

1. **`pe_*` como text encoder** — `qwen3.5_9b_qwen_image_2.1_pe_*` é PROMPT ENHANCER
   (LLM de texto, node `TextGenerate`). Usá-lo no `CLIPLoader` → encoding inválido →
   **ruído RGB puro**. Encoder real = `qwen3vl_8b_{bf16,int8_convrot,w4a8}`. No nome do
   arquivo do repo, a função está explícita: `pe` = enhancer, `qwen3vl_8b` = encoder.
2. **`CLIPTextEncode` + `EmptySD3LatentImage`** (padrão do 2512) — o 2.1 tem node próprio
   `TextEncodeQwenImage21` com inputs `clip/prompt/negative_prompt/resolution`. O input
   chama `resolution`, NÃO `max_resolution` (erro HTTP 400 `required_input_missing:
   resolution`).
3. **cfg ≠ 1.0** — o 2.1 é distilled: oficial é **cfg 1.0**. Herdar cfg 4.0 do 2512
   degrada a saída. Negative prompt só age se o cfg subir (aí você sai do regime oficial).
4. **`ModelSamplingAuraFlow` (shift 3.1)** — existe no 2512, NÃO existe no 2.1 (os 7 nós
   da spec oficial não têm node de shift). Aplicar = ruído numérico.

## Regra de ouro: image 1 = base

> **image 1 = base.** A primeira imagem define composição/ângulo/enquadramento; as
> demais (2..10) são ingredientes que injetam identidade/material.

Teste do autor (gzGTtUZJJek): rosto em `image 1` + cenário em `image 2` → ângulo errado
(o modelo repetiu a base). Trocou a ordem (cenário = `image 1`) → correto. Corolário:
para composição A + identidade B, **A deve ser a image 1**. Mencionar imagens no prompt
como `<image 1>`, `<image 2>` (símbolo de template + número, em inglês).

## Tabela de kernels (medido nesta build — Vega 20 gfx906, comfy_kitchen 0.2.33/0.2.35)

| Componente | Kernel | Veredito |
|---|---|---|
| DiT | `bf16` (13.25 GiB) | **OBRIGATÓRIO nesta build** — funciona com `--lowvram` (10.2 GB VRAM + 3.5 GB offload) |
| DiT | `int8_convrot` (6.76 GiB) | **QUEBRA**: `comfy_kitchen::int8_linear() is missing value for argument 'input_act'` em KSampler. Bug do binding convrot interno do kitchen para o MLP do 2.1 (não é versão do kitchen nem do ComfyUI — `comfy/ops.py:1027` passa `input_act` corretamente). Variante pronta p/ build futura: `workflows/qwen21_t2i_int8.json` |
| Text encoder | `qwen3vl_8b_int8_convrot` (8.71 GiB) | **SEGURO** — roda antes do DiT, kernel diferente, não toca o bug |
| VAE | `bf16` (0.63 GiB) | ok |

## Números medidos (Vega Pro VII 16GB + 32GB RAM — R29, não marketing)

| Cenário | Tempo | Nota |
|---|---|---|
| 1024x1024, 25 steps, cfg 1.0 | **6.3 min** | 100% offline |
| 1344x768, 25 steps, cfg 1.0 | ~6 min | 16:9 nativo p/ vídeo |
| Pico VRAM | ~10.2 GB (+3.5 GB offload CPU) | `--lowvram`, carregamento parcial |
| Referência (RTX 5060 Ti 16GB, 1440p, 25 steps) | 118 s | benchmark do autor do vídeo |

A v1 afirmava que bf16 era inviável em 16GB e EXIGIA quantização — **refutado pela
medição**: bf16 + offload parcial funciona e é a rota canônica. Geometria ≠ custo (R59).

## Escada de passos + LoRA 4-step

| Passos | Uso |
|---|---|
| 25 | default oficial — rápido + decente |
| 40 | intermediário |
| 50 | máximo (lento) |
| 4 + LoRA `Qwen-Image-2.1-Vig-Turbo-4-Step-Lora` (340 MB) | rascunho rápido (~30 s no hardware do autor) |
| **8 + LoRA 4-step** | **sweet spot** — resolve artefatos de mão/tecido do 4-step |

**AVISO**: 4 passos SEM LoRA = 17 s mas lixo (inutilizável). O LoRA carrega via
`LoraLoaderModelOnly` entre `UNETLoader` e `KSampler`. Imagens complexas (muita textura,
pessoas) ainda geram artefatos mesmo com LoRA — para entrega, 25 passos.

## Sweeps de crivo via API (doc oficial básico t2i/i2i 2026-09-30 — defaults SD1.5 NÃO portam)

Alavancas OFICIAIS de iteração via API (`PreviewImage` e o input
`control_after_generate` do KSampler PRESENTES no /object_info vivo, verificado
2026-09-30; fonte: `cerebro com IA/aprendizados/2026-09-30_doc-comfy-basico-t2i-i2i.md`):

- **`control_after_generate`** (input do KSampler; modos
  fixed/increment/decrement/randomize): "Determines seed variation pattern in
  batch generation" — `increment` automatiza a varredura de N seeds sob o
  MESMO pipeline isolado, sem batch-count da UI (1 pipeline × N seeds; só a
  seed varia — combina com a doutrina do isolamento). O workflow oficial i2i
  usa `randomize`; o canônico t2i da casa usa `fixed`.
- **`PreviewImage`** em vez de SaveImage (o JSON oficial i2i usa): preview
  temporário NÃO escreve em `ComfyUI/output` — sweeps A/B do crivo sem
  poluir o disco; voltar a SaveImage só na imagem final.
- **`batch_size`** no latent (doc t2i: `EmptyLatentImage` com batch_size): 
  alavanca de batch DISTINTA do batch-count da UI — na Vega com `--lowvram`,
  batch>1 multiplica ativação/VRAM: passar pelo orçamento (comfyui-jev) antes.
- **JPEG é input válido** no LoadImage (`"image": "02.jpeg"`, `"upload":
  "image"`) — mais leve que PNG para refs ≤720p.
- **RESSALVA weight-syntax (regime CLIP)**: `(keyword:1.2)` é técnica do
  regime SD1.5/CLIP — NÃO portar cegamente: o encoder do 2.1 é Qwen3-VL via
  `TextEncodeQwenImage21`, SEM suporte documentado a peso A1111 (mesma classe
  de erro que herdar cfg 8.0/negative prompt pesado do básico oficial — são
  sintomas do regime cfg-8). Candidato a teste de falsificação 1-seed A/B
  antes de qualquer uso.

## Regras de referência (edição/multi-ref)

- Até **10 imagens** de referência; `image 1` = base (regra de ouro acima).
- **~720p por referência basta** — foto 4K (3712x2000) trava/demora; o autor trocou por
  versão menor. Nunca alimentar 4K como referência.
- `custom size = false` ⇒ a saída **herda a resolução da image 1** (E-013). `true` ⇒
  seletor de resolução (aspect ratio + megapixel: 1=720p, 2=1080p, 3=2K≈4MP).
- Nativo até **2K**; imagem 4K de entrada gera artefato (E-010).

## Prompt

- **RGBA canônico** (formato da própria Qwen): `This is an RGBA image with transparency.
  {descrição}. The image has alpha channel and the background is transparent.`
- **Prompt simples FALHA em edição** (E-012): "prompt simples não funciona. Você precisa
  fazer um prompt realmente bom" — expandir o prompt antes (LLM local, ex: Qwen 3.8).
  Em edição, cite as imagens: `the man of <image 2> wearing the outfit of <image 3> in
  the scenery of <image 1>`.
- Remoção de fundo = imagem de referência + prompt RGBA (sem ferramenta extra).

## Licença (E-014 — corrigida na v2)

> "As saídas não fazem parte dos materiais licenciados. Os usuários mantêm os direitos
> sobre as imagens… pode monetizar com ela. O que você não pode fazer é monetizar com a
> ferramenta em si."

- **SAÍDAS**: suas. Monetizar assets/stickers/thumbnails = PERMITIDO.
- **PESOS/ferramenta**: licença qwen-research — embutir o modelo num produto/serviço
  comercial (ex: app que gera imagem para terceiros) = PROIBIDO sem licença separada.
- A v1 travava até as saídas — refutado pela resposta oficial da Qwen (L913-920).

## Cadeia Qwen-2.1 → MiniMax H3 (E-017 — o workflow completo gratuito)

Ficha de personagem/storyboard/vídeo consistente 100% offline-primário: **Qwen-Image 2.1**
gera a ficha N-painéis (multi-ref, consistência) → painéis viram shots do **MiniMax H3**
(vídeo com som nativo). É a mesma estrutura do prompt de storyboard N-painéis→N-shots.
H3 é open source, MAS:

- **H3 cloud** (E-015): $0.13/s de vídeo final, máx 15 s/geração, 2K; 768p em beta.
  Entrada: ≤9 imagens + ≤3 clipes + ≤3 áudios (12 arquivos); 5 imagens free, depois
  $0.04/imagem; vídeo de entrada É cobrado; **o hub NÃO oferece regenerar** — crédito
  gasto é gasto. 1 min de vídeo = 4 gerações ≈ $6+ (se acertar tudo).
- **H3 local** (E-016): NÃO-VIÁVEL no nosso hardware. Estimativa do autor: ~50 min p/
  10 s mesmo em RTX 5090 (ref2va é CPU-bound). Nossas 3 tentativas locais: int8 OOM
  (39 GB), GGUF swap-thrash 1h+ sem output. Detalhes:
  `cerebro com IA/aprendizados/2026-09-25-qwen21-h3-cadeia-livre.md`.

## Armadilhas medidas (as 5 falhas — sintoma → causa → fix)

| # | Sintoma | Causa | Fix |
|---|---|---|---|
| 1 | Saída = ruído RGB aleatório (20 min perdidos) | `pe_*` (prompt enhancer) usado como `clip_name` | `clip_name = qwen3vl_8b_*` |
| 2 | HTTP 400 `required_input_missing: resolution` / conditioning errado | `CLIPTextEncode`+`EmptySD3LatentImage` do 2512 | node `TextEncodeQwenImage21` (input `resolution`) |
| 3 | Saída degradada | cfg 4.0 herdado do 2512 | **cfg 1.0** (distilled) |
| 4 | Ruído numérico | `ModelSamplingAuraFlow` shift 3.1 (não existe no 2.1) | remover o node — spec oficial não tem shift |
| 5 | `comfy_kitchen::int8_linear() missing 'input_act'` em KSampler | bug do binding convrot do kitchen p/ MLP do 2.1 | DiT **bf16**; encoder int8 pode |

Evidência completa: `cerebro com IA/aprendizados/2026-09-25-qwen-image-21-local-vega.md`.

## Autofagia v1 → v2 (o que foi expurgado e por quê)

| Claim v1 | Veredito da medição | Ação v2 |
|---|---|---|
| bf16 exigia dezenas de GB de VRAM (número herdado do marketing), inviável em 16GB, EXIGIA quant+offload | **CONTRADITO** — bf16 roda com offload parcial (10.2+3.5 GB) | REMOVIDO; números medidos no lugar |
| Licença travava uso comercial das saídas | **CONTRADITO p/ saídas** (E-014) | REESCRITO: saídas suas; restrição é nos pesos |
| GGUF 5/6/8-bit (~4-5GB) como rota leve | **NÃO VERIFICADO** em runtime | Rebaixado a rota secundária UNVERIFIED (sd.cpp/leejet existe, mas nunca rodado aqui) |
| Rota Ollama GGUF+Modelfile (dedução ASR) | **PARTIALLY UNDERSTOOD** (a própria v1 admitia) | REMOVIDA — especulação sem lastro |
| "Nenhuma instalada ainda" | **CONTRADITO** | REMOVIDO — instalado, validado, com saída real |
| Ausência: ordem das refs, cfg, nós, kernel bug, licença de saída, passos | — | ACRESCENTADO (seções acima) |

## Rotas de execução (v2)

1. **ComfyUI local** (CANÔNICA, validada): 7 nós oficiais, DiT bf16 + encoder int8,
   `--lowvram`. Workflows prontos em `workflows/`.
2. **Diffusers** (smoke/bench): `QwenImage21Pipeline` + `enable_model_cpu_offload()`.
3. **GGUF/stable-diffusion.cpp** (UNVERIFIED — não rodado neste harness; se adotar,
   passar pela porta-modelo + crivo A/B R103).

## Regras de ferro

- Pesos NOVOS (ex: w4a8, GGUF) só entram via `porta-modelo` (fitragem/ até canonizar,
  R104). Os 3 pesos atuais já foram promovidos por medição direta.
- QA visual de toda entrega: grade multi-frame + `visao-guardrail` (:9188) PASS (R105).
- Transparência é do MODELO: se o fluxo pedir "remover fundo depois", o prompt RGBA não
  foi usado — corrigir o prompt, não adicionar ferramenta.
- Nunca herdar parâmetros do 2512 (cfg, nodes de shift, CLIPTextEncode) — o 2.1 é outro
  regime (distilled, cfg 1.0, nodes próprios).

## Integrações nativas

- **fotografo**: este motor serve assets/imagens da Academy (mascote, PNG transparente,
  multi-ref) — fotografo decide o QUÊ; esta skill documenta o COMO.
- **video-local**: doutrina distilled-first, offload nomeado, guarda de swap, QA por
  grade — aplicada 1:1 (a medição desta skill É um caso video-local).
- **porta-modelo** + **crivo-padrao/R104** + **visao-guardrail** + **prompt-h3** (o
  lado vídeo da cadeia Qwen→H3).
- **inpaint-outpaint**: p/ retoque com preservação total de região fora da máscara.

## Passe Hefesto 2026-09-25 (W11) — deltas da re-leitura integral (autofagia-merge)

> Re-decompilação das 2 transcrições (R107) contra a v2: a esmagadora maioria dos claims
> já estava coberta (regra de ouro image 1, cfg 1.0, escada 25/40/50, LoRA 4-step,
> licença E-014, refs ≤720p, E-010..E-017). Deltas NOVOS abaixo; nada refutado na v2.

- **E-101 — 3 templates oficiais no ComfyUI** (video:gzGTtUZJJek @14:21-14:30): browse
  templates → "qwen image 2.1" → t2i, edição de imagem e removedor de fundo. O
  removedor de fundo é o MESMO workflow com prompt pronto diferente — não é node novo.
- **E-102 — trade-off bf16 vs int8 (hardware do autor, RTX)** (gzGTtUZJJek @32:53-33:09):
  int8 ~2x mais rápido, porém qualidade e consistência de rosto inferiores; bf16 = dobro
  do tempo e mantém melhor consistência/qualidade. Complementa a tabela de kernels: quando
  o bug `input_act` do kitchen for corrigido, DiT int8 = rascunho rápido, bf16 = entrega.
- **E-103 — GGUF instável também para o autor** (gzGTtUZJJek @36:26-36:44): testou várias
  builds GGUF, nenhuma estável no hardware dele. Corrobora o rebaixamento a UNVERIFIED —
  não promover sem porta-modelo + crivo A/B (R103/R104).
- **E-104 — RGBA ocasionalmente falha em 1 tentativa** (gzGTtUZJJek @06:19-06:30): mesmo
  pedindo fundo transparente, 1 teste não removeu ("não é perfeito, na próxima tentativa
  deve remover"). Nuance à regra de ferro: re-roll 1x ANTES de auditar o prompt RGBA.
- **E-105 — casos de uso comprovados no vídeo** (gzGTtUZJJek): multi-asset numa imagem
  só (4 assets de uma vez, recortar depois; @05:36-05:43) · sequência de frames p/
  animação (@09:49-10:22) · foto → HDRI 360º (@11:09-11:38) · **pixel art = ponto
  FRACO** (falhas na espada; @05:52-06:17 — evitar p/ sprites sérios).
- **UNVERIFIED (registradas, NÃO promover a fato)**: "nível acima do Nano Banana 2/Pro"
  (gzGTtUZJJek @02:50-03:00, @12:57-13:01) · "mais rápido que GPT image, 20 s"
  (@05:23-05:33) — comparações qualitativas sem método controlado.
