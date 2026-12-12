---
name: vigia-gpu
description: "Watchdog de GPU (AMD) — lê hwmon sysfs (temp/freq/power/voltage) + rocm-smi (VRAM) + journalctl (PCI errors)."
---

# vigia-gpu

## O que faz
Monitora a GPU AMD (Vega Pro VII) via hwmon sysfs + rocm-smi + journalctl, detectando 4 modos de falha:
1. **vcore cut**: sclk cai abaixo de 1000 MHz sob carga (GPU use > 10%)
2. **thermal**: junction temp > 90°C (aviso) / 100°C (crítico)
3. **VRAM saturation (leak)**: VRAM > 80% com GPU use < 10%
4. **PCI error**: dmesg/journalctl contém "PCI error", "slot reset", "Failed to send message"

## Uso
```bash
# Uma leitura + veredito
python3 vigia_gpu.py --once

# Loop a cada 5s
python3 vigia_gpu.py --loop 5

# Perfil execute: exit 42 se crítico
python3 vigia_gpu.py --profile execute --once

# Saída em JSONL (event-spine)
python3 vigia_gpu.py --once --jsonl /tmp/vigia-gpu.jsonl
```

## Sinais lidos
- **hwmon sysfs** (fonte canônica): temp1/2/3 (edge/junction/mem), freq1/2 (sclk/mclk), in0 (vddgfx), power1 (PPT), fan1
- **rocm-smi** (VRAM apenas): total/used bytes
- **journalctl/dmesg**: erros PCI/amdgpu

## O que NÃO lê
- `rocm-smi --showuse` (GPU use %): suspeito (deu 0% com carga real — sensor de 1 amostra medindo curva de 1 Hz)

## Thresholds
| Sinal | Aviso | Crítico |
|---|---|---|
| junction temp | 90°C | 100°C |
| edge temp | — | 95°C |
| mem temp | — | 90°C |
| sclk sob carga | — | < 1000 MHz |
| VRAM + GPU idle | — | > 80% + use < 10% |
| power | 300W | 340W |

## Exit codes
- 0: normal
- 1: erro
- 2: hwmon não encontrado
- 42: alerta crítico (só em --profile execute)