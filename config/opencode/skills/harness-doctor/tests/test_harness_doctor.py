# -*- coding: utf-8 -*-
"""harness-doctor — testes TDD (FORJA R2, ranking 2026-09-30 #2).

Teste EXATO do contrato (decisoes/2026-09-30-forja-ranking-do-dia.md L30):
  1. remover 1 .gbnf de uma skill (fixture em /tmp, NUNCA skills reais)
     => doctor flaga "quarteto incompleto" (R91) + exit!=0;
  2. ambiente fixture integro => PASS em <60s (exit 0);
  3. porta morta => alerta SEM abortar (fail-open observacao; fail-closed quarteto).

Regra de ouro: NENHUM teste muta o dir de skills real — fixtures vivem em /tmp.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REAL_SKILLS_DIR = SKILL_DIR.parent                       # .../opencode/skills (o dir de verdade)
BASE_CANONICA = Path("{{WORKSPACE}}")   # R102
sys.path.insert(0, str(SKILL_DIR))

import mecanica  # noqa: E402  (o modulo sob teste)

_TMP_RAIZ = Path("/tmp/opencode")
_TMP_RAIZ.mkdir(parents=True, exist_ok=True)


def _tmpdir(prefix="hd-fx-"):
    return Path(tempfile.mkdtemp(prefix=prefix, dir=str(_TMP_RAIZ)))


def _skill_sintetica(raiz: Path, nome: str, *, com_gbnf=True, com_frontmatter=True,
                     gabarito="[OK]", gbnf='root ::= "ok"'):
    """Skill sintetica minima p/ fixture: quarteto R85 completo por default."""
    d = raiz / nome
    d.mkdir(parents=True, exist_ok=True)
    if com_frontmatter:
        (d / "SKILL.md").write_text(
            "---\nname: %s\ndescription: skill sintetica de fixture do doctor\nversion: 1.0.0\n---\n corpo\n" % nome,
            encoding="utf-8")
    else:
        (d / "SKILL.md").write_text("# sem frontmatter\n", encoding="utf-8")
    if gabarito == "[OK]":
        (d / "gabarito.json").write_text(
            json.dumps({"feature": nome, "version": "1.0.0", "descricao": "fixture",
                        "allow": {"tools": [], "paths": []}, "deny": {"paths": ["**/.env"]}}),
            encoding="utf-8")
    else:
        (d / "gabarito.json").write_text(gabarito, encoding="utf-8")
    (d / "mecanica.py").write_text("print('ok')\n", encoding="utf-8")
    if com_gbnf:
        (d / "schema.gbnf").write_text(gbnf, encoding="utf-8")
    return d


def _copiar_skill_real(destino: Path, nome: str) -> Path:
    """Copia UMA skill real p/ o fixture (read-only na fonte, mutacao so no /tmp)."""
    origem = REAL_SKILLS_DIR / nome
    d = destino / nome
    shutil.copytree(origem, d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return d


def _porta_morta_garantida() -> int:
    """Porta garantidamente MORTA: binda, le o numero, fecha — ninguem ouve nela."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    porta = s.getsockname()[1]
    s.close()
    return porta


