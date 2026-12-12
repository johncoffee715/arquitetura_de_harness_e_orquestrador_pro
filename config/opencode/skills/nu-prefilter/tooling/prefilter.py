#!/usr/bin/env python3
"""
prefilter.py — HOOK pós-task nu-prefilter (FORJA #8, newsletter proposta 8).

Contrato:
  stdin : JSON do evento pós-task (envelope liberal: {"task", "result":
          {"text", "exit_status", "artifacts"}} aceita variações/aliases).
  stdout: UMA linha JSON estrita = veredito {aceito_leve, suspeito} validado
          por mecanica.Veredito (R77/R81); barreira física em schema.gbnf.
  exit  : 0 triagem executada (qualquer veredito ok) · 1 entrada ilegível /
          erro interno (veredito suspeito é emitido de qualquer forma —
          fail-closed: NUNCA aceita o que não conseguiu ler).

Registro (o usuário aplica; esta skill NÃO muta opencode.jsonc):
  "hooks": {
    "task.finish": [
      "python3 '{{WORKSPACE}}/programas de apoio/opencode/config/opencode/skills/nu-prefilter/tooling/prefilter.py'"
    ]
  }
"""
import json
import os
import sys

BASE = __file__ and __import__("os").path.dirname(__import__("os").path.abspath(__file__))
SKILL_ROOT = __import__("os").path.dirname(BASE)
for _p in (SKILL_ROOT, BASE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import triagem  # noqa: E402
import mecanica  # noqa: E402


def _emit(veredito):
    try:
        mecanica.validate_output(veredito)
    except Exception as e:  # noqa: BLE001 — bug de contrato vira lixo tipado
        veredito = {"veredito": "suspeito", "motivo": "erro_interno",
                    "confidence": 1.0, "latency_ms": veredito.get("latency_ms", 0.0),
                    "backend": "deterministico", "jev_url": None,
                    "exit_status": "failed"}
        print(json.dumps(veredito, ensure_ascii=False), flush=True)
        print(f"nu-prefilter: contrato violado: {e}", file=sys.stderr, flush=True)
        return 1
    print(json.dumps(veredito, ensure_ascii=False), flush=True)
    return 0 if veredito["exit_status"] == "ok" else 1


def main():
    raw = sys.stdin.read()
    try:
        envelope = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        envelope = raw  # payload não-JSON vira texto do resultado (fail-closed)
    try:
        veredito = triagem.triar(envelope, triagem.load_cfg())
    except Exception as e:  # noqa: BLE001 — hook JAMAIS explode no host
        veredito = {"veredito": "suspeito", "motivo": "erro_interno",
                    "confidence": 1.0, "latency_ms": 0.0,
                    "backend": "deterministico", "jev_url": None,
                    "exit_status": "failed"}
        print(f"nu-prefilter: erro interno: {type(e).__name__}: {e}",
              file=sys.stderr, flush=True)
    # FORJA R10 #1 (outcome-log, gm-9kEQrWJU5Uc D2): task com exit ruim vira
    # memória consultável. Best-effort total — captura NUNCA afeta o veredito
    # nem o exit do hook; fixtures redirecionam via env OUTCOME_LOG_PATH.
    if veredito.get("motivo") == "exit_status_ruim":
        try:
            sys.path.insert(0, os.path.join(
                os.path.dirname(SKILL_ROOT), "bibliotecario", "tooling"))
            import outcome_log
            outcome_log.capturar_hook(envelope, veredito)
        except Exception:
            pass
    return _emit(veredito)


if __name__ == "__main__":
    sys.exit(main())
