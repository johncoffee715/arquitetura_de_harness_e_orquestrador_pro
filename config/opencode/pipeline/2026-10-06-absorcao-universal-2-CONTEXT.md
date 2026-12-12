# Pipeline CONTEXT — 2026-10-06 Absorção Universal 2 (23 vídeos + Occamy-1.0) + fix infra

- criado: 2026-10-06T21:20:00-03:00 · modo COMPLEX+ / AUTÔNOMO (ordem vigente) · [Authorize] auto
- SHA base: HEAD ec1231f + commits subsequentes da sessão anterior (ver git log)
- [Phase] ts=2026-10-06T21:00:00-03:00 upgrade-opencode 2.0.22->2.0.24 | Status=done (md5 alvo==staging, bak-2.0.22; sobreviveu 2 restarts)
- [Phase] ts=2026-10-06T21:00:00-03:00 revive-stack | Status=done — 4/4 UP (9187 adapter, 9091 needle2 launcher historico, 9198/9099 por sessao gemea); GAPS ACHADOS => W-INFRA

## FRENTE INFRA (fix)
start-stack.sh: start_needle() indefinida (L131); skip :9091 com path errado (tools/ vs config/opencode/tools/); stack-guard L38 nao vigia :9091; ComfyUI = apenas sob demanda (garantir: nada auto-sobe :8189).

## FRENTE ABSORÇÃO (23 vídeos; dedupe R90 primeiro)
V_uUMfmXFEM OQZMU2jtg6A miPDLb_q1_4 T7FP0ETfVpI B77LasklmZU bNQp-Qf5neo(TeleOCR 1B) 61_q9ScUeyI _riFI81fJ0Q o3J-PlKfMEQ Xd0w-VrUhUs ROBVfuPFi9M K_x9wmnGrjc(FrogNano 4B) yB9SC4HbH5o j1QxJHC8oag J3eDeRyKAU8 iSCtEBIw_GM SfZyhxE8Nf8 aNOUkWk9piU JrsBuJmXMDw drQZAzMneyQ 8tN1XsoguD8 mVng3Ri4BYI
-> W1 transcricao (harness/tooling real) / W2 deltas / W3 JEV :9198 (VIVA) / W4 Hefesto MIX / W6 vault

## FRENTE MODELO — Occamy-1.0 (Accio-Lab; fonte: digest web colado pelo usuario 2026-10-06)
35.1B-A3B MoE sobre Qwen3.6-35B-A3B (== backbone do :8083!) Apache-2.0; Claw-Eval 82.20; BFCL v4 65.40; atomico: verificar GGUF no HF -> orcamento (spec conhecido: mesma casa do orquestrador) -> download quant piso p/ fitragem -> register; crivo A/B vs :8083 = GATE HUMANO (swap do substrato §3.4).

## FRENTE CONECTOMA-V2 (ordem usuario 2026-10-06 — Hefesto MIX, aprendiz+cientista+bibliotecario, 4 quartetos R85, sexteto)
Alvo: mente coletiva reativa super-I/O unica entre sessoes opencode; precisao medida crescente
Fato-base: conectoma v1 TESE REFUTADA 01/10 (recall@5 grafo 0.467-0.5 vs grep 0.483-0.5; falhas medidas: ruido de clusters, CONTRADIZ derruba alvo, pesos tipados custam 2 probes)
Design v2 (GM R43): dampening de clusters/hub-cap; inibicao atenuadora com piso (nao aniquiladora); rebuild INCREMENTAL lendo event-spine (orgao A) em vez de full; escrita multi-sessao via vault-io-lock (orgao B); reactor (C) roteia; precision-dial (D) ganha eixo recall@5 semanal; sono (E) consolida; JEV:9198 rotas, N3:9099 JSON estrito, N2:9091 acelerador, RWKV7:9084 classificacao 1M, Emb:9094 vetores
GATE DE PROMOCAO (crivo): v2 so canoniza se recall@5(20 probes) > grep E > v1; senao parqueia com evidencia (medir->mudar, honestidade 01/10)
Sequencia: recon orgaos AGORA -> Hefesto MIX quando W1-LOTE2 liberar CPU (evitar contencao Parakeet)

