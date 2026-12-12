---
name: linha-de-defesa
description: "Linha de Defesa Multi-Formato 6 camadas blindada com quadriplice (."
version: 2.0.0
category: security
---

# Linha de Defesa Quadriplice

Skill helenizada que implementa a doutrina `constrained-decoding-doutrina.md v2.0` como recurso global.

**Uso**: `skill linha-de-defesa` para orquestração com defesa 6 camadas.

**GAP**: defesa 6 camadas com quadriplice não existia como skill única — agora global.

**Teste**: `python -m pytest skills/linha-de-defesa/tests -v` (A/B IQ4 vs IQ3, Δ<5%)


## Linha .mjs + .css (2026-09-28, ordem do dono) — a 5ª e 6ª camadas além do quarteto

O quarteto (`.md` + `.json` + `.py` + `.gbnf`) segue **obrigatório e fail-closed** para toda feature.
Quando a feature tem **superfície de cliente**, dois companheiros tornam-se obrigatórios — nunca
opcionais, nunca "depois vejo":

- **`.mjs` — LÓGICA E DADOS (lado cliente ou Node.js)**: orquestração de prompt → API (LLM local
  nas portas do harness ou nuvem); processamento de **streaming** token a token sem travar a interface;
  e manipulação de **contexto/histórico** (reter mensagens, reenviar ao modelo, coerência de estado).
  É o cérebro do cliente. ES Modules nativos (import/export) — sem bundler opaco, sem mock: importa o
  endpoint REAL.
- **`.css` — APRESENTAÇÃO E EXPERIÊNCIA**: componentização do chat (bolha do usuário à direita, resposta
  da IA à esquerda); indicadores de carregamento (skeleton/spinner de "pensando" — resposta de LLM
  demora); e formatação de markdown/código legível (fonte monoespaçada, fundo escuro, realce de sintaxe).

**Regra de honestidade estrutural (mesma doutrina do PE-9471MB em `aprimoro-imagem`)**: feature SEM
superfície de cliente declara `N/A` explicitamente no `.md`; feature COM superfície e sem `.mjs` ou
sem `.css` é **veredito negativo** — não se declara o que não existe.
**Prova de existência exigida**: o `.mjs` faz chamada real (endpoint do harness, log de request) e o
`.css` está carregado pelo artefato entregue (stylesheet órfão = reprovado, como o merge-LoRA no-op).
