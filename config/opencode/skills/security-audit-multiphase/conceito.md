# conceito.md — security-audit-multiphase

setor: skill
tipo: ontologia
data: 2026-09-23
provenance: helenizado de cloudflare/security-audit-skill (MIT, commit c1c8a8c1)

## Ontologia dos vereditos

Três estados TERMINAIS de um candidato, com contratos mutuamente exclusivos. O
validador (`mecanica.py`) rejeita qualquer campo do contrato vizinho — veredito é
tipo, não rótulo:

- **confirmed** — vulnerabilidade source-grounded INDEPENDENTEMENTE demonstrada:
  traço completo (entrypoint→propagation→sink), evidência com âncora file:line,
  condições, reprodução local limitada (execution), remediation com menor fix,
  severity (likelihood × impact, overall ≤ impact), confidence. Proíbe:
  claimed_root_cause, blockers, validation_plan, reason.
- **needs_validation** — hipótese de fronteira source-grounded BLOQUEADA por fato
  exato fora da fonte (deploy, proxy, identidade, runtime): claimed_root_cause,
  traço, evidência, blockers ≥1, validation_plan (≥1 de local/deployment visível).
  Proíbe: severity, execution, remediation, reason, root_cause. NUNCA é
  estacionamento de especulação.
- **rejected** — candidato REFUTADO na validação (fonte, comportamento local,
  controle visível, impacto inexistente ou pré-requisito impossível): claimed_root_cause,
  traço, evidência, reason. Proíbe: severity, execution, remediation, blockers,
  validation_plan, root_cause. Retido para runs futuros não repetirem a alegação.

## Fingerprint (E-id estável)

`^[A-Za-z0-9][A-Za-z0-9._:/@+-]*$` — derivado da FONTE (root cause), idêntico em todo
estado do candidato. Proibido conter line, wave, agent, severity ou verdict. Único no
documento; ordenação lexicográfica obrigatória. Um root cause com várias entradas =
UM fingerprint; controles independentes = fingerprints separados. E-id de relatório =
fingerprint + âncoras file:line (evidência byte-compactada, nunca dump).

## Coverage ledger determinístico

O ledger É a alegação de cobertura — resumo de arquitetura ou contagem de agentes não
são evidência. Unidade = combinação material de superfície × fronteira × subsistema ×
classe de ataque (+ lifecycle quando material).

- **canonical_refs**: referência estável derivada da fonte (path de entrada + escopo
  exportado, rota/identidade definida em fonte, controle que define fronteira, bloco
  de classe de ataque `FILE.md#Nome exato`). Requisitos: NFC, scalars válidos, sem
  controle/formato/DI, sem whitespace nas bordas, conteúdo visível.
- **coverage_id**: refs codificadas em percent-encoding RFC 3986 (uppercase %HH sobre
  bytes UTF-8; literais só `A-Za-z0-9-._~`), unidas por `::` (+ `::lifecycle` quando
  presente). Sem slugs lossy: `route name` ≠ `route-name`. Colisão canônica (mesma
  tupla semântica com refs diferentes) é ERRO — nunca fusão ou overwrite silencioso.
- **Tabela de estados** (invariantes exatas, validadas):
  - `planned`: agent null; reviewed_paths/local_checks/result_fingerprints/unresolved vazios.
  - `not_applicable`/`out_of_scope`/`deferred`: agent null; evidência vazia; unresolved ≥1 motivo.
  - `in_progress`: owner canônico; evidência viva vazia.
  - `blocked`: owner; paths+checks parciais; fingerprints vazios; blocker não vazio.
  - `covered`: owner; paths+checks não vazios; fingerprints e unresolved vazios.
  - `candidate`: owner; paths+checks não vazios; fingerprints ≥1; unresolved opcional.
- **Append-only**: `attempts` arquiva estados terminais reabertos pela crítica —
  wave estritamente crescente e SEMPRE abaixo da wave viva; status arquivado ∈
  {covered, candidate, blocked}; owner, checks, artifacts e reason de reatribuição
  preservados. Evidência arquivada NUNCA é copiada ao estado vivo.
- **Ownership**: cada check tem o PRÓPRIO agent_id canônico
  (`^[a-z0-9][a-z0-9_-]{0,63}$`, nunca Windows device) e reviewed_paths não vazios;
  `reviewed_paths` da unidade = união EXATA dos checks. Check `source` → artifact
  null; check `local` → arquivo promovido pelo pai sob `agents/<owner>/artifacts/`.
  Scratch, arquivo de output-raiz, symlink e artefato de outro owner NÃO são evidência.

## Aditividade entre runs

Ledger/findings anteriores são INPUT de prioridade, nunca chave de supressão:
confirmed carrega só com fonte inalterada + re-verificação atual (vira unidade
`planned` com owner = verifier); needs_validation/deferred/blocked/out_of_scope e
fonte-alterada são trabalho atual; rejected suprime só a alegação exata unchanged —
nunca a cobertura da unidade. Run scoped/quick declara-se PARCIAL.

## Orçamento e criticidade de cobertura

Reservas ANTES de caçar: recon baseline, crítica pós-wave, crítica final-limpa e
verifiers. Orçamento que não cobre reservas = nenhum hunter lança + `deferred` com
motivo exato (`budget_cannot_reserve_critics_and_validation`). Candidato não
validado NÃO entra em findings.json em veredito nenhum — vira `incomplete` com
fingerprints listados.

## Severidade (só confirmed)

critical = exec de código/acesso total sem auth; high = derrota controle explícito com
consequência real; medium = violação real de raio limitado; low = divulgação interna
ou ganho mínimo; informational = observação confirmada de impacto mínimo. Discriminador
high/medium: derrota COMPLETA um controle explícito para ação com dano concreto, ou
apenas enfraquece? Sem dano enunciável, severidade é menor do que parece.

## Fail-closed (validadores)

Barreira física antes do parse: O_NOFOLLOW|O_NONBLOCK (symlink = erro), regular file
único (FIFO/dir/device = erro), ≤5 MiB com re-contagem na leitura (crescimento durante
read = erro), UTF-8 estrito, preflight textual com pilha estrita (depth ≤64, ≤1000
itens/array, ≤1000 campos/objeto, ≤500k values, truncamento/string aberta/container
desbalanceado = erro). Pós-parse: TODA string sem lone surrogates (correção F-01 do
original), paths repository-relative (sem absolutos/traversal/backslash/drive/~/
espaço-final/device), prosa com caractere visível (Cc/Cf/DI/whitespace-only rejeitado),
campos proibidos por veredito, overall ≤ impact, erros com cap 100 e escape de
controle. Validador PASS = formato + consistência; nunca prova cobertura total.

## GAP vs catálogo (R8)

`security-review` = scanner single-pass sem ledger/vereditos tipados/verificação
independente; `sentinel-guard-security` = guard de acesso específico (não workflow);
`security-methodology` = guia de padrões sem executores. O GAP real — workflow
multiagente com cobertura contável, contratos estritos por veredito e validadores
fail-closed do artefato — é preenchido SOMENTE por esta skill.
