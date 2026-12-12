#!/usr/bin/env bash
# =============================================================================
# vram-render-higiene.sh — inventário de VRAM (leitura pura) + lock de clock
# GPU-alvo: AMD Radeon Pro VII (gfx906, 16 GB) — Linux, driver amdgpu (sysfs DRM)
# =============================================================================
# MODO DE USAR
#   ./vram-render-higiene.sh                  # --report (default): SÓ LEITURA
#   ./vram-render-higiene.sh --report         # idem
#   ./vram-render-higiene.sh --pesos          # contabilidade du -b dos pesos
#   ./vram-render-higiene.sh --lock-clock     # trava sclk/mclk no máximo
#   ./vram-render-higiene.sh --unlock-clock   # restaura 'auto' (A VOLTA)
#   ./vram-render-higiene.sh --pause-ingestor    # SÓ DOCUMENTA (GM decide)
#   ./vram-render-higiene.sh --resume-ingestor   # SÓ DOCUMENTA (GM decide)
#   GPU_CARD=card1 ./vram-render-higiene.sh ...  # override de placa
#   RESERVE_MIB=2560 ...                      # override da reserva torch
#
# SAÍDAS
#   0 = ok | 2 = uso inválido | 3 = PRECISA DE ROOT (imprime os comandos sudo
#   prontos para copiar, NÃO escreve nada) | 4 = falha ao aplicar/reverter lock
#   | 5 = tabela de clock ilegível (recusa escrever) | 1 = GPU não encontrada
#
# =============================================================================
# ⚠️ FORMATO DOS ARQUIVOS DE CLOCK — LEIA ANTES DE ESCREVER ⚠️
# =============================================================================
# pp_dpm_sclk / pp_dpm_mclk são tabelas pipeinfo do amdgpu, formato:
#     0: 859Mhz
#     1: 860Mhz *
#     ...
# O '*' marca o nível ATIVO. Para forçar um nível, escreve-se APENAS O ÍNDICE
# numérico (ex.: 'echo 8 > pp_dpm_sclk' → trava no nível 8 = 1700MHz).
# NUNCA escreva a tabela inteira de volta no arquivo: o driver espera um
# índice, não a tabela — escrever o formato errado deixa a GPU com clock
# travado em nível imprevisível (potencialmente alto demais, esquentando sem
# necessidade, ou baixo demais, matando o render). Este script LÊ a tabela
# primeiro, escolhe o índice de maior MHz e escreve só o índice, preservando
# o resto da tabela intacto.
# Sequência segura do lock (amdgpu): 'manual' em power_dpm_force_performance_
# level → índice em pp_dpm_sclk → índice em pp_dpm_mclk. A VOLTA é um único
# write: 'auto' em power_dpm_force_performance_level devolve o controle
# dinâmico ao driver (os forçamentos de nível só valem em modo manual).
#
# =============================================================================
# SEGURANÇA (contrato deste script)
# =============================================================================
# - NENHUM modo envia sinal a processo algum: zero kill/pkill em qualquer
#   caminho. --pause-ingestor/--resume-ingestor SÓ IMPRIMEM o plano.
# - Nenhuma escrita em /sys exceto nos 3 arquivos de clock, e SOMENTE nos
#   modos --lock-clock/--unlock-clock, e SOMENTE se já forem graváveis
#   (root). Sem root: imprime os comandos sudo exatos e sai com código 3
#   sem tocar em nada.
# - Nunca toca power_dpm_state, nem pp_power_profile_mode, nem boot args.
# - --report e --pesos são 100% leitura: seguros com render em andamento.
# - --lock-clock salva o nível anterior em /var/tmp/vram-clock-lock.state e
#   --unlock-clock o restaura (default 'auto' se o estado se perder).
#
# =============================================================================
# MÉTODO DE MEDIÇÃO (por que fdinfo e não rocm-smi)
# =============================================================================
# rocm-smi nesta máquina responde "low-power state" sem métricas (bug
# conhecido). A fonte de verdade é o kernel:
# - Global: /sys/class/drm/cardN/device/mem_info_{vram,gtt}_{used,total}
# - Por processo: /proc/<pid>/fdinfo/<fd> dos fds → /dev/dri/renderD* expõe
#   drm-client-id, drm-total-vram, drm-resident-vram, drm-total-gtt,
#   drm-resident-gtt POR CLIENTE DRM. Um processo pode ter vários clientes
#   (ids distintos) — soma-se por cliente único, nunca por fd (senão conta
#   dobrado). Neste kernel, alocações ROCm/KFD do torch aparecem no cliente
#   DRM do render node do próprio processo (medição empírica: ComfyUI com
#   16 GB no fd do renderD128 embora o torch aloque via /dev/kfd).
# - "total-vram" inclui BOs evictáveis (oversubscription Vulkan): a soma
#   por processo PODE exceder a VRAM física. "resident-vram" é o que está
#   de fato na placa agora — é o número do inventário.
# - O que o torch "vê": hipMemGetInfo desconta TODOS os clientes DRM do
#   free global (evidência: usable de 7.24 GB no load do unet = 16 GB −
#   reserva 2.5 GB − ~6.3 GB de terceiros). Ou seja: os sequestradores são
#   invisíveis ao GERENCIADOR do torch, mas visíveis à CONTA de free dele.
# =============================================================================
set -u
shopt -s nullglob
export LC_ALL=C  # formatação numérica estável (pt_BR usaria vírgula e quebraria printf/awk)

