#!/usr/bin/env bash
# restart-stack.sh — relançamento canônico TOTAL (9 slots LLM + 2 daemons needle)
# FONTE: reference/stack-final-flags.json (NUNCA o manifesto stale, NUNCA memória).
# Idempotente: pula porta com /health 200. Tudo desanexado (setsid).
# Uso: bash restart-stack.sh   (pós-reboot, pós-incidente, pós-stale-config)
set -u
BIN="{{HOME}}/llama-cpp-master/bin/llama-server"  # COROADO 2026-12-10: master suporta qwen4exp (casa 0420fda89 nao)
MDL="{{WORKSPACE}}/modelos LLM"
QAD="{{WORKSPACE}}/modelos LLM/filtragem"
NDL="{{WORKSPACE}}/programas de apoio/opencode/tools/needle2/needle"
NDT="{{WORKSPACE}}/programas de apoio/opencode/tools/needle2"
CFG="{{WORKSPACE}}/programas de apoio/opencode/config/opencode/tools/needle2"
mkdir -p /tmp/opencode
# ── POLÍTICA COMFYUI (2026-09-21) — copiada de start-stack.sh (topo) ──
comfy_ativo() {
  ss -ltn 2>/dev/null | grep -qE ":(8188|8189|8188[0-9]) " && return 0
  [ -f "/tmp/opencode/.comfy-force" ] && return 0
  pgrep -afi "comfy|confy" 2>/dev/null | grep -vqE "bash|stack-guard|grep" && return 0
  return 1
}
# ── KNOB DO LAYOUT — TRAVADO EM CPU-PURO (DOUTRINA DO DONO 20/10) ──
# [doutrina-todos-cpu]: "todos moram em CPU" — a GPU é do render/ComfyUI 100%, SEMPRE.
# O MODO-B GPU dos slots LLM morreu pela doutrina (ngl 24/36 = curiosidade acadêmica:
# benchmarks/2026-10-20-aceleracao-ud35b-decode.md). comfy_ativo() permanece definida
# acima apenas para coordenação futura de render — NUNCA mais decide device de LLM.
NGL8083="0"; NGL_SMALL="0"; DEVMODE=""
MODO="CPU-PURO (doutrina 20/10: todos os LLM em CPU; GPU=render)"
echo "[layout-knob] $MODO (NGL8083=$NGL8083 NGL_SMALL=$NGL_SMALL DEVMODE='$DEVMODE')"
up() { curl -s -m 2 -o /dev/null -w "%{http_code}" "http://127.0.0.1:$1/health" 2>/dev/null || echo 000; }
launch() { local p="$1"; shift
  if [ "$(up "$p")" = "200" ]; then echo "slot $p UP, pulando"; return 0; fi
  setsid nohup "$BIN" "$@" > "/tmp/opencode/slot-$p.log" 2>&1 < /dev/null & disown
  echo "slot $p lançado pid $!"; }
waitup() { local p="$1" n="${2:-150}" i c
  for i in $(seq 1 "$n"); do c="$(up "$p")"
    if [ "$c" = "200" ]; then echo "slot $p UP"; return 0; fi; sleep 2; done
  echo "slot $p TIMEOUT (ver /tmp/opencode/slot-$p.log)"; return 1; }
needleup() { local p="$1" t="$2"
  if curl -s -m 5 -o /dev/null -X POST "http://127.0.0.1:$p/complete" -H 'Content-Type: application/json' -d '{"input":"ping"}'; then echo "needle $p OK"; return 0; fi
  setsid nohup "$NDL" --serve --port "$p" --tools "$t" > "/tmp/opencode/needle-$p.log" 2>&1 < /dev/null & disown
  sleep 3
  curl -s -m 10 -o /dev/null -X POST "http://127.0.0.1:$p/complete" -H 'Content-Type: application/json' -d '{"input":"ping"}' && echo "needle $p OK" || { echo "needle $p FALHOU"; return 1; }; }
