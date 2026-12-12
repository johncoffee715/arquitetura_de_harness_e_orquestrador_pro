#!/usr/bin/env python3
"""calibrate.py — calibração da malha JEV (W2-JEV-CALIB-GOLD, 2026-09-23).

Zero-dependência (stdlib). Consome JSONL de sombra (benchmarks/mesh-shadow.jsonl)
e/ou golden (benchmarks/2026-09-23-jev-golden-eval.jsonl), usa rótulos reais
quando existirem (campo `label` ou `expected`) e calcula por template:

  n · labeled_n · top-1 · accuracy · Brier · ECE (bins configurável) ·
  bins de confiança · latency p50/p95 · blocked · promotion_readiness

Régua de promoção (R103 — calibrate NUNCA promove, só declara prontidão):
  risco low          => n >= 50  E top-1 >= 0.8
  risco high/toolgate => n >= 200 E ECE <= 0.05 E blocked == false
  Revisão humana é sempre obrigatória — `pronto` = pronto para revisão, não promoção.

Formatos de entrada aceitos (1 registro por linha, qualquer mistura):
  sombra:  {"template", "results": {q: {"choice"|"value", "confidence", "probabilities"?}},
            "latency_ms"?, "label"? {q: valor_real}, "blocked"?}
  golden:  {"template", "expected": {q: valor}, "predicted": {q: valor},
            "confidence", "probabilities"?, "latency_ms"?, "blocked"?}
  plano:   {"template", "question"?, "predicted", "confidence", "probabilities"?,
            "label"?, "latency_ms"?, "blocked"?}

Uso:
  calibrate.py --shadow <mesh-shadow.jsonl> [--golden <golden-eval.jsonl> ...] \
               [--bins 10] [--out-json F] [--out-md F] [--max-latency-ms X]
  calibrate.py --selftest
"""
import argparse
import datetime
import json
import math
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(BASE, "templates.json")
DEFAULT_BINS = 10
LOW_N, LOW_TOP1 = 50, 0.8
HIGH_N, HIGH_ECE = 200, 0.05


# ---------------------------------------------------------------- normalização
def _norm_sombra(rec):
    """sombra: results por questão; label opcional por questão."""
    out = []
    results = rec.get("results") or {}
    label = rec.get("label") or {}
    if not isinstance(label, dict):
        label = {}
    for q, r in results.items():
        if not isinstance(r, dict):
            continue
        if "choice" in r:
            pred, probs = r["choice"], r.get("probabilities") or {}
        elif "value" in r:
            pred, probs = r["value"], None
        elif "score" in r:
            pred, probs = None, r.get("probabilities") or {}
            if pred is None and probs:
                pred = max(probs, key=probs.get)
        else:
            continue
        out.append({
            "template": rec.get("template"),
            "question": q,
            "predicted": pred,
            "confidence": r.get("confidence"),
            "probabilities": probs,
            "label": label.get(q),
            "latency_ms": rec.get("latency_ms"),
            "blocked": bool(rec.get("blocked", False)),
        })
    return out


def _norm_golden(rec):
    """golden-eval: expected/predicted por questão + confiança escalar."""
    expected = rec.get("expected") or {}
    predicted = rec.get("predicted") or {}
    if not isinstance(expected, dict):
        expected = {}
    if not isinstance(predicted, dict):
        predicted = {}
    questions = list(expected.keys()) or list(predicted.keys()) or [rec.get("question") or "primary"]
    out = []
    for q in questions:
        pred = predicted.get(q, rec.get("predicted") if not isinstance(rec.get("predicted"), dict) else None)
        out.append({
            "template": rec.get("template"),
            "question": q,
            "predicted": pred,
            "confidence": rec.get("confidence"),
            "probabilities": rec.get("probabilities") or {},
            "label": expected.get(q),
            "latency_ms": rec.get("latency_ms"),
            "blocked": bool(rec.get("blocked", False)),
        })
    return out


def _norm_plano(rec):
    """plano: 1 registro = 1 decisão (template+question explícitos)."""
    return [{
        "template": rec.get("template"),
        "question": rec.get("question") or "primary",
        "predicted": rec.get("predicted"),
        "confidence": rec.get("confidence"),
        "probabilities": rec.get("probabilities") or {},
        "label": rec.get("label"),
        "latency_ms": rec.get("latency_ms"),
        "blocked": bool(rec.get("blocked", False)),
    }]


