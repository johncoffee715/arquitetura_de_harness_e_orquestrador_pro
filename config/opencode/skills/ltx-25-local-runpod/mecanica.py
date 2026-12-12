#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ltx-25-local-runpod — gate fail-closed de pesos LTX 2.5 (pattern, nao run).

NAO executa render. NAO baixa pesos. NAO assume nada: checa se o caminho dos
pesos LTX 2.5 existe no disco local (default = gabarito.json ltx_weights_path).
Ausente => recusa_escopo "pesos fora do disco local" (exit 1, fail-closed).

Stdlib pura, deterministico. Saida ASCII pura validada contra schema.gbnf
(violacao => exit 3, nada de JSON solto).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

AQUI = Path(__file__).parent
MODOS = ("t2v", "i2v", "first-last-frame")
VEREDITOS = ("receita_ok", "recusa_escopo")


def gabarito() -> dict:
    return json.loads((AQUI / "gabarito.json").read_text(encoding="utf-8"))


def pesos_ok(caminho: str) -> bool:
    p = Path(caminho).expanduser()
    return p.exists()


def run(modo: str, weights_path: str, steps: int = 8) -> dict:
    if modo not in MODOS:
        raise ValueError(f"modo desconhecido: {modo!r} (validos: {list(MODOS)})")
    if steps <= 0:
        raise ValueError(f"steps deve ser > 0 (recebido {steps})")
    ok = pesos_ok(weights_path)
    if not ok:
        return {
            "veredito": "recusa_escopo",
            "modo": modo,
            "pesos_ok": False,
            "motivo": (
                "recusa_escopo: pesos fora do disco local "
                f"(caminho checado: {weights_path}; default de gabarito.json; "
                "pesos LTX 2.5 ausentes => nenhuma receita/run; "
                "traga os pesos ao disco e reemita)"
            ),
        }
    return {
        "veredito": "receita_ok",
        "modo": modo,
        "pesos_ok": True,
        "motivo": (
            f"receita pattern-only {modo} ({steps} passos no sampling, decode "
            f"orcado em separado; pesos em {weights_path}; enhancer opcional; "
            "RunPod = receita opcional, nao dependencia)"
        ),
    }


def _valida_saida(dec: dict) -> bool:
    """Proxy deterministico do schema.gbnf: tipos + veredito do enum."""
    try:
        if set(dec) != {"veredito", "modo", "pesos_ok", "motivo"}:
            return False
        if dec["veredito"] not in VEREDITOS:
            return False
        if dec["modo"] not in MODOS:
            return False
        if not isinstance(dec["pesos_ok"], bool):
            return False
        if not isinstance(dec["motivo"], str) or not dec["motivo"]:
            return False
        # ASCII puro (o gbnf so aceita chars sem \uXXXX)
        json.dumps(dec, ensure_ascii=True).encode("ascii")
        # motivo sem controles (chars exclui \x00-\x1F crus)
        if re.search(r"[\x00-\x1f]", dec["motivo"]):
            return False
        return True
    except Exception:
        return False


def selfcheck() -> int:
    """Valida gabarito + schema + 3 modos sem exigir pesos. Exit 0 = tudo ok."""
    erros = []
    try:
        g = gabarito()
    except Exception as e:
        print(f"selfcheck FALHOU: gabarito.json ilegitimo: {e}")
        return 1
    for campo in ("ltx_weights_path", "modos", "passos_difusao_default"):
        if campo not in g:
            erros.append(f"gabarito sem campo {campo}")
    if list(g.get("modos", [])) != list(MODOS):
        erros.append(f"gabarito.modos diverge de {list(MODOS)}")
    if not (AQUI / "schema.gbnf").exists():
        erros.append("schema.gbnf ausente")
    if not (AQUI / "SKILL.md").exists():
        erros.append("SKILL.md ausente")
    for m in MODOS:
        try:
            d = run(m, g.get("ltx_weights_path", "/inexistente"), 8)
        except Exception as e:
            erros.append(f"run({m}) explodiu: {e}")
            continue
        if d["veredito"] not in VEREDITOS or not _valida_saida(d):
            erros.append(f"run({m}) saida fora do schema")
    if erros:
        print("selfcheck FALHOU:")
        for e in erros:
            print(f"  - {e}")
        return 1
    print("selfcheck OK: gabarito+schema+3 modos validos (pesos checados, nao exigidos)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--selfcheck", action="store_true")
    ap.add_argument("--modo", choices=list(MODOS))
    ap.add_argument("--weights-path", default=None)
    ap.add_argument("--steps", type=int, default=None)
    args = ap.parse_args(argv)

    if args.selfcheck or args.modo is None:
        return selfcheck()

    g = gabarito()
    wp = args.weights_path or g["ltx_weights_path"]
    steps = args.steps if args.steps is not None else int(g.get("passos_difusao_default", 8))
    try:
        dec = run(args.modo, wp, steps)
    except ValueError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2
    saida = json.dumps(dec, ensure_ascii=True)
    if not _valida_saida(dec):
        print("erro: saida violou schema.gbnf - bug no gate, nada ao consumidor",
              file=sys.stderr)
        return 3
    print(saida)
    return 0 if dec["veredito"] == "receita_ok" else 1


if __name__ == "__main__":
    sys.exit(main())
