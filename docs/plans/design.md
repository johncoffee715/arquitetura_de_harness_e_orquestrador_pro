---
pipeline: planejador-f23
data: 2026-10-17
escopo: F-A (núcleo) · F-B · F-C · F-D — pacote REQ-1..REQ-5 [ordem-5] + emenda [ordem-6] "e test"
roteador_default: executor-f4
fontes_primarias:
  - "{{WORKSPACE}}/CONTEXT.md (ordem-5, ordem-6, fatos medidos)"
  - "{{WORKSPACE}}/cerebro com IA/pending_review/cientista-gpu-2026-10-17.md"
  - "skills vigia-gpu/thrash-guard/event-spine/orcamento-llamacpp/llama-mtp (disco, 17/10)"
---

# design.md — Pacote GPU-sensor + probes + política :9085 + catálogo kronjob

## 0. Fato que redesenha F-A (achado desta planejagem, evidência por path)

**A feature F-A já existe parcialmente forjada**: `programas de apoio/opencode/config/opencode/skills/vigia-gpu/`
(vigia_gpu.py 288 linhas + mecanica.py 185 linhas + SKILL.md). Auditoria contra o contrato:

| Requisito F-A (contrato do dono) | Estado na vigia-gpu | Evidência |
|---|---|---|
| leitura hwmon READ-ONLY (temp/freq/in0/power/cap/fan) | ✅ COBERTO | vigia_gpu.py `read_hwmon_sysfs` L89-109 |
| detector vcore dip | ✅ COBERTO | mecanica.py L41-48 (sclk<1000 sob PPT≥50W — proxy de carga melhor que rocm-smi suspeito) |
| detector power cap | ⚠️ PARCIAL — `power1_cap` lido mas NUNCA comparado | vigia_gpu.py L107 vs mecanica.py `classify` (sem alerta power_vs_cap) |
| UMC/SMU via journal (SECUNDÁRIA) | ⚠️ PARCIAL — patterns genéricos, sem contagem UMC (incidente real: flood 8.388.480/64) e sem "SMU" explícito | vigia_gpu.py `read_pci_errors` L159-201 |
| atribuição de DONO (fuser /dev/dri × mapa slots) | ❌ AUSENTE — alerta apenas sugere "identificar processo com fd" | mecanica.py L92 |
| envelope canônico event-spine | ❌ ERRADO — emite {perfil, alertas, evidence, veredito} solto, fora do envelope {ts, origem, tipo, payload, run_id?} | vigia_gpu.py L254-264 vs event-spine/SKILL.md |
| auto-gate schema.gbnf (violação ⇒ exit 3) | ❌ AUSENTE — sem schema.gbnf no dir | `ls vigia-gpu/` = 2 .py + 1 .md |
| quarteto R85 (md/json/py/gbnf, R91) | ❌ INCOMPLETO — sem gabarito.json e schema.gbnf | idem (thrash-guard e event-spine têm os 4+tests) |
| CONTROLE POSITIVO ([ordem-6]) | ❌ AUSENTE — zero tests/ no dir | `find vigia-gpu -name "*test*"` vazio; thrash-guard tem tests/{test_thrash_guard.py,fixture_replay.py} |
| alerta estilo thrash-guard (audit, NUNCA mata) | ✅ COBERTO | perfil audit default; execute só exit 42 |
| ingestão na espinha real | ❌ AUSENTE — só --jsonl para path arbitrário | vigia_gpu.py `emit_alert` L204-212 |

**Conclusão**: F-A = COMPLETAR a vigia-gpu (diferença aditiva), nunca construir paralelo (R8).

## 1. Menu de abordagens F-A (F2.1)

### Abordagem A — Completar a vigia-gpu existente ✅ RECOMENDADA
Manter vigia_gpu.py/mecanica.py como base; adicionar **apenas os 6 gaps**: módulo de
atribuição de donos, UMC/SMU + power_vs_cap no detector, envelope canônico + auto-gate
(quarteto completo), ingestão event-spine, suite com controle positivo, saneamentos.
- **Prós**: respeita R8 (catálogo primeiro, constrói só o GAP); ~60% do código já auditado;
  homogênea com a casa (padrão thrash-guard); custo menor; único caminho sem violação.
