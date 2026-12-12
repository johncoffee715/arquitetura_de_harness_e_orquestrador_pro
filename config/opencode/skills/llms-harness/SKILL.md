---
name: llms-harness
description: "Bundle llms. Gatilhos: \\\"llms.txt\\\", \\\"llms-full.txt\\\", \\\"bundle do harness\\\", \\\"índice one-shot\\\"."
version: 1.0.0
date: 2026-09-30
origin: "FORJA R7 — decisoes/2026-09-30-forja-ranking-do-dia.md L35 (#7); doc-hermes-agent.md D2/DELTA 2 (padrão /llms.txt + /llms-full.txt, 'Generated fresh on every deploy'); R101 (índice vivo manual — o GAP)"
category: catalogo
mode: skill
tags: [llms-txt, bundle, onboarding, r76, r101, r75, r28, r85, determinismo, sha256]
metadata:
  quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
  depends_on: skills/h3-cost-gate (compilador GBNF, IMPORT R2)
---

# llms-harness — bundle llms.txt one-shot do harness

Fecha o GAP do ranking #7 (2026-09-30): o índice de skills era escrito à mão (R101)
e não havia bundle one-shot. Um subagente fresco respondia "quais skills cobrem X"
só com `ls` do filesystem; um LLM novo (onboarding R76) não recebia o catálogo
numa injeção só. O Hermes resolve isso com /llms.txt (curado, 1 linha/doc) e
/llms-full.txt (tudo concatenado) gerados a cada deploy — padrão publicamente
validado (doc-hermes-agent.md D2). Esta skill forja o equivalente da casa.

## O que o bundle carrega

| Variante | Conteúdo | Real (30/set) | Uso |
|---|---|---|---|
| `llms.txt` | 1 linha/skill: `[categoria] nome: description` + seção de regras com `--regras` | 82.824 B, 160 skills + 89 regras | injeção no roteamento/contexto de qualquer LLM |
| `llms-full.txt` | SKILL.md verbatim concatenados (+ corpos das regras com `--regras`) | 964.870 B | ingestão 1M-ctx (ingestor :9084), fine-tune, deep-read |

Ordenação: `(categoria, nome)` — R75 categoria > nome. Entradas do full delimitadas
por `%%llms-harness: skill <nome>%%` (colisão ZERO medida no corpus: `grep '^%%'`
em 160 SKILL.md e 89 regras = 0) — o selfcheck conta entradas sem heurística.

## Contrato de 4 peças

1. **build** — percorre `skills/*/SKILL.md` (n = ls real = 160): parser de
   frontmatter cobre TODAS as formas medidas (plain, quoted, block scalar `>`/`>-`,
   `metadata.category`, JSON legacy). Fallbacks honestos (fail-open): nome=dirname,
   descrição=1º heading, categoria=`sem-categoria` — a skill SEMPRE entra no
   bundle; o problema vira alerta, nunca buraco.
2. **build --regras** — inclui `cerebro com IA/regras/*.md` e CONTA-AS (89):
   1 linha/regra (stem + 1º heading H1) no curto, corpo verbatim no full.
3. **rebuild-by-sha** — cache no padrão `glossario.py`: manifesto
   `bundle-manifest.json` com `{path: sha256}` de TODAS as fontes; sem mudança ⇒
   `cache_hit` (não re-render). `--forcar` re-renderiza (prova de determinismo).
   Zero timestamps no bundle: o conteúdo só muda quando as fontes mudam.
4. **selfcheck** — TESTE FACTUAL (o contrato rejeita subagente simulado — teatro
   não prova cobertura): parseia o que foi escrito e exige N skills (n = ls real),
   34/34 do `opencode.jsonc` skills-block, 0 duplicadas, 5/5 conhecidas.

## Política de falha (R28)

- **fail-closed (exit 1)**: cobertura != ls real, duplicadas, skill do jsonc
  ausente, conhecida ausente, jsonc ilegível (NAO_VERIFICADO nunca passa cego),
  bundle ausente no `selfcheck`.
