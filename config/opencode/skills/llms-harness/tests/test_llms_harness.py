# -*- coding: utf-8 -*-
"""llms-harness — suite TDD (FORJA R7, ranking 2026-09-30 #7).

CASO EXATO do contrato (decisoes/2026-09-30-forja-ranking-do-dia.md L35):
  rebuild deterministico sem mudancas => sha identico; bundle cobre as ~160
  skills (1 linha cada) + regras; grep de 5 skills conhecidas presente.
Self-check FACTUAL (nao simulado): N skills (n = ls real de SKILL.md) +
TODAS as skills do opencode.jsonc skills-block + 0 duplicadas.

Fixtures em /tmp/opencode/llms-* — skills REAIS nunca sao tocadas (o build
real do teste de integracao e READ-ONLY nas fontes; saida vai para /tmp).
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ_SKILL = AQUI.parent
MECANICA = RAIZ_SKILL / "mecanica.py"
TMP = Path("/tmp/opencode/llms-harness")

SKILLS = {
    "alpha": ("""---
name: alpha
description: Skill alpha de fixture com category top-level.
category: guardrail
---
# alpha
""",),
    "beta": ("""---
name: beta
description: >-
  Skill beta de fixture com block scalar dobrado
  e category dentro de metadata.
metadata:
  category: benchmark
---
# beta
""",),
    "gamma": ("""---
name: "gamma"
description: "Skill gamma com description quotada e acentos: crivo, régua."
---
# gamma
""",),
    "delta": ("""{
    "name": "delta",
    "description": "Skill delta com SKILL.md em JSON (padrao R84 antigo)."
}""",),
    "epsilon": ("# Skill epsilon sem frontmatter\n\nCorpo da skill epsilon.\n",),
    # zeta DECLARA name=gamma => duplicada proposital com gamma
    "zeta": ("""---
