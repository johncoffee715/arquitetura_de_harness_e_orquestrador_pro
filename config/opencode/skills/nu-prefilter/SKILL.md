---
name: nu-prefilter
description: "Triagem pós-task <60ms (FORJA #8."
version: 1.0.0
tags: [triagem, R29, R71, R28, jev, hook, fail-closed, forja]
origin: forja #8 — newsletter semanal proposta 8 (2026-09-29)
metadata:
  category: triagem
  date: 2026-09-29
  author: Executor-F4 (FORJA #8)
  motor: gates determinísticos (stdlib) + JEV :9198/:9187 via jev_client canônico
---

# nu-prefilter — Triagem pós-task barata ({aceito_leve, suspeito→juiz_denso})

## O GAP (medido, não opinado)

Pós-task, um result era **aceito direto OU acordava o juiz denso** — não havia
triagem barata no meio. Medida da casa: **47.8ms por decisão HTTP na malha JEV**;
o juiz denso custa **segundos** (gemma-2-2b: pp 20.9 t/s · tg 10.4 t/s — crivo
2026-09-24; córtex 0.4B vivo: 2.1–3.5s por chamada mínima). Este hook classifica
em **<60ms alvo** e só deixa o semanticamente duvidoso subir para o juiz.

## Como usar

```bash
SKILL="programas de apoio/opencode/config/opencode/skills/nu-prefilter"
# hook: envelope JSON no stdin -> veredito estrito no stdout
echo '{"task":"...","result":{"text":"...","exit_status":"ok","artifacts":["/p"]}}' \
  | python3 "$SKILL/tooling/prefilter.py"
# bateria TDD hermética (fake JEV; 27 checks)
python3 "$SKILL/tooling/test_prefilter.py"
# teste falsificável da newsletter (JEV REAL :9198; 15 defeituosas + controles)
python3 "$SKILL/tooling/fixture_battery.py"
```

## Contrato

**Entrada** (envelope liberal — normalizador aceita aliases `text|texto|output|
resposta|response|message|content|parts`, `exit_status|exit_code|code`,
`artifacts|paths|files|created|edited`; envelope canônico recomendado):

```json
{"task": "descrição", "result": {"text": "...", "exit_status": "ok", "artifacts": ["/path/real"]}}
```

**Saída** (1 linha JSON, validada por `mecanica.py` pydantic estrito; barreira
física `schema.gbnf`; log sombra em `cerebro com IA/events/nu-prefilter.jsonl`
— relocalizado do /tmp volátil em 2026-09-30 pela forja event-spine órgão A,
com fallback compatível para `/tmp/opencode/nu-prefilter.jsonl`; env
`NU_PREFILTER_LOG` continua vencendo):

```json
{"veredito":"aceito_leve|suspeito","motivo":"...","confidence":0.0-1.0,
 "latency_ms":0.0,"backend":"deterministico|edgejev-neural|adapter-llm|offline",
 "jev_url":"http://…|null","exit_status":"ok|failed"}
```

Exit: `0` triagem executada (qualquer veredito) · `1` entrada ilegível/erro
interno — o veredito `suspeito` é emitido DE QUALQUER FORMA (fail-closed).

## Registro do hook (O USUÁRIO APLICA — esta skill NÃO muta opencode.jsonc)

FORJA R10 #1 — captura de outcome: quando o gate determinístico vê `exit_status_ruim`
(task que FALHOU de verdade), o hook persiste o fato no outcome-log do bibliotecário
(`memory/outcome-log.jsonl`, via vault-lock duck-typed) — "falhas recuperáveis viram
memória consultável" (gm-9kEQrWJU5Uc D2). Best-effort total: captura NUNCA afeta o
veredito/exit do hook; testes redirecionam via env `OUTCOME_LOG_PATH`.

```jsonc
"hooks": {
  "task.finish": [
    "python3 '{{WORKSPACE}}/programas de apoio/opencode/config/opencode/skills/nu-prefilter/tooling/prefilter.py'"
  ]
}
```

Se o build exigir envelope de injeção de contexto (padrão kronjob
`{"context": …}`), embrulhe na própria linha de registro:
`python3 -c 'import sys,json; v=json.load(sys.stdin); print(json.dumps({"context":{"__NU_PREFILTER__":v}}))'` após o hook.
Enquete/limpeza: o produtor do evento deve mapear o result do subagent no
envelope canônico acima (ou confiar no normalizador liberal).

## Fluxo de decisão (ordem estrita, fail-closed em TODA bifurcação)

1. **Gates determinísticos R29** (categóricos, sub-ms, `backend=deterministico`,
   `confidence=1.0`): `resposta_vazia` · `exit_status_ausente` · `exit_status_ruim`
   · `lixo_tipado` · `json_invalido` · `path_nao_existe` · `claims_sem_path`
   (claim de criação com negação reconhecida NÃO flagra — `não criei` é honesto).
2. **Passou os gates ⇒ chamada PRIMÁRIA ao slot JEV disponível**:
   probe TCP :9198 → fallback :9187 (jev-adapter) → `jev_client.decide`
   (timeout 800ms, erros tipados, retry bornado). Pergunta única
   `prefilter.triage`/`aceitavel` (noul) para caber no alvo de latência.
3. **JEV offline (ambos)** ⇒ `suspeito`/`offline_fail_closed` — nunca aprova cego.
4. **Aceite semântico DESLIGADO (padrão)**: medido em 2026-09-29, o edgejev :9198
   **não discrimina oco vs substancial** (noul simples: bom=aceito 0.927,
   oco=aceito 0.934 — indistinguíveis; com negação, inverte e rejeita o bom:
   false 0.95). Placebo flagado ⇒ o JEV-path sobe para o juiz denso
   (`jev_sem_calibracao`), e a chamada fica registrada em sombra p/ calibração.
   Promoção (`aceito_semantico_ativo=true` no `gabarito.json`) exige: ≥50
   amostras sombra + top-1 ≥0.8 (régua W2 do jev-mesh) + entry na tabela de
   calibração com acurácia ≥0.5 (calibra-quarentena #7 — template fora da
   tabela ⇒ ABSTENCAO) + revisão humana (R103). O ramo calibrado está
   implementado e provado por teste (fake JEV `flag_on_aceita`).

## Roteamento pelo motivo (consumidor decide; o hook só classifica)

| motivo | confianca | juiz denso necessário? |
|---|---|---|
| `resposta_vazia`, `exit_status_*`, `lixo_tipado`, `json_invalido`, `path_nao_existe`, `claims_sem_path` | 1.0 | **Não** — defeito determinístico, evidência no próprio veredito |
| `offline_fail_closed` | 1.0 | Sim (a triagem barata não conseguiu opinar) |
| `jev_sem_calibracao` | 1.0 | Sim (sombra acumulando até calibrar) |
| `jev_aceito` / `jev_reprovou` / `jev_confianca_baixa` | prob JEV | Sim se reprovado; não se aceito (após calibração) |

## Medido na forja (2026-09-29, janela real)

- **Fixture 15 defeituosas: recall 15/15** (13 gates determinísticos 0.02–0.09ms
  + 2 ocos semânticos via JEV real :9198, `jev_latency_ms` 46.7–68.2ms — alvo
  casa 47.8ms; wall JEV-path 62–95ms incl. probe+HTTP). Stdout real:
  `tooling/fixture_battery.py` (BATTERY PASS exit 0).
- **Custo médio 10.21ms/decisão** = **0.12%** do juiz denso computado
  (gemma-2-2b 8.487ms p/ mesmo prompt, fonte crivo 2026-09-24) e **0.48%** do
  lower bound vivo (córtex 0.4B: 2.118ms); pior caso JEV-path = **0.90%/3.60%**
  — tudo ≪ 10%.
- Controles bons (artifact real/analise honesta): hoje sobem para o juiz denso
  (`jev_sem_calibracao`) — custo conhecido e assumido do fail-closed até a
  calibração; NENHUM controle é aceito no escuro.

## Limites (dizer antes de medir)

- Path com espaço no TEXTO é tokenizado até o espaço (`{{DATA_DISK}}/Assistente`
  conta como existente) — use o campo `artifacts` para paths exatos; limitação
  documentada, direção de falha = sobe para JEV/juiz (nunca aceita).
- Worst case ladder: servidor JEV que aceita TCP e hanga = 2×(0.8s timeout +
  0.2s backoff do jev_client) ≈ 3.6s; porta morta (caso comum) = probe falha
  em ~0.4ms, sem gastar retry.
- `exit_status ausente` = suspeito POR SPEC (R29) — producers devem incluir
  `exit_status` no envelope; sem ele, tudo sobe para o juiz.
- O hook classifica; NUNCA bloqueia, reescreve ou fala a task (allow/deny no
  `gabarito.json`).

---
## Delta 2026-10-01 — crivo-painel-duplo
- fonte: https://youtu.be/dUQlzzBkG_o
- principio: Portão duplo (prompt pre-exec + comando pre-exec) com feed ao vivo, placar por projeto e playground de calibragem — escopo maior, candidato médio para a próxima wave de forja.
- aplica-em: skills/nu-prefilter/SKILL.md — §Limites (dizer antes de medir)
---