STATE_FILE="/var/tmp/vram-clock-lock.state"
RESERVE_MIB="${RESERVE_MIB:-2560}"
COMFY_YAML="${COMFY_YAML:-{{WORKSPACE}}/programas de apoio/ConfyUI/extra_model_paths.yaml}"
GPU_CARD="${GPU_CARD:-}"

# ---------------------------------------------------------------- utilidades
mi() { awk -v b="${1:-0}" 'BEGIN{ printf "%.1f", b/1048576 }'; }
pct() { awk -v a="${1:-0}" -v b="${2:-0}" 'BEGIN{ if (b+0<=0) print "NA"; else printf "%.1f", 100*a/b }'; }

usage() {
  sed -n '2,30p' "$0" | sed 's/^# \{0,1\}//'
  exit "${1:-0}"
}

detect_card() {
  if [ -n "$GPU_CARD" ]; then
    [ -d "/sys/class/drm/$GPU_CARD/device" ] && { echo "/sys/class/drm/$GPU_CARD/device"; return 0; }
    return 1
  fi
  local d v
  for d in /sys/class/drm/card*/device; do
    [ -f "$d/mem_info_vram_total" ] || continue
    v=$(cat "$d/vendor" 2>/dev/null || true)
    if [ "$v" = "0x1002" ] || [ -z "$v" ]; then echo "$d"; return 0; fi
  done
  return 1
}

