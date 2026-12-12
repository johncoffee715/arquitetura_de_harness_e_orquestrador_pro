---
name: guardrail-prompt-10k  # dir preservado; teto 5k desde 17/10
description: "Regra universal do dono (R110, 2026-10-09): o input prompt inicial NÃO passa de 10k caracteres. Gatilhos: input 10k, prompt muito grande, guardrail 10k, otimizar first shot."
version: 1.0.0
date: 2026-10-09
origin: "regra universal do dono — canonização PRÉ-autorizada por ordem expressa (packet hefesto 2026-10-09); forjado por Hefesto"
category: guardrail
mode: skill
tags: [guardrail, prompt, first-shot, r110, quarteto-r85, r28, r29]
metadata:
  quarteto: R85 (SKILL.md + mecanica.py + gabarito.json + schema.gbnf)
  regra: R110 — cerebro com IA/regras/r110-guardrail-universal-prompt-first-shot-5k-caracteres.md
  depends_on: skills/h3-cost-gate (compilador GBNF, IMPORT — R2 recurso único global)
---

# guardrail-prompt-10k — first shot ≤ 5k chars (R110)

## A regra (essência imutável — dono, 2026-10-09)

> "O input prompt inicial não deve passar de 5k [caracteres]. Sempre que passar,
> hefesto, bibliotecario, secretario, cientista, aprendiz e gari devem examinar,
> estudar, analisar, gerenciar, corrigir, intervir e otimizar as instruções de
> maneira que caibam dentro ou abaixo da margem de 5k — visando o
> aperfeiçoamento do first shot e maximizando o tempo investido entre input e
> output."

## O que a regra NÃO é (anti resumo cego)

O vício expurgado na autofagia desta skill: "estourou o teto, então corto texto
até caber". Isso destrói requisitos e degrada o first shot — é exatamente o
contrário da regra.

| Doutrina | Enunciado |
|---|---|
| Otimizar ≠ resumir | menos ruído, referências por path, pointers em vez de dumps — o REQUISITO permanece |
| Fail-safe do requisito | dúvida => manter (herdado do pre-compact-gate); requisito nunca descartado |
| Transparência obrigatória | o que foi comprimido é DECLARADO — omissão silenciosa = mentira = violação |
| Métrica é caracteres | len() determinístico, zero LLM no veredito; "5k" não é tokens nem palavras |
| Escopo | teto vale para o prompt INICIAL do usuário; packets/delegações seguem a mesma disciplina |
| Teto inclusivo | "não deve PASSAR de 5k" => 5.000 chars passam; 10.001 estoura |

## Protocolo de compressão assistida (8 passos)

`mecanica.py protocolo` devolve este checklist tipado; `medir` o anexa ao
veredito quando o teto estoura. Todos os passos são obrigatórios.

1. **extrair-requisitos** — extrair os requisitos-chave do input (o que é OBRIGATÓRIO, sem narrativa)
2. **citar-por-path** — trocar dumps por referências por path: pointer, não cópia (R2/R70)
3. **fatiar-sub-instrucoes** — fatiar em sub-instruções/packets com dono e entrega verificável
4. **declarar-comprimido** — declarar explicitamente o que foi comprimido (nunca omissão silenciosa)
5. **preservar-requisitos** — requisito nunca é descartado; dúvida => manter (anti resumo cego)
6. **medir-novamente** — re-medir e só fechar com veredito tipado chars ≤ 5.000
7. **rotear-corretores** — rotear aos 6 corretores: hefesto, bibliotecario, secretario, cientista, aprendiz, gari
8. **first-shot** — conferir o first shot: aperfeiçoar o primeiro disparo e maximizar o tempo investido entre input e output

## Os 6 corretores (papéis na otimização do input)

| Corretor | Verbo do dono | O que corrige no input |
|---|---|---|
| hefesto | examinar / intervir | estrutura: fatiar o input em packets forjáveis com entrega verificável |
| bibliotecario | estudar | referências: dump vira path do vault (catálogo primeiro, R8) |
| secretario | gerenciar | triagem: intenções extraídas e sub-instruções despachadas com dono |
| cientista | analisar | variável principal isolada (1 variável, critério declarado) |
| aprendiz | otimizar | requisitos-chave extraídos como deltas (R108) |
| gari | corrigir | ruído redundante expurgado SEM tocar requisitos |

## Uso

```bash
# medir um prompt salvo em arquivo (veredito tipado: chars/estourou/excedente/acao)
python3 mecanica.py medir prompt.md
# medir pela stdin
cat prompt.md | python3 mecanica.py medir -
# checklist tipado do protocolo (8 passos)
python3 mecanica.py protocolo
# auto-teste: fronteiras 9900/10000/10001/10100/50000 + stdin + exit2/exit3 + determinismo
python3 mecanica.py smoke
```

Saída: 1 linha JSON (`{"comando":"medir","ok":true,"chars":N,"teto":10000,
"estourou":B,"excedente":N,"acao":"dentro_do_teto|protocolo_compressao",...}`),
validada contra o próprio `schema.gbnf` antes de imprimir — violação => exit 3,
nada solto. Exit: 0 ok · 1 assert do smoke · 2 uso/fonte ausente · 3 contrato
violado ou compilador R2 indisponível (fail-closed).

## Verificação

```bash
python3 mecanica.py smoke                                # provas de fronteira em /tmp/opencode
python3 mecanica.py medir SKILL.md                       # meta-teste: esta skill cabe no próprio teto
python3 ../harness-doctor/mecanica.py --sem-portas --sem-comfyui   # quarteto R91 ignita
python3 ../bibliotecario/tooling/regras.py get R110      # a regra viva no setor de regras
```

## Gatilhos

"prompt 5k" · "first shot" · "input gigante" · "comprimir instruções" ·
"prompt estourou o teto" · "teto de input" · "R110" · "medir prompt".

## Pilar 2 — QUINTETO COGNITIVO (R111, 2026-10-09)

Cinco eloscognitive **no input do usuário E na saída do orquestrador**, disparados em paralelo
(`cadeia.py`, fail-open por elo — tela morta nunca bloqueia o prompt):

1. **RWKV7 :9084** classifica o input (intenção/tipo) antes de gastar tokens do orquestrador.
2. **JEV :9198** decide rota/urgência **em sombra** (propõe; R103) via cliente da casa (`jev-mesh/tooling/jev_client.py`, R2).
3. **Embedding :9094 + Qdrant :6333** acha blocos redundantes e **sugere com path** — nunca trunca sozinho.
4. **Needle 3 :9099 / Needle 2 :9091** engines L0 de tool-call: extração/validação JSON estrita
   (quando devolvem conteúdo; args placeholder são registrados como `util:false`, sem invenção).

```bash
python3 mecanica.py cadeia --lado entrada --arquivo prompt.txt   # ou --dry-run (sem rede)
```
Envelope 1 linha JSON, gate duplo: **GBNF compila no mini-compilador R2** (`schema-cadeia.gbnf`) +
**validador estrutural fail-closed** (campo/tipo/chave errados => exit 3, nada na stdout).
Telemetria por execução em `cerebro com IA/harness/cadeia-quinteto-telemetria.jsonl`
(chars, ms por elo, elos ausentes, redundância, decisão). Medido na casa: wall 1,78s com os
elos em paralelo (soma serial 3,8s); RWKV7 é o elo lento (1,6s) e devolve o gabarito quando o
endpoint ignora a grammar — o envelope marca `tipo: indeterminado` em vez de inventar rótulo.
