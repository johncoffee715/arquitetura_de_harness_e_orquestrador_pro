---
name: gate-broken-path
description: "Gate de detecção de broken path em script EXECUTÁVEL."
version: 0.1.0-rc-sombra
category: gates
tags: [gate, preflight, broken-path, tri-estado, modo-sombra, git-history, controle-positivo, r85, r29]
---

# gate-broken-path — broken path em executável (MODO SOMBRA)

> **STATUS: RASCUNHO EM FORJA. Não é gate ainda.** Roda em **modo sombra**: emite veredito,
> **nunca bloqueia**. Promoção a bloqueante exige a janela de 4 semanas pré-registrada pelo
> Cientista (ver §6) — e o gate humano.

## 1. Por que existe (o bug real, medido)

Em 17/10/2026, 8 diretórios foram movidos de `modelos LLM/filtragem/` para a raiz canônica.
Dois `start-stack.sh` **executáveis** continuaram apontando para o path velho — e o dano
**se manifestou**: `:8083` (o slot do próprio GM) e `:9095` estavam **mortas** porque pediam
modelos que não existem em disco. `restart-stack.sh` pedia `Qwen3.5-35B-A3B-UD-IQ3_XXS.gguf`
quando o que existe é `Qwen_Qwen3.6-35B-A3B-IQ2_XXS.gguf` — divergência de versão.

Pior: `start-stack.sh` fazia `[ -x bin ] || { echo skip; return 0; }` — **fail-open**.
Subia **verde com serviço morto**, que é o pior estado possível (ninguém vê que o apoio não subiu).

## 2. A lição que define a arquitetura

**Booleano é a feature errada.** Medido no corpus real: 156 pendências brutas → **~6 acionáveis**
= **96% de ruído**. Um gate que apita 156 vezes treina o dono a ignorar o gate exatamente no dia
em que o TP real aparece — e FP confiante mata mais valor que bug silencioso (precedente medido
da casa: `calibra-quarentena`, golden-121, FPs com confiança 0,97 e acerto 0).

Por isso: **tri-estado + severidade + modo sombra**.

## 3. O tri-estado

| estado | definição | severidade |
|---|---|---|
| **ok** | alvo existe | — |
| **quebrado** | alvo não existe **E** a fonte é versionada no git (deixou rastro) | BLOCKER/WARN conforme §4 |
| **órfão** | alvo não existe **E** a fonte **nunca** foi versionada | INFO (pré-existente, não é regressão nossa) |

**O discriminador é o git history** — não mtime, não "é dentro de `state/`". Motivo medido:
`state/crivo-violetto/chain.py` aponta p/ `MiMo-V2.6*` que não existe, mas há log versionado de
load **corrupto** (335 de 346 tensors) em 13/out — ou seja, *deletado após rejeição*, e isso só o
git conta. E `bench-kv.sh` é **tracked E stale** — "tracked vs untracked" sozinho **não desambigua**;
a **recência** é o sinal afiado.

## 4. Severidade (BLOCKER exige evidência positiva)

- **BLOCKER** — fonte canônica + caller vivo + sem guard + **alvo morreu <14d no git**.
- **WARN** — canônico sem guard com alvo morto há muito; OU guardado com degradação silenciosa.
- **INFO** — o resto (órfão, archive, fixture, template-var).

**Incerto ⇒ WARN, nunca BLOCKER.** A sombra nunca bloqueia.

## 5. Controle positivo (o que impede o gate de mentir)

O gate tem que exibir `controle_positivo: {esperados, achados, ok}` — quantas referências
**conhecidas como válidas** a mesma busca achou. Sem isso, um gate que reporta zero pode estar
apenas cego (a busca não casa nem com o que existe). É o que matou o claim do Cientista hoje:
o `WRITE-READBACK GATE` **existia** em `daemon-v5.sh:45-47`, mas a busca por `readback` minúscula
não casava com `READBACK` maiúsculo → concluíram "não existe". **Erro de método, não de fato.**

## 6. Promoção (condições pré-registadas — Cientista, 17/10)

Modo sombra por **4 semanas**. Arquiva o gate se qualquer uma cair:
- (a) precision out-of-sample < 0,5
- (b) zero TP novo em 4 semanas
- (c) custo > 30s em 3 preflights seguidos

Custo medido hoje: **≈4,6 s** por varredura completa (walk 4,18 s · extract 0,22 s · classify
0,23 s), **cache quente** (cache frio = `sem_dados`). Orçamento: ≤10 s. Estouro ⇒
`scan_truncado: true` + árvore coberta — **nunca fingir cobertura total**.

## 7. Como usar

```bash
python3 mecanica.py scan                 # modo sombra (nunca bloqueia)
python3 mecanica.py scan --escopo amplo  # inclui archives (mais FP, mais TP)
python3 mecanica.py smoke                # 4 selfs em fixture /tmp
```

Saída: **1 linha JSON** tipada, auto-gateada contra `schema.gbnf` (violação ⇒ exit 3).

## 8. Limites declarados (não escondidos)

- **DOC não é coberto** — o escopo é executável. E a classe de bug também mora em markdown:
  `guardrail-llm-fitragem/SKILL.md:42` citava um dir pré-unificação que nunca existiu.
  Cobertura de doc é pendência conhecida (C6 do Cientista).
- **Extração por regex** — 156 é cota do extrator, não propriedade do mundo (C2).
- **Classificação in-sample** — regras e ground-truth do mesmo corpus; o número que decide é o
  out-of-sample da sombra (C3).
- **Morada = `harness-doctor`** é *sugestão*, não decisão (R17, C7).
- **`state/crivo-violetto/chain.py` e `state/fitragem-crivo/driver.py`** ficam de fora do escopo
  IN por serem estado de crivo — mas seus alvos mortos são reais e registrados.

## 9. Proveniência

Metabolizado por **Aprendiz** (4 deltas, dedupe limpo) + **Cientista** (hipótese pré-registrada +
medição) em 17/10/2026, sessão GM. Scaffold por GM (R43). Números citados vêm dos artefatos:
`cerebro com IA/aprendizados/2026-10-17-gate-broken-path-preflight-aprendiz.md`,
`cerebro com IA/cientista/2026-10-17-gate-broken-path-preflight-analise.md`,
`cerebro com IA/experimentos/2026-10-17-hipotese-gate-broken-path-preflight.md`.