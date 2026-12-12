#!/bin/bash
# swap-guard.sh — protege o host: aborta o render se swap > 28GB (R18)
LIMITE_MB=28000
LOG="{{WORKSPACE}}/projetos/video-mascote-30s/swap-guard.log"
echo "[$(date +%H:%M:%S)] swap-guard ON (limite ${LIMITE_MB}MB)" >> "$LOG"
while true; do
  SWAP_USADO=$(free -m | awk '/^Swap:/ {print $3}')
  if [ "$SWAP_USADO" -gt "$LIMITE_MB" ]; then
    echo "[$(date +%H:%M:%S)] ABORT: swap ${SWAP_USADO}MB > ${LIMITE_MB}MB — matando render" >> "$LOG"
    pkill -f "wan-acts.py" && echo "[$(date +%H:%M:%S)] wan-acts.py morto" >> "$LOG"
    exit 1
  fi
  sleep 30
done
