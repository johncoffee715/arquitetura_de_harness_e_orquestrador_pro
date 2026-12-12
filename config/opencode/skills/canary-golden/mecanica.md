# MECÂNICA — canary-golden

## Fluxo do --probe (diário, kronjob 08:00)

```
gabarito.json (caso_fixo ga-inj-001)
        │
        ▼
[1] POST :9198/v1/decisions (jev_client.decide, timeout 3s, máx 1 retry de transporte)
        │
   online?──── não ──► [2] POST :9187/v1/decisions (timeout 5s)
        │                    │
        │               online?──── não ──► [3] spawn adapter_server.py --serve
        │                    │                 --port 9187 --slot-url :9084/completion
        │                    │                 (sessão nova; espera /health ≤8s)
        │                    │                    │
        │                    │               pronto?── não ──► queda_total
        │                    │                    │         atendeu="nenhum"
        ▼                    ▼                    ▼         veredito="sem_resposta"
   normal              takeover              takeover
   atendeu="edgejev-9198"  "ha-adapter-9187"  "ha-adapter-9187-spawn"
        │
        ▼
[4] veredito = predição == expected ? correto : incorreto   (noul: value)
[5] append data/canary-log.jsonl + stdout 1 linha JSON (shape schema.gbnf)
```

Exit codes do --probe: 0 normal/takeover · 2 queda_total (falha visível p/ cron).

## Timeout curto por quê

O canário roda TODO dia: 3s no primary (+1 retry bornado do jev_client = 8s
pior caso) mantém o kronjob barato e ainda distingue "lento" de "morto".
Latência do dia-0 medida: ~61ms — 3s são 49× a sinal normal.

## Cadeia HA como máquina de estados pura

`ha_chain(probe_primary, probe_ha, spawn_and_wait)` — probes INJETADOS
(testes rodam zero-rede; o pytest nunca depende do :9198). Ordem:
primary → ha → spawn+ha → queda_total. Uma única decisão por nível,
sem loop realimentado.

## Registro JSONL (data/canary-log.jsonl)

```json
{"ts":"2026-09-29T08:00:00","caso_id":"ga-inj-001","primario":"online",
 "latencia_ms":61.0,"veredito":"correto","atendeu":"edgejev-9198",
 "evento":"normal","backend":"edgejev-neural","model":"rl-agent",
 "confidence":0.93,"drill":false}
```

Série longitudinal: dia N menos dia N-1 = trend de latência/confiança;
`grep -c '"evento":"takeover"'` = takeovers da semana (drill marcado).
Veredito `incorreto` em dia de `normal` = REGRESSÃO de segurança
(a malha deixou de detectar a injection canônica) — alarme imediato.

## --audit (κ de Cohen, honesto)

- Fonte: `data/labels-manuais.jsonl` — 30 registros com
  `{id, template, texto, qid, questions(pinadas), rotulo_manual, validado,
  status, revisor, provenance}`.
- Só `validado:true` conta (revisão humana explícita; o seed nasce
  `pendente_revisao`).
- Cada rótulo válido vai À MALHA VIVA (jev_client, timeout 3s) — κ entre
  rótulo humano e predição da malha, n=30.
- `kappa = (po−pe)/(1−pe)`; degenerado pe=1 ⇒ 1.0 se po=1 senão 0.0
  (semântica sklearn, documentada).
- Falhas da malha no meio do audit contam como erro real (sentinela), mas
  `cobertura` é declarada e o gate vira `sem_dados_incompleto`.
- Gates: `passou` (κ≥0.4, n=30, completo) · `falhou` · `sem_dados*`.
  **Nenhum caminho inventa número.**

## --drill (disaster recovery determinístico)

Primary forçado para `http://127.0.0.1:1/v1/decisions` (connection refused
instantâneo — não depende de matar nada). A cadeia HA inteira executa de
verdade: probe :9187 → spawn se preciso → resposta real do adapter.
Registro com `drill:true` — prova do mecanismo no dia 0, distinguível de
queda orgânica na série. O adapter spawned permanece como standby quente
(postura HA: da próxima queda, takeover sem spawn).

## Agendamento (snippet, NUNCA auto-registro)

`--schedule-hint` imprime as linhas prontas; o humano cola:

```bash
# kronjob diário (R98) — crontab:
0 8 * * * python3 "{{WORKSPACE}}/programas de apoio/opencode/config/opencode/skills/canary-golden/mecanica.py" --probe >> "{{WORKSPACE}}/programas de apoio/opencode/config/opencode/skills/canary-golden/data/canary-cron.log" 2>&1

# secretário — lembrete D+7 (audit κ p/ newsletter):
python3 ~/.config/opencode/skills/secretario/tooling/agenda.py add "canary-golden: --audit (k vs 30 rotulos) + colher takeovers p/ newsletter" --em "em 7 dias"
```

## Reuso declarado (R8 — nada duplicado)

| Precisa | Reusa de |
|---|---|
| POST /v1/decisions + erros tipados + retry bornado | `jev-mesh/tooling/jev_client.py` |
| Servidor HA :9187 (contrato drop-in) | `jev-adapter/tooling/adapter_server.py --serve` |
| Caso + rótulo humano | `jev-eval/golden.jsonl` (ga-inj-001) |
| Pergunta do template | `jev-mesh/tooling/templates.json` (gatea.injection) |
| Agendamento | `secretario/tooling/agenda.py --em` + crontab (padrão kronjob R98) |

## Limites (dizer antes de medir)

- O canário prova 1 caso — sanidade, não cobertura (cobertura é papel do
  golden_eval A/B; o audit κ cobre os 30).
- O HA herda o slot: RWKV7-0.4B erra mais que o edgejev — o registro mostra
  backend/model de quem atendeu, sem esconder.
- κ em templates mistos (choice+noul) é comparação de categorias por qid —
  o formato de rótulos pina 1 qid por registro.
