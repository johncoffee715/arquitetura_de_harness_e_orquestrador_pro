#!/usr/bin/env python3
"""
mesh.py — Malha JEV (Hefesto MIX F4): estatística determinística entre os 8
componentes (bibliotecario, secretario, aprendiz, cientista, watchdog,
gran-mestre, gari, roteador-hibrido).

Uso:
    mesh.py <componente.template> "<texto>" [--shadow-só-log]
    mesh.py --selftest
    mesh.py --list

Contrato: templates validados decidem; templates em sombra executam, registram
em benchmarks/mesh-shadow.jsonl e retornam decisao:null (R103: sombra antes
de decidir). JEV fora => backend:offline, exit 0, nunca levanta.

W9-JEV-CLIENTE-DOUTRINA (2026-09-25): o cabo HTTP vive em jev_client.py
(cliente canônico, stdlib pura, erros tipados, máx 1 retry de transporte).
A interface consultar(template, texto) é IDÊNTICA à anterior — retornos e
exit codes inalterados.
"""
import argparse
import datetime
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(BASE, "templates.json")
SHADOW_LOG = "{{WORKSPACE}}/cerebro com IA/benchmarks/mesh-shadow.jsonl"
JEV_URL = os.environ.get("JEV_MESH_URL", "http://127.0.0.1:9198/v1/decisions")
TIMEOUT = 10

if BASE not in sys.path:  # cliente canônico na mesma pasta (script OU import)
    sys.path.insert(0, BASE)
import jev_client


def _load():
    with open(TEMPLATES, encoding="utf-8") as f:
        return json.load(f)


def consultar(template, texto):
    tpl = _load()
    if template not in tpl or template.startswith("_"):
        return {"template": template, "erro": "template inexistente",
                "exit_status": "failed"}, 1
    spec = tpl[template]
    url = os.environ.get("JEV_MESH_URL", JEV_URL)
    try:
        out = jev_client.decide(url, texto, spec["questions"], timeout=TIMEOUT)
        results, latency, backend = out["results"], out["latency_ms"], out["backend"]
    except Exception as e:
        return {"template": template, "status": spec["status"], "results": None,
                "latency_ms": None, "backend": "offline", "decisao": None,
                "aviso": f"JEV indisponível ({e})", "exit_status": "ok"}, 0
    if spec["status"] == "sombra":
        try:
            with open(SHADOW_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": datetime.datetime.now().isoformat(),
                                    "template": template, "texto": texto[:200],
                                    "results": results, "latency_ms": latency,
                                    "backend": backend}, ensure_ascii=False) + "\n")
        except Exception:
            pass
        return {"template": template, "status": "sombra", "results": results,
                "latency_ms": latency, "backend": backend, "decisao": None,
                "aviso": "template em sombra — nao decidir",
                "exit_status": "ok"}, 0
    return {"template": template, "status": "validado", "results": results,
            "latency_ms": latency, "backend": backend, "decisao": results,
            "exit_status": "ok"}, 0


def selftest():
    ok = True

    def check(nome, cond, detalhe=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + nome, detalhe, flush=True)
        ok = ok and cond

    o, c = consultar("secretario.enrich", "me lembra de revisar o plano amanhã")
    check("enrich-rotina", c == 0 and (o.get("results") or {}).get("urgente", {}).get("value") is False,
          f"lat={o.get('latency_ms')}")
    o, c = consultar("watchdog.urgency", "Slot :9095 DOWN persistente apos 2 restarts.")
    check("urgency-forma", c == 0 and "urgente" in (o.get("results") or {}),
          f"backend={o.get('backend')}")
    o, c = consultar("aprendiz.actionable", "delta teste: documentar o timer novo")
    check("sombra-nao-decide", c == 0 and o.get("decisao") is None and o.get("status") == "sombra")
    old = os.environ.get("JEV_MESH_URL")
    os.environ["JEV_MESH_URL"] = "http://127.0.0.1:9/"
    o, c = consultar("secretario.enrich", "teste offline")
    check("offline-gracioso", c == 0 and o.get("backend") == "offline" and o.get("results") is None)
    if old is None:
        del os.environ["JEV_MESH_URL"]
    else:
        os.environ["JEV_MESH_URL"] = old
    o, c = consultar("nao.existe", "x")
    check("template-invalido", c == 1 and o.get("exit_status") == "failed")
    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Malha JEV entre os 8 componentes")
    ap.add_argument("template", nargs="?", help="componente.template")
    ap.add_argument("texto", nargs="?", default="", help="estado em linguagem natural")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)
    if args.list:
        tpl = _load()
        print(json.dumps({k: v.get("status") for k, v in tpl.items() if not k.startswith("_")},
                         ensure_ascii=False), flush=True)
        return 0
    if args.selftest:
        return selftest()
    if not args.template or not args.texto:
        ap.error("informe template e texto")
    out, code = consultar(args.template, args.texto)
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
