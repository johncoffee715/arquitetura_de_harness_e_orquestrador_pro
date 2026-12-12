---
name: conectoma-vault
description: "Órgão F do pipeline mente-coletiva-vault — o CÉREBRO SINTÉTICO do próprio compor."
mode: skill
tags: "conectoma-vault, conectoma, orgao-f, mente-coletiva, spreading-activation, grafo, refutacao, recall-at-5, r85, r8, r29, quarteto, deterministico, zero-llm"
origin: "in-house:spec cerebro com IA/pipeline/2026-09-30-mente-coletiva-vault/SPEC-CEREBRO.md (órgão F, AUTORIZADO modo-autônomo) — braço (a) é o consultar.py do bibliotecário (R8: reusa o vivo, nunca duplica); pares CONTRADIZ vêm do sono-cognitivo (órgão E); compilador GBNF importado de h3-cost-gate (R2)"
metadata:
  category: observability
  version: 1.0.0
  date: 2026-10-01
  author: Gran-Mestre (executor-f4)
  motor: "zero-LLM — stdlib determinística (extrator + motor + refutação); baseline (a) é subprocess do consultar.py vivo"
---

# CONECTOMA-VAULT — Órgão F: o cérebro sintético do próprio comportamento

**Tese (dono, 2026-10-01, SPEC-CEREBRO.md):** sintetizamos UM cérebro a partir dos
nossos aprendizados, decisões, erros, falhas e acertos — com referência rastreável
ao escopo. Se a topologia proveniente do histórico **não** melhora o raciocínio
medido vs atalhos triviais (grep/lexical), **a tese morre NOS NÚMEROS**.

> ## ☠️ RESULTADO PUBLICADO (2026-10-01) — **TESE REFUTADA**
> SPREAD (c−a) = **−3.33pp** ≤ limiar +10pp ⇒ REFUTADA, registrada e arquivada
> (SPEC: "o conectoma é ornamento; registrar e arquivar"). Tabela completa em
> §Resultados. O experimento é o ponto da skill — e o ponto foi DESFEITO com
> evidência. Reexecutável: `python3 mecanica.py refutar` (~81s, baseline vivo).

## Construção (extrator stdlib, determinístico — rebuild 2× = byte-idêntico)

**Nós** = notas .md de `aprendizados/ + decisoes/ + wiki/ + regras/ + pipeline/`
(id = path relativo POSIX; sha256 por conteúdo em `sha_por_no`).

**Arestas tipadas** (pesos da SPEC) — resolução anti-invenção: wikilink/citação
resolve SÓ por path exato OU nome-único; ambíguo/ausente ⇒ **nenhuma aresta**:

| Tipo | Peso | Fonte determinística |
|---|---|---|
| REFERENCIA | 1.0 | `[[wikilink]]` e citação de path `*.md` (com diretório, bare ou sufixo de absoluto) |
| SUPERSEDES | 1.5 | frontmatter `supersedes:` (a nova domina a velha — recência R10) |
| CONTRADIZ | **−0.8** | pares do **sonho estruturado do órgão E** (`pending_review/sonho-*.md`, "### Par N — [[a]] × [[b]]") + frontmatter `contradiz:` — o extrator NUNCA decide contradição sozinho |
| COEVIDENCIA | 0.6 | mesmo (data, marcador `_gm-/_b3-/_b4-/doc-`) OU mesmo subdiretório de `pipeline/`; **grupo >32 membros = absorção em massa, NÃO sessão ⇒ capado (métrica `grupos_capados`), zero clique de 1,2M arestas** |
| VALIDA | 0.7 | nota com `\b(confirma|valida)\b` E referência resolvível a outra nota |

Snapshot: `cerebro-conectoma/YYYY-MM-DD.json` `{data, nodes, edges, sha_por_no,
metricas}` — sem relógio no corpo; listas ordenadas; ordem de dict fixa.

## Motor: espalhamento de ativação (zero LLM, <10s no corpus real)

1. **Sementes**: termos len>2, match lexical **substring — idêntico ao braço grep**
   (isola o que o GRAFO adiciona); termo no **nome do arquivo = 2 pontos**,
   no conteúdo = 1.
2. **BFS por níveis** (profundidade 2, decaimento 0.5^nível, fan-out teto 8 —
   vizinhos por |peso| desc): contribuição =
   `ativação_fonte × decaimento^nível × peso ÷ grau_total(fonte)` —
   **normalização por fan (efeito fan de Anderson)**: clusters densos
   *distribuem* energia, não amplificam.
