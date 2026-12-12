---
name: aprimoro-imagem
description: "Aprimora o output de IMAGEM por pipeline."
version: 1.1.0
tags: [ops-stack, R28, R34, R61, R85, R2, R8, R91, R75]
origin: "forja executor-f4 2026-09-26 — task 'QUARTO DE QUARTETOS — aprimorar output de IMAGEM' + 2026-09-30 (forja R5 mídia-docs: cenário upscale_model pós-geração + caveats T2I-fotorreal/sombra-iluminação de terceiro — doc-comfy-upscale-lora D1-D4 + b3-5qnaVPrfqd4 D4/D6)"
motor: "mecanica.py stdlib pura + comfyui-jev IMPORTADO (R2) para orçamento"
---

# aprimoro-imagem — receita por cenário + orçamento + isolamento declarado

## O que É

A peça que converte o aprendizado honesto do crivo A/B de 2026-09-26 em
ferramenta. O crivo variou UMA variável (quantização do unet) sob UM pipeline
fixo — e por isso **mediu quantização, não pipeline**. As outras quantizações
não foram provadas piores em geral; foram provadas piores *sob aquele
pipeline*. Esta skill entrega o que faltava para testar a outra metade:

1. **`receita(mod, cenario, ...)`** — grafo ComfyUI API-format com
   sampler/scheduler/**prompt** escolhidos pelo **cenário** (R61: sampling por
   papel, não um fixo). Cenários: `crivo_ab` (reprodução exata do pipeline
   fixado), `retrato_editorial`, `produto`, `texto_na_imagem`, `upscale_model`
   (pós-geração, doc oficial 2026-09-30), `livre`.
2. **`plano_de_uso(mb_pesos, util_mb)`** — veredito categórico R28
   (cabe|cabe_com_offload|nao_cabe) **importado do comfyui-jev** (R2 — a skill
   não reimplementa orçamento; o jev é o recurso único global).
3. **`o_que_foi_isolado(cenario)`** — a lista de variáveis que o ensemble fixa
   no `crivo_ab`, e a **confissão explícita de nada isolado** em qualquer
   outro cenário. É o coração da doutrina: obriga quem mede a declarar o que
   varyou, senão o número não é atribuível.

O wiring do grafo espelha os workflows **provados** (skill qwen-image-2.1,
workflows `qwen21_t2i_*.json`; crivo 2026-09-26): o latent sai do próprio
`TextEncodeQwenImage21` (output 2), `UnetLoaderGGUF` carrega o GGUF canônico
com o patch `arch:qwen_image` (backup `loader.py.bak-pre-qwenarch-20260926`,
NÃO reverter). Log canônico de sucesso: `compatibility mode 'sd.cpp'
[arch:qwen_image]` seguido de `Requested to load QwenImage21`.

## O que REJEITA ser

- **Não é gerador de benchmarks.** Nenhuma constante de qualidade. Nenhuma
  promessa de stepside. Nenhum sampler além de `euler` foi medido (só é
  `proven` o que o crivo usou); os outros são **hipótese de papel declarada**
  no campo `nao_medido` da receita.
- **Não finge prompt expansion no grafo.** O modelo PE
  (`qwen3.5_9b_qwen_image_2.1_pe_i2i.int8_convrot`, 9471 MB dec) está no
  disco, mas o nó consumidor (`PromptExpander`) está **AUSENTE** do
  `/object_info` desta instalação. O campo `prompt_expandido` do envelope é
  decidido FORA do grafo, pelo decisor que preenche o `schema.gbnf`. Recusar é
  a única opção não-alucinada.
- **Não roda mod fora do allow.** `qwen-image-2.1-Q4_K_M.gguf` apareceu no
  disco (16:11) mas estava **ausente do /object_info vivo** na verificação de
  2026-09-26 17:0x — fora do allow até re-verificação. Fail-closed.
- **Não aceita envelope incompleto.** Campo faltando => `veredito: nao_cabe`
  + `motivo: envelope_incompleto:<campo>`, **sem exceção** (R28/R81).

## Uso

```bash
# reprodução exata do crivo (re-mediação atribuível de quantização)
python3 ~/.config/opencode/skills/aprimoro-imagem/mecanica.py \
    --receita cand-A-qwen21-Q2_K crivo_ab --prompt "..." --seed 7

# receita por cenário (R61) — template próprio, sampling por papel
python3 ~/.config/opencode/skills/aprimoro-imagem/mecanica.py \
    --receita cand-A-qwen21-Q2_K retrato_editorial --assunto "uma codificadora veterana" --seed 7

# orçamento R28 (importa comfyui-jev — R2)
python3 ~/.config/opencode/skills/aprimoro-imagem/mecanica.py --plano 12493 13868

# declaração de isolamento (crivo = lista fixada; resto = confissão de nada)
python3 ~/.config/opencode/skills/aprimoro-imagem/mecanica.py --isolados crivo_ab

# contrato da forja + testes de comportamento
python3 ~/.config/opencode/skills/aprimoro-imagem/mecanica.py --selftest
python3 ~/.config/opencode/skills/aprimoro-imagem/tests/test_aprimoro_imagem.py -v
```

Em Python: `import` via `importlib.util.spec_from_file_location` (mesmo padrão
que o `comfyui-jev` usa para o cliente da malha).

## Cenários (R61 — sampling por papel)

| Cenário | Sampler | Scheduler | Passos | CFG | Res. | Status |
|---|---|---|---|---|---|---|
| `crivo_ab` | euler | simple | 20 | 1.0 | 1024 | **PROVADO** (crivo 2026-09-26, veredito humano elegeu cand-A) |
| `retrato_editorial` | euler_ancestral | karras | 20 | 1.0 | 1024 | hipótese de papel (3 variáveis novas vs crivo — nada isolado) |
| `produto` | euler | simple | 20 | 1.0 | 1024 | sampling provado; template de produto NÃO medido |
| `texto_na_imagem` | euler | simple | 20 | 1.0 | 1024 | sampling provado; legibilidade é capacidade documentada do Qwen-Image 2.1 (skill qwen-image-2.1), não re-benchmarkada |
| `livre` | explícito | explícito | explícito | explícito | — | chamador é dono do plano; `o_que_foi_isolado` declara NADA isolado |
| `upscale_model` | — (pós-geração, sem sampler) | — | — | — | — | **NOVO 2026-09-30** (doc oficial): `UpscaleModelLoader`→`ImageUpscaleWithModel` pós-VAEDecode; VRAM desprezível (~64MB); NÃO medido — nenhum .pth no disco |

## Cenário `upscale_model` (pós-geração — doc oficial tutorials/basic/upscale)

Receita API-format **append** no grafo de qualquer cenário (após o VAEDecode,
o caminho oficial "generate smaller first, then upscale"): `UpscaleModelLoader`
(PRESENTE no /object_info vivo, input `model_name`; .pth em
`models/upscale_models`) → `ImageUpscaleWithModel` (inputs
`upscale_model`/`image` — nó JÁ no allow do gabarito) → SaveImage passa a
consumir a saída ampliada. Doutrina oficial (D2): "the default SD1.5 model
often struggles with large-size image generation. To achieve high-resolution
results, we typically generate smaller images first and then use upscaling
techniques" — análogo à doutrina vídeo (geometria ÷ duração no mesmo budget):
NÃO forçar resolução maior no sampler.

Modelo por tipo de conteúdo (R61 pós-geração, D3): "RealESRGAN:
General-purpose upscaling; BSRGAN: Excels with text and sharp edges; SwinIR:
Preserves natural textures, ideal for landscapes" + "Comparative Testing:
Different models perform better on specific image types - test multiple
options" → `texto_na_imagem`→BSRGAN · `produto`/`retrato_editorial`→RealESRGAN
· `livre` (paisagem)→SwinIR.

Cadeia (D4): "Combine multiple upscale nodes (e.g., 2x → 4x) for ultra-high
magnification" — fator COMPOSTO declarado no envelope (`isolados`:
"fator_upscale: 8 = 2x→4x encadeado"); 1 modelo = fator único declarado.
**Número sem fator declarado não é atribuível** (doutrina do crivo).

VRAM: modelos ESRGAN-class ~64MB — desprezível vs re-render 2K/4K na Vega
16GB. Fonte de modelos: OpenModelDB (openmodeldb.info) — fonte NOVA (nem HF
nem CivitAI); fator de magnificação no canto superior direito do card; salvar
.pth em `ComfyUI/models/upscale_models` (casa:
`{{HOME}}/pesos confyui/upscale_models/` — pasta EXISTE e está VAZIA,
verificado 2026-09-30: primeiro .pth entra via porta-modelo).

**STATUS HONESTO**: cenário NÃO medido — "validado" hoje = assinatura compila
(validar_grafo OK + nós no /object_info vivo); só POST /prompt com saída real
marca funcional (armadilha_validacao_estatica do gabarito). Teste
falsificável (ranking #5): 1 imagem 1024² → 2× sem re-render, fator declarado
no envelope.

## Caveats de modelo medidos por TERCEIRO (b3-5qnaVPrfqd4, 2026-09-30)

- **T2I fotorreal NÃO é first-choice do 2.1** (afeta `retrato_editorial`):
  A/B de terceiro (mesma seed/prompt/latent vs Z-Image Turbo): "can sometimes
  struggle with human anatomy. Even after increasing the [CFG] value, the
  anatomy problems are still there"; pele "totally overloaded with noisy
  little speckles"; cabelo "duplicated growth patterns"; renda "blur
  together... merging into a soft and indistinct mass" MESMO no cfg 2;
  veredito do autor: "for basic text to image, [it] is probably not your best
  choice". Requisito fotorreal de pele/cabelo/padrão fino ⇒ known-weakness
  declarada no envelope; Z-Image-Turbo (Apache 2.0, 6B) é o candidato
  porta-modelo do GAP.
- **Sombra/iluminação vira DIMENSÃO da grade de QA**: "completely failed to
  render a realistic shadow" / "struggles to adjust the shape and lighting
  of an edited object to match its new surrounding scene" — toda entrega de
  EDIÇÃO ganha pergunta explícita ao JUZ :9188 sobre sombra/luz coerente com
  a cena; requisito de sombra ⇒ rota de máscara localizada (inpaint-outpaint)
  ou pós-tratamento — NUNCA prometido no envelope.

## Doutrina do crivo (compartilhada com as skills irmãs de áudio/vídeo)

> Toda medição declara a variável isolada. Número sem variável isolada
> declarada **não é atribuível**. "Melhor" só existe como "melhor **sob o
> pipeline declarado**" — o que o crivo de 2026-09-26 provou foi: sob
> euler/simple/20/cfg-1.0/1024/VAE-bf16/encoder-int8_convrot, o humano preferiu
> `cand-A-qwen21-Q2_K.gguf`. Nada mais foi provado — e é exatamente o que esta
> skill existe para medir direito.

## Mods (quantizações do unet — allow-list do gabarito.json)

| Mod | MB dec | Status |
|---|---|---|
| `cand-A-qwen21-Q2_K.gguf` | 2466 | **CANONICO** — veredito humano do crivo, sob o pipeline fixo |
| `cand-B-qwen21-Q2_K.gguf` | 2562 | NAO_PROVADO sob outros pipelines (provado pior APENAS com tudo fixo) |
| `cand-C-qwen21-Q3_K_XL.gguf` | 3612 | idem |

## Quarteto R85 (R91 — não ignita incompleto)

`SKILL.md` (esta ontologia) + `gabarito.json` (contrato allow/deny, fonte
única R77) + `mecanica.py` (motor determinístico fail-closed) + `schema.gbnf`
(barreira física da entrada de decisão). O motor **lê** o gabarito (allow de
nós/samplers/schedulers/mods/cenários) e **importa** o comfyui-jev para
orçamento — nada é duplicado (R2/R8).

## O que ainda precisa de MEDIÇÃO HUMANA (sem número aqui)

- `euler_ancestral`+`karras` no retrato editorial (e qualquer outro sampler
  além de euler em qualquer cenário).
- Os templates de prompt por cenário (produto, texto na imagem).
- `cand-B` e `cand-C` **sob** os cenários de pipeline — a pergunta "dá para
  extrair das outras o que o ecossistema LLM extrai" continua em aberto; esta
  skill dá o instrumento (receita + isolamento declarado), não a resposta.
- 2K nativo (`resolution 2048`) no `texto_na_imagem` — o nó aceita, ninguém
  mediu neste cenário.
