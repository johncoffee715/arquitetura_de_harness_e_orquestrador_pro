---
name: colibri
description: >-
  Motor de inferência MoE puro C, zero deps: roda modelos frontier 744B-2.8T em hardware consumer tratando VRAM/RAM/storage como hierarquia única (multitiering). (absorvido de JustVugg/colibri)
category: "skill-tecnica"
model: "local-thalamus/ingestor"
version: "1.0.0"
origin: "https://github.com/JustVugg/colibri (multitiering: padrao de 3 tiers medido absorvido do Niko1221/Strata c499bd1, 2026-10-01, hefesto-mix-strata)"
helenized: "true"
r84: true
r77_triple: true
---
# colibri — colibri framework

Helenizado de [`https://github.com/JustVugg/colibri`](https://github.com/JustVugg/colibri) — essência destilada para harness nativo (R77 tríplice, R84 GBNF travado, R75 categoria).

## Propósito
Motor de inferência MoE puro C, zero deps: roda modelos frontier 744B-2.8T em hardware consumer tratando VRAM/RAM/storage como hierarquia única (multitiering). (absorvido de JustVugg/colibri)

## O que já medido no Strata
Fatos do repositório `Niko1221/Strata` (MIT, C++) no commit `c499bd102e7a4135c0de389dcfe38c399759ccc8`,
cada um referenciado pelo hash de achado `E-xxx` em
`/tmp/opencode/hefesto-mix-leva2/strata/out/achados.json` (sha256
`8c664f86dee83fe86ef7b62b68d13616412a1d20a650d5c4c6a16a8e722ac289`; 20 achados = 19 CONFIRMED +
1 UNKNOWN). **SOMENTE conceito** — nenhum código portado, nenhum binário, zero execução.

- **Escala (E-002)**: MoE **125B total / 6B ativos** por token — o multitiering existe porque só 6B são
  computados por passo; o resto é trânsito entre VRAM/RAM/disco.
- **Tier 1 — GPU, cache ADAPTATIVO (E-015 + E-012 Finding 4)**: um perfil gravado em outros prompts
  serve ~50% dos experts roteados de 4500 slots; trocar pelos hot da própria conversa sobe a **~72%**;
  o cache troca no máximo ~96 experts por rodada.
- **Tier 2 — RAM, arena PINNED (E-010 + E-004)**: os 24.576 experts moram numa arena page-locked
  (large pages de 2 MB, registro fatiado em slices, cap por GiB, fallback por working-set lock) — a CPU
  computa em lugar. Motivo medido: leitura sequencial de um pack de 42.9 GB = 1222 s / 0.03 GiB/s.
  A tabela n-gram (PLE) **não** é o gargalo: 1440 B/token contra 664 MB de experts do mesmo token (460×).
- **Tier 3 — disco, OS page cache (E-015 + E-009)**: experts fora da RAM saem do page cache, com três
  variantes (mmap · residente sem leitura de SSD em regime · leitura direta do GGUF: 3 leituras por
  expert em 8 threads com 1 pedido de página batchado) e headroom declarado de 4 GiB. O *router
  lookahead* aplica o router da camada seguinte à entrada atual e só aquece as **páginas** previstas
  (desligável, K default 10) — nunca os pesos.
- **Prefetch = 3 mecanismos distintos (E-007 + E-008 + E-009)**: (a) batch ÚNICO das 16 linhas — 16 page
  faults seriais custavam **2.10–2.61 ms/token** (~0.5 MB/s: latência, não banda); (b) split
  emitir/concluir da leitura da PLE para o SSD sobrepor-se ao trabalho host, deduplicando linhas
  repetidas; (c) lookahead do router. Todos com braço A/B declarado — a medição substitui a asserção.
- **Troca sem espera (E-012, Finding 10)**: evicta o expert antigo na hora e admite o novo só quando a
  cópia pousa ⇒ **91.7 → 94.4 tok/s @4K**. Nunca acople o refill ao round.
- **Medição publicada (E-013)**: **93 tok/s (Q2_0)** · **79 tok/s (IQ2_XS)** em chat curto, RTX 5070
  12 GB (`Strata/README.md` L22-33) — números do repo; as strings do vídeo não existem no repo
  (E-002/E-014, status UNKNOWN).
- **Observabilidade obrigatória por tier (E-015)**: contagem de experts por tier, "routing prefetch" e
  métricas por request (blobs residentes em RAM / blobs em arquivo / MB em arquivo) — sem isso o
  tiering é cego e vira achismo.

Não absorvido, declarado: **sem execução local** (gfx906 explicitamente fora da contribuição AMD/HIP
upstream, E-017), **sem tensor PLE** em nenhum GGUF local (E-019: 0 hits em 20 arquivos >100 MB) e o
maior GGUF de texto local (10.676.139.648 B) **já cabe** nos 16 GB de VRAM ⇒ tiering sem consumidor
hoje. Detalhe: `/tmp/opencode/hefesto-mix-leva2/strata/README-harness-o-que-fizemos.md`.

## Padrões absorvidos
- framework: colibri, deploy
- Origem: https://github.com/JustVugg/colibri
- Domínio: colibri framework
- Tiering medido (2026-10-01): Niko1221/Strata — ver seção "O que já medido no Strata" acima

## Como usar (Gran-Mestre)
1. Detectar necessidade que casa com `colibri` (tags: colibri, deploy).
2. `skill(name="colibri")` — carrega tríplice (conceito + gabarito + mecânica).
3. Aplicar padrão helenizado ao contexto atual com GBNF travado (`temp 0.3`, `max_retries=3`).

## Tríplice R77
- `conceito.md` — ontologia/persona imutável (50-100 linhas, R75 `local-thalamus/ingestor`)
- `gabarito.json` — firewall allow/deny + schema rígido + `stop_tokens` + `max_tokens`
- `mecanica.md` + `mecanica.py` + `schema.gbnf` — ignição determinística, validação Pydantic, anti-loop

## Fonte
https://github.com/JustVugg/colibri