def normalize(rec):
    """Normaliza 1 registro bruto em 1+ registros métricos. Retorna [] se irrelevante."""
    if not isinstance(rec, dict) or not rec.get("template"):
        return []
    if isinstance(rec.get("results"), dict):
        return _norm_sombra(rec)
    if isinstance(rec.get("expected"), dict) or isinstance(rec.get("predicted"), dict):
        return _norm_golden(rec)
    if "predicted" in rec:
        return _norm_plano(rec)
    return []


def load_jsonl(path):
    recs, bad = [], 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                recs.append(json.loads(line))
            except json.JSONDecodeError:
                bad += 1
    return recs, bad


# ---------------------------------------------------------------- métricas
def _percentile(sorted_vals, p):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * p
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def _brier_one(pred, conf, probs, label):
    """Brier de 1 decisão rotulada. Binário (noul): (p_emitiu - y)^2.
    Multiclasse (choice/score): soma_k (p_k - y_k)^2."""
    if label is None:
        return None
    if probs:
        return sum((probs.get(k, 0.0) - (1.0 if k == label else 0.0)) ** 2 for k in set(probs) | {label})
    if conf is None:
        return None
    y = 1.0 if pred == label else 0.0
    return (float(conf) - y) ** 2


def _ece(records, bins):
    """ECE = soma_b (n_b/N)*|acc_b - conf_b| sobre bins de largura igual em [0,1]."""
    labeled = [r for r in records if r["label"] is not None and r["confidence"] is not None]
    if not labeled:
        return None, []
    buckets = [[] for _ in range(bins)]
    for r in labeled:
        idx = min(int(float(r["confidence"]) * bins), bins - 1)
        buckets[idx].append(r)
    n = len(labeled)
    ece, table = 0.0, []
    for i, b in enumerate(buckets):
        if not b:
            continue
        acc = sum(1 for r in b if r["predicted"] == r["label"]) / len(b)
        conf = sum(float(r["confidence"]) for r in b) / len(b)
        ece += (len(b) / n) * abs(acc - conf)
        table.append({"bin": f"[{i / bins:.2f},{(i + 1) / bins:.2f})", "n": len(b),
                      "conf_media": round(conf, 4), "acuracia": round(acc, 4)})
    return ece, table


def compute_metrics(records, bins=DEFAULT_BINS):
    """Métricas por (template, question). records já normalizados."""
    per = {}
    for r in records:
        per.setdefault((r["template"], r["question"]), []).append(r)
    out = {}
    for (tpl, q), rs in sorted(per.items()):
        confs = [float(r["confidence"]) for r in rs if r["confidence"] is not None]
        labeled = [r for r in rs if r["label"] is not None]
        lats = sorted(float(r["latency_ms"]) for r in rs if r["latency_ms"] is not None)
        briers = [b for b in (_brier_one(r["predicted"], r["confidence"], r["probabilities"], r["label"]) for r in labeled) if b is not None]
        ece, bins_table = _ece(rs, bins)
        out[f"{tpl}.{q}"] = {
            "template": tpl, "question": q,
            "n": len(rs),
            "labeled_n": len(labeled),
            "top1": round(sum(confs) / len(confs), 4) if confs else None,
            "accuracy": round(sum(1 for r in labeled if r["predicted"] == r["label"]) / len(labeled), 4) if labeled else None,
            "brier": round(sum(briers) / len(briers), 4) if briers else None,
            "ece": round(ece, 4) if ece is not None else None,
            "bins_confianca": bins_table,
            "latency_p50_ms": round(_percentile(lats, 0.50), 3) if lats else None,
            "latency_p95_ms": round(_percentile(lats, 0.95), 3) if lats else None,
            "blocked": any(r["blocked"] for r in rs),
        }
    return out


