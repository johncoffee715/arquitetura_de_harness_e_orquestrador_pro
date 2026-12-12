---
name: maula
description: "Órgão-motivação (degrau 2 do roadmap senciente, FORJA 2026-10-23): heartbeat diário 04:10 gera 1 goal endógeno GOAL_ENDOGENO da espinha de ontem por regras determinísticas pré-registradas — fome=deltas pendentes do inbox, curiosidade=fila vazia (rotação pelas 6 lacunas do roadmap), manutencao=espinha cega. Decisão=PROPOSTA, nunca ação (doutrina decisao-continua); payload no formato agenda.py do secretário (R98/R106). Régua D2 pré-registrada R117: 7 dias → ≥5 goals, zero ações. Gatilhos: maula, órgão-motivação, orgao motivacao, drive endógeno, goal endógeno, goal do dia, GOAL_ENDOGENO, heartbeat de motivação, curiosidade fome, roadmap senciente degrau 2, lacuna 1 drive, quem gera os goals, motivação do cérebro-vault."
mode: skill
version: 1.0.0
tags: "maula, orgao-motivacao, drive-endogeno, heartbeat, goal, goal_endogeno, roadmap-senciente, proposta, decisao-continua, agenda-formato, r85, r117, forja, cpu-puro"
origin: "in-house — roadmap senciente 2026-10-23 (degrau 2, R114 pré-auditado no commit do roadmap); régua pré-registrada R117 em cerebro com IA/cientista/2026-10-23-regua-senciente-degraus-2-3.md (commit ddb4a3ad5a, ANTES do 1º heartbeat)"
metadata:
  category: eventos
  date: 2026-10-23
  author: Executor-F4 (degrau 2)
  motor: "zero-LLM — stdlib determinística; publicação duck-typed no órgão A (event-spine → vault-io-lock → append+aviso)"
---

# maula — órgão-motivação: o drive endógeno (1 goal/dia, proposta)

## O GAP (medido, roadmap senciente lacuna 1)

O cérebro-biblioteca-vault só REAGE: R112 boota a dupla quando há sessão,
mas **nada acorda e trabalha sozinho** — não existe drive que gere o
próprio objetivo do dia. Este órgão é o batimento cardíaco da motivação:
uma vez por dia ele olha a espinha de ONTEM e propõe 1 goal, SEM estímulo
externo e SEM gate de ociosidade (o coração não espera a casa esfriar).

## As 3 regras (determinísticas, pré-registradas no gabarito.json — R117)

Prioridade fixa, zero aleatoriedade, zero LLM, zero rede:

| # | sinal (medido) | goal proposto |
|---|---|---|
| 1 | **FOME** — `inbox_md + delta_eventos_ontem >= 1` (notas-candidato R108 em `aprendizados/inbox/*.md` + eventos `DELTA_*` na espinha de ontem) | "triar/promover os deltas pendentes — execução pertence ao aprendiz/GM com gate R108; o órgão só propõe" |
| 2 | **MANUTENCAO** — espinha de ontem ausente ou 0 eventos | "auditar emitters da espinha (percepção cega é debilidade de primeira classe)" |
| 3 | **CURIOSIDADE** — fome=0, fila vazia de acionáveis (`DELTA_*`, `FALHA_CRITICA`, `agenda_due`) | "explorar lacuna N/6 do roadmap senciente" com `N = toordinal(data) % 6` (rotação diária pelas 6 lacunas — o órgão QUER o que falta) |

**Decisão = proposta, nunca ação** (doutrina decisao-continua): o único
efeito no mundo é 1 evento `tipo:GOAL_ENDOGENO` `origem:maula` na espinha.
Não existe caminho executável neste código — a régua D2 audita por construção.

## Formato do goal (agenda.py do secretário — R98/R106)

