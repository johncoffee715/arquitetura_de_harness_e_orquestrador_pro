---
pipeline: planejador-f23
data: 2026-10-17
feature: F-A — vigia-gpu (hwmon-gpu-sensor) — completar a existente (abordagem A)
pedido_origem: "CONTEXT.md [ordem-5] REQ-5 + [ordem-6] 'e test' + [ordem-4] 'quem está inferindo'"
---

# spec.md — F-A: vigia-gpu (sensor GPU da casa)

Fonte do requisito: CONTEXT.md [ordem-4]/[ordem-5]/[ordem-6] (verbatim registrado lá).
Base existente auditada: `programas de apoio/opencode/config/opencode/skills/vigia-gpu/`.
Gaps fechados por este spec: donos, UMC/SMU+cap, envelope, quarteto, espinha, controle positivo.

## AC-1 — Leitura hwmon READ-ONLY completa e honesta
Lê `/sys/class/drm/card*/device/hwmon/hwmon*/` (amdgpu): temp1/2/3_input, freq1/2_input,
in0_input (vddgfx), in1_input SE existir, power1_input, power1_cap, fan1_input.
- Campo ausente/ilegível ⇒ **omitido do payload** (nunca 0 falso — resolve o `or 0`).
- Escrita: ZERO em qualquer path de sysfs (READ-ONLY total).
- **Verificação**: suite com fixture sintética cobre: campo presente ⇒ valor; ausente ⇒ omitido.

## AC-2 — Atribuição de DONO em toda leitura (delta A-m 8515d472d2)
Cada amostra carrega `donos[]` = fuser `/dev/dri/*` × mapa `slots` do gabarito.json
(porta→papel→placement) reconciliado com `/proc/<pid>/cmdline` vivo.
- `residente_gpu: true/false` por processo; `ollama serve` e Desktop/KWin aparecem como
  TERCEIROS com `dono: "sem declaracao"` até decisão do dono (pergunta HITL #1).
- Todo alerta nomeia QUEM (ex.: vram_saturation lista os donos residentes).
- **Verificação**: teste injeta pid fake + fixture cmdline ⇒ atribuição exata; pid sem mapa
  ⇒ `papel: "desconhecido"` (nunca inventado).

## AC-3 — Detector de eventos silenciosos (5 modos + journal secundário)
1. vcore_dip: sclk < 1000 MHz com PPT ≥ 50W (crítico) — já existe, mantido
2. thermal: junction ≥100 crítico / ≥90 aviso; edge ≥95; mem ≥90 — já existe, mantido
3. vram_saturation: VRAM > 80% com PPT < 50W (crítico) — já existe, agora nomeia o dono
4. power_vs_cap (NOVO): PPT ≥ 95% cap ⇒ aviso; PPT ≥ cap ⇒ crítico
5. umc_smu_journal (NOVO, FONTE SECUNDÁRIA): contagem journalctl -k (fallback dmesg) de
   "correctable"/"uncorrectable"/"UMC"/"SMU"/"Failed to send message"; flood ≥ limiar do
   gabarito ⇒ alerta; journal inacessível ⇒ `fonte_indisponivel: true` (nunca silêncio)
- **Verificação**: red/green por detector com valores injetados (fixture hwmon + journal-text fake).

## AC-4 — Alerta estilo thrash-guard: audit default, NUNCA mata
- Perfil `audit` (default): só reporta; zero mutação de processo em qualquer linha do código.
- Perfil `execute`: idem audit + exit 42 se crítico.
- Fail-closed por identidade: nenhuma chamada kill/SIGTERM no código (grep-verificável).
- **Verificação**: teste grep no código + execução audit/execute com fixture.

## AC-5 — Envelope canônico event-spine + auto-gate (violação ⇒ exit 3)
Saída = `{ts, origem:"vigia-gpu", tipo:"gpu_watchdog", payload:{...}, run_id?}` —
nada fora do envelope. schema.gbnf próprio (compilador IMPORTADO de h3-cost-gate, R2).
A SAÍDA se auto-valida antes de imprimir/escrever; violação ⇒ exit 3 sem escrever nada.
- **Verificação**: teste injeta registro malformado ⇒ exit 3 + nada escrito.

## AC-6 — CONTROLE POSITIVO OBRIGATÓRIO ([ordem-6])
1. Suite `tests/` com fixture hwmon sintética PROVA que o sensor enxerga (caminho inteiro:
   find_hwmon → leitura → classify → donos → envelope → schema → emitida).
2. Teste anti-falso-verde: hwmon vazio/ilegível ⇒ exit 2 e veredito NUNCA "OK".
3. `--selftest`: controle positivo EM PRODUÇÃO (leitura sintética no pipeline real).
4. Teste de regressão do precedente vram_guard: cada detector falha a suite se deixar de
   ver o evento injetado.
- **Verificação**: `python3 -m pytest tests/ -q` verde E suite prova detecção (não só parsing).

## AC-7 — Quarteto R85 completo (R91: ignição)
SKILL.md (✅ existe, atualizar com donos/selftest) + gabarito.json (NOVO: thresholds +
seção `slots` mapa porta→papel + limiar UMC) + mecanica.py (✅ saneado) + schema.gbnf (NOVO).
Sem cópia do compilador (import de h3-cost-gate, R2).
- **Verificação**: harness-doctor-style: quarteto presente, gabarito parseia, schema compila.

## AC-8 — Ingestão na espinha real com fallback declarado
Primária: emit via mecanica do event-spine IMPORTADA (R2) → `cerebro com IA/events/YYYY-MM-DD.jsonl`.
Fallback: `--jsonl <path>` local com `destino:"fallback_local"` no registro. Nunca bloqueia.
- **Verificação**: smoke real: 1 linha no events/<hoje>.jsonl com origem vigia-gpu (path na evidência).

## AC-9 (F-B) — Probe MTP em :9088 com decisão tipada
Bench A/B (--spec-type draft-mtp on/off) no slot GPU com o crivo da casa; resultado tipado
(ganho|neutro|regressao) com evidência por path; IMPORT de llama-mtp + orcamento-llamacpp.
- **Verificação**: artefato de bench com números + veredito categórico.

## AC-10 (F-B) — Promoção condicionada a ganho provado
start-stack.sh só é tocado SE AC-9 = ganho; caso neutro/regressão: registro "não promovido, motivo".
- **Verificação**: diff do start-stack existe ⟺ veredito ganho (senão log do motivo).

## AC-11 (F-C) — Guard :9085 no start-stack (red/green)
mecanica.py valida que :9085 não (re)entra no launch list do start-stack; teste injeta
:9085 num fixture do script ⇒ REJEICAO; script real passa limpo.
- **Verificação**: `python3 -m pytest -q -k guard9085` + grep :9085 ausente do launch list real.

## AC-12 (F-C) — Critério de rebirth :9085 documentado com orçamento
Critério: LLM barato cabível EM CPU, orçado pelo orcamento-llamacpp (importado) sobre
candidatos do disco (LFM2.5-230M-Q4_0.gguf, Qwen3.5-0.8B-Q4_K_M.gguf — inventário confirma paths).
- **Verificação**: nota em pending_review/ com os 2 orçamentos e veredito por candidato.

## AC-13 (F-D) — Patch da tabela kronjob pronto com /proc re-medido + HITL do dono
Re-medir /proc/<pid>/cmdline NA HORA (fonte viva vence disco); patch proposto para
L53-58 com coluna `fonte: /proc medido em <ts>`; aplicação = 1 toque do dono.
- **Verificação**: diff proposto com timestamp da medição + aprovação registrada pelo dono.
