"""TRAVA DE INVARIANTE (17/10). Cada teste aqui nasceu de um bug REAL desta
ferramenta no mesmo dia — nao sao testes de cobertura, sao arrependimentos
congelados. Se um deles falhar, o bug voltou."""

import json
import pathlib
import re
import subprocess
import sys
import unittest

AQUI = pathlib.Path(__file__).resolve().parent.parent
MEC = str(AQUI / "mecanica.py")


def roda(*args, db=None):
    cmd = [sys.executable, MEC, *args]
    if db:
        cmd += ["--db", db]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


class TesteExtracaoPorPapel(unittest.TestCase):
    """BUG 17/10: o schema da mensagem muda por papel. Ler so 'text' devolvia
    VAZIO para tudo que o assistente disse — a busca achava a linha e mostrava
    trecho vazio, o que parece 'nao encontrou' e e o oposto."""

    def test_user_tem_text_string(self):
        code, out, _ = roda("listar", "--smoke")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["exit_status"], "ok")

    def test_assistant_usa_content_lista(self):
        """trava a forma: se o host mudar, o teste avisa em vez de degradar calado."""
        txt = (AQUI / "mecanica.py").read_text(encoding="utf-8")
        self.assertIn('d.get("content")', txt,
                      "extracao de assistant por content[] sumiu")
        self.assertIn('isinstance(conteudo, list)', txt,
                      "content pode ter deixado de ser lista — reavaliar o schema")


class TesteBlocoDeTool(unittest.TestCase):
    """BUG 17/10: o bloco de tool NAO tem 'state.title'. A v1 procurava e
    devolvia vazio em 6/6 chamadas, sem erro nem aviso."""

    def test_nao_depende_de_state_title(self):
        txt = (AQUI / "mecanica.py").read_text(encoding="utf-8")
        self.assertIn("resumo_entrada", txt, "resumo do input sumiu")
        self.assertIn('bl.get("name")', txt, "o campo name do bloco tool sumiu")


class TesteDoisFormatos(unittest.TestCase):
    """MEDIDO 17/10: 'part' e o formato LEGADO (so 2 sessoes antigas); o ATUAL
    e inline, em session_message.data['content']. `partes` tem que declarar a
    fonte — devolver 0 sem dizer de onde veio e falha silenciosa."""

    def test_fonte_declarada_no_motivo(self):
        code, out, _ = roda("partes", "ses_eb5fccbabffeg57kNV0BfJx1Zl", "--max", "3")
        self.assertEqual(code, 0)
        d = json.loads(out)
        self.assertRegex(d["motivo"], r"inline|legado|nenhuma",
                         "a fonte da leitura tem que ser declarada")


class TesteFalhaFechada(unittest.TestCase):
    def test_db_ausente_nao_inventa(self):
        code, out, _ = roda("listar", db="/tmp/opencode/definitivamente-nao-existe.db")
        self.assertEqual(code, 2)
        d = json.loads(out)
        self.assertEqual(d["exit_status"], "failed")
        self.assertFalse(d["db_existe"])
        self.assertEqual(d["sessoes"], [])
        self.assertIn("falha fechada", d["motivo"])

    def test_buscar_sem_termo_falha(self):
        code, _, _ = roda("buscar")
        self.assertEqual(code, 2)


class TesteSeguranca(unittest.TestCase):
    """O heart da feature: nenhuma query pode alcancar tabela de credencial."""

    def test_nenhuma_query_nomeia_tabela_bloqueada(self):
        txt = (AQUI / "mecanica.py").read_text(encoding="utf-8")
        sys.path.insert(0, str(AQUI))
        import mecanica  # noqa: E402
        for t in mecanica.TABELAS_BLOQUEADAS:
            self.assertNotIn(t, mecanica._SQL_DAS_QUERIES,
                             f"a query nomeia tabela bloqueada: {t}")
        self.assertIn("mode=ro", txt, "o banco tem que abrir READ-ONLY")
        for arq in ("auth.json", "mcp-auth.json"):
            self.assertNotIn(f"open({arq}", txt, f"abrir {arq} seria vazao de segredo")

    def test_smoke_declara_bloqueio_ok(self):
        code, out, _ = roda("listar", "--smoke")
        self.assertEqual(code, 0)
        motivo = json.loads(out)["motivo"]
        self.assertIn("authorizer_bloqueia=ok", motivo,
                      "o autorizador tem que NEGAR de fato, nao parecer instalado")
        self.assertIn("leitura_legitima_passa=ok", motivo,
                      "allowlist que barra leitura legitima e over-blocking")
        self.assertIn("auto_gate_reprova_lixo=ok", motivo,
                      "o auto-gate tem que REPROVAR lixo; se nao reprova, nao e gate")


class TesteGateESaida(unittest.TestCase):
    def test_gate_valida_a_mesma_string_impressa(self):
        """BUG 17/10 (2o na casa): gate com ensure_ascii=True e print com False
        = gate validando OUTRA string. A variavel tem que ser a mesma."""
        txt = (AQUI / "mecanica.py").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"json\.dumps\([^)]*ensure_ascii=True", txt)), 0,
                         "ha serializacao com ensure_ascii=True; o gate passaria a "
                         "validar string diferente da impressa")