name: gamma
description: Skill zeta que finge ser gamma (duplicada de proposito).
---
# zeta
""",),
}


def _carregar_mecanica():
    spec = importlib.util.spec_from_file_location("llms_harness_mod", MECANICA)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fixture(nome: str, com_zeta: bool = True,
             jsonc_skills: tuple = ("alpha", "beta", "omega")) -> tuple[Path, Path, Path]:
    """(skills_dir, regras_dir, jsonc) — fixture deterministica em /tmp.

    jsonc_skills: chaves do skills-block do opencode.jsonc de fixture —
    'omega' propositalmente ausente do disco para o caso jsonc_faltante.
    """
    base = TMP / nome
    if base.exists():
        shutil.rmtree(base)
    skills = base / "skills"
    regras = base / "regras"
    saida = base / "saida"
    for nome_skill, (corpo,) in SKILLS.items():
        if nome_skill == "zeta" and not com_zeta:
            continue
        d = skills / nome_skill
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(corpo, encoding="utf-8")
    regras.mkdir(parents=True)
    (regras / "r1-foo.md").write_text("# Regra R1 Foo\n\nCorpo da regra foo.\n")
    (regras / "r2-bar.md").write_text("# Regra R2 Bar\n\nCorpo da regra bar.\n")
    (regras / "index.md").write_text("# Indice das regras\n\nIndice.\n")
    jsonc = base / "opencode.jsonc"
    jsonc.write_text(json.dumps({"skills": {k: {} for k in jsonc_skills}}),
                     encoding="utf-8")
    return skills, regras, jsonc


def _cli(args: list[str]) -> tuple[int, str, str]:
    p = subprocess.run([sys.executable, str(MECANICA)] + args,
                       capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout, p.stderr


def _envelope(stdout: str) -> dict:
    return json.loads(stdout)


class TestParserFrontmatter(unittest.TestCase):
    """Parser cobre TODAS as formas reais medidas nos 160 SKILL.md."""

    def setUp(self):
        self.m = _carregar_mecanica()

    def test_plain_quoted_bloco(self):
        fm = self.m.parse_frontmatter(SKILLS["alpha"][0])
        self.assertEqual(fm.get("name"), "alpha")
        self.assertIn("category", fm)
        fm2 = self.m.parse_frontmatter(SKILLS["beta"][0])
        self.assertEqual(fm2.get("name"), "beta")
        self.assertEqual(fm2.get("metadata.category"), "benchmark")
        self.assertIn("block scalar dobrado", fm2.get("description", ""))
        fm3 = self.m.parse_frontmatter(SKILLS["gamma"][0])
        self.assertEqual(fm3.get("name"), "gamma")

    def test_json_e_sem_frontmatter(self):
        fm = self.m.parse_frontmatter(SKILLS["delta"][0])
        self.assertEqual(fm.get("name"), "delta")
        self.assertEqual(self.m.parse_frontmatter(SKILLS["epsilon"][0]), {})


class TestBuildCobertura(unittest.TestCase):
    """CASO EXATO: bundle cobre N skills (n = ls real), 1 linha cada."""

    def setUp(self):
        self.skills, self.regras, self.jsonc = _fixture("cobertura")
        self.saida = self.skills.parent / "saida"

    def test_build_ok_sem_zeta(self):
        _fixture("cobertura", com_zeta=False,
                 jsonc_skills=("alpha", "beta", "gamma", "delta", "epsilon"))
        args = ["--skills-dir", str(self.skills), "--regras-dir", str(self.regras),
                "--jsonc", str(self.jsonc), "--saida-dir", str(self.saida),
                "--conhecidas", "alpha,beta,gamma",
                "build", "--regras"]
        rc, out, err = _cli(args)
        self.assertEqual(rc, 0, err or out)
        env = _envelope(out)
        # epsilon (sem frontmatter) vive no fixture DE PROPOSITO: fallback honesto
        # => alerta fail-open, cobertura 100% — nunca vira FAIL (R28)
        self.assertEqual(env["veredito"], "OK_COM_ALERTAS")
        self.assertEqual(env["skills_total"], 5)       # ls real: 5 dirs c/ SKILL.md
        self.assertEqual(env["skills_bundle"], 5)      # bundle cobre 100%
        self.assertEqual(env["regras_bundle"], 3)
        self.assertEqual(env["duplicadas"], [])
        self.assertEqual(env["jsonc_faltantes"], [])
        curto = Path(env["bundles"]["curto"]["path"]).read_text(encoding="utf-8")
        self.assertIn("## Skills (5)", curto)
        self.assertIn("## Regras (3)", curto)
        # 1 linha por skill: nenhuma linha de skill quebrada
        for nome in ("alpha", "beta", "gamma", "delta", "epsilon"):
            self.assertRegex(curto, r"(?m)^- \[[^\]]+\] %s: .+$" % re.escape(nome))

    def test_full_contem_corpos(self):
        _fixture("cobertura", com_zeta=False,
                 jsonc_skills=("alpha", "beta", "gamma", "delta", "epsilon"))
        args = ["--skills-dir", str(self.skills), "--regras-dir", str(self.regras),
                "--jsonc", str(self.jsonc), "--saida-dir", str(self.saida),
                "--conhecidas", "alpha", "build", "--regras"]
        rc, out, err = _cli(args)
        self.assertEqual(rc, 0, err or out)
        env = _envelope(out)
        full_p = Path(env["bundles"]["full"]["path"])
        full = full_p.read_text(encoding="utf-8")
        self.assertEqual(env["bundles"]["full"]["skills"], 5)
        for marcador in ("Corpo da skill epsilon", "Skill alpha de fixture",
                         "Skill delta com SKILL.md em JSON"):
            self.assertIn(marcador, full)          # corpos concatenados
        self.assertIn("Corpo da regra foo.", full)  # regras com corpo no full


class TestDeterminismo(unittest.TestCase):
    """CASO EXATO: rebuild deterministico sem mudancas => sha identico."""

    def setUp(self):
        _fixture("determinismo", com_zeta=False, jsonc_skills=("alpha", "beta"))
        b = TMP / "determinismo"
        self.common = ["--skills-dir", str(b / "skills"), "--regras-dir", str(b / "regras"),
                       "--jsonc", str(b / "opencode.jsonc"), "--saida-dir", str(b / "saida"),
                       "--conhecidas", "alpha"]

    def test_sha_estavel_2x(self):
        rc1, out1, err1 = _cli(self.common + ["build", "--regras"])
        self.assertEqual(rc1, 0, err1 or out1)
        env1 = _envelope(out1)
        self.assertTrue(env1["rebuild"])            # 1o: render fresco
        rc2, out2, err2 = _cli(self.common + ["build", "--regras", "--forcar"])
        self.assertEqual(rc2, 0, err2 or out2)
        env2 = _envelope(out2)
        self.assertTrue(env2["rebuild"])           # forcar = render de novo
        self.assertEqual(env1["bundles"]["curto"]["sha256"],
                         env2["bundles"]["curto"]["sha256"])
        self.assertEqual(env1["bundles"]["full"]["sha256"],
                         env2["bundles"]["full"]["sha256"])
        # 3a via: cache (sem --forcar) => cache_hit e MESMO sha
        rc3, out3, _ = _cli(self.common + ["build", "--regras"])
        env3 = _envelope(out3)
        self.assertFalse(env3["rebuild"])
        self.assertTrue(env3["cache_hit"])
        self.assertEqual(env1["bundles"]["curto"]["sha256"],
                         env3["bundles"]["curto"]["sha256"])

    def test_mudanca_de_fonte_invalida_cache(self):
        _ = _cli(self.common + ["build", "--regras"])
        alvo = TMP / "determinismo" / "skills" / "alpha" / "SKILL.md"
        alvo.write_text("---\nname: alpha\ndescription: Skill alpha MUTADA.\ncategory: x\n---\n# a\n")
        rc, out, _ = _cli(self.common + ["build", "--regras"])
        env = _envelope(out)
        self.assertTrue(env["rebuild"])             # fonte mudou => render
        self.assertIn("Skill alpha MUTADA",
                      Path(env["bundles"]["curto"]["path"]).read_text(encoding="utf-8"))


class TestSelfcheckFactual(unittest.TestCase):
    """Self-check FACTUAL (sem subagente simulado): n=ls real + jsonc + 0 dup."""

    def setUp(self):
        _fixture("selfcheck")
        self.b = TMP / "selfcheck"
        self.common = ["--skills-dir", str(self.b / "skills"),
                       "--regras-dir", str(self.b / "regras"),
                       "--jsonc", str(self.b / "opencode.jsonc"),
                       "--saida-dir", str(self.b / "saida"),
                       "--conhecidas", "alpha"]

    def test_duplicada_fail(self):
        rc, out, err = _cli(self.common + ["build"])
        self.assertEqual(rc, 1, out)                 # zeta declara name=gamma
        env = _envelope(out)
        self.assertEqual(env["veredito"], "FAIL")
        self.assertIn("gamma", env["duplicadas"])

    def test_jsonc_faltante_fail(self):
        _fixture("selfcheck", com_zeta=False)
        rc, out, _ = _cli(self.common + ["build"])
        self.assertEqual(rc, 1)
        env = _envelope(out)
        self.assertEqual(env["jsonc_faltantes"], ["omega"])

    def test_conhecida_faltante_fail(self):
        _fixture("selfcheck", com_zeta=False,
                 jsonc_skills=("alpha", "beta", "gamma", "delta", "epsilon"))
        rc, out, _ = _cli(self.common[:8] + ["--conhecidas", "alpha,nao-existe",
                                              "build"])
        self.assertEqual(rc, 1)
        env = _envelope(out)
        self.assertEqual(env["conhecidas_faltantes"], ["nao-existe"])

    def test_selfcheck_standalone_ok(self):
        _fixture("selfcheck", com_zeta=False,
                 jsonc_skills=("alpha", "beta", "gamma", "delta", "epsilon"))
        rc, out, err = _cli(self.common + ["build"])
        self.assertEqual(rc, 0, err or out)
        rc2, out2, err2 = _cli(self.common + ["selfcheck"])
        self.assertEqual(rc2, 0, err2 or out2)
        env = _envelope(out2)
        self.assertEqual(env["comando"], "selfcheck")
        self.assertFalse(env["rebuild"])
        self.assertEqual(env["skills_bundle"], 5)

    def test_selfcheck_sem_bundle_fail(self):
        rc, out, _ = _cli(self.common + ["selfcheck"])
        self.assertEqual(rc, 1)
        self.assertEqual(_envelope(out)["veredito"], "FAIL")

    def test_limite_excedido_e_alerta_nao_fail(self):
        _fixture("selfcheck", com_zeta=False,
                 jsonc_skills=("alpha", "beta", "gamma", "delta", "epsilon"))
        rc, out, _ = _cli(self.common + ["build", "--limite-curto", "50"])
        env = _envelope(out)
        self.assertIn(rc, (0, 1))
        self.assertFalse(env["dentro_limite"]["curto"])
        self.assertTrue(any("limite" in a for a in env["alertas"]))
        self.assertNotEqual(env["veredito"], "OK")   # nunca silencioso


class TestEnvelopeGBNF(unittest.TestCase):
    """A saida do CLI casa 100% com schema.gbnf (compilador R2 importado)."""

    def test_envelope_valido(self):
        _fixture("gbnf", com_zeta=False, jsonc_skills=("alpha", "beta"))
        b = TMP / "gbnf"
        rc, out, err = _cli(["--skills-dir", str(b / "skills"),
                             "--regras-dir", str(b / "regras"),
                             "--jsonc", str(b / "opencode.jsonc"),
                             "--saida-dir", str(b / "saida"),
                             "--conhecidas", "alpha", "build", "--regras"])
        self.assertEqual(rc, 0, err or out)
        mod = _carregar_mecanica()
        # compila o schema da PROPRIA skill com o compilador da casa (R2)
        spec = importlib.util.spec_from_file_location(
            "dep_h3", RAIZ_SKILL.parent / "h3-cost-gate" / "mecanica.py")
        dep = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dep)
        g = dep.compilar_grammar((RAIZ_SKILL / "schema.gbnf").read_text(encoding="utf-8"))
        self.assertTrue(g.match(out.strip()), "envelope fora da gramatica:\n%s" % out[:400])

    def test_saidas_ascii(self):
        _fixture("gbnf", com_zeta=False, jsonc_skills=("alpha", "beta"))
        b = TMP / "gbnf"
        rc, out, _ = _cli(["--skills-dir", str(b / "skills"),
                           "--regras-dir", str(b / "regras"),
                           "--jsonc", str(b / "opencode.jsonc"),
                           "--saida-dir", str(b / "saida"),
                           "--conhecidas", "alpha", "build"])
        self.assertEqual(rc, 0)
        out.encode("ascii")  # gbnf da casa: strings ASCII puras


class TestIntegracaoReal(unittest.TestCase):
    """TESTE EXATO do ranking R7 contra o harness REAL (read-only nas fontes).

    160 skills (ls real de SKILL.md) + 89 regras + 34 do jsonc + 5 conhecidas;
    2x build => sha identico. Saida em /tmp — skills reais intocadas.
    """

    def test_real_build_deterministico_e_completo(self):
        m = _carregar_mecanica()
        saida = TMP / "real"
        if saida.exists():
            shutil.rmtree(saida)
        # n = ls real DINAMICO (a propria llms-harness entra no bundle a partir
        # da criacao do SKILL.md — self-referencial, padrao Hermes; hardcode
        # seria drift esperando acontecer)
        n_real = len(list((RAIZ_SKILL.parent).glob("*/SKILL.md")))
        self.assertGreaterEqual(n_real, 159)          # "~160 skills" do contrato
        common = ["--saida-dir", str(saida)]
        rc1, out1, err1 = _cli(common + ["build", "--regras"])
        self.assertEqual(rc1, 0, err1 or out1)
        env1 = _envelope(out1)
        self.assertEqual(env1["skills_total"], n_real)
        self.assertEqual(env1["skills_bundle"], n_real)   # 100% de cobertura
        self.assertEqual(env1["regras_bundle"], env1["regras_disponiveis"])
        self.assertGreaterEqual(env1["regras_bundle"], 78)  # R101: 78 notas+
        self.assertEqual(env1["jsonc_faltantes"], [])       # 34/34 do block
        self.assertEqual(env1["conhecidas_faltantes"], [])   # 5 conhecidas
        self.assertEqual(env1["duplicadas"], [])
        self.assertEqual(env1["veredito"] in ("OK", "OK_COM_ALERTAS"), True)
        curto = Path(env1["bundles"]["curto"]["path"]).read_text(encoding="utf-8")
        for nome in m.CONHECIDAS_PADRAO:                    # grep das 5 conhecidas
            self.assertRegex(curto, r"(?m)^- \[[^\]]+\] %s: " % re.escape(nome))
        rc2, out2, _ = _cli(common + ["build", "--regras", "--forcar"])
        env2 = _envelope(out2)
        self.assertEqual(env1["bundles"]["curto"]["sha256"],
                         env2["bundles"]["curto"]["sha256"])   # sha identico 2x
        self.assertEqual(env1["bundles"]["full"]["sha256"],
                         env2["bundles"]["full"]["sha256"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
