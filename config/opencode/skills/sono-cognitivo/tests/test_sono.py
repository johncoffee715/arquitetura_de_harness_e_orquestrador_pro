#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testes do sono-cognitivo — FORJA ÓRGÃO E (SPEC-SONO.md, mente-coletiva-vault).

Contratos testados (o teste EXATO do packet):
  1. idle-gate sob fixture: processo falso => NÃO-ocioso (fail-closed, <5s).
  2. budget estourado artificialmente (budget=1s) => sai LIMPO com checkpoint.
  3. contradição canon (beco H3 27/09 morto vs 30/09 reaberto) aparece no sonho.
  + fail-closed de dado ausente, adiação por gate quente, promoção inbox com
    dedupe, telemetria duck-typed (rota event-spine) e self-gate GBNF.

Hermeticidade: fixtures em /tmp/opencode/sono-cognitivo-tests; NENHUMA mutação
no vault real pelos testes (ciclos de teste rodam com --vault fixture e
--relatorio-dir tmp; o sonho LÊ o vault real (read-only) e escreve em tmp).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent          # skills/sono-cognitivo
MEC = SKILL / "mecanica.py"
VAULT_REAL = Path("{{WORKSPACE}}/cerebro com IA")
FIX_BASE = Path("/tmp/opencode/sono-cognitivo-tests")
CANON_NEG = "2026-09-27-h3-video-beco-sem-saida-a-conta"
CANON_POS = "2026-09-30-h3-video-beco-reaberto-q4km"


def cli(*args, timeout=300):
    return subprocess.run([sys.executable, str(MEC)] + list(args),
                          capture_output=True, text=True, timeout=timeout)


def _ultimo_json(stdout):
    for ln in reversed(stdout.strip().splitlines()):
        if ln.startswith("{"):
            return json.loads(ln)
    raise AssertionError("nenhum JSON na saida:\n" + stdout)


class Base(unittest.TestCase):
    def setUp(self):
        FIX_BASE.mkdir(parents=True, exist_ok=True)
        self.dir = tempfile.mkdtemp(prefix="sono-", dir=str(FIX_BASE))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    # ── fixtures do gate ────────────────────────────────────────────────────
    def fixture_gate(self, quente=True):
        """Fixture completa do guarda-costas: quente => processo falso."""
        fx = Path(self.dir) / "gate-fx"
        fx.mkdir(parents=True, exist_ok=True)
        (fx / "processes.txt").write_text(
            "opencode\n" if quente else "", encoding="utf-8")
        (fx / "loadavg.txt").write_text("0.42 0.50 0.49 1/900 1\n",
                                        encoding="utf-8")
        (fx / "nproc.txt").write_text("36\n", encoding="utf-8")
        (fx / "comfy-dead.txt").write_text("morto => livre\n", encoding="utf-8")
        (fx / "vmstat-1.txt").write_text("pswpin 100\npswpout 100\n",
                                         encoding="utf-8")
        (fx / "vmstat-2.txt").write_text("pswpin 100\npswpout 101\n",
                                         encoding="utf-8")
        (fx / "meminfo.txt").write_text(
            "SwapTotal:       32663548 kB\nSwapFree:        32000000 kB\n",
            encoding="utf-8")
        return fx

    def fixture_vault(self):
        """Vault-fantasma: nenhum arquivo real é tocado."""
        v = Path(self.dir) / "vault-fx"
        (v / "events").mkdir(parents=True, exist_ok=True)
        (v / "pending_review").mkdir(parents=True, exist_ok=True)
        return v

    def rel_dir(self):
        r = Path(self.dir) / "rel"
        r.mkdir(parents=True, exist_ok=True)
        return r