KV="--cache-type-k q4_0 --cache-type-v q4_0"
# knob -t8: achado cientista 18/10 (t36 colapsou 30x pós-reboot; t8=8,0 t/s; relatório 2026-10-18-bateria-35b)
# modelo: unsloth UD-IQ2_XXS (sucessor R28, 18/10) — bart-novo era build-fantasma 9,78GB (reserva-auditoria em filtragem/)
# COROADO Qwen4 2026-12-10 (ordem dono): binario master p/ qwen4exp; ctx 65536 (KV looped)
launch 8083 -m "$MDL/Qwen4-35B-A3B-GSQ-RCO-IQ2_S-00001-of-00002.gguf" --port 8083 --host 127.0.0.1 -t 8 -c 65536 -np 1 -b 2048 -ub 512 -ngl $NGL8083 -dev none $DEVMODE $KV --jinja --temp 0.6 --top-p 0.95 --top-k 20 --chat-template-kwargs '{"reasoning_effort":"low"}'
launch 9084 -m "$MDL/RWKV7-G1d-0.4B-Instruct-FP16.gguf" --port 9084 --host 127.0.0.1 -c 1048576 -np 1 -ngl 0 -dev none --prio 2 --mlock
launch 9093 -m "$MDL/SmolLM2-360M-Instruct-Q8_0.gguf" --port 9093 --host 127.0.0.1 -c 4096 -np 1 --flash-attn on -b 512 -ngl 0 -dev none $KV --jinja --temp 0.6
launch 9086 -m "$MDL/LFM2.5-1.2B-Thinking-ToMoE-Q4_K_M.gguf" --port 9086 --host 127.0.0.1 -c 128000 -np 1 --flash-attn on -b 512 -ngl 0 -dev none $KV --jinja --temp 0.05 --reasoning off --reasoning-budget 0
launch 9088 -m "$MDL/MiniCPM-V-4_7-1B-IQ4_XS.gguf" --port 9088 --host 127.0.0.1 -c 131072 -np 1 --flash-attn on -b 512 -ngl $NGL_SMALL -dev none $DEVMODE $KV --jinja --temp 0.6
launch 9090 -m "$MDL/MiniCPM5-2B-Q4_K_M.gguf" --port 9090 --host 127.0.0.1 -c 32768 -np 1 --flash-attn on -b 512 -ngl 0 -dev none $KV --jinja --temp 0.6
# SLOT 9092 VAGO (20/10, ordem do dono: V-4.7 em 1 porta; 4B voltou ao :9095 executor;
# relay/ágil coberto pelo :9090 MiniCPM5-2B-Q4KM — 15,5 t/s GBNF-natural 10/10)
# SLOT 9098 PROMOVIDO (18/10, gate humano do dono): MiniCPM5-2B-Q4_K_M substitui
# Noema-2B.Q4_K_S (SUBSTITUIDO-DESCONTINUADO, peso morto — arquivo excluído, sha256
# no manifesto/exclusoes). Crivo 18/10: B 4/7 vs 3/7, T6 0,3s GPU (recorde da frota),
# T2 poison 3/3+1/1, T6/T11 byte-exatos, ctx_header 131072. Slot CPU: -ngl 0.
launch 9098 -m "$MDL/MiniCPM5-1B-Q4_K_M.gguf" --port 9098 --host 127.0.0.1 -c 32768 -np 1 --flash-attn on -b 512 -ngl 0 -dev none $KV --grammar-file "$MDL/json-strict.gbnf" --jinja
# SLOT 9095 PROMOVIDO (20/10, gate humano do dono): MiniCPM-V-4_7-1B-IQ4_XS = EXECUTOR F4
# (dupla promocao: tambem :9088 proposer — gate do dono). Crivo 6/7 CPU+GPU, T6 0,22s GPU,
# decode ~162 t/s GPU, ctx 256k, visao texto OK; torre VISUAL requer mmproj + runtime ollama
# (limitação declarada — builds da casa nao reconhecem tipo minicpmv4_7).
# Slot antes: Qwen3.5-4B (reinserido no :9092 como RELAY GPU por ordem do dono 20/10).
launch 9095 -m "$MDL/Qwen3.5-4B-UD-IQ3_XXS.gguf" --port 9095 --host 127.0.0.1 -c 32768 -np 1 --flash-attn on -b 512 -ngl $NGL_SMALL -dev none $DEVMODE $KV --jinja --temp 0.6
# SLOT 9094 EMBEDDER (fix 19/10: faltava no relançamento — stop+restart deixava o RAG
# do bibliotecário cego; config = /proc vivo PID 1175 + start-stack gerado)
launch 9094 -m "$MDL/Qwen3-Embedding-0.6B-Q8_0.gguf" --port 9094 --host 127.0.0.1 -c 2048 -np 1 --flash-attn on -b 512 -ngl 0 -dev none $KV --jinja --temp 0.0 --embedding --pooling last
# SLOT 9188 VISAO-EDGE (binário ollama /usr/lib/ollama/llama-server + mmproj — builds casa não reconhecem minicpmv4_7)
BIN_9188="/usr/lib/ollama/llama-server"
MMPROJ_9188="$MDL/mmproj-model-f16.gguf"
if curl -sf -m 2 "http://127.0.0.1:9188/health" >/dev/null 2>&1; then
  echo "[9188] já ativo — skip"
