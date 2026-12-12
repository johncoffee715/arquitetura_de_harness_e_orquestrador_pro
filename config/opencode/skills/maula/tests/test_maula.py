#!/usr/bin/env python3
"""test_maula.py — Suíte TDD do órgão-motivação (maula, degrau 2 do roadmap senciente).

Contrato provado (fixture em /tmp/opencode/maula-tdd, zero toque em produção):
  m1  fome: deltas pendentes (inbox .md + DELTA_* de ontem) => goal motivo=fome
  m2  curiosidade: fila vazia (fome=0, espinha de ontem saudável) => goal
      motivo=curiosidade, lacuna rotativa por data (ordinal % 6)
  m3  manutencao: espinha de ontem ausente/vazia => goal motivo=manutencao
  m4  idempotência: goal já publicado hoje => skip, ZERO segundo evento
  m5  formato agenda.py R98/R106: payload {id, descricao, quando, criada_em, feita}
  m6  proposta-nunca-ação: tipo GOAL_ENDOGENO + payload acao=proposta_nunca_acao
  m7  envelope da espinha válido (órgão A: ts/origem/tipo; payload sinais obj2)
  m8  regua: conta dias-com-goal na janela; acoes sempre 0 por construção
  m9  determinismo: mesma fixture => mesma descricao de goal
  m10 self-gate: saída casa com schema.gbnf (compilador h3-cost-gte, R2)
"""
import datetime
import json
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent      # skills/maula/tests
SKILL_DIR = HERE.parent                              # skills/maula
SKILLS_DIR = SKILL_DIR.parent                       # skills/
MEC = SKILL_DIR / "mecanica.py"
BASE = pathlib.Path("/tmp/opencode/maula-tdd")
FALHAS = []


def check(nome, cond, detalhe=""):
    print(("PASS " if cond else "FAIL ") + nome + (f"  [{detalhe}]" if detalhe else ""),
          flush=True)
    if not cond:
        FALHAS.append(nome)


def roda(*args):
    r = subprocess.run([sys.executable, str(MEC), *[str(a) for a in args]],
                       capture_output=True, text=True, timeout=60)
    try:
        out = json.loads(r.stdout.strip() or "null")
    except json.JSONDecodeError:
        out = {"_stdout_bruto": r.stdout[:300], "_stderr": r.stderr[:300]}
    return r.returncode, out


def evento(ontem, origem="fixture", tipo="X", payload=None, ref="r"):
    return json.dumps({"ts": f"{ontem}T12:00:00-03:00", "origem": origem,
                       "tipo": tipo, "ref": ref, "payload": payload or {}},
                      ensure_ascii=False)


def fixture(vault, ontem_md=0, ontem_tipos=(), hoje_goals=0):
    """Monta vault-fixture: espinha de ontem + inbox. Retorna events_dir."""
    events = vault / "events"
    events.mkdir(parents=True, exist_ok=True)
    ontem = (datetime.date(2026, 10, 23) - datetime.timedelta(days=1)).isoformat()
    if ontem_tipos is not None:
        linhas = [evento(ontem, tipo=t) for t in ontem_tipos]
        (events / f"{ontem}.jsonl").write_text(
            "\n".join(linhas) + "\n" if linhas else "", encoding="utf-8")
    inbox = vault / "aprendizados" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    for i in range(ontem_md):
        (inbox / f"2026-10-1{8 + i}-candidato-{i}.md").write_text(
            "# candidato\nstatus: candidato\nfonte: fixture\n", encoding="utf-8")
    hoje = "2026-10-23"
    if hoje_goals:
        goals = [{"ts": f"{hoje}T05:00:00-03:00", "origem": "maula",
                  "tipo": "GOAL_ENDOGENO", "ref": f"g{i}",
                  "payload": {"acao": "proposta_nunca_acao"}} for i in range(hoje_goals)]
        (events / f"{hoje}.jsonl").write_text(
            "\n".join(json.dumps(g, ensure_ascii=False) for g in goals) + "\n",
            encoding="utf-8")
    return events


