---
name: ponte-delta-skill
description: "Ponte delta-recorrente→skill (FORJA fecha delta 3 do doc-hermes-agent): delta que se repete em 3+ sessões vira skill helenizada. Gatilhos: delta recorrente, ponte delta, delta virar skill."
version: 1.0.0
tags: [pipeline, skills, delta, recorrencia, hefesto, HITL, gbnf, R85, R90, R108]
origin: forja — fecha o GAP delta 3 de cerebro com IA/aprendizados/2026-09-30_doc-hermes-agent.md + mecânica do Hermes (hermes-deep.json delta 2026-10-01-hermes-auto-criacao-de-skill-mecanica)
metadata:
  category: pipeline
  date: 2026-10-01
  author: Executor-F4 (hefesto-mix-forja-ponte-delta-skill)
  motor: stdlib pura (re/json/argparse/tempfile) + compilador GBNF Thompson-NFA importado de h3-cost-gate (R2)
---

# ponte-delta-skill — a ponte experiência→delta→skill que faltava

## O GAP (medido, não opinado)

O index `2026-09-30_doc-hermes-agent.md` registrou o **DELTA 3** como GAP aberto:
a casa faz experiência→delta→prosa (`aprendiz`), e o `hefesto` absorve artefato
EXTERNO — mas **ninguém transforma delta recorrente em skill**. "Falta a ponte…
experiência→delta→skill→uso." O doc profundo (`hermes-deep.json`, delta
`2026-10-01-hermes-auto-criacao-de-skill-mecanica`) trouxe a mecânica do Hermes
(3 gatilhos de criação + linter "lessons not logs" + `write_approval`) — e
confirmou que **o detector de recorrência é nosso**: o Hermes não tem.

## O que esta skill É (e o que NÃO é)

- **É**: um motor DETERMINÍSTICO (zero LLM, stdlib pura) que conta recorrência
  de assinatura de título nas duas fontes de experiência da casa e gera uma
  **proposal folder** com matéria-prima pronta para a `hefesto-forja`.
- **NÃO é**: um criador de skills. `aplicar` é **dummy** — delega ao humano/
  hefesto; nenhum byte é gravado em `skills/`. Nenhuma outra skill é editada.
- **NÃO é**: o gatilho por sessão do Hermes (workflow/dead-end/correção — G1-G3
  vivem no prompt do orquestrador); esta skill é o **4º gatilho, o de
  recorrência** (`recurrence-threshold=2`), único que o Hermes não cobre.

## Detecção de recorrência (assinatura do padrão)

1. **Fontes**: `cerebro com IA/pending_review/*.md` (fila R90, TODOS — fila é
   pequena) + `cerebro com IA/aprendizados/*.md` **recentes** (`--dias`, default
   60 — medido: 297 arquivos, 292 na janela de 60d, 5 julhos legítimos fora).
2. **Título**: frontmatter `titulo` → `assunto` → primeiro `# ` → stem do arquivo.
3. **Normalização** (regex do aceite): remove data-padrão `YYYY-MM-DD` →
   pontuação/`_` vira espaço → `lower` → colapsa espaços.
   `"Crivo painel duplo — 2026-09-30"` → `"crivo painel duplo"`.
4. **Distância** ("≤ 3x dist sem"): distância **simétrica** de conjuntos de
   tokens normalizados `len(a ^ b) ≤ 3` **E sobreposição ≥ 1 token**. A
   sobreposição é o antídoto de falsos positivos de 1 token: `{"sono"}` vs
   `{"relatorio"}` tem distância 2 mas nenhum token em comum → NÃO casa.
5. **Agrupamento**: ligação simples (union-find), determinístico; cluster com
   `ocorrências ≥ limiar` (default **2** = recurrence-threshold do Hermes) vira
   **candidato**. Assinatura do cluster = norma mais frequente (empate →
   lexicográfica).

## Linter "lessons, not logs" (advisory — avisa, NUNCA bloqueia)

Roda no corpo da matéria-prima em `propor`; códigos entram em `linter[]` no JSON
e no checklist da PROPOSTA.md:

| Código | Regra (Hermes: skill = lição, não log) |
|---|---|
| `incident_log_shape` | ≥3 menções `PR#`/`issue#`/`commit` — narrativa de incidente |
| `references_sprawl` | >60 referências distintas de arquivo |
| `corpo_grande` | corpo > 24000 chars (o SKILL.md proposto estouraria) |
| `sem_gatilho_operacional` | sem `gatilho|trigger|quando|procedimento|checklist|workflow` → não tem shape operacional |
| `cronica_com_datas` | ≥5 datas `YYYY-MM-DD` no corpo → diário/crônica, não regra |

