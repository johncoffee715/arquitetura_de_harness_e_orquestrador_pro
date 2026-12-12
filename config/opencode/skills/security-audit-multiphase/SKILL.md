---
name: security-audit-multiphase
description: "Auditoria de segurança multi-fase com coverage-ledger determinístico."
mode: skill
tags: "seguranca, auditoria, multiagente, cobertura, vereditos, adversarial"
origin: "helenizado: cloudflare/security-audit-skill (MIT) — commit c1c8a8c1471069fb0e188eeaff69b8e8db6564a8"
metadata:
  category: security
  version: 1.0.0
  date: 2026-09-23
  license: "MIT — Copyright (c) 2025-2026 Cloudflare, Inc."
  source: "https://github.com/cloudflare/security-audit-skill"
  source_commit: "c1c8a8c1471069fb0e188eeaff69b8e8db6564a8"
  source_archive_sha256: "e6d1d05e69e7e1c5acb609d89af0461fc61300d7baba0138213f22deb9581d54"
  pipeline: "hefesto decompilar→autofagiar→helenizar→forjar (run-20260923-jev-hefesto-universal-01, W1-CLOUDFLARE)"
---

# Security Audit Multi-Phase

Encontra vulnerabilidades que violam uma fronteira de confiança REAL e devolve ao dono a
evidência de fonte, reprodução segura, prioridade e a menor correção efetiva. Workflow
defensivo, source-first: candidato sem principal afetado, recurso ou resultado de
segurança concreto NÃO é finding confirmado.

Helenizado de `cloudflare/security-audit-skill` (MIT) — essência transcrita (contratos,
invariantes, protocolo); implementação reescrita em Python stdlib. Zero cópia literal.

## Modos operacionais

- **Orientação**: perguntas de segurança, revisão focada, triagem — usa só as partes
  relevantes; NÃO cria artefatos nem roda o workflow completo.
- **Auditoria completa**: pedido explícito de auditar/pen-testar o codebase, revisão
  full/completa/end-to-end, ou pedido de relatório — roda as 6 fases e escreve os
  artefatos definidos. Na dúvida entre modos, pergunte ANTES de criar arquivos.

## Os 3 subagentes frescos (conceituais, nativos)

Papéis delegados a subagentes FRESCOS do mecanismo nativo de Task do harness — cada
invocação é uma janela nova, sem histórico da caçada. NENHUM arquivo de agent é criado;
os papéis vivem neste design e são testáveis via os contratos de saída.

| Papel | Função | Escreve | Nunca faz |
|---|---|---|---|
| `recon` | Mapear produto, principais, superfícies de entrada, controles e limites de execução local; retorna fatos com file:line | nada (retorna fatos) | executar código do alvo |
| `hunter` | Caçar invariantes de segurança por unidade de cobertura do ledger; retorna resultado estruturado | só no próprio scratch | validar o próprio achado |
| `verifier` | Refutar candidato de outrem (nunca o que ele caçou); re-verificar registros finais | só no próprio scratch | caçar novas superfícies |

**Independência adversarial é lei**: o agente que valida um finding nunca é o agente
que o encontrou. Replacement material (mudança de veredito, root cause, traço,
resultado ou severidade) exige um NOVO verifier fresco.

## Workflow de 6 fases

1. **Reconnaissance** — `recon` mapeia arquitetura, fronteiras de confiança, superfícies
   de entrada, evidência prévia e cobertura determinística em `architecture.md` +
   `coverage-ledger.json`.
2. **Coverage-led hunting** — `hunter`s recebem unidades do ledger (superfície ×
   fronteira × subsistema × classe de ataque); o pai registra checks; críticas de
   cobertura acham gaps; nenhuma unidade some silenciosamente — o que o orçamento não
   alcança vira `deferred` com motivo exato.
3. **Candidate validation** — todo candidato único vai a um `verifier` FRESCO que tenta
   REFUTÁ-LO da fonte e evidência local limitada.
4. **Structured output** — registros `confirmed`, `needs_validation` e `rejected` vão
   para `findings.json` e passam por `mecanica.py findings` (fail-closed).
5. **Independent record verification** — `verifier`s frescos verificam CADA registro
   final (inclusive needs_validation — handoff enganoso desperdiça tempo do dono).
6. **Target-neutral report** — `REPORT.md`, `FINDINGS-DETAIL.md`, `NEEDS-VALIDATION.md`
   derivados DOS registros (a prosa nunca muda veredito, severidade ou impacto).

O ledger é validado (`mecanica.py ledger`) após cada atualização do pai. Estado
terminal só há dois: (a) artefatos escritos + ambos validadores PASS, ou (b)
`run_status: incomplete` com motivo exato e gap declarado no relatório.

## Contratos de veredito (campos proibidos são lei)

| Veredito | Obriga | Proíbe |
|---|---|---|
| `confirmed` | root_cause, intended_behavior, conditions, execution (reprodução local limitada), remediation, severity, confidence; traço completo entrypoint→sink; overall ≤ impact | `claimed_root_cause`, `blockers`, `validation_plan`, `reason` |
| `needs_validation` | claimed_root_cause, traço, evidence, blockers (≥1), validation_plan (≥1 de local/deployment visível) | `severity`, `execution`, `remediation`, `reason`, `root_cause` |
| `rejected` | claimed_root_cause, traço, evidence, reason | `severity`, `execution`, `remediation`, `blockers`, `validation_plan`, `root_cause` |

