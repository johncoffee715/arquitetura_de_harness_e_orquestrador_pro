#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testes do vault-io-lock — FORJA ÓRGÃO B (SPEC §B + gap-map L64-69).

O TESTE EXATO do contrato (SPEC.md 'Teste falsificável do todo', adaptado ao órgão B):
  2 processos paralelos (bash & real) escrevendo 20 eventos cada no MESMO alvo
  => arquivo final com 40 linhas válidas, 0 corrompidas/misturadas, 0 duplicadas.
E: escrita idêntica 2x => 1 commit real (2o recebe dup:true).

Hermeticidade: TODOS os fixtures vivem em /tmp/opencode/vault-io-lock-tests — nenhuma
skill real, vault real ou agenda real é mutada pelos testes (a emenda da agenda.py é
testada numa CÓPIA da árvore dentro do fixture).
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent          # skills/vault-io-lock
sys.path.insert(0, str(SKILL))
import vault_lock as vl                                  # noqa: E402

VLOCK = SKILL / "vault_lock.py"
AGENDA_REAL = SKILL.parent / "secretario" / "tooling" / "agenda.py"
H3CG = SKILL.parent / "h3-cost-gate" / "mecanica.py"
FIX_BASE = Path("/tmp/opencode/vault-io-lock-tests")


def cli(*args, env=None):
    e = {**os.environ, **(env or {})}
    return subprocess.run([sys.executable, str(VLOCK)] + list(args),
                          capture_output=True, text=True, timeout=180, env=e)


class Base(unittest.TestCase):
    def setUp(self):
        FIX_BASE.mkdir(parents=True, exist_ok=True)
        self.dir = tempfile.mkdtemp(prefix="vlock-", dir=str(FIX_BASE))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _bash_workers(self, alvo, origens=("sessao-A", "sessao-B"), n=20):
        """2 processos bash & REAIS, cada um com n eventos no MESMO alvo."""
        procs = []
        for o in origens:
            cmd = (
                'for i in $(seq 1 %d); do %s %s evento --alvo %s '
                '"{\\"ts\\":\\"2026-09-30T20:00:00Z\\",\\"origem\\":\\"%s\\",'
                '\\"tipo\\":\\"evento\\",\\"path\\":\\"%s\\",\\"ref\\":\\"%s-$i\\"}" '
                '>/dev/null || exit 9; done'
                % (n, shlex.quote(sys.executable), shlex.quote(str(VLOCK)),
                   shlex.quote(alvo), o, alvo, o))
            procs.append(subprocess.Popen(["bash", "-c", cmd]))
        return procs


# =============================================================================
# 1. O TESTE EXATO da spec — 2 processos x 20 eventos, MESMO alvo => 40/0
# =============================================================================
class TesteEspecificacao(Base):

    def test_2_processos_20_eventos_mesmo_alvo_40_linhas_0_corrompidas(self):
        alvo = os.path.join(self.dir, "eventos.jsonl")
        procs = self._bash_workers(alvo)
        for p in procs:
            self.assertEqual(p.wait(), 0, "worker falhou (linha perdida/erro)")

        linhas = Path(alvo).read_text(encoding="utf-8").splitlines()
        validas, corrompidas, refs = 0, 0, set()
        for l in linhas:
            try:
                ev = json.loads(l)
                self.assertIsInstance(ev, dict)
                refs.add(ev["ref"])
                validas += 1
            except (ValueError, AssertionError):
                corrompidas += 1
        self.assertEqual(len(linhas), 40, "contagem final != 40")
        self.assertEqual(validas, 40, "linhas JSON válidas != 40")
        self.assertEqual(corrompidas, 0, "linhas corrompidas/misturadas != 0")
        self.assertEqual(len(refs), 40, "eventos únicos != 40 (perdidos/duplicados)")

    def test_escrita_identica_2x_1_commit_dup_true(self):
        payload = os.path.join(self.dir, "payload.txt")
        Path(payload).write_text("conteudo identico v1\n", encoding="utf-8")
        alvo = os.path.join(self.dir, "x.md")

        r1 = cli("escrever", alvo, payload)
        self.assertEqual(r1.returncode, 0, r1.stderr)
        j1 = json.loads(r1.stdout)
        self.assertEqual((j1["dup"], j1["commits"]), (False, 1), "1o commit real")

        r2 = cli("escrever", alvo, payload)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        j2 = json.loads(r2.stdout)
        self.assertEqual((j2["dup"], j2["commits"]), (True, 0), "2o => dup:true, 0 commits")

        self.assertEqual(Path(alvo).read_text(encoding="utf-8"), "conteudo identico v1\n",
                         "arquivo deve refletir exatamente 1 escrita")
        ledger = json.loads(json.dumps([]))  # noqa: F841 — leitura abaixo
        linhas_ledger = vl.ledger_de(alvo)
        self.assertTrue(os.path.isfile(linhas_ledger), "ledger da decisão deve existir")
        acoes = [json.loads(l)["acao"]
                 for l in Path(linhas_ledger).read_text(encoding="utf-8").splitlines()]
        self.assertEqual(acoes.count("commit"), 1, "exatamente 1 commit real no ledger")
        self.assertEqual(acoes.count("dedupe"), 1, "a deduplicação fica LOGADA")


