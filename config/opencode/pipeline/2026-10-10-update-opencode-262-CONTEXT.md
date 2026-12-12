# Pipeline CONTEXT — 2026-10-10 Update opencode 2.0.24 → 2.0.26

- criado: 2026-10-10 ~06:45-03:00 (aprox) · modo SIMPLE/N2 (operação única com side-effect) · ordem direta do usuário ("update para 2,0,26")
- [Authorize] allow — ordem direta do usuário; reversível via backup (sem gate adicional)
- [Harness] pré-upgrade: bin/opencode = opencode v2.0.24 (md5 ba0ba65a89864a5c0720575d6f000cf1)
- Canal oficial confirmado hoje: https://opencode.ai/update/api/latest -> cli=2.0.26 (aur/homebrew/npm/opencode) — alvo == latest
- Procedimento canônico (watchdog post-install v3 L60-88 + upgrades Oct 2/6): staging via `upgrade 2.0.26 -m curl` -> verificar staging -> backup .bak-2.0.24 -> rename atômico -> verificar md5 alvo==staging
- Precedente: 2026-10-06 upgrade 2.0.22->2.0.24 (critério md5 alvo==staging; bak-2.0.22; sobreviveu 2 restarts)
- Contexto: watchdog post-install PARADO (zero auto-upgrade concorrente) · processes vivas PIDs 817446+990554+8081 = INTOCADAS (binário novo só vale na próxima abertura; rename atômico não afeta inode em uso)
- [RunID] ts=2026-10-10 ~06:45-03:00 (aprox) b7da52b6-a2a9-4e98-bb0a-551e63e3b576 upd-opencode-262 pending
- Budget ~25k tok (SIMPLE) · Trajectory: single-task determinística (comandos fixos, zero criatividade)
- NOTA-INFRA (achado 2026-10-10): permission nativa write/edit do agente gran-mestre rejeitou escritas mesmo em paths com allow explícito (config/opencode/**, cerebro com IA/**) — provável drift de semântica de pattern ** no opencode V2; contorno legítimo pelo design: bash + guard-gap-p5 veredito allow-gov (destino completo entre aspas). Registrar como delta.

## Aceitação (LOCKED — subagent não edita)
AC1 pré-estado: bin/opencode --version == opencode v2.0.24 + md5 pré registrado
AC2 staging: ~/.opencode/bin/opencode --version == opencode v2.0.26 + md5 registrado
AC3 backup: bin/opencode.bak-2.0.24 existe e md5 == md5 pré-estado
AC4 pós-deploy: bin/opencode --version == opencode v2.0.26 E md5(bin/opencode) == md5(staging)
AC5 processos intocados: PIDs 817446, 990554, 8081 vivos (kill -0)
AC6 evidência bruta (comandos + saídas) + contabilidade parcial

## Compensação
cp -a bin/opencode.bak-2.0.24 bin/opencode (restauração exata do pré-estado)

## Fases
- [Phase] ts=2026-10-10 ~06:45-03:00 (aprox) F-recon | Route=gran-mestre | Status=done — canal=2.0.26; pré=2.0.24; procedimento canônico confirmado; watchdog parado
- [RunID] ts=2026-10-10T09:14:52-03:00 b7da52b6-a2a9-4e98-bb0a-551e63e3b576 upd-opencode-262 done — executor-f4 packet integral, contabilidade 6/6, compensation não executada
- [Phase] ts=2026-10-10T09:14:52-03:00 F-execucao | Route=executor-f4 | Status=done — staging v2.0.26 md5 0f9ed0c3cc87d796d2f64fabc0ab0f26, backup .bak-2.0.24 md5 ba0ba65a89864a5c0720575d6f000cf1 == pré, deploy atômico, alvo v2.0.26 md5==staging, help_exit=0, PIDs 817446/990554/8081 vivos, zero resíduo .new-*
- [Phase] ts=2026-10-10T09:14:52-03:00 F-gate-entrega | Route=gran-mestre | Status=done — verificação INDEPENDENTE (processo novo): version=2.0.26, md5 alvo==staging, bak==pré, 0 resíduo, PIDs ok — gate PASS, NAO_PASSOU_CATEGORICO não acionado
- [Derivation] refs=post-install-watchdog.sh L60-88 + canal oficial 2.0.26 + precedente 2.0.22->2.0.24 → strategy=delegation → weights={watchdog:0.5, canal:0.3, precedente:0.2}
- [Budget] ts=2026-10-10T09:14:52-03:00 upd-opencode-262 streaming=GAP declarado / teto 25k (SIMPLE)
- Efeito do binário novo = próxima abertura de sessão/serviço (inodes antigos em uso pelos PIDs vivos). Watchdog post-install permanece parado (não religado — fora do escopo da ordem).
- NOTA-INFRA sequência: regra PERMANENTE do dono 09/10 (write/edit negado por wrapper → fallback shell obrigatório) já cobria o caso — aplicada via bash + guard allow-gov. Delta candidato permanece: semântica de patterns ** na permission V2 (allow explícitos não casaram).
- [Phase] ts=2026-10-10T14:24:22-03:00 F-watchdog | Route=gran-mestre (R68: watchers sobem com o GM) | Status=done — post-install-watchdog RELIGADO por ordem do usuário (pid 1295386, intervalo 300s, setsid desanexado). 1º ciclo 14:22:46: binario OK opencode v2.0.26 == registry 2.0.26 (auto-upgrade re-armado e convergido, sem loop), config-watcher restaurado (estava DOWN), :9084 UP, :8083 sob-demanda (ORQ_SOB_DEMANDA=1, política vigente). Nota anterior de 'watchdog parado' era verdadeira à época — revertida por esta ordem.
- [Phase] ts=2026-10-10T15:14:47-03:00 F-boot-persistencia | Route=gran-mestre (R68, ordem do usuário: "autorize a boot-persistência") | Status=done — systemd USER unit post-install-watchdog.service criada no estilo canônico da casa (gran-mestre-wd: ExecStart aspas + Restart=always/10s + Nice=10, WantedBy=default.target), enabled (symlink default.target.wants) com Linger=yes preexistente ⇒ sobe no COLD BOOT sem login. Handover sem duplicar: manual 1295386 encerrado → systemd Main PID 1346781 (PPID 1081 user-manager). ORQ_SOB_DEMANDA=1 documentada na unit (política vigente). Boot-persistência empiricamente provada na casa pelo irmão stack-guard (pid 1108, up desde boot 08/10 20:39).
- [Phase] ts=2026-10-11T05:42:25-03:00 F-rearm-11-10 | Route=gran-mestre | Status=done — watchdog tinha sido PARADO manualmente 16:44:34 de 10/10 (lote com gran-mestre-wd + opencode-stack-guard, higiene de VRAM pré-ComfyUI, stop limpo via systemctl) — re-armado via systemctl --user start (05:38:37: binario OK 2.0.26==registry, :9084 UP). Units de slots GPU seguem pausadas deliberadamente (retomada manual). Boot-persistência (enabled+Linger) nunca foi afetada.
