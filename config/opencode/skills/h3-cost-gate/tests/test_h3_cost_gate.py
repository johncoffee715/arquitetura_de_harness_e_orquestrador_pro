# -*- coding: utf-8 -*-
"""Testes h3-cost-gate — validador pré-submit de prompt H3 (12 contratos + custo).

Os 12 contratos são EXTRAÍDOS de skills/prompt-h3/SKILL.md (L49-50) e há um
drift-gate: se o prompt-h3 mudar a lista, o teste quebra (lista citada por linhas).

Casos falsificáveis (newsletter proposta 5, exatos):
  F1: prompt com linha vazia  => rejeita, NOMEA o contrato violado (C11).
  F2: 15s + 3 refs de imagem  => custo exato US$1.95 (15*0.13 + max(0,3-5)*0.04);
      o US$1.97 da newsletter NÃO fecha com fórmula documentada => hipótese
      registrada em claims_sem_evidencia (evidência > fidelidade).
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR))

import mecanica  # noqa: E402  (import deliberado depois do sys.path)

PROMPT_H3_SKILL = SKILL_DIR.parent / "prompt-h3" / "SKILL.md"
FIX = Path(__file__).resolve().parent / "fixtures"
SCHEMA = SKILL_DIR / "schema.gbnf"
GABARITO = SKILL_DIR / "gabarito.json"


def fixture(nome):
    return (FIX / nome).read_text(encoding="utf-8")


GOLDEN = fixture("prompt_golden_15s_3refs.txt")
COM_LINHA_VAZIA = fixture("prompt_linha_vazia.txt")
T2VA_6S = fixture("prompt_t2va_6s.txt")


def run(prompt=GOLDEN, modo="REF2VA", duracao=15.0, ri=3, rc=0, ra=0):
    return mecanica.run(
        prompt=prompt, modo=modo, duracao_s=duracao,
        refs_imagem=ri, refs_clip=rc, refs_audio=ra,
    )


# --- strings deterministicas (fonte unica de verdade: gabarito + implementacao) ---
CLAIM_NEWSLETTER = (
    "newsletter-proposta-5 afirma custo US$1.97 para 15s com 3 refs; "
    "formula evidenciada (prompt-h3 SKILL.md L63-65) da 15*0.13+max(0,3-5)*0.04=US$1.95; "
    "delta +US$0.02 sem fonte documentada - hipotese registrada, NAO usada no calculo"
)
MOTIVO_VALIDO_15_3 = (
    "12 contratos fechados; custo 15*0.13+0.00=US$1.95 (prompt-h3 SKILL.md L63-65); "
    "conferir aspect ratio e duracao ANTES do submit (L65-67) - o hub nao regenera"
)
MOTIVO_INVALIDO_F1 = (
    "rejeitado: 1 contrato(s) violado(s): C11_bloco_unico_zero_linhas_vazias; "
    "custo do candidato seria 15*0.13+0.00=US$1.95 - submit bloqueado, credito poupado "
    "(prompt-h3 SKILL.md L65)"
)


class TestExtracaoDos12Contratos(unittest.TestCase):
    """Drift-gate: a lista de contratos DEVE casar com prompt-h3/SKILL.md L49-50."""

    def test_lista_casa_com_prompt_h3(self):
        linhas = PROMPT_H3_SKILL.read_text(encoding="utf-8").splitlines()
        idx = next(i for i, l in enumerate(linhas) if l.startswith("## 12 contratos"))
        itens = [x.strip() for x in linhas[idx + 1].split("\u00b7") if x.strip()]
        self.assertEqual(len(itens), 12, f"prompt-h3 agora lista {len(itens)} contratos?")
        self.assertEqual(len(mecanica.CONTRATOS), 12)
        for contrato, item_doc in zip(mecanica.CONTRATOS, itens):
            self.assertEqual(contrato["rotulo_doc"], item_doc)


class TestCasosFalsificaveis(unittest.TestCase):
    """Os 2 casos EXATOS exigidos pelo packet (newsletter proposta 5)."""

    def test_f1_linha_vazia_rejeita_e_nomeia_c11(self):
        dec = run(prompt=COM_LINHA_VAZIA)
        self.assertFalse(dec["valido"])
        self.assertEqual(dec["contratos_falhos"], ["C11_bloco_unico_zero_linhas_vazias"])
        self.assertEqual(dec["custo_estimado_usd"], 1.95)
        self.assertEqual(dec["motivo"], MOTIVO_INVALIDO_F1)

    def test_f2_15s_3refs_custo_exato_195_e_197_hipotese(self):
        dec = run(prompt=GOLDEN)
        self.assertTrue(dec["valido"])
        self.assertEqual(dec["contratos_falhos"], [])
        # 15*0.13 = 1.95 EXATO; 3 imagens <= 5 gratis => +US$0.00
        self.assertEqual(dec["custo_estimado_usd"], 1.95)
        self.assertEqual(dec["claims_sem_evidencia"], [CLAIM_NEWSLETTER])
        self.assertEqual(dec["motivo"], MOTIVO_VALIDO_15_3)

    def test_f2_formula_documentada_no_motivo(self):
        dec = run(prompt=GOLDEN)
        self.assertIn("15*0.13+0.00=US$1.95", dec["motivo"])
        self.assertIn("US$1.97", dec["claims_sem_evidencia"][0])


class TestGabarito(unittest.TestCase):
    """gabarito.json e' funcional: casos canonicos re-executados pelo mecanica."""

    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(GABARITO.read_text(encoding="utf-8"))

    def test_casos_canonicos_reproduzem_o_gabarito(self):
        self.assertGreaterEqual(len(self.doc["casos"]), 4)
        for caso in self.doc["casos"]:
            ent = caso["entrada"]
            prompt = fixture(ent["prompt_fixture"]) if "prompt_fixture" in ent else ent["prompt_inline"]
            dec = mecanica.run(
                prompt=prompt, modo=ent["modo"], duracao_s=ent["duracao_s"],
                refs_imagem=ent.get("refs_imagem", 0),
                refs_clip=ent.get("refs_clip", 0),
                refs_audio=ent.get("refs_audio", 0),
            )
            self.assertEqual(dec, caso["esperado"], f"caso {caso['id']} divergiu do gabarito")

    def test_gabarito_docita_fontes_dos_precos(self):
        prov = self.doc["provenance"]
        self.assertEqual(prov["preco_usd_por_segundo"]["valor"], 0.13)
        self.assertIn("L63-64", prov["preco_usd_por_segundo"]["fonte"])
        self.assertEqual(prov["imagens_gratis"]["valor"], 5)
        self.assertEqual(prov["preco_usd_imagem_extra"]["valor"], 0.04)
        self.assertEqual(prov["contratos"]["fonte"], "prompt-h3/SKILL.md L49-50")


