#!/usr/bin/env python3
"""TDD write-first — Gari x Malha JEV (W10-GARI-MESH, packet 2026-09-25).
O gari entra na malha como OBSERVADOR: 4 templates gari.* em sombra,
wrapper jev_consulta() fail-closed (nunca levanta) e acumulação de
calibração em benchmarks/mesh-shadow.jsonl (1 linha por consulta).
FAIL-CLOSED é o requisito nº 1: o verdict do gari é BYTE-IDÊNTICO com
malha viva ou morta — test_07 prova isso com o rito completo."""
import contextlib
import http.server
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

GARI_DIR = pathlib.Path("{{WORKSPACE}}/programas de apoio/"
                        "opencode/config/opencode/skills/gari")
JEV_TOOLING = pathlib.Path("{{WORKSPACE}}/programas de apoio/"
                           "opencode/config/opencode/skills/jev-mesh/tooling")
TEMPLATES_JSON = JEV_TOOLING / "templates.json"
MECANICA = GARI_DIR / "mecanica.py"

GARI_TEMPLATES = ["gari.pearl_evidence", "gari.pearl_novelty",
                  "gari.pearl_reuso", "gari.sessao_podavel"]
VALIDADOS = {"secretario.enrich", "watchdog.urgency"}
DEAD_URL = "http://127.0.0.1:9/v1/decisions"
WRAPPER_KEYS = {"ok", "results", "latency_ms", "backend", "model", "erro"}
SMOKE_BASELINE = ('{"smoke": "OK", "detect_self": true, "grammar_ok": true, '
                  '"offline_probe_ok": true, "rede": "nao-tocada"}')

FAKE_PAYLOAD = {
    "results": {
        "evidencia": {"score": 1.7, "confidence": 0.4,
                      "probabilities": {"cita fonte verificavel": 0.5,
                                        "tem path/ID resolvivel": 0.6,
                                        "citada com trecho": 0.6}},
        "nova": {"value": True, "probability": 0.8, "confidence": 0.8},
        "reuso": {"score": 1.2, "confidence": 0.3,
                  "probabilities": {"reaproveitavel em outro setor": 0.4,
                                    "principio geral e nao caso particular": 0.4,
                                    "sobrevive sem o contexto da sessao": 0.4}},
        "podavel": {"value": True, "probability": 0.9, "confidence": 0.9},
    },
    "latency_ms": 7.5, "backend": "fake-edge", "model": "fake-rl",
}


def _load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


mecanica = _load_module(MECANICA, "gari_mecanica_under_test")
jev_client = _load_module(JEV_TOOLING / "jev_client.py", "jev_client_under_test")