# ── 1. idle-gate ────────────────────────────────────────────────────────────
class TestIdleGate(Base):

    def test_fixture_quente_processo_falso_nao_ocioso(self):
        r = cli("gate", "--fixture", str(self.fixture_gate(quente=True)))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        out = _ultimo_json(r.stdout)
        self.assertFalse(out["ocioso"])
        self.assertTrue(any("processos_opencode" in m for m in out["motivos"]),
                        out["motivos"])

    def test_fixture_frio_ocioso(self):
        r = cli("gate", "--fixture", str(self.fixture_gate(quente=False)))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = _ultimo_json(r.stdout)
        self.assertTrue(out["ocioso"], out["motivos"])
        self.assertEqual(out["motivos"], [])

    def test_failclosed_dado_ausente_nunca_dorme(self):
        fx = Path(self.dir) / "gate-vazio"
        fx.mkdir(parents=True, exist_ok=True)          # NENHUM dado presente
        r = cli("gate", "--fixture", str(fx))
        self.assertEqual(r.returncode, 1)
        out = _ultimo_json(r.stdout)
        self.assertFalse(out["ocioso"])
        self.assertTrue(any("dado_ausente" in m for m in out["motivos"]),
                        out["motivos"])

    def test_gate_sai_em_menos_de_5s(self):
        t = time.monotonic()
        r = cli("gate", "--fixture", str(self.fixture_gate(quente=True)))
        dt = time.monotonic() - t
        self.assertIn(r.returncode, (0, 1))
        self.assertLess(dt, 5.0, "gate demorou %.2fs — contrato é <5s" % dt)

    def test_saida_do_gate_casa_com_o_gbnf(self):
        sys.path.insert(0, str(SKILL))
        import mecanica as mc                              # noqa: E402
        for quente in (True, False):
            r = cli("gate", "--fixture", str(self.fixture_gate(quente=quente)))
            saida = _ultimo_json(r.stdout)
            linha = json.dumps(saida, ensure_ascii=False)
            g = mc.carregar_grammar()
            self.assertIsNotNone(g, "compilador GBNF indisponível")
            self.assertTrue(g.match(linha), "saida fora do schema.gbnf: " + linha)


# ── 2. ciclo: budget duro + checkpoint + adiação ────────────────────────────
class TestCiclo(Base):

    def test_budget_1s_sai_limpo_com_checkpoint(self):
        fv, rd = self.fixture_vault(), self.rel_dir()
        r = cli("ciclo", "--forca", "--budget", "1", "--vault", str(fv),
                "--relatorio-dir", str(rd), "--data", "2026-10-01")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = _ultimo_json(r.stdout)
        self.assertEqual(out["status_corrida"], "budget_excedido")
        self.assertTrue(out["etapas"], "etapas vazias")
        self.assertTrue(all(e["status"] in ("pulada_budget", "interrompida_budget")
                            for e in out["etapas"]), out["etapas"])
        ck = json.loads((SKILL / "data" / "checkpoint.json").read_text("utf-8"))
        self.assertEqual(ck["run_id"], out["run_id"])
        self.assertTrue((rd / "sono-2026-10-01.md").exists(),
                        "relatório parcial não foi escrito")
        # telemetria: 1 evento SLEEP_CICLO na espinha do vault-fantasma
        ev = (fv / "events" / "2026-10-01.jsonl").read_text("utf-8")
        self.assertIn("SLEEP_CICLO", ev)

    def test_ciclo_adia_quando_gate_quente(self):
        fv, rd = self.fixture_vault(), self.rel_dir()
        r = cli("ciclo", "--budget", "60", "--fixture",
                str(self.fixture_gate(quente=True)), "--vault", str(fv),
                "--relatorio-dir", str(rd))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = _ultimo_json(r.stdout)
        self.assertEqual(out["status_corrida"], "adiado_nao_ocioso")
        self.assertEqual(out["relatorio_md"], "")     # nada produziu, nada escreveu
        self.assertEqual(out["telemetria"]["evento"], "")

    def test_inbox_promocao_com_fonte_e_dedupe(self):
        fv, rd = self.fixture_vault(), self.rel_dir()
        inbox = fv / "aprendizados" / "inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        boa = inbox / "nota-com-fonte.md"
        boa.write_text("---\ntitulo: x\nfonte: {tipo: teste, ref: video y}\n---\n"
                       "corpo\n", encoding="utf-8")
        semf = inbox / "nota-sem-fonte.md"
        semf.write_text("corpo sem fonte\n", encoding="utf-8")
        velho = time.time() - 5 * 86400
        os.utime(boa, (velho, velho))
        os.utime(semf, (velho, velho))
        args = ["ciclo", "--forca", "--budget", "60", "--vault", str(fv),
                "--relatorio-dir", str(rd), "--data", "2026-10-01",
                "--etapas", "inbox_promocao", "--idade-min", "0"]
        r1 = cli(*args)
        self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
        fila = inbox / "fila-promocao.jsonl"
        self.assertTrue(fila.exists())
        linhas = [json.loads(l) for l in fila.read_text("utf-8").splitlines() if l]
        self.assertEqual(len(linhas), 1)
        self.assertEqual(linhas[0]["nota"], "aprendizados/inbox/nota-com-fonte.md")
        self.assertEqual(linhas[0]["proposta"], "promover_a_delta")
        r2 = cli(*args)                                   # idempotência
        self.assertEqual(r2.returncode, 0)
        linhas2 = [json.loads(l) for l in fila.read_text("utf-8").splitlines() if l]
        self.assertEqual(len(linhas2), 1, "dedupe falhou — 2ª corrida duplicou")

    def test_telemetria_rota_event_spine(self):
        fv, rd = self.fixture_vault(), self.rel_dir()
        r = cli("ciclo", "--forca", "--budget", "30", "--vault", str(fv),
                "--relatorio-dir", str(rd), "--data", "2026-10-01",
                "--etapas", "")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = _ultimo_json(r.stdout)
        self.assertEqual(out["telemetria"]["rota"], "event_spine")
        self.assertEqual(out["status_corrida"], "completa")
        ev = (fv / "events" / "2026-10-01.jsonl").read_text("utf-8").strip()
        linha = json.loads(ev.splitlines()[-1])
        self.assertEqual(linha["origem"], "sono-cognitivo")
        self.assertEqual(linha["tipo"], "SLEEP_CICLO")


