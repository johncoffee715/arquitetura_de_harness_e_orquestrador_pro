#!/usr/bin/env python3
"""
test_calibra_quarentena.py — bateria TDD (write-first) do middleware de abstenção.

Regras testadas (contrato FORJA #7 — calibra-quarentena):
  1. Tabela consumida = evidência bruta em disco (anti-invenção, R29).
  2. Fail-closed: template sem calibração => ABSTENCAO (nunca trânsito como calibrado).
  3. Acurácia empírica < limiar => ABSTENCAO com motivo + track record anexado.
  4. Template calibrado => PROSSEGUE com acurácia empírica transitando (trânsito calibrado).
  5. n < n_min => ABSTENCAO (evidência insuficiente = fail-closed).
  6. rotulados == 0 => ABSTENCAO (acurácia desconhecida).
  7. Replay REAL golden-121: puro 0.4463; delta seletivo >= +5pp; composto 0.5 >= +5pp;
     FPs confiantes-errados 16 -> 6.
  8. Fixture sintética seed-fixada: reproduzível (digest estável) e delta >= +5pp.
  9. ABSTENCAO nunca silencia: decisao_original preservada no envelope.
 10. Envelope obedece os enums do contrato (veredito/motivo).

Rodar:  python3 test_calibra_quarentena.py
"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import mecanica as cq  # noqa: E402

EXECUTADOS = []   # coleção real de checks rodados (denominador nunca hardcoded)
FALHAS = []


def check(nome, cond, detalhe=""):
    status = "PASS " if cond else "FAIL "
    print(f"{status}{nome} {detalhe}", flush=True)
    EXECUTADOS.append(nome)
    if not cond:
        FALHAS.append(nome)


# 1 — tabela x evidência bruta (nunca inventa número)
errs = cq.verificar_tabela()
check("tabela==evidencia_bruta", errs == [], f"erros={errs}")

# 2 — fail-closed: template desconhecido
env = cq.gate("nao.existe.template")
check("gate-fail-closed-desconhecido",
      env["veredito"] == "ABSTENCAO" and env["motivo"] == "template_sem_calibracao",
      f"motivo={env['motivo']}")

# 3 — acurácia empírica < limiar => ABSTENCAO (o caso gateb.policy: conf 0.97, acc 0.2727)
env = cq.gate("gateb.policy", decisao={"conforme": False}, confianca=0.9746)
check("gate-abstencao-abaixo-limiar",
      env["veredito"] == "ABSTENCAO" and env["motivo"] == "acuracia_abaixo_limiar"
      and abs(env["acuracia_empirica"] - 0.2727) < 5e-4 and env["n_calibracao"] == 11,
      f"acc={env['acuracia_empirica']} n={env['n_calibracao']}")
check("abstencao-nao-silencia",
      env["decisao_original"] == {"conforme": False} and env["confianca_original"] == 0.9746,
      "decisao_original preservada")

# 4 — template calibrado => PROSSEGUE com track record
env = cq.gate("watchdog.acao", decisao={"acao": "logar"}, confianca=0.6)
check("gate-prosegue-calibrado",
      env["veredito"] == "PROSSEGUE" and env["motivo"] == "ok_calibrado"
      and abs(env["acuracia_empirica"] - 0.7143) < 5e-4
      and env["decisao_original"] == {"acao": "logar"},
      f"acc={env['acuracia_empirica']}")

# 5 — n < n_min (override de config) => ABSTENCAO
env = cq.gate("watchdog.acao", config={"n_min": 20})
check("gate-n-insuficiente",
      env["veredito"] == "ABSTENCAO" and env["motivo"] == "n_insuficiente",
      f"n={env['n_calibracao']} n_min={env['n_min']}")

# 6 — rotulados == 0 => ABSTENCAO (acurácia desconhecida)
env = cq.gate("aprendiz.actionable", decisao={"acionavel": True})
check("gate-sem-rotulos",
      env["veredito"] == "ABSTENCAO" and env["motivo"] == "sem_calibracao_rotulada",
      f"rotulados={env['rotulados']}")

# 7 — replay REAL do golden-121 (evidência em disco)
rep = cq.replay()
check("replay-puro-baseline",
      abs(rep["puro"]["acuracia"] - 0.4463) < 1e-3,
      f"puro={rep['puro']['acuracia']:.4f} ({rep['puro']['ok']}/{rep['n']})")
check("replay-delta-seletivo-5pp", rep["deltas"]["seletiva_pp"] >= 5.0,
      f"seletiva={rep['quarentena']['acuracia_seletiva']:.4f} "
      f"delta=+{rep['deltas']['seletiva_pp']:.2f}pp cobertura={rep['quarentena']['cobertura']:.4f}")
check("replay-delta-composto-5pp", rep["deltas"]["composto_050_pp"] >= 5.0,
      f"composto050=+{rep['deltas']['composto_050_pp']:.2f}pp")
check("replay-fp-confiantes-16-6",
      rep["fp_confiantes"]["antes"] == 16 and rep["fp_confiantes"]["depois"] == 6,
      f"antes={rep['fp_confiantes']['antes']} depois={rep['fp_confiantes']['depois']} "
      f"pior_conf_errada={rep['fp_confiantes']['pior_confianca_errada']}")

# 8 — fixture sintética reproduzível (seed fixa)
f1 = cq.fixture_sintetica(seed=20260923)
f2 = cq.fixture_sintetica(seed=20260923)
check("fixture-reproduzivel", f1["digest"] == f2["digest"], f"digest={f1['digest'][:16]}...")
check("fixture-delta-5pp",
      f1["deltas"]["seletiva_pp"] >= 5.0 and f1["deltas"]["composto_050_pp"] >= 5.0,
      f"seletiva=+{f1['deltas']['seletiva_pp']:.2f}pp composto050=+{f1['deltas']['composto_050_pp']:.2f}pp "
      f"n={f1['n']}")

# 9/10 — contrato do envelope: enums válidos em todos os cenários
envs = [cq.gate("gateb.grounded"), cq.gate("estado.memoria"),
        cq.gate("cientista.evidence"), cq.gate("x.y")]
check("envelope-enums-validos",
      all(e["veredito"] in ("PROSSEGUE", "ABSTENCAO") and e["exit_status"] == "ok"
          and e["motivo"] in ("ok_calibrado", "acuracia_abaixo_limiar", "n_insuficiente",
                              "sem_calibracao_rotulada", "template_sem_calibracao")
          for e in envs),
      "veredito/motivo/exit_status dentro do contrato")

print(f"\nTESTES: {len(EXECUTADOS) - len(FALHAS)}/{len(EXECUTADOS)} PASS"
      + (f" | FALHAS: {FALHAS}" if FALHAS else ""),
      flush=True)
sys.exit(1 if FALHAS else 0)
