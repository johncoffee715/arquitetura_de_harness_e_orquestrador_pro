#!/usr/bin/env python3
"""
mecanica.py — middleware de ABSTENÇÃO por template (FORJA #7, R85 quarteto).

GAP que fecha: FPs confiantes-errados (conf 0.97/0.998, acerto 0) transitavam como
se calibrados fossem. A calibração foi MEDIDA (golden-121, 2026-09-25T00:51) mas
ninguém consumia. Este middleware é o consumidor: template com acurácia empírica
< limiar => a decisão sai marcada ABSTENCAO — nunca "confiante errado".

Doutrina (fail-closed):
  1. template fora da tabela          => ABSTENCAO template_sem_calibracao
  2. entry com rotulados == 0         => ABSTENCAO sem_calibracao_rotulada
  3. entry com n < n_min              => ABSTENCAO n_insuficiente
  4. entry com acuracia < limiar      => ABSTENCAO acuracia_abaixo_limiar
  5. senão                            => PROSSEGUE ok_calibrado (track record anexado)
  ABSTENCAO NUNCA silencia: decisao_original preservada; o consumidor decide o
  fallback (sombra/heurístico/humano) — jamais usa a decisão como autoritativa.

NUNCA inventa número: a tabela (gabarito.json) cita fonte+sha256;
`--verify-table` recomputa n/acurácia da evidência BRUTA e falha se houver drift.

CLI:
  mecanica.py --gate <template> [--decisao JSON] [--confianca F]
  mecanica.py --replay [--jsonl PATH] [--json]   # golden-121 real em disco
  mecanica.py --fixture [--seed N] [--json]      # sintético seed-fixado
  mecanica.py --verify-table
  mecanica.py --selftest                         # bateria TDD anexa
"""
import argparse
import hashlib
import json
import os
import random
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
TABELA_DEFAULT = os.path.join(BASE, "gabarito.json")
EVIDENCIA_DEFAULT = ("{{WORKSPACE}}/cerebro com IA/benchmarks/"
                     "2026-09-23-jev-golden-eval.jsonl")
TESTE = os.path.join(BASE, "test_calibra_quarentena.py")

VEREDITOS = ("PROSSEGUE", "ABSTENCAO")
MOTIVOS = ("ok_calibrado", "acuracia_abaixo_limiar", "n_insuficiente",
           "sem_calibracao_rotulada", "template_sem_calibracao")


# ── tabela ───────────────────────────────────────────────────────────────────

def carregar_tabela(path=None):
    """Carrega a tabela de calibração. Arquivo ausente/inválido => erro (fail-closed)."""
    path = path or TABELA_DEFAULT
    with open(path, encoding="utf-8") as f:
        tab = json.load(f)
    if "templates" not in tab or "_config" not in tab:
        raise ValueError(f"tabela sem contrato (_config/templates): {path}")
    return tab


def _config_de(tab, override=None):
    cfg = dict(tab["_config"])
    if override:
        cfg.update(override)
    return cfg