class TesteCamada2Censura(unittest.TestCase):
    """DEBITO (Aprendiz, delta H-e, 17/10): a camada 1 (nao consultar tabela de
    credencial) fecha por construcao e ele mediu que os 4 segredos reais do host
    estao 4/4 ausentes do texto das sessoes. Mas o filtro por FORMA tem de
    existir — e o que protege quando alguem COLA um token num prompt.

    Estes testes sao a prova de que a camada 2 FUNCIONA e de que NAO MATA conteudo
    legitimo. Um filtro que so aprova nao distingue 'protege' de 'nao faz nada'.
    """

    def setUp(self):
        sys.path.insert(0, str(AQUI))
        import mecanica  # noqa: E402
        self.c = mecanica.censurar

    def test_remove_token_com_forma_de_sk(self):
        tok = "sk-" + "A" * 32
        saida = self.c(f"a chave e {tok} e acabou")
        self.assertNotIn(tok, saida)
        self.assertIn("[REMOVIDO-pelo-leitor-sessao]", saida)

    def test_remove_github_e_slack(self):
        for tok in ("ghp_" + "b" * 30, "xox-MOCK-TOKEN"):
            self.assertNotIn(tok, self.c(f"usando {tok}"), tok)

    def test_remove_bearer(self):
        saida = self.c("Authorization: Bearer abcdefghij0123456789ABCDEFGHIJ")
        self.assertNotIn("abcdefghij0123456789ABCDEFGHIJ", saida)

    def test_NAO_come_conteudo_legitimo(self):
        """FALHA SILENCIOSA EQUIVALENTE: filtrar demais tambem e defeito."""
        for bom in ("sk-falso-verdadeiro",          # medido no host: string de teste
                    "task_id=ses_eb5f07f7effetbMgtGpGzZrUaq",
                    "path={{WORKSPACE}}/skills/x.md",
                    "R117", "0,446", "κ de Cohen ≥ 0,4"):
            self.assertEqual(self.c(bom), bom, f"censura comeu conteudo legitimo: {bom}")


class TesteSnapshot(unittest.TestCase):
    """DEBITO (Aprendiz, delta S-ca, 17/10): sem BEGIN a base cresce durante a
    leitura — session_message foi 1001->1022 no meio da medicao. A leitura tem
    que ter visao congelada, senao pode relatar sessao que nunca existiu."""

    def test_abrir_inicia_transacao(self):
        sys.path.insert(0, str(AQUI))
        import mecanica  # noqa: E402
        con = mecanica.abrir(pathlib.Path(
            mecanica.DB_PADRAO))
        self.assertTrue(con.in_transaction,
                        "sem BEGIN a leitura nao tem snapshot — a base cresce no meio")
        con.rollback()
        con.close()


class TesteAllowlistPositiva(unittest.TestCase):
    """CIENTISTA (17/10): `mode=ro` impede ESCRITA, nao impede LEITURA. O
    blocklist de 4 tabelas so protegia o que eu imaginei. Trocado por ALLOWLIST
    positiva + autorizador por TABELA.

    E o bug que ele achou: autorizar por COLUNA (SQLITE_READ/arg2) barra TUDO,
    porque COUNT(*) tem coluna vazia — sintoma invisivel, "parece instalado" e
    nao nega nada. Reproduzido antes de implementar.
    """

    def setUp(self):
        sys.path.insert(0, str(AQUI))
        import mecanica  # noqa: E402
        self.m = mecanica

    def test_allowlist_e_positiva(self):
        self.assertIn("session_message", self.m.TABELAS_PERMITIDAS)
        self.assertIn("session_v2", self.m.TABELAS_PERMITIDAS)
        # o que e sensivel NAO pode estar na allowlist
        for t in ("credential", "account", "kv", "permission", "session_share"):
            self.assertNotIn(t, self.m.TABELAS_PERMITIDAS)

    def test_autorizador_bloqueia_tabela_sensivel(self):
        import sqlite3  # noqa: E402
        con = self.m.abrir(pathlib.Path(self.m.DB_PADRAO))
        for t in ("credential", "account", "kv"):
            with self.assertRaises(sqlite3.DatabaseError, msg=f"{t} deveria ser barrada"):
                con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()
        con.rollback()
        con.close()

    def test_autorizer_nao_e_sobre_bloqueio(self):
        """Teste NEGATIVO: allowlist que barra o legitimo e falha, nao seguranca."""
        import sqlite3  # noqa: E402
        con = self.m.abrir(pathlib.Path(self.m.DB_PADRAO))
        n = con.execute("SELECT COUNT(*) FROM session_message").fetchone()[0]
        self.assertGreater(n, 0, "allowlist barrou a leitura legitima = over-blocking")
        con.rollback()
        con.close()

    def test_allowlist_por_coluna_barraria_tudo(self):
        """prova o bug do Cientista, para que ninguem reintroduza por coluna."""
        import sqlite3  # noqa: E402
        con = sqlite3.connect(f"file:{self.m.DB_PADRAO}?mode=ro", uri=True)
        con.set_authorizer(lambda a, a1, a2, d, s: (sqlite3.SQLITE_OK
                       if not (a == sqlite3.SQLITE_READ and a2 not in ("id", "session_id"))
                       else sqlite3.SQLITE_DENY))
        with self.assertRaises(sqlite3.DatabaseError):
            con.execute("SELECT COUNT(*) FROM session_message").fetchone()
        con.set_authorizer(None)
        con.close()


class TesteCanarioLinhagens(unittest.TestCase):
    """CIENTISTA P3: o erro silencioso grave NAO e 'parte orfa'. E COEXISTENCIA
    DE SCHEMA — `JOIN session_message x part ON message_id` devolve 0 sem erro,
    enquanto `SELECT ... FROM part` isolado devolve 1323. Nenhum dos dois mente;
    juntos produzem 'o conteudo esta em part', falso para a maioria das mensagens.
    O canario existe para o dia em que o JOIN virar >0: tem que APARECER."""

    def test_canario_no_smoke(self):
        import json as _j  # noqa: E402
        code, out, _ = roda("listar", "--smoke")
        self.assertEqual(code, 0)
        self.assertIn("canario_join_disjunto=", _j.loads(out)["motivo"])