# =============================================================================
# 2. Lock POR ALVO — alvos distintos paralelizam; leitura sempre livre
# =============================================================================
class TesteLockPorAlvo(Base):

    def test_lockfiles_distintos_por_alvo(self):
        a1 = os.path.join(self.dir, "t1.json")
        a2 = os.path.join(self.dir, "t2.json")
        self.assertNotEqual(vl.lockfile_de(a1), vl.lockfile_de(a2),
                            "alvos distintos => locks distintos (sha1 do path)")
        # 2 processos simultâneos em alvos DIFERENTES: ambos completam
        payload = os.path.join(self.dir, "p.txt")
        Path(payload).write_text("x", encoding="utf-8")
        ps = [subprocess.Popen([sys.executable, str(VLOCK), "escrever", a, payload])
              for a in (a1, a2)]
        for p in ps:
            self.assertEqual(p.wait(), 0)
        for a in (a1, a2):
            self.assertEqual(Path(a).read_text(encoding="utf-8"), "x")
        # lock POR ALVO criado no lockroot (dir do alvo => .locks/)
        locks = list(Path(vl.lockroot_de(a1)).glob("*.lock"))
        self.assertGreaterEqual(len(locks), 2, "um .lock por alvo")

    def test_lockroot_do_vault_por_ancestral(self):
        vault = os.path.join(self.dir, "cerebro com IA")
        alvo = os.path.join(vault, "events", "2026-09-30.jsonl")
        self.assertEqual(vl.lockroot_de(alvo), os.path.join(vault, ".locks"),
                         "alvo dentro do vault => <vault>/.locks (SPEC §B)")

    def test_leitura_livre_nunca_adquire_lock(self):
        alvo = os.path.join(self.dir, "livre.txt")
        Path(alvo).write_text("antes", encoding="utf-8")
        src = ("import sys; sys.path.insert(0, %r); import vault_lock as vl, time\n"
               "with vl.escrita_trancada(%r):\n"
               "    time.sleep(1.2)\n" % (str(SKILL), alvo))
        p = subprocess.Popen([sys.executable, "-c", src])
        import time
        time.sleep(0.4)  # escritor segurando o lock do alvo
        # LEITURA concorrente NÃO pode bloquear (SPEC §B: leitura sempre livre)
        t0 = time.time()
        self.assertEqual(Path(alvo).read_text(encoding="utf-8"), "antes")
        self.assertLess(time.time() - t0, 0.5, "leitura travou atrás do lock de escrita")
        p.wait()


# =============================================================================
# 3. Run-id two-phase — nunca arquivo meio-escrito
# =============================================================================
class TesteTwoPhase(Base):

    def test_abort_nunca_toca_no_alvo(self):
        alvo = os.path.join(self.dir, "alvo.md")
        Path(alvo).write_bytes(b"ANTES")
        run = vl.declarar(alvo, b"NOVO PARCIAL")
        res = vl.abortar(run)
        self.assertEqual(res["acao"], "abort")
        self.assertEqual(Path(alvo).read_bytes(), b"ANTES", "abort => alvo intacto")
        self.assertFalse(os.path.exists(run["tmp"]), "tmp removido no abort")

    def test_commit_substitui_atomicamente(self):
        alvo = os.path.join(self.dir, "alvo.md")
        Path(alvo).write_bytes(b"ANTES")
        run = vl.declarar(alvo, b"DEPOIS")
        res = vl.commitir(run)
        self.assertEqual((res["dup"], res["commits"]), (False, 1))
        self.assertEqual(Path(alvo).read_bytes(), b"DEPOIS")
        self.assertFalse(os.path.exists(run["tmp"]))

    def test_sweep_tmps_orfaos_de_crash(self):
        alvo = os.path.join(self.dir, "alvo.md")
        Path(alvo).write_bytes(b"ATUAL")
        run = vl.declarar(alvo, b"MORTO NO MEIO")          # crash simulado abaixo
        marker = Path(vl.runs_dir_de(alvo)) / (run["run_id"] + ".json")
        m = json.loads(marker.read_text(encoding="utf-8"))
        m["pid"] = 999999999                                # pid morto: processo morreu
        marker.write_text(json.dumps(m), encoding="utf-8")
        with vl.escrita_trancada(alvo):                      # aquisição dispara o sweep
            pass
        self.assertFalse(os.path.exists(run["tmp"]),
                         "tmp de run morto varrido (crash recovery)")
        self.assertEqual(Path(alvo).read_bytes(), b"ATUAL", "alvo nunca meio-escrito")

    def test_reentrancia_mesma_thread_sem_deadlock(self):
        alvo = os.path.join(self.dir, "alvo.md")
        ok = []

        def go():
            with vl.escrita_trancada(alvo):
                with vl.escrita_trancada(alvo):          # re-entrar: EWOULDBLOCK se bugado
                    vl.escrever_bytes(alvo, b"ok")
                    ok.append(True)
        t = threading.Thread(target=go)
        t.start()
        t.join(10)
        self.assertFalse(t.is_alive(), "deadlock no flock re-entrante")
        self.assertEqual(ok, [True])
        self.assertEqual(Path(alvo).read_bytes(), b"ok")