def readiness(m, risco):
    """promotion_readiness por template (NUNCA promove — declara prontidão p/ revisão)."""
    n, top1, acc, ece, blocked = m["n"], m["top1"], m["accuracy"], m["ece"], m["blocked"]
    low = {"n>=50": n >= LOW_N, "top1>=0.8": top1 is not None and top1 >= LOW_TOP1}
    low["ok"] = all(low.values())
    high = {"n>=200": n >= HIGH_N,
            "ece<=0.05": ece is not None and ece <= HIGH_ECE,
            "blocked==false": not blocked}
    high["ok"] = all(high.values())
    tier = high if risco == "high" else low
    faltas = [k for k, v in tier.items() if k != "ok" and not v]
    return {
        "risco": risco,
        "low": low, "high": high,
        "tier": "high/tool-gate" if risco == "high" else "low",
        "pronto_para_revisao_humana": tier["ok"],
        "motivo": "pronto para revisão humana (R103 — promoção ainda exige humano)" if tier["ok"]
                  else "faltam: " + ", ".join(faltas),
    }


def _risco_map():
    """risco por template a partir de templates.json (fallback: low)."""
    try:
        with open(TEMPLATES, encoding="utf-8") as f:
            tpl = json.load(f)
        return {k: v.get("risco", "low") for k, v in tpl.items() if isinstance(v, dict) and not k.startswith("_")}
    except Exception:
        return {}


def calibrate(paths, bins=DEFAULT_BINS):
    records, fontes = [], []
    for p in paths:
        recs, bad = load_jsonl(p)
        fontes.append({"arquivo": p, "linhas": len(recs), "invalidas": bad})
        for rec in recs:
            records.extend(normalize(rec))
    metrics = compute_metrics(records, bins=bins)
    rmap = _risco_map()
    templates = {}
    for key, m in metrics.items():
        templates[key] = dict(m)
        templates[key]["promotion_readiness"] = readiness(m, rmap.get(m["template"], "low"))
    return {
        "gerado": datetime.datetime.now().isoformat(timespec="seconds"),
        "bins": bins,
        "fontes": fontes,
        "registros_metricos": len(records),
        "templates": templates,
        "recomendacao": "NENHUMA promoção automática: templates em sombra permanecem sombra "
                         "até n + métricas + revisão humana (R103).",
    }


# ---------------------------------------------------------------- saída
def to_markdown(res):
    linhas = [
        "# Calibração da malha JEV — " + res["gerado"],
        "",
        f"- Fontes: " + "; ".join(f"{f['arquivo']} ({f['linhas']} linhas, {f['invalidas']} inválidas)" for f in res["fontes"]),
        f"- Registros métricos: {res['registros_metricos']} · Bins ECE: {res['bins']}",
        f"- Régua: low n≥{LOW_N} & top1≥{LOW_TOP1} · high/tool-gate n≥{HIGH_N} & ECE≤{HIGH_ECE} & blocked=false",
        "",
        "| template.question | risco | n | rotulados | top-1 | acurácia | Brier | ECE | p50 ms | p95 ms | blocked | pronto |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for key, m in sorted(res["templates"].items()):
        pr = m["promotion_readiness"]
        fmt = lambda v: "—" if v is None else f"{v:.4f}" if isinstance(v, float) else str(v)
        linhas.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            key, pr["risco"], m["n"], m["labeled_n"], fmt(m["top1"]), fmt(m["accuracy"]),
            fmt(m["brier"]), fmt(m["ece"]), fmt(m["latency_p50_ms"]), fmt(m["latency_p95_ms"]),
            m["blocked"], "sim*" if pr["pronto_para_revisao_humana"] else "não"))
    linhas += ["", r"\* pronto = pronto para **revisão humana** — promoção exige humano (R103).", ""]
    for key, m in sorted(res["templates"].items()):
        if m["bins_confianca"]:
            linhas.append(f"## Bins de confiança — {key}")
            linhas.append("| bin | n | conf média | acurácia |")
            linhas.append("|---|---|---|---|")
            for b in m["bins_confianca"]:
                linhas.append(f"| {b['bin']} | {b['n']} | {b['conf_media']} | {b['acuracia']} |")
            linhas.append("")
    linhas.append("> " + res["recomendacao"])
    return "\n".join(linhas) + "\n"


