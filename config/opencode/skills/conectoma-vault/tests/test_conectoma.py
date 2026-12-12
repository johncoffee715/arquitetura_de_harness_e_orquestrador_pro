#!/usr/bin/env python3
"""TDD do conectoma-vault (órgão F) — fixtures pequenas provam:
determinismo (rebuild 2x byte-idêntico), cada tipo de aresta conforme SPEC,
decaimento por nível, inibição CONTRADIZ, teto de fan-out, recall@5,
self-gate GBNF. Stdlib pura; offline: python3 -m unittest discover -s tests -v"""

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("conectoma_mecanica",
                                             SKILL / "mecanica.py")
MEC = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MEC)

VAULT = Path("{{WORKSPACE}}/cerebro com IA")


def fixture_vault() -> Path:
    """Corpus mínimo com TODOS os fenômenos que o motor precisa provar.
    14 nós · 13 arestas · 10 pares únicos · 5 componentes · 2 isolados."""
    fx = Path(tempfile.mkdtemp(prefix="conectoma-fx-"))
    (fx / "aprendizados").mkdir()
    (fx / "decisoes").mkdir()
    (fx / "wiki").mkdir()
    (fx / "regras").mkdir()
    (fx / "pipeline").mkdir()
    (fx / "pipeline/p-dir").mkdir()
    W = fx / "aprendizados"

    def nota(nome, corpo):
        (W / nome).write_text(corpo, encoding="utf-8")

    # lote _gm- do mesmo dia => COEVIDENCIA (clique de 3 = 3 arestas)
    nota("2026-01-02_gm-a.md", "semente alpha com keyword unicoxyz")
    nota("2026-01-02_gm-b.md", "vizinho do lote, sem keyword")
    nota("2026-01-02_gm-c.md", "vizinho do lote, sem keyword")
    # marcador diferente NO MESMO DIA => SEM coevidencia (isolado)
    nota("2026-01-02_b3-d.md", "outro lote mesmo dia")
    # REFERENCIA (wikilink) + VALIDA (keyword + ref)
    nota("2026-01-03-validador.md",
         "nota que [[2026-01-02_gm-a]] valida o experimento")
    # SUPERSEDES (frontmatter) sobre o gm-a (o wikilink gera REFERENCIA tb)
    nota("2026-01-04-nova.md",
         "---\nsupersedes: [[2026-01-02_gm-a]]\n---\nnova versao")
    # citação por path (absoluto com espaço — o regex pega o sufixo)
    nota("2026-01-05-citante.md",
         "li em /vault/aprendizados/2026-01-02_gm-b.md o caso")
    # CONTRADIZ por frontmatter SEM wikilink (senão REFERENCIA 1.0
    # mascararia a inibição -0.8 na redução por maior |peso|)
    nota("2026-01-06-contraria.md",
         "---\ncontradiz: 2026-01-02_gm-a\n---\nversao contraria")
    (fx / "wiki/hub.md").write_text("hub do wiki", encoding="utf-8")
    (fx / "wiki/omega.md").write_text("omega referencia [[hub]]",
                                      encoding="utf-8")
    # bare filename único => REFERENCIA
    (fx / "decisoes/2026-01-07-decisao.md").write_text(
        "decisao cita hub.md como base", encoding="utf-8")
    (fx / "regras/r1-orfa.md").write_text("regra orfa", encoding="utf-8")
    # mesmo subdiretório de pipeline => COEVIDENCIA pipeline-dir
    (fx / "pipeline/p-dir/spec.md").write_text("spec", encoding="utf-8")
    (fx / "pipeline/p-dir/gap.md").write_text("gap", encoding="utf-8")
    # sonho do órgão E: par contraditório (fonte pronta da CONTRADIZ)
    (fx / "pending_review").mkdir()
    (fx / "pending_review/sonho-2026-01-08.md").write_text(
        "# Sonho\n### Par 1 — [[2026-01-02_gm-a]] (2026-01-02) × "
        "[[2026-01-04-nova]] (2026-01-04)\n- contra: x\n- decisão: HUMANO\n",
        encoding="utf-8")
    return fx


