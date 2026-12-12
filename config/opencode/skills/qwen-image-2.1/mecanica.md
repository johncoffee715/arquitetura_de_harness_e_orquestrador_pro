# Mecânica de ignição — qwen-image-2.1 (v2.0.0)

## Status do runtime

**INSTALADO E VALIDADO** (2026-09-25). ComfyUI local em `:8189` com `--lowvram`.
Pesos ativos: DiT `qwen_image_2.1_bf16.safetensors` (13.25 GiB) · encoder
`qwen3vl_8b_int8_convrot.safetensors` (8.71 GiB) · VAE `qwen_image_2.1_vae_bf16.safetensors`
(0.63 GiB). Baseline medida: 1024x1024/25 steps/cfg 1.0 = **6.3 min**, pico 10.2 GB VRAM
+ 3.5 GB offload. Saída real: `projetos/video-mascote-30s/output/qwen21-oficial_00001_.png`.

## Ignição t2i (rota canônica — workflow pronto)

```bash
python3 - <<'PY'
import json, urllib.request
wf = json.load(open("{{HOME}}/.config/opencode/skills/qwen-image-2.1/"
                    "workflows/qwen21_t2i_vega.json"))
wf["13"]["inputs"]["prompt"] = "SEU PROMPT AQUI"
req = urllib.request.Request("http://127.0.0.1:8189/prompt",
                             data=json.dumps({"prompt": wf}).encode(),
                             headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(req, timeout=90).read().decode())
PY
```
Referência completa com polling de history: `projetos/video-mascote-30s/qwen21-oficial.py`
(variante validada em runtime: 8 nós com `EmptyLatentImage` explícito — o render medido
6.3 min saiu dela; o artefato canônico de 7 nós usa o latent interno do
`TextEncodeQwenImage21`, output 2, conforme a spec oficial).
Variante int8 (`workflows/qwen21_t2i_int8.json`): SÓ para build futura do comfy_kitchen
com o bug `input_act` corrigido — nesta build quebra em KSampler.
Edição (`workflows/qwen21_edit_vega.json`): montado da spec oficial i2i (subgraph de
background removal removido, formato API plano); MONTADO-NÃO-EXECUTADO — validar no
primeiro uso real antes de prometer.

## Checklist pré-render (30 s, evita 20 min perdidos)

1. `clip_name` é `qwen3vl_8b_*`? (pe_* = ruído puro)
2. Node de texto é `TextEncodeQwenImage21` com input `resolution`? (não CLIPTextEncode)
3. KSampler: cfg 1.0, 25 passos, euler, simple? (não herdar do 2512)
4. Algum node de shift/AuraFlow? (remover — não existe no 2.1)
5. DiT é bf16? (int8_convrot quebra o kernel nesta build)
6. Referências ≤720p cada? (4K trava) e a COMPOSIÇÃO está na image 1?
7. Prompt de edição foi expandido? (prompt simples falha)
8. Fundo não saiu transparente? Re-roll 1x antes de auditar o prompt (falha
   ocasional mesmo com pedido correto — E-104, gzGTtUZJJek @06:19-06:30).

## Escada de operação (Vega Pro VII 16GB gfx906)

| Degrau | Config | Uso |
|---|---|---|
| 1 | bf16 + `--lowvram` (10.2+3.5 GB) | CANÔNICO — 6.3 min/1024x1024 |
| 2 | + LoRA 4-step, 8 passos | rascunho rápido (sweet spot anti-artefato) |
| 3 | 40-50 passos | entrega fina (lento) |
| — | DiT int8_convrot | BLOQUEADO nesta build (kernel bug) |
| — | GGUF/sd.cpp | UNVERIFIED — nunca rodado aqui; porta-modelo antes |

## Gates de qualidade (toda entrega)

1. `mode == RGBA` + alpha não-trivial (quando transparente for o pedido).
2. Grade multi-frame com seed fixa (reprodutibilidade).
3. `visao-guardrail` :9188 → PASS (R105) antes de mostrar ao user.
4. Texto em imagem: conferir ortografia renderizada (seed ruim garbleia).
5. Edição localizada: dif pixel fora da zona = ZERO (senão a rota não honra máscara).

## Cadeia Qwen→H3 (quando o pedido for vídeo/storyboard)

Qwen-2.1 gera ficha N-painéis (multi-ref, image 1 = base) → painéis alimentam MiniMax H3.
H3 LOCAL não roda no nosso hardware (CPU-bound; ~50 min/10s até em 5090; nossas
tentativas: OOM int8 39 GB, GGUF swap-thrash 1h+). Rota real = H3 cloud ($0.13/s, 15 s
máx, sem regenerar — ver SKILL.md §Cadeia) ou vídeo local via Wan 2.2 (video-local).
Detalhes: `cerebro com IA/aprendizados/2026-09-25-qwen21-h3-cadeia-livre.md`.

## Falhas conhecidas absorvidas (autofagia v2)

- v1 dizia bf16 inviável em 16GB → medido: CABE (offload parcial). Números medidos
  substituem o palpite.
- v1 travava licença das saídas → oficial: saídas são do usuário; restrição é nos pesos.
- v1 listava rotas nunca rodadas (GGUF primária, Ollama) → removidas/rebaixadas a
  UNVERIFIED. Só entra no contrato o que rodou ou tem fonte oficial com linha citada.
- Poses anatômicas difíceis → artefatos de junta/dedos: mitigar com edição circular
  subsequente (não re-roll às cegas); LoRA 4-step em 8 passos resolve mão/tecido.
