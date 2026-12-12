# mecanica.md — security-audit-multiphase

## Fluxo de execução

1. **Recon** (`recon`): mapeia arquitetura, entradas, controles e trust boundaries; grava `architecture.md` e `coverage-ledger.json` canônico.
2. **Hunting** (`hunter`): consome unidades do ledger e emite candidatos estruturados; nunca valida o próprio candidato.
3. **Verificação** (`verifier`): agente fresco refuta candidatos; rejeitados entram como `rejected`, incompletos como `needs_validation`.
4. **Saída estruturada**: `findings.json` ordenado por fingerprint; validar com `mecanica.py findings`.
5. **Ledger**: validar com `mecanica.py ledger` após cada wave.
6. **Relatório final**: somente após validadores PASS; prosa derivada dos registros.

## CLI

```bash
python3 skills/security-audit-multiphase/mecanica.py findings <findings.json>
python3 skills/security-audit-multiphase/mecanica.py ledger <coverage-ledger.json>
```

Exit `0` = PASS; `1` = FAIL. Validadores rejeitam symlink, FIFO, UTF-8 inválido, depth >64, arrays >1000, strings com surrogate, traversal, campos proibidos por veredito e severidade maior que o impacto demonstrado.

## Invariantes

- Vereditos mutuamente exclusivos: `confirmed`, `needs_validation`, `rejected`.
- `needs_validation` exige `blockers` e `validation_plan`; nunca `severity`.
- `confirmed` exige trace, execution, remediation, severity e confidence.
- fingerprints únicos, lexicograficamente ordenados e estáveis por root cause.
- Execução local limitada: dummy data, scrub, sem rede externa, sem produção.
