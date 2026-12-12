---
name: harness-kronjob-guardrail
description: "Global guardrail specification for 10-element architecture (1x VRAM, 8x CPU."
mode: skill
tags: "kronjob, talamos, guardrail, arquitetura, 10-elementos, roteamento, intencao"
origin: "hefesto: HARNESS KRONJOB GLOBAL GUARDRAIL.py (sha256 054754c86bacfcf0f6c595cec297856cfa6933f17ce53559b87202c5ddd5c5bd)"
metadata:
  category: guardrail
  version: 1.0.0
  date: 2026-08-27
  author: Gran-Mestre
  source_file: "tranqueiras/autofagia e helenizaçao/HARNESS KRONJOB GLOBAL GUARDRAIL.py"
  source_sha256: "054754c86bacfcf0f6c595cec297856cfa6933f17ce53559b87202c5ddd5c5bd"
  pipeline: DECOMPILAÇÃO → AUTOFAGIA → HELENIZAÇÃO → FORJA
  panteao_score: 96.625
  status: OLYMPIAN_PERFECTION
---

# HARNESS KRONJOB GUARDRAIL — Skill Helenizada v1.0.0

Pipeline de guardrail para arquitetura 10-elementos (1x VRAM + 8x CPU + 1x C-LIB).
Origem: HARNESS KRONJOB GLOBAL GUARDRAIL.py — helenizado via HEFESTO v1.0.0.

## Arquitetura 10-Elementos

```
┌─────────────────────────────────────────────────────────────────┐
│                    HARNESS KRONJOB GUARDRAIL                    │
├─────────────────────────────────────────────────────────────────┤
│  [ENTRADA] ──→ [TÁLAMOS FILTER] ──→ [PROTECTED CORE]          │
│                    (CPU slot)              (VRAM slot)          │
├─────────────────────────────────────────────────────────────────┤
│  TÁLAMOS (CPU): intent pre-classification (108 t/s)            │
│  PROTECTED CORE: 4 modelos (ORCHESTRATOR, DEEP_REASONING,      │
│                  REFUTATION, PLANNER)                          │
│  C-LIB: libneedle.a native (L0 micro-router)                   │
└─────────────────────────────────────────────────────────────────┘
```

## Componentes

### 1. Tálamos Filter (CPU Slot Rápido)

Pré-filtro via slot CPU de alta velocidade (qwen3.5-0.8b @108 t/s) para:
- Classificar intent (PRIMITIVE_HELLO, NEEDLE_SEARCH, RAG, etc.)
- Destilar contexto (suco condensado)
- Roteamento inteligente antes do dispatch para VRAM

### 2. Protected Core (mapa REAL de portas — fonte: `/proc/<pid>/cmdline` medido 17-18/10/2026, CONTEXT.md [fat-inquilinos])

| Porta | Role | Modelo | Device (medido) | Função |
|-------|------|--------|-----------------|--------|
| :8083 | ORCHESTRATOR | Qwen_Qwen3.6-35B-A3B-IQ2_XXS | **CPU** (-ngl 0; irredutível R39) | Orquestração de alta precisão (35B CPU) |
| :9088 | PROPOSER | Llama-3.2-1B-Instruct-IQ4_XS | **GPU -ngl 999** (Vulkan0, KV q4_0/q4_0+FA, 128k) = slot GPU desde 17/10 | Raciocínio profundo / código pragmático (DRIFT vs papel manifesto: Qwen-4B) |
| :9095 | EXECUTOR F4 | Qwen3.5-4B-UD-IQ3_XXS | **GPU -ngl 999** (NOVO — promovido por ordem do dono 18/10, B 5/7 crivo; substitui NeoHorse-1-4B-Q5_K_M, que fica RESERVA) | Motor de features / tool-calling estrito — thinking-híbrido: cliente manda `chat_template_kwargs.enable_thinking=false` |
| :9084 | INGESTOR | RWKV7-G1d-0.4B-Instruct-FP16 | **CPU** (-ngl 0) | Filtro Talâmico / fatiamento, ctx 1M |
| :9086 | REFLEXO | LFM2.5-1.2B-Thinking-ToMoE-Q4_K_M | **CPU** (-ngl 0) | Refutação de alta velocidade R42, 128k |
| :9090 | REFUTER | Llama-3.2-3B-Instruct-UD-IQ3_XXS | **CPU** (-ngl 0) | Refutação adversarial, 32k |
| :9092 | — | smollm2-1.7b-instruct-q4_k_m | **CPU** (-ngl 0) | Slot leve (DRIFT vs manifesto antigo: Gemma-2-2B) |
| :9093 | — | SmolLM2-360M-Instruct-Q8_0 | **CPU** (-ngl 0) | Slot micro |
| :9094 | — | Qwen3-Embedding-0.6B-Q8_0 | **CPU on-demand** (-ngl 0) | Embeddings (secretario/bibliotecario) |
| :9098 | — | Noema-2B.Q4_K_S | **CPU** (-ngl 0) | EXECUTOR-cego / extração JSON |
| :9091 | — | Needle2 (cact) | zero-GPU | forja-tools (L0 micro-router) |
| :9085 | ~~JUDGE~~ | **DOWN descomissionado (REQ-3)** | — | judge-3B removido por ordem do dono; validação = JEV+LAYA (:9198); manifesto: "não re-adicionar" — guard no restart-stack.sh aborta se 9085 voltar à launch list |
| :9198 | — | JEV edge (LAYA) | CPU | Decisão tipada System-1 |

