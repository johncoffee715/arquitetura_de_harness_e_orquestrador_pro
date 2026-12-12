---
name: treinar-lora
description: "Treinar LoRAs com AI-Toolkit (Ostris) — instalação, dataset (rosto+meio+corpo), caption Qwen3-VL 8B, rank 32, save anti-overcooked, uso no ComfyUI (LoraLoaderModelOnly p/ GGUF). Gatilhos: treinar LoRA, personagem, AI-Toolkit."
mode: "skill"
tags: lora,treinamento,ai-toolkit,diffusers,dataset,caption,qwen3-vl,huggingface,overcooked
origin: "absorvido de curso \"ComfyUI 2026\" (canal Hoje na IA, vídeo jZIWEbFvtH4, 2026-09-22). Emendado 2026-09-30 (forja R5 mídia-docs: seção \"qual nó de load\" — Load LoRA × LoraLoaderModelOnly por formato, strengths separados, encadeamento, variantes — doc oficial tutorials/basic/lora)."
metadata:
  videos: [jZIWEbFvtH4]
  fonte: transcrição pt-orig em projetos/hefesto-comfy2026/
  helenizacao: R74/R77/R80
---

# Treinar LoRA com AI-Toolkit

## Instalação

- **Windows**: script de instalação fácil (zip + .bat) — instala Git, Node.js, FFmpeg,
  Python, UV, PyTorch (~2.7GB), diffusers automaticamente.
- **Linux**: manual (terminal) — venv + pip install ai-toolkit.
- UI: `localhost:8675/dashboard` (abra em qualquer browser; o toolkit roda no terminal —
  fechar o terminal = fechar o toolkit).

## Regra crítica: formato diffusers

AI-Toolkit **NÃO lê safetensors** dos modelos base. Ele baixa os MESMOS modelos em
formato **diffusers** automaticamente (primeiro treino = download grande ~30-40GB).
Os LoRAs gerados SAEM em safetensors.

## Dataset (personagem)

- **Ideal**: rosto/close-up + meio corpo + corpo inteiro (senão o LoRA é capenga para
  corpo — não sabe se alto/baixo/gordo/magro).
- Recorte quadrado, foco no rosto (Photoshop ou editor básico).

## Caption (a parte mais importante)

- **Token único inventado** (ex: `HNA man`) — NUNCA nome comum (Marcel/David confunde
  com pessoas famosas). Misture letras que não significam nada.
- **Descreva só o que MUDA**: roupa, fundo, óculos (se variável), expressão facial.
- **NÃO descreva características fixas** (barba, cabelo, sobrancelha) — você nunca vai
  querer gerar sem elas; descrever = ter que repetir no prompt toda vez.
- **Auto-caption**: Qwen3-VL 8B Instruct (consome ~14GB VRAM — placa 12GB não roda,
  escreva na mão). Instrução: "descreva como se fosse gerar a imagem, seja decisivo,
  direto ao ponto. DON'T describe the features of the person, BUT describe facial
  expressions, if using glasses or not, describe clothes and background."
- Modelo VL baixa para diretório oculto (cache HF) — 1ª vez demora, depois rápido.
- **Quadradinho azul** no dataset = não salvo (clique fora para salvar).

## Config do treinamento

| Parâmetro | Valor | Nota |
|---|---|---|
| Arquitetura | **BASE, nunca o destilado** | "não dá para treinar em cima do destilado" |
| LoRA rank | 32 (padrão) | 64/128 = lores gigantes; opção "Low VRAM" se VRAM curta |
| Quantização | FP8 (transformer + text encoder) | ligar se VRAM curta |
| Passos | **100 por imagem** | 16 imgs → 1500 (arredondado) |
| Save intermediário | cada 250-500 passos | anti-overcooked: pegue a intermediária boa |
| Learning rate | 0.001 (padrão) | não mexer |
| Resoluções | 512/768/1024 | marcar todas |
| Samples de teste | 3 imagens a cada 250 passos | prompts variados — acompanhe a evolução |

## HuggingFace token (obrigatório p/ modelos gated)