- [Phase] ts=2026-10-06T21:55:00-03:00 W-OCCAMY | Status=done — GGUF OFICIAL Accio-Lab (378K dl), IQ2_M 11.66GB sha256==LFS, registrado occamy-1.0-iq2-m; orcamento IQ2_M=cabe_margem_estreita throughput; crivo A/B vs :8083 => GATE HUMANO (gate-occamy-2026-10-06.md)
- mmproj (0.90GB) nao baixado por design; IQ2_XXS inexistente no oficial (piso=IQ2_M)

## ENFILEIRADO (verificado 21:58)
- W1c (apos W1-LOTE2): WUTpi2kHDl4, 01vzc8OwlbU (j1QxJHC8oag ja no lote — dedupe)
- politica :8083 SOB DEMANDA (ordem usuario 21:56, "devido aos testes e auditoria"): editar start-stack.sh ESSENTIAL_PORTS(8083...) + watchdog ESSENTIAL :8083 + stack-guard — APOS notificacao W-INFRA (evitar overlap git; ha 4 scripts modificados soltos no tree)
- crivo A/B Occamy vs :8083: sequencia = (a) BASELINE crivo-padrao contra :8083 vivo → (b) swap :8083 down + occamy em porta descartavel c/ thrash-guard → (c) crivo B → (d) restore incumbente → (e) publicar A/B; AGENDADO apos lote videos (contencao CPU Parakeet). Gate §3.4 SATISFEITO por ordem expressa; :8083 volta residente so p/ relatorio, politica sob-demanda governa proximos boots
- [Phase] ts=2026-10-06T22:05:00-03:00 W-INFRA | Status=done — 28/28 PASS, commit 25681148, 13 portas UP, ComfyUI sob-demanda garantido
- [Authorize] auto — politica :8083 sob-demanda (ordem usuario): editar start-stack/watchdog/stack-guard; NAO derrubar :8083 vivo (substrato da sessao)

- [Phase] ts=2026-10-08T22:30:00-03:00 W2 | Status=done — 29/29 notas delta (~123 deltas); races pós-restart resolvidos por equivalência (zero corrupção)
- [Phase] ts=2026-10-08T22:30:00-03:00 W3 | Status=done — matriz 46x8 (80/80 JEV, 92,5ms); destinos: 5 conectoma-v2, 6 fitragem, 21 proposal-queue, 8 backlog
- [Phase] ts=2026-10-08T22:30:00-03:00 W2.5-glossario | Status=done — 350 subst/29 raws; 47 regressoes estimadas + FPs ES (mismo->Mimo 23x) => corrigidos auditaveis, NAO promovidos a delta sem revisao; skill delisted de novo (tooling em disco usado sob ordem)
- EM VOO: crivo A/B Occamy + Hefesto conectoma-v2

- [Phase] ts=2026-10-08T23:00:00-03:00 HEFESTO-CONECTOMA-V2 | Status=done — GATE_NAO_SUPERADO (c==b 0.5000 empate; a=0.4667; d-hybrid=0.4000); falha (i) morreu na fonte (curadoria 2091->617 nos); contratos verdes (super-I/O 40/40, incremental byte-identico, GBNF compila); PARQUEADO c/ reteste 1-comando; pacote pending_review/conectoma-v2-2026-10-08/
- [Phase] ts=2026-10-08T23:00:00-03:00 CRIVO-AB-OCCAMY | Status=done — NAO_PROMOVIVEL (empate 4/7; T10 fabricacao eliminatorio p/ orquestrador; decode -17%; binario canonico carrega arch; :8083 restaurado); relatorio benchmarks/2026-10-08-crivo-AB-occamy-vs-qwen36.md
- [Authorize] auto — W6 final autorizado (catalogacao+backfill+gari)
- [Phase] ts=2026-10-08T23:30:00-03:00 W6 | Status=done — Qdrant 663->734 (+71), nota SESSAO c/ 7 gates, prova semantica ok
- [RunID] ts=2026-10-08T23:30:00-03:00 ciclo2 done — gari em execucao (W6 final)
