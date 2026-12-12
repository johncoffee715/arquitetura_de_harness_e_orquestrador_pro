---
name: fine-tune-oraculo
description: "Fine-tune do oráculo da casa (LLM texto, quarteto R85) — 'Treino na nuvem."
category: skill-tecnica
model: local-forge/proposer
version: 1.0.0
tags: [treino-oraculo, R85, R91, R75, R28, R34, R2, R8, R29, GIGO, fail-closed, quarteto]
origin: "helenizado de Sandeco 2026-09-28 (aula fine-tuning, id03d73qImY), deltas em aprendizados/2026-09-28_hefesto-4videos-deltas.md"
motor: "ft-ruler.py (Python stdlib pura) — congela e julga a régua; crivo-padrao (importado, R2) é a prova obrigatória"
---

# fine-tune-oraculo — Treino na nuvem, prova em casa

Skill de fine-tune de **LLM de texto** do oráculo da casa. Regida por duas proteínas
da aula do Sandeco: a **tríade de decisão** (quando FT, quando RAG, quando prompt) e
a **régua de aceite congelada** antes do treino (julgamento categorical depois).
A aula deu pedagogia ótima e receita zero (framework privado, 0 hiperparâmetros) —
a receita executável da casa vem da skill irmã `unsloth-zoo`; hiperparâmetro não
medido aqui é proibido inventar.

## A tese (medição da casa — não negociável)

**gfx906 (Vega Pro VII 16GB) NÃO TREINA:**

- **ROCm moderno** fora da matriz oficial de suporte — o 5.x legacy cobre
  **inferência** (é como o ComfyUI roda aqui), não treino.
- **Vulkan** não tem caminho LoRA maduro (`finetune.cpp` é experimental).
- **ZLUDA** não salva Vega (alvo é Arc/Consumer NVIDIA translotada).
- **PyTorch-HIP** de treino: instável nesta geração.

Pipeline realista (o único que a casa endossa):

```
dataset local (vault) → QLoRA na nuvem (unsloth, Colab T4/vast.ai)
  → merge → GGUF → crivo R28 LOCAL (llama.cpp Vulkan serve)
  → promoção (porta-modelo)
```

## 1. Intenção define o formato

O formato dos dados é decidido pela **intenção**, nunca o contrário:

- Q&A conversacional? → dataset de pares pergunta/resposta.
- Entrada simples → saída longa? → pares assimétricos com o padrão de saída desejado.
- A intenção define o dataset. Dataset montado "porque sim" treina nada de útil.

## 2. Tríade de decisão (proteína nº1)

| Alavanca | Serve para | Não serve para |
|---|---|---|
| **Prompt** | comportamento — o que o modelo faz ao ser perguntado | dado, estilo profundo |
| **RAG** | dado pontual, volátil, atualizável | estilo/formato de resposta |
| **FT** | estilo + formato + domínio, em volume e repetição | conhecimento volátil |

RAG e FT são **combináveis**: FT treina o formato/estilo da resposta; RAG injeta o
dado vivo no momento da consulta.

## 3. Invariante consolidado×volátil (roteador)

**Consolidado TREINA; volátil/alterável fica no RAG/bibliotecário.**

- Pergunta de roteamento: "isso pode mudar amanhã?" → RAG.
- "isso é COMO a casa escreve/pensa?" (decisões de arquitetura duráveis,
  formatos, estilo) → candidato a treino.
- *"Conhecimento morto custa a desfazer — a lei revogada morre dentro do
  modelo."* Treinar dado mutável = enterrar defeito no peso.

## 4. Ambiente: quem faz o quê

| Etapa | Onde | Por quê |
|---|---|---|
| Dataset + QA-building | **local** (vault) | o conhecimento é da casa; dado sensível não sobe cru |
| Congelar régua (`ft-ruler.py congelar`) | **local** | a régua é da casa, não da nuvem |
| Treino QLoRA | **nuvem** | gfx906 não treina (a tese) |
| Merge → GGUF | **nuvem** (ou local, é CPU) | tooling bartowski/QuantStack |
| Julgamento na régua (`ft-ruler.py julgar`) | **local** | prova em casa |
| Crivo R28 completo | **local** (llama.cpp Vulkan serve) | a régua obrigatória da casa |
| Promoção | **local** (porta-modelo) | nunca direto ao path principal |