> **Correção 17/10 (evidência /proc/<pid>/cmdline — GM autônomo, ordem-7 do dono)**: a tabela anterior declarava GPU para :9090/:9084/:9086 — MEDIDO: só :9088 é GPU (-ngl 999); os demais rodam -ngl 0 (CPU) com --cache-type-k/v q4_0 + --flash-attn. **Emenda 18/10 (ordem do dono, modo autônomo)**: :9095 reativado com Qwen3.5-4B-UD-IQ3_XXS como 2º slot GPU (antes da promoção, :9088 era o ÚNICO slot GPU). Provenance: CONTEXT.md [fat-inquilinos] · [prova-operante] · [vcore-2].

### 3. C-LIB (libneedle.a Native)

Micro-router L0 em C nativo para busca exata em volume massivo.

## Intent Patterns

| Pattern | Ação |
|---------|------|
| `PRIMITIVE_HELLO_OR_THANKYOU` | Resposta direta (poupa 100% VRAM) |
| `NEEDLE_EXACT_SEARCH_TRIGGER` | Dispatch para C-LIB (libneedle.a) |
| `RAG_DOCUMENTS` | Reranking de contexto |
| `LONG_CHAT_HISTORY` | Sumarização para 1 parágrafo |
| `RAW_LOGS` | Extração de ERROR/CRITICAL |
| `WEB_SCRAPING` | Limpeza de ruído HTML/markdown |

## Uso

```python
from harness_kronjob_guardrail import KronjobGuardrail

guardrail = KronjobGuardrail()
result = guardrail.process_request(input_data)
```

## Correções vs Original

| Original | Helenizado |
|----------|-----------|
| Port 9090 hardcoded | Dynamic resolution via llm-inventory.json |
| Port 8083 hardcoded | Dynamic resolution via R47 |
| temperature: 0.0 fixed | Per-model R61 settings |
| HTTP needle2 URL | C-LIB concept (libneedle.a) |

## Slot Resolution (R35/R47)

Os slots são resolvidos dinamicamente do inventário real:

```bash
python3 mecanica.py --resolve forja  # → ornith @8083
python3 mecanica.py --resolve refutador  # → ternary @9090
python3 mecanica.py --list-cpu  # → 8 slots CPU online
```

## Integração

- **Gran-Mestre**: usa como guardrail de entrada antes de dispatch
- **Tálamos hook**: injetado em `session.start`
- **Sentinel Guard**: complementa para auditoria adversarial

## Relacionamento com Regras

- **R1**: orquestrador delega, não executa
- **R8**: catálogo primeiro (GAP verificado)
- **R13**: modelo mais competente por caso de uso
- **R28**: critério de trânsito categórico
- **R34**: escala 0.0000001–100
- **R35/R47**: slot resolution dinâmico
- **R51**: Obsidian Sync Bridge