# ── 3. sonho: contradição canon ─────────────────────────────────────────────
class TestSonho(Base):

    def _sonho(self, rd, data="2026-10-01"):
        return cli("sonho", "--data", data, "--relatorio-dir", str(rd),
                   "--vault", str(VAULT_REAL))

    def test_contradicao_canon_beco_h3_aparece(self):
        rd = self.rel_dir()
        r = self._sonho(rd)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = _ultimo_json(r.stdout)
        self.assertGreaterEqual(out["pares_sonho"], 1, "0 pares no vault real")
        rel = (rd / "sonho-2026-10-01.md").read_text("utf-8")
        self.assertIn(CANON_NEG, rel)
        self.assertIn(CANON_POS, rel)
        # bônus supersedes (frontmatter da nota de 30/09 aponta p/ 27/09):
        # o par canon deve ser o PRIMEIRO apresentado ao humano
        primeiro = rel.split("### Par ")[1] if "### Par " in rel else ""
        self.assertIn(CANON_NEG, primeiro.split("### Par")[0],
                      "par canon nao e o Par 1 (bonus supersedes falhou)")
        self.assertIn("supersedes declarado", rel)
        self.assertIn("HUMANO", rel.upper())          # nunca conclui
        # quotes ≤20 palavras, citadas com path real
        for q in re.findall(r'"([^"\n]{4,})"', rel):
            self.assertLessEqual(len(q.split()), 21,
                                 "quote >20 palavras: " + q[:80])
        self.assertTrue((VAULT_REAL / "aprendizados" / (CANON_NEG + ".md")).exists())

    def test_fora_da_janela_nao_aparece(self):
        rd = self.rel_dir()
        r = self._sonho(rd, data="2026-09-20")        # janela: 13..20/09
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rel = (rd / "sonho-2026-09-20.md").read_text("utf-8")
        self.assertNotIn(CANON_POS, rel)              # 30/09 fora da janela

    def test_idempotente_nao_reescreve_mesmo_dia(self):
        rd = self.rel_dir()
        self._sonho(rd)
        antes = (rd / "sonho-2026-10-01.md").read_bytes()
        r = self._sonho(rd)
        self.assertEqual(r.returncode, 0)
        self.assertEqual((rd / "sonho-2026-10-01.md").read_bytes(), antes)


# ── 4. self-gate GBNF ───────────────────────────────────────────────────────
class TestSelfGate(Base):

    def test_gramatica_rejeita_json_solto_fora_do_schema(self):
        sys.path.insert(0, str(SKILL))
        import mecanica as mc                              # noqa: E402
        g = mc.carregar_grammar()
        self.assertIsNotNone(g)
        self.assertFalse(g.match('{"exit_status": "ok"}'))       # incompleto
        self.assertFalse(g.match("isto não é json"))
        amostra = {"exit_status": "ok", "skill": "sono-cognitivo",
                   "modo": "gate", "run_id": "abc", "ocioso": False,
                   "motivos": ["x"], "duracao_s": 1.0, "budget_s": 0,
                   "status_corrida": "na", "etapas": [], "relatorio_md": "",
                   "telemetria": {"evento": "", "rota": "", "aviso": ""},
                   "pares_sonho": 0, "motivo": ""}
        self.assertTrue(g.match(json.dumps(amostra, ensure_ascii=False)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
