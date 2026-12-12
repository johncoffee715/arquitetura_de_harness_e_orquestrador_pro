---
name: h3-clipproj-fita
description: "FITA 1-shot MEDIR→MUDAR da rota H3 via ClipProj+TE 4B (FORJA #1, newsletter semanal 22-29/set."
origin: "FORJA #1 — newsletter semanal 22-29/set/2026, proposta 1 (decisoes/2026-09-29-newsletter-semanal-22-29set.md); rota: workflows/comfyui/05-h3-hybrid-clipproj-q2k.json + README ClipProj; beco n=3: aprendizados/2026-09-27-h3-video-beco-sem-saida-a-conta.md; validação 3rd-party NVIDIA 8GB: notas 25/09; porta medida: ss -ltnp 2026-09-29 (:8189 viva, :8188 morta)"
category: skill-tecnica
mode: skill
metadata:
  version: 1.0.0
  date: 2026-09-30
  quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
  depends_on: "skills/comfyui-jev (IMPORT do orçamento), skills/h3-cost-gate (IMPORT do compilador GBNF) — leitura, R2/R8, nunca duplicado"
---

> **PAUSADO PELO DONO (2026-10-21):** H3 local = OOM/swap-thrashing provado (aprendizados/2026-09-23-h3-local-nao-viavel-gaps-criticos.md — 3 tentativas, 0 outputs, ComfyUI trava 1h+). NÃO usar até o dono revogar. Alternativa provada: LTX 2.5 (preferência do dono).

# h3-clipproj-fita — a FITA da rota H3 ClipProj+TE 4B

Uma fita métrica: **1-shot MEDIR→MUDAR**. Existe porque a única rota H3
não-refutada do beco (ClipProj+TE 4B, nota 25/09) nunca correu nesta
máquina — e "beco sem saída" declarado sem medição é opinião, não veredito.

## O teste falsificável (newsletter 22-29/set, EXATO — sem parafrasear)

```
>=1 frame <=90min VRAM<16GiB  =>  BECO CAI
thrash 10min                  =>  BECO ESTENDE
```

Fail-closed: sem medição `--live` real ⇒ `nao_verificado`, SEM exceção.
Erro de execução que NÃO seja VRAM ⇒ a FITA quebrou (a rota segue
não-verificada — não é culpa da rota).

## Uso (stdlib pura; saída autogateada contra schema.gbnf — exit 3 se violar)

```bash
# DRY-RUN (não dispara nada): monta grafo, stat dos pesos, orçamento jev
python3 mecanica.py
# 1-SHOT --live: preflight (porta/boot 5 flags/fila/object_info) → dispara,
# mede pico VRAM + tempo + frames + thrash, corta no orçamento, veredita
python3 mecanica.py --live
# variantes do unet da escada (q2k já medida no beco; q3k = o meio NÃO-testado)
python3 mecanica.py --live --unet nvfp4 --steps 8
# envelope próprio (fail-closed: campo faltando => decisao negativa)
python3 mecanica.py --envelope meu-envelope.json
```

Exit codes: `0` rodavel · `1` abortar · `2` uso/IO · `3` saída violou o
schema (bug da fita — nada de JSON solto) · `4` nao_verificado.

## O que cada gate preflight aborta (--live)

| Gate | Motivo | Evidência |
|---|---|---|
| Porta morta | `server_offline` | :8188 MORTA, :8189 VIVA (ss -ltnp 2026-09-29, pid 14418) |
| Boot sem as 5 flags | `boot_sem_args_canonicos` (lista as faltas) | gate aprimoro-video 27/09; sem flags o lowvram/pinned/asyncoffload degeneram |
| Fila ocupada | `fila_ocupada` | ninguém mede pico VRAM com job alheio rodando |
| Peso fora do object_info | `peso_fora_do_object_info` | canon comfy-truth: object_info+log é a única verdade |

## A rota (default: q3k + VAE fp16 + TE 4B + ClipProj krea2, 672×384 3s@24fps, steps 8)

Grafo derivado do template `05-h3-hybrid-clipproj-q2k.json` (o que gerou
`h3-hybrid-teste_00001_.mp4` em 25/09) e corrigido contra o object_info
VIVO: `ClipProjLoader` pede `clip_name` (o widget "text_encoder" do UI
mente); `MiniMaxH3Easy` NÃO tem negative_prompt nem seed na API (CFG 1.0,
seed mora no RandomNoise); o nó órfão `MiniMaxH3EasyLoader` (carregaria o
TE 32B à toa) NÃO entra — em API-format todo nó presente EXECUTA; SEM
`ModelAttentionBackend` (OOM 3 medido: 16,6323 GiB — o nó vence o boot).

## Non-goals / recusas

- NÃO é gerador de vídeo H3 autônomo (isso é aprimoro-video); a fita é o
  INSTRUMENTO DE MEDIDA do teste falsificável.
- NÃO promete qualidade do Q3_K (âncora s/it 35,28 é do Q2_K 608×352,
  D5 27/09; Q3_K não tem âncora própria — estimativa é PISO rotulado).
- NÃO dispara `--live` sozinha; o disparo é decisão humana (custa até 90min
  de GPU).
- NÃO toca opencode.jsonc nem outras skills; orçamento é IMPORT de
  comfyui-jev, compilador GBNF é IMPORT de h3-cost-gate (R2/R8).

## Fontes

- Newsletter: `decisoes/2026-09-29-newsletter-semanal-22-29set.md` (proposta 1)
- Rota: `workflows/comfyui/05-h3-hybrid-clipproj-q2k.json` + `README.md` (ClipProj)
- Beco n=3: `aprendizados/2026-09-27-h3-video-beco-sem-saida-a-conta.md`
- Validação 3rd-party (NVIDIA 8GB/35min): notas `aprendizados/2026-09-25*`
- Porta/boot: `ss -ltnp` + `/system_stats` (2026-09-29) — canon comfy-truth
