---
name: aprimoro-audio
description: "RECUSA DE ESCOPO declarada: esta skill NÃO é um gerador de áudio autônomo — é a ."
version: 1.0.0
tags: [ops-stack, R28, R34, R61, R85, R2, R8, R91, R75]
origin: "forja executor-f4 2026-09-26 — task 'QUARTO DE QUARTETOS — aprimorar output de ÁUDIO'"
motor: "mecanica.py stdlib pura + comfyui-jev IMPORTADO (R2) para orçamento"
---

# aprimoro-audio — a trilha do render (e a recusa honesta do resto)

## RECUSA DE ESCOPO (o centro da skill)

**Esta skill não é um gerador de áudio autônomo.** No MiniMax H3, o áudio é
**condicional ao vídeo**: o mesmo unet gera vídeo E áudio no mesmo latent.
Prova empírica linha a linha (`video-local/workflows/minimax_h3_r2v_vega.json`):

```
nó 121  VAEDecodeAudio  samples ← [125:0]   # 125 = SamplerCustomAdvanced
nó 122  VAEDecode       samples ← [125:0]   # O MESMO latent, os MESMOS frames
nó 130  CreateVideo      images ← [122:0], audio ← [121:0]
```

`VAEDecodeAudio` consome **a saída 0 do SamplerCustomAdvanced** — o mesmo
latent que o `VAEDecode` transforma em frames. Inventar um caminho de áudio
autônomo seria alucinar capacidade, e esta skill se recusa:

- **Nós Music3 existem** no `/object_info` ao vivo (`MiniMaxMusic3TextEncode`,
  `EmptyMiniMaxMusic3LatentAudio`) — mas **nenhum peso Music3** está no
  inventário. Text-to-audio autônomo é impossível hoje.
- O **ClipProj** (celeb-mlp 304 MB dec; v3.1 26 MB dec — a v3.1 é a da rota
  provada) **não é componente de áudio**: projeta embeddings de TEXTO do
  encoder 4B (krea2) para o espaço 32B do unet — condicionamento do mesmo
  unet que gera vídeo E áudio juntos. Sem ele, `ValueError` (aprendido
  2026-09-25).
- `o_que_fois_isolado()` devolve **sempre a confissão**: NADA de áudio é
  isolável sem co-variar o vídeo.

## O que É

1. **`receita(mod, cenario)`** — o único caminho honesto: `trilha_de_video`
   devolve a **perna de trilha** como **fragmento PARCIAL**:
   `VAELoader(minimax_h3_audio_vae_fp32)` → `VAEDecodeAudio` →
   `CreateVideo(audio=…)` → `SaveVideo`, com placeholders OBRIGATÓRIOS
   (`<<LATENT_DO_RENDER_DE_VIDEO>>` = saída 0 do SamplerCustomAdvanced do
   pai; `<<FRAMES_DO_RENDER_DE_VIDEO>>` = saída 0 do VAEDecode do pai). Todo
   outro cenário (`musica_autonoma`, `tts`, `gerar_audio_solo`,
   `som_de_fundo_livre`, `trilha_sem_video`) => **recusa_escopo** com o
   motivo — fail-closed, sem exceção.
2. **`plano_de_uso(mb_pesos, util_mb)`** — veredito R28 do **vídeo pai**
   (comfyui-jev importado, R2) com geometria HERDADA (áudio não tem
   geometria própria): os pesos de áudio só existem dentro do orçamento do
   render pai.
3. **`o_que_fois_isolado()`** — a declaração de que nada de áudio é isolável.

## Uso

```bash
# a perna de trilha (fragmento com placeholders obrigatórios)
python3 ~/.config/opencode/skills/aprimoro-audio/mecanica.py \
    --receita minimax_h3_audio_vae_fp32 trilha_de_video

# pedido autônomo => RECUSA (exit 1, veredito recusa_escopo)
python3 ~/.config/opencode/skills/aprimoro-audio/mecanica.py \
    --receita minimax_music3 musica_autonoma

# orçamento dos pesos de áudio dentro do render pai (comfyui-jev importado)
python3 ~/.config/opencode/skills/aprimoro-audio/mecanica.py --plano 909 13868

python3 ~/.config/opencode/skills/aprimoro-audio/mecanica.py --selftest
python3 ~/.config/opencode/skills/aprimoro-audio/tests/test_aprimoro_audio.py -v
```

## Veredito (3 valores categóricos — só UM positivo)

| Veredito | Quando |
|---|---|
| `acoplado_ao_video` | o ÚNICO positivo: trilha ligada ao latent do pai |
| `recusa_escopo` | qualquer pedido autônomo / mod que não é a perna |
| `envelope_incompleto` | fail-closed: campo faltando/inválido, sem exceção |

## Doutrina do crivo (compartilhada com as skills irmãs)

> Toda medição declara a variável isolada. Número sem variável isolada
> declarada **não é atribuível** — e no áudio a resposta honesta é que
> **não existe variável de áudio isolável**: mexer no áudio sem mexer no
> vídeo não é uma medição existente nesta arquitetura. Nenhuma constante de
> qualidade: a qualidade da trilha está **sem número** (ninguém mediu).

## Quarteto R85 (R91 — não ignita incompleto)

`SKILL.md` (esta ontologia) + `gabarito.json` (contrato allow/deny — fonte
única R77; a deny-list inclui os nós de áudio autônomo que existem ao vivo
**sem pesos**) + `mecanica.py` (motor fail-closed) + `schema.gbnf` (barreira
física: `vae_audio` fechado no ÚNICO peso produtor de áudio do inventário).

## O que ainda precisa de MEDIÇÃO HUMANA (sem número aqui)

- Qualidade da trilha H3 (578 MiB de audio VAE decodificando o latent) —
  ninguém mediu; está sem número por decisão.
- Se a variante celeb-mlp do ClipProj (304 MB dec) muda algo na trilha —
  sem medição (a rota provada usa v3.1).
- Áudio autônomo: **bloqueado por falta de pesos** (Music3) — quando houver
  pesos no inventário, a skill ganha cenário novo via medição, não por
  invenção.
