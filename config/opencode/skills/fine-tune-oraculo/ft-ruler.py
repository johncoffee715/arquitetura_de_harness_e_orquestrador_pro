#!/usr/bin/env python3
"""ft-ruler.py — régua de aceite CONGELADA antes do treino (skill fine-tune-oraculo, R85).

A régua se frozen ANTES do fine-tune e julga DEPOIS — congelado é congelado:
o envelope carrega hash sha256 do conteúdo; adulterar golden/objetivo pós-congelamento
quebra o hash => NAO_VERIFICADO. Fail-closed total: campo faltando, dado ilegível
ou envelope ausente => veredito NAO_VERIFICADO, NUNCA exceção.

CLI (exit codes categóricos R28):
  congelar --golden golden.json --nota "objetivo" [--envelope ft-ruler.json] [--refazer]
      0 = congelou · 2 = RECUSA_ESCOPO (golden vazia/item sem critério/ilegível)
      · 3 = bloqueado (envelope existe e sem --refazer)
  julgar --resultados resultados.json [--envelope ft-ruler.json] [--out saida.json]
      0 = APROVADO_CATEGORICO · 1 = REPROVADO_CATEGORICO
      · 2 = RECUSA_ESCOPO · 4 = NAO_VERIFICADO

Escala R34: 0.0000001 (piso — nunca zero) a 100 (só com 100% do golden aprovado).

Provenance: helenizado de Sandeco 2026-09-28 (aula fine-tuning, id03d73qImY),
deltas em aprendizados/2026-09-28_hefesto-4videos-deltas.md (D3).
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

VERSAO_RULER = "1.0.0"
PISO_R34 = 0.0000001
CAMPOS_ENVELOPE = ("versao_ruler", "ts_congelamento", "objetivo",
                   "golden_qa", "hash_congelado")
# Ordem de chaves do julgamento = regra root do ruler-veredito.gbnf (não mexer sem mexer na gramática)
ORDEM_JULGAMENTO = ("veredito", "nota_r34", "ts_julgamento", "hash_congelado",
                    "total_itens", "aprovados", "reprovados", "nao_verificados",
                    "recusas_escopo", "itens")

EXIT = {"APROVADO_CATEGORICO": 0, "REPROVADO_CATEGORICO": 1,
        "RECUSA_ESCOPO": 2, "NAO_VERIFICADO": 4}


def _carregar_json(path):
    """Lê JSON de arquivo. Retorna (doc, None) ou (None, motivo)."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")), None
    except Exception as e:  # noqa: BLE001 — fail-closed, nunca exceção p/ cima
        return None, f"ilegível: {type(e).__name__}: {e}"


def _hash_congelamento(envelope):
    """sha256 do CONTEÚDO congelado (versao_ruler + objetivo + golden_qa).
    ts_congelamento fica fora: re-congelar com --refazer atualiza o momento,
    o hash pinha o que foi congelado, não quando."""
    payload = {"versao_ruler": envelope["versao_ruler"],
               "objetivo": envelope["objetivo"],
               "golden_qa": envelope["golden_qa"]}
    canon = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _emitir(doc, out_path=None):
    """Emite JSON na ordem canônica da gramática (stdout e/ou arquivo)."""
    doc_ord = {k: doc[k] for k in ORDEM_JULGAMENTO}
    txt = json.dumps(doc_ord, ensure_ascii=False, indent=None)
    if out_path:
        Path(out_path).write_text(txt + "\n", encoding="utf-8")
    print(txt)


def _validar_golden(items):
    """Golden fail-closed: lista não-vazia; cada item com id + pergunta +
    critério derivável (criterios não-vazio OU resposta_ideal não-vazia).
    Retorna (itens_normalizados, None) ou (None, motivo)."""
    if not isinstance(items, list) or len(items) == 0:
        return None, "golden vazia — régua sem itens não é régua"
    norm = []
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            return None, f"item {i} não é objeto"
        gid = it.get("id")
        pergunta = it.get("pergunta")
        if not isinstance(gid, str) or not gid.strip():
            return None, f"item {i} sem id"
        if not isinstance(pergunta, str) or not pergunta.strip():
            return None, f"item {gid} sem pergunta"
        criterios = it.get("criterios")
        if not isinstance(criterios, list) or len(criterios) == 0:
            resposta_ideal = it.get("resposta_ideal")
            if isinstance(resposta_ideal, str) and resposta_ideal.strip():
                criterios = [resposta_ideal.strip()]
            else:
                return None, f"item {gid} sem criterios nem resposta_ideal — não dá para julgar sem critério"
        crits = [c for c in criterios if isinstance(c, str) and c.strip()]
        if len(crits) == 0:
            return None, f"item {gid} com criterios vazios"
        norm.append({"id": gid, "pergunta": pergunta,
                     "resposta_ideal": it.get("resposta_ideal", ""),
                     "criterios": crits})
    return norm, None