- **fail-open (alerta, exit 0)**: frontmatter quebrado (fallback honesto), name !=
  dirname, dir com peças de quarteto mas sem SKILL.md (`_template-feature` —
  invisível ao bundle E ao catálogo, R91), excede limite de injeção. **NUNCA trunca
  o bundle para caber**: truncar é mentir por omissão — `--limite-curto` /
  `--limite-full` são orçamentos REPORTADOS (`dentro_limite`), o consumidor decide.

## Uso

```bash
python3 mecanica.py build --regras          # canônico: gera llms.txt + llms-full.txt aqui
python3 mecanica.py build --regras --forcar # prova determinismo (sha igual ao anterior)
python3 mecanica.py selfcheck               # valida bundles existentes (read-only)
python3 mecanica.py build --max-desc 200 --saida-dir /tmp/x   # linha curta p/ contexto pequeno
# stdout: 1 JSON GBNF-tipado; exit 0=OK/OK_COM_ALERTAS, 1=FAIL, 2=uso, 3=schema (fail-closed)
```

Injeção em subagente fresco: cole o conteúdo de `llms.txt` (83 KB) no prompt de
sistema; para ingestão profunda, `llms-full.txt` no ingestor 1M-ctx (:9084).

## Teste EXATO do contrato (falsificável — ranking L35)

1. Rebuild determinístico sem mudanças ⇒ sha256 idêntico (2× `--forcar`; e a 3ª
   via sem `--forcar` ⇒ `cache_hit` com o MESMO sha).
2. Bundle cobre as 160 skills (1 linha cada) + 89 regras com `--regras`.
3. grep das 5 conhecidas (harness-doctor, comfy-truth, crivo-padrao,
   bibliotecario, gari) presente no llms.txt.

```bash
cd skills/llms-harness && python3 -m unittest discover -s tests -v   # 15 testes
```

Cobertura da suíte: parser (6 formas reais de frontmatter), cobertura N=ls,
corpos no full, determinismo 3 vias + invalidação de cache por mutação de fonte,
duplicada/jsonc-faltante/conhecida-ausente => FAIL, limite excedido => alerta
NÃO-FAIL, selfcheck standalone OK e sem-bundle FAIL, envelope 100% dentro do
schema.gbnf (compilador R2 importado), ASCII puro, e o teste de INTEGRAÇÃO REAL
(read-only: 160/160, 89 regras, 34/34 jsonc, 5/5 conhecidas, sha estável 2×).

## Ponte context-selector + R95

context-selector usa llms.txt como corpus BM25 (esta skill provê query);
onboarding R95 injeta llms.txt one-shot em vez de `ls skills/`; bundle novo
após qualquer forja (rebuild-by-sha).

```bash
python3 mecanica.py query "orcamento vram"          # top-5 default
python3 mecanica.py query "transcrever audio" --top 3
# stdout: {"comando":"query","veredito":"ok|vazio","query":...,"top":[{"nome","score","linha"}]}
# exit 0=ok/vazio, 3=llms.txt ausente ("rode build antes", fail-closed)
```

Contrato da ponte (POR CONTRATO, sem tocar context-selector): `llms.txt` é a
fonte; `query` é o motor — BM25 puro stdlib (k1=1.5, b=0.75,
IDF log((N-df+0.5)/(df+0.5)+1), minúsculo + split não-alnum, stopwords pt/en
mínimas hardcoded), corpus = SOMENTE skills (linhas `[regra]` filtradas),
escolha de interface = subcomando `query` + texto posicional (sem flag `--q`).
Query depois de novo build pode RE-ORDENAR o top = normal BOM (o corpus mudou;
a query nunca re-renderiza — sem bundle, recusa honesta exit 3).

## Registro (snippet de ignição)

```yaml
name: llms-harness
version: 1.0.0
category: catalogo
quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
depends_on: skills/h3-cost-gate (compilador GBNF, IMPORT R2)
output: llms.txt (curto) + llms-full.txt (corpos) + bundle-manifest.json (cache sha)
```

`gabarito.json` é funcional: as 5 conhecidas, os limites e as fontes do GAP carregam
FONTE por linha (drift-gate no padrão da casa).
%%llms-harness: fim%%

---

## [classifier] sentinel-micro-classifier