class TestExtrator(unittest.TestCase):

    def setUp(self):
        self.fx = fixture_vault()
        self.snap = MEC.extrair(self.fx, "2026-01-08")

    def tearDown(self):
        shutil.rmtree(self.fx, ignore_errors=True)

    def _arestas(self, tipo):
        return {(e["origem"], e["destino"]) for e in self.snap["edges"]
                if e["tipo"] == tipo}

    def test_determinismo_rebuild_byte_identico(self):
        a = MEC.serializar(MEC.extrair(self.fx, "2026-01-08"))
        b = MEC.serializar(MEC.extrair(self.fx, "2026-01-08"))
        self.assertEqual(a, b)                      # TDD: byte-idêntico 2x

    def test_referencia_wikilink(self):
        self.assertIn(("aprendizados/2026-01-03-validador.md",
                       "aprendizados/2026-01-02_gm-a.md"),
                       self._arestas("REFERENCIA"))

    def test_referencia_citacao_de_path(self):
        self.assertIn(("aprendizados/2026-01-05-citante.md",
                       "aprendizados/2026-01-02_gm-b.md"),
                       self._arestas("REFERENCIA"))

    def test_referencia_nome_unico_bare(self):
        self.assertIn(("decisoes/2026-01-07-decisao.md", "wiki/hub.md"),
                       self._arestas("REFERENCIA"))

    def test_valida_keyword_mais_referencia(self):
        self.assertIn(("aprendizados/2026-01-03-validador.md",
                       "aprendizados/2026-01-02_gm-a.md"),
                       self._arestas("VALIDA"))

    def test_valida_exige_referencia_resolvida(self):
        """Keyword SEM referência a nó do corpus => ZERO aresta (anti-invenção)."""
        for (o, d) in self._arestas("VALIDA"):
            self.assertNotEqual(o, "aprendizados/2026-01-02_gm-b.md")

    def test_supersedes_frontmatter(self):
        self.assertIn(("aprendizados/2026-01-04-nova.md",
                       "aprendizados/2026-01-02_gm-a.md"),
                       self._arestas("SUPERSEDES"))

    def test_contradiz_frontmatter_e_sonho_do_orgao_e(self):
        c = self._arestas("CONTRADIZ")
        self.assertIn(("aprendizados/2026-01-02_gm-a.md",
                       "aprendizados/2026-01-06-contraria.md"), c)  # frontmatter
        self.assertIn(("aprendizados/2026-01-02_gm-a.md",
                       "aprendizados/2026-01-04-nova.md"), c)        # sonho

    def test_coevidencia_lote_gm_e_pipeline_dir(self):
        coev = self._arestas("COEVIDENCIA")
        for par in [("aprendizados/2026-01-02_gm-a.md",
                     "aprendizados/2026-01-02_gm-b.md"),
                    ("aprendizados/2026-01-02_gm-b.md",
                     "aprendizados/2026-01-02_gm-c.md"),
                    ("pipeline/p-dir/gap.md", "pipeline/p-dir/spec.md")]:
            self.assertIn(par, coev)
        for a, b in coev:                     # lote b3 NÃO co-evi com _gm-
            self.assertNotEqual({a, b},
                                {"aprendizados/2026-01-02_gm-a.md",
                                 "aprendizados/2026-01-02_b3-d.md"})

    def test_pesos_conforme_spec(self):
        esperado = {"REFERENCIA": 1.0, "SUPERSEDES": 1.5, "CONTRADIZ": -0.8,
                    "COEVIDENCIA": 0.6, "VALIDA": 0.7}
        for e in self.snap["edges"]:
            self.assertEqual(e["peso"], esperado[e["tipo"]])

    def test_arestas_simetricas_canonicas(self):
        for e in self.snap["edges"]:
            if e["tipo"] in ("CONTRADIZ", "COEVIDENCIA"):
                self.assertLess(e["origem"], e["destino"])

    def test_metricas_exatas_do_fixture(self):
        m = self.snap["metricas"]
        self.assertEqual(m["n_nos"], 14)
        self.assertEqual(m["n_arestas"], 13)
        self.assertEqual(m["n_pares_unicos"], 10)
        self.assertEqual(m["componentes"], 5)
        self.assertEqual(m["nos_isolados"], 2)   # r1-orfa + b3-d
        self.assertGreater(m["densidade"], 0.0)

    def test_grupo_bulk_capado_sem_clique_explosivo(self):
        fx2 = Path(tempfile.mkdtemp(prefix="conectoma-bulk-"))
        try:
            (fx2 / "aprendizados").mkdir()
            for i in range(40):   # > CAP_GRUPO_CCOEV=32 => capado, 0 arestas
                (fx2 / "aprendizados" /
                 ("2026-01-02_gm-x%02d.md" % i)).write_text(
                    "bulk %d" % i, encoding="utf-8")
            s = MEC.extrair(fx2, "2026-01-02")
            self.assertEqual(s["metricas"]["grupos_capados"], 1)
            self.assertEqual(s["metricas"]["n_arestas"], 0)
            self.assertEqual(s["metricas"]["n_pares_unicos"], 0)
        finally:
            shutil.rmtree(fx2, ignore_errors=True)

    def test_sha_por_no_estavel(self):
        self.assertEqual(len(self.snap["sha_por_no"]), 14)
        self.assertEqual(
            sorted(self.snap["sha_por_no"]),
            sorted(n["id"] for n in self.snap["nodes"]))