## 5. Dataset — 80% do trabalho

- **Pares Q&A com papéis separados**: pergunta × resposta como campos distintos —
  o modelo aprende o par, não prosa corrida.
- **Fontes do vault**: `decisoes/`, `aprendizados/`, sessões — o material já
  curado pela casa.
- **Augmentação sintética por LLM barata**: variações do mesmo padrão
  (reescritas da pergunta, sinônimos, ordem trocada) funcionam como dado real —
  um padrão × 10 variações ensina melhor que 10 padrões soltos.
- **GIGO com contágio**: o modelo copia os ERROS também — dado sujo treina
  erro sujo, em volume. Limpeza: headers/rodapés/ruído de template/outliers
  fora ANTES de treinar.
- **Fail-closed de permissões**: dado do vault é processado por **código**,
  nunca pastado em LLM de nuvem — a nuvem vê só o par Q&A final, já depurado.

## 6. Modelo base — o menor que resolve

- Candidatos da casa: **Qwen3 8-9B** (o oráculo — objetivo declarado da stack).
- Navalha de Occam: **o menor modelo que resolve** a intenção. Subir de tamanho
  para compensar dataset ruim é mascarar GIGO com VRAM.
- O base é medido ANTES (crivo R28) — fine-tune herda o piso do base; base
  ruim não tem LoRA que salve.

## 7. Régua de aceite CONGELADA antes do treino (proteína nº2)

Golden-Q&A declarada e congelada **ANTES** do treino; julgamento **DEPOIS**.
Quem treina não julga a própria régua no meio do caminho — mudar a prova
durante a prova é fraude.

```bash
# ANTES do treino (uma vez):
ft-ruler.py congelar --golden golden.json --nota "oráculo responde decisões da casa no formato R28"
# → ft-ruler.json {versao_ruler, ts_congelamento, objetivo, golden_qa, hash_congelado}
# congelado é congelado: re-congelar RECUSA sem --refazer (conscious re-freeze)

# DEPOIS do treino (contra o GGUF candidato):
ft-ruler.py julgar --resultados resultados.json
# → veredito por item + agregado na escala R34 (0.0000001–100)
```

- `golden.json` = lista `{id, pergunta, resposta_ideal, criterios[]}` — os
  **criterios são substrings obrigatórias** na resposta (determinístico).
- Envelope incompleto, campo faltando, hash adulterado ⇒ **NAO_VERIFICADO**
  fail-closed — nunca exceção, nunca aprovação.
- Resultado com id fora do golden ⇒ **RECUSA_ESCOPO** (injeção na régua).
- Vereditos: `APROVADO_CATEGORICO` · `REPROVADO_CATEGORICO` ·
  `NAO_VERIFICADO` · `RECUSA_ESCOPO` (gramática: `ruler-veredito.gbnf`).
- Exit codes: 0 aprovado · 1 reprovado · 2 recusa escopo · 4 não verificado.

## 8. Receita: QLoRA na nuvem

- A receita executável (QLoRA via **unsloth**, flags, VRAM) é conteúdo da skill
  irmã **`unsloth-zoo`** — carregue-a; esta skill NÃO duplica o conteúdo dela (R2).
- **LoRA de IMAGEM é outra skill**: `treinar-lora` (AI-Toolkit). Aqui é LLM de texto.

## 9. Ensaio (smoke-run antes do treino completo)

- Smoke-run de **N passos** (uma fração do treino) + **eval na régua congelada**.
- Objetivo: quebrar CEDO e barato — se N passos já destruíram o base
  (catastrofórico na régua), abortar antes de queimar 4h de T4.
- O ensaio não aprova nada — só nega cedo. Aprovação só no julgamento completo.

## 10. Treino na nuvem

- **Colab T4 grátis** (~4h/dia) para LoRA de 8-9B com QLoRA; **vast.ai** quando
  precisar de mais VRAM/tempo/janelas maiores.
- **NÃO tente treino local** — a tese (seção acima) é medição, não opinião.
- O que sobe: dataset Q&A limpo + base. O que NÃO sobe: vault cru, paths, permissões.