3. **Inibição REAL (SPEC)**: CONTRADIZ (−0.8) **subtrai** ativação; nó com
   ativação ≤ 0 **não propaga** (fail-closed do motor).
4. **Redução por par**: vale a aresta de MAIOR |peso| (empate ⇒ tipo alfabético);
   braço topologia usa pesos=1 (CONTRADIZ deixa de inibir — é o contraste b×c).
5. Ranking final = ativação agregada desc, id como tiebreak. Determinístico.

## CLI (quarteto R85: SKILL.md · gabarito.json · mecanica.py · schema.gbnf)

```
python3 mecanica.py extrair [--data YYYY-MM-DD] [--saida PATH]  # snapshot + prova rebuild byte-idêntico
python3 mecanica.py query  "beco h3" [--modo tipado|topologia]  # espalhamento (corpus real: ~3,6s + 0,2s)
python3 mecanica.py refutar [--paralelo N] [--timeout S]        # O EXPERIMENTO (~81s c/ baseline vivo)
python3 mecanica.py selftest                                    # fixture mínima + GBNF
```

Self-gate R85: toda saída validada contra `schema.gbnf` (compilador IMPORTADO de
h3-cost-gate via importlib — R2, recurso único global); violação ⇒ exit 3, nada
de JSON solto. Telemetria: `CONECTOMA_SNAPSHOT` + `CONECTOMA_REFUTACAO` na
espinha (event-spine → vault-io-lock → append direto com aviso — duck-typed).

## O experimento de refutação (pré-registrado — o coração)

- **20 probes** derivados do corpus real (dias 27-30/set + tópicos vivos; as 9
  sugeridas no task packet incluídas), **3 alvos rotulados por evidência de
  conteúdo** (justificativa de 1 linha citando o texto real) — dataset
  commitado em `data/probes.json` para re-auditoria humana.
- **Braços**: (a) **grep lexical VIVO** — `consultar.py` via subprocess (é o
  que as sessões realmente usam: grep -ril + payloads Qdrant); (b) topologia
  só (pesos=1); (c) grafo tipado (o cérebro).
- **Métrica**: recall@5 = |top5 ∩ alvos|/3; SPREAD = (c−a) em pontos
  percentuais. **Limiar pré-registrado: SPREAD > +10pp ⇒ SUPORTADA; senão ⇒
  REFUTADA.** Baseline instável (>2 timeouts) ⇒ INCONCLUSIVO — nunca veredito furado.
- **Proibido**: ajustar o motor APÓS ver o placar (p-hacking = refutação fraudulenta).

## Resultados (medidos 2026-10-01 — publicados na íntegra)

### Grafo real extraído
| métrica | valor |
|---|---|
| nós | **2091** (aprendizados 299 · decisoes 78 · wiki 35 · regras 89 · pipeline 1590) |
| arestas | **2149** — REFERENCIA 1821 · COEVIDENCIA 268 · VALIDA 55 · CONTRADIZ 4 (os 4 pares do sonho do órgão E) · SUPERSEDES 1 |
| pares únicos / componentes / densidade | 2006 · 1145 · 0.000918 |
| grupos co-evidência / capados | 5 · 1 (o dir de 1569 arquivos absorvidos — zero clique) |
| determinismo | rebuild 2× **byte-idêntico** ✓ · duração extrair 7,3s (2 extrações) |

### Placar recall@5 (20 probes; erros_baseline = 0)
| braço | recall@5 médio |
|---|---|
| (a) grep vivo (consultar.py) | **0.500** |
| (b) topologia (pesos=1) | 0.483 |
| (c) grafo tipado (o cérebro) | 0.467 |

**SPREAD (c−a) = −3.33pp ≤ +10pp ⇒ ☠️ TESE REFUTADA** (evidência:
`data/refutacao-2026-10-01.json`; evento CONECTOMA_REFUTACAO na espinha).

