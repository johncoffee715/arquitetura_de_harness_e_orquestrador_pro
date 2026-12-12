#!/bin/bash
# respawn.sh — relançamento canônico por-slot (FIX 2026-09-17, watchdog-STALE).
# ESCOLHA DOCUMENTADA (variante mais simples que respeita a fonte canônica única):
# full-stack via start-all-models.sh foi DESCARTADO porque (a) SERVER=
# {{DATA_DISK}}/llama.cpp-master/... inexistente (erro em logs/all-qwen.log), (b) a
# tabela MODELS referencia .gguf deletados (Qwen3.5-0.8B, LLMJudge, Qwen3.8-2B/9B,
# Qwen3-1.7B, LFM2.5-230M), e (c) start-stack.sh / stack-final-flags.json /
# llm-inventory.json citados no diagnóstico NÃO existem no disco. Fonte canônica
# única adotada: modelos LLM/manifesto_llm.json (slug+ctx+ngl+device por slot) +
# padrão de flags vivo em /proc/<pid>/cmdline dos slots saudáveis.
# wd.sh chama este script SEM args a cada slot DOWN; cada alvo tem guarda
# idempotente (sobe só o ausente, NUNCA mata processo alheio).
CANON_SERVER="{{WORKSPACE}}/programas de apoio/opencode/llama.cpp/bin/llama-server"
MODELS_DIR="{{WORKSPACE}}/modelos LLM"
WATCH_LOG_DIR="{{WORKSPACE}}/harness/state/watcher"
WD_LOG="{{WORKSPACE}}/harness/logs/wd-modular.log"
mkdir -p "$WATCH_LOG_DIR"
log() { echo "[$(date '+%F %T')] $*" >> "$WD_LOG"; }
health() { curl -sf -m 3 "http://127.0.0.1:$1/health" >/dev/null 2>&1; }
# Guarda-VRAM (ComfyUI da outra sessão): slots GPU (ngl!=0) só sobem com folga
# >= GPU_MIN_FREE_MB; sob pressão o relançamento é ADIADO (log + retry próximo
# ciclo), nunca disputa VRAM. Slots CPU (ngl 0) sempre podem voltar (custo zero).
GPU_MIN_FREE_MB=1500
vram_free_mb() { # imprime MB livres, ou -1 se rocm-smi indisponível (fail-open)
  local total used
  total=$(rocm-smi --showmeminfo vram 2>/dev/null | awk '/Total Memory/{print $NF}' | head -1)
  used=$(rocm-smi --showmeminfo vram 2>/dev/null | awk '/Total Used Memory/{print $NF}' | head -1)
  if [ -n "$total" ] && [ -n "$used" ] && [ "$total" -gt 0 ] 2>/dev/null; then
    echo $(( (total - used) / 1024 / 1024 ))
  else
    echo "-1"
  fi
}
launch() { # $1=port $2=file $3=ctx $4=ngl $5+=extra-args
  local PORT="$1" FILE="$2" CTX="$3" NGL="$4"; shift 4
  # MODO NÚCLEO (ComfyUI): só núcleo sobe; substituíveis ficam fora.
  # Sincronizado com stack-guard.sh via state file .comfy-mode (2026-09-22).
  local MODE="/tmp/opencode/.comfy-mode"
  if [ -f "$MODE" ]; then
    case " $PORT " in
      *" 9084 "*|*" 8097 "*|*" 9099 "*|*" 9094 "*) : # núcleo: segue fluxo
        ;;
      *) log "respawn: :$PORT skip — modo núcleo (ComfyUI ativo)"
         return 0 ;;
    esac
    if [ "$PORT" = "9084" ]; then
      NGL=0  # migra CPU: ComfyUI detém a MI50
    fi
  fi
  health "$PORT" && { log "respawn: :$PORT já saudável — pulando"; return 0; }
  if [ "$NGL" != "0" ]; then
    local FREE_MB
    FREE_MB=$(vram_free_mb)
    if [ "$FREE_MB" -ge 0 ] && [ "$FREE_MB" -lt "$GPU_MIN_FREE_MB" ]; then
      log "respawn: :$PORT ADIADO — VRAM livre ${FREE_MB}MB < ${GPU_MIN_FREE_MB}MB (ComfyUI/outra sessão?); retry próximo ciclo"
      return 1
    fi
  fi
  if pgrep -f -- "llama-server.*--port $PORT" >/dev/null 2>&1; then
    log "respawn: :$PORT já em (re)inicialização (PID próprio/antigo) — pulando, SEM kill"
    return 0
  fi
  if ss -tln 2>/dev/null | grep -q "127.0.0.1:$PORT"; then
    log "respawn: :$PORT ocupada por processo estranho sem saúde — SEM kill (política); pular"
    return 1
  fi
  if [ ! -f "$MODELS_DIR/$FILE" ]; then
    log "respawn: :$PORT .gguf ausente ($FILE) — não há o que lançar; pular"
    return 1
  fi
  log "respawn: subindo :$PORT ($FILE ctx=$CTX ngl=$NGL)"
  setsid "${LLAMA_BIN:-$CANON_SERVER}" -m "$MODELS_DIR/$FILE" --port "$PORT" --host 127.0.0.1 \
    -c "$CTX" -np 1 -b 512 -ngl "$NGL" -dev none \
    --flash-attn on --cache-type-k q4_0 --cache-type-v q4_0 --jinja "$@" \
    >> "$WATCH_LOG_DIR/llama-$PORT.log" 2>&1 < /dev/null & disown
  log "respawn: :$PORT lançado PID $!"
}
# 9084 RWKV7-G1d-0.4B (GPU, ctx 1048576) · 9088 Llama-3.2-1B (GPU, ctx 131072).
# 9086 LFM2.5-1.2B-Thinking (CPU, ctx 128000) — --flash-attn on OBRIGATÓRIO
#   (q4_0 V-cache exige FA neste build; manifesto "flash false" REFUTADO 2026-09-18)
#   + --reasoning off --reasoning-budget 0 (thinking-only sem isso; relay/GBNF
#   precisa de content direto; --chat-template-kwargs enable_thinking DEPRECATED).
# 9092 SmolLM2-1.7B (CPU, ctx 32768; servidor capa p/ 8192 train — benigno).
# 9093 SmolLM2-360M (CPU, ctx 4096). 9094 Qwen3-Embedding (CPU, ctx 2048).
# 9097 Embedding-GPU DESCONTINUADO 2026-09-18 (ordem usuário): política CPU-only
#   p/ embeddings — processo desligado, fora do respawn e do watchdog. :9094 CPU
#   é o único embedder canônico (0 VRAM, tempo-real).
# 9085/9087: .gguf deletados do disco — sem relançamento possível (ver decision-log).
# 9084 RWKV7: ngl=0 (CPU). Fonte canônica = manifesto_llm.json (fisica_inferencia.ngl,
# commit c377ac2c). O 999 aqui era a TABELA STALE de 17/09 e ganhava todo boot
# pós-reboot, porque o gate /tmp/opencode/.comfy-mode (tmpfs) morre no reboot.
# Custo medido: prefill CPU 906,6 t/s > o "GPU" 530,4 t/s em estado GTT carregado;
# devolve ~800 MiB de VRAM + ~910 MB de GTT pro torch. Decisão GM 2026-09-28: CPU-sempre.
launch 9084 "RWKV7-G1d-0.4B-Instruct-FP16.gguf" 1048576 0
LLAMA_BIN="{{WORKSPACE}}/programas de apoio/opencode/llama.cpp/bin/llama-server-v07" launch 9088 "MiniCPM-V-4_7-1B-IQ4_XS.gguf" 131072 0 --temp 0.6 --mmproj "$MODELS_DIR/mmproj-model-f16.gguf"
launch 9090 "MiniCPM5-2B-Q4_K_M.gguf" 32768 0 --temp 0.6
launch 9086 "LFM2.5-1.2B-Thinking-ToMoE-Q4_K_M.gguf" 128000 0 --temp 0.05 --reasoning off --reasoning-budget 0
launch 9095 "Qwen3.5-4B-UD-IQ3_XXS.gguf" 32768 0 --temp 0.6
launch 9093 "SmolLM2-360M-Instruct-Q8_0.gguf" 4096 0 --temp 0.6
launch 9094 "Qwen3-Embedding-0.6B-Q8_0.gguf" 2048 0 --temp 0.0 --embedding --pooling last
launch 9098 "MiniCPM5-1B-Q4_K_M.gguf" 32768 0 --temp 0.6 --grammar-file "$MODELS_DIR/json-strict.gbnf"
# 8083 GM 35B (CPU t8, achado cientista 18/10; doutrina CPU-puro 20/10; -dev none 22/10):
# bloco dedicado — launch() compartilhado hardcode -b 512 (8083 precisa -b 2048 -ub 512)
# 8083 GM 35B — COROADO QWEN4-35B-A3B (2026-12-10, ordem do dono, modo autonomo):
# build master (qwen4exp) em {{HOME}}/llama-cpp-master/bin; shard2 (n-gram
# Q8_0) eh symlink ao lado do gguf; ctx 65536 (looped layers guardam KV por passe:
# 262144 precisaria ~14.5GB KV + modelo 13.4 + ngram — OOM risk em 46GB RAM).
MODELF="$MODELS_DIR/Qwen4-35B-A3B-GSQ-RCO-IQ2_S-00001-of-00002.gguf"
# fs sdb (btrfs) intermitente em janelas: [ -f ] falha por minutos durante
# ondas de instabilidade do disco → retry com backoff ANTES de desistir
# (sintoma 2026-12-10/11: slot morria por SIGBUS no mmap e o guard negava
# o respawn dentro da mesma janela).
if ! health 8083 && ! pgrep -f -- "llama-server.*--port 8083" >/dev/null 2>&1; then
  for attempt in 1 2 3 4 5 6; do
    [ -f "$MODELF" ] && break
    log "respawn: :8083 gguf ausente (t${attempt}/6) — fs sdb intermitente? aguardando 15s"
    sleep 15
  done
  if [ -f "$MODELF" ]; then
    log "respawn: subindo :8083 (QWEN4-35B-A3B GM, CPU t8, -dev none, ctx 65536)"
    setsid {{HOME}}/llama-cpp-master/bin/llama-server \
      -m "$MODELF" --port 8083 --host 127.0.0.1 \
      -t 8 -c 65536 -np 1 -b 2048 -ub 512 -ngl 0 -dev none --flash-attn on \
      --cache-type-k q4_0 --cache-type-v q4_0 --jinja --temp 0.6 --top-p 0.95 --top-k 20 \
      --chat-template-kwargs '{"reasoning_effort":"low"}' \
      >> "$WATCH_LOG_DIR/llama-8083.log" 2>&1 < /dev/null & disown
    log "respawn: :8083 Qwen4 lancado PID $!"
  else
    log "respawn: :8083 gguf ausente apos 6x15s — ciclo desistido (proximo ciclo tenta)"
  fi
fi
log "respawn canônico concluído (7 slots idempotentes + guarda-VRAM 1500MB p/ GPU)"