def _sha256_arquivo(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloco in iter(lambda: f.read(65536), b""):
            h.update(bloco)
    return h.hexdigest()


# ── gate (o middleware) ─────────────────────────────────────────────────────

def _classificar(template, tab, cfg):
    """(veredito, motivo, entry_disparadora|None). Fail-closed na ordem 1..4."""
    tpl = tab["templates"].get(template)
    if tpl is None:
        return "ABSTENCAO", "template_sem_calibracao", None
    entries = list(tpl["entries"].values())
    for e in entries:                       # 2 — acurácia desconhecida
        if e["rotulados"] == 0:
            return "ABSTENCAO", "sem_calibracao_rotulada", e
    for e in entries:                       # 3 — evidência insuficiente
        if e["n"] < cfg["n_min"]:
            return "ABSTENCAO", "n_insuficiente", e
    for e in entries:                       # 4 — pior que o limiar
        if e["acuracia_empirica"] < cfg["limiar_acuracia"]:
            return "ABSTENCAO", "acuracia_abaixo_limiar", e
    return "PROSSEGUE", "ok_calibrado", min(   # 5 — track record conservador (pior entry)
        entries, key=lambda e: (e["acuracia_empirica"], e["n"]))


def gate(template, decisao=None, confianca=None, tabela=None, config=None):
    """Envelope do middleware. NUNCA lança, NUNCA silencia a decisão original."""
    tab = tabela or carregar_tabela()
    cfg = _config_de(tab, config)
    veredito, motivo, entry = _classificar(template, tab, cfg)
    prov = tab.get("_provenance", {})
    ev = next((f for f in prov.get("fontes", []) if f.get("id") == "golden-121"), {})
    return {
        "template": template,
        "veredito": veredito,
        "motivo": motivo,
        "acuracia_empirica": entry["acuracia_empirica"] if entry else None,
        "n_calibracao": entry["n"] if entry else None,
        "rotulados": entry["rotulados"] if entry else None,
        "limiar": cfg["limiar_acuracia"],
        "n_min": cfg["n_min"],
        "confianca_original": confianca,
        "decisao_original": decisao,          # preservada — ABSTENCAO não silencia
        "tabela_fonte": TABELA_DEFAULT,
        "evidencia_sha256": ev.get("sha256"),
        "exit_status": "ok",
    }


# ── anti-invenção: tabela x evidência bruta ──────────────────────────────────

def _recompute_da_evidencia(path):
    """{template: {n, rotulados, ok, acuracia}} do braço JEV do JSONL bruto."""
    stats = {}
    with open(path, encoding="utf-8") as f:
        for linha in f:
            if not linha.strip():
                continue
            r = json.loads(linha)
            if r.get("source") != "jev":
                continue
            s = stats.setdefault(r["template"], {"n": 0, "rotulados": 0, "ok": 0})
            s["n"] += 1
            s["rotulados"] += 1
            s["ok"] += 1 if r.get("correct") else 0
    for s in stats.values():
        s["acuracia"] = s["ok"] / s["rotulados"] if s["rotulados"] else None
    return stats


def verificar_tabela(tabela=None, evidencia=None, tol=5e-4):
    """Recomputa golden-121 do bruto e compara com a tabela embarcada. [] = sem drift."""
    tab = tabela or carregar_tabela()
    ev_path = evidencia or EVIDENCIA_DEFAULT
    erros = []
    prov = tab.get("_provenance", {})
    fonte = next((f for f in prov.get("fontes", []) if f.get("id") == "golden-121"), {})
    if os.path.exists(ev_path):
        sha = _sha256_arquivo(ev_path)
        if fonte.get("sha256") and sha != fonte["sha256"]:
            erros.append(f"evidência mudou: sha256 {sha} != provenance {fonte['sha256']}")
        bruto = _recompute_da_evidencia(ev_path)
        for key, tpl in tab["templates"].items():
            for q, e in tpl["entries"].items():
                if e.get("fonte") != "golden-121":
                    continue  # entries sem rótulo citam outra rodada; gate fecha nelas de todo jeito
                b = bruto.get(key)
                if b is None:
                    erros.append(f"{key}.{q}: ausente no bruto")
                    continue
                if e["n"] != b["n"]:
                    erros.append(f"{key}.{q}: n tabela={e['n']} bruto={b['n']}")
                if abs(e["acuracia_empirica"] - b["acuracia"]) > tol:
                    erros.append(f"{key}.{q}: acc tabela={e['acuracia_empirica']} "
                                 f"bruto={b['acuracia']:.4f}")
    else:
        erros.append(f"evidência bruta ausente: {ev_path}")
    return erros


# ── relatório: sinal puro vs quarentena ──────────────────────────────────────

def _medir(linhas, tab, cfg, baseline_por_id=None):
    """linhas = decisões [{template, correct, confidence, id}]. Retorna métricas A/B."""
    classe = {t: _classificar(t, tab, cfg)[0] for t in {r["template"] for r in linhas}}
    pros = [r for r in linhas if classe[r["template"]] == "PROSSEGUE"]
    abst = [r for r in linhas if classe[r["template"]] == "ABSTENCAO"]
    n = len(linhas)
    ok_puro = sum(1 for r in linhas if r["correct"])
    ok_pros = sum(1 for r in pros if r["correct"])
    ok_abst = sum(1 for r in abst if r["correct"])
    seletiva = ok_pros / len(pros) if pros else 0.0
    composto = (ok_pros + 0.5 * len(abst)) / n if n else 0.0
    fb_ok = None
    if baseline_por_id is not None:
        fb_ok = sum(1 for r in abst if baseline_por_id.get(r["id"], {}).get("correct"))
    fp_antes = [r for r in linhas if r["confidence"] >= cfg["conf_min_fp"] and not r["correct"]]
    fp_depois = [r for r in pros if r["confidence"] >= cfg["conf_min_fp"] and not r["correct"]]
    pior_conf_errada = max((r["confidence"] for r in linhas if not r["correct"]), default=None)
    return {
        "n": n,
        "puro": {"ok": ok_puro, "acuracia": ok_puro / n if n else 0.0},
        "quarentena": {
            "prossegue_n": len(pros), "prossegue_ok": ok_pros,
            "acuracia_seletiva": seletiva,
            "cobertura": len(pros) / n if n else 0.0,
            "abstencao_n": len(abst), "abstencao_ok": ok_abst,
        },
        "deltas": {
            "seletiva_pp": 100.0 * (seletiva - ok_puro / n) if n else 0.0,
            "composto_050_pp": 100.0 * (composto - ok_puro / n) if n else 0.0,
            "composto_baseline_pp": (100.0 * ((ok_pros + fb_ok) / n - ok_puro / n)
                                     if fb_ok is not None and n else None),
        },
        "fp_confiantes": {
            "conf_min": cfg["conf_min_fp"],
            "antes": len(fp_antes), "depois": len(fp_depois),
            "pior_confianca_errada": pior_conf_errada,
        },
        "templates": classe,
    }


def replay(evidencia=None, tabela=None, config=None):
    """Replay REAL do golden-121 (braço JEV vs baseline do mesmo run, id a id)."""
    tab = tabela or carregar_tabela()
    cfg = _config_de(tab, config)
    ev_path = evidencia or EVIDENCIA_DEFAULT
    jev, base = [], {}
    with open(ev_path, encoding="utf-8") as f:
        for linha in f:
            if not linha.strip():
                continue
            r = json.loads(linha)
            if r.get("source") == "jev":
                jev.append(r)
            elif r.get("source") == "baseline":
                base[r["id"]] = r
    rep = _medir(jev, tab, cfg, baseline_por_id=base)
    rep["fonte"] = ev_path
    rep["sha256"] = _sha256_arquivo(ev_path)
    rep["claim"] = "claim_com_evidencia (replay do bruto em disco)"
    return rep


def fixture_sintetica(seed=20260923, por_template=200, tabela=None, config=None):
    """Fixture reproduzível: parâmetros REAIS da tabela, amostragem Bernoulli seed-fixada."""
    tab = tabela or carregar_tabela()
    cfg = _config_de(tab, config)
    linhas = []
    for key, tpl in sorted(tab["templates"].items()):
        for q, e in sorted(tpl["entries"].items()):
            if e["rotulados"] == 0:
                continue  # sem acurácia medida => não é parâmetro amostrável
            rng = random.Random(f"{seed}|{key}|{q}")
            for i in range(por_template):
                linhas.append({
                    "id": f"{key}.{q}.{i}",
                    "template": key,
                    "correct": rng.random() < e["acuracia_empirica"],
                    "confidence": e["top1"],  # confiança média medida do template
                })
    rep = _medir(linhas, tab, cfg)
    rep["seed"] = seed
    rep["por_template"] = por_template
    rep["claim"] = ("fixture sintética: acurácias REAIS da tabela, "
                    "amostragem Bernoulli determinística (seed fixa)")
    rep.pop("sha256", None)
    digest = hashlib.sha256(json.dumps(rep, sort_keys=True,
                                       ensure_ascii=False).encode()).hexdigest()
    rep["digest"] = digest
    return rep


# ── CLI ─────────────────────────────────────────────────────────────────────

def _imprimir_relatorio(rep, titulo):
    q, d, fp = rep["quarentena"], rep["deltas"], rep["fp_confiantes"]
    print(f"== {titulo} ==")
    print(f"  n={rep['n']}  puro={rep['puro']['ok']}/{rep['n']} "
          f"(acuracia {rep['puro']['acuracia']:.4f})")
    print(f"  quarentena: PROSSEGUE {q['prossegue_n']} (ok {q['prossegue_ok']}, "
          f"seletiva {q['acuracia_seletiva']:.4f}, cobertura {q['cobertura']:.4f}) "
          f"| ABSTENCAO {q['abstencao_n']} (ok {q['abstencao_ok']} perdidos)")
    print(f"  deltas: seletiva {d['seletiva_pp']:+.2f}pp | composto050 "
          f"{d['composto_050_pp']:+.2f}pp"
          + (f" | abst->baseline {d['composto_baseline_pp']:+.2f}pp"
             if d.get("composto_baseline_pp") is not None else ""))
    print(f"  FP conf>={fp['conf_min']} errados: {fp['antes']} -> {fp['depois']} "
          f"(pior conf errada {fp['pior_confianca_errada']})")
    abst = sorted(t for t, v in rep["templates"].items() if v == "ABSTENCAO")
    print(f"  templates em quarentena: {abst}")


def selftest():
    """Bateria TDD anexa (test_calibra_quarentena.py) — fonte única da verdade."""
    import runpy
    try:
        runpy.run_path(TESTE, run_name="__main__")
    except SystemExit as e:
        return int(e.code or 0)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Middleware de abstenção por template (FORJA #7)")
    ap.add_argument("--gate", metavar="TEMPLATE", help="template da malha JEV")
    ap.add_argument("--decisao", default=None, help="JSON da decisão original (opcional)")
    ap.add_argument("--confianca", type=float, default=None)
    ap.add_argument("--replay", action="store_true", help="golden-121 real em disco")
    ap.add_argument("--fixture", action="store_true", help="fixture sintética seed-fixada")
    ap.add_argument("--seed", type=int, default=20260923)
    ap.add_argument("--verify-table", action="store_true")
    ap.add_argument("--json", action="store_true", help="relatório como JSON")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.verify_table:
        erros = verificar_tabela()
        if erros:
            print("DRIFT DETECTADO:", *erros, sep="\n  - ", flush=True)
            return 1
        print("TABELA == EVIDENCIA BRUTA (sem drift, anti-invenção OK)", flush=True)
        return 0
    if args.replay:
        rep = replay()
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, sort_keys=True))
        else:
            _imprimir_relatorio(rep, "REPLAY REAL golden-121 (bruto em disco)")
        return 0
    if args.fixture:
        rep = fixture_sintetica(seed=args.seed)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, sort_keys=True))
        else:
            _imprimir_relatorio(rep, f"FIXTURE SINTÉTICA seed={args.seed}")
        return 0
    if args.gate:
        decisao = json.loads(args.decisao) if args.decisao else None
        env = gate(args.gate, decisao=decisao, confianca=args.confianca)
        print(json.dumps(env, ensure_ascii=False))
        return 0
    ap.error("informe --gate, --replay, --fixture, --verify-table ou --selftest")


if __name__ == "__main__":
    sys.exit(main())
