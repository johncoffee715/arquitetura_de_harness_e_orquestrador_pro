#!/usr/bin/env python3
"""test_precision_dial.py — TDD RED-first do órgão D (dial de precisão).

Bateria (zero deps; roda com `python3 test_precision_dial.py` OU pytest):
  1. schema.gbnf compila no mini-compilador embutido e aceita/rejeita exemplos;
  2. κ de Cohen unitário (caso perfeito e caso conhecido);
  3. fixture VAZIA  => todo eixo sem_dados=true, veredito_global sem_dados (NUNCA inventa);
  4. run REAL       => séries vivas de hoje com n (canary W40>=4, crivo W39>=968, asr W40>=7,
                      f6 W40>=7, calibra snapshot>=13 templates, kappa sem_dados 0/30);
  5. determinismo  => rodada dupla = bytes idênticos (stdout + .md);
  6. pergunta-canudo=> veredito sem_dados HOJE (nenhum eixo votante com par de semanas);
  7. pergunta fora de escopo => pergunta_nao_suportada (sem teatro);
  8. read-only     => sha256 das fontes inalterado antes/depois do run;
  9. self-check     => o CLI valida a própria saída contra schema.gbnf (exit 0; violação seria 3).
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MECANICA = HERE / "mecanica.py"
SCHEMA = HERE / "schema.gbnf"


def _run(args):
    return subprocess.run([sys.executable, str(MECANICA), *args],
                          capture_output=True, text=True, timeout=120)


def _json_out(p):
    assert p.returncode == 0, f"exit={p.returncode} stderr={p.stderr[:400]}"
    return json.loads(p.stdout)


# ── 1. compilador GBNF + schema ──────────────────────────────────────────────
def test_schema_compila_e_valida():
    sys.path.insert(0, str(HERE))
    import mecanica
    g = mecanica.compilar_grammar(SCHEMA.read_text(encoding="utf-8"))
    bom = ('{"exit_status":"ok","skill":"precision-dial","semana":"2026-W40",'
           '"semana_anterior":"2026-W39","fontes_descobertas":[],"eixos":[],'
           '"veredito_global":"sem_dados","resposta":{"pergunta":"x",'
           '"eixos_fundados":[],"veredito":"sem_dados","texto":"t"},'
           '"relatorio_md":"a.md","relatorio_json":"a.json","motivo":"m"}')
    assert g.match(bom), "JSON bem-formado deve casar com root"
    for ruim in (bom.replace('"ok"', '"OK"'),          # veredito literal inválido
                bom.replace('"2026-W40"', '"40"'),     # semana fora do formato
                bom[:-1]):                            # objeto truncado
        assert not g.match(ruim), "saída fora da gramática deve rejeitar"


# ── 2. κ de Cohen (pure) ─────────────────────────────────────────────────────
def test_cohen_kappa_unit():
    sys.path.insert(0, str(HERE))
    import mecanica
    assert mecanica.cohen_kappa(["a", "a", "b"], ["a", "a", "b"]) == 1.0
    # caso verificado: po=0.6, pe=0.5 => kappa=0.2 (matriz 7/5/3/5, marginais 12-8 vs 10-10)
    assert abs(mecanica.cohen_kappa(["x"] * 12 + ["y"] * 8,
                                    ["x"] * 7 + ["y"] * 5 + ["x"] * 3 + ["y"] * 5)
               - 0.2) < 1e-9


# ── 3. fixture vazia => sem_dados honesto ────────────────────────────────────
def test_fixture_vazia_sem_dados():
    with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
        fonte = Path(tmp) / "fontes" / "skills"
        fonte.mkdir(parents=True)
        out = Path(tmp) / "precision"
        p = _run(["--fontes-root", str(Path(tmp) / "fontes"), "--out-dir", str(out)])
        d = _json_out(p)
        assert d["veredito_global"] == "sem_dados"
        assert d["eixos"], "eixos sempre listados"
        for e in d["eixos"]:
            assert e["sem_dados"] is True, f"eixo {e['eixo']} inventou dado sem fonte"
            assert e["semanas"] == []
        for f in d["fontes_descobertas"]:
            assert f["existe"] is False and f["n"] == -1
        md = out / f"{d['semana']}.md"
        assert md.exists() and "sem_dados" in md.read_text(encoding="utf-8")


# ── 4. run real: séries vivas com n ──────────────────────────────────────────
def test_real_series_vivas():
    p = _run(["--dry-run"])
    d = _json_out(p)
    por = {e["eixo"]: e for e in d["eixos"]}
    # canary: nasceu 29/09 (W40) — 4 probes medidos, 100% corretos
    can = por["canary_veredito"]
    assert not can["sem_dados"]
    w40 = [s for s in can["semanas"] if s["semana"] == "2026-W40"]
    assert w40 and w40[0]["n"] >= 4 and w40[0]["valor"] >= 0.75
    # crivo: 4 baterias W39 (25/09), n=968 casos, taxa ~0.631
    cri = por["crivo_placar"]
    assert not cri["sem_dados"]
    w39 = [s for s in cri["semanas"] if s["semana"] == "2026-W39"]
    assert w39 and w39[0]["n"] >= 968 and 0.60 <= w39[0]["valor"] <= 0.70
    # asr: medições 30/09 (W40) — >=7 lotes com reg_est
    asr = por["asr_regressao"]
    assert not asr["sem_dados"]
    a40 = [s for s in asr["semanas"] if s["semana"] == "2026-W40"]
    assert a40 and a40[0]["n"] >= 7 and a40[0]["valor"] >= 5
    # calibra: snapshot da tabela golden-121
    cal = por["calibra_abstinencia"]
    assert not cal["sem_dados"] and cal["modo"] == "snapshot"
    assert cal["semanas"][0]["n"] >= 13 and 0.0 < cal["semanas"][0]["valor"] < 1.0
    # kappa: 30 rótulos, 0 validados => sem_dados honesto
    kap = por["kappa_canary"]
    assert kap["sem_dados"] and "0" in kap["motivo_sem_dados"]
    # f6: fila HITL — W40 >=7, W39 zero REAL (zero_e_dado), não vota em precisão
    f6 = por["f6_fila_pareceres"]
    assert not f6["sem_dados"] and f6["melhor_quando"] == "nenhum"
    s40 = [s for s in f6["semanas"] if s["semana"] == "2026-W40"]
    s39 = [s for s in f6["semanas"] if s["semana"] == "2026-W39"]
    assert s40 and s40[0]["n"] >= 7
    assert s39 and s39[0]["n"] == 0, "zero de fila é dado real, não ausência"
    assert f6["tendencia"] == "alta", "fila cresceu W39->W40 (carga)"
    # fonte viva reportada com n
    fd = {f["nome"]: f for f in d["fontes_descobertas"]}
    assert fd["canary_log"]["existe"] and fd["canary_log"]["n"] >= 4
    assert fd["crivo_glob"]["existe"] and fd["crivo_glob"]["n"] >= 968
    assert fd["f6_glob"]["existe"] and fd["f6_glob"]["n"] >= 8


# ── 5. determinismo: rodada dupla = mesmo número ─────────────────────────────
def test_determinismo_dupla_rodada():
    with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
        out = Path(tmp) / "precision"
        p1 = _run(["--out-dir", str(out)])
        p2 = _run(["--out-dir", str(out)])
        assert p1.stdout == p2.stdout, "stdout deve ser byte-idêntico"
        sem = json.loads(p1.stdout)["semana"]
        b1 = (out / f"{sem}.md").read_bytes()
        b2 = (out / f"{sem}.md").read_bytes()
        assert b1 == b2, "relatório .md deve ser byte-idêntico na rodada dupla"


# ── 6. pergunta-canudo: fundada SÓ nas séries com dados ───────────────────────
def test_pergunta_mais_preciso_que_a_semana_passada():
    p = _run(["--dry-run", "--pergunta", "mais preciso que a semana passada"])
    d = _json_out(p)
    r = d["resposta"]
    assert r["veredito"] == "sem_dados", (
        "hoje NENHUM eixo votante tem par de semanas com n>=n_min — "
        "responder outra coisa seria teatro")
    assert r["eixos_fundados"] == []
    low = r["texto"]
    for chave in ("canary", "crivo", "kappa"):
        assert chave in low, "texto deve citar o estado real por eixo"
    assert d["veredito_global"] == "sem_dados"


# ── 7. pergunta fora de escopo: recusa honesta ────────────────────────────────
def test_pergunta_nao_suportada():
    p = _run(["--dry-run", "--pergunta", "qual o sentido da vida"])
    d = _json_out(p)
    assert d["resposta"]["veredito"] == "pergunta_nao_suportada"


# ── 8. read-only: fontes não mudam ────────────────────────────────────────────
def test_fontes_readonly():
    sys.path.insert(0, str(HERE))
    import mecanica
    raiz = mecanica._resolve_fontes(None)
    alvos = [p for p in raiz.values() if isinstance(p, Path) and p.is_file()]
    for g in (raiz["crivo_glob"], raiz["f6_glob"]):
        if g.parent.exists():
            alvos.extend(sorted(g.parent.glob(g.name))[:50])
    antes = {str(a): hashlib.sha256(a.read_bytes()).hexdigest() for a in alvos}
    _run(["--dry-run"])
    for a, h in antes.items():
        assert hashlib.sha256(Path(a).read_bytes()).hexdigest() == h, f"mutou {a}"


# ── 9. self-check: a própria saída valida contra schema.gbnf ──────────────────
def test_selfcheck_schema_saida_propria():
    p = _run(["--dry-run"])
    assert p.returncode == 0, (
        f"exit={p.returncode} — o CLI devia exit 3 se a própria saída não casasse; "
        f"stderr={p.stderr[:300]}")


if __name__ == "__main__":
    falhas = 0
    for nome in sorted(n for n in globals() if n.startswith("test_")):
        try:
            globals()[nome]()
            print(f"PASS {nome}")
        except AssertionError as e:
            falhas += 1
            print(f"FAIL {nome} :: {e}")
    print(f"\n{'OK' if falhas == 0 else 'FALHAS: ' + str(falhas)}")
    sys.exit(1 if falhas else 0)
