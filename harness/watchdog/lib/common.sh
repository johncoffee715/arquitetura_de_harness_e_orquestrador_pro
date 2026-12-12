#!/bin/bash
LOG="{{WORKSPACE}}/harness/logs/wd-modular.log"
log() { echo "[$(date '+%F %T')] $*" >> "$LOG"; }
# Notificações desktop DESABILITADAS por ordem do usuário (2026-09-22): spam no canto
# da tela atrapalha o workflow. Para religar: remova o arquivo
# state/watcher/.no-notify (criado abaixo se ausente? não — este arquivo é criado
# manualmente; default = notify OFF).
notify() {
  local flag="{{WORKSPACE}}/programas de apoio/opencode/state/watcher/.no-notify"
  [ -f "$flag" ] && return 0
  return 0  # guarda absoluta: notificações sempre OFF (editar esta linha p/ religar)
}
health() { curl -sf -m 3 "http://127.0.0.1:$1/health" >/dev/null 2>&1; }
jfield() { python3 -c "import json,sys;print(json.load(sys.stdin).get('$2',''))" <<< "$1"; }
