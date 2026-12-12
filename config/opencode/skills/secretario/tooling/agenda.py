#!/usr/bin/env python3
"""
Agenda do secretário — compromissos determinísticos em tooling/data/agenda.json.

Uso:
    agenda.py add "descrição" --em "em 2 dias" | "toda SEG" | "2026-09-20" | "hoje" | "amanhã"
    agenda.py list [--todas]
    agenda.py due
    agenda.py done <id>

`due` = itens com data <= hoje e não concluídos. Saída sempre JSON, exit 0.

EMENDA 2026-09-30 (FORJA ÓRGÃO B, vault-io-lock): add/done passam PELO lock de escrita
por alvo (flock real entre processos) — mata o lost-update medido no gap-map L66-69.
Skill ausente => fallback in-process (compat). Ver skills/vault-io-lock/SKILL.md.
"""

import argparse
import contextlib
import datetime
import hashlib
import json
import os
import re
import sys
import threading

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data", "agenda.json")

SEMANA = {"dom": 6, "seg": 0, "ter": 1, "qua": 2, "qui": 3, "sex": 4, "sab": 5}


def _hoje():
    return datetime.date.today()


def parse_quando(expr, ref=None):
    """Parser determinístico de datas pt-BR. Retorna date ou levanta ValueError."""
    ref = ref or _hoje()
    e = expr.strip().lower()
    if e in ("hoje",):
        return ref
    if e in ("amanha", "amanhã"):
        return ref + datetime.timedelta(days=1)
    m = re.fullmatch(r"em\s+(\d+)\s+dias?", e)
    if m:
        return ref + datetime.timedelta(days=int(m.group(1)))
    m = re.fullmatch(r"(?:toda|todo)\s+([a-zç]{3,})", e)
    if m:
        alvo = SEMANA.get(m.group(1)[:3])
        if alvo is None:
            raise ValueError(f"dia da semana desconhecido: {expr}")
        delta = (alvo - ref.weekday()) % 7 or 7
        return ref + datetime.timedelta(days=delta)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.datetime.strptime(expr.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"expressão de data não suportada: {expr!r} "
                     "(use: hoje | amanhã | em N dias | toda SEG | YYYY-MM-DD)")


def _carregar():
    if not os.path.exists(DATA):
        return []
    with open(DATA, encoding="utf-8") as f:
        return json.load(f)


def _salvar(itens):
    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    # EMENDA ÓRGÃO B: tmp+rename atômico — o agenda.json nunca fica meio-escrito.
    tmp = "%s.tmp.%d.%d" % (DATA, os.getpid(), threading.get_ident())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(itens, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DATA)


# --- EMENDA vault-io-lock (2026-09-30, FORJA ÓRGÃO B) ---------------------------
# gap-map.md L66-69: _salvar() = load-modify-write do arquivo INTEIRO sem lock =>
# lost-update comprovado entre 2 sessões concorrentes em add/done. Correção MÍNIMA:
# o par add/done passa PELO lock de escrita por alvo (flock real, morre com o
# processo) quando skills/vault-io-lock/vault_lock.py existe; senão fallback
# in-process (compat — serializa threads da própria sessão).

_VLOCK_CACHE = []            # [module] | [None] — uma tentativa de carga por processo
_FALLBACK_LOCK = threading.RLock()


def _vault_lock():
    """Carrega skills/vault-io-lock/vault_lock.py (importlib por path) ou None."""
    if _VLOCK_CACHE:
        return _VLOCK_CACHE[0]
    alvo = os.path.abspath(os.path.join(
        BASE, os.pardir, os.pardir, "vault-io-lock", "vault_lock.py"))
    mod = None
    if os.path.isfile(alvo):
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("vault_lock_agenda", alvo)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception:
            mod = None
    _VLOCK_CACHE.append(mod)
    return mod


@contextlib.contextmanager
def _lock_agenda():
    """Fila de escrita do agenda.json: lock real entre PROCESSOS (vault_lock) ou
    fallback in-process quando a skill não está presente (compat)."""
    vl = _vault_lock()
    if vl is not None:
        with vl.escrita_trancada(DATA):
            yield
    else:
        with _FALLBACK_LOCK:
            yield


def _mutar(mudanca):
    """read-modify-write do agenda.json INTEIRO dentro do lock — mata o lost-update.
    mudanca(itens) devolve o resultado; None = nada a salvar."""
    with _lock_agenda():
        itens = _carregar()
        resultado = mudanca(itens)
        if resultado is not None:
            _salvar(itens)
        return resultado
# --- fim da emenda -------------------------------------------------------------


def cmd_add(descricao, em):
    quando = parse_quando(em)
    agora = datetime.datetime.now(datetime.timezone.utc).isoformat()
    item = {
        "id": hashlib.md5((agora + descricao).encode()).hexdigest()[:8],
        "descricao": descricao, "quando": quando.isoformat(),
        "criada_em": agora, "feita": False,
    }

    def _inserir(itens):
        itens.append(item)
        return item
    _mutar(_inserir)                 # EMENDA ÓRGÃO B: add pelo lock (lost-update morto)
    return {"acao": "agenda_add", "item": item, "exit_status": "ok"}, 0


def cmd_list(todas=False):
    itens = _carregar()
    if not todas:
        itens = [i for i in itens if not i.get("feita")]
    itens = sorted(itens, key=lambda i: i["quando"])
    return {"acao": "agenda_list", "total": len(itens), "itens": itens,
            "exit_status": "ok"}, 0


def cmd_due():
    hoje = _hoje().isoformat()
    itens = [i for i in _carregar()
             if not i.get("feita") and i["quando"] <= hoje]
    itens = sorted(itens, key=lambda i: i["quando"])
    return {"acao": "agenda_due", "hoje": hoje, "total": len(itens),
            "itens": itens, "exit_status": "ok"}, 0


def cmd_done(item_id):
    def _marcar(itens):
        for i in itens:
            if i["id"] == item_id or i["id"].startswith(item_id):
                i["feita"] = True
                return i
        return None
    achado = _mutar(_marcar)         # EMENDA ÓRGÃO B: done pelo lock
    if achado is None:
        return {"acao": "agenda_done", "erro": f"id não encontrado: {item_id}",
                "exit_status": "failed"}, 1
    return {"acao": "agenda_done", "item": achado, "exit_status": "ok"}, 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Agenda do secretário")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_add = sub.add_parser("add")
    p_add.add_argument("descricao")
    p_add.add_argument("--em", required=True)
    p_list = sub.add_parser("list")
    p_list.add_argument("--todas", action="store_true")
    sub.add_parser("due")
    p_done = sub.add_parser("done")
    p_done.add_argument("id")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "add":
            out, code = cmd_add(args.descricao, args.em)
        elif args.cmd == "list":
            out, code = cmd_list(todas=args.todas)
        elif args.cmd == "due":
            out, code = cmd_due()
        else:
            out, code = cmd_done(args.id)
    except ValueError as e:
        print(json.dumps({"acao": f"agenda_{args.cmd}", "erro": str(e),
                          "exit_status": "failed"}, ensure_ascii=False))
        return 1
    except Exception as e:
        print(json.dumps({"acao": "agenda", "erro": str(e),
                          "exit_status": "failed"}, ensure_ascii=False))
        return 1
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