## User-gate + write_approval (o caminho até skills/ é humano)

```
varrer  →  propor (proposal folder em pending_review/ponte-delta/<slug>/)
        →  HUMANO preenche aprovado_por/aprovado_em em proposta.json
        →  aplicar (DUMMY: delega a hefesto-forja, escreve ZERO bytes em skills/)
```

`aplicar` sem `aprovado_por` ⇒ **exit 2** `gate_humano_pendente`. Mesmo
aprovado, ele só imprime a ordem de delegação — a gravação em `skills/` é
competência da `hefesto-forja` com o humano no loop.

## Como usar

```bash
SKILL="programas de apoio/opencode/config/opencode/skills/ponte-delta-skill"

# 1. varrer (conta recorrências; saída tipada; exit 0 mesmo com candidatos)
python3 "$SKILL/mecanica.py" varrer [--limiar 2] [--dias 60] \
  [--pending DIR] [--aprendizados DIR]

# 2. propor (gera PROPOSTA.md + proposta.json; idempotente: ja_existia)
python3 "$SKILL/mecanica.py" propor --assinatura "como usar comfyui mcp" \
  [--saida DIR]   # default: pending_review/ponte-delta/

# 3. aplicar (DUMMY — exige write_approval; nunca grava em skills/)
python3 "$SKILL/mecanica.py" aplicar --proposta pending_review/ponte-delta/<slug>

# 4. auto-teste falsificável (fixture em /tmp; exit 0 = verde)
python3 "$SKILL/mecanica.py" smoke
```

Exit: **0** ok · **1** assert do smoke falhou · **2** uso/fonte ausente/
assinatura não encontrada/gate humano pendente · **3** violação do próprio
`schema.gbnf` (ou compilador R2 indisponível — fail-closed, nada solto na stdout).

## Evidência da forja (execução real, 2026-10-01)

- `smoke` **exit 0 — 26 asserts verdes**: fixture em `/tmp/opencode/`
  (2 entradas de título normalizado idêntico + 1 distinta + 1 antiga de 120d)
  → **exatamente 1 candidato** (`crivo painel duplo`, 2 ocorrências,
  `total_analisados=4` — o antigo de 120d foi filtrado), proposal gerada,
  idempotente (`proposta_ja_existia`), gate `exit 2` antes da aprovação e
  `dummy_delegado` depois, `skills/` nunca criado, varrer vazio → `[]` exit 0.
- **Vault real (read-only)**: `varrer` exit 0 → 307 registros
  (15 pending + 292 aprendizados na janela) → **5 candidatos** — pares EN/PT da
  mesma transcrição e o título duplicado `log` caem certos.
- **Barreira GBNF provada**: objeto com campo desconhecido →
  `campo_desconhecido:campo_ruim` → **exit 3**, nada impresso.
- `propor` real com `--saida /tmp` → pasta + template + advisory `corpo_grande`
  (transcrição inteira); `aplicar` → `gate_humano_pendente` exit 2.

## Limites conhecidos (honestidade — advisory é o único filtro depois do limiar)

- **Falso positivo de token curto compartilhado**: `FAN48618 D` vs `FUSB302 D`
  casa (dist 2, sobreposição `{"d"}`) — medido nos 5 candidatos reais. O gate
  humano é quem filtra; apertar o limiar eximiria pares EN/PT legítimos.
- `aprendizados` sem data no nome/frontmatter entra por **mtime** (fail-open na
  leitura; a contagem continua estrita).
- Títulos EN e PT do MESMO vídeo casam por igualdade de título — é recorrência
  real (mesma lição 2×), mas a matéria-prima pode ser o mesmo conteúdo traduzido;
  o humano decide se vira 1 skill.

## Gatilhos

"delta apareceu de novo", "recorrência vira skill", "fecha o learning loop
experiência→delta→skill", "delta-recorrente→hefesto-forja", "ponte-delta",
"lessons not logs", "recurrence-threshold", "proposal folder de skill",
"candidato a skill a partir dos aprendizados", "pending_review tem o padrão
de novo", "2 ocorrências do mesmo título", "linter de diário vs lição".
