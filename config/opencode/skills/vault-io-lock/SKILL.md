---
name: vault-io-lock
description: "Coerência super-I/O multi-sessão do vault (FORJA ÓRGÃO B."
version: 1.0.0
date: 2026-09-30
origin: "FORJA ÓRGÃO B — cerebro com IA/pipeline/2026-09-30-mente-coletiva-vault/SPEC.md §B L26-29 + gap-map.md §2 L64-69/§3 GAP-GRAVE #1 L83 (tudo medido, zero suposição)"
category: guardrail
mode: skill
tags: [vault, io, flock, super-io, lost-update, two-phase, dedupe, r2, r8, r28, r29, r85, r91]
metadata:
  quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
  mecanica_real: vault_lock.py (task packet) — mecanica.py é shim reexport (R91 exige o nome)
  depends_on: skills/h3-cost-gate (compilador GBNF, IMPORT), skills/event-spine (duck-typed, OPCIONAL)
---

# vault-io-lock — o "como se fosse uma só" (ÓRGÃO B)

SPEC §B: "sessões concorrentes NUNCA corrompem — escritas entram em fila,
seqüencializadas por chave, com deduplicação por hash de conteúdo. Leitura sempre
livre." O gap-map mediu 0 flock no cluster inteiro e o lost-update da agenda.py
(L66-69) — esta skill é a correção sistêmica: UM mecanismo, todos os escritores.

## Como funciona (mecânica, stdlib pura — SPEC inv.3)

| Contrato | Mecânica |
|---|---|
| Fila por alvo | `flock(LOCK_EX)` em `<lockroot>/.locks/<sha1-do-path>.lock`; lockroot = `$VAULT_ROOT` \| ancestral `cerebro com IA` (**=> `<vault>/.locks` exato da SPEC**) \| dir do alvo (contenção p/ alvos fora do vault, ex.: agenda.json do secretario). Alvos distintos = locks distintos = **paralelizam**. flock morre com o processo — stale-lock é impossível por construção |
| Two-phase | `declarar(alvo, bytes)` grava run marker (`.locks/runs/<run_id>.json` com pid) + tmp dotfile JUNTO do alvo (mesmo filesystem) → `commitir` faz `os.replace` atômico (+fsync) \| `abortar` recolhe sem tocar no alvo. Crash entre fases => tmp órfão varrido na próxima aquisição por pid-morto (sweep sob lock) |
| Dedupe conteúdo | sha256 do payload == sha256 do alvo ATUAL => `dup:true`, 0 commits, decisão LOGADA. Só o conteúdo atual decide — re-commit tardio de conteúdo antigo NUNCA é engolido |
| Anexo JSONL | `anexar_linha`: read-merge-write inteiro DENTRO de 1 hold do lock + dedupe por linha canônica (`sort_keys`) — 2 sessões emitindo o MESMO evento = 1 linha. Custo O(tamanho do arquivo), documentado |
| event-spine | IMPORT duck-typed (`anexar`/`emitir_evento`/...): existe => delega ENVOLVENDO no lock do destino do dia + dedupe (órgão A emite, órgão B garante a coerência); ausente => fallback local. Exceção da spine PROPAGA — nunca dupla rota |
| Auto-gate | Saída do CLI validada contra schema.gbnf (compilador IMPORTADO de h3-cost-gate, R2). Compilador ausente => degradação AVISADA no stderr (o lock NUNCA deixa de escrever por causa do gate). Bug no próprio schema => exit 3, nada impresso |

Re-entrância: mesma thread re-entra sem deadlock (refcount), threads da mesma
sessão serializam (RLock), processos serializam (flock). `list`/`due` da agenda,
consultas e leituras NUNCA passam pelo lock — leitura é sempre livre.

## Uso

```bash
# escrita serializada + atômica + dedupe (conteúdo vem de arquivo; '-' = stdin)
python3 vault_lock.py escrever <alvo> <arquivo-conteudo>
# {"acao":"vault_escrever","alvo":"...","run_id":"...","sha256":"...","bytes":N,
#  "dup":false,"commits":1,"exit_status":"ok"}

# evento: spine se existir (duck-typed) | --alvo EXPLÍCITO => rota local do órgão B
python3 vault_lock.py evento '{"ts":"...","origem":"...","tipo":"..."}' [--alvo f.jsonl]
# {"acao":"vault_evento","alvo":"...","rota":"fallback_local","run_id":"...",
#  "anexos":1,"dup":false,"linhas":N,"exit_status":"ok"}
```

Em Python: `import vault_lock as vl` → `vl.escrita_trancada(alvo)` (context manager),
`vl.escrever_bytes`, `vl.anexar_linha`, `vl.declarar/commitir/abortar` (two-phase),
`vl.emitir_evento`. Exit codes: 0 ok · 1 operacional · 2 uso inválido · 3 self-gate.

## Emenda cirúrgica AUTORIZADA (o bug real do gap-map L66-69)

`secretario/tooling/agenda.py`: `add`/`done` agora passam por `_mutar()` — o
read-modify-write do agenda.json inteiro dentro do lock por alvo (+ `_salvar`
tmp+rename atômico). Compat: skill ausente => fallback in-process (threading.RLock).
`list`/`due` intocados (leitura livre). Prova: 2 processos reais concorrentes => 0
itens perdidos (tests TesteEmendaAgenda; antes, um `_salvar()` atropelava o outro).

## Teste EXATO do contrato (falsificável — SPEC "Teste falsificável do todo")

1. **40/0**: 2 processos bash & reais × 20 eventos no MESMO alvo ⇒ **40 linhas
   JSON válidas, 0 corrompidas/misturadas, 40 refs únicas**.
2. **Dedupe**: escrita idêntica 2× ⇒ **1 commit real + `dup:true` na 2ª** (ledger
   registra commit + dedupe).

```bash
cd skills/vault-io-lock && python3 -m unittest discover -s tests -v   # 18 testes
```

Cobertura além dos 2 casos canônicos: lock por alvo (alvos distintos paralelizam),
lockroot do vault por ancestral, leitura livre sob lock de escrita, abort intacto,
commit atômico, sweep de tmps órfãos por pid-morto, re-entrância sem deadlock,
dedupe de linha 2×, spine duck-typed (stub delega + rota local com --alvo), agenda
2-processos (lost-update morto) + fallback in-process, auto-gate GBNF em TODAS as
saídas do CLI (ok/dup/erro) e exit codes do contrato.

## Registro (snippet de ignição)

```yaml
name: vault-io-lock
version: 1.0.0
category: guardrail
quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
mecanica_real: vault_lock.py (task packet ÓRGÃO B); mecanica.py = shim reexport
depends_on: skills/h3-cost-gate (compilador GBNF, IMPORT), skills/event-spine (duck-typed, opcional)
proibido: mutar configs compartilhadas; escrever fora do lock; dupla rota spine+local
```
%%llms-harness: fim%%

---

## [methodology] a2a-brainstorm