class TestMotor(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.fx = fixture_vault()
        cls.snap = MEC.extrair(cls.fx, "2026-01-08")
        cls.corpus = MEC._carregar_corpus(cls.fx,
                                          [n["id"] for n in cls.snap["nodes"]])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.fx, ignore_errors=True)

    def _rank(self, query, modo="tipado", top=10, **kw):
        m = MEC.motor(self.snap, self.fx, query, modo, top,
                      textos=self.corpus, **kw)
        return {x["id"]: x["ativacao"] for x in m["ranking"]}, m

    def test_sementes_por_match_lexical(self):
        _, m = self._rank("unicox")            # só o gm-a tem a keyword
        self.assertEqual(m["n_sementes"], 1)
        self.assertEqual(m["ranking"][0]["id"],
                         "aprendizados/2026-01-02_gm-a.md")

    def test_decaimento_por_nivel(self):
        """citante está a 2 hops (gm-a -0.6-> gm-b -1.0-> citante), com
        normalização por fan (grau 5 e 3): 1.0*0.5*0.6/5 * 0.25*1.0/3 = 0.005,
        bem abaixo do gm-b a 1 hop (0.06 + realimentação = 0.0647)."""
        rank, _ = self._rank("unicox")
        cit = rank.get("aprendizados/2026-01-05-citante.md")
        gmb = rank.get("aprendizados/2026-01-02_gm-b.md")
        self.assertAlmostEqual(cit, 0.005, places=3)
        self.assertAlmostEqual(gmb, 0.0647, places=3)
        self.assertLess(cit, gmb)                    # decaimento real

    def test_inibicao_contradiz_subtrai(self):
        """gm-a -> contraria via CONTRADIZ -0.8 com fan 5: 1.0*0.5*(-0.8)/5
        = -0.08 (inibida). No braço topologia (pesos=1) a MESMA aresta soma
        +0.1 — é o contraste b x c que o experimento mede."""
        rank_t, _ = self._rank("unicox", modo="tipado")
        contr = rank_t.get("aprendizados/2026-01-06-contraria.md")
        self.assertAlmostEqual(contr, -0.08, places=3)
        rank_o, _ = self._rank("unicox", modo="topologia")
        self.assertGreater(
            rank_o.get("aprendizados/2026-01-06-contraria.md", 0), 0)

    def test_no_inibido_nao_propaga(self):
        rank, _ = self._rank("unicox")
        self.assertLessEqual(
            rank.get("aprendizados/2026-01-06-contraria.md", 0), 0)

    def test_teto_fanout_muda_resultado(self):
        """fanout=1: gm-a expande só a aresta mais forte (SUPERSEDES 1.5 ->
        nova); citante (via gm-b) fica INATINGÍVEL."""
        m = MEC.motor(self.snap, self.fx, "unicox", "tipado", 5,
                      textos=self.corpus, fanout=1)
        ids = {x["id"] for x in m["ranking"]}
        self.assertNotIn("aprendizados/2026-01-05-citante.md", ids)
        rank_cheio, _ = self._rank("unicox")
        self.assertIn("aprendizados/2026-01-05-citante.md", rank_cheio)

    def test_zero_sementes_honesto(self):
        m = MEC.motor(self.snap, self.fx, "zzz-inexistente-xyz", "tipado", 5,
                      textos=self.corpus)
        self.assertEqual(m["n_sementes"], 0)
        self.assertEqual(m["ranking"], [])

    def test_deterministico_duas_chamadas_identicas(self):
        a, _ = self._rank("unicox")
        b, _ = self._rank("unicox")
        self.assertEqual(a, b)


