# -*- coding: utf-8 -*-
"""llms-harness query — ponte BM25 -> context-selector (R95).

3 queries com resultado esperado HARD-CODED sobre o corpus REAL (llms.txt
da skill — read-only; saida NUNCA escrita aqui). Drift honesto: rebuild
com corpus novo pode RE-ORDENAR o top — normal BOM (documentado); se um
destes quebrar apos forja nova, o teste APONTA o drift, nao esconde.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

RAIZ_SKILL = Path(__file__).resolve().parent.parent
MECANICA = RAIZ_SKILL / "mecanica.py"
LLMS_TXT = RAIZ_SKILL / "llms.txt"


def _carregar_mecanica():
    spec = importlib.util.spec_from_file_location("llms_harness_q", MECANICA)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MEC = _carregar_mecanica()


def _query_cli(*args) -> tuple[int, str, str]:
    p = subprocess.run([sys.executable, str(MECANICA), "query", *args],
                       capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout, p.stderr


class TestTokenizerBM25(unittest.TestCase):
    def test_minusculo_split_stopwords(self):
        toks = MEC.tokenizar_busca("Orçamento de VRAM, llama.cpp!")
        self.assertIn("orcamento", toks)
        self.assertIn("vram", toks)
        self.assertIn("llama", toks)
        self.assertIn("cpp", toks)
        self.assertNotIn("de", toks)   # stopword pt fora

    def test_bm25_idf_e_ordem(self):
        docs = [["gato", "gato", "cachorro"], ["gato"], ["peixe", "peixe", "peixe"]]
        s = MEC.bm25_pontuar(docs, ["gato"])
        # doc curto (dl=1) vence o longo (dl=3) no mesmo termo: norm de
        # comprimento b=0.75 e correta — tf 2x nao compensa dl 3x
        self.assertGreater(s[1], s[0])
        self.assertEqual(s[2], 0.0)   # sem o termo => score 0
        # mesmo dl: tf maior vence
        s_eq = MEC.bm25_pontuar([["gato", "x"], ["gato", "gato"]], ["gato"])
        self.assertGreater(s_eq[1], s_eq[0])
        s2 = MEC.bm25_pontuar(docs, ["peixe"])
        self.assertGreater(s2[2], s2[0])
        self.assertEqual(MEC.bm25_pontuar(docs, []), [0.0, 0.0, 0.0])

    def test_k1_b_da_ponte(self):
        self.assertEqual((MEC.K1_QUERY, MEC.B_QUERY), (1.5, 0.75))


@unittest.skipUnless(LLMS_TXT.is_file(), "llms.txt ausente — rode build antes")
class TestQueriesReais(unittest.TestCase):
    """3 queries do contrato da ponte (hard-coded, corpus real)."""

    def test_orcamento_vram_llamacpp_top3(self):
        dec = MEC.run_query(saida_dir=RAIZ_SKILL,
                            texto="orcamento vram llamacpp", top_n=5)
        nomes = [t["nome"] for t in dec["top"][:3]]
        self.assertIn("orcamento-llamacpp", nomes,
                      "top-3 real: %s" % nomes)

    def test_transcrever_audio_buzz_ou_similar(self):
        dec = MEC.run_query(saida_dir=RAIZ_SKILL,
                            texto="transcrever audio", top_n=3)
        nomes = [t["nome"] for t in dec["top"]]
        self.assertTrue("buzz" in nomes or any("audio" in n for n in nomes),
                        "top-3 real: %s" % nomes)

    def test_pre_compactacao_contexto_top3(self):
        dec = MEC.run_query(saida_dir=RAIZ_SKILL,
                            texto="pre compactacao contexto", top_n=5)
        nomes = [t["nome"] for t in dec["top"][:3]]
        self.assertIn("pre-compact-gate", nomes,
                      "top-3 real: %s" % nomes)

    def test_envelope_tipado_e_gateado(self):
        code, out, _ = _query_cli("orcamento vram")
        self.assertEqual(code, 0)
        dec = json.loads(out)
        self.assertEqual(dec["comando"], "query")
        self.assertIn(dec["veredito"], ("ok", "vazio"))
        for item in dec["top"]:
            self.assertIn("nome", item)
            self.assertIsInstance(item["score"], (int, float))
            self.assertIn("linha", item)

    def test_stopwords_puras_vazio(self):
        dec = MEC.run_query(saida_dir=RAIZ_SKILL, texto="o e de para com")
        self.assertEqual((dec["veredito"], dec["top"]), ("vazio", []))

    def test_sem_bundle_exit3(self):
        code, _, err = _query_cli("teste", "--saida-dir", "/tmp/opencode/q-vazio-inexistente")
        self.assertEqual(code, 3)
        self.assertIn("rode build antes", err)


if __name__ == "__main__":
    unittest.main()