| probe | a | b | c | | probe | a | b | c |
|---|---|---|---|---|---|---|---|---|
| beco h3 | 0.33 | **0.67** | **0.67** | | atenção fatiada divisível | 0.67 | 0.67 | **1.00** |
| thrash 35b | 0.67 | 0.67 | 0.67 | | gates pré-sampler lora | 0.33 | **0.67** | 0.33 |
| plan build | 0.00 | **0.33** | **0.33** | | canônico wan ti2v | **0.67** | 0.33 | 0.33 |
| glossário regrediu | **1.00** | **1.00** | 0.67 | | medir mudar restart | 0.33 | 0.33 | 0.33 |
| watcher lock | **0.33** | 0.00 | 0.00 | | r101 synclinks regras | 0.33 | **0.67** | **0.67** |
| crivo golden 121 | **0.67** | 0.33 | 0.33 | | supersedes recência | 0.67 | **1.00** | **1.00** |
| saving caveman | **0.33** | 0.00 | 0.00 | | kv q4 mtp orçamento | **0.67** | 0.33 | 0.33 |
| harness doctor | **0.67** | 0.00 | 0.00 | | colab fine-tuning render | 0.67 | 0.67 | 0.67 |
| q4_k_m h3 | 0.00 | **0.33** | **0.33** | | z-image turbo fotorreal | **1.00** | 0.67 | 0.67 |
| mente coletiva vault | 0.67 | 0.67 | 0.67 | | quarteto gbnf r85 | 0.00 | **0.33** | **0.33** |

### Leitura honesta (o que os números dizem — e o que NÃO dizem)
1. **A topologia ganha nos probes técnicos** (7 de 20: beco h3, plan build,
   q4_k_m h3, atenção fatiada, supersedes recência, r101, quarteto): o grafo
   puxa notas conectadas (SUPERSEDES beco-27↔reaberto; COEVIDENCIA dos lotes;
   REFERENCIA do hub) que o grep puro não alcança. **O conectoma NÃO é
   ornamento puro** — mas o agregado pré-registrado manda: ≤ +10pp ⇒ REFUTADA.
2. **Onde perde — palavra-comum** ("watcher lock", "saving caveman", "harness
   doctor"): clusters densos de repos absorvidos (1569 nós em `pipeline/`)
   amplificam ruído no espalhamento (ex.: LICENSING.md do repo caveman a 23.2
   com 15 vizinhos-semente) e o grep vence por seu tie-break de inteiros por
   path (ordena `aprendizados/` antes de `pipeline/`). Ruído léxico, não falha
   de topologia — mas o número é o número.
3. **Pesos tipados < topologia** (c 0.467 < b 0.483): a inibição CONTRADIZ
   (−0.8, conforme SPEC) derruba o próprio alvo quando a nota contraditória é
   relevante à query ("glossário regrediu", "gates pré-sampler lora" — o
   sonho par 3). Achado real: **inibir ≠ irrelevante**; contradição é evidência
   do MESMO tópico. Se o dono reviver a tese, o primeiro ajuste é documented:
   CONTRADIZ como aresta de *atenção* (|peso|) e não de *penalidade*.
4. **Granularidade do rótulo**: notas-hub (forja-ranking-do-dia) competem
   legitimamente com os alvos rotulados em probes densos — recall@5 com 3
   rótulos pune qualquer braço que devolve OUTRA nota relevante. Aplica-se
   igualmente aos 3 braços.

**Status**: veredito registrado e arquivado (SPEC §REFUTAÇÃO). Reabertura só
com motor novo + re-registro prévio de probes — nunca pós-hoc.

## Telemetria (espinha — órgão A)
`CONECTOMA_SNAPSHOT` (extrair: nós/arestas/data) e `CONECTOMA_REFUTACAO`
(spread_pp/veredito/n_probes) — duck-typed: event-spine → vault-io-lock →
append direto COM AVISO. Rota medida nesta forja: `event_spine` ✓.

## Prova viva (2026-10-01, forja)
26/26 testes reais (`tests/test_conectoma.py`): determinismo byte-idêntico;
REFERENCIA por wikilink/path/bare-único; VALIDA exige referência resolvida;
SUPERSEDES frontmatter; CONTRADIZ por frontmatter E sonho (órgão E);
COEVIDENCIA lote+pipeline-dir + grupo bulk capado; pesos exatos da SPEC;
decaimento por nível (0.075→0.005 com fan); inibição −0.4/−0.08 e nó inibido
que não propaga; teto de fan-out; zero-semente honesto; dataset 20×3 com
justificativa; GBNF compila + aceita envelope + REJEITA campo fantasma; CLI
extrair inteiro rc 0. Corridas reais no vault: snapshot
`cerebro-conectoma/2026-10-01.json` + experimento completo (81s, 0 erros de
baseline) + eventos na espinha.
%%llms-harness: fim%%

---

## [observability] precision-dial
