---
name: rea-decompilacao-binaria
description: "Wrapper do CLI REA 6.4.0 p/ RE local de binários na Fase 1 Hefesto — gate alvo-local-apenas, saída GBNF tipada. Gatilhos: decompila binário, rea analyze, ELF local."
version: 1.0.0
category: decompilacao
tags: [rea, reversing, mcp, hefesto, quarteto, R85, R77, R29]
---

# REA — Decompiletação Binária (wrapper staged)

Fecha o GAP da absorção hefesto-leva2-15 (REA-absorcao.md F2): `hefesto-decompilacao`
é textual (read/grep) — binários não tinham pipeline. O REA 6.4.0 staged fornece
análise local com evidência obrigatória (E-xxx) e capabilities com efeitos declarados
(gabarito allow/deny auditável, R77).

## Quando usar

- Fase 1 do Hefesto (DECOMPILAÇÃO) sobre **binário/app local** (ELF, Electron/JS, APK, WASM, SQLite, firmware).
- "Que binário é esse?" / overview de artefato desconhecido sob `{{DATA_DISK}}`.
- Nunca para alvo remoto (URL) — o gate recusa antes de acordar o engine.

## Comandos (mecanica.py — stdlib pura, zero LLM no veredito)

```
mecanica.py capabilities          # lista operações disponíveis/indisponíveis ao vivo
mecanica.py analisar <alvo>       # gates -> rea analyze <alvo> -> evidência + veredito tipado
mecanica.py smoke                 # self-check: gbnf + gabarito + bin + capabilities reais
```

Saída SEMPRE 1 linha JSON: `{"exit_status":0|1|2|3,"comando":...,"ok":bool,"acao":...,"detalhes":[...]}`.
Auto-gate: a própria saída é validada contra `schema.gbnf` pelo compilador IMPORTADO de
`skills/h3-cost-gate` (R2) — violação => exit 3, nada solto na stdout.

## Gates fail-closed (invariantes)

1. **alvo-local-apenas**: esquema remoto (http/https/ftp/ssh) => `recusado_alvo_remoto`;
   fora de `{{DATA_DISK}}` => `recusado_fora_da_raiz`; inexistente => `recusado_alvo_ausente`.
2. **capabilities check antes**: bin staged ausente => recusa sem tocar o alvo.
3. **evidência bruta** salva como arquivo IRMÃO do alvo (`<alvo>.rea-analysis.txt`) —
   o JSON é só o veredito tipado; a análise completa mora no arquivo citado (R29).
4. **Proibições**: instalar Ghidra/IDA/Hopper; `npx rea-agents setup` global; upload do alvo.

## Provenance e reversibilidade

- Pacote: `rea-agents@6.4.0` (npm, MIT, integrity sha512-Vj1z…), `--ignore-scripts`,
  prefix isolado `modelos LLM/rea-agents/` (guardrail-llm-fitragem).
- MCP: `opencode.jsonc` → `mcp.rea` (stdio, `rea --mcp`), handshake real provado
  2026-10-13 (serverInfo rea 6.4.0, protocol 2024-11-05).
- Reversível: remover entry `mcp.rea` do opencode.jsonc (backup
  `/tmp/opencode/forge-rea-backup/`) + `rm -rf "modelos LLM/rea-agents"`.
- Engine executa código real no host: capabilities ao vivo declara efeitos por operação
  (`mutates_artifact`, `launches_process`, `may_access_network`, `may_write_filesystem`).

## Quarteto (R85/R91 — ignição)

`SKILL.md` + `gabarito.json` (allow/deny + casos falsificáveis) + `mecanica.py` +
`schema.gbnf`. Casos do gabarito: c1 URL recusada; c2 alvo ausente recusado;
c3 smoke exit 0.