def cmd_congelar(args):
    golden_doc, motivo = _carregar_json(args.golden)
    if golden_doc is None:
        print(f"RECUSA_ESCOPO: golden {motivo}")
        return 2
    itens, motivo = _validar_golden(golden_doc if isinstance(golden_doc, list)
                                    else golden_doc.get("itens", golden_doc))
    if itens is None:
        print(f"RECUSA_ESCOPO: {motivo}")
        return 2
    envelope_path = Path(args.envelope)
    if envelope_path.exists() and not args.refazer:
        print(f"RECUSA: régua JÁ CONGELADA em {envelope_path} — congelado é "
              f"congelado. Use --refazer para re-congelar conscientemente.")
        return 3
    envelope = {
        "versao_ruler": VERSAO_RULER,
        "ts_congelamento": datetime.now(timezone.utc).isoformat(),
        "objetivo": args.nota,
        "golden_qa": itens,
        "hash_congelado": "",
    }
    envelope["hash_congelado"] = _hash_congelamento(envelope)
    envelope_path.write_text(
        json.dumps(envelope, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(f"CONGELADO: {len(itens)} golden-Q&A -> {envelope_path} "
          f"(hash {envelope['hash_congelado'][:12]}…)")
    return 0


def _validar_envelope(doc):
    """Envelope fail-closed: 5 campos + hash conferido. Retorna (None, motivo)
    quando o julgamento não pode prosseguir."""
    for campo in CAMPOS_ENVELOPE:
        if campo not in doc:
            return None, f"campo faltando no envelope: {campo}"
    if not isinstance(doc["golden_qa"], list) or len(doc["golden_qa"]) == 0:
        return None, "envelope com golden_qa vazia"
    if not isinstance(doc["objetivo"], str) or not doc["objetivo"].strip():
        return None, "envelope sem objetivo"
    itens, motivo = _validar_golden(doc["golden_qa"])
    if itens is None:
        return None, f"golden do envelope inválida: {motivo}"
    if _hash_congelamento(doc) != doc["hash_congelado"]:
        return None, "hash_congelado não confere — régua adulterada pós-congelamento"
    return itens, None


def _julgar_item(golden_item, resultado):
    """Veredito por item: TODOS os critérios precisam aparecer na resposta
    (substring, case-insensitive). Campo faltando = NAO_VERIFICADO."""
    if resultado is None:
        return {"id": golden_item["id"], "veredito": "NAO_VERIFICADO",
                "criterios_ok": 0, "criterios_total": len(golden_item["criterios"]),
                "criterios_faltantes": golden_item["criterios"],
                "motivo": "golden item sem resultado correspondente"}
    if not isinstance(resultado, dict) or not isinstance(resultado.get("resposta"), str):
        return {"id": golden_item["id"], "veredito": "NAO_VERIFICADO",
                "criterios_ok": 0, "criterios_total": len(golden_item["criterios"]),
                "criterios_faltantes": golden_item["criterios"],
                "motivo": "resultado sem campo resposta"}
    resp = resultado["resposta"].casefold()
    faltantes = [c for c in golden_item["criterios"] if c.casefold() not in resp]
    return {"id": golden_item["id"],
            "veredito": "APROVADO_CATEGORICO" if not faltantes else "REPROVADO_CATEGORICO",
            "criterios_ok": len(golden_item["criterios"]) - len(faltantes),
            "criterios_total": len(golden_item["criterios"]),
            "criterios_faltantes": faltantes}


def cmd_julgar(args):
    envelope_doc, motivo = _carregar_json(args.envelope)
    if envelope_doc is None or not isinstance(envelope_doc, dict):
        _emitir({"veredito": "NAO_VERIFICADO", "nota_r34": PISO_R34,
                 "ts_julgamento": datetime.now(timezone.utc).isoformat(),
                 "hash_congelado": "", "total_itens": 0, "aprovados": 0,
                 "reprovados": 0, "nao_verificados": 0, "recusas_escopo": 0,
                 "itens": [{"id": "-", "veredito": "NAO_VERIFICADO",
                            "criterios_ok": 0, "criterios_total": 0,
                            "criterios_faltantes": [],
                            "motivo": f"envelope {motivo or 'não é objeto'}"}]},
                out_path=args.out)
        return 4
    itens_golden, motivo = _validar_envelope(envelope_doc)
    if itens_golden is None:
        _emitir({"veredito": "NAO_VERIFICADO", "nota_r34": PISO_R34,
                 "ts_julgamento": datetime.now(timezone.utc).isoformat(),
                 "hash_congelado": str(envelope_doc.get("hash_congelado", "")),
                 "total_itens": len(envelope_doc.get("golden_qa") or []),
                 "aprovados": 0, "reprovados": 0, "nao_verificados": 0,
                 "recusas_escopo": 0,
                 "itens": [{"id": "-", "veredito": "NAO_VERIFICADO",
                            "criterios_ok": 0, "criterios_total": 0,
                            "criterios_faltantes": [], "motivo": motivo}]},
                out_path=args.out)
        return 4
    res_doc, motivo = _carregar_json(args.resultados)
    if res_doc is None:
        _emitir({"veredito": "NAO_VERIFICADO", "nota_r34": PISO_R34,
                 "ts_julgamento": datetime.now(timezone.utc).isoformat(),
                 "hash_congelado": envelope_doc["hash_congelado"],
                 "total_itens": len(itens_golden), "aprovados": 0,
                 "reprovados": 0, "nao_verificados": len(itens_golden),
                 "recusas_escopo": 0,
                 "itens": [{"id": g["id"], "veredito": "NAO_VERIFICADO",
                            "criterios_ok": 0, "criterios_total": len(g["criterios"]),
                            "criterios_faltantes": g["criterios"],
                            "motivo": f"resultados {motivo}"} for g in itens_golden]},
                out_path=args.out)
        return 4
    res_itens = res_doc.get("itens") if isinstance(res_doc, dict) else res_doc
    if not isinstance(res_itens, list):
        res_itens = None
    por_id = {}
    duplicados = []
    if res_itens is not None:
        for r in res_itens:
            if isinstance(r, dict) and isinstance(r.get("id"), str):
                if r["id"] in por_id:
                    duplicados.append(r["id"])
                por_id[r["id"]] = r
    itens_julgados, ids_fora = [], []
    for g in itens_golden:
        itens_julgados.append(_julgar_item(g, por_id.get(g["id"])))
    for rid in por_id:
        if rid not in {g["id"] for g in itens_golden}:
            ids_fora.append(rid)
            itens_julgados.append({"id": rid, "veredito": "RECUSA_ESCOPO",
                                   "criterios_ok": 0, "criterios_total": 0,
                                   "criterios_faltantes": [],
                                   "motivo": "resultado com id fora do golden congelado"})
    aprovados = sum(1 for i in itens_julgados if i["veredito"] == "APROVADO_CATEGORICO")
    reprovados = sum(1 for i in itens_julgados if i["veredito"] == "REPROVADO_CATEGORICO")
    nao_ver = sum(1 for i in itens_julgados if i["veredito"] == "NAO_VERIFICADO")
    recusas = sum(1 for i in itens_julgados if i["veredito"] == "RECUSA_ESCOPO")
    total_golden = len(itens_golden)
    nota = aprovados / total_golden * 100 if total_golden else PISO_R34
    nota = PISO_R34 if nota <= 0 else min(nota, 100.0)
    # Dominância fail-closed: RECUSA_ESCOPO > NAO_VERIFICADO > aprovação/reprovação
    if recusas:
        veredito = "RECUSA_ESCOPO"
    elif nao_ver:
        veredito = "NAO_VERIFICADO"
    elif aprovados == total_golden:
        veredito = "APROVADO_CATEGORICO"
    else:
        veredito = "REPROVADO_CATEGORICO"
    _emitir({"veredito": veredito, "nota_r34": nota,
             "ts_julgamento": datetime.now(timezone.utc).isoformat(),
             "hash_congelado": envelope_doc["hash_congelado"],
             "total_itens": total_golden, "aprovados": aprovados,
             "reprovados": reprovados, "nao_verificados": nao_ver,
             "recusas_escopo": recusas, "itens": itens_julgados},
            out_path=args.out)
    return EXIT[veredito]


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="ft-ruler.py",
        description="Régua de aceite congelada do fine-tune-oraculo (R28/R34, fail-closed)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("congelar", help="congela a golden-Q&A ANTES do treino")
    c.add_argument("--golden", required=True, help="golden.json (lista de {id, pergunta, criterios[, resposta_ideal]})")
    c.add_argument("--nota", required=True, help="objetivo do fine-tune (fica no envelope)")
    c.add_argument("--envelope", default="ft-ruler.json", help="path do envelope (default: ft-ruler.json)")
    c.add_argument("--refazer", action="store_true", help="re-congelamento CONSCIENTE (atualiza ts e hash)")

    j = sub.add_parser("julgar", help="julga resultados contra o golden congelado")
    j.add_argument("--resultados", required=True, help="resultados.json ({itens:[{id,resposta}]})")
    j.add_argument("--envelope", default="ft-ruler.json", help="path do envelope congelado")
    j.add_argument("--out", default=None, help="arquivo de saída do julgamento (default: stdout)")

    args = ap.parse_args(argv)
    if args.cmd == "congelar":
        return cmd_congelar(args)
    return cmd_julgar(args)


if __name__ == "__main__":
    sys.exit(main())