class _FakeMeshHandler(http.server.BaseHTTPRequestHandler):
    hits = 0

    def do_POST(self):  # noqa: N802 — nome exigido pelo http.server
        length = int(self.headers.get("Content-Length", 0))
        self.rfile.read(length)
        type(self).hits += 1
        body = json.dumps(FAKE_PAYLOAD).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class _FakeMesh:
    """Servidor JEV fake local: conta requests e devolve payload do contrato."""

    def __init__(self):
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeMeshHandler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1/decisions"
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()

    @property
    def hits(self):
        return _FakeMeshHandler.hits

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class TestGariJev(unittest.TestCase):

    def setUp(self):
        # suite inteira grava sombra em tmp — JAMAIS no mesh-shadow.jsonl real
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.log_path = pathlib.Path(self._tmp.name) / "mesh-shadow.jsonl"
        patcher = mock.patch.object(mecanica, "SHADOW_LOG_PATH", self.log_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _read_log(self):
        if not self.log_path.exists():
            return []
        return [json.loads(l) for l in
                self.log_path.read_text(encoding="utf-8").splitlines() if l.strip()]

    # ------------------------------------------------ 1. espelho do cliente
    def test_01_validate_questions_espelho_cliente(self):
        """score sem criteria / criteria vazio => rejeitado ANTES da rede."""
        self.assertFalse(jev_client.validate_questions(
            {"s": {"type": "score", "instructions": "sem criteria"}}))
        self.assertFalse(jev_client.validate_questions(
            {"s": {"type": "score", "criteria": []}}))
        self.assertFalse(jev_client.validate_questions(
            {"u": {"instructions": "sem type"}}))
        self.assertTrue(jev_client.validate_questions(
            {"u": {"type": "noul", "instructions": "ok?"}}))
        tpl = json.loads(TEMPLATES_JSON.read_text(encoding="utf-8"))
        for name in GARI_TEMPLATES:
            self.assertTrue(jev_client.validate_questions(tpl[name]["questions"]),
                            f"{name}: questions fora do contrato JEV")

    # ------------------------------------------------ 2. templates em sombra
    def test_02_templates_gari_em_sombra_nunca_validado(self):
        """4 templates gari.* existem, em sombra, no formato dos validados."""
        tpl = json.loads(TEMPLATES_JSON.read_text(encoding="utf-8"))
        for name in GARI_TEMPLATES:
            self.assertIn(name, tpl, f"template ausente: {name}")
            spec = tpl[name]
            self.assertEqual(spec["status"], "sombra",
                             f"{name} promovido a validado — R103 violado")
            self.assertTrue(spec["uso"], f"{name} sem uso")
            self.assertIn(spec.get("risco"), ("low", "medium", "high"),
                          f"{name} sem risco declarado (calibrate lê isso)")
            self.assertTrue(spec["questions"], f"{name} sem questions")
            for q, qspec in spec["questions"].items():
                self.assertIn(qspec["type"], ("choice", "score", "noul"))
                self.assertTrue(qspec.get("instructions"), f"{name}.{q} sem instructions")
                if qspec["type"] == "score":
                    self.assertTrue(qspec.get("criteria"),
                                    f"{name}.{q} score sem criteria não-vazio")
                if qspec["type"] == "noul":
                    self.assertNotIn("criteria", qspec)
        # ninguém foi promovido nesta task: validados continuam sendo só os 2
        self.assertEqual({k for k, v in tpl.items()
                          if isinstance(v, dict) and v.get("status") == "validado"},
                         VALIDADOS, "promoção indevida de template")
        # multi-eixo exigido pelo packet
        self.assertEqual(
            sorted(tpl["gari.pearl_evidence"]["questions"]["evidencia"]["criteria"]),
            sorted(["cita fonte verificavel", "tem path/ID resolvivel",
                    "citada com trecho"]))

    # ------------------------------------------------ 3. fail-closed offline
    def test_03_jev_consulta_offline_fail_closed(self):
        """Malha morta => ok:false SEM exceção, estrutura completa."""
        with mock.patch.dict(os.environ, {"JEV_MESH_URL": DEAD_URL}):
            r = mecanica.jev_consulta("gari.pearl_evidence", "perola teste")
        self.assertEqual(set(r), WRAPPER_KEYS)
        self.assertFalse(r["ok"])
        self.assertEqual(r["results"], {})
        self.assertIsInstance(r["latency_ms"], float)
        self.assertEqual(r["backend"], "offline")
        self.assertIsInstance(r["model"], str)
        self.assertIsInstance(r["erro"], str)
        self.assertTrue(r["erro"])
        self.assertEqual(self._read_log(), [], "malha morta não registra calibração")
        # template inexistente => degrade pré-rede
        with mock.patch.dict(os.environ, {"JEV_MESH_URL": DEAD_URL}):
            r = mecanica.jev_consulta("gari.nao.existe", "x")
        self.assertFalse(r["ok"])
        self.assertEqual(r["backend"], "degrade")
        self.assertIn("template", r["erro"])
        # cliente canônico sumiu do disco => degrade, nunca traceback
        with mock.patch.object(mecanica, "_jev_client_cache", None), \
             mock.patch.object(mecanica, "JEV_CLIENT_PATH",
                               pathlib.Path("/tmp/opencode/jev_client_inexistente.py")):
            r = mecanica.jev_consulta("gari.pearl_evidence", "x")
        self.assertFalse(r["ok"])
        self.assertIn("import", r["erro"])
        # recuperação: cache repopula do path real na próxima consulta
        with mock.patch.dict(os.environ, {"JEV_MESH_URL": DEAD_URL}):
            r = mecanica.jev_consulta("gari.pearl_evidence", "x")
        self.assertFalse(r["ok"])
        self.assertEqual(r["backend"], "offline")

    # ------------------------------------------------ 4. questions inválidas
    def test_04_questions_invalidas_nao_gastam_rede(self):
        """questions fora do contrato => degrada ANTES de gastar rede."""
        fake = _FakeMesh()
        self.addCleanup(fake.stop)
        with mock.patch.dict(os.environ, {"JEV_MESH_URL": fake.url}):
            r = mecanica.jev_consulta(
                "x.raw", "estado", questions={"s": {"type": "score",
                                                    "instructions": "sem criteria"}})
            self.assertFalse(r["ok"])
            self.assertEqual(r["backend"], "degrade")
            self.assertIn("inválidas", r["erro"])
            self.assertEqual(fake.hits, 0, "rede gasta com questions inválidas")
            # contraste: questions válidas chegam na rede (o servidor funciona)
            r2 = mecanica.jev_consulta(
                "x.raw", "estado", questions={"u": {"type": "noul",
                                                    "instructions": "ok?"}})
        self.assertTrue(r2["ok"])
        self.assertEqual(fake.hits, 1)

    # ------------------------------------------------ 5. sombra acumula
    def test_05_sombra_grava_1_linha_por_consulta(self):
        """Consulta sombra bem-sucedida => +1 linha jsonl; state truncado (R63)."""
        fake = _FakeMesh()
        self.addCleanup(fake.stop)
        estado = "perola " * 120  # 720 chars — log precisa truncar em 200
        with mock.patch.dict(os.environ, {"JEV_MESH_URL": fake.url}):
            r = mecanica.jev_consulta("gari.pearl_evidence", estado)
            self.assertTrue(r["ok"])
            linhas = self._read_log()
            self.assertEqual(len(linhas), 1, "1 consulta = 1 linha")
            r2 = mecanica.jev_consulta("gari.sessao_podavel", "Sessao de 2026-09-25.",
                                       label={"podavel": True})
            self.assertTrue(r2["ok"])
        linhas = self._read_log()
        self.assertEqual(len(linhas), 2)
        l1 = linhas[0]
        self.assertEqual(set(l1), {"ts", "template", "state", "results",
                                   "latency_ms", "backend", "model"})
        self.assertEqual(l1["template"], "gari.pearl_evidence")
        self.assertLessEqual(len(l1["state"]), 200, "R63: state não truncado")
        self.assertEqual(l1["results"], FAKE_PAYLOAD["results"])
        self.assertEqual(l1["backend"], "fake-edge")
        self.assertEqual(l1["model"], "fake-rl")
        self.assertIsInstance(l1["latency_ms"], float)
        self.assertNotIn("label", l1, "sem label não grava campo label")
        l2 = linhas[1]
        self.assertEqual(l2["label"], {"podavel": True},
                         "ground truth determinístico deve viajar no label")

    # ------------------------------------------------ 6. estrutura idêntica
    def test_06_estrutura_dict_identica_em_todos_caminhos(self):
        """Online/offline/inválido/template ausente/import quebrado:
        MESMA estrutura de dict — é o que garante que o gari não quebra."""
        fake = _FakeMesh()
        self.addCleanup(fake.stop)
        caminhos = {}
        with mock.patch.dict(os.environ, {"JEV_MESH_URL": fake.url}):
            caminhos["online"] = mecanica.jev_consulta("gari.pearl_evidence", "x")
        # offline real: URL morta
        with mock.patch.dict(os.environ, {"JEV_MESH_URL": DEAD_URL}):
            caminhos["offline"] = mecanica.jev_consulta("gari.pearl_reuso", "x")
            caminhos["template_ausente"] = mecanica.jev_consulta("gari.sumiu", "x")
            caminhos["questions_invalidas"] = mecanica.jev_consulta(
                "x.y", "x", questions={"s": {"type": "score"}})
        with mock.patch.object(mecanica, "_jev_client_cache", None), \
             mock.patch.object(mecanica, "JEV_CLIENT_PATH",
                               pathlib.Path("/tmp/opencode/nao_existe.py")):
            caminhos["import_quebrado"] = mecanica.jev_consulta("gari.pearl_evidence", "x")
        self.assertEqual(set(caminhos), {"online", "offline", "template_ausente",
                                         "questions_invalidas", "import_quebrado"})
        for nome, r in caminhos.items():
            self.assertEqual(set(r), WRAPPER_KEYS, f"{nome}: estrutura divergiu")
            self.assertIsInstance(r["ok"], bool)
            self.assertIsInstance(r["results"], dict)
            self.assertIsInstance(r["latency_ms"], float)
            self.assertIsInstance(r["backend"], str)
            self.assertIsInstance(r["model"], str)
            self.assertTrue(r["erro"] is None or isinstance(r["erro"], str))
        self.assertTrue(caminhos["online"]["ok"])
        self.assertIsNone(caminhos["online"]["erro"])
        for nome in ("offline", "template_ausente", "questions_invalidas",
                     "import_quebrado"):
            self.assertFalse(caminhos[nome]["ok"], nome)
            self.assertIsInstance(caminhos[nome]["erro"], str)

    # ------------------------------------------------ 7. PROVA fail-closed
    def test_07_ignicao_byte_identico_malha_morta_vs_viva(self):
        """Rito completo: stdout byte-idêntico com malha morta e viva.
        Sombra consulta, registra (só quando a malha responde) e o verdict
        não muda UM byte — fail-closed é o requisito nº 1."""
        snap = pathlib.Path(self._tmp.name) / "2026-09-25-sessao-encerrada.md"
        snap.write_text("Perola: crivo mediu 42 t/s no :9088; evidencia em "
                        "benchmarks/2026-09-25-crivo-clm-8b.md, trecho 'prefill "
                        "1187 t/s'.\n", encoding="utf-8")
        fixed_output = mecanica.Output(
            trigger="posso reiniciar ou ainda existem pendencias",
            referencia_direta="R99",
            verdict="Pode reiniciar — zero pendências.",
            saved=["vault"], stored="benchmarks:1+decisoes:1", cleaned=[],
            skill="gari")
        patches = [
            mock.patch.object(mecanica, "perolas_hoje",
                              return_value={"ok": True, "path": str(snap)}),
            mock.patch.object(mecanica, "salvar",
                              return_value={"saved": ["vault"],
                                            "sonda": {"qdrant_http": 200,
                                                      "sync_check": 0}}),
            mock.patch.object(mecanica, "armazenar",
                              return_value={"stored": "benchmarks:1+decisoes:1",
                                            "quant": 1, "qualit": 1}),
            mock.patch.object(mecanica, "limpar", return_value={"cleaned": []}),
            mock.patch.object(mecanica, "constrained_generate",
                              return_value=fixed_output),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

        def run_ignicao(mesh_url):
            buf = io.StringIO()
            with mock.patch.dict(os.environ, {"JEV_MESH_URL": mesh_url}), \
                 contextlib.redirect_stdout(buf):
                code = mecanica._ignicao()
            return code, buf.getvalue()

        fake = _FakeMesh()
        self.addCleanup(fake.stop)
        code_morta, out_morta = run_ignicao(DEAD_URL)
        n_log_morta = len(self._read_log())
        code_viva, out_viva = run_ignicao(fake.url)
        linhas = self._read_log()

        self.assertEqual(code_morta, 0)
        self.assertEqual(code_viva, 0)
        # o verdict NÃO muda um byte entre malha morta e malha viva
        self.assertEqual(out_morta, out_viva, "sombra vazou no stdout do rito")
        contract = json.loads(out_morta)
        self.assertEqual(set(contract), {"saved", "stored", "cleaned", "contract"})
        self.assertEqual(contract["contract"]["verdict"],
                         "Pode reiniciar — zero pendências.")
        # malha morta: nada a calibrar => 0 linhas; malha viva: 4 (1 por template)
        self.assertEqual(n_log_morta, 0)
        self.assertEqual(len(linhas), 4)
        self.assertEqual({l["template"] for l in linhas}, set(GARI_TEMPLATES))
        podavel = [l for l in linhas if l["template"] == "gari.sessao_podavel"]
        self.assertEqual(podavel[0]["label"], {"podavel": True})

    # ------------------------------------------------ 8. smoke congelado
    def test_08_smoke_subprocess_inalterado(self):
        """`python3 mecanica.py` (sem args) byte-idêntico ao baseline pré-JEV,
        com a malha morta no ar — o smoke não pode nem sentir a malha."""
        env = dict(os.environ, JEV_MESH_URL=DEAD_URL)
        r = subprocess.run([sys.executable, str(MECANICA)], capture_output=True,
                          text=True, timeout=60, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), SMOKE_BASELINE)


if __name__ == "__main__":
    unittest.main()
