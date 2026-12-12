---
name: comfy-explicador
description: "Explica nodes e gargalos de um workflow ComfyUI (API-format: dict plano id->{cla."
version: 1.0.0
date: 2026-10-02
origin: "FORJA hefesto-mix 2026-10-02 (packet W4b, produto 1 / C2) — S-ca: video youtube/RarmR8C9mr8 (raw/2026-10-02-mix-universal/RarmR8C9mr8.txt) + delta aprendizados/2026-10-02_yt-RarmR8C9mr8.md (D1/D2/D3/D5) + triagem 2026-10-02_mix-universal-triage-jev.md candidato 2 (rapido 0,89)"
category: ops-stack
mode: skill
tags: [comfyui, explicador, object-info, gargalo, gate-de-ambiguidade, fail-closed, zero-llm, read-only, gbnf, R85, R91, R2, R28]
metadata:
  quarteto: R85 (SKILL.md + gabarito.json + mecanica.py + schema.gbnf)
  depends_on: [h3-cost-gate (compilador GBNF, importlib R2), comfy-truth (object_info vivo, importlib R2)]
  ui: N/A (sexteto dispensado — skill CLI sem interface; conceito.md N/A por nao haver superficie visual)
  canonizacao: 2026-10-09 (autorizacao EXPRESSA do dono; origem pending_review/hefesto-2026-10-02/ preservada como historico)
---

# comfy-explicador — o explicador de nodes/gargalos que o ComfyUI Cloud prometeu, local e sem LLM

## O GAP (medido na triagem JEV, não suposto)

O ComfyUI Agent oficial (beta, cloud-only — video RarmR8C9mr8) explica nodes, acha
gargalo e cria workflow, MAS: **(a)** executou na ambiguidade sem perguntar — escolheu
o node API do H3 em vez do open-source "como se eu tivesse aprovado", com o botão
"perguntar" configurado e ignorado (L99-102; delta D3); **(b)** demora 5-10 min por
workflow (L1044-1050; delta D5); **(c)** é cloud-only. A casa JÁ tem a fonte viva
(comfy-truth: object_info :8189 + log = única verdade) e as doutrinas de gargalo
(comfyui-jev/aprimoro-*). O gap era só a camada **explicadora determinística local** —
que este skill fecha SEM LLM: o diferencial defensável é o acesso ao grafo
(object_info), não o modelo (delta D5).

## O que É / o que NÃO é

- **É**: motor determinístico que lê o workflow API-format, consulta o object_info
  vivo (GET read-only com timeout) e emite envelope tipado: cada no com classe,
  papel, entradas ligadas (o que o no recebe — L35-36) e estado; gargalos por classe
  com alavanca citada; tudo `VERIFICADO`/`NAO_VERIFICADO` — nada inventado.
- **NÃO é**: recomendador de modelos (opinião do agente do vídeo = "Crea 2
  Turbo"/"Aimos de Turbo" = garble, não citável), medidor de runtime (isso é o
  comfyui-jev no render), gerador de workflow, nem submete render (zero POST).

## Uso

```bash
mecanica.py --workflow <arquivo.json> [--url http://127.0.0.1:8189] [--timeout 4]
mecanica.py --selftest        # TDD em fixture /tmp/opencode — ComfyUI real NUNCA tocado
```

| Exit | Significado |
|---|---|
| `0` | veredito `OK` (todos os nos VERIFICADO) |
| `1` | veredito `COM_NAO_VERIFICADOS` (ressalvas nomeadas) ou `REJEITADO` |
| `2` | erro de entrada (workflow ausente/ilegível pelo CLI, dependência R2 ausente) |
| `3` | saída violou o próprio `schema.gbnf` — bug na skill, nada de JSON solto |

## Saída (1 linha JSON, casa 100% com `schema.gbnf`)

```json
{"veredito":"OK|COM_NAO_VERIFICADOS|REJEITADO",
 "comfyui":{"url":"...","estado":"VIVA|UNREACHABLE","ms":12.3,"n_nodes_oi":123},
 "workflow":{"path":"...","formato":"api|ui|nao_reconhecido","n_nos":9},
 "nos":[{"id":"5","classe":"KSampler","papel":"amostragem",
         "entradas_ligadas":["model","positive","negative","latent_image"],
         "estado":"VERIFICADO|NAO_VERIFICADO","nota":""}],
 "gargalos":[{"classe":"sampling","alvo":"5","sinal":"steps_25_ou_mais","alavanca":"..."}],
 "nao_verificados":0,
 "motivo":"..."}
```

