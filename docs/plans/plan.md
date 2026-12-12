---
pipeline: planejador-f23
data: 2026-10-17
roteador: executor-f4
modo: TDD red/green bite-sized (R45 ≤3 arquivos/task) · CONTROLE POSITIVO em todas ([ordem-6])
pedido_origem: "CONTEXT.md [ordem-5] REQ-1..REQ-5 + [ordem-6]"
design: docs/plans/design.md
spec_detalhado: docs/plans/spec.md
---

# plan.md — Pacote F-A..F-D (sensor GPU + probes + :9085 + catálogo kronjob)

> **Restrições globais**: NÃO tocar nos artefatos da dupla (pending_review/cientista-gpu-*,
> aprendizados/deltas/). Feature vai a hefesto-forja APÓS gate do dono (R115). Toda task tem
> teste executável com controle positivo — suite verde sem prova de enxergar = falso verde
> (precedente vram_guard.py). Caminho base das skills:
> `programas de apoio/opencode/config/opencode/skills/`. Ordem F-A: T1→T8 serial (quarteto é
> fundação) · F-B T9→T10 · F-C T11→T12 · F-D T13 — paralelizáveis entre si.

### Task 1 — Saneamento da leitura hwmon (F-A)
contrato: AC-1
arquivo: skills/vigia-gpu/{mecanica.py, tests/test_saneamento.py}
objetivo: `or 0`→None explícito (leitura ausente ⇒ campo OMITIDO, nunca 0 falso); in1_input
tolerante; remover read_hwmon duplicado (mecanica.py L126-150); decidir gpu_use_pct com teste.
verificacao: `python3 -m pytest tests/test_saneamento.py -q` (fixture hwmon sintética em /tmp/opencode)
roteador: executor-f4

### Task 2 — Quarteto R85: gabarito.json + schema.gbnf (F-A)
contrato: AC-7
arquivo: skills/vigia-gpu/{gabarito.json, schema.gbnf, SKILL.md}
objetivo: gabarito.json (thresholds + seção `slots` porta→papel→placement + limiar UMC) +
schema.gbnf do envelope canônico (compilador IMPORTADO de h3-cost-gate — R2, sem cópia).
verificacao: gabarito parseia (json.load) + schema compila no compilador da casa (teste pytest -k quarteto)
roteador: executor-f4