- **Contras**: herda 2 dívidas menores — `read_hwmon` duplicado mecanica.py L126-150
  (drift em potencial) e `gpu_use_pct` coletado sem consumidor (rocm-smi suspeito) — saneadas na T1.

### Abordagem B — Feature nova "hwmon-gpu-sensor" do zero ❌
- **Prós**: nome aderente ao verbatim do dono; liberdade de design.
- **Contras**: duplica 288 linhas vivas (violação R8); dois watchdogs de GPU = alertas gêmeos
  (o mesmo incidente alertaria 2×); custo ~3×; abandono do código existente.

### Abordagem C — Fundir no thrash-guard (perna GPU do vigia de RAM) ❌
- **Prós**: um único vigia de recursos; alerta consolidado.
- **Contras**: acoplamento de domínios distintos (kernel swap/meminfo vs DRM/hwmon sysfs);
  thrash-guard tem contrato próprio maduro (THRASH_GUARD_TAG, kill por identidade) que a perna
  GPU NÃO compartilha (GPU é audit-only puro); retrabalho do watchdog maduro; citação errada
  do precedente vram_guard (que morre como orphan) — delta 462fb02d pedia sensor FORMATO
  thrash-guard, não fundido nele.

**Recomendação: A** — R8 é regra da casa, o código vivo já cobre 5 de 9 requisitos,
e os gaps são estritamente aditivos. B e C gastam custo para destruir valor vivo.

## 2. Arquitetura F-A (sobre a abordagem A)

```
hwmon sysfs ─┐                                        ┌─ alerta audit (NUNCA mata)
rocm-smi VRAM ─┤→ coleta (vigia_gpu.py) ─→ mecanica   │─ espinha (event-spine envelope
journal (secund.)┤      │                 classify()  │   canônico, auto-gate exit 3)
fuser /dev/dri ─┘      │                        ↓    │─ fallback --jsonl local
                       └── donos.py (NOVO) ← gabarito.json §slots (mapa porta→papel)
```

### Modelo de dados
- **Registro emitido** (envelope canônico event-spine — fonte: event-spine/SKILL.md):
  `{ts, origem:"vigia-gpu", tipo:"gpu_watchdog", payload:{alertas[], evidence, perfil, veredito}, run_id?}`
  — nada fora do envelope; violação do schema.gbnf ⇒ exit 3 sem escrever.
- **Dono** (novo): `{pid, proc, porta?, papel?, residente_gpu: bool, fonte:"/proc/<pid>/cmdline + fuser /dev/dri"}`.
- **gabarito.json** ganha seção `slots`: mapa `{porta: {modelo, papel, placement}}` — a fonte
  DECLARADA contra a qual o /proc vivo é reconciliado a cada leitura (fecha o delta A-m 8515d472d2:
  alerta por atribuição, não por ausência de alarme).

### Detectores (AC-3)
1. vcore_dip: sclk < 1000 MHz sob PPT ≥ 50W (✅ já existe — manter, é o padrão certo)
2. thermal: junction 90/100, edge 95, mem 90 (✅ já existe)
3. vram_saturation: >80% com PPT < 50W (✅ já existe; o alerta passa a NOMEAR o dono)
4. power_vs_cap (NOVO): power1_input ≥ 95% de power1_cap ⇒ aviso; ≥ cap ⇒ crítico
5. umc_smu_journal (NOVO, SECUNDÁRIA): journalctl -k patterns + CONTAGEM
   ("correctable", "uncorrectable", "UMC", "SMU", "Failed to send message") — flood acima de
   limiar vira alerta; campo `fonte_indisponivel: true` se journal+dmesg inacessíveis (nunca silêncio)

### Alerta e falha (AC-4)
Audit default, NUNCA mata, sem mutação de processo algum; perfil execute = exit 42 apenas.
Fail-closed por identidade: sem chamada a kill em nenhuma linha (o vigia não tem donos de processo).

### Persistência (AC-8)
Primária: espinha via mecanica do event-spine IMPORTADA (R2 — `emit` do órgão A).
Fallback: `--jsonl <path>` local quando a espinha está indisponível — declarado no registro
(`destino: "espinha" | "fallback_local"`). Nunca bloqueia.