class TestRefutacao(unittest.TestCase):

    def test_recall_at5(self):
        self.assertEqual(MEC._recall(["a", "b"], ["a", "x", "y"]), 1 / 3)
        self.assertEqual(MEC._recall(["a", "b", "c", "d", "e"],
                                     ["a", "b", "c"]), 1.0)
        self.assertEqual(MEC._recall([], ["a"]), 0.0)

    def test_dataset_probes_comprometido_e_real(self):
        """20 probes x 3 alvos x justificativa, todos existindo no vault."""
        dados = json.loads((SKILL / "data" / "probes.json").read_text(
            encoding="utf-8"))
        self.assertEqual(len(dados["probes"]), 20)
        for p in dados["probes"]:
            self.assertEqual(len(p["alvos"]), 3)
            for a in p["alvos"]:
                self.assertTrue(a["justificativa"].strip())
                self.assertTrue((VAULT / a["path"]).is_file(),
                                "alvo inexistente: %s" % a["path"])


class TestQuarteto(unittest.TestCase):

    def test_gbnf_compila_e_valida_envelope(self):
        g = MEC.carregar_grammar()
        self.assertIsNotNone(g, "compilador h3-cost-gate ausente (R2)")
        env = MEC._envelope("query", "abc123", "2026-10-01",
                            dict(MEC.GRAFO_VAZIO), "em_memoria", True, 1.23,
                            {"texto": "beco h3", "termos": ["beco"],
                             "n_sementes": 2, "modo_motor": "tipado",
                             "tempo_ms": 12.5,
                             "ranking": [{"id": "aprendizados/x.md",
                                          "ativacao": 3.5, "semente": True}]},
                            dict(MEC.REFUT_VAZIA), ("CONECTOMA_SNAPSHOT",
                                                   "event_spine", ""),
                            "motivo teste")
        payload = json.dumps(env, ensure_ascii=False, indent=1)
        self.assertTrue(g.match(payload))
        env["campo_fantasma"] = 1          # fora do contrato => NAO casa
        self.assertFalse(g.match(json.dumps(env, ensure_ascii=False, indent=1)))

    def test_gbnf_valida_refutacao_completa(self):
        g = MEC.carregar_grammar()
        ref = dict(MEC.REFUT_VAZIA)
        ref.update({"n_probes": 20, "recall_lexical": 0.25, "spread_pp": 16.67,
                   "veredito_tese": "TESE_SUPORTADA",
                   "por_probe": [{"probe": "beco h3", "alvos": 3,
                                  "r_lexical": 0.0, "r_topologia": 0.6667,
                                  "r_tipado": 1.0}]})
        env = MEC._envelope("refutar", "x", "2026-10-01", dict(MEC.GRAFO_VAZIO),
                            "em_memoria", False, 42.5, dict(MEC.QUERY_VAZIA),
                            ref, ("", "", ""), "experimento")
        self.assertTrue(g.match(json.dumps(env, ensure_ascii=False, indent=1)))

    def test_cli_extrair_na_fixture_passa_self_gate(self):
        """CLI inteiro: extrair => rc 0, snapshot real no disco, GBNF ok."""
        import contextlib
        import io
        fx = fixture_vault()
        try:
            saida = fx / "snap.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = MEC.main(["extrair", "--vault", str(fx),
                               "--data", "2026-01-08", "--saida", str(saida)])
            self.assertEqual(rc, 0)
            dados = json.loads(saida.read_text(encoding="utf-8"))
            self.assertEqual(dados["metricas"]["n_nos"], 14)
            self.assertEqual(dados["metricas"]["n_arestas"], 13)
            out = json.loads(buf.getvalue())
            self.assertEqual(out["exit_status"], "ok")
            self.assertTrue(out["rebuild_byte_identico"])
        finally:
            shutil.rmtree(fx, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
