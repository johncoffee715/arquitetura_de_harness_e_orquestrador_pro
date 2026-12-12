# JEV-MESH — Conceito (ontologia)

## O que é
A malha que usa o JEV como **estatística e probabilidade determinística**
entre os 8 componentes cognitivos (bibliotecario, secretario, aprendiz,
cientista, watchdog, gran-mestre, gari, roteador-hibrido). Apoio externo:
JEV é IA feita para decidir — entrada estruturada, saída estruturada, feita
para software (não para humano ler), rápida (ms) e feita para escala e lote.

## O que não é
- Não é oráculo (acurácia medida: roteamento 73%, injection 63%).
- Não é roteador de implementação (não chama skills, só mede).
- Não decide em sombra (decisao:null por construção).

## Princípios
1. **1 cabo × N lâminas**: um contrato HTTP, um template por necessidade.
2. **Sombra antes de decidir** (R103): todo template nasce em sombra; promoção
   exige amostras + acurácia + humano.
3. **Fallback nunca silencioso**: `backend` declara neural/heurístico/offline.
4. **Ativa e passiva**: inline (ms, no caminho) + varredura diária (lote).
5. **Substituição seletiva**: JEV substitui nós **pequenos e enumeráveis**
   (`gatea.route`, `custo.rota`, `secretario.intencao`, `watchdog.acao`,
   `estado.rag`, `estado.tool`, `estado.memoria`). Não substitui raciocínio
   longo, escrita final, refatoração, auditoria profunda ou decisão humana.

## Doutrina oficial de design de questions (absorvida 2026-09-25)

> **PROPOSTA doc-only** (W9-JEV-CLIENTE-DOUTRINA, R14): nada aqui altera
> `tooling/templates.json` hoje — mudar espaço de opções/criteria quebraria
> o golden (`jev-eval/golden.jsonl`) e invalidaria a calibração em sombra.
> Aplicar por template só via promoção R103 (golden re-rotulado + revisão
> humana). Fontes: skills oficiais MIT lidas na íntegra —
> `typesafe-ai/skills/skills/typesafe-ai/SKILL.md` (design de judgments),
> `jev-ai/jev-agent-skill/SKILL.md` + `README.md` (contrato hospedado),
> `typesafe-sdk-python/src/` (validação pré-POST, erros tipados, retry
> bornado) — e destilado `r14-transcricoes/src-github-round2.md`.

1. **1 decisão por pergunta**: cada question é um julgamento estreito e
   coerente; dimensões independentes viram perguntas separadas no MESMO
   request (rodam em paralelo, não veem a resposta uma da outra). Nunca
   fazer pergunta posterior depender de resposta anterior no mesmo request —
   se precisa de evidência encadeada, faça um segundo request.
2. **choice ≤255 opções com rota de fuga**: incluir `other`/
   `none-of-the-above` quando a incerteza é real — o modelo NÃO escolhe
   valor omitido do criteria (coverage check). Presença independente vira
   `noul` separado quando é útil sozinha.
3. **noul = P(sim)**: probabilidade de a afirmação ser verdadeira — NÃO é
   campo de confiança genérico. Noul ≈ 0.5 significa "sim e não igualmente
   prováveis", não "intensidade média". Confidence (choice/score) resume
   concentração da distribuição, não correção do workflow nem permissão
   para agir.
4. **score 2–10 níveis ordered probability-weighted**: criteria é lista
   ordenada de situações concretas que se sustentam sozinhas; o valor é a
   posição ponderada por probabilidade. Scores por-item comparáveis quando
   o rubric é o mesmo (ranking graduado).
5. **Estado mínimo sem PII**: `state` carrega só os fatos que a decisão
   precisa — sem segredos, credenciais de pagamento, dados pessoais
   irrelevantes. Campos nomeados JSON quando o contexto tem partes;
   paths aninhados com backticks (`ticket.messages[0].text`). Question ID
   é para o código, não vai ao modelo — o significado completo mora na
   pergunta.
6. **Log de auditoria**: question ID + model version + probabilidades +
   ação downstream tomada — nunca a API key. Thresholds e mapeamento de
   ação ficam num local pequeno e revisável do código.
7. **Re-avaliar templates/thresholds quando políticas mudam**: peso,
   display ou filtro não re-rodam inferência se evidência e significado
   não mudaram; política nova exige re-avaliação do template e do golden.
8. **Thresholds pelo custo FP/FN**: calibrar no dado real do domínio
   (Brier/ECE via `tooling/calibrate.py`), pesando o custo assimétrico de
   falso-positivo vs falso-negativo — nunca threshold universal inventado.
   Probabilidade e confiança são sinais para automação, não garantias.

**Cliente canônico** (W9): todo acesso à malha passa por
`tooling/jev_client.py` — `decide()` normalizado
`{"results", "latency_ms", "backend", "model"}`, `validate_questions()`
pré-POST (espelho bool do SDK oficial), erros tipados
`JevOfflineError`/`JevInvalidResponse`, máx 1 retry de transporte
(nunca loop realimentado), fail-closed sem inventar dado.
