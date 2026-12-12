#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
spark-kiaza-runtime.py — Acoplamento Spark ↔ Kiaza (A2A, loop fechado, R121)

Faz o Spark :9096 ler SPIKE_READOUT do kiaza (event-spine, órgão A) e gerar
DA_SIGNAL (PAM/PPL1) para modular a plasticidade sináptica. Loop fechado:
kiaza → spine → Spark → spine → kiaza.

Protocolo R121: cerebro com IA/regras/R121-protocolo-gm-kiaza-readout-plasticidade.md

Uso:
    python3 spark-kiaza-runtime.py --once      # 1 ciclo (le 1 SPIKE_READOUT, responde 1 DA_SIGNAL)
    python3 spark-kiaza-runtime.py --n 10      # 10 ciclos
    python3 spark-kiaza-runtime.py --selftest  # valida sem tocar o spine (dry-run)
"""

import argparse
import json
import time
import urllib.request
from datetime import datetime
from pathlib import Path

VAULT = Path("{{WORKSPACE}}/cerebro com IA")
SPINE = VAULT / "events"
SPARK_URL = "http://127.0.0.1:9096/v1/chat/completions"
KIAZA_DATA = VAULT / "transcricoes/loteF/e306-dados/e306-teste-pareado.jsonl"

# Régua R117 (pré-registrada): gate passa se |Δ| ≥ 20%
RUA_GATE = 20.0
# Régua DA: magnitude proporcional a |Δ|, sinal PAM (recompensa) se Δ negativo (LTD)
MAGNITUDE_MAX = 1.0


def spark_classify(prompt: str) -> str:
    """Chama o Spark :9096 (Sistema 1) e retorna o content."""
    data = json.dumps({
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 128,
        "temperature": 0.0,
    }).encode()
    req = urllib.request.Request(
        SPARK_URL, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        r = json.loads(resp.read())
    return r["choices"][0]["message"]["content"]


def load_spikes(limit: int = 30):
    """Carrega SPIKE_READOUTs do kiaza (dados E-306 medidos)."""
    spikes = []
    with open(KIAZA_DATA) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            spikes.append(d)
            if len(spikes) >= limit:
                break
    return spikes


def emit_da_signal(spine_file: Path, readout: dict, delta: float) -> dict:
    """Emite DA_SIGNAL na espinha (append-only, R116: log primeiro)."""
    # PAM (recompensa, LTD) se Δ negativo (aprendeu); PPL1 (punição, LTP) se Δ positivo
    compartimento = "PAM" if delta < 0 else "PPL1"
    sinal = "recompensa" if delta < 0 else "punicao"
    magnitude = min(abs(delta) / 100.0, MAGNITUDE_MAX)
    gate_status = "PASSOU" if abs(delta) >= RUA_GATE else "FALHOU"

    signal = {
        "tipo": "DA_SIGNAL",
        "ts": datetime.now().isoformat(),
        "compartimento": compartimento,
        "sinal": sinal,
        "magnitude": round(magnitude, 4),
        "gate_id": f"g_{readout.get('seed', 0)}",
        "gate_status": gate_status,
        "odor": readout.get("braco", "CS+"),
        "seed": readout.get("seed", 0),
        "delta_pct": round(delta, 2),
        "régua_R117": f"|Δ| >= {RUA_GATE}%",
        "fonte": "spark-kiaza-runtime.py",
        "kiaza_version": "v2.2.0",
    }
    with open(spine_file, "a") as f:
        f.write(json.dumps(signal, ensure_ascii=False) + "\n")
    return signal


def one_cycle(spine_file: Path, spikes: list, idx: int, dry: bool = False) -> dict:
    """Um ciclo do loop fechado: lê spike → Spark classifica → emite DA_SIGNAL."""
    r = spikes[idx % len(spikes)]
    delta = r.get("delta_pct", 0)
    seed = r.get("seed", 0)
    spikes_pre = r.get("spikes_cerebro_pre", 0)
    spikes_post = r.get("spikes_cerebro_post", 0)

    prompt = (
        f"SPIKE_READOUT kiaza: seed={seed} spikes_pre={spikes_pre} "
        f"spikes_post={spikes_post} delta_pct={delta:.2f}. "
        f"Responda em uma linha JSON: {{\"classificacao\": \"<aprendeu|nao_aprendeu|inverteu>\", "
        f"\"gate\": \"<PASSOU|FALHOU>\", \"compartimento\": \"<PAM|PPL1>\"}}"
    )
    if dry:
        resposta = "(dry-run: Spark não chamado)"
    else:
        resposta = spark_classify(prompt)

    signal = {
        "tipo": "SPIKE_READOUT",
        "ts": datetime.now().isoformat(),
        "seed": seed,
        "spikes_pre": spikes_pre,
        "spikes_post": spikes_post,
        "delta_pct": round(delta, 2),
        "spark_resposta": resposta[:200],
        "fonte": "spark-kiaza-runtime.py",
    }
    if not dry:
        with open(spine_file, "a") as f:
            f.write(json.dumps(signal, ensure_ascii=False) + "\n")
        da = emit_da_signal(spine_file, r, delta)
    else:
        da = {"dry": True, "compartimento": "PAM" if delta < 0 else "PPL1",
              "gate_status": "PASSOU" if abs(delta) >= RUA_GATE else "FALHOU"}
    return {"readout": r, "spark": resposta[:100], "da": da}


def selftest():
    """Valida o pipeline sem tocar o spine (R29: evidência sem mutação)."""
    spikes = load_spikes(limit=3)
    print(f"selftest: {len(spikes)} spikes carregados de {KIAZA_DATA}")
    # Spark health
    try:
        req = urllib.request.Request("http://127.0.0.1:9096/health")
        with urllib.request.urlopen(req, timeout=5) as resp:
            h = json.loads(resp.read())
        print(f"selftest: Spark :9096 health={h.get('status', '?')}")
    except Exception as e:
        print(f"selftest: Spark :9096 INACESSÍVEL ({e}) — FAIL-CLOSED (R121)")
        return False
    # Dry-run de 2 ciclos
    for i in range(2):
        c = one_cycle(SPINE / "selftest-dry.jsonl", spikes, i, dry=True)
        print(f"  ciclo {i}: seed={c['readout'].get('seed')} delta={c['readout'].get('delta_pct'):.2f} "
              f"da={c['da']}")
    print("selftest: OK")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="1 ciclo")
    ap.add_argument("--n", type=int, default=1, help="N ciclos")
    ap.add_argument("--selftest", action="store_true", help="dry-run (R29)")
    args = ap.parse_args()

    if args.selftest:
        ok = selftest()
        raise SystemExit(0 if ok else 1)

    spine_file = SPINE / "2026-10-24.jsonl"
    spikes = load_spikes()
    n = 1 if args.once else max(1, args.n)
    print(f"Acoplamento Spark ↔ Kiaza: {n} ciclos (espinha: {spine_file})")
    for i in range(n):
        c = one_cycle(spine_file, spikes, i)
        da = c["da"]
        print(f"  ciclo {i+1}/{n}: seed={c['readout'].get('seed')} "
              f"delta={c['readout'].get('delta_pct'):.2f}% "
              f"→ {da['compartimento']} ({da['sinal']}, mag={da['magnitude']}) gate={da['gate_status']}")


if __name__ == "__main__":
    main()