# ------------------------------------------------------------ inventário fd
# Emite TSV: pid, resident_vram_B, total_vram_B, resident_gtt_B, total_gtt_B,
# nclientes, comm, class, display, cmdshort
scan_drm_clients() {
  local p pid fd tgt info cid v r vg tg ncli comm cmd short class display port model
  for p in /proc/[0-9]*; do
    pid="${p#/proc/}"
    [ -r "$p/fd" ] || continue
    r=0; v=0; vg=0; tg=0; ncli=0
    local -A seen=()
    for fd in "$p"/fd/*; do
      tgt=$(readlink "$fd" 2>/dev/null) || continue
      case "$tgt" in
        */renderD*) ;;
        *) continue ;;
      esac
      info="/proc/$pid/fdinfo/${fd##*/}"
      [ -r "$info" ] || continue
      cid=$(sed -n 's/^drm-client-id:[[:space:]]*//p' "$info" 2>/dev/null | head -1)
      [ -n "$cid" ] || continue
      [ -n "${seen[$cid]:-}" ] && continue
      seen["$cid"]=1
      v=$(( v + $(sed -n 's/^drm-total-vram:[[:space:]]*//p'  "$info" 2>/dev/null | head -1 | awk '{print $1+0}') * 1024 ))
      r=$(( r + $(sed -n 's/^drm-resident-vram:[[:space:]]*//p' "$info" 2>/dev/null | head -1 | awk '{print $1+0}') * 1024 ))
      tg=$(( tg + $(sed -n 's/^drm-total-gtt:[[:space:]]*//p'   "$info" 2>/dev/null | head -1 | awk '{print $1+0}') * 1024 ))
      vg=$(( vg + $(sed -n 's/^drm-resident-gtt:[[:space:]]*//p' "$info" 2>/dev/null | head -1 | awk '{print $1+0}') * 1024 ))
      ncli=$(( ncli + 1 ))
    done
    [ "$ncli" -gt 0 ] || continue
    comm=$(cat "$p/comm" 2>/dev/null || echo "?")
    cmd=$(tr '\0' ' ' 2>/dev/null < "$p/cmdline") || continue
    short=$(printf '%s' "$cmd" | cut -c1-90)
    class="OUTRO"
    case "$cmd" in
      *main.py*) class="COMFYUI"; display="ComfyUI $(printf '%s' "$cmd" | sed -n 's/.*--port \([0-9]*\).*/:\1/p')";;
      *llama-server*)
        class="LLAMA"
        port=$(printf '%s' "$cmd" | sed -n 's/.*--port \([0-9]*\).*/\1/p')
        model=$(printf '%s' "$cmd" | sed -n 's/.*-m \(.*\) --port.*/\1/p' | xargs -r basename 2>/dev/null)
        display="llama-server :${port:-?} ${model:-}"
        ;;
      *)
        display="$comm"
        case "$comm" in
          hidamari*|Hidamari*) class="HIDAMARI"; display="hidamari (wallpaper de vídeo)";;
          firefox*|plasma*|kwin*|Xwayland*|konsole*|kscreen*|drkonqi*) class="DESKTOP"; display="$comm (desktop)";;
        esac
        ;;
    esac
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$pid" "$r" "$v" "$vg" "$tg" "$ncli" "$comm" "$class" "$display" "$short"
  done
}

comfy_live_reserve() { # extrai --reserve-vram do ComfyUI vivo (fallback 2560)
  local p pid cmd val
  for p in /proc/[0-9]*/cmdline; do
    cmd=$(tr '\0' ' ' 2>/dev/null < "$p") || continue
    case "$cmd" in *main.py*) ;; *) continue ;; esac
    val=$(printf '%s' "$cmd" | sed -n 's/.*--reserve-vram \([0-9.]*\).*/\1/p')
    if [ -n "$val" ]; then
      awk -v x="$val" 'BEGIN{ printf "%.0f", x*1024 }'
      return 0
    fi
  done
  echo "$RESERVE_MIB"
  return 0
}

clock_state() { # $1=device dir — imprime pares chave: valor
  local d="$1" s m lvl busy
  lvl=$(cat "$d/power_dpm_force_performance_level" 2>/dev/null || echo "?")
  s=$(awk -F'[: ]+' '/\*/ {gsub(/Mhz/,"",$2); print $1"="$2"MHz"; exit}' "$d/pp_dpm_sclk" 2>/dev/null)
  m=$(awk -F'[: ]+' '/\*/ {gsub(/Mhz/,"",$2); print $1"="$2"MHz"; exit}' "$d/pp_dpm_mclk" 2>/dev/null)
  busy=$(cat "$d/gpu_busy_percent" 2>/dev/null || echo "?")
  printf 'power_dpm_force_performance_level=%s\nsclk_ativo=%s\nmclk_ativo=%s\ngpu_busy_percent=%s%%\n' "$lvl" "${s:-?}" "${m:-?}" "$busy"
}

