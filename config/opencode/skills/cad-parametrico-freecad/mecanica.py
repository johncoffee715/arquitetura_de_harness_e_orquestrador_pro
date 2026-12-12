#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cad-parametrico-freecad - mecanica deterministica (stdlib pura).

Valida ambiente FreeCAD local SEM executar nada (so shutil.which) e imprime
o envelope tipado que casa 100% com schema.gbnf (violacao => exit 3).

  python3 mecanica.py            -> smoke (exit 0; exit_status completo|incompleto)
  python3 mecanica.py --json     -> mesmo envelope, so JSON no stdout
  python3 mecanica.py --check script.py -> valida script contra deny-list (exit 0|2)

NUNCA chama LLM, NUNCA executa freecad/freecadcmd, NUNCA importa nada externo.
Proveniencia: deltas c-cad.json (2026-09-30); maquina TEM /usr/bin/freecad(cad).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
SKILL_NAME = "cad-parametrico-freecad"
VERSION = "1.0.0"

FREECAD_BIN = "freecad"
FREECADCMD_BIN = "freecadcmd"

# Cadeias proibidas em script gerado (espelha gabarito.json deny_shapes).
DENY_SHAPES = (
    "os.system",
    "subprocess",
    "socket",
    "urllib",
    "requests",
    "Start RPC Server",
    "freeCAD-mcp",
    "freecad-mcp",
    "Neca-Nat",
    "uvx",
    "__import__",
    "eval(",
    "exec(",
)


def localizar() -> dict:
    """Resolve os binarios via PATH real. Sem which, sem PATH inventado."""
    return {
        "freecad_path": shutil.which(FREECAD_BIN),
        "freecadcmd_path": shutil.which(FREECADCMD_BIN),
    }


def render_screenshot() -> dict:
    """Screenshot determinista do viewport: UNSUPPORTED honesto.

    freecadcmd headless nao renderiza viewport sem GUI; nao ha captura
    determinista a oferecer aqui. Declarar, nao inventar execucao.
    (delta c-cad-screenshot-feedback-loop: loop visual e futuro via
    visao-guardrail, fora deste escopo.)
    """
    return {
        "suportado": False,
        "motivo": "freecadcmd headless nao renderiza viewport sem GUI; "
                  "screenshot loop nao implementado aqui (nao_coberto)",
    }


def check_script(path: str) -> dict:
    """Valida script .py/.FCMacro contra a deny-list. Leitura pura."""
    p = Path(path)
    if not p.is_file():
        return {"ok": False, "violacoes": [],
                "motivo": "arquivo inexistente: %s" % path}
    try:
        texto = p.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"ok": False, "violacoes": [],
                "motivo": "leitura falhou: %s" % exc}
    viol = sorted({s for s in DENY_SHAPES if s in texto})
    if viol:
        return {"ok": False, "violacoes": viol,
                "motivo": "deny_shapes presentes: %s" % ", ".join(viol)}
    return {"ok": True, "violacoes": [],
            "motivo": "script limpo (sem deny_shapes)"}


def envelope(extra: dict | None = None) -> dict:
    loc = localizar()
    shot = render_screenshot()
    if loc["freecadcmd_path"]:
        status, motivo = "completo", (
            "ambiente pronto: freecadcmd em %s" % loc["freecadcmd_path"]
        )
    elif loc["freecad_path"]:
        status, motivo = "incompleto", (
            "freecad GUI presente mas freecadcmd ausente no PATH; "
            "headless indisponivel"
        )
    else:
        status, motivo = "incompleto", (
            "freecad/freecadcmd ausentes no PATH; instalar FreeCAD antes"
        )
    env = {
        "exit_status": status,
        "skill": SKILL_NAME,
        "version": VERSION,
        "skill_dir": str(SKILL_DIR),
        "freecad_path": loc["freecad_path"],
        "freecadcmd_path": loc["freecadcmd_path"],
        "screenshot": "unsupported",
        "screenshot_motivo": shot["motivo"],
        "motivo": motivo,
    }
    if extra:
        env.update(extra)
    return env


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(prog="mecanica.py")
    ap.add_argument("--json", action="store_true",
                    help="imprime so o JSON do envelope")
    ap.add_argument("--check", metavar="SCRIPT",
                    help="valida script contra deny-list")
    args = ap.parse_args(argv)

    if args.check:
        res = check_script(args.check)
        print(json.dumps(res, ensure_ascii=False, indent=2,
                         sort_keys=True))
        return 0 if res["ok"] else 2

    env = envelope()
    print(json.dumps(env, ensure_ascii=False, indent=2, sort_keys=True))
    if not args.json:
        print("skill-path: %s" % env["skill_dir"])
        print("freecad: %s" % env["freecad_path"])
        print("freecadcmd: %s" % env["freecadcmd_path"])
    # Smoke: exit 0 com envelope estruturado (completo OU incompleto honesto).
    if env["exit_status"] not in ("completo", "incompleto", "falha"):
        print("grammar-violacao: exit_status fora do schema",
              file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
