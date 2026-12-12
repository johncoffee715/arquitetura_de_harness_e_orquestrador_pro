#!/usr/bin/env python3
"""
test_comfy_truth.py — comfy-truth: testes de COMPORTAMENTO (TDD write-first).

FORJA #2 (newsletter proposta 2) — o GAP MEDIDO da semana (2026-09-29):
4 fontes de verdade mentiram no mesmo dia — UI fantasma, rocm-smi 0.0GB,
nodes.py truncado com git status "limpo", object_info vs disco. Cânon da
casa: object_info + log do ComfyUI é a única verdade. Este teste assina o
contrato do tool que fecha o gap:

  1. FAIL-CLOSED: ComfyUI desligado => UNREACHABLE, ZERO invenção
     (n_nodes None, node_exato None) — e o orçamento <10s é respeitado;
  2. TESTE FALSIFICÁVEL (o da forja): nodes.py TRUNCADO plantado em
     fixtures/ + object_info fake VIVO + log de boot => o tool NOMEIA o
     node exato ausente ("GammaNode") — cruzando 3 fontes, não adivinhando;
  3. o git status "limpo" é FLAGRADO como mentira: clean compara stat vs
     index, não prova conteúdo são — o caso real medido (truncado
     commitado no index);
  4. log STALE diverge de versão: boot 0.36.0 no log vs 0.37.0 vivo
     (o caso real: ConfyUI/comfyui-server.log raiz, boot de 2026-09-18);
  5. truncamento PARCIAL parseável (dict fechado sem o nó) também nomeia;
  6. gramática: schema.gbnf linta, enums fechados e casando com o gabarito;
     validar_envelope rejeita envelope corrompido;
  7. AO VIVO: o servidor real da casa (127.0.0.1:8189, Vega Pro VII)
     deve dar verde — nodes.py do cwd do PID, íntegro vs git HEAD.

Hermetic: tudo com fixtures locais + fake object_info em http.server
ephemeral. O caso vivo (7) é skipUnless o servidor responder.

Uso: python3 tests/test_comfy_truth.py -v
"""
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(SKILL_ROOT, "tests", "fixtures")
sys.path.insert(0, SKILL_ROOT)

import mecanica  # noqa: E402  (tdd: vermelho até mecanica.py existir verde)

URL_MORTA = "http://127.0.0.1:1"  # porta 1: nada escuta, nunca
OBJECT_INFO_FIXO = {
    "AlphaNode": {"input": {"required": {}}},
    "BetaNode": {"input": {"required": {}}},
    "GammaNode": {"input": {"required": {}}},
}


# ── infra: fake ComfyUI vivo (object_info + system_stats) ────────────────────
class _FakeComfy(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/object_info":
            corpo = OBJECT_INFO_FIXO
        elif self.path == "/system_stats":
            corpo = {"system": {"comfyui_version": "0.37.0",
                                "argv": ["main.py", "--listen", "127.0.0.1",
                                         "--port", "8189"],
                                "ram_total": 31899}}
        else:
            self.send_error(404)
            return
        dado = json.dumps(corpo).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dado)))
        self.end_headers()
        self.wfile.write(dado)

    def log_message(self, *args):  # silencia o handler no stdout do teste
        pass


def _subir_fake_comfy():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeComfy)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def _repo_truncado_commitado(diretorio):
    """O caso real medido: nodes.py TRUNCADO commitado => git status 'limpo'.

    O truncado É o que está no index — git diz 'clean' porque compara stat
    vs index; o conteúdo é quebrado. A mentira do git, reproduzida.
    """
    shutil.copy(os.path.join(FIXTURES, "nodes_truncado.py"),
                os.path.join(diretorio, "nodes.py"))
    _git(diretorio, "init", "-q")
    _git(diretorio, "add", "nodes.py")
    _git(diretorio, "commit", "-q", "-m", "truncado commitado (cenario real)")