gpu_temp() {
  local h
  for h in /sys/class/hwmon/hwmon*; do
    if grep -q amdgpu "$h/name" 2>/dev/null; then
      awk -v t="$(cat "$h/temp1_input" 2>/dev/null || echo 0)" 'BEGIN{ if (t+0>0) printf "%.0f°C", t/1000 }'
      return 0
    fi
  done
  echo "NA"
}

# ------------------------------------------------------------------- REPORT
run_report() {
  local dev vram_used vram_total gtt_used gtt_total usable
  dev=$(detect_card) || { echo "ERRO: nenhuma GPU amdgpu em /sys/class/drm"; exit 1; }
  vram_used=$(cat "$dev/mem_info_vram_used" 2>/dev/null || echo 0)
  vram_total=$(cat "$dev/mem_info_vram_total" 2>/dev/null || echo 0)
  gtt_used=$(cat "$dev/mem_info_gtt_used" 2>/dev/null || echo 0)
  gtt_total=$(cat "$dev/mem_info_gtt_total" 2>/dev/null || echo 0)
  local reserve comfy_pid="" c
  reserve=$(comfy_live_reserve)
  for p in /proc/[0-9]*/cmdline; do
    c=$(tr '\0' ' ' 2>/dev/null < "$p") || continue
    case "$c" in *main.py*) comfy_pid="${p#/proc/}"; comfy_pid="${comfy_pid%/cmdline}"; break ;; esac
  done
  local comfy_cpu=0
  [ -n "$comfy_pid" ] && comfy_cpu=$(ps -o pcpu= -p "$comfy_pid" 2>/dev/null | awk '{printf "%.0f", $1}')
  local busy_now
  busy_now=$(cat "$dev/gpu_busy_percent" 2>/dev/null || echo 0)

  echo "==================================================================="
  echo " VRAM RENDER HIGIENE — RELATÓRIO ($(date '+%F %T')) — LEITURA PURA"
  echo "==================================================================="
  echo "GPU: $dev  |  temperatura: $(gpu_temp)"
  awk -v u="$vram_used" -v t="$vram_total" -v gu="$gtt_used" -v gt="$gtt_total" -v rs="$reserve" 'BEGIN{
    printf "VRAM usada: %.1f MiB / %.1f MiB (%.1f%%)\n", u/1048576, t/1048576, 100*u/t
    printf "GTT  usada: %.1f MiB / %.1f MiB\n", gu/1048576, gt/1048576
    printf "reserva torch (--reserve-vram do ComfyUI vivo): %.0f MiB\n", rs
    printf "VRAM útil p/ um render (total − reserva): %.1f MiB\n", (t-rs*1048576)/1048576
  }'
  echo
  clock_state "$dev" | sed 's/^/clock: /'
  echo
  if [ -n "$comfy_pid" ]; then
    echo "ComfyUI: PID $comfy_pid  cpu=${comfy_cpu}%"
    if [ "${busy_now:-0}" -ge 30 ] || [ "${comfy_cpu:-0}" -ge 50 ]; then
      echo "⚠️  RENDER/WORKLOAD ATIVO — não interfira; este relatório é só leitura."
    fi
  else
    echo "ComfyUI: não encontrado em execução"
  fi
  echo
  echo "-------------------------------------------------------------------"
  echo " POR PROCESSO — fdinfo DRM por drm-client-id (MiB)"
  echo " PID      RESIDENT  TOTAL(ALOC) GTT-RES  CLI TORCH  NOME"
  echo "-------------------------------------------------------------------"
  local tsv tot_res
  tsv=$(scan_drm_clients | sort -t$'\t' -k2,2 -rn)
  echo "$tsv" | awk -F'\t' -v cp="$comfy_pid" '{
    r=$2/1048576; v=$3/1048576; g=$4/1048576
    vis = ($1==cp) ? "sim" : "NAO"
    printf " %-8s %9.1f %11.1f %8.1f %3d %4s  %s\n", $1, r, v, g, $6, vis, $9
    totres+=r; totall+=v; totgtt+=g; n++
    if ($1!=cp) inv+=r
  } END {
    printf "-------------------------------------------------------------------\n"
    printf " TOTAL atribuído (resident): %.1f MiB em %d processos\n", totres, n
    printf " TOTAL alocado (total, incl. evictável): %.1f MiB\n", totall
    printf " INVISÍVEL ao gerenciador do torch (todos exceto ComfyUI): %.1f MiB residente\n", inv
    printf " GTT atribuído: %.1f MiB\n", totgtt
  }'
  tot_res=$(echo "$tsv" | awk -F'\t' '{s+=$2} END{print s+0}')
  echo
  awk -v u="$vram_used" -v tr="$tot_res" -v gu="$gtt_used" 'BEGIN{
    d=u-tr
    if (d<0) d=0
    printf "VRAM usada(global) − atribuída por fd = %.1f MiB NAO_ATRIBUIVEL_POR_FD\n", d/1048576
    printf "(kernel amdgpu, page tables, ring buffers e BOs KFD sem fdinfo legível)\n"
  }'
  echo
  echo " LEITURA: 'resident' = de fato na placa agora (alocações Vulkan de LLM"
  echo " slots são evictáveis — sob pressão de render o kernel as tira da VRAM,"
  echo " mas o 'usable' que o torch calcula no load do unet as desconta antes)."
  echo
  echo " Para travar o clock no máximo (precisa de root), copie:"
  echo "   echo manual | sudo tee $dev/power_dpm_force_performance_level"
  echo "   echo $(max_level "$dev/pp_dpm_sclk") | sudo tee $dev/pp_dpm_sclk"
  echo "   echo $(max_level "$dev/pp_dpm_mclk") | sudo tee $dev/pp_dpm_mclk"
  echo " Para desfazer (UM write devolve o controle dinâmico):"
  echo "   echo auto | sudo tee $dev/power_dpm_force_performance_level"
  echo "==================================================================="
}

