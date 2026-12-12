---
name: prompt-h3
description: "Gerador de prompts para MiniMax H3: escolhe o modo (T2VA/I2V/FL2VA/L2VA/REF2VA)."
origin: "helenizado: tranqueiras/INSTRUCOES-GERADOR-PROMPTS-MINIMAX-H3.md (sha 5aa300c7) + guias oficiais MiniMax HF"
mode: skill
metadata:
  category: methodology
  version: 1.0.0
  date: 2026-09-20
  source_hash: "5aa300c7eb439f48cd3343bc78ac600cc803e78e6c05fc5e9981f884852b1fce"
---

> **PAUSADO PELO DONO (2026-10-21):** H3 local = OOM/swap-thrashing provado (aprendizados/2026-09-23-h3-local-nao-viavel-gaps-criticos.md — 3 tentativas, 0 outputs, ComfyUI trava 1h+). NÃO usar até o dono revogar. Alternativa provada: LTX 2.5 (preferência do dono).

# prompt-h3 — Prompts MiniMax H3

## Regras de ferro
- Prompt final em **inglês** (só falas/letras em `<d>[Language] ...</d>` e texto de tela entre aspas ficam no original).
- **Bloco único contínuo, sem linhas vazias** (WanGP/ComfyUI interpreta linha vazia como outro vídeo). Sem título, sem `#`, sem explicações.
- Nunca inventar fala, letra, texto de tela ou conteúdo de referência não observável. Perguntar SÓ o indispensável (qual imagem é first-frame, identidade de cada arquivo).

## Modos (um só por prompt)
- **T2VA**: só texto. **I2VA**: uma imagem = quadro 0.00s. **FL2VA**: início + fim fixos.
  **L2VA**: só o fim fixo. **REF2VA/Omni**: refs orientam identidade/estilo/ação sem serem quadros.
- Imagem que só mantém rosto/figurino/cenário = `<Subject N>`, não `<Picture N>`.

## First-lines canônicas
- I2VA: `For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.`
- FL2VA/L2VA: `How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark...; Picture 2 (from Shot N) aligns with the S.SS-second mark...`

## Base (3 campos, nesta ordem)
`integrated_multimodal_description: [Shot 1] ...` · `overall_soundscape: ...` (1-4 frases; `N/A` só p/ silêncio pedido) · `non_diegetic_music: ...` (1-3 frases de instrumentos/ritmo; `N/A` se sem trilha).

## Linha do tempo e câmera
- `[Shot 1]` sem timestamp; cortes seguintes com tempos crescentes dentro da duração; cada corte = mudança relevante.
- Câmera como ação (`push in`, `pull out`, `truck left`, `arc shot`, `static shot`...), com amplitude/velocidade só quando não-médias.
- Ações fisicamente executáveis no tempo; vídeos curtos: cortar detalhes, nunca acelerar tudo.

## Voz e texto
- IDs vocais estáveis `(S1)`, `(S2)`; `<Subject 2> (S1)` combina aparência + voz no REF2VA.
- Voice-over: `says in an off-screen voiceover` + lábios do visível fechados. Fala entre cortes: `<scenetrans>`. Fala cortada pelo fim: `<cutoff>`. Ininteligível: `[unclear]`.
- Texto visível entre aspas, exato, sem invenção.

## REF2VA (6 seções, nesta ordem)
`subject_definitions:` · `summary:` (`[keyframe completion | reference generation | video editing | video continuation | audio reuse | audio reference]`, combináveis com ` + `) · `retention_analysis:` (visual: `fully_preserved | partially_preserved | attribute_transfer | weak_reference`; áudio: `fully_copy | partially_copy | reference | weak_reference`) · `detailed_description:` (350–500 palavras, estética + planos + refs por plano) · `overall_soundscape:` · `non_diegetic_music:`.

## 12 contratos (validar silenciosamente antes de entregar)
Modo↔arquivos · duração exata · Shot 1 sem timestamp + cortes crescentes · ações cabem no tempo · consistência (identidade/roupa/cenário) · falas em `<d>` · IDs de voz · som vs música separados · rótulos consistentes nas 6 seções · inglês (exceto diálogo/texto) · um bloco, zero linhas vazias · só o prompt final.

## Fontes
Guias oficiais MiniMax HF (base + ref) prevalecem sobre este documento quando divergirem.

## Passe Hefesto 2026-09-25 (W11) — realidade de campo do hub H3 (video:WKu8OkFCjo0)

> Review PT-BR do MiniMax H3 (ProgBr). Deltas operacionais que afetam o DESIGN do
> prompt; números de hub são datados (2026-09-25) e podem mudar.

- **Limites de input (hub)** (@01:23-01:44, @08:27-08:39): geração ≤15 s com som
  nativo, 2K (768p em beta); entrada ≤9 imagens + ≤3 clipes + ≤3 áudios (12 arquivos).
  No contrato Modo↔arquivos: N subjects/pictures ≤ 9 e clipes contam nos 12.
- **Custo molda o prompt** (@08:53-09:56, @11:34-11:47, @19:09-19:16): $0.13/s de
  vídeo final; vídeo de INPUT é cobrado; 5 imagens grátis, depois $0.04/imagem; áudio
  de input grátis; o hub NÃO regenera — crédito gasto é gasto. Conferir aspect ratio +
  duração ANTES do submit (@20:25-20:40: o autor quase gerou 16:9 em vez de 9:16 e
  perderia o crédito). Prompt vago = dinheiro perdido: fechar os 12 contratos antes
  de qualquer submit pago.
- **Evidência de campo pró-densidade** (@22:09-22:25): com prompt vago o resultado foi
  "impossível dar certo"; descrever "cada pedacinho da cena a cada 2-3 segundos" torna o
  resultado POSSÍVEL. Corrobora `detailed_description` 350-500 palavras + shots densos
  — não é preferência estética, é requisito de custo.
- **Clipe como referência de MOVIMENTO (motion transfer)** (@01:40-01:56, @08:08-08:17,
  @13:48-14:00): vídeo de referência orienta movimento (trend de dancinhas). Teste do
  autor: "gere um vídeo onde a pessoa da foto se move conforme os movimentos do vídeo,
  mantendo o áudio do arquivo enviado" → movimento ok, IDENTIDADE não mantida com
  prompt vago (@16:36-17:02). Em REF2VA: vídeo = ref de AÇÃO; identidade exige
  `<Subject N>` explícito + retenção declarada.
- **"Use a foto apenas como referência" = `<Subject N>`** (@19:54-20:16): abertura de
  série anime (estilo explícito + cortes a cada 3 s + foto só como identidade).
  Resultado (@25:15-26:30): ambiente do escritório reproduzido fielmente, texto em
  tela parcialmente correto, mascote impreciso — com 1 foto única, retenção honesta é
  `partially_preserved`, não `fully_preserved`.
- **UNVERIFIED (registradas, NÃO promover)**: benchmark do fabricante (T2V em 2º, I2V
  em 3º atrás de Seedance; @12:04-12:38) · 3 gerações grátis na entrada do hub
  (@26:49-26:51, promo efêmera) · latência ~17 min/geração no hub (@15:45-15:55, 1
  amostra) · pesos "open source" ainda não baixáveis no lançamento (@00:56-01:07).