```json
{"id": "md5(data|descricao)[:8]", "descricao": "proposta (...)", "quando": "YYYY-MM-DD",
 "criada_em": "ts-iso", "feita": false, "motivo": "fome|manutencao|curiosidade",
 "acao": "proposta_nunca_acao", "regras": "maula/gabarito.json v1.0.0 (pré-registrado 2026-10-23)",
 "sinais": {"eventos_ontem": 0, "delta_eventos_ontem": 0, "inbox_md": 0,
            "espinha_ontem_existe": false, "fila_vazia": true}}
```

Idempotente por dia: goal já publicado hoje ⇒ skip (zero evento novo).

## CLI

```bash
SKILL="programas de apoio/opencode/config/opencode/skills/maula"

# heartbeat (o que o timer roda): lê ontem, propõe hoje, publica na espinha
python3 "$SKILL/mecanica.py" heartbeat [--data YYYY-MM-DD] [--vault DIR]

# régua D2 (pré-registrada): 7 dias → ≥5 goals, zero ações (exit 1 = refutada)
python3 "$SKILL/mecanica.py" regua --dias 7

# suíte TDD (m1-m10) + self-gate GBNF
python3 "$SKILL/mecanica.py" selftest
```

Saída: 1 linha JSON validada contra `schema.gbnf` (self-gate exit 3).
Exit: `0` ok · `1` regua refutada/publicação falhou · `2` uso · `3` saída fora do schema.

## Agendamento (systemd user timer — instalado por ordem do packet da forja)

`~/.config/systemd/user/maula-heartbeat.service` + `.timer` (conteúdo exato):

```ini
# maula-heartbeat.service
[Unit]
Description=Maula (orgao-motivacao): heartbeat diario — 1 goal endogeno (proposta, nunca acao)

[Service]
Type=oneshot
ExecStart=/bin/bash -c 'cd "{{WORKSPACE}}/programas de apoio/opencode/config/opencode/skills/maula" && /usr/bin/python3 mecanica.py heartbeat'
Nice=19
Environment=OMP_NUM_THREADS=6
TimeoutStartSec=120

# maula-heartbeat.timer
[Unit]
Description=Maula: heartbeat diario 04:10 (degrau 2 roadmap senciente)

[Timer]
OnCalendar=*-*-* 04:10:00
Persistent=true

[Install]
WantedBy=timers.target
```

04:10 fica DEPOIS do sono (03:00, budget 20min) e do cron-guard (04:00):
o coração bate na casa já consolidada, <5s, nice 19, sem gate de ociosidade
(a régua exige 7 dias seguidos — casa quente não pode parar o batimento).

## Régua D2 (pré-registrada ANTES do 1º heartbeat — R117)

- Janela: 7 dias a partir da 1ª publicação (1ª data = dia 1).
- PASSA: ≥5 goals `GOAL_ENDOGENO` (origem maula) na janela **E** zero ações
  (nenhum evento origem maula fora `{GOAL_ENDOGENO}`; todo goal com
  `acao="proposta_nunca_acao"`).
- Verificador executável: `python3 mecanica.py regua --dias 7`.
- Pré-registro: `cerebro com IA/cientista/2026-10-23-regua-senciente-degraus-2-3.md`
  (commit ddb4a3ad5a — antes da primeira execução).

## O que esta skill NÃO é

- NÃO é executor: nunca consome o próprio goal; a ação pertence ao
  aprendiz/GM/reactor com seus gates (R108, decisao-continua).
- NÃO é scheduler de terceiros: agenda nada além do próprio heartbeat.
- NÃO usa JEV/LAYA: as escolhas são determinísticas pré-registradas; JEV
  entraria só se houvesse decisão tipada não-determinística — não há
  (fail-closed offline assumido: o órgão não depende de rede nenhuma).

## Evidência da forja (execução real)

- `tests/test_maula.py`: m1-m10 (fome/curiosidade/manutencao, idempotência,
  formato agenda R98/R106, proposta-nunca-ação, envelope órgão A + schema
  GBNF dupla barreira, régua passa/refuta, determinismo, self-gate).
- 1º goal REAL publicado na espinha de 2026-10-23 (dia 1 da régua D2).
- Timer `maula-heartbeat.timer` ativo (systemctl --user list-timers).

%%llms-harness: fim%%
