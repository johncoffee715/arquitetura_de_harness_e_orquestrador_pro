#!/usr/bin/env bash
# slot-rwkv7-cpu-gpu.sh — toggle GPU/CPU do slot RWKV7 :9084 (ingestor/tálamo).
#
# POR QUE EXISTE (política aprovada pelo usuário 2026-09-27):
#   "RWKV7 do slot :9084 podemos rotear para cpu durante o uso do comfyui"
#   Com -ngl 999 o slot sobe ~100% dos pesos fp16 (910.442.656 B, ~868 MiB)
#   + buffers para a MI50. Essa VRAM é alocada FORA do torch: o ComfyUI não
#   vê, não conta, não libera — some do orçamento de render em TODO render
#   (orçamento R28 do comfyui-jev fecha 16 GB contando cada MiB). Durante um
#   render o slot tem que estar em -ngl 0 (CPU); fora de render volta a GPU.
#
# O QUE CUSTA ficar em CPU: prefill/decode mais lentos (medido 2026-09-27:
#   GPU  6,4 ms/tok prompt-eval / 9,4 ms/tok decode
#   CPU 16,8 ms/tok prompt-eval / 26,9 ms/tok decode  → ~2,6-2,9x mais lento,
#   absoluto ~10-27 ms/tok num modelo 0.4B — irrelevante p/ RAG do ingestor
#   e BARATO perto de 868 MiB devolvidos ao render). Detalhes no estado
#   persistido e no relatório da task.
#
# O QUE **NÃO** FAZ (limites de escopo, deliberados):
#   - NÃO desliga o slot (9084 é núcleo "critical"; em CPU continua servindo).
#   - NÃO mata com -9, NUNCA: SIGTERM (≤15 s) → SIGINT (≤10 s) → FALHA ALTA.
#   - NÃO altera o vault, NÃO mexe no ComfyUI, NÃO submete prompt, NÃO usa GPU.
#   - NÃO edita launchers versionados (start-stack.sh/respawn.sh/stack-guard.sh).
#     Gap conhecido reportado ao GM: start-stack.sh:87 lança 9084 -ngl 999
#     hardcode e gpu_slot_skip() (:63) nunca é chamada — comfy_entrar()
#     (stack-guard.sh:51) pode religar o slot na GPU no meio de um render se
#     .comfy-mode ainda não existia. Este toggle cobre o caminho wrapper.
#
# USO:
#   slot-rwkv7-cpu-gpu.sh status   — PID, /health, -dev/-ngl, VRAM sysfs, fila
#                                    ComfyUI, estado persistido, veredito.
#   slot-rwkv7-cpu-gpu.sh cpu      — garante -ngl 0 (idempotente). Espera a
#                                    fila do ComfyUI esvaziar (loop 60 s até
#                                    20 min) antes de tocar no slot.
#   slot-rwkv7-cpu-gpu.sh gpu      — garante -ngl 999 (idempotente). MESMO
#                                    guard de fila: nunca transição durante
#                                    render (mudaria s/it de crivo em curso).
#   slot-rwkv7-cpu-gpu.sh auto     — fila OCUPADA → vai p/ CPU e registra
#                                    ("registrado p/ voltar"); fila vazia →
#                                    não mexe. (É o modo política: mudar DURANTE
#                                    render é o aprovado pelo usuário.)
#   slot-rwkv7-cpu-gpu.sh mode     — imprime uma palavra: gpu|cpu|down (uso
#                                    interno do render-com-vram.sh).
#
# SEGURANÇA DO CAMINHO DE VOLTA ("voltar a GPU é obrigatório e verificado"):
#   - Estado anterior gravado em /tmp/opencode/slot9084-state.json ANTES de
#     cada transição; restore_pending=true enquanto um retorno gpu não
#     confirmar. `status` acusa EM VERMELHO: slot DOWN, restore pendente ou
#     CPU sem pedido registrado (anomalia).
#   - Se o slot não subir, o script grita (stderr + log) e imprime o COMANDO
#     MANUAL de religamento; NÃO tenta adivinar nem usa -9.
#   - Watchdogs vivos (wd.sh 30 s / stack-guard.sh 60 s): relançamento é
#     verificado por ESTADO FINAL (/health + /proc/<pid>/cmdline), não por
#     "meu PID" — se um watchdog vencer a corrida e subir ngl errado, o
#     veredito aqui é FALHA ALTA, nunca silêncio.
#
# Dependências: bash 4.4+ (mapfile -d), curl, python3 (JSON da fila),
#   /sys/class/drm/card1/device/mem_info_vram_used (rocm-smi NÃO funciona aqui).
set -uo pipefail

