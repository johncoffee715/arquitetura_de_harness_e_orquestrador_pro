---
name: vault-reactor
description: "Loop reativo do vault (órgão C da mente coletiva, FORJA 2026-09-30): consome a espinha de eventos (órgão A."
mode: skill
version: 1.0.0
tags: "reactor, eventos, espinha, jev, rwkv7, needle, roteamento, fail-closed, checkpoint, mente-coletiva, orgao-c, r85, forja"
origin: forja órgão C — pipeline 2026-09-30-mente-coletiva-vault (SPEC seção C + gap-map §3 GAP #3)
metadata:
  category: eventos
  date: 2026-09-30
  author: Executor-F4 (órgão C)
  motor: stdlib pura; neurônios via HTTP curto (JEV :9198, RWKV7 :9084, Needle :8097)
---

# vault-reactor — loop reativo do vault (órgão C)

## O GAP (medido, gap-map §3 GAP #3)

Órgão C medido em ~25%: os neurônios estavam 100% vivos e o cron-guard era o
gabarito empírico do padrão (evento de timer → JEV urgência → ação → sense.jsonl),
mas para UMA fonte só — **sem fila, sem loop por evento, detector morto+travado**.
Nenhuma das 4 rotas da malha era acionada POR EVENTO. Esta skill fecha o GAP:
todo evento da espinha vira decisão de rota com execução e auditoria.

## Fluxo por evento (spec C)

```
espinha (órgão A) ──checkpoint──▶ L0 parse ──▶ L0.5 classificação ──▶ L1 JEV decide ──▶ executor ──▶ evento-resultado (loop fechado)
   events/YYYY-MM-DD.jsonl         stdlib +        RWKV7 :9084           :9198              inbox/catalogar/    volta p/ espinha
                                    Needle sombra   (GBNF curto;           (choice 4 rotas;   contador           (origem vault-reactor)
                                    (:8097 vivo)     fallback heurística)   offline ⇒ FAIL-
                                                                             CLOSED)
```

- **L0** — stdlib é o parse AUTORITATIVO (envelope do órgão A: obrigatórios
  `ts/origem/tipo`; opcionais `path/ref/payload/run_id`). Needle **:8097** (o
  VIVO — `:9091` é drift da spec antiga) é consulta sombra, só quando a porta
  vive (probe antes); o contrato HTTP dele não é documentado no vault ⇒ nunca é
  árbitro do envelope (anti-alucinação); 1 falha desliga a consulta no ciclo.
- **L0.5** — RWKV7 `:9084` classifica com GBNF curto
  (`{"rota_sugerida": <1 das 4>, "critico": bool}`). Offline/resposta inválida ⇒
  **heurística DOCUMENTADA** (abaixo) — fail-open: o loop segue.
- **L1** — JEV `:9198` decide (choice de 4 rotas + questão `urgente`).
  **Offline/decisão inválida ⇒ FAIL-CLOSED**: nada é marcado processado, o
  evento FICA na fila (nunca drop) e um `reactor_alerta` vai à espinha.
- **Escrita de resultados** — delegada duck-typed ao órgão B
  (`vault-io-lock.anexar_linha`: flock per-alvo + dedupe por linha canônica)
  quando presente; senão append stdlib. O loop nunca DEPENDE do órgão B.

## Rotas e executores

| Rota | Executor | Efeito |
|---|---|---|
| `ignorar` | — | nada; evento-resultado `acao=ignorado` |
| `delta_aprendiz` | nota-candidato em `<vault>/aprendizados/inbox/{data}_{sha1(eid)}.md` | **R108**: raw de delta, NÃO é delta final — o gate do aprendiz valida self/fonte/confiança; fonte (path+ref) citada por construção |
| `catalogar_bibliotecario` | subprocess `bibliotecario/tooling/catalogar.py <path>` | tags TF/frontmatter registradas no evento-resultado |
| `medir_cientista` | contador `counters.medir_cientista` no state | valor vai no evento-resultado p/ cientista consumir (R106) |

Toda ação registra **evento-resultado** na espinha:
`{ts, origem: "vault-reactor", tipo: "reactor_resultado", path, ref: <eid>,
payload: {evento_id, evento_ref, rota, acao, classificador, urgente_jev, l0,
needle_hint, detalhe}}` — loop fechado auditável.

## Urgência límbica (invariante 2 da spec)

Evento `tipo: FALHA_CRITICA` (ex.: divergência comfy-truth, porta morta
inesperada) ⇒ **prioridade imediata**: a fila pendente é ordenada com críticos
primeiro (determinístico, ANTES das chamadas — testável) mantendo o resto
estável. A urgência do JEV (`noul`) fica registrada no evento-resultado.

## Fail-closed (o contrato que não negocia)

| Situação | Comportamento |
|---|---|
| JEV `:9198` offline | drain PARA no primeiro roteável; 0 processados; offsets não avançam; 1 `reactor_alerta` na espinha + `alerts.jsonl`; exit 1. Fila preserva 100% |
| JEV responde rota fora das 4 | idem (`decisao_invalida`) — nunca adivinha |
| RWKV `:9084` offline | degrada p/ heurística documentada (`classificador: "heuristica-fallback"`) — o loop segue |
| Needle `:8097` morto | stdlib puro (`l0: "stdlib"`) |
| envelope inválido | rejeitado COM auditoria (`rejeitado_envelope_invalido` + alerta), marcado done — nunca bloqueia a fila (poison-pill); a linha fica na espinha (nada é apagado) |
| executor falha (ex.: path inexistente) | `acao: "falha_executora"` + alerta, registrado honestamente |

## Checkpoint — reinício NUNCA reprocessa

`data/reactor-state.json` = `{files: {offset-bytes por arquivo}, done: {eid→rota}
(máx 5000, FIFO), counters}` — commit write-through por evento (tmp+rename).
Offset avança só sobre prefixo CONTÍGUO de eventos done: processar crítico
antes do resto nunca corrompe offsets.

- State fresco SEM `--from-start` ⇒ **lê do FINAL** (só eventos novos).
- `--from-start` ⇒ relê a espinha do começo, mas o done-map impede re-executar
  ações (idempotência real: a 2ª passada só avança offsets).
- Prova no teste: 2ª rodada lê apenas os eventos-resultado (0 processados),
  3ª rodada lê ZERO; inbox não ganha duplicata nenhuma.

## Eventos self (auditoria sem regressão infinita)

Eventos `origem: "vault-reactor"` (`reactor_resultado`, `reactor_alerta`,
`SPINE_BOOTSTRAP`) são consumidos com skip silencioso — o reactor NÃO re-age ao
próprio resultado (senão cada resultado geraria resultado, para sempre). Eles
existem para os DEMAIS consumidores (cientista, órgão D, auditoria).

## Modes

```bash
SKILL="programas de apoio/opencode/config/opencode/skills/vault-reactor"

python3 "$SKILL/mecanica.py"                 # --once (default): drena a fila e sai
python3 "$SKILL/mecanica.py" --once --from-start   # 1ª passada: drena histórico
python3 "$SKILL/mecanica.py" --daemon --interval 15   # loop contínuo c/ debounce
python3 "$SKILL/mecanica.py" --agenda-due   # produtor: agenda due vira evento
python3 "$SKILL/mecanica.py" --emit-fixture /tmp/dir   # fixture própria (duck-typing)
python3 "$SKILL/mecanica.py" --selftest     # suíte TDD completa (67 checks)
```

**`--daemon` é DOCUMENTADO aqui e NÃO está registrado em lugar nenhum** — nem
cron, nem systemd, nem timer, nem hooks. Subir daemon é decisão explícita do
dono/orquestrador (kronjob próprio). Debounce = intervalo entre ciclos
(`--interval`, default 15 s); o daemon nunca morre por JEV offline (fail-closed
deixa a fila cheia e o próximo ciclo re-tenta).

Saída sempre JSON tipado validado contra `schema.gbnf` (violação ⇒ exit 3, nada
de JSON solto). Exit do ciclo: `0` ok · `1` fail-closed/pendentes · `2` uso ·
`3` saída fora do schema.

## Integração agenda.py (produtor duck-typed)

`--agenda-due` chama `secretario/tooling/agenda.py due` via subprocess (chamada
simples; a agenda NÃO é reescrita) e cada item due vira evento
`{origem: "secretario-agenda", tipo: "agenda_due", ref: <id>}` na espinha —
que o próprio reactor (ou qualquer consumidor) roteia no ciclo seguinte.
Agenda ausente/incompreensível ⇒ `duck_error` na saída, exit 0, zero crash.

## Heurística do L0.5 (fallback DOCUMENTADO)

`critico = tipo=="FALHA_CRITICA"` OU palavras {divergencia, porta morta, oom,
corrompido, recusou conexao} ⇒ sugere `medir_cientista`;
senão palavras {licao, aprendizado, delta, insight, descoberta, transcricao,
sessao encerrou, evidencia} ⇒ `delta_aprendiz`;
senão `tipo=="NOTA_NOVA"` ⇒ `catalogar_bibliotecario`;
senão ⇒ `ignorar`. **A heurística NUNCA decide a rota** — é hint para o JEV e
classificador de registro.

## Prova (test_reactor.py — 67 checks, stdout real, exit 0)

Fixture: **8 eventos (2 FALHA_CRITICA, 3 deltaáveis, 1 catalogável, 2
ignoráveis)** + fakes determinísticos de JEV/RWKV/Needle, tudo em
`/tmp/opencode/vault-reactor-tdd` (zero toque em produção):

| ref | tipo | rota (decisão JEV) | prova |
|---|---|---|---|
| E001 | FALHA_CRITICA | medir_cientista | contador==1 no evento-resultado; **processado 1º** |
| E002 | FALHA_CRITICA | delta_aprendiz | nota-candidato no inbox; **processado 2º** |
| E003 | SESSAO_FIM | delta_aprendiz | nota-candidato R108 (fonte citada) |
| E004 | TRANSCRICAO_NOVA | delta_aprendiz | nota-candidato R108 |
| E005 | DELTA_BRUTO | delta_aprendiz | nota-candidato R108 |
| E006 | NOTA_NOVA | catalogar_bibliotecario | tags reais do catalogar.py: [render, local, pipeline, validacao] |
| E007 | HEARTBEAT | ignorar | acao=ignorado |
| E008 | WATCHER_REINDEX | ignorar | acao=ignorado |

Mais: checkpoint (3 rodadas), fail-closed JEV morto (fila preserva 100% byte a
byte + recuperação drena tudo), fallback heurística RWKV morto, agenda due
(duck + tolerante), --emit-fixture, Needle vivo (l0=needle8097+stdlib),
alinhamento ao órgão A (envelope sem path/ref válido; ilha crua no mesmo dir
não é consumida).

## Permissões

**Allow**: escrita APENAS em `skills/vault-reactor/data/` (state, alerts),
`<vault>/aprendizados/inbox/` (notas-candidato), `<spine-dir>` (resultados),
`/tmp` (fixtures) · POST localhost :9198/:9084/:8097 · subprocess somente-leitura
(catalogar.py, agenda.py due) · IMPORT duck-typed de vault-io-lock.

**Deny**: configs compartilhadas (opencode.jsonc, crontab, systemd, hooks) —
daemon NUNCA registrado automaticamente · reescrever tooling de outra skill ·
drop de evento (JEV offline ⇒ fila preserva) · inventar rota fora das 4 ·
rede externa.

## Limitações honestas

- 2 reactors concorrentes sobre o MESMO state file podem duplicar
  processamento entre commits (single-consumer por design; serialização
  multi-sessão de CONSUMO é trabalho futuro — a de ESCRITA é do órgão B).
- A ordenação de urgência usa o `tipo` FALHA_CRITICA (determinístico); a
  urgência que o JEV atribui fica REGISTRADA, não reordena.
- Contrato HTTP do Needle :8097 não documentado no vault ⇒ consulta sombra
  apenas; stdlib é o parse autoritativo até houver contrato pinado.