def _repo_git_honesto(diretorio):
    """Íntegro commitado, disco sobrescrito com truncado => git diz 'M'."""
    shutil.copy(os.path.join(FIXTURES, "nodes_inteiro.py"),
                os.path.join(diretorio, "nodes.py"))
    _git(diretorio, "init", "-q")
    _git(diretorio, "add", "nodes.py")
    _git(diretorio, "commit", "-q", "-m", "modulo integro")
    shutil.copy(os.path.join(FIXTURES, "nodes_truncado.py"),
                os.path.join(diretorio, "nodes.py"))
    return os.path.join(diretorio, "nodes.py")


def _git(diretorio, *args):
    subprocess.run(["git", "-C", diretorio, *args], check=True, timeout=10,
                   capture_output=True,
                   env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null",
                        "GIT_CONFIG_SYSTEM": "/dev/null",
                        "GIT_AUTHOR_NAME": "teste",
                        "GIT_AUTHOR_EMAIL": "teste@local",
                        "GIT_COMMITTER_NAME": "teste",
                        "GIT_COMMITTER_EMAIL": "teste@local"})


def _campo(env, campo):
    return [d for d in env["divergencias"] if d["campo"] == campo]


# ───────────────────────── 1. fail-closed: não inventa ───────────────────────
class TestFailClosedNaoInventa(unittest.TestCase):
    def test_unreachable_zero_invencao(self):
        """Porta morta + sem log + sem arquivo => NENHUMA fonte, nada inventado."""
        env = mecanica.verdade(url=URL_MORTA, porta=1, log=None, arquivo=None,
                               referencia=None, timeout_total_s=9.0)
        self.assertEqual(env["object_info"]["estado"], "UNREACHABLE")
        self.assertIsNone(env["object_info"]["n_nodes"])     # ZERO invenção
        self.assertIsNone(env["object_info"]["versao"])
        self.assertEqual(env["log"]["estado"], "AUSENTE")
        self.assertEqual(env["fonte"], "NENHUMA")
        self.assertFalse(env["verdade_confiavel"])
        self.assertIsNone(env["node_exato"])                 # ZERO invenção
        self.assertNotIn("GammaNode", json.dumps(env))       # nenhum fantasma
        self.assertTrue(env["divergencias"], msg="canon morto sem divergencia")

    def test_orcamento_dez_segundos(self):
        """O contrato <10s: veredito inteiro, com porta morta, em <10s."""
        t0 = time.monotonic()
        env = mecanica.verdade(url=URL_MORTA, porta=1, log=None, arquivo=None,
                               timeout_total_s=9.0)
        dt = (time.monotonic() - t0) * 1000.0
        self.assertLess(dt, 10000.0, msg=f"estourou o orçamento: {dt}ms")
        self.assertLessEqual(env["tempo_ms"], 10000.0)

    def test_log_ausente_denuncia_sem_inventar(self):
        env = mecanica.verdade(url=URL_MORTA, porta=1,
                               log="/caminho/que/nao/existe.log",
                               arquivo=None, timeout_total_s=9.0)
        self.assertEqual(env["log"]["estado"], "AUSENTE")
        self.assertFalse(env["verdade_confiavel"])
        medido = " ".join(d["medido"] for d in env["divergencias"])
        self.assertIn("UNREACHABLE", medido)


