---
name: makemore
description: "Gerador DETERMINISTICO de nomes/codenames por modelo bigrama caracter-level (hel."
origin: "helenizado:hefesto — absorção 2026-10-17 (GM packet 17/10); fontes: script do dono sha256 b648c758...cb90 + github.com/karpathy/makemore (MIT) + gist microgpt.py 8627fe00; asset nomes-en-1000 sha256 1632fb9e...c6d5"
category: skill-tecnica
mode: skill
metadata:
  version: 1.0.0
  date: 2026-10-17
  quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf + assets/)
  depends_on: "h3-cost-gate/mecanica.py (SOMENTE o mini-compilador GBNF, via importlib — R2, sem cópia)"
  motor: "nenhum LLM — 100% determinístico (stdlib pura)"
---

# makemore — gerador determinístico de nomes por bigrama (char-level)

**GAP R8 que justifica a forja** (evidência no gabarito.json): grep
`makemore|bigrama|bigram|markov` no catálogo de 170+ skills = ZERO geradores de
nomes. A skill `andrej-karpathy-skills` é OUTRA coisa (4 gates de code review).
JEV :9198 (edgejev-neural, 122 ms) opinou em sombra: rota `forjar_skill`
p=0.9476 (conf 0.7824); na pergunta de duplicação ficou moeda corrida
(0.5012×0.4988) — a evidência real contra duplicação é o grep determinístico.

## O que é (a proteína, não o original)

O makemore de Karpathy é "an autoregressive character-level language model" que
"takes one text file as input, where each line is assumed to be one training
thing, and generates more things like it". A parte atômica da série — o modelo
**bigrama** — é uma cadeia de Markov ordem-1:

1. **Tokenização**: caracteres; a sentinela `.` envolve cada palavra:
   `chs = ['.'] + list(w) + ['.']` — todo nome é um caminho `.`→`.` no grafo.
2. **Treino**: contagem de transições `count[ch1][ch2]` → MLE por estado
   (normalização local). O modelo É a tabela de transição.
3. **Geração**: amostragem autoregressiva até cair na sentinela final.
4. **Avaliação**: log-loss médio por bigrama (probabilidade média atribuída ao
   próximo caractere) — a métrica que permanece idêntica bigrama→transformer.

Escada do repo original (referência, NÃO absorvida — o repo completo exige
PyTorch): Bigram (lookup) → MLP (Bengio 2003) → CNN/WaveNet → RNN (Mikolov 2010)
→ LSTM (Graves 2014) → GRU (Cho 2014) → Transformer (Vaswani 2017). O gist
`microgpt.py` (8627fe00) é o átomo levado ao extremo: GPT completo treinável em
~200 linhas de Python puro ("This file is the complete algorithm. Everything else
is just efficiency."). Para a casa, o bigrama stdlib cobre o GAP (nomes/fixtures);
a escada fica como mapa pedagógico documentado.

## Uso

```bash
# 12 nomes inéditos, reproduzíveis (mesma seed = mesmos nomes):
python3 mecanica.py gerar --n 12 --seed 42
# corpus arbitrário (qualquer lista de palavras da casa, 1 por linha):
python3 mecanica.py gerar --n 30 --seed 7 --corpus /caminho/para/lista.txt
# estatísticas do modelo (log-loss no treino, bigramas, palavras):
python3 mecanica.py stats
# 4 selfs em fixture /tmp (determinismo, vocabulário, fail-closed, rebuild):
python3 mecanica.py smoke
```

Saída: **1 linha JSON** `{"exit_status":"ok","cmd":"gerar","corpus":"...",
"seed":42,"n":12,"palavras":1000,"bigramas_unicos":...,"log_loss_bits":...,
"nomes":["..."],"checks":[],"motivo":""}` — auto-gateada contra `schema.gbnf`.

Exit codes (fail-closed): `0` ok · `1` failed (corpus esgotou antes de n inéditos
— motivo nomeia) · `2` input inválido (stderr nomeia; SEM JSON) · `3` saída violou
o schema (bug do gate, nada é impresso) · `4` compilador GBNF indisponível
(drift em h3-cost-gate; nada é impresso).

## Decisões de design (R88 — refutação pré-execução)

Brainstorm A2A 17/10: **rodada parcial** — proposer :9088 ouviu e endossou
asset-1000/gerar+stats+smoke/CDF+bisect; refuters :9090/:9092/:9086 caíram em
cascata (3 REDFLAGS registradas, slots down) ⇒ refutação assumida internamente:

- **Determinismo** (E-005): o original sem seed é não-reprodutível — 2 runs
  medidos divergem. Inaceitável para fixtures → `random.Random(seed)` + **CDF
  inteiro** + `bisect` (zero floats na amostragem; a ordem `sorted()` dos destinos
  fixa o CDF e o resultado).
- **Rede**: o `urlopen` por execução é expurgado — corpus é SEMPRE arquivo local
  (asset embutido ou `--corpus`). Offline total.
- **Guard anti-loop**: `while True` nu → guard adaptativo `max(64,
  2*maior_palavra)` + teto `20n+64` tentativas; corpus degenerado devolve
  `failed` honesto, nunca hang.
- **Inéditos por default**: "makemore" = make MORE — nomes existentes no corpus
  (casefold) são descartados; o lote também não duplica.
- **Sentinela reservada**: palavra contendo `.` no corpus é REJEITADA (exit 2) —
  `'.'` é protocolo de início/fim, não dado.
- **Saída unificada** nos 3 subcomandos (todos os campos sempre presentes) — um
  único `root` no schema, auto-gate simples e total.

## Limitações honestas

- **Memória-0**: bigrama não sabe nada além do caractere anterior (é o piso
  pedagógico — "everything else is just efficiency" é sobre a ESCADA, não sobre
  o bigrama ser suficiente).
- **Log-loss é no TREINO** (MLE, sem smoothing): corpus held-out exige
  smoothing — fora de escopo, documentado.
- **Vocabulário fechado**: nomes gerados só contêm caracteres que ocorrem no
  corpus; qualidade/plausibilidade limitadas pela qualidade do corpus.
- **Asset 1000**: as 1000 primeiras linhas de names.txt são os nomes mais
  populares de 2018 (enviesamento DOCUMENTADO — bom p/ fixtures, não é amostra
  representativa). O corpus completo está a 1 curl de distância (URL+sha no
  gabarito.json).

## Aplicação universal (por que a casa precisa disto)

- **Fixtures de teste**: nomes de pessoas plausíveis e reproduzíveis para
  datasets/dumps de teste (seed fixa = mesmo dataset em qualquer máquina).
- **Codenames**: releases, branches, entidades de experimento (cada um com seed
  própria = nomes estáveis e auditáveis).
- **Síntese léxica de apoio**: treine com QUALQUER lista da casa (nomes de
  skills, termos do vault, nomes de arquivos) para gerar candidatos plausíveis
  de identificadores — suporte barato e offline a brainstorming de nomes.
- **Pedagogia char-level**: o átomo da escada Zero-to-Hero dentro do harness,
  com a métrica (log-loss) que permite COMPARAR futuros modelos da casa
  (MLP/RNN/Transformer) contra o piso bigrama no MESMO corpus.
