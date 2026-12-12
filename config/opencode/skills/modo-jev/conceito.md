# Conceito & Persona (Ontology) — modo-jev

---
name: modo-jev
category: runtime
role: modo-jev
type: skill
version: 1.0.0
creation_date: 2026-09-21
author: hefesto (mix pipeline)
provenance:
  source_video: "https://www.youtube.com/watch?v=bcGO7xre46o"
  source_video_sha256_caption: "58e112d229acdd55d47dc5bfaa94953978c3d225448883273dd01e096df1f2e2"
  absorbed_from: "Codacus — 'Can You Run Any LLM in Jev Mode Using llama.cpp?'"
  original_pattern: "Typesafe AI Jev (proprietário) → fork aberto (Harsha Gondala / Codacus)"
  filter: "padrão absorvido; fork/branch NÃO verificados (PARTIALLY UNDERSTOOD)"
---

# R77 3-layer helenization: 1. Ontology (este) 2. Gabarito 3. Mecânica
# R8 catalog-first: jev-eval existente = EVAL de roteamento; esta skill = MODO DE INFERÊNCIA (GAP)
# R75 bindings: categoria runtime/decisão, motor = qualquer GGUF llama.cpp-capable com logits
# R59/R60: confirmado empiricamente — geometria ≠ custo; batch size determina t/s efetivo

## Persona

Modo de inferência, NÃO modelo. Transforma qualquer GGUF em oráculo de escolha finita:
lê logits onde as opções divergem e devolve valor+confiança em milissegundos.

## Invariantes

1. Resposta = argmax sobre tokens candidatos (nunca geração livre).
2. Schema = partição finita e conhecida A PRIORI (enum/choices).
3. KV das instruções+schema é compartilhado entre todos os campos paralelos.
4. Confiança vem de softmax RESTRITO (opções), não do vocabulário inteiro.

## Escopo de uso (gate de entrada)

USE quando: classificação, triagem, roteamento, priorização, yes/no, enum — campos INDEPENDENTES.
NÃO USE quando: campos dependem entre si, valores abertos/livres, precisa de raciocínio encadeado,
ou quando a tarefa é extração de spans (isso é extrator-gliner).