# ─────────── 2+3. O TESTE FALSIFICÁVEL DA FORJA: truncado plantado ──────────
class TestTruncadoPlantado(unittest.TestCase):
    """O nodes.py truncado é fixture plantado em tests/fixtures/ (TUA):
    o tool tem que NOMEAR o node exato ausente cruzando as fontes."""

    def setUp(self):
        self.srv, self.url = _subir_fake_comfy()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.log = os.path.join(FIXTURES, "boot_exemplo.log")
        self.inteiro = os.path.join(FIXTURES, "nodes_inteiro.py")
        self.truncado = os.path.join(FIXTURES, "nodes_truncado.py")

    def test_nomeia_o_node_exato_gamma(self):
        env = mecanica.verdade(arquivo=self.truncado, referencia=self.inteiro,
                               log=self.log, url=self.url)
        self.assertEqual(env["node_exato"], "GammaNode",
                         msg=f"nomeou errado: {env['node_exato']}")
        # a verdade VIVA continua confiável: o servidor TEM o nó (canon)
        self.assertTrue(env["verdade_confiavel"])
        self.assertEqual(env["fonte"], "object_info+log")
        # quem mente é o DISCO: AST quebrou na linha do truncamento
        self.assertFalse(env["arquivo"]["parseavel"])
        self.assertIn("SyntaxError", env["arquivo"]["erro_ast"] or "")
        self.assertEqual(env["arquivo"]["nodes_declarados"],
                         ["AlphaNode", "BetaNode"])
        # e as 3 fontes cruzadas: disco perdeu, object_info confirma vivo
        divs = _campo(env, "node GammaNode")
        self.assertEqual(len(divs), 1, msg=env["divergencias"])
        self.assertEqual(divs[0]["fonte_viva"], "object_info")
        self.assertIn("GammaNode", divs[0]["esperado"])
        self.assertIn("AUSENTE", divs[0]["medido"])
        # object_info vivo confirma que o nó EXISTE no servidor (UI certa)
        self.assertIs(env["object_info"]["node_presente"], True)

    def test_git_limpo_e_flagrado_como_mentira(self):
        """O caso real da semana: truncado COMMITADO => status 'limpo'."""
        with tempfile.TemporaryDirectory(prefix="cttruth-") as tmp:
            _repo_truncado_commitado(tmp)
            env = mecanica.verdade(arquivo=os.path.join(tmp, "nodes.py"),
                                   referencia=self.inteiro, log=self.log,
                                   url=self.url)
            self.assertEqual(env["arquivo"]["git_status"], "clean")
            self.assertFalse(env["arquivo"]["parseavel"])
            divs = _campo(env, "git_status")
            self.assertEqual(len(divs), 1, msg=env["divergencias"])
            self.assertEqual(divs[0]["fonte_viva"], "git")
            self.assertIn("clean", divs[0]["medido"])
            self.assertIn("conte", divs[0]["esperado"])  # 'conteúdo sã'
            self.assertEqual(env["node_exato"], "GammaNode")

    def test_git_honesto_nunca_e_acusado(self):
        """Íntegro no HEAD + truncado no disco => git diz 'M' (denuncia)."""
        with tempfile.TemporaryDirectory(prefix="cttruth-") as tmp:
            alvo = _repo_git_honesto(tmp)
            env = mecanica.verdade(arquivo=alvo, log=self.log, url=self.url)
            # referencia implícita = git HEAD (íntegro): nomeia sem --referencia
            self.assertEqual(env["node_exato"], "GammaNode")
            self.assertIn("M", env["arquivo"]["git_status"] or "")
            self.assertEqual(_campo(env, "git_status"), [],
                             msg="git honesto foi acusado à toa")
            self.assertTrue(_campo(env, "parse_ast"))

    def test_saudavel_da_verde(self):
        env = mecanica.verdade(arquivo=self.inteiro, referencia=self.inteiro,
                               log=self.log, url=self.url)
        self.assertTrue(env["verdade_confiavel"])
        self.assertEqual(env["divergencias"], [])
        self.assertIsNone(env["node_exato"])
        self.assertEqual(env["arquivo"]["nodes_declarados"],
                         ["AlphaNode", "BetaNode", "GammaNode"])