### Controle positivo (AC-6 — o coração da [ordem-6])
- Suite `tests/` clonando o padrão thrash-guard (test_*.py + fixture_replay): fixture hwmon
  SINTÉTICA em /tmp/opencode com valores INJETADOS prova o caminho inteiro:
  find_hwmon(fixture) → leitura → classify → donos → envelope → schema OK → linha emitida.
  Cada detector tem teste red/green: valor injetado ⇒ alerta esperado ⇒ PASSOU_CATEGORICO.
- Teste anti-falso-verde: hwmon vazio/ilegível ⇒ EXIT_NO_HWMON + veredito NUNCA "OK"
  (sensor cego não pode parecer saudável — precedente vram_guard.py).
- `--selftest` runtime: reinjeta leitura sintética NO PIPELINE REAL e prova que enxerga —
  o controle positivo corre no hardware, não só na suite.

### Saneamentos T1 (dívidas herdadas)
- `(_read(...) or 0)` → None explícito: leitura ausente ≠ zero real (bug de evidência);
  payload omite campo ausente, nunca zera.
- Remover `read_hwmon` duplicado de mecanica.py L126-150 (fonte única: vigia_gpu.py).
- `gpu_use_pct` (rocm-smi suspeito, sem consumidor): removido do evidence ou marcado
  `nao_verificado` — decide o executor na T1, com teste cobrindo a escolha.

## 3. F-B / F-C / F-D (visão de design)

- **F-B (REQ-4)**: MTP `--spec-type draft-mtp` probe A/B em :9088 (único slot GPU) com o
  crivo da casa; IMPORTAR llama-mtp + orcamento-llamacpp (R2/R8). Slots CPU: MTP em CPU
  provavelmente regrede (draft+verify dobra trabalho em CPU-bound) — decisão POR MEDIÇÃO,
  nunca por opinião. Promoção de flag ao start-stack SÓ com ganho medido (AC-10).
- **F-C (REQ-3)**: start-stack.sh L51 já diz "9085/9087 intencionalmente DOWN" em comentário —
  F-C formaliza: guard determinístico (mecanica.py valida que :9085 não retorna ao launch list;
  teste red/green injetando :9085 no script-fixture e esperando REJEICAO) + critério de rebirth
  documentado: LLM barato cabível em CPU orçado pelo orcamento-llamacpp (candidatos no disco:
  LFM2.5-230M-Q4_0.gguf, Qwen3.5-0.8B-Q4_K_M.gguf — o orçamento decide, inventário confirma).
- **F-D (REQ-2)**: tabela harness-kronjob-guardrail L53-58 ("Protected Core") declara
  :9088/:9090/:9084/:9086 = GPU — real medido por /proc: só :9088 `-ngl 999`. **Conflito novo
  detectado**: start-stack.sh L144-145 (editado 17/10) diz ":9088 MIGRADO GPU→CPU, -ngl 0" —
  fontes divergem. Resolução: re-medir /proc/<pid>/cmdline NA HORA da task (fonte viva vence
  disco — dogma comfy-truth), patch proposto com coluna `fonte: /proc medido em <ts>` para não
  envelhecer de novo; **aplicação = 1 toque do dono (HITL)**. Drifts de papéis (:9088 Llama-1B ×
  proposer Qwen-4B; :9092 smollm2 × Gemma-2-2B) = pergunta HITL #2 (escopo).

## 4. Riscos