class TestGbnfReal(unittest.TestCase):
    """schema.gbnf e' REAL: mini-compilador GBNF compila e CASA/REJEITA strings."""

    @classmethod
    def setUpClass(cls):
        cls.grammar = mecanica.compilar_grammar(SCHEMA.read_text(encoding="utf-8"))

    def test_gramatica_compila_com_regra_root(self):
        self.assertIn("root", self.grammar.rules)

    def test_aceita_decisoes_reais_do_mecanica(self):
        decisoes = [
            run(prompt=GOLDEN),                      # valido, claims preenchidas
            run(prompt=COM_LINHA_VAZIA),             # invalido, contratos_falhos preenchidos
            run(prompt=T2VA_6S, modo="T2VA", duracao=6.0, ri=0),  # arrays vazios
        ]
        for dec in decisoes:
            saida = json.dumps(dec, ensure_ascii=True)
            self.assertTrue(self.grammar.match(saida), f"gbnf rejeitou saida real: {saida}")

    def test_rejeita_json_malformado(self):
        boa = json.dumps(run(prompt=GOLDEN), ensure_ascii=True)
        invalidas = [
            "{}",
            '{"valido": true}',
            boa.replace('"valido": true', '"valido": "true"'),
            boa.replace('"custo_estimado_usd": 1.95', '"custo_estimado_usd": "1.95"'),
            boa + "x",
            boa[:-1] + ",}",
            boa.replace('"contratos_falhos": []', '"contratos_falhos": [1]'),
        ]
        for s in invalidas:
            self.assertFalse(self.grammar.match(s), f"gbnf aceitou invalido: {s}")