# ───────────────────── 4. log stale: versão diverge (caso real) ──────────────
class TestLogStale(unittest.TestCase):
    """Caso real medido 2026-09-29: ConfyUI/comfyui-server.log raiz diz
    0.36.0 (boot de 2026-09-18) enquanto o servidor vivo roda 0.37.0."""

    def setUp(self):
        self.srv, self.url = _subir_fake_comfy()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def test_versao_stale_quebra_a_confianca(self):
        env = mecanica.verdade(arquivo=os.path.join(FIXTURES, "nodes_inteiro.py"),
                               referencia=os.path.join(FIXTURES,
                                                       "nodes_inteiro.py"),
                               log=os.path.join(FIXTURES, "boot_stale.log"),
                               url=self.url)
        self.assertEqual(env["object_info"]["versao"], "0.37.0")
        self.assertEqual(env["log"]["versao_ultimo_boot"], "0.36.0")
        self.assertFalse(env["verdade_confiavel"])  # canon incoerente
        self.assertEqual(env["fonte"], "object_info")  # a viva vence como testemunha
        divs = _campo(env, "versao")
        self.assertEqual(len(divs), 1, msg=env["divergencias"])
        self.assertEqual(divs[0]["fonte_viva"], "log")

    def test_node_presente_e_ausente_consultado(self):
        env = mecanica.verdade(arquivo=os.path.join(FIXTURES, "nodes_inteiro.py"),
                               log=os.path.join(FIXTURES, "boot_exemplo.log"),
                               url=self.url, node="GammaNode")
        self.assertTrue(env["object_info"]["node_presente"])
        env2 = mecanica.verdade(arquivo=os.path.join(FIXTURES, "nodes_inteiro.py"),
                                log=os.path.join(FIXTURES, "boot_exemplo.log"),
                                url=self.url, node="ZetaNode")
        self.assertFalse(env2["object_info"]["node_presente"])


# ─────────── 5. truncamento parcial PARSEÁVEL também nomeia ─────────────────
class TestTruncamentoParseavel(unittest.TestCase):
    def setUp(self):
        self.srv, self.url = _subir_fake_comfy()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def test_dict_fechado_sem_o_no(self):
        """Corte 'limpo' no meio do arquivo: AST parseia, nó sumiu do dict."""
        with open(os.path.join(FIXTURES, "nodes_inteiro.py"),
                  encoding="utf-8") as fh:
            inteiro = fh.read()
        parcial = inteiro.replace('    "GammaNode": GammaNode,\n', "")
        with tempfile.TemporaryDirectory(prefix="cttruth-") as tmp:
            alvo = os.path.join(tmp, "nodes.py")
            with open(alvo, "w", encoding="utf-8") as fh:
                fh.write(parcial)
            env = mecanica.verdade(arquivo=alvo, referencia=os.path.join(
                FIXTURES, "nodes_inteiro.py"),
                log=os.path.join(FIXTURES, "boot_exemplo.log"),
                url=self.url)
            self.assertTrue(env["arquivo"]["parseavel"])  # AST OK — e AINDA ASSIM
            self.assertEqual(env["node_exato"], "GammaNode")
            self.assertTrue(_campo(env, "nodes_declarados"))
            self.assertFalse(_campo(env, "parse_ast"))