- **Fingerprint estável**: `^[A-Za-z0-9][A-Za-z0-9._:/@+-]*$` — o MESMO para o mesmo root
  cause em todo estado; NUNCA contém line, wave, agent, severity ou verdict. Único no
  documento e ordenado lexicograficamente.
- **Trace**: multi-step começa `entrypoint`, termina `sink`, meio `propagation`;
  one-line é `entrypoint` ou `sink`.
- **Severity** só em confirmed; anchors: critical (execução de código/dados totais sem
  auth), high (derrota controle explícito com consequência real), medium (violação
  real de raio limitado), low (divulgação interna/mínimo ganho), informational.
- **needs_validation NÃO é** estacionamento de especulação: é hipótese source-grounded
  bloqueada por fato exato fora da fonte — SEM severidade.

## Coverage ledger determinístico

- Unidade = superfície × fronteira × subsistema × classe de ataque (+ lifecycle quando
  material). `coverage_id` derivado de `canonical_refs` (NFC → percent-encoding RFC
  3986 uppercase → join `::`) — sem slugs lossy; colisão de identidade canônica é ERRO,
  nunca fusão.
- **Append-only**: `attempts` arquiva estados terminais reabertos pela crítica com waves
  estritamente crescentes abaixo da wave viva; evidência arquivada nunca é copiada ao
  estado vivo.
- **Tabela de estados**: planned (null/limpo) · deferred/out_of_scope/not_applicable
  (null + motivo) · in_progress (owner + limpo) · blocked (owner + evidência parcial +
  blocker) · covered (owner + evidência + limpo) · candidate (owner + evidência +
  fingerprints). `reviewed_paths` é EXATAMENTE a união dos paths dos checks.
- Runs múltiplos são aditivos: registros anteriores carregam só com fonte inalterada e
  re-verificação atual; gaps anteriores são trabalho atual, nunca supressão.

## E-ids e evidência

E-id de um achado = fingerprint + âncoras `file:line` (evidência byte-compactada com
âncora local exata — nunca dump de conteúdo). Toda alegação central do relatório de
auditoria cita E-id rastreável à fonte.

## Execução segura (universal)

Inspeção de fonte é read-only. Código controlado pelo alvo (builds, testes, browsers,
fuzzers, fixtures) roda SÓ em sandbox OS-enforced: sem rede externa, ambiente vazio com
allowlist, alvo/toolchain read-only, escrita só no scratch, limites explícitos de
CPU/memória/processo/arquivo/tempo. Controle ausente ⇒ NÃO execute: registre o blocker
como needs_validation. Dados dummy sempre; nunca probe endpoint vivo, serviço
compartilhado, identidade real ou quota paga. O mínimo efeito observado encerra o check.

## Princípios nucleares

1. Exigir fronteira E resultado: principal de baixa confiança, entrada aceita, controle
   pretendido, fronteira cruzada, principal/recurso afetado, resultado observado.
2. Evidência local limitada: para no primeiro efeito mínimo; sem expansão de dano.
3. Visibilidade de fonte: controle de deploy ausente do repo não é assumido em NENHUM
   sentido — vira needs_validation com o fato exato.
4. Severidade separada de certeza: só confirmed tem severidade; overall ≤ impact.
5. Menor correção efetiva: invvariante + mudança mais estreita no último ponto de
   decisão confiável + teste de regressão. A auditoria DESCREVE fixes; não modifica fonte.
6. A defesa em profundidade ausente não é vulnerabilidade: se a camada A bloqueia, a
   camada B faltante é nota de hardening.

## Anti-padrões

1. Desvio de checklist apresentado como vulnerabilidade.
2. Conselho de defesa-em-profundidade sem violação alcançável.
3. Teste em ambiente vivo/compartilhado onde evidência local basta.
4. Adivinhar comportamento de deploy/proxy/browser/identidade ausente da fonte.
5. Autoria mesma-principal ou auto-impacto como resultado cross-boundary.
6. Reportar efeito de parser mais forte que o observado.
7. Resultado de hunter em prosa (não deduplicável, não verificável).
8. Atribuir severidade a needs_validation.
9. Escrever relatório antes da verificação independente (ou deixar prosa ≠ JSON).
10. Tratar uma passada como cobertura completa — runs repetidos acham ~2x.

## Validação determinística (fail-closed)

```sh
python3 <skill-dir>/mecanica.py findings <output>/findings.json
python3 <skill-dir>/mecanica.py ledger   <output>/coverage-ledger.json
```

Rejeita: symlink, FIFO/diretório/dispositivo (só regular file), >5 MiB, UTF-8 inválido,
lone surrogates (F-01), nesting >64, arrays >1000 itens, traversal, Windows device
names, controle/formato/DI em prosa, campos proibidos por veredito, overall > impact,
fingerprints duplicados/fora de ordem. Exit 0 = PASS; 1 = FAIL. Validator PASS prova
formato e consistência de ledger — NÃO prova que a auditoria achou tudo.

## Arquivos da skill

| Arquivo | Papel |
|---|---|
| `SKILL.md` | Este documento — workflow, contratos, princípios |
| `conceito.md` | Ontologia: vereditos, ledger, fingerprints, E-ids, estados |
| `gabarito.json` | Firewall R77 (allow/deny/sampling) |
| `mecanica.md` | Ignição: fases práticas, subagentes, CLI, TDD |
| `mecanica.py` | Validadores determinísticos (Python stdlib, zero deps) |
| `schema.gbnf` | Grammar estrita do registro do verifier (constrained decoding) |
| `fixtures/` | Golden (3 vereditos) + hostile (8 condições) para TDD |