class TestContratoPorContrato(unittest.TestCase):
    """Isolacao: cada mutacao quebra EXATAMENTE o contrato alvo (fail unico)."""

    def test_c01_modo_arquivos_i2va_exige_1_imagem(self):
        dec = run(modo="I2VA", ri=3)
        self.assertEqual(dec["contratos_falhos"], ["C01_modo_arquivos"])

    def test_c01_limite_de_clipes_e_3(self):
        dec = run(rc=4)
        self.assertEqual(dec["contratos_falhos"], ["C01_modo_arquivos"])

    def test_c01_picture_alem_dos_refs_declarados(self):
        p = GOLDEN.replace("paper crane from <Picture 3>", "paper crane from <Picture 9>")
        dec = run(prompt=p)
        self.assertEqual(dec["contratos_falhos"], ["C01_modo_arquivos"])

    def test_c02_duracao_acima_do_limite_de_15s(self):
        dec = run(duracao=20.0)
        self.assertEqual(dec["contratos_falhos"], ["C02_duracao_exata"])

    def test_c03_cortes_precisam_ser_crescentes(self):
        p = GOLDEN.replace("11.00-second", "3.00-second")
        dec = run(prompt=p)
        self.assertEqual(dec["contratos_falhos"], ["C03_shot1_sem_timestamp_cortes_crescentes"])

    def test_c04_timestamp_fora_da_duracao(self):
        p = GOLDEN.replace("11.00-second", "23.00-second")
        dec = run(prompt=p)
        self.assertEqual(dec["contratos_falhos"], ["C04_acoes_cabem_no_tempo"])

    def test_c05_subject_referenciado_sem_definicao(self):
        p = GOLDEN.replace(
            "<Subject 3> is the child holding a paper crane from <Picture 3>",
            "the child of the group is left undefined",
        )
        dec = run(prompt=p)
        self.assertEqual(dec["contratos_falhos"], ["C05_consistencia_identidade"])

    def test_c06_fala_fora_de_d(self):
        p = GOLDEN.replace("<d>[English] The city never sleeps.</d>", '"The city never sleeps."')
        dec = run(prompt=p)
        self.assertEqual(dec["contratos_falhos"], ["C06_falas_em_d"])

    def test_c07_id_de_voz_conflitante(self):
        p = GOLDEN.replace(
            "smiling at the skyline",
            "smiling; <Subject 2> (S2) says in an off-screen voiceover, <d>[English] Still awake.</d>",
        )
        dec = run(prompt=p)
        self.assertEqual(dec["contratos_falhos"], ["C07_ids_de_voz"])

    def test_c08_som_e_musica_precisam_estar_separados(self):
        p = T2VA_6S.replace("non_diegetic_music: N/A\n", "")
        dec = run(prompt=p, modo="T2VA", duracao=6.0, ri=0)
        self.assertEqual(dec["contratos_falhos"], ["C08_som_vs_musica_separados"])

    def test_c09_ref2va_exige_as_6_secoes_em_ordem(self):
        linhas = GOLDEN.split("\n")
        i_sub = next(i for i, l in enumerate(linhas) if l.startswith("subject_definitions:"))
        i_sum = next(i for i, l in enumerate(linhas) if l.startswith("summary:"))
        linhas[i_sub], linhas[i_sum] = linhas[i_sum], linhas[i_sub]
        dec = run(prompt="\n".join(linhas))
        self.assertEqual(dec["contratos_falhos"], ["C09_rotulos_6_secoes"])

    def test_c10_portugues_fora_do_bloco_d(self):
        p = GOLDEN.replace("smiling", "café")  # é (U+00E9) fora de <d> => nao-ingles
        dec = run(prompt=p)
        self.assertEqual(dec["contratos_falhos"], ["C10_ingles_exceto_dialogo"])

    def test_c12_markdown_no_prompt(self):
        dec = run(prompt="# Meu prompt\n" + GOLDEN)
        self.assertEqual(dec["contratos_falhos"], ["C12_so_o_prompt_final"])