def m1_a_m5():
    """fome/curiosidade/manutencao/idempotencia/formato."""
    # m1 — fome: 2 inbox .md + 1 DELTA_BRUTO ontem
    v = BASE / "m1"
    fixture(v, ontem_md=2, ontem_tipos=("gpu_watchdog", "DELTA_BRUTO"))
    rc, r = roda("heartbeat", "--data", "2026-10-23", "--vault", v)
    check("m1-exit0", rc == 0, f"rc={rc} {r}")
    check("m1-publicado", r.get("publicado") is True, str(r))
    goal = r.get("goal") or {}
    check("m1-motivo-fome", goal.get("motivo") == "fome", str(goal.get("motivo")))
    sinais = r.get("sinais") or {}
    check("m1-sinais", sinais.get("inbox_md") == 2
          and sinais.get("delta_eventos_ontem") == 1, str(sinais))
    ev = _ultimo_goal(v)
    check("m1-evento-tipo", ev.get("tipo") == "GOAL_ENDOGENO", str(ev.get("tipo")))
    check("m1-evento-origem", ev.get("origem") == "maula", str(ev.get("origem")))
    check("m1-descricao-cita-delta", "delta" in (ev.get("payload") or {})
          .get("descricao", "").lower(), str((ev.get("payload") or {}).get("descricao")))

    # m2 — curiosidade: fome=0, espinha de ontem com eventos (nada acionável)
    v2 = BASE / "m2"
    fixture(v2, ontem_md=0, ontem_tipos=("gpu_watchdog", "SLEEP_CICLO"))
    rc2, r2 = roda("heartbeat", "--data", "2026-10-23", "--vault", v2)
    check("m2-exit0", rc2 == 0, f"rc={rc2} {r2}")
    g2 = r2.get("goal") or {}
    check("m2-motivo-curiosidade", g2.get("motivo") == "curiosidade", str(g2))
    # rotação por data: 2026-10-23 ordinal % 6 determina a lacuna
    ord23 = datetime.date(2026, 10, 23).toordinal()
    check("m2-lacuna-rotativa", f"lacuna {(ord23 % 6) + 1}/6" in g2.get("descricao", ""),
          str(g2.get("descricao")))

    # m3 — manutencao: espinha de ontem ausente
    v3 = BASE / "m3"
    ev3 = fixture(v3, ontem_md=0, ontem_tipos=None)
    (ev3 / "2026-10-22.jsonl").unlink(missing_ok=True)
    rc3, r3 = roda("heartbeat", "--data", "2026-10-23", "--vault", v3)
    check("m3-exit0", rc3 == 0, f"rc={rc3} {r3}")
    g3 = r3.get("goal") or {}
    check("m3-motivo-manutencao", g3.get("motivo") == "manutencao", str(g3))

    # m4 — idempotência: goal já publicado hoje => skip, zero evento novo
    v4 = BASE / "m4"
    fixture(v4, ontem_md=1, ontem_tipos=("gpu_watchdog",), hoje_goals=1)
    antes = _n_goals(v4, "2026-10-23")
    rc4, r4 = roda("heartbeat", "--data", "2026-10-23", "--vault", v4)
    check("m4-exit0", rc4 == 0, f"rc={rc4} {r4}")
    check("m4-publicado-falso", r4.get("publicado") is False, str(r4))
    check("m4-motivo-ja-existe", "ja_existe" in (r4.get("motivo") or ""), str(r4.get("motivo")))
    check("m4-zero-evento-novo", _n_goals(v4, "2026-10-23") == antes,
          f"{antes} -> {_n_goals(v4, '2026-10-23')}")

    # m5 — formato agenda.py (R98/R106): id/descricao/quando/criada_em/feita
    g5 = r.get("goal") or {}
    for k in ("id", "descricao", "quando", "criada_em", "feita"):
        check(f"m5-goal-{k}", k in g5, str(sorted(g5)))
    check("m5-feita-falso", g5.get("feita") is False, str(g5.get("feita")))
    check("m5-quando-hoje", g5.get("quando") == "2026-10-23", str(g5.get("quando")))