| # | Risco | Mitigação |
|---|---|---|
| 1 | Drift :9088 GPU/CPU entre fontes (start-stack diz migrado; /proc diz -ngl 999) | F-D re-mede /proc na hora; tabela leva timestamp da medição |
| 2 | `in1_input` pode não existir na Vega (contrato do dono citava in0/in1) | leitura tolerante: ausente ⇒ omitido do payload, nunca 0 falso (AC-1) |
| 3 | journalctl -k pode exigir permissão (systemd-journal sem adm) | fallback dmesg; ambos falhando ⇒ `fonte_indisponivel: true` (nunca silêncio) |
| 4 | suite verde com sensor cego (precedente vram_guard) | AC-6: controle positivo injetado + anti-falso-verde + --selftest |
| 5 | MTP regredir slots CPU se aplicado por analogia | AC-9/10: decisão só por bench; CPU fica como está sem evidência |
| 6 | dois emissores na espinha (emit direto × ingest) duplicando eventos | emitir VIA event-spine (dedupe/contratos do órgão A), nunca escrever events/*.jsonl por conta própria |

## 5. AC-n (contratos — fonte do gate F3.5; detalhes no spec.md)

AC-1: leitura hwmon READ-ONLY completa e honesta — campo ausente/ilegível ⇒ OMITIDO do payload, nunca 0 falso; zero escrita em sysfs.
AC-2: atribuição de DONO em toda leitura — fuser /dev/dri × mapa slots do gabarito × /proc/cmdline; todo alerta nomeia QUEM; pid sem mapa ⇒ "desconhecido" (nunca inventado).
AC-3: detector de eventos silenciosos — vcore_dip, thermal×3, vram_saturation, power_vs_cap (NOVO), umc_smu_journal (NOVO, fonte SECUNDÁRIA com contagem); journal inacessível ⇒ fonte_indisponivel:true (nunca silêncio).
AC-4: alerta estilo thrash-guard — audit default, NUNCA mata (zero kill no código, grep-verificável); execute = exit 42 só se crítico; fail-closed por identidade.
AC-5: saída = envelope canônico event-spine {ts, origem, tipo, payload, run_id?} auto-gateada contra schema.gbnf — violação ⇒ exit 3 sem escrever.
AC-6: CONTROLE POSITIVO OBRIGATÓRIO — suite com fixture sintética prova o caminho inteiro; anti-falso-verde (hwmon vazio ⇒ exit 2, veredito nunca "OK"); --selftest em produção; regressão por detector (precedente vram_guard).
AC-7: quarteto R85 completo (md/json/py/gbnf) com gabarito.json (thresholds + slots + limiar UMC) e schema.gbnf; compilador IMPORTADO de h3-cost-gate (R2); ignição R91.
AC-8: ingestão na espinha real via event-spine IMPORTADO (emit → events/<hoje>.jsonl); fallback --jsonl local declarado no registro; nunca bloqueia.
AC-9: probe MTP (--spec-type draft-mtp) A/B em :9088 com crivo da casa; veredito tipado ganho|neutro|regressao com evidência por path; IMPORT llama-mtp + orcamento-llamacpp.
AC-10: promoção de flag ao start-stack SÓ com ganho provado; neutro/regressão ⇒ registro do motivo; slots CPU sem MTP sem evidência.
AC-11: guard :9085 determinístico no start-stack — injeção de :9085 em fixture ⇒ REJEICAO; script real limpo.
AC-12: critério de rebirth :9085 documentado — LLM barato cabível EM CPU orçado pelo orcamento-llamacpp sobre candidatos do disco (LFM2.5-230M-Q4_0, Qwen3.5-0.8B-Q4_K_M).
AC-13: patch da tabela kronjob L53-58 com /proc RE-MEDIDO na hora (fonte viva vence disco) + coluna fonte com timestamp + aplicação = 1 toque do dono (HITL).

## 6. Critérios de trânsito (R28 — categóricos)
Cada task do plan.md carrega `contrato: AC-n` e `verificacao: <comando>`; trânsito só com
PASSOU_CATEGORICO (comando de verificação verde + evidência por path). Nenhuma métrica solta.

## Perguntas ao dono (HITL — só bloqueantes, ≤5)

P1: Destino do `ollama serve` (terceiro sem dono na malha, porta 11434, 0% cpu) — manter, desligar ou declarar como legítimo? Bloqueia AC-2: o sensor vai nomeá-lo em toda leitura e o rótulo "sem declaracao" precisa de destino.
P2: Drift de modelos vs papéis (:9088 roda Llama-1B no papel proposer Qwen-4B; :9092 roda smollm2 no papel Gemma-2-2B) — entra como task F-E desta passada ou só registro no vault? Bloqueia o escopo do F-D.
P3: Limiares do VCore dip e power — adotar os da vigia-gpu (sclk<1000 MHz sob PPT≥50W; power aviso 300W/crítico 340W) e limiar UMC (aviso ≥1 uncorrectable; crítico ≥64, padrão do incidente da madrugada) como padrão da casa, ou calibrar outro? Bloqueia AC-3/T4.
P4: Persistência — espinha como primária (emit via event-spine importado) + --jsonl local só como fallback declarado. Confirma? Bloqueia AC-8/T7.
P5: Cadência de amostragem — default --loop 5s do CLI, ou timer systemd (ex.: 60s, quase-zero CPU) ou hook manual? Bloqueia AC-8/T7 (modo operacional).
