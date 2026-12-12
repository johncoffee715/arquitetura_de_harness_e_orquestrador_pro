---
setor: skills
tipo: mecanica
data: 2026-09-22
---

# Mecânica: Treinar LoRA (AI-Toolkit)

## Fluxo de execução

1. **Instalar**: script fácil (Windows) ou manual (Linux); UI em localhost:8675.
2. **Dataset**: criar dataset + arrastar fotos (rosto+meio+corpo inteiro).
3. **Caption**: token único + auto-caption Qwen3-VL (instrução anti-features-fixas).
4. **Config**: BASE, rank 32, 100 passos/img, save cada 250, LR 0.001.
5. **HF token**: read-only, colar no toolkit, autorizar modelo gated.
6. **Treinar**: play na fila; acompanhar samples a cada 250 passos.
7. **Escolher**: intermediária boa vs final (overcooked check).
8. **Integrar**: colar em models/loras/, apertar R, LoraLoaderModelOnly.

## Decisões por cenário

| Cenário | Escolha |
|---|---|
| VRAM curta (24GB) | Low VRAM + FP8 ligados |
| VRAM de sobra (48GB+) | desligar otimizações (treino mais fiel) |
| LoRA capenga p/ corpo | adicionar fotos de corpo inteiro ao dataset |
| Overcooked | pegar intermediária (ex: passo 1250 vs 1500) |
| Sem GPU | RunPod (Linux, instalação manual) |

## Armadilhas

- Fechar o terminal = fechar o toolkit (a UI é só a cara).
- 1ª vez baixa modelos diffusers (~30-40GB) + Qwen3-VL (~17GB) — haja disco.
- Quadradinho azul no dataset = não salvo.
- LoRA bleeding em todas as pessoas da imagem.