1. Crie token **read-only** no HF (nomeie ex: `ai-toolkit`).
2. Cole em AI-Toolkit → Configurações → HuggingFace token.
3. Autorize o acesso ao modelo gated na página do HF (ex: Flux 2 Kontext base 9B).

## VRAM e tempo (Flux 2 Kontext 9B)

- Sem otimizações: ~40GB (nem 5090 roda assim).
- Com Low VRAM + FP8: ~24GB (4090) provável, 32GB certeza; 16GB nunca (Flux 1 cabia em 20GB).
- Tempo: ~30min (RTX Pro 6000 Blackwell); 5090 ~35min; 4070 ~1h; 4060 ~1h20.
- Sem GPU: alugar RunPod (Linux → instalação manual do toolkit).

## Usar o LoRA no ComfyUI

1. Cole o safetensors em `ComfyUI/shared/models/loras/`.
2. Aperte **R** para recarregar modelos (senão não aparece).
3. Node **LoraLoaderModelOnly** entre UNETLoader e o CFG Guider.
4. Prompt começa com a palavra-chave (`HNA man ...`).
5. Template destilado com bug (tenta abrir o base) → consertar; CFG 1, steps 8.

## Qual nó de load usar (critério por FORMATO — doc oficial tutorials/basic/lora)

| Fluxo | Nó | Por quê |
|---|---|---|
| Checkpoint UNIFICADO (SD1.5-style: Load Checkpoint fornece MODEL+CLIP juntos) | **`Load LoRA`** (classe `LoraLoader`, PRESENTE no /object_info vivo) | inputs `model`+`clip`; strengths SEPARADOS: `strength_model` ("Affects how strongly the LoRA influences the model weights" — o ESTILO) e `strength_clip` ("Affects how strongly the LoRA influences the CLIP text embeddings" — a INTERPRETAÇÃO do prompt); outputs model+clip |
| Separated loaders (UNETLoader/UnetLoaderGGUF — Wan/Qwen/H3 da casa, SEM CLIP no loader) | **`LoraLoaderModelOnly`** | o caminho dos GGUFs — entre UNETLoader e o CFG Guider/KSampler (o que a casa usa) |

- Os dois strengths escalam INDEPENDENTEMENTE: estilo e interpretação do
  prompt são alavancas distintas — quem usa `Load LoRA` em checkpoint precisa
  saber disso.
- **Encadeamento é oficial**: "This node supports chain connections, allowing
  multiple Load LoRA nodes to be linked in series to apply multiple LoRA
  models" — LoRA de personagem + LoRA de estilo em série funciona nativo;
  ordem importa para os pesos efetivos.
- **Variantes carregam do MESMO jeito**: "All LoRA variants: Lycoris, loha,
  lokr, locon, etc… are used in the same way" — MAS o namespace de chaves
  difere por variante: o check header-only da casa (casar chaves com o unet;
  ≥1 `lora key not loaded` ⇒ no-op ⇒ veredito lixo) aplica IGUAL a
  Lycoris/loha/lokr — nome exótico NÃO isenta da verificação (eco do gate
  `lora_namespace_nao_casa` da aprimoro-video).

## Armadilhas

- **Prompt bleeding**: o LoRA influencia TODAS as pessoas da imagem (o fotógrafo
  também ganha o seu rosto).
- Overcooked (treinou demais) → modelo "doidão"; por isso os intermediários.
- Treinos de estilo/vídeo = datasets e configs bem mais complicados.

## Ensaio formal (smoke antes do treino completo)

Antes de queimar o treino completo: **ensaio** = N passos (fração pequena do
total, ex: 1-2 saves intermediários) + eval VISUAL dos samples de teste, contra
uma **régua de aceite pré-declarada ANTES de começar** (P9 da aula de
fine-tuning — Sandeco 2026-09-28, id03d73qImY). Objetivo: quebrar CEDO e
barato — se o ensaio já arruinou o base (rosto derretido, composição errada),
abortar antes de queimar horas de GPU. Régua congelada é congelada: quem treina
não muda o critério no meio do voo. Para LLM de texto, o motor de régua
congelada está na skill `fine-tune-oraculo` (ft-ruler.py).