PORT=9084
MODEL_NAME="RWKV7-G1d-0.4B-Instruct-FP16.gguf"
MODELS_DIR="{{WORKSPACE}}/modelos LLM"
BIN_WRAPPER="{{WORKSPACE}}/programas de apoio/opencode/llama.cpp/bin/llama-server"
VRAM_SYSFS="/sys/class/drm/card1/device/mem_info_vram_used"
STATE_FILE="/tmp/opencode/slot9084-state.json"
TOGGLE_LOG="/tmp/opencode/slot9084-toggle.log"
LAUNCH_LOG="/tmp/opencode/slot9084-launch.log"
LOCK_FILE="/tmp/opencode/slot9084-toggle.lock"
COMFY_URL="${COMFY_URL:-http://127.0.0.1:8189}"
COMFY_MODE_FILE="/tmp/opencode/.comfy-mode"
PGREP_RE='llama-server\.real.*RWKV7.*--port 9084'
# Env p/ uso interno do render-com-vram.sh (que já checou a fila sozinho):
# SLOT9084_SKIP_QUEUE_GUARD=1 pula a espera-de-fila em `cpu`/`gpu`.
RED=$'\033[1;31m'; GREEN=$'\033[1;32m'; YEL=$'\033[1;33m'; BOLD=$'\033[1m'; RST=$'\033[0m'

log()  { printf '[%s] %s\n' "$(date '+%F %T')" "$*" >> "$TOGGLE_LOG"; }
say()  { printf '%s\n' "$*"; }
die()  { printf '%sERRO FATAL:%s %s\n' "$RED" "$RST" "$*" >&2; log "FALHA: $*"; exit "${3:-1}"; }
vram_used() { cat "$VRAM_SYSFS" 2>/dev/null || echo -1; }
vram_mib()  { local v; v=$(vram_used); [ "$v" -ge 0 ] 2>/dev/null && echo $((v/1048576)) || echo -1; }

slot_pid() { pgrep -f -- "$PGREP_RE" 2>/dev/null | head -1; }

slot_health() { curl -sf -m 3 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; }

# cmdlines: imprime args do PID vivos, NUL→espaço; $1=pid
slot_args_str() { tr '\0' ' ' < "/proc/$1/cmdline" 2>/dev/null | sed 's/ $//'; }