### Task 3 — donos.py: atribuição de dono (F-A)
contrato: AC-2
arquivo: skills/vigia-gpu/{donos.py, tests/test_donos.py}
objetivo: TDD puro — fuser /dev/dri/* × mapa slots do gabarito × /proc/<pid>/cmdline vivo ⇒
donos[] {pid, proc, porta?, papel?, residente_gpu, fonte}; pid sem mapa ⇒ "desconhecido"
(nunca inventado); terceiros rotulados conforme P1 (HITL).
verificacao: `python3 -m pytest -q -k donos` (pid fake + cmdline fake ⇒ atribuição exata)
roteador: executor-f4

### Task 4 — Detectores estendidos (F-A)
contrato: AC-3
arquivo: skills/vigia-gpu/{mecanica.py, tests/test_detectores.py}
objetivo: power_vs_cap (PPT ≥95% cap ⇒ aviso; ≥cap ⇒ crítico) + umc_smu_journal (contagem
correctable/uncorrectable/UMC/SMU/Failed-to-send; flood ≥ limiar do gabarito; journal
inacessível ⇒ fonte_indisponivel:true — nunca silêncio) + alertas nomeiam donos[].
verificacao: `python3 -m pytest -q -k detectores` (red/green por detector, valores injetados)
roteador: executor-f4

### Task 5 — Perfil audit/NUNCA-mata + exit 42 (F-A)
contrato: AC-4
arquivo: skills/vigia-gpu/{vigia_gpu.py, tests/test_perfil.py}
objetivo: travar audit default; zero kill/SIGTERM no código (grep-verificável); execute = exit 42
só se crítico; fail-closed por identidade.
verificacao: `python3 -m pytest -q -k perfil` (inclui teste anti-kill por grep no código)
roteador: executor-f4

### Task 6 — Envelope canônico + auto-gate exit 3 (F-A)
contrato: AC-5
arquivo: skills/vigia-gpu/{vigia_gpu.py, tests/test_envelope.py}
objetivo: saída = {ts, origem, tipo, payload, run_id?} validada contra schema.gbnf ANTES de
emitir; violação ⇒ exit 3 sem escrever nada.
verificacao: `python3 -m pytest -q -k envelope` (registro malformado injetado ⇒ exit 3, nada escrito)
roteador: executor-f4

### Task 7 — Espinha real + fallback declarado (F-A)
contrato: AC-8
arquivo: skills/vigia-gpu/{vigia_gpu.py, tests/test_espinha.py}
objetivo: emit via mecanica do event-spine IMPORTADA (R2) para cerebro com IA/events/<hoje>.jsonl;
fallback --jsonl local com destino:"fallback_local"; nunca bloqueia.
verificacao: `python3 -m pytest -q -k espinha` + smoke real: 1 linha vigia-gpu no events do dia (path na evidência)
roteador: executor-f4

### Task 8 — CONTROLE POSITIVO + --selftest (F-A, coração da [ordem-6])
contrato: AC-6
arquivo: skills/vigia-gpu/{tests/test_controle_positivo.py, vigia_gpu.py, SKILL.md}
objetivo: suite prova o caminho INTEIRO com fixture sintética (find_hwmon→leitura→classify→
donos→envelope→schema→emitida); anti-falso-verde (hwmon vazio ⇒ exit 2, veredito NUNCA "OK");
regressão por detector (detector cego ⇒ suite vermelha — precedente vram_guard); --selftest
reinjeta leitura sintética NO pipeline real; SKILL.md atualizado (donos, selftest, quarteto).
verificacao: `python3 -m pytest tests/ -q` (verde COM prova de enxergar) + `python3 vigia_gpu.py --selftest` (exit 0)
roteador: executor-f4

### Task 9 — Bench MTP A/B em :9088 (F-B)
contrato: AC-9
arquivo: /tmp/opencode/bench-mtp-20261017/ (artefatos de evidência)
objetivo: crivo da casa com --spec-type draft-mtp on/off no slot GPU; IMPORT llama-mtp +
orcamento-llamacpp (R2/R8 — nunca duplicar); veredito tipado ganho|neutro|regressao com números.
verificacao: artefato com placar A/B + veredito categórico (path na evidência)
roteador: executor-f4

### Task 10 — Decisão de promoção MTP (F-B, condicional)
contrato: AC-10
arquivo: scripts/start-stack.sh (SÓ se veredito=ganho) + pending_review/mtp-decisao.md
objetivo: ganho ⇒ patch start-stack; neutro/regressão ⇒ registro do motivo (slots CPU NÃO
recebem MTP sem evidência — risco 5 do design).
verificacao: diff do start-stack existe ⟺ veredito ganho; senão nota com motivo (path na evidência)
roteador: executor-f4

### Task 11 — Guard :9085 no start-stack (F-C)
contrato: AC-11
arquivo: scripts/start-stack.sh + tests/test_guard9085.py
objetivo: guard determinístico — injeção de :9085 em fixture do script ⇒ REJEICAO; script real
limpo (comentário L51 vira guard ativo).
verificacao: `python3 -m pytest -q -k guard9085` + `grep -c "9085" scripts/start-stack.sh` (0 no launch list)
roteador: executor-f4

### Task 12 — Critério de rebirth :9085 (F-C)
contrato: AC-12
arquivo: pending_review/rebirth-9085.md
objetivo: critério "LLM barato cabível EM CPU" orçado pelo orcamento-llamacpp (importado) sobre
os 2 candidatos no disco (LFM2.5-230M-Q4_0.gguf, Qwen3.5-0.8B-Q4_K_M.gguf — inventário confirma paths).
verificacao: nota em pending_review/ com os 2 orçamentos + veredito por candidato (path na evidência)
roteador: executor-f4

### Task 13 — Patch da tabela kronjob + HITL 1 toque (F-D)
contrato: AC-13
arquivo: pending_review/kronjob-patch-proposto.diff
objetivo: re-medir /proc/<pid>/cmdline NA HORA (fonte viva vence disco — dogma comfy-truth;
conflito start-stack L144 ":9088 migrado CPU" × /proc "-ngl 999" resolvido por medição fresca);
patch L53-58 com coluna `fonte: /proc medido em <ts>`; APLICAÇÃO = toque do dono (HITL).
verificacao: diff proposto com timestamp da medição + declaração do toque do dono (path na evidência)
roteador: executor-f4 (preparação) · dono (aplicação — HITL)

## Trânsito (R28)
Task só transita com PASSOU_CATEGORICO: comando de verificação verde + evidência por path +
teste com controle positivo. Sem métrica solta; suite verde sem prova de enxergar = falso verde = NAO_PASSOU.