# =============================================================================
# 4. evento — dedupe por linha + event-spine duck-typed
# =============================================================================
class TesteEvento(Base):

    def test_evento_dedupe_mesma_linha_2x(self):
        alvo = os.path.join(self.dir, "espinha.jsonl")
        ev = json.dumps({"ts": "2026-09-30T20:00:00Z", "origem": "s", "tipo": "t"})
        r1 = cli("evento", ev, "--alvo", alvo)
        r2 = cli("evento", ev, "--alvo", alvo)
        j1, j2 = json.loads(r1.stdout), json.loads(r2.stdout)
        self.assertEqual((j1["dup"], j1["anexos"], j1["linhas"]), (False, 1, 1))
        self.assertEqual((j2["dup"], j2["anexos"], j2["linhas"]), (True, 0, 1),
                         "mesma linha 2x => 1 anexo real, 2o dup:true")
        self.assertEqual(len(Path(alvo).read_text().splitlines()), 1)

    def test_spine_ausente_fallback_local(self):
        # event-spine NAO existe no cluster (gap-map §3.2) => rota fallback_local
        r = cli("evento",
                json.dumps({"ts": "T", "origem": "o", "tipo": "t"}),
                "--alvo", os.path.join(self.dir, "e.jsonl"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["rota"], "fallback_local")

    def test_spine_duck_typed_delega_quando_existe(self):
        stub = Path(self.dir) / "spine_stub.py"
        lado = Path(self.dir) / "lado_stub.txt"
        stub.write_text(
            "def emitir_evento(ev):\n"
            "    open(%r, 'a').write(ev['tipo'] + chr(10))\n"
            "    return 1\n" % str(lado), encoding="utf-8")
        alvo = Path(self.dir) / "nao_usado.jsonl"
        r = cli("evento", json.dumps({"ts": "T", "origem": "o", "tipo": "spine_vivo"}),
                "--alvo", str(alvo), env={"VAULT_SPINE": str(stub)})
        j = json.loads(r.stdout)
        # alvo EXPLICITO => juridisção do órgão B (rota local), spine ignorado
        self.assertEqual(j["rota"], "fallback_local")
        self.assertTrue(alvo.exists())

        # SEM --alvo => delega ao spine (duck-typed), e o stub registrou o evento
        r2 = cli("evento", json.dumps({"ts": "T", "origem": "o", "tipo": "spine_vivo"}),
                 env={"VAULT_SPINE": str(stub), "VAULT_ROOT": self.dir})
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertEqual(json.loads(r2.stdout)["rota"], "event_spine")
        self.assertIn("spine_vivo", lado.read_text(encoding="utf-8"))

    def test_evento_envelope_minimo_fail_closed(self):
        r = cli("evento", '{"tipo":"sem_ts_nem_origem"}', "--alvo",
                os.path.join(self.dir, "e.jsonl"))
        self.assertEqual(r.returncode, 2, "envelope mínimo violado => fail-closed exit 2")
        j = json.loads(r.stdout)
        self.assertEqual(j["exit_status"], "failed")
        r2 = cli("evento", "nao sou json", "--alvo", os.path.join(self.dir, "e.jsonl"))
        self.assertEqual(r2.returncode, 2)
        self.assertEqual(json.loads(r2.stdout)["exit_status"], "failed")


# =============================================================================
# 5. Emenda cirúrgica da agenda.py — lost-update L66-69 morto
# =============================================================================
@unittest.skipUnless(AGENDA_REAL.is_file(), "secretario/tooling/agenda.py não encontrado")
class TesteEmendaAgenda(Base):

    def _fixture(self, com_vault_lock=True):
        fx = Path(self.dir) / "skills"
        (fx / "secretario" / "tooling").mkdir(parents=True)
        if com_vault_lock:
            (fx / "vault-io-lock").mkdir(parents=True)
            shutil.copy(VLOCK, fx / "vault-io-lock" / "vault_lock.py")
        ag = fx / "secretario" / "tooling" / "agenda.py"
        shutil.copy(AGENDA_REAL, ag)
        return str(ag)

    def test_2_processos_add_lost_update_morto(self):
        ag = self._fixture()
        # 2 processos REAIS paralelos, 3 adds cada => 6 itens (antes: lost-update)
        ps = [subprocess.Popen([sys.executable, ag, "add",
                                "item %s-%d" % (o, i), "--em", "hoje"])
              for o in ("A", "B") for i in range(3)]
        for p in ps:
            self.assertEqual(p.wait(), 0)
        data = json.loads(Path(ag).parent.joinpath("data", "agenda.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(len(data), 6, "lost-update morto: 6 adds => 6 itens")
        self.assertEqual(len({i["id"] for i in data}), 6)

    def test_add_e_done_concorrentes_ambos_persistem(self):
        ag = self._fixture()
        data_dir = Path(ag).parent / "data"
        r = subprocess.run([sys.executable, ag, "add", "a marcar", "--em", "hoje"],
                           capture_output=True, text=True)
        item_id = json.loads(r.stdout)["item"]["id"]
        ps = [subprocess.Popen([sys.executable, ag, "add", "concorrente", "--em", "hoje"]),
              subprocess.Popen([sys.executable, ag, "done", item_id])]
        for p in ps:
            self.assertEqual(p.wait(), 0)
        data = json.loads((data_dir / "agenda.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data), 2, "add + done concorrentes: ambos persistem")
        self.assertTrue(next(i for i in data if i["id"] == item_id)["feita"])

    def test_fallback_in_process_sem_vault_lock(self):
        ag = self._fixture(com_vault_lock=False)   # skill ausente => compat in-process
        script = (
            "import sys, threading, json\n"
            "sys.path.insert(0, %r)\n"
            "import importlib.util as iu\n"
            "spec = iu.spec_from_file_location('agenda_fb', %r)\n"
            "mod = iu.module_from_spec(spec); spec.loader.exec_module(mod)\n"
            "ts = [threading.Thread(target=lambda: mod.cmd_add('fb-%%d' %% i, 'hoje'))\n"
            "      for i in range(2)]\n"
            "[t.start() for t in ts]; [t.join() for t in ts]\n"
            "print(json.dumps(mod._carregar()))\n"
            % (str(Path(ag).parent.parent.parent), ag))
        r = subprocess.run([sys.executable, "-c", script],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        itens = json.loads(r.stdout)
        self.assertEqual(len(itens), 2, "fallback in-process serializa threads")


# =============================================================================
# 6. Auto-gate — toda saída do CLI casa com schema.gbnf (compilador R2 importado)
# =============================================================================
@unittest.skipUnless(H3CG.is_file(), "compilador R2 (h3-cost-gate) não encontrado")
class TesteAutoGate(Base):

    def _grammar(self):
        import importlib.util as iu
        spec = iu.spec_from_file_location("h3cg_teste", str(H3CG))
        mod = iu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.compilar_grammar((SKILL / "schema.gbnf").read_text(encoding="utf-8"))

    def test_toda_saida_cli_casa_com_o_gbnf(self):
        g = self._grammar()
        payload = os.path.join(self.dir, "p.txt")
        Path(payload).write_text("z", encoding="utf-8")
        alvo = os.path.join(self.dir, "z.md")
        for r in (cli("escrever", alvo, payload),
                  cli("escrever", alvo, payload),                       # dup:true
                  cli("evento", json.dumps({"ts": "T", "origem": "o", "tipo": "t"}),
                      "--alvo", os.path.join(self.dir, "e.jsonl")),
                  cli("evento", "lixo", "--alvo", os.path.join(self.dir, "e.jsonl")),
                  cli("escrever", os.path.join(self.dir, "nao_existe", "p.txt"),
                      os.path.join(self.dir, "sumiu.txt"))):            # erro operacional
            self.assertTrue(r.stdout.strip(), "saída vazia")
            self.assertTrue(g.match(r.stdout.strip()),
                            "saída fora do schema.gbnf: %r" % r.stdout[:200])

    def test_exit_codes_do_contrato(self):
        ok = cli("evento", json.dumps({"ts": "T", "origem": "o", "tipo": "t"}),
                 "--alvo", os.path.join(self.dir, "e.jsonl"))
        self.assertEqual(ok.returncode, 0)
        uso = cli("evento", "lixo", "--alvo", os.path.join(self.dir, "e.jsonl"))
        self.assertEqual(uso.returncode, 2, "entrada inválida => exit 2")
        self.assertEqual(json.loads(uso.stdout)["exit_status"], "failed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
