#!/usr/bin/env bash
# hefesto-mix-2026-10-01: ativação PÓS-RESTART dos plugins novos.
# O serviço opencode serve --service não carrega plugins criados após o boot
# (prova zz-copy 2026-10-01). Rodar DEPOIS de reiniciar o serviço:
#   bash {{HOME}}/.config/opencode/scripts/ativar-plugins-pos-restart.sh
set -euo pipefail
P={{HOME}}/.config/opencode/plugins
echo "== plugins presentes =="
ls "$P" | grep -E "pre-compact-gate|segredo-runtime-guard" && echo OK || { echo "FALTAM"; exit 1; }
echo "== smokes =="
node /tmp/opencode/segredo-smoke/smoke.mjs 2>/dev/null | tail -1 || echo "smoke fixture não encontrado (esperado pós-limpeza /tmp)"
python3 {{HOME}}/.config/opencode/skills/ponte-delta-skill/mecanica.py smoke >/dev/null && echo "ponte-delta smoke OK"
python3 {{HOME}}/.config/opencode/skills/skill-curadoria/mecanica.py selftest >/dev/null && echo "skill-curadoria selftest OK"
echo "== estado desejado no ambiente =="
echo "GUARD_SECRETS=${GUARD_SECRETS:-1} (bashrc); PRE_COMPACT_GATE=${PRE_COMPACT_GATE:-inerte-opt-in}"
echo "Concluído. Se plugins seguem invisíveis no log do serviço, o restart não ocorreu."
