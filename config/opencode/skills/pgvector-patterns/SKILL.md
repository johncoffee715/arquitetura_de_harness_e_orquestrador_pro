---
name: pgvector-patterns
description: "Vector-similarity pattern for relational stores — distance operators + HNSW/IVFF."
category: skill
model: local-forge/proposer
---

# pgvector-patterns

Padrão de similaridade vetorial em store relacional: operadores de distância +
escolha de índice (HNSW p/ recall/latência, IVFFlat p/ build rápido) + dimensionamento.
Helenizado de `pgvector/pgvector` (origem: https://github.com/pgvector/pgvector).

> PROIBIDO como dependência (doutrina R2): vault é o estado. Só conceitos.
