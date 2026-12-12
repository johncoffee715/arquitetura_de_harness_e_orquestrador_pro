#!/bin/bash
# vega20-enforcer.sh — trava TDP/sclk/mclk da Pro VII (ordem do dono 22/10: corrija tdp/mclk/sclk)
# Causa-raiz dos vcore-cuts: rampa 859→1700 + 350→1000 sob load = transiente de tensão.
# Trava = zero transientes. Re-assert a cada 15s (resiste a GPU-reset e sleep do DPM).
D=/sys/class/drm/card1/device
LOG={{DATA_DISK}}/Assistente\ Pessoal/harness/logs/vega20-enforcer.log
mkdir -p "$(dirname "$LOG")"
while true; do
  if [ -d "$D" ]; then
    echo manual > "$D/power_dpm_force_performance_level" 2>/dev/null
    echo 8 > "$D/pp_dpm_sclk" 2>/dev/null
    echo 2 > "$D/pp_dpm_mclk" 2>/dev/null
    for HW in "$D"/hwmon/hwmon*; do
      [ -f "$HW/power1_cap" ] && echo 350000000 > "$HW/power1_cap" 2>/dev/null
    done
  fi
  sleep 15
done