# ---------------------------------------------------------------- selftest
def selftest():
    ok = True

    def check(nome, cond, detalhe=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + nome, detalhe, flush=True)
        ok = ok and cond

    # Brier binário: p=0.8 acertou => (0.8-1)^2=0.04; p=0.6 errou => (0.6-0)^2=0.36 => média 0.20
    b = (_brier_one("a", 0.8, None, "a") + _brier_one("a", 0.6, None, "b")) / 2
    check("brier-binario", abs(b - 0.20) < 1e-9, f"{b}")
    # Brier multiclasse: p={a:.7,b:.3} label=a => (0.3)^2+(0.3)^2=0.18
    b = _brier_one("a", 0.7, {"a": 0.7, "b": 0.3}, "a")
    check("brier-multiclasse", abs(b - 0.18) < 1e-9, f"{b}")
    # ECE: 2 registros conf 0.9 (2 acertos => acc 1.0) + 2 conf 0.5 (0 acertos), bins=10
    recs = ([{"predicted": "x", "confidence": 0.9, "probabilities": {}, "label": "x", "blocked": False}] * 2 +
            [{"predicted": "x", "confidence": 0.5, "probabilities": {}, "label": "y", "blocked": False}] * 2)
    ece, tbl = _ece(recs, 10)
    # bin[9]: n=2, acc=1.0, conf=0.9 => 0.1; bin[5]: n=2, acc=0.0, conf=0.5 => 0.5
    # ECE = (2/4)*0.1 + (2/4)*0.5 = 0.30
    check("ece-manual", abs(ece - 0.30) < 1e-9, f"{ece}")
    # readiness
    m = {"n": 50, "top1": 0.8, "accuracy": 0.8, "ece": 0.04, "brier": 0.1, "blocked": False}
    check("readiness-low-ok", readiness(m, "low")["pronto_para_revisao_humana"])
    m2 = dict(m, n=49)
    check("readiness-low-falta-n", not readiness(m2, "low")["pronto_para_revisao_humana"])
    m3 = dict(m, n=200, ece=0.05)
    check("readiness-high-ok", readiness(m3, "high")["pronto_para_revisao_humana"])
    m4 = dict(m3, blocked=True)
    check("readiness-high-blocked", not readiness(m4, "high")["pronto_para_revisao_humana"])
    m5 = dict(m3, ece=0.06)
    check("readiness-high-ece", not readiness(m5, "high")["pronto_para_revisao_humana"])
    # normalização sombra + golden
    s = normalize({"template": "t", "results": {"q": {"value": True, "confidence": 0.7}}, "latency_ms": 5.0})
    check("norm-sombra", len(s) == 1 and s[0]["predicted"] is True and s[0]["confidence"] == 0.7)
    g = normalize({"template": "t", "expected": {"q": "faq"}, "predicted": {"q": "faq"}, "confidence": 0.9, "latency_ms": 1.0})
    check("norm-golden", len(g) == 1 and g[0]["label"] == "faq" and g[0]["predicted"] == "faq")
    p = normalize({"template": "t", "question": "q", "predicted": "kb", "confidence": 0.4, "label": "kb"})
    check("norm-plano", len(p) == 1 and p[0]["label"] == "kb")
    # percentile
    check("p50-p95", _percentile(sorted([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]), 0.5) == 5.5)
    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Calibração da malha JEV (sombra/golden)")
    ap.add_argument("jsonl", nargs="*", help="arquivos JSONL (sombra e/ou golden)")
    ap.add_argument("--shadow", help="atalho: equivale a passar o mesh-shadow.jsonl")
    ap.add_argument("--bins", type=int, default=DEFAULT_BINS, help=f"bins de ECE (default {DEFAULT_BINS})")
    ap.add_argument("--out-json", help="escreve resultado JSON neste path")
    ap.add_argument("--out-md", help="escreve relatório markdown neste path")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    paths = list(args.jsonl)
    if args.shadow:
        paths.append(args.shadow)
    if not paths:
        ap.error("informe ao menos 1 JSONL (posicional ou --shadow)")
    res = calibrate(paths, bins=args.bins)
    out = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out_json:
        with open(args.out_json, "w", encoding="utf-8") as f:
            f.write(out + "\n")
    if args.out_md:
        with open(args.out_md, "w", encoding="utf-8") as f:
            f.write(to_markdown(res))
    if not args.out_json:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