# ngl atual: 999|<n> (qualquer n>0 = GPU), 0 = CPU, vazio = sem slot
slot_ngl() {
  local pid; pid=$(slot_pid); [ -n "$pid" ] || { echo ""; return; }
  local a=() i
  mapfile -d '' -t a < "/proc/$pid/cmdline" 2>/dev/null || { echo ""; return; }
  for ((i=0; i<${#a[@]}; i++)); do
    if [ "${a[$i]}" = "-ngl" ] && (( i+1 < ${#a[@]} )); then echo "${a[$((i+1))]}"; return; fi
  done
  echo ""
}

slot_mode() { # gpu|cpu|down
  local n; n=$(slot_ngl)
  [ -z "$n" ] && { echo "down"; return; }
  [ "$n" = "0" ] && echo "cpu" || echo "gpu"
}

# ngl do PID informado (parse NUL-safe do cmdline; "" se não achar)
ngl_of_pid() {
  tr '\0' '\n' < "/proc/$1/cmdline" 2>/dev/null | grep -A1 -- '-ngl' | tail -1
}

# fila comfy: "idle" | "busy" | "unreachable"
# ENDURECIDO 2026-09-27: sob render pesado o /queue do ComfyUI pode não
# responder em 5 s (medido: leituras intermitentes falham durante Wan 2.2).
# Recusa de conexão (ComfyUI fora) = nenhuma render possível → idle.
# Timeout/servo lento = render pode estar em curso → 3 tentativas e, se
# persistir, "busy" (CONSERVADOR: nunca abre a gate de transição por falha
# de leitura). unreachable resta apenas p/ respostas não-JSON.
queue_state() {
  local out rc try
  for try in 1 2 3; do
    out=$(curl -sf -m 5 "$COMFY_URL/queue" 2>/dev/null); rc=$?
    if [ $rc -eq 0 ]; then
      printf '%s' "$out" | python3 -c '
import json,sys
try: q=json.load(sys.stdin)
except Exception: print("unreachable"); raise SystemExit
r=len(q.get("queue_running",[])); p=len(q.get("queue_pending",[]))
print("busy" if (r or p) else "idle")'
      return
    fi
    # 7=connection refused (ComfyUI fora: nada renderizando) → idle legítimo
    [ $rc -eq 7 ] && { echo "idle"; return; }
    [ $try -lt 3 ] && sleep 3
  done
  echo "busy"   # timeouts persistentes: conservador — como se houvesse render
}

# Guard de fila p/ transições manuais (cpu/gpu): nunca tocar durante render.
wait_queue_idle() {
  local i st
  for ((i=1; i<=20; i++)); do
    st=$(queue_state)
    case "$st" in
      idle|unreachable) return 0 ;;
      busy) say "${YEL}[guard] Fila ComfyUI ocupada — esperando (60 s; tentativa $i/20)${RST}"; log "guard: fila ocupada, esperando (60s, $i/20)"; sleep 60 ;;
    esac
  done
  die "Fila ComfyUI ocupada há 20 min — abortando transição (não toco em slot durante render). Comando manual p/ quando a fila esvaziar: $0 $1" "guard" 4 "$1"
}

# ---- estado persistido ----
save_state() { # $1=current_mode $2=prev_mode $3=ngl $4=pid $5=actor $6=note $7=restore_pending(0/1)
  mkdir -p /tmp/opencode
  local ts vram note esc
  ts=$(date '+%F %T'); vram=$(vram_used)
  note=$(printf '%s' "$6" | sed 's/\\/\\\\/g; s/"/\\"/g')
  printf '{"ts":"%s","current":"%s","prev":"%s","ngl":%s,"pid":%s,"actor":"%s",\n "vram_bytes":%s,"restore_pending":%s,\n "comfy_mode_file":%s,"note":"%s"}\n' \
    "$ts" "$1" "$2" "${3:-null}" "${4:-null}" "$5" "$vram" "$7" \
    "$([ -f "$COMFY_MODE_FILE" ] && echo true || echo false)" "$note" > "$STATE_FILE"
  log "estado: current=$1 prev=$2 ngl=$3 pid=$4 actor=$5 restore_pending=$7 — $6"
}

show_state() {
  [ -f "$STATE_FILE" ] || { say "  (sem estado persistido — primeira execução)"; return 0; }
  python3 - "$STATE_FILE" <<'PY' 2>/dev/null || say "  (estado ilegível)"
import json,sys
try:
    s=json.load(open(sys.argv[1]))
except Exception:
    print("(estado ilegível)"); raise SystemExit
print(f"  current={s.get('current')} prev={s.get('prev')} ngl={s.get('ngl')} pid={s.get('pid')}")
print(f"  actor={s.get('actor')} ts={s.get('ts')} vram_bytes={s.get('vram_bytes')} restore_pending={s.get('restore_pending')}")
print(f"  comfy_mode_file={s.get('comfy_mode_file')} note={s.get('note')}")
PY
}

# ---- parada branda (JAMAIS -9) ----
stop_slot() { # $1=pid
  local pid="$1" waited sig i
  for sig in TERM INT; do
    # kill-safety: reconfirma identidade do PID antes de cada sinal (anti PID-reuso)
    if ! tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q "RWKV7.*--port $PORT"; then
      return 0   # já morreu (ou não é mais ele) — nada a sinalizar
    fi
    log "stop: SIG$sig → PID $pid"
    kill -s "$sig" "$pid" 2>/dev/null || return 0
    waited=0
    case "$sig" in TERM) i=15 ;; INT) i=10 ;; esac
    while [ $waited -lt $i ]; do
      kill -0 "$pid" 2>/dev/null || { log "stop: PID $pid encerrou após SIG$sig (${waited}s)"; return 0; }
      sleep 1; waited=$((waited+1))
    done
    say "${YEL}[stop] PID $pid sobreviveu a SIG$sig — escalando sinal${RST}"
  done
  return 1
}

# ---- relançamento: fidelidade ao cmdline VIVO; template canônico se down ----
build_args() { # $1=ngl_alvo; imprime array "arg" por linha
  local pid ngl="$1" a=() i swapped=0
  pid=$(slot_pid)
  if [ -n "$pid" ] && [ -r "/proc/$pid/cmdline" ]; then
    mapfile -d '' -t a < "/proc/$pid/cmdline"
    a[0]="$BIN_WRAPPER"                      # sobe via wrapper (LD_LIBRARY_PATH)
    for ((i=0; i<${#a[@]}; i++)); do
      if [ "${a[$i]}" = "-ngl" ] && (( i+1 < ${#a[@]} )); then
        a[$((i+1))]="$ngl"; swapped=1
      fi
    done
    [ "$swapped" = 1 ] || a+=(-ngl "$ngl")   # cmdline sem -ngl: acrescenta
  else
    # template canônico = cmdline vivo medido 2026-09-27 (start-stack.sh:87)
    a=("$BIN_WRAPPER" -m "$MODELS_DIR/$MODEL_NAME" --port "$PORT" --host 127.0.0.1 \
       -c 1048576 -np 1 -b 512 -ngl "$ngl" -dev Vulkan0 \
       --cache-type-k q4_0 --cache-type-v q4_0 --jinja)
  fi
  printf '%s\n' "${a[@]}"
}

manual_cmd() { # $1=ngl_alvo — linha pronta p/ copiar/colar
  local args
  mapfile -t args < <(build_args "$1")
  printf '%q ' "${args[@]}"; printf ' >> %s 2>&1 &\n' "$LAUNCH_LOG"
}

launch_and_verify() { # $1=ngl_alvo $2=actor $3=note
  local ngl="$1" actor="$2" note="$3" args pid try health owner_args binderr
  for try in 1 2 3; do
    mapfile -t args < <(build_args "$ngl")
    log "launch: tentativa $try ngl=$ngl — ${args[*]:0:80}..."
    # exec 9>&-: o filho NÃO herda o fd do flock (lição start-all-models.sh:125
    # — sem isso o servidor eterno segura o lock e bloqueia todo toggle futuro)
    setsid bash -c 'exec 9>&-; exec "$@"' _ "${args[@]}" >> "$LAUNCH_LOG" 2>&1 < /dev/null & pid=$!
    disown "$pid" 2>/dev/null || true
    health=0
    for _ in $(seq 1 90); do   # até 90 s p/ load (medido: <6 s em quente)
      if slot_health; then
        # estado FINAL: quem quer que esteja servindo, tem que ser RWKV7 ngl=$ngl
        local owner
        owner=$(slot_pid)
        owner_args=$(slot_args_str "$owner")
        if [ -n "$owner" ] && printf '%s' "$owner_args" | grep -q "RWKV7" && \
           [ "$(ngl_of_pid "$owner")" = "$ngl" ]; then
          health=1; break
        elif [ -n "$owner" ]; then
          # saudável mas ngl errado → watchdog venceu a corrida: FALHA ALTA
          say "${RED}${BOLD}FALHA CRITICA:${RST} :$PORT subiu com args alheios (esperado -ngl $ngl):${RST}"
          say "  $owner_args"
          log "verify: ngl errado no ar (esperava $ngl) — sabotado por watchdog?"
          save_state "$(slot_mode)" "$(slot_mode)" "$ngl" "$(slot_pid)" "$actor" "FALHA: relançamento saiu com -ngl divergente do pedido" 1
          die "Relançamento divergente — corriga manualmente: $(manual_cmd "$ngl")" verify 3
        fi
      fi
      # bind falhou (porta ocupada por estranho) → falha ALTA imediata
      if ! kill -0 "$pid" 2>/dev/null && ! slot_health; then
        binderr=$(tail -5 "$LAUNCH_LOG" 2>/dev/null | grep -iE "bind|address already|port" | tail -1)
        if [ -n "$binderr" ] && ss -tln 2>/dev/null | grep -q "127.0.0.1:$PORT"; then
          say "${RED}${BOLD}FALHA CRITICA:${RST} porta $PORT ocupada por processo estranho — slot NÃO subiu."
          [ -n "$binderr" ] && say "  evidência: $binderr"
          log "verify: bind falhou (porta ocupada) — $binderr"
          save_state "down" "down" "$ngl" "" "$actor" "FALHA: porta $PORT ocupada por estranho; slot DOWN" 1
          die "Porta ocupada. Manual: $(manual_cmd "$ngl")  (log: $LAUNCH_LOG)" bind 3
        fi
        break   # morreu sem bind-error → retry
      fi
      sleep 1
    done
    [ "$health" = 1 ] && { log "verify: OK ngl=$ngl pid=$(slot_pid)"; return 0; }
    [ $try -lt 3 ] && { say "${YEL}[launch] tentativa $try falhou — novo cheque em 10 s${RST}"; sleep 10; }
  done
  save_state "down" "down" "$ngl" "" "$actor" "FALHA: 3 tentativas de subir ngl=$ngl; slot DOWN" 1
  say "${RED}${BOLD}FALHA CRITICA: slot :$PORT NÃO subiu (ngl $ngl) —restore de GPU é OBRIGATÓRIO e falhou.${RST}"
  say "  log do lançamento: $LAUNCH_LOG (últimas 5 linhas abaixo)"
  tail -5 "$LAUNCH_LOG" 2>/dev/null | sed 's/^/    /'
  die "Comando manual: $(manual_cmd "$ngl")" launch 3
}

# ---- transição núcleo ----
transition() { # $1=ngl_alvo(0|999) $2=modo_alvo(cpu|gpu) $3=actor $4=note $5=skip_guard(0|1)
  local ngl="$1" modo="$2" actor="$3" note="$4" skip="$5" pid prev pid_now v0 v1
  pid=$(slot_pid)
  prev=$(slot_mode)
  if [ "$prev" = "$modo" ] && slot_health; then
    say "${GREEN}[toggle] slot :$PORT já está em $modo (ngl $ngl) — idempotente, nada a fazer.${RST}"
    save_state "$modo" "$prev" "$(slot_ngl)" "$pid" "$actor" "idempotente — $note" 0
    return 0
  fi
  [ "$skip" = 0 ] && wait_queue_idle "$2"
  v0=$(vram_used)
  if [ -n "$pid" ]; then
    stop_slot "$pid" || die "PID $pid não encerrou com SIGTERM/SIGINT — NÃO uso -9. Estado preservado; intervenção manual necessária (kill autorizado é decisão do GM)." stop 2
  fi
  # estado ANTES de subir: se o relançamento falhar, o arquivo conta a história
  save_state "down" "$prev" "$ngl" "" "$actor" "transição $prev→$modo em curso ($note)" 1
  launch_and_verify "$ngl" "$actor" "$note"
  pid_now=$(slot_pid); v1=$(vram_used)
  save_state "$modo" "$prev" "$ngl" "$pid_now" "$actor" "$note — VRAM $v0→$v1 B (delta $((v1-v0)) B)" 0
  say "${GREEN}[toggle] slot :$PORT agora em $modo (ngl $ngl, PID $pid_now) — VRAM sysfs: $v0 → $v1 B (delta $((v1-v0)) B)${RST}"
}

# ---- status ----
cmd_status() {
  local pid n mode q vram
  pid=$(slot_pid); n=$(slot_ngl); mode=$(slot_mode)
  vram=$(vram_used)
  say "${BOLD}=== slot :$PORT — $MODEL_NAME ===${RST}"
  say "  PID: ${pid:-— }  $( [ -n "$pid" ] && echo "(argv0: $(tr '\0' '\n' < /proc/$pid/cmdline 2>/dev/null | head -1))" )"
  if slot_health; then say "  Porta $PORT: ${GREEN}RESPONDE (/health OK)${RST}"
  else say "  Porta $PORT: ${RED}MORTA (sem /health)${RST}"; fi
  say "  Args -dev/-ngl: $( [ -n "$pid" ] && printf '%s' "$(slot_args_str "$pid")" | grep -oE '\-dev [A-Za-z0-9]+|-ngl [0-9]+' | tr '\n' ' ' )"
  say "  VRAM física (sysfs card1): $vram bytes ($( [ "$vram" -ge 0 ] 2>/dev/null && echo "$((vram/1048576)) MiB" || echo "indisponível"))"
  q=$(queue_state)
  case "$q" in
    idle)        say "  Fila ComfyUI (${COMFY_URL#http://}): ${GREEN}OCIOSA${RST}" ;;
    busy)        say "  Fila ComfyUI (${COMFY_URL#http://}): ${RED}OCUPADA${RST} (render em curso — NÃO transicionar)" ;;
    unreachable) say "  Fila ComfyUI (${COMFY_URL#http://}): ${YEL}INACESSÍVEL${RST} (ComfyUI fora? tratada como ociosa)" ;;
  esac
  say "  $COMFY_MODE_FILE: $( [ -f "$COMFY_MODE_FILE" ] && echo "PRESENTE (modo núcleo)" || echo "ausente")"
  say "  Estado persistido ($STATE_FILE):"
  show_state
  local rp
  rp=$(python3 -c "import json;print(json.load(open('$STATE_FILE')).get('restore_pending'))" 2>/dev/null || echo "None")
  if [ "$mode" = "down" ]; then
    say "${RED}${BOLD}VEREDITO: slot DOWN — ${RST}${RED}:9084 fora do ar. Manual: $(manual_cmd 999)${RST}"
    return 3
  elif [ "$rp" = "1" ] || [ "$rp" = "True" ]; then
    say "${RED}${BOLD}VEREDITO: RESTORE PENDENTE/FALHOU${RST} — slot em $mode mas um retorno de GPU não se confirmou. Rodar: $0 gpu (verificar $TOGGLE_LOG)${RST}"
    return 3
  elif [ "$mode" = "cpu" ]; then
    local lastcur
    lastcur=$(python3 -c "import json;print(json.load(open('$STATE_FILE')).get('current'))" 2>/dev/null || echo "")
    if [ "$lastcur" != "cpu" ]; then
      say "${YEL}VEREDITO: CPU sem pedido registrado (anomalia — quem pôs?)${RST} $( [ -f "$COMFY_MODE_FILE" ] && echo '(.comfy-mode presente: CPU é compatível c/ política respawn.sh:46-48)' )"
    else
      say "${GREEN}VEREDITO: CPU — conforme pedido registrado (política render). Voltar: $0 gpu${RST}"
    fi
  else
    say "${GREEN}VEREDITO: GPU — estado canônico fora de render (ngl $n).${RST}"
  fi
  return 0
}

# ---- main ----
usage() { sed -n '2,60p' "$0" | grep -E "^#( |$)" | sed 's/^# \{0,1\}//'; }

mkdir -p /tmp/opencode
exec 9>"$LOCK_FILE"
flock -w 90 9 || { say "${RED}outro toggle :9084 em execução (lock $LOCK_FILE) — abortando${RST}" >&2; exit 5; }

CMD="${1:-}"; [ -n "$CMD" ] && shift || true
case "$CMD" in
  status) cmd_status ;;
  mode)    slot_mode ;;
  cpu)     transition 0   cpu  "${SLOT9084_ACTOR:-manual-cpu}"  "cpu por comando manual" "${SLOT9084_SKIP_QUEUE_GUARD:-0}" ;;
  gpu)     transition 999 gpu  "${SLOT9084_ACTOR:-manual-gpu}"  "gpu por comando manual" "${SLOT9084_SKIP_QUEUE_GUARD:-0}" ;;
  auto)
    Q=$(queue_state)
    case "$Q" in
      busy) say "[auto] fila OCUPADA → política: slot p/ CPU (registrado p/ voltar)"; log "auto: fila ocupada → cpu"
            transition 0 cpu "auto" "auto: render em curso" 1 ;;   # auto É o caminho durante-render (política aprovada)
      *)    say "[auto] fila vazia/inacessível → não mexe (modo: $(slot_mode))"; log "auto: fila $Q → nada a fazer"
            save_state "$(slot_mode)" "$(slot_mode)" "$(slot_ngl)" "$(slot_pid)" "auto" "observação: fila $Q, sem transição" 0 ;;
    esac ;;
  help|--help|-h) usage ;;
  "") usage; exit 64 ;;
  *) usage; exit 64 ;;
esac
