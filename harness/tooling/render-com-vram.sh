#!/usr/bin/env bash
# render-com-vram.sh — wrapper de render que devolve a VRAM do slot RWKV7 :9084
# ao render (política aprovada pelo usuário 2026-09-27).
#
# O QUE FAZ, em ordem (set -euo pipefail):
#   1. mede a VRAM física (sysfs card1);
#   2. se a fila do ComfyUI estiver OCIOSA **e** a VRAM estiver abaixo do
#      LIMIAR, e o slot estiver na GPU: manda o slot p/ CPU (-ngl 0) e marca
#      MUDOU=1. Se o slot já estiver em CPU, NÃO mexe;
#   3. roda o comando recebido (ex.: o script de render);
#   4. SEMPRE restaura a GPU se mudou — com trap em EXIT/INT/TERM/HUP, então
#      restaura mesmo se o comando morrer ou for interrompido (Ctrl-C);
#   5. imprime resumo antes/depois.
#
# PORQUÊ: com -ngl 999 o :9084 retém ~938 MiB de VRAM invisíveis ao torch —
#   somem do orçamento do comfyui-jev (R28) em todo render. Este wrapper
#   devolve esses MiB ao render e devolve o slot à GPU no fim.
#
# LIMIAR (LIMIAR_MB=10240) — JUSTIFICADO POR MEDIÇÃO DESTA MÁQUINA, não chute:
#   - render Wan 2.2 TI2V em curso (sysfs card1, 2026-09-27): 15.236.685.824 B
#     (14,2 GiB) — piso de render: nenhum render desta família roda abaixo;
#   - idle pós-render, slot na GPU, fila vazia: 8.831.819.776 B (8,2 GiB);
#   - 10240 MiB separa os dois regimes (~25% acima do idle, ~28% abaixo do
#     piso de render). Acima do limiar com fila vazia = algo grande residente
#     fora da fila → o wrapper NÃO mexe e AVISA em alto e bom som (o toggle
#     manual continua disponível).
#
# USO CANÔNICO (render de vídeo 2 shots do projeto mascote):
#   render-com-vram.sh python3 "{{WORKSPACE}}/projetos/video-mascote-30s/render-2shots.py"
#   (Funciona com qualquer comando: o wrapper só cuida do slot antes/depois.)
#
# O QUE NÃO FAZ: não reinicia o ComfyUI, não muda args de boot, não submete
#   prompt, não usa GPU além do que o próprio comando usar, não desliga o slot.
#
# CAMINHO DE DESFAZER: garantido pelo trap (restaura GPU mesmo com Ctrl-C ou
#   crash do comando). Se o próprio restore falhar, o toggle grita, deixa
#   /tmp/opencode/slot9084-state.json com restore_pending=true e o `status`
#   acusa em vermelho — nada fica em CPU sem ninguém saber.
set -euo pipefail

TOGGLE="{{WORKSPACE}}/harness/tooling/slot-rwkv7-cpu-gpu.sh"
VRAM_SYSFS="/sys/class/drm/card1/device/mem_info_vram_used"
COMFY_URL="${COMFY_URL:-http://127.0.0.1:8189}"
LIMIAR_MB=10240   # justificado no cabeçalho (medido, não chutado)

vram_mib() { local v; v=$(cat "$VRAM_SYSFS" 2>/dev/null || echo -1); [ "$v" -ge 0 ] 2>/dev/null && echo $((v/1048576)) || echo -1; }

queue_idle() {
  # Recusa de conexão (rc 7) = ComfyUI fora → nada renderizando → ociosa.
  # Timeout persistente sob carga = conservador: NÃO ociosa (não abrir gate).
  local out rc try
  for try in 1 2 3; do
    out=$(curl -sf -m 5 "$COMFY_URL/queue" 2>/dev/null); rc=$?
    if [ $rc -eq 7 ]; then return 0; fi
    if [ $rc -eq 0 ]; then
      printf '%s' "$out" | python3 -c '
import json,sys
try: q=json.load(sys.stdin)
except Exception: raise SystemExit(1)
raise SystemExit(0 if not (q.get("queue_running") or q.get("queue_pending")) else 1)'
      return
    fi
    [ $try -lt 3 ] && sleep 3
  done
  return 1
}

MUDOU=0
MUDOU_RESUMO=0   # espelho p/ o resumo (restore() zera MUDOU p/ idempotência do trap)
VRAM_ANTES=$(vram_mib)

restore() {
  if [ "$MUDOU" = 1 ]; then
    MUDOU=0   # limpa ANTES: idempotência contra duplo-disparo do trap
    echo "[wrapper] render terminou — restaurando slot :9084 p/ GPU..."
    if ! "$TOGGLE" gpu; then
      echo "[wrapper] FALHA CRITICA: slot ficou em CPU — restaure manualmente: $TOGGLE gpu" >&2
      exit 3
    fi
  fi
}
trap restore EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

# (2) flip pré-render
MODO=$("$TOGGLE" mode)
if [ "$MODO" = "gpu" ]; then
  if queue_idle; then
    VRAM_ATUAL=$(vram_mib)
    if [ "$VRAM_ATUAL" -ge 0 ] && [ "$VRAM_ATUAL" -lt "$LIMIAR_MB" ]; then
      echo "[wrapper] fila ociosa, VRAM ${VRAM_ATUAL} MiB < limiar ${LIMIAR_MB} MiB → slot :9084 p/ CPU"
      SLOT9084_SKIP_QUEUE_GUARD=1 SLOT9084_ACTOR=render-com-vram "$TOGGLE" cpu   # wrapper já checou a fila
      MUDOU=1
      MUDOU_RESUMO=1
    else
      echo "[wrapper] AVISO: fila ociosa mas VRAM ${VRAM_ATUAL} MiB >= limiar ${LIMIAR_MB} MiB — não mexo" >&2
      echo "[wrapper] AVISO: algo grande residente fora da fila; se o render apertar, rode: $TOGGLE cpu" >&2
    fi
  else
    echo "[wrapper] AVISO: fila do ComfyUI OCUPADA no início — não mexo no slot (render já em curso?)" >&2
  fi
elif [ "$MODO" = "cpu" ]; then
  echo "[wrapper] slot :9084 já está em CPU — não mexo"
else
  echo "[wrapper] AVISO: slot :9084 DOWN ($MODO) — tentando subir em CPU p/ não roubar VRAM do render"
  SLOT9084_SKIP_QUEUE_GUARD=1 SLOT9084_ACTOR=render-com-vram "$TOGGLE" cpu && { MUDOU=1; MUDOU_RESUMO=1; } || true
fi

VRAM_PRE=$(vram_mib)

# (3) o comando real
set +e
"$@"
RC=$?
set -e

# (4) restore acontece via trap de EXIT (cobre morte/interrupt também)
restore

# (5) resumo
VRAM_DEPOIS=$(vram_mib)
echo ""
echo "=== render-com-vram: resumo ==="
echo "  comando:              $*"
echo "  exit code do comando: $RC"
echo "  slot mudou p/ CPU?:   $([ "$MUDOU_RESUMO" = 1 ] && echo sim || echo não)"
echo "  slot restaurado?:     $("$TOGGLE" mode)"
echo "  VRAM antes/pre/depois: ${VRAM_ANTES} / ${VRAM_PRE} / ${VRAM_DEPOIS} MiB"
exit "$RC"