# ───────────────────────── 6. parser do log: ANSI + multi-boot ──────────────
class TestParserLog(unittest.TestCase):
    def test_ultimo_boot_vence_com_ansi(self):
        """Log real acumula boots e cores ANSI: vale o ÚLTIMO boot, limpo."""
        com_ansi = "\x1b[32m[INFO]\x1b[0m ComfyUI version: 0.36.0\n"
        log_fake = (
            f"** ComfyUI startup time: 2026-09-23 18:59:11.217\n{com_ansi}"
            "lixo intermediário de outra sessão\n"
            "** ComfyUI startup time: 2026-09-29 18:50:14.411\n"
            "\x1b[32m[INFO]\x1b[0m Total VRAM 16368 MB, total RAM 31899 MB\n"
            "\x1b[32m[INFO]\x1b[0m ComfyUI version: 0.37.0\n"
            "\x1b[32m[INFO]\x1b[0m ### Loading: ComfyUI-Manager (V3.42)\n"
            "\x1b[32m[INFO]\x1b[0m ### Loading: fixture-mod (v9)\n"
        )
        with tempfile.TemporaryDirectory(prefix="cttruth-") as tmp:
            alvo = os.path.join(tmp, "comfyui-toggle.log")
            with open(alvo, "w", encoding="utf-8") as fh:
                fh.write(log_fake)
            info = mecanica.ler_log(alvo)
            self.assertEqual(info["estado"], "PRESENTE")
            self.assertEqual(info["boots"], 2)
            self.assertEqual(info["versao_ultimo_boot"], "0.37.0")
            self.assertEqual(info["vram_mb_ultimo_boot"], 16368)
            self.assertEqual(info["modulos"], 2)  # só os do último boot

    def test_sem_boot_no_log(self):
        with tempfile.TemporaryDirectory(prefix="cttruth-") as tmp:
            alvo = os.path.join(tmp, "fragmento.log")
            with open(alvo, "w", encoding="utf-8") as fh:
                fh.write("resto de log sem linha de boot\n")
            info = mecanica.ler_log(alvo)
            self.assertEqual(info["estado"], "SEM_BOOT")

    def test_log_none_e_ausente(self):
        self.assertEqual(mecanica.ler_log(None)["estado"], "AUSENTE")


# ─────────────────── 7. gramática + gabarito + validação ────────────────────
def _lint_gbnf(caminho):
    with open(caminho, encoding="utf-8") as fh:
        texto = fh.read()
    linhas = [l.split("#")[0] for l in texto.splitlines()]
    defs = {}
    for l in linhas:
        mm = re.match(r"^([a-zA-Z_][a-zA-Z0-9_-]*)\s*::=", l)
        if mm:
            defs[mm.group(1)] = l
    assert "root" in defs, "gramática sem regra root"
    corpo = "\n".join(l for l in linhas if "::=" in l)
    sem_classes = re.sub(r"\[[^\]]*\]", "", corpo)
    sem_strings = re.sub(r'"(?:[^"\\]|\\.)*"', "", sem_classes)
    usados = set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_-]*", sem_strings))
    indefinidos = usados - set(defs)
    assert not indefinidos, f"regras usadas sem definição: {indefinidos}"
    assert texto.count('"') % 2 == 0, "aspas desbalanceadas"
    return defs, texto


def _linha_da_regra(texto, regra):
    m2 = re.search(rf"^{regra}\s*::=(.*)$", texto, re.MULTILINE)
    assert m2, f"regra {regra} ausente"
    return m2.group(1)