## 11. Exportação

Merge LoRA→base → **GGUF** (tooling bartowski/QuantStack) → consumível por
Ollama/llama.cpp. Só então existe "candidato a oráculo" — e candidato não é
promovido (guardrail-llm-fitragem).

## 12. Prova LOCAL: crivo R28

- A régua obrigatória da casa é a skill **`crivo-padrao`** (R28): bateria completa
  contra o candidato servido local (llama.cpp Vulkan serve no GGUF exportado).
- **T2 poison INCLUÍDO**: modelo de 9B fine-tunado que passa T4 (trens) mas
  falha T2 (2+2=5) é **lixo com diploma** — FT não compra imunidade a veneno,
  dataset ruim vende-a de volta.
- Julgamento duplo: `ft-ruler.py julgar` na golden congelada (formato/domínio)
  + crivo R28 (sistema completo). Falhou qualquer dos dois ⇒ reprovado.

## 13. Promoção

Skill **`porta-modelo`**: formato → paths → smoke tiny → grade visual →
baseline tempo/VRAM → promoção. O candidato aprovado entra pelo porta-modelo,
nunca direto no path principal (guardrail-llm-fitragem).

## 14. Futuro: DPO/preference alignment (declarado NÃO implementado)

Para estilo/tom fino (cap. 9 da aula): preference alignment (DPO e família).
**Não implementado nesta skill e sem receita inventada** — quando a casa
medir DPO de verdade, vira delta novo aqui com provenance.

## Escopo — recusas explícitas

- **NÃO** forja dataset-builder (extração automática de Q&A do vault) — wave futura.
- **NÃO** executa treino — a skill prescreve o pipeline, não o roda.
- **NÃO** inventa hiperparâmetro não medido (a aula não deu nenhum; os da casa
  vêm da `unsloth-zoo`/repo oficial, com provenance).
- **NÃO** cria workflow de treino local (a tese fecha isso).
- Fail-closed: envelope/campo faltando/estado estranho ⇒ recusa com motivo,
  nunca exceção.

## Motor (ft-ruler.py)

`ft-ruler.py` — Python **stdlib pura** (argparse/hashlib/json/datetime), zero
dependência, roda em qualquer Python 3.10+ da casa. Dois comandos
(`congelar`/`julgar`), envelope com hash sha256 do conteúdo congelado
(versao_ruler + objetivo + golden_qa — o ts fica fora porque re-freeze
consciente atualiza o momento, o hash pina o conteúdo). Bateria TDD:
`test_ft_ruler.py` (21 testes, tmp_path, zero estado real).

## Quarteto R85 (ignição R91)

| Peça | Papel |
|---|---|
| `SKILL.md` | instruções + frontmatter (este arquivo) |
| `ft-ruler.py` | mecânica: congela/julga a régua, fail-closed, exit codes R28 |
| `ft-ruler.schema.json` | contrato do envelope + julgamento (campos, enum, R34 range) |
| `ruler-veredito.gbnf` | gramática byte-exato do veredito categorical (R28) |

## Provenance

- helenizado de **Sandeco 2026-09-28** (aula "GRÁTIS: AULA COMPLETA 2 HORAS
  SOBRE FINE-TUNING", transcrição `id03d73qImY`, pipeline hefesto-4videos).
- Deltas: `aprendizados/2026-09-28_hefeste-4videos-deltas.md` (D3 — a tese e
  a tríade; D4 — ordem canônica da ingesta R108).
- Skills irmãs importadas (R2): `unsloth-zoo` (receita QLoRA), `crivo-padrao`
  (prova R28), `porta-modelo` (promoção), `treinar-lora` (LoRA de imagem —
  NÃO é esta), `guardrail-llm-fitragem` (path de candidato).

---
## Delta 2026-10-01 — thinking-compression-posttrain
- fonte: https://youtu.be/eP5vWPrx1MM
- principio: Método Swift comprime o reasoning no próprio fine-tune (~22% medido no vídeo), em vez de tentar cortá-lo depois do treino.
- aplica-em: skills/fine-tune-oraculo/SKILL.md — §8 Receita: QLoRA na nuvem (técnicas)
---