# ------------------------------------------------------------- pesos (du)
run_pesos() {
  local yaml="$COMFY_YAML" total=0 line cat p b models_dir
  [ -r "$yaml" ] || { echo "ERRO: $yaml ilegível (ajuste COMFY_YAML)"; exit 1; }
  echo "==================================================================="
  echo " CONTABILIDADE DE PESOS vs VRAM ÚTIL — du -sbL (segue symlinks)"
  echo "==================================================================="
  local -A seen=()
  while IFS= read -r line; do
    line=$(printf '%s' "$line" | sed 's/^[[:space:]]*//')
    cat="${line%%:*}"
    p="${line#*: }"
    [ -d "$p" ] || continue
    [ -n "${seen[$p]:-}" ] && continue
    seen["$p"]=1
    b=$(du -sbL "$p" 2>/dev/null | awk '{print $1+0}')
    [ -z "$b" ] && continue
    total=$(( total + b ))
    printf " %-18s %10.1f MiB   %s\n" "$cat" "$(mi "$b")" "$p"
  done < <(grep -E '^[[:space:]]*[a-z_]+:[[:space:]]*/' "$yaml")
  models_dir="$(dirname "$yaml")/models"
  if [ -d "$models_dir" ]; then
    for p in "$models_dir"/*/; do
      [ -d "$p" ] || continue
      [ -n "${seen[$p]:-}" ] && continue
      seen["$p"]=1
      b=$(du -sbL "$p" 2>/dev/null | awk '{print $1+0}')
      [ "$b" = "0" ] && continue
      total=$(( total + b ))
      printf " %-18s %10.1f MiB   %s\n" "models/$(basename "$p")" "$(mi "$b")" "$p"
    done
  fi
  local vram_total reserve usable
  vram_total=$(cat "$(detect_card)/mem_info_vram_total" 2>/dev/null || echo 0)
  reserve=$(comfy_live_reserve)
  usable=$(( vram_total - reserve*1048576 ))
  echo "-------------------------------------------------------------------"
  awk -v t="$total" -v u="$usable" -v vt="$vram_total" -v rs="$reserve" 'BEGIN{
    printf " TOTAL DE PESOS que o ComfyUI enxerga: %.1f MiB (%.1f GiB)\n", t/1048576, t/1073741824
    printf " VRAM física: %.1f MiB | reserva torch: %.0f MiB | ÚTIL: %.1f MiB\n", vt/1048576, rs, u/1048576
    printf " CABEM na VRAM útil: %.1f MiB = %.1f%% do acervo\n", u/1048576, 100*u/t
    printf " EXCEDENTE (impossível sem comprar silício): %.1f MiB\n", (t-u)/1048576
    printf " Aritmética: o acervo é %.1fx a VRAM útil.\n", t/u
  }'
  echo " (reserva usada: ${reserve} MiB, lida do --reserve-vram do ComfyUI vivo)"
  echo "==================================================================="
}

# ------------------------------------------------------------- clock lock
max_level() { # $1=pp_dpm_sclk|pp_dpm_mclk → índice de maior MHz
  awk -F'[: ]+' '{ gsub(/Mhz/,"",$2); if ($2+0 > m) { m=$2+0; i=$1 } } END { if (i != "") print i; else exit 1 }' "$1" 2>/dev/null
}

print_sudo_lock() { # $1=dev
  local s m
  s=$(max_level "$1/pp_dpm_sclk") || { echo "ERRO: pp_dpm_sclk ilegível — recusando"; exit 5; }
  m=$(max_level "$1/pp_dpm_mclk") || { echo "ERRO: pp_dpm_mclk ilegível — recusando"; exit 5; }
  cat <<EOF
===================================================================
 LOCK DE CLOCK — precisa de root (estes arquivos NÃO são graváveis
 pelo seu usuário). COPIE E COLE NA ORDEM (nada foi alterado ainda):
===================================================================
 echo manual | sudo tee $1/power_dpm_force_performance_level
 echo $s | sudo tee $1/pp_dpm_sclk
 echo $m | sudo tee $1/pp_dpm_mclk
 cat $1/pp_dpm_sclk        # verificar: o '*' deve estar no nível $s
-------------------------------------------------------------------
 PARA DESFAZER (fazer SEMPRE ao terminar — clock travado no máximo
 aquece a placa mesmo sem carga):
 echo auto | sudo tee $1/power_dpm_force_performance_level
===================================================================
EOF
}

run_lock_clock() {
  local dev force sclk mclk prev
  dev=$(detect_card) || { echo "ERRO: GPU não encontrada"; exit 1; }
  force="$dev/power_dpm_force_performance_level"
  sclk="$dev/pp_dpm_sclk"
  mclk="$dev/pp_dpm_mclk"
  s=$(max_level "$sclk") || { echo "ERRO: pp_dpm_sclk ilegível — recusa escrever (código 5)"; exit 5; }
  m=$(max_level "$mclk") || { echo "ERRO: pp_dpm_mclk ilegível — recusa escrever (código 5)"; exit 5; }
  if [ ! -w "$force" ] || [ ! -w "$sclk" ] || [ ! -w "$mclk" ]; then
    print_sudo_lock "$dev"
    echo "SAÍDA 3: precisa de root para travar o clock — comandos acima prontos para copiar."
    exit 3
  fi
  prev=$(cat "$force" 2>/dev/null || echo auto)
  echo "$prev" > "$STATE_FILE" 2>/dev/null || STATE_FILE="/tmp/vram-clock-lock.state"
  echo "$prev" > "$STATE_FILE"
  restore_prev() { printf '%s\n' "$prev" > "$force" 2>/dev/null || true; }
  trap 'restore_prev; echo "ABORTADO — power_dpm_force_performance_level restaurado para '"$prev"'" >&2; exit 4' INT TERM
  echo manual > "$force" || { echo "ERRO ao escrever manual"; exit 4; }
  if ! printf '%s\n' "$s" > "$sclk"; then restore_prev; echo "ERRO ao forçar sclk — revertido"; exit 4; fi
  if ! printf '%s\n' "$m" > "$mclk"; then restore_prev; echo "ERRO ao forçar mclk — revertido"; exit 4; fi
  local ok=0
  for _ in 1 2 3; do
    if grep -qE "^${s}:.*\*" "$sclk" 2>/dev/null; then ok=1; break; fi
    sleep 0.5
  done
  if [ "$ok" != "1" ]; then
    restore_prev
    echo "ERRO: o '*' não migrou para o nível $s após 3 tentativas — REVERTIDO para '$prev'." >&2
    exit 4
  fi
  trap - INT TERM
  echo "Clock TRAVADO no máximo: sclk=$s mclk=$m (nível anterior '$prev' salvo em $STATE_FILE)"
  echo "⚠️  FAÇA SEMPRE AO TERMINAR O RENDER:"
  echo "    $0 --unlock-clock    (ou: echo auto | sudo tee $force)"
  clock_state "$dev" | sed 's/^/agora: /'
}

run_unlock_clock() {
  local dev force lvl
  dev=$(detect_card) || { echo "ERRO: GPU não encontrada"; exit 1; }
  force="$dev/power_dpm_force_performance_level"
  lvl="auto"
  [ -s "$STATE_FILE" ] && lvl=$(head -1 "$STATE_FILE" 2>/dev/null)
  if [ ! -w "$force" ]; then
    cat <<EOF
===================================================================
 UNLOCK — precisa de root. COPIE E COLE (nada foi alterado ainda):
 echo ${lvl} | sudo tee $force
 cat $force            # conferir que voltou
===================================================================
EOF
    echo "SAÍDA 3: precisa de root para destravar o clock."
    exit 3
  fi
  if ! printf '%s\n' "$lvl" > "$force"; then
    echo "ERRO: falhou escrever '$lvl' — o clock pode continuar travado!" >&2
    echo "Tente manualmente: echo ${lvl} | sudo tee $force" >&2
    exit 4
  fi
  rm -f "$STATE_FILE" 2>/dev/null
  echo "Destravado: power_dpm_force_performance_level='$lvl' (controle dinâmico de volta ao driver)."
  clock_state "$dev" | sed 's/^/agora: /'
}

# ------------------------------------------------- ingestor (SÓ DOCUMENTO)
doc_ingestor() { # $1=pause|resume
  local pid cmd comm r_b v_b
  pid=""; cmd=""; comm=""
  local p c
  for p in /proc/[0-9]*/cmdline; do
    c=$(tr '\0' ' ' 2>/dev/null < "$p") || continue
    case "$c" in *"--port 9084"*) pid="${p#/proc/}"; pid="${pid%/cmdline}"; cmd="$c"; break ;; esac
  done
  echo "==================================================================="
  if [ "$1" = "pause" ]; then
    echo " PAUSA DO INGESTOR RWKV7 :9084 — APENAS DOCUMENTAÇÃO"
  else
    echo " RETOMADA DO INGESTOR RWKV7 :9084 — APENAS DOCUMENTAÇÃO"
  fi
  echo " (o GM decide; ESTE SCRIPT NÃO ENVIA SINAL NENHUM A NINGUÉM)"
  echo "==================================================================="
  if [ -z "$pid" ]; then
    echo "Slot RWKV7 :9084: NÃO está rodando agora (nada a pausar/retomar)."
    echo "Se o GM quiser pausar no futuro, o comando de pausa é 'kill -TERM <PID>'."
    return 0
  fi
  comm=$(cat "/proc/$pid/comm" 2>/dev/null || echo "?")
  r_b=0; v_b=0
  local fd info cid
  local -A seeni=()
  for fd in "/proc/$pid"/fd/*; do
    case "$(readlink "$fd" 2>/dev/null)" in */renderD*) ;; *) continue ;; esac
    info="/proc/$pid/fdinfo/${fd##*/}"
    cid=$(sed -n 's/^drm-client-id:[[:space:]]*//p' "$info" 2>/dev/null | head -1)
    [ -n "$cid" ] || continue
    [ -n "${seeni[$cid]:-}" ] && continue
    seeni["$cid"]=1
    v_b=$(( v_b + $(sed -n 's/^drm-total-vram:[[:space:]]*//p' "$info" | head -1 | awk '{print $1+0}') * 1024 ))
    r_b=$(( r_b + $(sed -n 's/^drm-resident-vram:[[:space:]]*//p' "$info" | head -1 | awk '{print $1+0}') * 1024 ))
  done
  echo "Slot encontrado: PID $pid ($comm)"
  awk -v r="$r_b" -v v="$v_b" 'BEGIN{ printf "VRAM: alocada(total) %.1f MiB | residente agora %.1f MiB (fdinfo)\n", v/1048576, r/1048576 }'
  echo
  echo "Comando de boot ATUAL (guarde para relançar idêntico):"
  echo "  $cmd"
  echo
  if [ "$1" = "pause" ]; then
    cat <<EOF
 O QUE O GM FARIA (NÃO executado por este script):
   1. Se o watchdog estiver gerindo o slot, pare-o primeiro, senão ele
      re-sobe o processo sozinho:
        systemctl --user stop gran-mestre-wd.service
   2. Encerrar o slot (devolve a VRAM alocada acima):
        kill -TERM $pid
 O QUE ACONTECE COM O HARNESS ENQUANTO PAUSADO:
   - :9084 é o slot ingestor RWKV7-0.4B de contexto 1M (ingest/prefill de
     documentos e leitura profunda do bibliotecário). Consultas de
     retomada/ingest que usam esse slot falham ou degradam até a volta.
   - Embeddings (:9094) e Qdrant (:6333) NÃO dependem dele e continuam.
   - NADA é destruído: o slot é stateless entre reinícios (rele o modelo).
 RETOMADA (documentada, NÃO executada):
   - systemctl --user start gran-mestre-wd.service  (se parado no passo 1)
   - relançar o comando de boot guardado acima, idêntico.
 VARIAÇÃO QUE MUDA O FUTURO (decisão de boot args do GM, não deste script):
   - trocar '-ngl 999' por '-ngl 0' faz o slot rodar 100% em CPU e não
     segurar mais VRAM alguma — a custo de velocidade do slot.
EOF
  else
    cat <<EOF
 RETOMADA (NÃO executada):
   - systemctl --user start gran-mestre-wd.service
   - relançar o comando de boot guardado acima, idêntico.
 O slot é stateless: relançar devolve o serviço; o modelo é relido do
 disco (~1 min) e a VRAM alocada volta a ser usada por ele.
EOF
  fi
  echo "==================================================================="
  echo " NENHUM SINAL FOI ENVIADO a $pid ou a qualquer processo."
  echo "==================================================================="
}

# --------------------------------------------------------------------- main
case "${1:---report}" in
  --report|-r|"") run_report ;;
  --pesos) run_pesos ;;
  --lock-clock) run_lock_clock ;;
  --unlock-clock) run_unlock_clock ;;
  --pause-ingestor) doc_ingestor pause ;;
  --resume-ingestor) doc_ingestor resume ;;
  -h|--help) usage 0 ;;
  *) echo "Opção inválida: $1" >&2; usage 2 ;;
esac
exit 0