elif [ -x "$BIN_9188" ] && [ -f "$MMPROJ_9188" ]; then
  (setsid nohup "$BIN_9188" -m "$MDL/MiniCPM-V-4_7-1B-IQ4_XS.gguf" --mmproj "$MMPROJ_9188" --port 9188 --host 127.0.0.1 -c 8192 -np 1 -b 512 --jinja --temp 0.1 -ngl 0 > /tmp/opencode/slot-9188.log 2>&1 < /dev/null & disown)
  echo "[9188] visao-edge lançado (binário ollama)"
else
  echo "[9188] FALHA — binário ollama ou mmproj ausente"
fi

# GUARD :9085/:9087 (REQ-3, descomissionado 17/10; ordem do dono 18/10): intencionalmente
# DOWN — judge-3B removido; validacao agora = JEV+LAYA (:9198). Manifesto: "nao re-adicionar".
if grep -qE '^[[:space:]]*(launch|waitup)[[:space:]]+9085([[:space:]]|$)' "$0"; then
  echo "GUARD VIOLADO: porta 9085 presente na launch list do start-stack (REQ-3: descomissionada, NUNCA re-adicionar) — abortando" >&2
  exit 1
fi
for p in 9084 9093 9086 9088 9090 9094 9095 9098 8083 9188; do waitup "$p" 150; done
# --- needle3 (cact, familia COMPOSICAO — porta-engine skill): porta propria :9100 ---
N3E="{{WORKSPACE}}/modelos LLM/engines/needle-3.0.1"
needle3up() { local p="$1" t="$2"
  if curl -s -m 5 -o /dev/null -X POST "http://127.0.0.1:$p/complete" -H 'Content-Type: application/json' -d '{"input":"ping"}'; then echo "needle3 $p OK"; return 0; fi
  ( cd "$N3E" && setsid nohup ./linux-x86_64/needle --model needle3.cact --tools "$t" --serve --port "$p" --threads 4 >> "$N3E/serve-stack-9100.log" 2>&1 < /dev/null & disown )
  sleep 5
  curl -s -m 10 -o /dev/null -X POST "http://127.0.0.1:$p/complete" -H 'Content-Type: application/json' -d '{"input":"ping"}' && echo "needle3 $p OK" || { echo "needle3 $p FALHOU"; return 1; }; }

needleup 8097 "$NDT/graph-tools.json"
needleup 9091 "$CFG/forja-tools.json"
needleup 9099 "$CFG/secretario-tools.json"
needle3up 9100 "$N3E/tools-jev.json"
echo "=== RESUMO ==="
for p in 8083 9084 9086 9088 9090 9093 9094 9095 9098 9188; do printf "%s:%s " "$p" "$(up "$p")"; done; echo
