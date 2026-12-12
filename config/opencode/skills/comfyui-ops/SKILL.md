---
name: comfyui-ops
description: "Operação da ComfyUI como stack — desktop vs portable vs cloud."
version: 1.0.0
tags: [ops-stack, R75, R8, R44]
origin: "helenizado: yt HkFFRObi35U + ByY4LOcs_1Q + slo0Xj9hD-Y (2026-09-25, lote C)"
---

# comfyui-ops — operar o stack ComfyUI (não a IA: a engine)

## Matriz desktop × portable (canal de update manda)

| Eixo | Desktop (novo, reescrito) | Windows Portable (GitHub Releases) |
|---|---|---|
| Update | in-app, sem fechar | `update/update_comfyui.bat` |
| Canal | `stable` **ou** GitHub day-0 (alternável) | sempre day-0 |
| Instâncias | múltiplas lado a lado (local+remoto+cloud) | 1 por pasta |
| Modelos novos | via canal | saem primeiro aqui |
| Estabilidade | snapshots + rollback | manual |
| Boot | app com terminal embutido | CMD = processo (fechar aba NÃO desliga) |

**Flor da lição**: workflow novo de 4K Upscale (NVIDIA) falhava no desktop (Missing Nodes) e já
funcionava no portable no mesmo dia (E-030). Features novas = portable primeiro.

## Assets por hardware (portable, download oficial)
- **NVIDIA padrão** (RTX 2000+): pacote normal
- **NVIDIA cu126**: para GTX série 10+
- **AMD**: pacote separado (`run_amd_gpu`)
- **Intel / CPU apenas**: não rodar — só áudio (E-021)

Boot modes NVIDIA: `run_nvidia_gpu.bat` padrão; `run_nvidia_gpu_fp16_fast.bat` = mais rápido com
FP16, perda imperceptível, **só RTX 3000+** (E-032). AMD/Vega: nenhum boot turbo oficial.

## Ritual de placement de modelos (obrigatório no portable)
1. Baixar cada arquivo listado em **Model Links / Missing Models** do workflow
2. Colocar na pasta indicada em vermelho pelo próprio nó (`diffusion_models/`, `text_encoders/`,
   `vae/`, `loras/`, `checkpoints/`, `clip_projections/`)
3. **Edit → Refresh Node Definitions** (atualiza o catálogo sem reiniciar)
4. Conferir elegibilidade → rodar

Erros de UI fantasma com modelos já baixados são comuns: **rodar primeiro, confiar em erro
visual só depois de refazer refresh** (E-027).

## Storage split (salvamento do C:)
- Settings → Storage → **add directory** (outro disco) → **make primary** → restart: a pasta vira
  o `models` oficial e subpastas são criadas nela (E-041).
- Toggle: compartilhar `models/` (e `input`/`output`) entre **todas** as instâncias = 1 pasta
  global de pesos (E-042). Idêntico à política do harness local (`extra_model_paths.yaml`) —
  manter alinhado.
- Regressão documentada: o desktop **antigo** escolhia a pasta sozinho; o **novo** exige escolha
  manual (E-046) — não assumir continuidade de UX.

## Snapshots e rollback (desktop novo)
- Cada update gera snapshot; workflow quebrado pós-update → **rollback ao snapshot anterior**
  (E-044). Política: snapshot antes de update com mudança de API/pipeline de nó.

## Régua de escopo de hardware (evidência 2026-09)
- Áudio roda sem GPU decente; imagem começa em 8GB; vídeo pede VRAM real (H3: 12GB native / 6-8GB
  com Wan2GP/optimizações).
- RAM do host ≥32GB quando vídeo (16GB contamina benchmark — E-080).
- Multi-GPU: ComfyUI defaulta GPU 0; outras ficam ociosas sem política explícita (E-081).

## Deploy canônico deste harness (2026-09-25)
- ConfyUI-vega + venv-rocm57 separado (venv em `ConfyUI/venv-rocm57`, código em `ConfyUI-vega/`).
- Pesos fora do projeto em `{{HOME}}/pesos confyui/` via `extra_model_paths.yaml`
  (11 categorias, incl. `text_encoders` e `clip_projections`).
- **Nunca mover pesos com o servidor no ar** (mmap + mover = SIGBUS silencioso — sessão 2026-09-25).

## Checklist de migração/atualização
- [ ] Update primeiro (bat ou canal in-app)
- [ ] Model Links conferidos; cada peso na pasta vermelha
- [ ] Refresh Node Definitions
- [ ] Snapshot (desktop) p/ rollback rápido
- [ ] Nenhum processo usando a pasta-alvo de pesos antes de mover