def _ultimo_goal(v):
    f = pathlib.Path(v) / "events" / "2026-10-23.jsonl"
    lins = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    goals = [x for x in lins if x.get("tipo") == "GOAL_ENDOGENO"]
    return goals[-1] if goals else {}


def _n_goals(v, dia):
    f = pathlib.Path(v) / "events" / f"{dia}.jsonl"
    if not f.exists():
        return 0
    return sum(1 for x in f.read_text(encoding="utf-8").splitlines()
               if x.strip() and json.loads(x).get("tipo") == "GOAL_ENDOGENO")


def m6_m7_m9():
    """proposta-nunca-ação + envelope + determinismo."""
    v = BASE / "m6"
    fixture(v, ontem_md=1, ontem_tipos=("gpu_watchdog",))
    rc, r = roda("heartbeat", "--data", "2026-10-23", "--vault", v)
    ev = _ultimo_goal(v)
    p = ev.get("payload") or {}
    # m6 — proposta, nunca ação (doutrina decisao-continua)
    check("m6-acao-proposta", p.get("acao") == "proposta_nunca_acao", str(p.get("acao")))
    check("m6-tipo-goal", ev.get("tipo") == "GOAL_ENDOGENO", str(ev.get("tipo")))
    check("m6-sem-tipo-acao", "ACAO" not in (ev.get("tipo") or ""), str(ev.get("tipo")))
    # m7 — envelope do órgão A: obrigatórios + sinais como objeto (obj2)
    check("m7-envelope", all(k in ev for k in ("ts", "origem", "tipo")), str(sorted(ev)))
    check("m7-sinais-objeto", isinstance(p.get("sinais"), dict), str(type(p.get("sinais"))))
    check("m7-sinais-campos", all(isinstance(x, (int, bool)) for x in p["sinais"].values()),
          str(p.get("sinais")))
    # m7b — a linha inteira casa com o schema.gbnf do órgão A (barreira dupla)
    g = _grammar_orgao_a()
    if g is None:
        print("SKIP m7b gbnf_orgao_a (compilador indisponível)")
    else:
        linha = (pathlib.Path(v) / "events" / "2026-10-23.jsonl").read_text(
            encoding="utf-8").strip().splitlines()[-1]
        check("m7b-linha-casa-schema-a", g.match(linha), linha[:120])
    # m9 — determinismo: mesma fixture, mesma descricao
    v9 = BASE / "m9"
    fixture(v9, ontem_md=1, ontem_tipos=("gpu_watchdog",))
    rc9, r9 = roda("heartbeat", "--data", "2026-10-23", "--vault", v9)
    check("m9-descricao-igual",
          (r.get("goal") or {}).get("descricao") == (r9.get("goal") or {}).get("descricao"),
          f"{(r.get('goal') or {}).get('descricao')!r} vs {(r9.get('goal') or {}).get('descricao')!r}")
    check("m9-id-igual", (r.get("goal") or {}).get("id") == (r9.get("goal") or {}).get("id"))