class TestCusto(unittest.TestCase):
    """Tabela de preco: prompt-h3/SKILL.md L63-65 ($0.13/s; 5 imagens gratis; +$0.04)."""

    def test_7_imagens_ultrapassam_as_5_gratis(self):
        dec = run(ri=7)
        self.assertEqual(dec["custo_estimado_usd"], 2.03)  # 15*0.13 + 2*0.04
        self.assertTrue(dec["valido"])

    def test_clip_cobrado_sem_taxa_documentada_vira_claim_piso(self):
        dec = run(rc=1)
        self.assertEqual(dec["custo_estimado_usd"], 1.95)
        self.assertTrue(any("PISO" in c for c in dec["claims_sem_evidencia"]))
        self.assertTrue(dec["valido"])

    def test_t2va_6s_custa_078_sem_claims(self):
        dec = run(prompt=T2VA_6S, modo="T2VA", duracao=6.0, ri=0)
        self.assertEqual(dec["custo_estimado_usd"], 0.78)
        self.assertEqual(dec["claims_sem_evidencia"], [])

    def test_duraracao_invalida_nao_poe_zerar_o_custo_do_candidato(self):
        dec = run(duracao=20.0)
        self.assertEqual(dec["custo_estimado_usd"], 2.60)  # custo calculado mesmo rejeitando


class TestCli(unittest.TestCase):
    """CLI real: stdout obrigatoriamente casa com schema.gbnf (fail-closed)."""

    @staticmethod
    def _cli(args):
        return subprocess.run(
            [sys.executable, str(SKILL_DIR / "mecanica.py")] + args,
            capture_output=True, text=True, timeout=60,
        )

    def test_f1_cli_rejeita_com_exit_1(self):
        p = self._cli(["--prompt-file", str(FIX / "prompt_linha_vazia.txt"),
                       "--modo", "REF2VA", "--duracao-s", "15", "--refs-imagem", "3"])
        self.assertEqual(p.returncode, 1, p.stderr)
        dec = json.loads(p.stdout)
        self.assertEqual(dec["contratos_falhos"], ["C11_bloco_unico_zero_linhas_vazias"])
        g = mecanica.compilar_grammar(SCHEMA.read_text(encoding="utf-8"))
        self.assertTrue(g.match(p.stdout))

    def test_f2_cli_aprova_com_exit_0_e_custo_195(self):
        p = self._cli(["--prompt-file", str(FIX / "prompt_golden_15s_3refs.txt"),
                       "--modo", "REF2VA", "--duracao-s", "15", "--refs-imagem", "3"])
        self.assertEqual(p.returncode, 0, p.stderr)
        dec = json.loads(p.stdout)
        self.assertEqual(dec["custo_estimado_usd"], 1.95)
        self.assertTrue(any("US$1.97" in c for c in dec["claims_sem_evidencia"]))
        g = mecanica.compilar_grammar(SCHEMA.read_text(encoding="utf-8"))
        self.assertTrue(g.match(p.stdout))


if __name__ == "__main__":
    unittest.main(verbosity=2)

class TesteEscapeHifen(unittest.TestCase):
    """BUG CORRIGIDO 17/10: `\-` (escape canonico da spec GBNF do llama.cpp para hifen
    literal) NAO era reconhecido por _desescapar. A omissao reprovava 62 schemas da casa
    no gate do harness-doctor — falso negativo do COMPILADOR, nao schema quebrado.
    Este teste trava o fix: sem ele, a mesma omissao volta silenciosamente."""

    def test_hifen_escapado_em_classe(self):
        g = mecanica.compilar_grammar('root ::= [a\\-z]')
        self.assertTrue(g.match("-"))
        self.assertTrue(g.match("a"))
        self.assertTrue(g.match("z"))

    def test_hifen_escapado_fora_de_classe(self):
        g = mecanica.compilar_grammar('root ::= "\\-"')
        self.assertTrue(g.match("-"))

    def test_escapes_antigos_continuam_valendo(self):
        """nao-regressao: os escapes que ja funcionavam nao podem quebrar."""
        g = mecanica.compilar_grammar('root ::= ["\\\\/bfnrt]')
        for c in "\\/bfnrt":
            self.assertTrue(g.match(c), c)
        self.assertTrue(mecanica.compilar_grammar('root ::= "\\x41"').match("A"))

