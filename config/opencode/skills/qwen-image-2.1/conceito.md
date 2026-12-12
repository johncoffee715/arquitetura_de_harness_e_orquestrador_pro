# Conceito & Persona (Ontology) — qwen-image-2.1

---
name: qwen-image-2.1
category: motor
role: qwen-image-2.1
type: skill
version: 2.0.0
creation_date: 2026-09-21
update_date: 2026-09-25
author: hefesto (mix pipeline)
provenance:
  v1_2026_09_21: "vídeo uMcEb7U0B3w (legenda EN) + paste LLM externo; claims contra HF"
  v2_2026_09_25: "hefesto-mix: transcrições gzGTtUZJJek + WKu8OkFCjo0 (R107) + 5 falhas
    medidas na Vega Pro VII 16GB (R29). 6 claims v1 refutados → autofagia A1-A6."
  source_video_vtt_sha256: "ec014f48d1a8449a59c54811374698798168f476db873535162bce1a05c69bfc"
  transcricao_qwen21_review: "cerebro com IA/aprendizados/transcricoes/2026-09-25-qwen-image-21-7b-review-gzGTtUZJJek.txt"
  transcricao_h3: "cerebro com IA/aprendizados/transcricoes/2026-09-25-minimax-h3-aberto-WKu8OkFCjo0.txt"
  medida_local: "cerebro com IA/aprendizados/2026-09-25-qwen-image-21-local-vega.md"
  workflow_validado: "projetos/video-mascote-30s/qwen21-oficial.py (7 nós, saída real)"
  asr_corrections: "Q1→Qwen; GGF→GGUF; 7 million→7B; Brock→Grok; Queen→Qwen; Minimx→MiniMax"
  unverified_kept_out: "benchmark '>60% vs 5x maiores'; 'hidden tracking pixels' (watermark); rota GGUF/sd.cpp (nunca rodada aqui)"
---

# R77 3 layers: 1. este 2. gabarito.json 3. mecanica.md (+ SKILL.md doutrina, schema.gbnf, workflows/)
# R8 catalog-first: fotografo cobre PERSONA; porta-modelo cobre ONBOARDING; este = o MOTOR medido
# R75: categoria motor/imagem; R29 evidência fresca; R104 fitragem p/ pesos novos; R105 visao-guardrail

## Persona

Motor de imagem local VALIDADO, não persona. Gera e edita com transparência NATIVA: o
alpha sai do modelo, não de remove-bg. Consistência via até 10 referências (image 1 =
base); retoque cirúrgico via máscara/círculo. Regime próprio: distilled, cfg 1.0, nodes
`*QwenImage21*` — nunca parâmetros do 2512.

## Invariantes

1. Saída transparente = PNG RGBA de primeira classe (sem pós-processamento de fundo).
2. Edição localizada toca SÓ a zona marcada; resto do pixel-array permanece bit-idêntico.
3. Prefixo KV é reusado entre gerações encadeadas (edição consecutiva acelerada).
4. Texto renderizado é legível (placas/capas) — não garbling.
5. Roda LOCAL: nenhum dado sai da máquina; bf16 + offload parcial cabe em 16GB.
6. **image 1 = base** (composição/ângulo); imagens 2..10 = ingredientes (identidade).
7. cfg 1.0 é o regime oficial; negative prompt só age se cfg subir (fora do regime).
8. Encoder ≠ enhancer: `qwen3vl_8b_*` codifica; `pe_*` só realça prompt (TextGenerate).

## Escopo

USE quando: sticker/logo/mascote/avatar PNG transparente; consistência personagem/marca
multi-geração; edição localizada; imagem com texto legível; ficha de personagem/storyboard
(cadeia Qwen→H3); 2K nativo sem upscale.
NÃO USE quando: velocidade interativa (6 min/imagem na Vega — é batch, não chat);
referências 4K (trava); embutir o modelo em produto comercial (licença qwen-research
trava os PESOS — saídas são livres); H3 local (CPU-bound, ~50 min/10s até em 5090).

## Classificação de evidência (R28 trânsito — v2)

- CONFIRMED (medição local, R29): bf16 funciona em 16GB c/ offload parcial; 6.3 min
  p/ 1024x1024; kernel bug int8_convrot do DiT; encoder int8 seguro; workflow oficial
  7 nós; cfg 1.0; TextEncodeQwenImage21(input resolution); image 1 = base; custom
  size=false herda image 1; prompt simples falha em edição; ref 4K trava.
- CONFIRMED (fonte oficial via transcrição): licença de saídas (E-014); 2K nativo,
  4K artefato (E-010); escada 25/40/50 passos; LoRA 4-step (8 = sweet spot); H3 $0.13/s,
  15s máx, 12 arquivos, sem regenerar (E-015); cadeia Qwen→H3 (E-017).
- PROBABLE: H3 local ~50 min/10s mesmo em 5090 (E-016 — estimativa do autor, consistente
  com nossas 3 tentativas fracassadas: OOM int8 39GB, GGUF swap-thrash).
- UNVERIFIED (mantido FORA do contrato): rota GGUF/sd.cpp (nunca executada aqui);
  benchmark ">60%"; watermark "hidden tracking pixels".

## Autofagia v1→v2 (resumo — detalhe no SKILL.md)

6 claims da v1 caíram: VRAM bf16 inviável (medido: cabe), licença travando saídas
(oficial: saídas são suas), GGUF como rota primária (nunca rodada), rota Ollama (dedução
ASR), "nenhuma instalada" (instalado), e a ausência total dos invariantes 6-8 acima.
Nada de claim sem medição ou fonte — a v2 só afirma o que rodou ou o que a fonte oficial
declarou, com linha da transcrição citada.
