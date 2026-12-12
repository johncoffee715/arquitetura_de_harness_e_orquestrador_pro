---
name: porta-modelo
description: "Onboarding de modelo novo (pesos) em estágios com checagens de paridade: formato."
origin: "helenizado: hao-ai-lab/FastVideo .agents/skills/add-model-* (Apache-2.0, 2026-09-20)"
mode: skill
metadata:
  category: methodology
  version: 1.1.0
  date: 2026-09-20
  emenda: "2026-09-30 forja R6 - 4 gates de integridade (gm-vWGhX3aeFcg D3, b4-_TqziCObVAk D3, b3-5qnaVPrfqd4 D7, doc-comfy-upscale-lora D5)"
  source_hash: "FastVideo main 2026-09-21; sessao 2026-09-18-autonoma"
---

# porta-modelo — Onboarding de pesos em estágios

Estágios (parar no primeiro que falhar; cada um com evidência):
1. **Formato**: layout esperado pelo loader (ex.: Comfy-Org single-file vs diffusers/ —
   FastH3 no HF é diffusers, NÃO drop-in no ComfyUI; preferir single-file).
2. **Paths**: arquivo resolvido via `extra_model_paths.yaml` + pasta correta
   (`text_encoders` enxerga `clip/`; `diffusion_models`, `vae`, `loras`, `clip`,
   `upscale_models` — modelos ESRGAN-class `.pth` baixados do **OpenModelDB**
   (openmodeldb.info, fonte canônica NOVA: não é HF nem CivitAI; fator de
   magnificação = metadado de escolha; doc oficial ComfyUI).
3. **Smoke tiny**: workflow mínimo (≤832×480, ≤25f, ≤8 steps) POSTado e executado;
   aceitar SOMENTE `success` com arquivo de saída real.
4. **Paridade**: checar armadilhas conhecidas antes de culpar os pesos —
   chaves dotted p/ autogrow (0.36), canais do VAE (Wan2.2 = 48, não 16),
   `weight_dtype`, `shift` do scheduler, device do encoder.
5. **Grade visual**: ≥3 frames do smoke inspecionados (zero distorção/smear) — dono julga o final.
6. **Baseline**: tempo + pico VRAM/RAM/swap do smoke registrados; extrapolação linear
   (pixels × frames × steps) com folga 1.5×; abortar se extrapolação > banda autorizada.
7. **Promoção**: somente então o modelo entra no render real; seeds, prompts e tempos
   vão ao decision-log (proveniência).

## Gates de integridade (2026-09-30, forja R6) — `mecanica.py`

Quarteto R85/R91: este .md + `gabarito.json` + `mecanica.py` + `schema.gbnf`. Cada
gate é fail-closed, sai tipado (auto-validado contra o schema antes de imprimir —
violação ⇒ exit 3; veredito vermelho ⇒ exit 1) e carrega a própria fonte:

1. **manifest-diff do conversor** — `check-manifest --fonte DIR --output DIR`,
   dispara ANTES do estágio 3 (smoke) em qualquer conversão/download (GGUF da
   fitragem/, merges LoRA, checkpoints próprios): exige tokenizer + chat_template
   verificáveis no output. Faltando `chat_template.jinja` (ou equivalente:
   `chat_template.json`, campo `chat_template` embutido em `tokenizer_config.json`)
   ⇒ **FAIL nomeando o arquivo ANTES do smoke** — os 3 modos de falha crescentes
   medidos como motivo: (1) erro duro `tokenizer.chat_template is not set`;
   (2) `prompt must contain at least one token` (família tokenizer incompleta ⇒
   prompt vazio depois do boot); (3) gibberish silencioso (vocab descartado ⇒ roda
   "ok" e responde lixo, zero erro — a falha mais cara). *Fonte:
   aprendizados/2026-09-30_gm-vWGhX3aeFcg.md DELTA 3 (FreeToken).*
2. **pin de dependência exato** — `check-pin --baseline F [--ambiente F]`,
   estágio 6: modelo com custom code (`trust_remote_code`) registra pin EXATO no
   baseline (ex.: Transformers 4.57.1 — "The newest version breaks the model's
   custom code"); constraint vaga (`>=`, `^`, `~`, `*`) ⇒ FAIL; versão do ambiente
   ≠ pin ⇒ **RE_PROVA_OBRIGATORIA** — estágios 3+5 re-rodam antes de qualquer
   render real. *Fonte: aprendizados/2026-09-30_b4-_TqziCObVAk.md DELTA 3 (TeleOCR).*
3. **pairing (clip_name × unet)** — `check-pairing --clip N --unet N`, pré-render:
   par catalogado no `gabarito.json` ⇒ VERIFICADO; par vedado ⇒ FAIL nomeando a
   modalidade; fora de ambos ⇒ **NAO_VERIFICADO ⇒ recusa pré-render** (padrão
   boot_sem_args_canonicos). As 2 modalidades que o gate distingue: **pe_*
   silencioso** (prompt enhancer no CLIPLoader ⇒ ruído RGB puro SEM erro —
   qwen-image-2.1 SKILL.md L71-74) × **KSampler tardio** (encoder de tamanho errado
   carrega, grafo sobe, explode SÓ no sampling — render inteiro perdido; 8B no
   Z-Image). Casamento por substring casefold SEM normalizar `-`/`_`: candidato da
   fitragem (dashes) não herda o veredito do par validado (underscores). Catálogo
   cresce no estágio 7 (promoção) com evidência de render. *Fonte:
   aprendizados/2026-09-30_b3-5qnaVPrfqd4.md D7.*
4. **estágio Paths + upscale** — `check-paths`: drift-gate da emenda do estágio 2
   (linha `upscale_models`/OpenModelDB sumir do doc ⇒ FAIL nomeando o faltoso). A
   pasta já era mapeada no `extra_model_paths.yaml` e estava VAZIA — nunca listada
   no estágio Paths, nenhum modelo de upscale onboarded. *Fonte:
   aprendizados/2026-09-30_doc-comfy-upscale-lora.md DELTA 5 (doc oficial ComfyUI).*

`mecanica.py self-test` roda os 12 casos (fixtures em /tmp/opencode): vermelhos
disparam NOMEANDO (manifest capado, pin vago/divergente, par estranho/vedado),
verdes fecham (baseline íntegro, par validado da casa, paths emendado).

Anti-padrões (lições pagas): pular o smoke e renderizar direto; culpar VRAM quando é
canal de VAE errado; re-renderizar sem baseline após OOM; aprovar por stills.
