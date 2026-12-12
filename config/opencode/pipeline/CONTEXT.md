# Pipeline CONTEXT.md — Hefesto MIX Universal (JEV + 4 Selfs)
# Criado: 2026-09-30T21:54Z | Modo: COMPLEX+ / N3 Human Loop (auto-gates)
# Diretriz usuário: "aplicação universal... JEV + Hefesto MIX + Dev Loop + arsenal do registro"
# Features visadas: hook · plugin · skill · subagent/agent · MCP · LSP · tool
# Apoio cognitivo: 4 selfs (R90) — [S-ca] scaffolding · [H-e] healing · [L-e] learning · [A-m] ameliorative
# Saída por feature: QUARTETO R85 (.md/.json/.py/.gbnf) + SEXTETO v9.3 (.mjs/.css quando há superfície de cliente)
# Precedente: cerebro com IA/pipeline/2026-09-11-hefesto-universal-CONTEXT.md (waves A–H por categoria R75)

[Harness] SHA opencode.jsonc: 9366f17f6e9f9b18df19d70493fc0661afd88bb54b4c2661f5280e2d8e599159
[Harness] SHA skills/gran-mestre/SKILL.md: 696b8b2c8ca8da7cb91aed50a00780a99ef7991a87ecae609e255595a6331e31
[Harness] registry.json ts=2026-09-25 — plugins=3 mcp=0 lsp=3 hooks=0 skills=140 subagents=0
[Safety] SHA: (a preencher no primeiro write de código — git rev-parse HEAD)

## BAGAGEM (20 URLs; a fonte traz 21 linhas, `-Sn-Q0RDpp0` duplicado ⇒ 1 ocorrência canônica)
Áudio total medido: **19131 s = 318,9 min = 5h19m**. Parakeet Redux ONNX CPU (14x tempo real medido)
⇒ ~23 min de ASR puro + download.

| # | id | dur | tema (título = HIPÓTESE até a leitura) |
|---|---|---|---|
| 1 | g_-lzsK02Ek | 6:10 | 180B @ 84.5 TPS em RTX 5070 12GB — one-click recipe |
| 2 | wCrJFltsIbg | 25:24 | JEV no Claude Code — parou de queimar tokens (3 recursos) |
| 3 | X5VzpDabwnk | 9:35 | NVIDIA 107MB — diarização de quem falou |
| 4 | -Sn-Q0RDpp0 | 16:21 | LTX 2.5 no RunPod em 5 minutos |
| 5 | alpdj8zvtnE | 10:02 | PRD que torna código de IA validável (PT) |
| 6 | ayZH40L9S3k | 19:43 | JEV → Hermes: 300 tasks por US$0,001 |
| 7 | dUQlzzBkG_o | 22:10 | Claude Code + JEV configuração surreal (PT) |
| 8 | M5KOgtk9VfI | 20:03 | GPT-6 Astra controla FreeCAD (projeta como engenheiro) |
| 9 | 6trAkQY5_kc | 20:19 | Claude AI → FreeCAD modela peças |
| 10 | u5Z19eo9gOQ | 39:43 | pump.fun / Solana — off-grid |
| 11 | eP5vWPrx1MM | 14:34 | Swift vs Unsloth — 28 quants Qwen3.8 27B |
| 12 | Caya_Qd4Q9Q | 7:16 | MiniMax H3 rosto distorcido — correção |
| 13 | qrcF7gOPmXo | 19:34 | Swift Qwen3.8 27B — setup local |
| 14 | u12Erz_5EXI | 11:55 | Photoshop alternativo grátis (ES) |
| 15 | hp6kG1bLMc4 | 14:47 | JEV melhora Claude Code 10x (PT) |
| 16 | D9UgsYO53ek | 11:34 | Corel/Docker — corte de vídeo (ES) |
| 17 | CWaBCAoEq7I | 9:10 | Singularity vs Sparse — qual MiniMax H3 vence |
| 18 | acPS3TGflXU | 15:46 | MiniMax M3.1 Flash testado |
| 19 | tq8jHXC8Ujc | 7:34 | AI 4GB grátis substitui coder em nuvem? |
| 20 | EOoU2clKIbc | 17:11 | Claude constróindo o GTA 6 por 7 dias |

