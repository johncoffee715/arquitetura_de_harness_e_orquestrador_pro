---
name: gari
description: "Faxineiro do harness (rito OBRIGATÓRIO): ao detectar pergunta de fecho — 'posso reiniciar', 'ainda existem pendências', 'posso desligar' — executar mecanica.py --ignicao + snapshot + contrato integral ANTES de responder. Gatilhos: posso reiniciar, ainda existem pendencias, posso desligar, cade o gari, fecho de sessão."
mode: skill
tags: "gari, faxineiro, limpeza, pendencias, hefesto, R94, R97, R98, quarteto, biblioteca"
origin: helenizado:hefesto-gari-v1
metadata:
  category: methodology
  version: 1.0.4
  date: 2026-09-25
  author: Gran-Mestre
  motor: local-forge/proposer
---

# GARI — O Faxineiro do Harness

**Gatilho:** pergunta direta do user `posso reiniciar ou [ainda] existe[m] [alguma] pend[êe]ncia[s]` (variações) — notada como **referência direta ao requisito R99** — **E** veredito `Pode reiniciar — zero pendências.`
**Ação:** `Salvar → Armazenar → Limpar` para apagar a session com pérolas a salvo.

## Pipeline (fire-and-forget, fail-closed)
1. **Salvar:** flush Qdrant (WAL), `sync-llm-stack.py --check`, snapshot `decisoes/YYYY-MM-DD-sessao-encerrada.md` + `benchmarks/` + `biblioteca-canais.md`
2. **Armazenar:** entregar pérolas empíricas **quantitativas** (`t/s`, `prefill`, `KV KB/1k`, `VRAM/RAM`, `pesos`) **e qualitativas** (vereditos R28, lições, canais) à biblioteca (`vault/benchmarks/` + `decisoes/`)
3. **Limpar:** remover `patch_*.py`, `*.tmp`, `__pycache__` voláteis; **nunca** apagar vault/Qdrant/manifesto

## Motor
- **Categoria:** `proposer` (`local-forge/proposer` :9088, fallback `judge`)
- **Sampling:** temp 0.0 · top_k 1 · top_p 1.0 · max_tokens 256 — determinístico (R61 judge)
- **Refutação:** sem motor compatível → declara BLOQUEIO honesto (R96) — nunca inventa limpeza

## Invocação obrigatória (incidente 2026-09-16: motor ignorado)
Detectado o gatilho, o agente NÃO responde de cabeça: OBRIGATÓRIO executar
`python3 <skill-dir>/mecanica.py --ignicao` via bash e apresentar o JSON do motor
verbatim como corpo do veredito. Renderizar o contrato à mão sem rodar o motor =
**NAO_PASSOU** (invocação discricionária). O motor é o Gari; o agente é só o mensageiro.

## Regra de emissão (incidente 2026-09-16: veredito-only)
Emitir SÓ o `verdict` sem o contrato integral = **NAO_PASSOU categórico** ("veredito sem
corpo"). Toda resposta ao gatilho OBRIGATORIAMENTE contém o bloco `gari:` COMPLETO
(trigger + referencia_direta + verdict + saved + stored + cleaned + note), cada campo
com evidência fresca da sessão (comando rodado, não memória). Sem exceção, sem resumo.

## Entrega antes do veredito (incidente 2026-09-23: rito-sem-perolas, R109)
Rito sem snapshot do dia = rito incompleto. A ignição é fail-closed: sem
`decisoes/YYYY-MM-DD-sessao-encerrada.md`, exit 2 (blocked), sem contract.
Veredito sem pérolas da sessão = **NAO_PASSOU** (reincidência da família
veredito-only).

## Sombra JEV (W10-GARI-MESH, 2026-09-25)
O gari é **OBSERVADOR** da malha JEV (`:9198`): na ignição, `jev_sombra_sessao()`
consulta os 4 templates `gari.*` (`pearl_evidence`, `pearl_novelty`,
`pearl_reuso`, `sessao_podavel`) — todos `status: sombra`, promoção só via
R103 (n≥50 + top-1≥0.8/200 + ECE≤0.05 + revisão humana). Cada consulta
acumula 1 linha em `benchmarks/mesh-shadow.jsonl` (state truncado 200 — R63;
`gari.sessao_podavel` carrega o ground truth determinístico do R109 no campo
`label`). **Sombra nunca decide**: `jev_consulta()` é fail-closed (nunca
levanta; malha morta = `ok:false`, backend `offline`), e o verdict é
byte-idêntico com a malha viva ou morta — requisito nº 1.

## Output contract
```yaml
gari:
  trigger: "posso reiniciar ou [ainda] existe[m] [alguma] pend[êe]ncia[s]"
  referencia_direta: "R99"
  verdict: "Pode reiniciar — zero pendências."
  saved: [vault, qdrant, manifesto]
  stored: {quant: [...], qualit: [...]}
  cleaned: [tmp_files]
  note: "nota R34"
```

## Anti-padrões
- Emitir só o verdict sem saved/stored/cleaned/note (veredito sem corpo — NAO_PASSOU)
- Limpar antes de salvar
- Apagar vault/Qdrant/manifesto/start-stack.sh
- Mascarar pendência como zero
- Score sem evidência

## Protocolo Silver — pérolas NÃO vão direto ao gold (2026-09-28, wave-1 Hefesto)

- Pérola de sessão/task (quantitativa ou qualitativa) JAMAIS é escrita direto
  no vault curado: vira proposta — `harness/tooling/silver.py propor --target
  <rel> --operacao criar --source "gari:<sessao|task>" [--nota ... | --arquivo ...]`.
- A job-note proposta declara {produziu, falhou, recomenda} — o que o job
  entregou, o que quebrou (com evidência), e o que recomenda ao bibliotecário.
- Rito Silver: `propor` (gari) → `decidir` (humano — HITL) → `aplicar`
  (commit transacional `silver(apply): <id> → <target>`). O gari NUNCA decide
  nem aplica; a "liberação de pérolas" da seção R99 vira entrega À FILA
  `revisao/pendente/`, não ao gold.
- Idempotência E-7 protege o replay de sessão: re-propor job já aplicado →
  `IDEMPOTENTE <id>`, zero duplicação. Cheque `silver.py auditar` ANTES de
  gastar LLM em nova síntese.
- Limpeza de tmp/Qdrant/manifesto e o verdict R99 seguem como antes — só o
  destino da pérola muda de fila.