def _porta_viva_garantida() -> int:
    """Porta garantidamente VIVA: listener real durante o teste."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    return srv, srv.getsockname()[1]


class TesteFixtureIntegroPassa(unittest.TestCase):
    """CASO EXATO 2 do contrato: ambiente fixture integro => PASS <60s, exit 0."""

    def setUp(self):
        self.fx = _tmpdir()
        _skill_sintetica(self.fx, "skill-a")
        _skill_sintetica(self.fx, "skill-b")
        _copiar_skill_real(self.fx, "h3-cost-gate")   # skill REAL copiada, intacts

    def tearDown(self):
        shutil.rmtree(self.fx, ignore_errors=True)

    def test_pass_em_menos_de_60s_exit_0(self):
        t0 = time.monotonic()
        env = mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)
        dt = time.monotonic() - t0
        self.assertEqual(env["veredito"], "PASS", env["motivo"])
        self.assertEqual(env["por_skill"], [])
        self.assertEqual(env["skills_total"], 3)
        self.assertEqual(env["skills_ignitas"], 3)
        self.assertLess(dt, 60.0, "preflight tem teto de 60s (contrato)")
        saida = json.dumps(env, ensure_ascii=True)
        self.assertEqual(mecanica.main(["--skills-dir", str(self.fx), "--sem-portas",
                                         "--sem-comfyui"]), 0)
        self.assertTrue(mecanica._compilar_schema_proprio().match(saida),
                        "envelope fora do schema.gbnf")


class TesteQuartetoIncompletoFalha(unittest.TestCase):
    """CASO EXATO 1 do contrato: remover 1 .gbnf => FAIL 'quarteto incompleto (R91)' + exit!=0."""

    def setUp(self):
        self.fx = _tmpdir()
        _skill_sintetica(self.fx, "skill-a")
        _copiar_skill_real(self.fx, "h3-cost-gate")
        (self.fx / "h3-cost-gate" / "schema.gbnf").unlink()   # remocao NO FIXTURE

    def tearDown(self):
        shutil.rmtree(self.fx, ignore_errors=True)

    def test_flaga_quarteto_incompleto_e_exit_diferente_de_zero(self):
        env = mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)
        self.assertEqual(env["veredito"], "FAIL")
        por = {p["skill"]: p for p in env["por_skill"]}
        self.assertIn("h3-cost-gate", por)
        self.assertEqual(por["h3-cost-gate"]["falta"], ["schema.gbnf"])
        self.assertIn("R91", env["motivo"])
        self.assertIn("quarteto", env["motivo"].lower())
        rc = mecanica.main(["--skills-dir", str(self.fx), "--sem-portas", "--sem-comfyui"])
        self.assertNotEqual(rc, 0, "quarteto incompleto DEVE abortar (exit!=0)")

    def test_skill_saudavel_nao_aparece_na_lista(self):
        env = mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)
        por = {p["skill"]: p for p in env["por_skill"]}
        self.assertNotIn("skill-a", por, "skill integra nao pode ser flagada")


class TestePecasIndividuaisDoQuarteto(unittest.TestCase):
    """Cada peca faltando => falta[] nomeia a peca exata (mutacao unica => falha unica)."""

    def setUp(self):
        self.fx = _tmpdir()

    def tearDown(self):
        shutil.rmtree(self.fx, ignore_errors=True)

    def test_falta_mecanica(self):
        d = _skill_sintetica(self.fx, "s-mec")
        (d / "mecanica.py").unlink()
        env = mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)
        self.assertEqual(env["por_skill"][0]["falta"], ["mecanica.py"])

    def test_falta_gabarito(self):
        d = _skill_sintetica(self.fx, "s-gab")
        (d / "gabarito.json").unlink()
        env = mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)
        self.assertEqual(env["por_skill"][0]["falta"], ["gabarito.json"])

    def test_falta_skill_md(self):
        d = _skill_sintetica(self.fx, "s-md")
        (d / "SKILL.md").unlink()
        env = mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)
        self.assertEqual(env["por_skill"][0]["falta"], ["SKILL.md"])


class TesteFrontmatterGabaritoGbnf(unittest.TestCase):
    """Ignicao R91 exige frontmatter minimo; gabarito parseavel; gbnf compilavel (R28)."""

    def setUp(self):
        self.fx = _tmpdir()

    def tearDown(self):
        shutil.rmtree(self.fx, ignore_errors=True)

    def test_sem_name_no_frontmatter_fail(self):
        _skill_sintetica(self.fx, "s-front", com_frontmatter=False)
        env = mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)
        self.assertEqual(env["veredito"], "FAIL")
        probs = env["por_skill"][0]["problemas"]
        self.assertTrue(any("frontmatter" in p for p in probs), probs)

    def test_gabarito_quebrado_fail(self):
        _skill_sintetica(self.fx, "s-gabq", gabarito='{"feature": broken json,,,')
        env = mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)
        probs = env["por_skill"][0]["problemas"]
        self.assertTrue(any("gabarito" in p for p in probs), probs)
        self.assertEqual(env["veredito"], "FAIL")

    def test_gbnf_que_nao_compila_fail(self):
        _skill_sintetica(self.fx, "s-gbnfq", gbnf='root ::= "a')   # literal aberto
        env = mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)
        probs = env["por_skill"][0]["problemas"]
        self.assertTrue(any("gbnf" in p for p in probs), probs)
        self.assertEqual(env["veredito"], "FAIL")

    def test_gbnf_sem_root_fail(self):
        _skill_sintetica(self.fx, "s-noroot", gbnf='outra ::= "x"')
        env = mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)
        self.assertEqual(env["veredito"], "FAIL")


class TestePortasFailOpen(unittest.TestCase):
    """CASO EXATO 3: porta morta => alerta, NUNCA FAIL (fail-open observacao)."""

    def setUp(self):
        self.fx = _tmpdir()
        _skill_sintetica(self.fx, "skill-a")

    def tearDown(self):
        shutil.rmtree(self.fx, ignore_errors=True)

    def test_porta_morta_vira_pass_com_alertas_exit_0(self):
        """ATUALIZADO 17/10 pelo decreto do dono.

        O fail-open das portas continua valendo — mas SO para porta on_demand.
        Este teste usava uma porta morta SEM declarar modo; com o decreto, porta
        nao classificada herda `sempre_on` e passa a REPROVAR. O teste foi
        tornado explicito (on_demand) em vez de afrouxado, porque afrouxar seria
        devolver ao doctor a ambiguidade que o dono acabou de remover."""
        morta = _porta_morta_garantida()
        # declara o modo: SO porta on_demand morta e alerta (decreto do dono 17/10)
        antigo = dict(mecanica.MODO_PORTA)
        mecanica.MODO_PORTA[morta] = "on_demand"
        try:
            env = mecanica.run(skills_dir=self.fx, portas=[(morta, "servico-teste")],
                               sem_comfyui=True)
            porta = next(p for p in env["portas"] if p["porta"] == morta)
            rc = mecanica.main(["--skills-dir", str(self.fx),
                               "--portas", str(morta) + ":servico-teste",
                               "--sem-comfyui"])
        finally:
            mecanica.MODO_PORTA.clear()
            mecanica.MODO_PORTA.update(antigo)
        self.assertEqual(porta["modo"], "on_demand")
        self.assertEqual(env["veredito"], "PASS_COM_ALERTAS", env["motivo"])
        self.assertFalse(porta["viva"])
        self.assertTrue(any(str(morta) in a for a in env["alertas"]), env["alertas"])
        self.assertEqual(rc, 0, "porta on_demand morta NAO pode abortar (exit 0)")

    def test_porta_viva_reportada(self):
        srv, viva = _porta_viva_garantida()
        try:
            env = mecanica.run(skills_dir=self.fx, portas=[(viva, "listener-teste")],
                               sem_comfyui=True)
        finally:
            srv.close()
        porta = next(p for p in env["portas"] if p["porta"] == viva)
        self.assertTrue(porta["viva"])
        self.assertEqual(env["veredito"], "PASS")   # sem alertas: tudo verde


class TesteComfyui(unittest.TestCase):
    """Versao do ComfyUI via comfy-truth (IMPORT): unreachable = alerta; piso 0.30.0 documentado."""

    def setUp(self):
        self.fx = _tmpdir()
        _skill_sintetica(self.fx, "skill-a")

    def tearDown(self):
        shutil.rmtree(self.fx, ignore_errors=True)

    def test_unreachable_e_alerta_nao_fail(self):
        morta = _porta_morta_garantida()
        env = mecanica.run(skills_dir=self.fx, portas=[],
                           comfyui_url="http://127.0.0.1:%d" % morta)
        self.assertEqual(env["veredito"], "PASS_COM_ALERTAS")
        self.assertEqual(env["comfyui"]["estado"], "UNREACHABLE")
        self.assertIsNone(env["comfyui"]["versao_ok"])
        self.assertTrue(any("comfyui" in a.lower() for a in env["alertas"]))

    def test_piso_h3_registrado_no_envelope(self):
        env = mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)
        self.assertEqual(env["comfyui"]["piso_h3"], "0.30.0")   # doc-minimax-h3 D2

    def test_semver_compara_com_piso(self):
        self.assertTrue(mecanica._semver_ok("0.37.0"))     # acima do piso 0.30.0
        self.assertFalse(mecanica._semver_ok("0.29.1"))    # abaixo do piso
        self.assertTrue(mecanica._semver_ok("0.30.0"))     # exatamente o piso
        self.assertIsNone(mecanica._semver_ok("b5cc883"))  # hash: sem semantica (honesto)
        self.assertIsNone(mecanica._semver_ok(None))


class TestePathsR102(unittest.TestCase):
    """Paths canonicos (R102/R101) sao pre-requisito duro: ausencia = FAIL (LbP1 D5)."""

    def setUp(self):
        self.fx = _tmpdir()
        _skill_sintetica(self.fx, "skill-a")

    def tearDown(self):
        shutil.rmtree(self.fx, ignore_errors=True)

    def test_base_sem_paths_canonicos_fail(self):
        base_vazio = _tmpdir("hd-base-")     # sem 'programas de apoio', sem 'cerebro com IA/regras'
        env = mecanica.run(skills_dir=self.fx, base=base_vazio, portas=[], sem_comfyui=True)
        faltosos = [p["path"] for p in env["paths"] if not p["existe"]]
        self.assertTrue(faltosos)
        self.assertEqual(env["veredito"], "FAIL")
        self.assertIn("path", env["motivo"].lower())

    def test_base_canonica_todos_paths_verdes(self):
        env = mecanica.run(skills_dir=self.fx, base=BASE_CANONICA, portas=[], sem_comfyui=True)
        self.assertTrue(all(p["existe"] for p in env["paths"]), env["paths"])


class TesteSchemaSelfCheck(unittest.TestCase):
    """A saida do doctor tambem e gateada: PASS/FAIL/PASS_COM_ALERTAS casam com schema.gbnf
    (fail-closed no CLI => exit 3, nada de JSON solto)."""

    def setUp(self):
        self.fx = _tmpdir()
        self.grammar = mecanica._compilar_schema_proprio()

    def tearDown(self):
        shutil.rmtree(self.fx, ignore_errors=True)

    def _casa(self, env):
        return self.grammar.match(json.dumps(env, ensure_ascii=True))

    def test_envelope_pass_casa(self):
        _skill_sintetica(self.fx, "a")
        self.assertTrue(self._casa(mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)))

    def test_envelope_fail_casa(self):
        _skill_sintetica(self.fx, "a", com_gbnf=False)
        self.assertTrue(self._casa(mecanica.run(skills_dir=self.fx, portas=[], sem_comfyui=True)))

    def test_envelope_alertas_casa(self):
        _skill_sintetica(self.fx, "a")
        morta = _porta_morta_garantida()
        self.assertTrue(self._casa(mecanica.run(skills_dir=self.fx,
                                                portas=[(morta, "x")], sem_comfyui=True)))

    def test_json_malformado_e_rejeitado(self):
        self.assertFalse(self.grammar.match('{"veredito": "PASS"'))        # truncado
        self.assertFalse(self.grammar.match('{"veredito": "MAYBE"}'))      # fora do enum
        self.assertFalse(self.grammar.match('{"veredito": "PASS", "x": 1}'))  # campo a mais


class TesteCLI(unittest.TestCase):
    """O binario real: stdout = 1 JSON valido conforme schema.gbnf; exit codes 0/1."""

    def setUp(self):
        self.fx = _tmpdir()
        _skill_sintetica(self.fx, "skill-a")

    def tearDown(self):
        shutil.rmtree(self.fx, ignore_errors=True)

    def _cli(self, *args):
        r = subprocess.run([sys.executable, str(SKILL_DIR / "mecanica.py"), *args],
                           capture_output=True, text=True, timeout=90)
        return r.returncode, r.stdout, r.stderr

    def test_cli_pass_stdout_valido(self):
        rc, out, err = self._cli("--skills-dir", str(self.fx), "--sem-portas", "--sem-comfyui")
        self.assertEqual(rc, 0, err)
        env = json.loads(out)
        self.assertEqual(env["veredito"], "PASS")
        self.assertTrue(mecanica._compilar_schema_proprio().match(out))

    def test_cli_fail_exit_1(self):
        _skill_sintetica(self.fx, "skill-b", com_gbnf=False)
        rc, out, err = self._cli("--skills-dir", str(self.fx), "--sem-portas", "--sem-comfyui")
        self.assertEqual(rc, 1)
        env = json.loads(out)
        self.assertEqual(env["veredito"], "FAIL")

    def test_cli_skills_dir_ausente_exit_2(self):
        rc, out, _ = self._cli("--skills-dir", "/tmp/opencode/nao-existe-hd", "--sem-portas")
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")


class TesteScanReal(unittest.TestCase):
    """Integracao honesta: scan read-only no dir de skills DE VERDADE, teto 60s.
    Nao assume estado do mundo (skills sao corrigidas com o tempo): valida
    completude <60s, envelope no schema e coerencia veredito<->exit."""

    def test_scan_real_completo_em_60s(self):
        t0 = time.monotonic()
        env = mecanica.run(skills_dir=REAL_SKILLS_DIR, portas=[], sem_comfyui=True)
        dt = time.monotonic() - t0
        self.assertLess(dt, 60.0, "scan real estourou o teto de 60s")
        self.assertGreaterEqual(env["skills_total"], 150)   # ~160 dirs reais
        # contabilidade: ignitas + flagadas = total
        self.assertEqual(env["skills_total"],
                         env["skills_ignitas"] + len(env["por_skill"]))
        # self-inclusao honesta: o proprio doctor passa no proprio scan
        self.assertFalse(any(p["skill"] == "harness-doctor" for p in env["por_skill"]),
                         env.get("por_skill"))
        # gate == saida: o gate valida EXATAMENTE a string impressa. Se divergirem,
        # o gate valida outra coisa (bug de 17/10, ensure_ascii True vs False).
        self.assertTrue(mecanica._compilar_schema_proprio().match(
            json.dumps(env, ensure_ascii=False)))
        # e o inverso: uma saida NAO-ascii tem que ser aceita, senão o gate rejeita
        # saida legitima por acento (a classe chars do gbnf aceita nao-ASCII).
        _probe = dict(env)
        _probe["motivo"] = "acentuação — não-ASCII deve casar"
        self.assertTrue(mecanica._compilar_schema_proprio().match(
            json.dumps(_probe, ensure_ascii=False)))


class TesteGabaritoCasosCanonicos(unittest.TestCase):
    """Drift-gate: os casos canonicos do gabarito.json sao RE-EXECUTADOS (padrao h3-cost-gate)."""

    def setUp(self):
        self.gabarito = json.loads((SKILL_DIR / "gabarito.json").read_text(encoding="utf-8"))

    def test_casos_do_gabarito_batem(self):
        for caso in self.gabarito["casos"]:
            with self.subTest(caso=caso["id"]):
                fx = _tmpdir()
                try:
                    _skill_sintetica(fx, "skill-a")
                    if caso["id"] == "quarteto-incompleto-fail":
                        _skill_sintetica(fx, "skill-b", com_gbnf=False)
                        env = mecanica.run(skills_dir=fx, portas=[], sem_comfyui=True)
                        esperado = caso["esperado"]
                        self.assertEqual(env["veredito"], esperado["veredito"])
                        rc = mecanica.main(["--skills-dir", str(fx), "--sem-portas",
                                            "--sem-comfyui"])
                        self.assertEqual(rc, esperado["exit_code"])
                    elif caso["id"] == "fixture-integro-pass":
                        env = mecanica.run(skills_dir=fx, portas=[], sem_comfyui=True)
                        self.assertEqual(env["veredito"], caso["esperado"]["veredito"])
                        self.assertEqual(env["skills_ignitas"], 1)
                    elif caso["id"] == "porta-morta-alerta":
                        morta = _porta_morta_garantida()
                        env = mecanica.run(skills_dir=fx, portas=[(morta, "srv")],
                                           sem_comfyui=True)
                        self.assertEqual(env["veredito"], caso["esperado"]["veredito"])
                finally:
                    shutil.rmtree(fx, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TesteDecretoPortas(unittest.TestCase):
    """DECRETO DO DONO (17/10): ":8189 ComfyUI, :9188 VLM == sob demanda, invocado
    conforme regra; :9099 Needle, :9187 JEV-HA = devem sempre estar on".

    Antes, TODAS as portas mortas viravam o mesmo alerta e o veredito nao mudava.
    Isso nao distinguia "quebrou" de "nunca deveria estar ligada" — e por isso a
    casa vinha declarando 5 portas mortas sem saber quais eram problema.
    """

    def test_decreto_do_dono_esta_mapeado(self):
        m = mecanica.MODO_PORTA
        self.assertEqual(m[8189], "on_demand", "ComfyUI foi decretado sob demanda")
        self.assertEqual(m[9188], "on_demand", "VLM foi decretado sob demanda")
        self.assertEqual(m[9099], "sempre_on", "Needle foi decretado sempre on")
        self.assertEqual(m[9187], "sempre_on", "JEV-HA foi decretado sempre on")

    def test_default_e_o_unico_seguro(self):
        """Porta nao classificada tem de herdar 'sempre_on'. Assumir 'on_demand'
        para algo nao classificado e deixar FALHA passar em silencio."""
        self.assertEqual(mecanica.MODO_DEFAULT, "sempre_on")
        self.assertEqual(mecanica.MODO_PORTA.get(9999, mecanica.MODO_DEFAULT),
                         "sempre_on", "porta desconhecida herdou o default perigoso")

    def test_probe_carrega_o_modo(self):
        r = mecanica.probar_portas([(8189, "x")], timeout_s=0.3)
        self.assertIn("modo", r[0], "o probe nao devolve o modo da porta")
        self.assertEqual(r[0]["modo"], "on_demand")

    def test_sempre_on_morta_vira_problema_e_on_demand_vira_alerta(self):
        """Este e o CORPO do decreto: os dois caminhos tem de ser diferentes.

        O modo vem do MAPA (MODO_PORTA), nao da porta escolhida — porta nao
        mapeada herda sempre_on. Entao o teste mapeia explicitamente as duas.
        """
        import io, contextlib, sys
        antigo = dict(mecanica.MODO_PORTA)
        mecanica.MODO_PORTA.update({9991: "sempre_on", 9992: "on_demand"})
        argv = sys.argv
        sys.argv = ["mecanica.py", "--sem-comfyui"]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                env = mecanica.run(portas=[(9991, "sempre_on_morta"), (9992, "on_demand_morta")],
                                   sem_comfyui=True, timeout_porta_s=0.3)
        finally:
            sys.argv = argv
            mecanica.MODO_PORTA.clear()
            mecanica.MODO_PORTA.update(antigo)
        probs = " ".join(env["problemas_globais"])
        alerts = " ".join(env["alertas"])
        self.assertIn("9991", probs, "sempre_on morta tem de ser FALHA")
        self.assertIn("9992", alerts, "on_demand morta tem de ser alerta")
        self.assertNotIn("9992", probs, "on_demand morta nao pode virar falha")
        self.assertEqual(env["veredito"], "FAIL", "sempre_on morta tem de reprovar")

    def test_schema_do_doctor_aceita_o_campo_modo(self):
        """O CONTRATO tem que acompanhar o envelope, senao exit 3 e saida nenhuma.

        Testa o ENVELOPE INTEIRO (o schema do doctor so casa `root`), com uma
        porta on_demand morta e uma sempre_on morta.
        """
        env = {"veredito": "FAIL", "duracao_ms": 1,
               "skills_dir": "/x", "skills_total": 1, "skills_ignitas": 1,
               "por_skill": [],
               "portas": [{"porta": 8189, "servico": "ComfyUI", "viva": False,
                           "modo": "on_demand", "ms": 1.0},
                          {"porta": 9099, "servico": "Needle", "viva": False,
                           "modo": "sempre_on", "ms": 1.0}],
               "paths": [{"path": "x", "existe": True}],
               "comfyui": {"estado": "SKIP", "versao": None,
                            "piso_h3": "0.30.0", "versao_ok": None},
               "alertas": [], "problemas_globais": ["x"], "motivo": "y"}
        self.assertTrue(mecanica._compilar_schema_proprio().match(json.dumps(env)),
                        "o schema.gbnf nao aceita o envelope com o campo 'modo'")
