---
name: guardrail-llm-fitragem
description: "Regra global — LLM novos que ainda serão testados e benchmarkados devem permanec."
mode: skill
origin: helenizado:guardrail-llm-fitragem
metadata:
  category: guardrail
  version: "1.0"
  date: 2026-08-28
  source_hash: sha256:placeholder
  tags: llm, fitragem, stack-local, canonizacao, benchmark, guardrail
---

# Guardrail LLM Fitração

## Visão Geral

Regra global para gestão de ciclo de vida de LLMs novos no ecossistema.

## Regras

1. **Path de Fitração**: `{{WORKSPACE}}/modelos LLM/filtragem/  # path UNIFICADO canonico (era o dir com espacos; migrado 2026-10-10)`
2. **Path de Canonização**: `{{WORKSPACE}}/modelos LLM/`
3. **Critérios de Canonização**:
   - Benchmarks validados (t/s, VRAM, contexto)
   - GM-score ≥ 60 (R65)
   - Disjuntores OK (R65)
   - Testes TDD passando

## Fluxo

```
[LLM NOVO] → [filtragem/] → [Testes + Benchmarks] → [Canonização] → [stack local/]
                                              ↓
                                    [Rejeição] → [Arquivar]
```

## Verificação

```bash
# Listar LLMs em fitragem
ls {{DATA_DISK}}/Assistente\ Pessoal/modelos\ LLM/filtragem/

# Verificar se LLM está canonizado
ls {{DATA_DISK}}/Assistente\ Pessoal/modelos\ LLM/*.gguf
```