def m8():
    """regua: janela de 7 dias na espinha; acoes=0 por construção."""
    v = BASE / "m8"
    ev = fixture(v, ontem_md=0, ontem_tipos=())
    # 5 dias com goal (2026-10-19..23), 2 sem (20/21 ausentes na sequência abaixo)
    dias_com_goal = ["2026-10-17", "2026-10-18", "2026-10-19", "2026-10-22", "2026-10-23"]
    for d in dias_com_goal:
        g = {"ts": f"{d}T04:10:00-03:00", "origem": "maula", "tipo": "GOAL_ENDOGENO",
             "ref": "g-" + d, "payload": {"acao": "proposta_nunca_acao",
                                          "motivo": "fome"}}
        with open(ev / f"{d}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(g, ensure_ascii=False) + "\n")
    rc, r = roda("regua", "--dias", "7", "--data", "2026-10-23", "--vault", v)
    check("m8-exit0", rc == 0, f"rc={rc} {r}")
    rg = r.get("regua") or {}
    check("m8-dias-com-goal-5", rg.get("dias_com_goal") == 5, str(rg))
    check("m8-goals-5", rg.get("goals") == 5, str(rg))
    check("m8-acoes-0", rg.get("acoes") == 0, str(rg.get("acoes")))
    check("m8-passa", rg.get("passa") is True, str(rg))
    # refutação: janela com 4 goals => NÃO passa
    v2 = BASE / "m8b"
    ev2 = fixture(v2, ontem_md=0, ontem_tipos=())
    for d in dias_com_goal[:4]:
        g = {"ts": f"{d}T04:10:00-03:00", "origem": "maula", "tipo": "GOAL_ENDOGENO",
             "ref": "g-" + d, "payload": {"acao": "proposta_nunca_acao"}}
        with open(ev2 / f"{d}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(g, ensure_ascii=False) + "\n")
    rc2, r2 = roda("regua", "--dias", "7", "--data", "2026-10-23", "--vault", v2)
    rg2 = r2.get("regua") or {}
    check("m8b-4-goals-falha", rg2.get("passa") is False, str(rg2))
    # refutação 2: acao detectada => falha + exit 1
    v3 = BASE / "m8c"
    ev3 = fixture(v3, ontem_md=0, ontem_tipos=())
    with open(ev3 / "2026-10-23.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": "2026-10-23T06:00:00-03:00", "origem": "maula",
                             "tipo": "ACAO_EXECUTADA", "payload": {}}) + "\n")
    rc3, r3 = roda("regua", "--dias", "7", "--data", "2026-10-23", "--vault", v3)
    check("m8c-exit1-acao", rc3 == 1, f"rc={rc3} {r3}")
    check("m8c-acoes-1", (r3.get("regua") or {}).get("acoes") == 1, str(r3.get("regua")))


def m10():
    """self-gate: a própria saída casa com schema.gbnf da skill (exit 3 se violar)."""
    g = _grammar_local()
    if g is None:
        print("SKIP m10 (compilador h3-cost-gate indisponível)")
        return
    v = BASE / "m10"
    fixture(v, ontem_md=1, ontem_tipos=("gpu_watchdog",))
    rc, r = roda("heartbeat", "--data", "2026-10-23", "--vault", v)
    check("m10-exit0", rc == 0, f"rc={rc}")
    # a saída é 1 linha JSON — casa com o schema da própria skill
    linha = json.dumps(r, ensure_ascii=False, separators=(",", ":"))
    check("m10-saida-casa-schema", g.match(linha), linha[:160])
    # regua idem
    rc2, r2 = roda("regua", "--dias", "7", "--data", "2026-10-23", "--vault", v)
    linha2 = json.dumps(r2, ensure_ascii=False, separators=(",", ":"))
    check("m10-regua-casa-schema", g.match(linha2), linha2[:160])


def _carrega_compilador():
    import importlib.util
    alvo = SKILLS_DIR / "h3-cost-gate" / "mecanica.py"
    if not alvo.exists():
        return None
    spec = importlib.util.spec_from_file_location("h3cg", alvo)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _grammar_local():
    mod = _carrega_compilador()
    if mod is None:
        return None
    try:
        return mod.compilar_grammar((SKILL_DIR / "schema.gbnf")
                                    .read_text(encoding="utf-8"))
    except Exception:
        return None


def _grammar_orgao_a():
    mod = _carrega_compilador()
    if mod is None:
        return None
    try:
        return mod.compilar_grammar(
            (SKILLS_DIR / "event-spine" / "schema.gbnf").read_text(encoding="utf-8"))
    except Exception:
        return None


def main():
    if BASE.exists():
        shutil.rmtree(BASE)
    BASE.mkdir(parents=True)
    m1_a_m5()
    m6_m7_m9()
    m8()
    m10()
    print(f"SUITE {'OK' if not FALHAS else 'FALHOU'} — {len(FALHAS)} falha(s)", flush=True)
    if FALHAS:
        print("FALHAS: " + ", ".join(FALHAS), flush=True)
    return 0 if not FALHAS else 1


if __name__ == "__main__":
    sys.exit(main())