## Gate de ambiguidade (requisito não-negociável — DELTA 3 [S-ca])

> "ele só seguiu como se eu tivesse aprovado... aqui ele deveria perguntar para mim
> antes de executar" (L99-102) — com o botão "perguntar" ATIVO e ignorado.

Regra da casa: o ignorável não é confiável — a honestidade é **estrutural**. Item
`NAO_VERIFICADO` nomeia TODA razão na nota: valor não objeto; `class_type`
ausente/inválido; `inputs` ausente/inválido; link para id inexistente; classe fora do
object_info vivo; object_info UNREACHABLE. Envelope: `nodes: lista` (formato UI) ou
nenhum no com `class_type` => `REJEITADO` sem exceção; ComfyUI down => `REJEITADO`
fail-closed (canon comfy-truth).

## Gargalos por classe (inferência por limiares fixos, fonte por sinal)

| classe | sinal | limiar | alavanca (fonte) |
|---|---|---|---|
| sampling | steps_25_ou_mais | steps >= 25 | testar 15-18 — "o resultado não muda quase nada" (L883-888) |
| sampling | frames_60_ou_mais | length/frames > 60 | reduzir duração/frames antes de resolução (L900-908) |
| resolucao | geometria_meio_megapixel_ou_mais | w*h >= 500000 | reduzir resolução (L888-896; teto local H3 608x352-class, aprimoro-video) |
| vae | vae_decode_sem_tiled_em_video | VAEDecode não-Tiled + vídeo > 60 frames | VAEDecodeTiled 256/32/32/8 (canon aprimoro-video) |
| clip | prompt_maior_2000_chars | texto > 2000 chars | atenção do TE quadrática em tokens (comfyui-jev OOM 2) |
| atencao | backend_override_presente | classe ModelAttentionBackend | override materializa atenção dense (comfyui-jev OOM 3: 16,63 GiB); templates corrigidos vão SEM o nó (h3-clipproj-fita) |
| refinador | llm_de_refine_no_grafo | classe PromptExpander/refine | apagar o modelo carregado "agiliza bastante" (L862-866; aprimoro-imagem recusa PE 9471MB sem consumidor in-graph) |

## Limites declarados

- **[H-e]** (hipótese com evidência): gargalo é **inferência por classe/parâmetro**
  (alavancas confirmadas 1:1 pelo agente oficial + comfyui-jev), NÃO medição de
  runtime — a medição real é do comfyui-jev no render; sinal só aponta onde puxar
  a alavanca, não garante o ganho.
- **[H-e]**: papéis vêm de tabela regex própria (ordem fixa, classe fora da tabela =>
  `outro` sem invenção) + verificação de existência no object_info vivo.
- **[L-e]** (limite/claim não reproduzida): "25 passos/90 frames/768x1024 no cloud"
  = claim do vídeo; a casa roda H3 local em geometria ≤608x352-class (aprimoro-video)
  — QUALQUER comparação exige crivo. Recomendações de modelo do vídeo são opinião
  com nomes garbled, não medição da casa. O import de comfy-truth faz 2 GETs
  read-only (/object_info + /system_stats) — nenhum outro toque no servidor.

## Proveniência (S-ca por artefato)

| Artefato | Proveniência |
|---|---|
| SKILL.md | vídeo RarmR8C9mr8 (delta D1/D2/D3/D5) + triagem JEV candidato 2 |
| gabarito.json | casos f1-f8 com fonte por linha (video L-ref + canons comfy-truth/comfyui-jev) |
| mecanica.py | header com fontes por linha; imports R2 h3-cost-gate + comfy-truth |
| schema.gbnf | envelope travado; compilador R2 importado de h3-cost-gate |

**Status**: skill CANONIZADA em `skills/` — autorização EXPRESSA do dono
(2026-10-09; R91: quarteto completo, R8: catálogo primeiro). Origem FORJA
hefesto-mix 2026-10-02 preservada intacta em
`pending_review/hefesto-2026-10-02/comfy-explicador/` (histórico). NÃO muta
nenhuma skill existente.
