# Harness Architecture

Hybrid AI orchestration system for OpenCode.

## Serviços locais

### JEV Local :9198
Classificador de decisões tipadas (`choice`/`score`/`noul`), CPU-only
(onnxruntime int8, sem torch no venv), papel tálamo do conectoma.
Boot por `start-stack.sh`, vigiado pelo `stack-guard` (núcleo que nunca dorme),
stop por `stop-all-models.sh`.
Contrato: `POST /v1/decisions` → decisão + `confidence`; SLOs medidos em
2026-09-22: ~31 ms p95 (roteamento curto), ~176 ms server-side (batch triplo);
backend neural com fallback heurístico declarado (nunca silencioso).
Detalhe: `cerebro com IA/projetos/jev-local/` (`EVIDENCIA-PRODUCAO-2026-09-22.md`,
`INSERCAO-INTRINSECA.md`).