## CLUSTERS (categoria R75 — driver da forja; categoria > nome)
- **C-JEV (4/20 = 20%)**: wCrJFltsIbg · ayZH40L9S3k · dUQlzzBkG_o · hp6kG1bLMc4
  → integração JEV↔Claude Code, "Hermes", hooks de roteamento, custo→US$0,001
- **C-SERVING (4/20)**: eP5vWPrx1MM · qrcF7gOPmXo · g_-lzsK02Ek · tq8jHXC8Ujc
  → GGUF/quants/VPS/local-vs-cloud
- **C-CAD (2/20)**: M5KOgtk9VfI · 6trAkQY5_kc → LLM dirigindo CAD paramétrico ⇒ candidato MCP (#1)
- **C-H3 (4/20)**: Caya_Qd4Q9Q · CWaBCAoEq7I · acPS3TGflXU · -Sn-Q0RDpp0 → vídeo/imagem + quants
- **C-METH (1/20)**: alpdj8zvtnE → PRD validável (liga direto ao planejador-f23 / F2-F3)
- **C-INFRA (2/20)**: X5VzpDabwnk (diarização 107MB) · EOoU2clKIbc (long-horizon 7 dias)
- **C-NICHE (3/20)**: u5Z19eo9gOQ · u12Erz_5EXI · D9UgsYO53ek

## FASE 0 — RECON (DONE 21:54Z)
Rotas vivas: 8083 · 8189 · 9084 · 9094 · 9188 · 9198 | **MORTAS: 9086 · 9088 · 9090 · 9092 · 9187**
⇒ slots de refutação/propositor offline: waves de leitura EXIGEM rota cloud ou slot ON.
ASR: parakeet-redux ONNX 5/5 (434 MB) · ffmpeg + yt-dlp OK · `transcrever.py --glossario` (R106.60, aplicado 30/09)
Doutrina ASR: Whisper = canônico p/ **terminologia técnica** (medido 11/12 vs 0/12 do Parakeet) ⇒
  pipeline A = Parakeet (20 vids, ~23 min) · pipeline B = Whisper nos vídeos de DECISÃO (cluster JEV).
Precedente tooling: harness/tooling/transcrever-lote.py (prova de que a esteira existe e roda).

## GAPS DO REGISTRO — ESTADO REAL (o registry.json de 25/09 está STALE — corrigido por leitura direta)
| Categoria | registry.json (STALE) | REAL (opencode.jsonc + disco) | Alvo |
|---|---|---|---|
| skills | 140 | **161** diretórios | +N condicionado a GAP real (R8 — sem duplicata) |
| **MCP** | **0** | **4** — comfyui-local, comfy-cloud, civitai-site, civitai-orchestration | **zero CAD/parametric** ⇒ GAP real |
| LSP | 3 | 3 (rust-analyzer, clangd, basedpyright) — **fora do opencode.jsonc** | avaliar Python/CAD |
| plugins | 3 | **5** — `plugin/`: talamus-preflight.ts, tracer.js · `plugins/`: context-bm25.ts, guard-gap-p5.ts, trajectory-export.ts | +1 se GAP medido |
| hooks | 0 | **7** — `session.start`×6 (kronjob-talamus-filter, sdd-talamus-filter, sync-llm-stack, stack-health-check, inject-regras, thrash-guard) + `task.finish`×1 (**nu-prefilter**) | **nenhum `tool.execute`/pre-tool** ⇒ GAP real |
| agents | 0 | **15** | — |
| commands | 0 | 2 (attach, stack-toggle) | — |

**Achado [H-e] #1 — registry.json stale (25/09)**: declarava mcp=0, hooks=0, subagents=0.
A verdade no disco: 4 MCP, 7 hooks, 15 agents. Qualquer decisão de forja tomada pelo registry
estaria errada. Corrigir o registry é item de healing do pipeline (não bloqueia a forja).

**Achado [H-e] #2 — MALHA 50% CEGA**: 9086, 9088, 9090, 9092, 9187 **MORTAS**; vivas = 8083, 8189,
9084, 9094, 9188, 9198. Os slots de **refutação (9090/9092) e propositor (9088) estão offline**
⇒ R40/R41/R53 (impressão real, judge categórico) **sem árbitro local**. Workaround: rota cloud
(session-cloud-route: build→mimo-v2.6-flash-free, custo 0) ou JEV :9198 como sinal.

**Achado [H-e] #3 — JEV VIVO MAS ABSTÉM**: `POST :9198/v1/decisions` responde, backend
`edgejev-neural`, latência 230–273 ms. MAS todos os templates de `jev-mesh/tooling/templates.json`
(32) estão `status: sombra` (R103 — observam, não decidem) e a confiança medida é
**0.0696 (gm.route) / 0.0362 (custo.rota)** — distribuição quase uniforme. Pelos critérios da
`calibra-quarentena` (<0.5 ⇒ ABSTENÇÃO), o JEV **não pode dirigir decisão** neste pipeline.
Uso registrado: sinal de corroboração + telemetria, jamais gate.

## 4 SELFs — MAPA DE APOIO COGNITIVO (R90)
| Self | Natureza | Onde entra neste pipeline |
|---|---|---|
| [S-ca] scaffolding | cria estrutura nova | forja de skills/hooks/MCP/LSP (quarteto+sexteto) |
| [H-e] healing | conserta o que está doente | FASE H: gaps do registro (MCP/hooks), ASR degradado, drift |
| [L-e] learning | consolidate o que ficou claro | R108 deltas do aprendiz ANTES de catalogar no bibliotecário |
| [A-m] ameliorative | melhora o próprio meio | medição RTF/hooks, patches de tooling, novos 4selfs |

## [Authorize] auto — modo autônomo (ATIVO por ordem user 22:20Z — arquivo state já ON desde 10/09, reiterado agora)
## F2 — WAVES DE LEITURA (R108, desenho lockado 22:35Z; ASR em voo)

**Rota**: subagente cloud `opencode/muse-spark-1.3-contributor-free` (session-cloud-route.json; custo 0
provado E-002). Slots locais de refutação/proposição (9088/9090/9092/9086) MORTOS — modo-autonomo §9 =
cloud-direct, sem retry cego. R93: :8083 nunca feature.
**Leitor por CLUSTER** (paralelo, nunca por vídeo — 2-4 vids/wave, ~12-20k tok cada):

| Wave | Cluster | Vídeos | Agente-alvo de saída |
|---|---|---|---|
| R1 | C-JEV | wCrJFltsIbg, dUQlzzBkG_o, ayZH40L9S3k, hp6kG1bLMc4 | hook/jev/cloud-route |
| R2 | C-CAD | M5KOgtk9VfI, 6trAkQY5_kc | **MCP cad** (gap duro) |
| R3 | C-SERVING | eP5vWPrx1MM, qrcF7gOPmXo, g_-lzsK02Ek, tq8jHXC8Ujc | skill/benchmark/quants |
| R4 | C-H3 | Caya_Qd4Q9Q, CWaBCAoEq7I, acPS3TGflXU, -Sn-Q0RDpp0 | skill/video-local dupe-check |
| R5 | C-METH | alpdj8zvtnE (PRD) | skill/spec — planejador-f23 R2/F3 |
| R6 | C-INFRA | X5VzpDabwnk (diarização 107MB), EOoU2clKIbc (7 dias) | tool/hook watcher |
| R7 | C-NICHE | u5Z19eo9gOQ, u12Erz_5EXI, D9UgsYO53ek | só se GAP nítido; senão `arquivar` |

**Saída obrigatória** = aprendiz schema exato (skills/aprendiz/SKILL.md):
deltas[] {id, fonte, self, principio, contraexemplo, evidencia{path,trecho}, afeta[], proposta,
confianca, claim_sem_evidencia} + gap_proposals[] {categoria: skill|hook|plugin|mcp|lsp|tool|agent,
delta_no_catalogo, proposta_forja_delta}. Escrita SÓ em
`/tmp/opencode/hefesto-mix-2026-09-30/deltas/<cluster>.json`. GM NUNCA copia corpo — só refs (R70).
**Lock**: afeta[] e gap_proposals devolvem RAW strings; umavrogada_forja não edita acceptance.

**Anti-lixo sincronia**: o output de cada reader é submetido ao nu-prefilter JSONL via
`prefilter.py` (task.finish hook já ativo — o mesmo motor tria aqui, sem novo código, R2).

**[A-m] pendente pós-pipeline**: regenerar registry.json do disco real (achado #1).

## RunIDs (reservas two-phase)
- [RunID] ts=2026-09-30T22:24Z 3f9c1a72-0b4e-4d18-9a6c-71e2d5b83c40 hefesto-mix-asr-lote-20 **failed-transporte** (:9088 morta, 40min, zero artefato) ⇒ CB task-level ⇒ fallback autorizado §9.2/R6: execução direta GM via script determinístico standalone
- [RunID] ts=2026-09-30T22:26Z run-asr-direto-gm hefesto-mix-asr-lote-20 pending (script /tmp/opencode/hefesto-mix-2026-09-30/run.sh, log slot-hefesto-asr.log)
- [Heartbeat] 22:44Z: 3/20 ok (g_-lzsK02Ek✓·wCrJFltsIbg✓5806w/119s≈12.8xRT·X5VzpDabwnk✓2139w); -Sn-Q0RDpp0 transcrevendo; tick ~1.5-2min/vídeo ⇒ ETA 19:50Z (=22:50Z)
- [RunID] ts=2026-09-30T19:51Z 8a1f2c40-3d5e-4b6a-9c8d-2f7e1a904b31 wave-R1-cjev done dur_ms=~840k (cloud muse-spark) — 6 deltas · 3 gap_proposals · conf 0.88-0.98 · c-jev.json
- [RunID] ts=2026-09-30T19:55Z c47bd1e9-8f2a-4b3c-a1d5-6e0f92c87b04 wave-R2-ccad done dur_ms=~900k — 6 deltas · 3 gaps: mcp freecad-mcp-local (REJEITA: servidor externo=R2), hook cad-viewport-loop (casa c/ visao-guardrail), skill cad-parametrico-freecad (prova github.com/Neca-Nat/FreeCAD-mcp + RPC FreeCAD Python API + screenshot loop)
- [Nota-hefesto-autofagia] GAPS identificados no R2 mapeam para NOSSA arquitetura nativa: **NÃO importar FreeCAD-mcp como dependência** (servidor externo); padrão absorvido = "LLM escreve Python API→RPC interno→validação por screenshot" ⇒ isso vira hook+skill nativos, não MCP
- [Phase] ts=2026-09-30T19:50:51Z **F1 ASR DONE** | Route: fallback-direto-GM | Status: **17/20 ok** (falhas download: alpdj8zvtnE·ayZH40L9S3k·qrcF7gOPmXo; retry 804249 em voo c/ sleep 600+UA chrome) | Budget: ~38% | Trajectory pass
- [RunID] ts=2026-09-30T19:50Z run-asr-direto-gm hefesto-mix-asr-lote-20 done dur_ms=~2.2e6 (19:14→19:50) — RTF medido ≈12.5x tempo real (consistente c/ doutrina); palavras 52.1k
- [Phase] ts=2026-09-30T19:52Z F2 ONDAS | Route: cloud muse-spark ×4 | Status: R3·R4·R6·R7 despachadas (R1·R2 DONE) | Budget: ~42%
- [Budget] 19:52Z waves R1-R7 ~ 80000-120000 tok/wave (teto) — atual ≈55% consumo estimado
- [Phase] ts=2026-09-30T20:0xZ **F2 ONDAS DONE** | 47 deltas · 12 gap_proposals únicos · c-niche=0(arquivado, briefing enganoso) | Trajectory pass | Budget ~58%
- [Achado-corrigido] "Hermes" NAO era clickbait: wave R8 provou grep=13 em ayZH40L9S3k; a wave R1 (que disse grep=0) errava — gap de dedup cross-wave anotado como lição
- [RunID] folds→pending_view (R90/R94 queue): 6 propostas registradas (thinking-compression, strata, quant-agentic-gate, jev-skill-library-gate, loop-selfcheck, crivo-painel-duplo)
- [Phase] ts=2026-09-30T20:1xZ **F4 FORJA inicia** | Wave 4 hefesto paralelos: cad-parametrico-freecad · ltx-25-local-runpod · pre-compact-gate · prd-ticket-acceptance-mapper | Transporte=muse-spark (cloud) | Budget ~62%
- [RunID] ts=2026-09-30T20:1xZ hefesto-pre-compact-gate **done** (sinal: skill `pre-compact-gate` disponivel no catalogo vivo) — verificar anti-lixo no fechamento
- [RunID] F4 done ×4: cad-parametrico-freecad · ltx-25-local-runpod · pre-compact-gate(plugin) · prd-ticket-acceptance-mapper — sha256 evidenciados, smokes exit0, fail-closed provado (pesos LTX ausentes ⇒ recusa, PRD sem marcador ⇒ exit2, deny-shapes ⇒ exit2)
- [Verificacao-GM independente] smokes rodados por mim (nao so pelo subagente): cad exit0 completo freecad=/usr/bin/freecadcmd · ltx selfcheck OK · prd --smoke matriz 3×3 OK + fixture-gap exit2 honesto
- [Harness] drift-check 20:20Z: SHA gran-mestre/SKILL.md 696b8b2c ✓ identico baseline 21:54Z · opencode.jsonc 9366f17f ✓ identico (zero drift nas ancora; o 'M' que o subagente viu e SUJEIRA PRE-EXISTENTE de outra sessao no worktree — **nao e meu, nao toquei**)
- [Phase] ts=2026-09-30T20:20Z **F5 VALIDACAO done** anti-lixo: 4/4 skills tem quarteto considerando build-typescript (pre-compact e plugin TS por decisao documentada — opencode so expoe hooks session.start/task.finish) | R88 sustentou
- [Phase] ts=2026-09-30T20:21Z **F6 ENTREGA** | Route: report+vault R26 | Budget ~68% | Pipeline COMPLETE: 20/20 ASR → 47 deltas · 12 gaps → 4 forjas + 6 folds + 12 registrados

## VARREDURA 2026-10-01 (ordem user: "concluir pendencias" ×4 — modo autonomo)
- DONE P1 pre-compact-gate prova viva (Deno, 45→39, JSONL 37 linhas) · P2 registry curado (9/9, verificação GM) · P3 llms-bridge BM25 (24/24)
- [Authorize] auto — folds queue R90/R94 aceitos em modo autonomo; healing frontmatter×3 + arsenal LSP
- [Decisão GM] _template-feature fica SEM SKILL.md (template, invisibilidade R91 correta — alerta é telemetria desejada); PRE_COMPACT_GATE global NÃO injetado no .bashrc (muda comportamento de TODAS as sessões — escolha do dono; default inerte = desenho)
- [In-flight] wave H1: gauntlet-loop/hallmark/llm-benchmark + arsenal LSP (ses_f06cfaafd…) · wave H2: 6 folds (ses_f06cfaaf5…)
- [Nota] opencode.jsonc dirty pré-existente provado: sha256 9366f17f idêntico ao baseline 21:54Z de ontem ⇒ sujeira anterior a mim, não comito o alheio

## LEVA 2 (2026-10-01 ~19:30Z) — 3 vídeos + repo + Hermes
- x0q6fgG24bU "Laya é o fim do JEV?" (Attekita, 22min) + eEPFVM1dRS4 "Qwen3.8 Flash Next" + xG-xACzIJQU "Jev hype" (CFTV) — walker 3/3 ASR
- Strata (github Niko1221/Strata, MIT, C++, 4542★, pushed HOJE) — hefesto 4-fase despachado
- Hermes Agent docs profundos (6 payloads: micro-compaction · curator · skills · context-compression · observer-hooks · cron-internals) — wave hermes-deep despachada
- Pendente: estrutura de resposta = delta batches → folds/forjas + relatório extraído
- [Phase] ts=2026-10-01T19:4xZ leva2 reading DONE (4 waves: main·sup·strata-repo·hermes-deep = 20 deltas · 9 gaps novos) | Strata-veredito absorve-pattern COM CORREÇÃO factual dos números do vídeo (125B/6B 93TPS real vs 180B/84.5 clickbait — erros de fold corrigidos)
- [Authorize] auto — forjas leva2 (4): segredo-runtime-guard · pre-compact-gate v2 (upgrade com deltas Hermes micro-compaction+cooldown) · ponte-delta-skill (fecha delta 3 self-improvement) · skill-curadoria
- [Nota-catálogo] colibri DESREGISTRADO durante o pipeline por decisão preexistente (não minha); a seção factual Strata ficou no arquivo (nada perdido)
- [pending_review] +3 folds leva2 (observer-hooks→trajectory-export · cron-bridge→event-spine · jev-client-modo-lote→jev-mesh tooling) = fila canônica R90 atualizada
- [Phase] ts=2026-10-01T22:1xZ **LEVA2 COMPLETE** | 4/4 forjas (ponte-delta-skill · skill-curadoria · pre-compact-gate v2 · segredo-runtime-guard) + 3 folds + Strata corrigido + Hermes 8 deltas | **achado-sistemico plugins-pos-start nao carregam sem restart** (pendente acao do usuario) | Budget ~88%