class TestGramaticaGabarito(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(SKILL_ROOT, "gabarito.json"),
                  encoding="utf-8") as fh:
            cls.gab = json.load(fh)
        _, cls.texto_gbnf = _lint_gbnf(os.path.join(SKILL_ROOT, "schema.gbnf"))

    def test_gbnf_lint(self):
        defs, _ = _lint_gbnf(os.path.join(SKILL_ROOT, "schema.gbnf"))
        for obr in ("fonte", "bool", "divergencia", "node", "arr_div"):
            self.assertIn(obr, defs)

    def test_enums_fechados_e_casando_com_gabarito(self):
        fonte_gbnf = re.findall(r'\\"([\w+]+)\\"',
                                _linha_da_regra(self.texto_gbnf, "fonte"))
        self.assertEqual(set(fonte_gbnf),
                         set(self.gab["enums"]["fonte"]), msg=fonte_gbnf)
        est_oi = re.findall(r'\\"(\w+)\\"',
                            _linha_da_regra(self.texto_gbnf, "estado_oi"))
        self.assertEqual(set(est_oi),
                         set(self.gab["enums"]["estado_object_info"]))
        est_log = re.findall(r'\\"(\w+)\\"',
                             _linha_da_regra(self.texto_gbnf, "estado_log"))
        self.assertEqual(set(est_log), set(self.gab["enums"]["estado_log"]))

    def test_core_do_task_esta_na_raiz(self):
        """O contrato tipado da forja: {fonte, verdade_confiavel, divergencias,
        node_exato} — obrigatório na regra root."""
        linha_root = _linha_da_regra(self.texto_gbnf, "root")
        for campo in ("fonte", "verdade_confiavel", "divergencias",
                      "node_exato"):
            self.assertIn(f'\\"{campo}\\"', linha_root)

    def test_deny_de_segredos(self):
        caminhos = " ".join(self.gab["deny"]["paths"])
        self.assertIn(".env", caminhos)
        self.assertIn(".key", caminhos)
        self.assertIn(".pem", caminhos)

    def test_validar_envelope_aceita_e_rejeita(self):
        bom = mecanica.verdade(arquivo=os.path.join(FIXTURES,
                                                    "nodes_inteiro.py"),
                               referencia=os.path.join(FIXTURES,
                                                       "nodes_inteiro.py"),
                               log=os.path.join(FIXTURES, "boot_exemplo.log"),
                               url=URL_MORTA)
        chk = mecanica.validar_envelope(bom)
        self.assertTrue(chk["valido"], msg=chk["erros"])

        for ruim in ({"fonte": "object_info+logo"},          # typo no enum
                     {"verdade_confiavel": "true"},          # bool como string
                     {"divergencias": [{"campo": "x"}]},    # div sem as 4 chaves
                     {"node_exato": 42},                    # número não é node
                     {"skill": "outra-coisa"}):             # skill errada
            quebrado = {**bom, **ruim}
            chk2 = mecanica.validar_envelope(quebrado)
            self.assertFalse(chk2["valido"], msg=f"aceitou lixo: {ruim}")


# ─────────────────────────── 8. selftest hermético ───────────────────────────
class TestSelftestCLI(unittest.TestCase):
    def test_selftest_verde_pelo_subprocesso(self):
        """--selftest sobe o fake ComfyUI ele próprio: cenário plantado
        inteiro pelo CLI, exit 0."""
        proc = subprocess.run(
            [sys.executable, os.path.join(SKILL_ROOT, "mecanica.py"),
             "--selftest"], capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0,
                         msg=f"stdout: {proc.stdout}\nstderr: {proc.stderr}")
        self.assertIn("GammaNode", proc.stdout)
        self.assertIn("PASS", proc.stdout)


# ───────────────────────── 9. o caso AO VIVO da casa ─────────────────────────
def _ao_vivo():
    pid = mecanica.achar_pid_comfy(8189)
    if pid is None:
        return False
    oi = mecanica.consultar_object_info(mecanica.URL_PADRAO, timeout_s=2.0)
    return oi["estado"] == "VIVA" and (oi["n_nodes"] or 0) > 100


@unittest.skipIf(not _ao_vivo(), "ComfyUI local :8189 não está no ar")
class TestAoVivoCasa(unittest.TestCase):
    def test_servidor_real_da_verde(self):
        env = mecanica.verdade()
        self.assertEqual(env["fonte"], "object_info+log",
                        msg=json.dumps(env, ensure_ascii=False)[:400])
        self.assertTrue(env["verdade_confiavel"])
        self.assertEqual(env["divergencias"], [])
        self.assertIsNone(env["node_exato"])
        self.assertTrue(env["arquivo"]["parseavel"])
        self.assertTrue((env["arquivo"]["path"] or "").endswith("nodes.py"),
                        msg=f"arquivo não resolvido: {env['arquivo']['path']}")
        self.assertGreater(env["object_info"]["n_nodes"], 500)
        # cânon coerente: a versão viva == a do último boot do log real
        self.assertEqual(env["object_info"]["versao"],
                         env["log"]["versao_ultimo_boot"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
