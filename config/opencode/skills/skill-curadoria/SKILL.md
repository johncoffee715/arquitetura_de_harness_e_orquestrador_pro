---
name: skill-curadoria
description: "Tracking de uso de skill com curadoria de ciclo de vida (FORJA hefesto-mix 2026-."
version: 1.0.0
date: 2026-10-01
origin: "FORJA hefesto-mix-leva2 — /tmp/opencode/hefesto-mix-leva2/hermes-deep.json (delta 2026-10-01-hermes-ciclo-vida-skill-usage-tracking + gap_proposals[nova_skill=skill-curadoria]); fonte https://hermes-agent.nousresearch.com/docs/user-guide/features/curator (MIT)"
category: skill-tecnica
mode: skill
tags: [skill-tecnica, curadoria, usage-tracking, ciclo-vida, r85, r91, r2, r8]
metadata:
  quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
  depends_on: skills/h3-cost-gate (compilador GBNF, IMPORT)
---

# skill-curadoria — quem usa, quem dorme, quem vira proposta

Fecha o GAP declarado no hermes-deep.json: **ninguém no catálogo rastreia uso de
skill**. A suspeita do GM (fold da calibra-quarentena) foi refutada com objeto
diferente: acurácia de decisão × contagem de uso. O Hermes Curator fornece a
mecânica; esta skill a heleniza com as doutrinas da casa.

## O que faz (5 subcomandos, tudo determinístico)

| Subcomando | Ação | Escrita |
|---|---|---|
| `registrar EVENTO SKILL` (EVENTO ∈ `view\|use\|patch`) | incrementa contador + `last_used_at` (`use`/`patch` renovam; `view` não) | `.usage.json` atômico + ledger se transição |
| `listar` | tabela por skill (contadores, dias, state, pinned, bytes) | nenhuma (read-only) |
| `auditoria` (alias `scanner`) | aplica 14d→`stale`, 30d→`arquivo_proposto`, lista `pinned[]` e `carencia[]` | sidecar + ledger |
| `pin` / `unpin SKILL` | pinned **nunca** vira stale nem arquivo | sidecar + ledger |
| `arquivar SKILL` | **MARCA** `proposta-archive.md` no dir da skill | marca + sidecar + ledger |

Regras de curadoria (fonte: Hermes Curator, sem LLM):

1. **stale = ≥14 dias** desde o último `use`/`patch`; **arquivo = ≥30 dias**.
2. **pinned escapa** das duas transições (e `arquivar` em pinned recusa com `failed`).
3. **carencia**: `use_count == 0` nunca vai a stale/arquivo — ausência de evidência
   de uso não é prova de descartabilidade (floor do Hermes).
4. **NUNCA auto-delete**: `arquivar` escreve `proposta-archive.md` citando data,
   dias e limiar; apagar/mover a skill é decisão humana. O dir-alvo fica intacto.
5. **Ledger**: toda mutação de estado é linha JSONL append-only em
   `skill-curadoria/ledger.jsonl` (`{ts, skill, de, para, comando}`) — auditável,
   sem rewrite.

## Integridade do sidecar (30k round-trip)

`.usage.json` é escrito **tmp+rename no MESMO dir** (alvo nunca meio-escrito) e
o round-trip (serialize → load → serialize) nunca pode passar de **30000 bytes**;
se estourar, **trunca só o `historico`** (derruba a metade mais antiga, depois o
núcleo sem histórico) preservando contadores/estado/pinned/timestamps. Se nem o
núcleo couber ⇒ `failed`, nada escrito. Corrupção JSON lida ⇒ `failed`, nada
escrito (fail-closed).

## Uso

```bash
cd "skills/skill-curadoria"
python3 mecanica.py --help                          # imprime a ajuda (exit 0)
python3 mecanica.py registrar use minha-skill       # view|use|patch
python3 mecanica.py registrar use minha-skill --em 2026-09-16   # backdate (testes)
python3 mecanica.py listar                          # tabela por skill
python3 mecanica.py auditoria                       # 14d/30d/pinned/carencia + ledger
python3 mecanica.py pin minha-skill                 # congela no ciclo
python3 mecanica.py arquivar minha-skill            # MARCA proposta-archive.md
python3 mecanica.py selftest                        # 8 casos em fixture /tmp
# stdout: 1 linha JSON, PRIMEIRA chave exit_status; exit 0=ok 1=failed 2=uso 3=gbnf
# fixture: --skills-dir /tmp/... --ledger /tmp/... (testes NUNCA tocam skills reais)
```

## Teste EXATO do contrato (falsificável)

1. Fixture /tmp com skill `alpha`: `registrar use alpha --em <hoje-15d>` ×2 ⇒
   `listar` devolve `use=2`, `alpha ∈ stale[]`, `state=stale`, **exit 0**.
2. Skills `beta`/`gamma` com `use` de 35d atrás + `pin` ⇒ `auditoria` devolve
   `pinned=[beta,gamma]` e **nenhuma** em `stale[]`/`arquivo[]`.
3. `arquivar epsilon` (35d, sem pin) ⇒ `proposta-archive.md` marcado **e**
   `SKILL.md` + `.usage.json` intactos; `arquivar beta` (pinned) ⇒ `exit_status:
   failed`, beta sem marca.
4. `mecanica.py selftest` — os 8 casos acima + carencia + integridade 30k +
   skill-fantasma + self-gate GBNF, tudo em fixture `/tmp/sc-*` auto-limpada.

```bash
python3 mecanica.py selftest   # exit 0 = contrato verde; 1 = falha nomeada em erros[]
```

## Integração (sem dep nova)

- **sono-cognitivo** pode chamar `auditoria` no ciclo ocioso (pass de inatividade
  do Hermes encaixa no idle-gate já existente).
- **harness-doctor** continua dono da integridade do quarteto (R91); quem quiser
  cruzar "quem ignita × quem é usado" soma `listar` ao preflight — objetos
  distintos, sem fold.

## Registro (snippet de ignição)

```yaml
name: skill-curadoria
version: 1.0.0
category: skill-tecnica
quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
depends_on: skills/h3-cost-gate (compilador GBNF, IMPORT)
```

`gabarito.json` é funcional: os 3 casos canônicos (registro→15d stale, 2 pins não
stale, arquivar marca sem delete) são re-executados pelo `selftest` (TesteGabarito
implícito) e os limiares 14/30/30k carregam **fonte por linha** (hermes-deep.json) —
drift-gate no padrão da casa.
