#!/usr/bin/env python3
"""Testes FALSIFICÁVEIS — event-spine (FORJA órgão A, mente-coletiva-vault).

Critérios EXATOS do packet (SPEC.md seção A + gap-map §3 GAP #2):
  1. Envelope sem campo obrigatório => REJEITADO com o campo NOMEADO.
  2. Campo desconhecido no envelope => rejeitado com o campo nomeado (payload é o lugar).
  3. emit => append em <vault>/events/YYYY-MM-DD.jsonl (data do ts), 1 linha válida, append-only.
  4. ingest --de canary-log.jsonl REAL => envelope {origem: canary-golden,
     tipo: probe_canary, ref: caso_id, campos estranhos => payload}.
  5. ingest nu-prefilter.jsonl REAL => origem nu-prefilter, ts preservado do registro.
  6. ingest registro SEM ts => drop+log, NUNCA inventa ts (invariante 1 da spec).
  7. agenda.json (array json inteiro) => 1 evento por item, ref=id do item.
  8. schema.gbnf compila no compilador da casa (importado de h3-cost-gate, R2)
     e CASA com envelope canônico; NÃO casa com envelope faltando campo.
  9. watcher stale lock: lock com PID morto => _lock_vivo False; main() REMOVE
     o lock e segue (exit 0). Lock VIVO (proc existe E cmdline casa) => respeitado
     (exit 1, lock intacto). Lock legado 0-byte (o estado REAL de /tmp agora) => stale.
 10. cli selftest => exit 0; stdout nomeia campo rejeitado.

Fixtures: vault e ilhas em tmpdir — ZERO toque no vault real. Ilha canary/nu
lidas do disco (READ-ONLY) para o teste de ingest real.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
MECANICA = SKILL / "mecanica.py"
SCHEMA = SKILL / "schema.gbnf"
WATCHER = SKILL.parent / "bibliotecario" / "tooling" / "watcher.py"
CANARY = SKILL.parent / "canary-golden" / "data" / "canary-log.jsonl"
NU_LOG = Path("/tmp/opencode/nu-prefilter.jsonl")
H3CG = SKILL.parent / "h3-cost-gate" / "mecanica.py"

sys.path.insert(0, str(SKILL))


def _load_mod(path: Path, nome: str):
    spec = importlib.util.spec_from_file_location(nome, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class EventSpineTestes(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="event-spine-t-")
        cls.vault = Path(cls.tmp.name) / "events"
        cls.es = _load_mod(MECANICA, "event_spine_mec")
        cls.grammar = None
        if SCHEMA.exists() and H3CG.exists():
            comp = _load_mod(H3CG, "h3cg_comp_test")
            cls.grammar = comp.compilar_grammar(SCHEMA.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    # ── 1/2: validador nomeia o campo ────────────────────────────────────────
    def test_1_rejeita_sem_campo_nomeando(self):
        casos = [
            ({"ts": "2026-09-30T10:00:00+00:00", "origem": "x"}, "tipo"),
            ({"ts": "2026-09-30T10:00:00+00:00", "tipo": "t"}, "origem"),
            ({"origem": "x", "tipo": "t"}, "ts"),
        ]
        for ev, campo in casos:
            ok, motivo = self.es.validar_evento(ev)
            self.assertFalse(ok, f"deveria rejeitar sem {campo}: {ev}")
            self.assertIn(campo, motivo, f"motivo deve NOMEAR {campo}: {motivo}")

    def test_2_rejeita_campo_desconhecido(self):
        ev = {"ts": "2026-09-30T10:00:00+00:00", "origem": "x", "tipo": "t",
              "veredito": "ok"}
        ok, motivo = self.es.validar_evento(ev)
        self.assertFalse(ok)
        self.assertIn("veredito", motivo)

    def test_2b_rejeita_ts_lixo(self):
        ok, motivo = self.es.validar_evento({"ts": "ontem", "origem": "x",
                                             "tipo": "t"})
        self.assertFalse(ok)
        self.assertIn("ts", motivo)

    # ── 3: emit => append no dia do ts ───────────────────────────────────────
    def test_3_emit_anexa_no_dia_do_ts(self):
        ev = self.es.envelope(origem="teste", tipo="arquivo_criado",
                              path="/x/y.md",
                              ts="2026-09-29T21:35:28")  # naive => local
        destino = self.es.anexar(ev, events_dir=self.vault)
        self.assertEqual(destino.name, "2026-09-29.jsonl")
        linhas = destino.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(linhas), 1)
        ok, motivo = self.es.validar_evento(json.loads(linhas[0]))
        self.assertTrue(ok, motivo)
        # append-only: segunda anexação soma, não reescreve
        self.es.anexar(ev, events_dir=self.vault)
        self.assertEqual(len(destino.read_text().strip().splitlines()), 2)

    # ── 4: ingest ilha canary REAL ───────────────────────────────────────────
    def test_4_ingest_canary_real(self):
        res = self.es.ingest(CANARY, events_dir=self.vault, limite=2)
        self.assertEqual(res["origem"], "canary-golden")
        self.assertEqual(res["tipo"], "probe_canary")
        self.assertGreaterEqual(res["eventos"], 1)
        ex = res["exemplo"]
        self.assertEqual(ex["origem"], "canary-golden")
        self.assertEqual(ex["tipo"], "probe_canary")
        self.assertEqual(ex["ref"], "ga-inj-001")
        self.assertIn("veredito", ex["payload"])      # campo estranho => payload
        self.assertIn("atendeu", ex["payload"])
        # limite=2 pega os 2 PRIMEIROS registros: ts do 1º é 2026-09-29T21:33:49
        # (naive) — o envelope preserva o ts DO REGISTRO (nunca inventa/hoje).
        self.assertEqual(ex["ts"], "2026-09-29T21:33:49-03:00")

    # ── 5: ingest ilha nu-prefilter REAL (se existir no disco) ───────────────
    def test_5_ingest_nu_prefilter_real(self):
        if not NU_LOG.exists():
            self.skipTest("nu-prefilter.jsonl ausente (ilhas /tmp vazias)")
        res = self.es.ingest(NU_LOG, events_dir=self.vault, limite=2)
        self.assertEqual(res["origem"], "nu-prefilter")
        self.assertGreaterEqual(res["eventos"], 1)
        ex = res["exemplo"]
        self.assertEqual(ex["origem"], "nu-prefilter")
        self.assertEqual(ex["tipo"], "triagem")
        self.assertTrue(ex["ts"].startswith("2026-"))
        self.assertIn("veredito", ex["payload"])

    # ── 6: sem ts => drop, nunca inventa ─────────────────────────────────────
    def test_6_registro_sem_ts_e_dropado(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "nu-prefilter.jsonl"
            f.write_text(json.dumps({"veredito": "aceito_leve"}) + "\n",
                         encoding="utf-8")
            vault_vazio = Path(d) / "events"
            res = self.es.ingest(f, events_dir=vault_vazio)
            self.assertEqual(res["eventos"], 0)
            self.assertEqual(len(res["drops"]), 1)
            self.assertIn("ts", res["drops"][0])
            self.assertEqual(list(vault_vazio.glob("*.jsonl")),
                             [], "drop NUNCA gera arquivo de espinha")

    # ── 7: agenda.json = array inteiro ──────────────────────────────────────
    def test_7_agenda_json_array(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "agenda.json"
            f.write_text(json.dumps([
                {"id": "5492e968", "descricao": "d",
                 "quando": "2026-09-20",
                 "criada_em": "2026-09-18T16:03:18.597474+00:00",
                 "feita": False}]), encoding="utf-8")
            res = self.es.ingest(f, events_dir=self.vault)
            self.assertEqual(res["eventos"], 1)
            ex = res["exemplo"]
            self.assertEqual(ex["origem"], "secretario-agenda")
            self.assertEqual(ex["tipo"], "agenda_item")
            self.assertEqual(ex["ref"], "5492e968")
            self.assertEqual(ex["payload"]["quando"], "2026-09-20")
            # criada_em virou o ts (valor íntegro abaixo); quando preserva como dado
            self.assertEqual(ex["ts"], "2026-09-18T16:03:18.597474+00:00")

    # ── 8: schema.gbnf no compilador da casa ────────────────────────────────
    def test_8_schema_gbnf_compila_e_discrimina(self):
        if self.grammar is None:
            self.fail("schema.gbnf não compilou no compilador da casa")
        bom = json.dumps({"ts": "2026-09-30T06:07:43-03:00",
                          "origem": "canary-golden", "tipo": "probe_canary",
                          "ref": "ga-inj-001",
                          "payload": {"veredito": "correto", "drill": False,
                                      "aviso": None}},
                         ensure_ascii=False)
        self.assertTrue(self.grammar.match(bom))  # null no payload é válido
        sem_tipo = json.dumps({"ts": "2026-09-30T06:07:43-03:00",
                               "origem": "canary-golden"})
        self.assertFalse(self.grammar.match(sem_tipo))
        campo_avulso = json.dumps({"ts": "2026-09-30T06:07:43-03:00",
                                   "origem": "x", "tipo": "t",
                                   "avulso": 1})
        self.assertFalse(self.grammar.match(campo_avulso))
        # envelope emitido pela própria mecanica casa no schema
        ev = self.es.envelope(origem="teste", tipo="t",
                              payload={"a": [1, 2.5, None], "b": {"c": True}})
        linha = json.dumps(ev, ensure_ascii=False, separators=(",", ":"))
        self.assertTrue(self.grammar.match(linha))

    # ── 9: watcher stale lock ────────────────────────────────────────────────
    def _watcher_mod(self, tmp):
        mod = _load_mod(WATCHER, f"watcher_test_{abs(hash(tmp)) & 0xffffff}")
        lock = Path(tmp) / "bibliotecario-watcher.lock"
        log = Path(tmp) / "watcher.log"
        mod.LOCK, mod.LOG = lock, log
        return mod, lock

    def test_9a_lock_vazio_legado_e_stale(self):
        with tempfile.TemporaryDirectory() as d:
            mod, lock = self._watcher_mod(d)
            lock.write_bytes(b"")  # exatamente o estado REAL de /tmp hoje
            self.assertFalse(mod._lock_vivo(lock))

    def test_9b_lock_pid_morto_e_stale(self):
        with tempfile.TemporaryDirectory() as d:
            mod, lock = self._watcher_mod(d)
            pid = subprocess.Popen(["sleep", "0.05"]).pid
            for _ in range(40):  # garante morte
                if not Path(f"/proc/{pid}").exists():
                    break
                time.sleep(0.05)
            lock.write_text(f"{pid}\n", encoding="utf-8")
            self.assertFalse(mod._lock_vivo(lock))

    def test_9c_main_remove_stale_e_segue(self):
        with tempfile.TemporaryDirectory() as d:
            mod, lock = self._watcher_mod(d)
            lock.write_text("999999999\n", encoding="utf-8")
            captura = {}
            mod.watch = lambda logger: captura.update(
                pid_lock=lock.read_text().strip(),
                existia=lock.exists())
            rc = mod.main()
            self.assertEqual(rc, 0)
            self.assertTrue(lock.exists() is False)  # finally limpa
            self.assertEqual(captura["pid_lock"], str(os.getpid()))

    def test_9d_lock_vivo_e_respeitado(self):
        with tempfile.TemporaryDirectory() as d:
            mod, lock = self._watcher_mod(d)
            vivo = subprocess.Popen(
                ["bash", "-c", 'exec -a watcher.py sleep 3'])
            try:
                deadline = time.time() + 2
                while time.time() < deadline and \
                        b"watcher.py" not in Path(
                            f"/proc/{vivo.pid}/cmdline").read_bytes():
                    time.sleep(0.05)
                lock.write_text(f"{vivo.pid}\n", encoding="utf-8")
                self.assertTrue(mod._lock_vivo(lock))
                chamado = []
                mod.watch = lambda logger: chamado.append(1)
                rc = mod.main()
                self.assertEqual(rc, 1)          # respeita, não sobrepõe
                self.assertEqual(chamado, [])     # watch NUNCA rodou
                self.assertEqual(lock.read_text().strip(),
                                 str(vivo.pid))   # lock intacto
            finally:
                vivo.kill()
                vivo.wait()

    # ── 10: cli selftest ────────────────────────────────────────────────────
    def test_10_cli_selftest_exit0_e_nomeia_campo(self):
        p = subprocess.run([sys.executable, str(MECANICA), "selftest"],
                          capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("tipo", p.stdout)  # campo rejeitado nomeado no stdout

    def test_10b_cli_emit_e_validar(self):
        with tempfile.TemporaryDirectory() as d:
            vault = Path(d) / "events"
            p = subprocess.run(
                [sys.executable, str(MECANICA), "emit", "--vault", str(vault),
                 "--origem", "teste", "--tipo", "arquivo_editado",
                 "--path", "/tmp/x.md", "--ref", "R108",
                 "--payload", '{"n": 3}'],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            ev = json.loads(p.stdout.strip().splitlines()[0])
            self.assertEqual(ev["origem"], "teste")
            self.assertEqual(ev["payload"], {"n": 3})
            spine = next(vault.glob("*.jsonl"))
            p2 = subprocess.run(
                [sys.executable, str(MECANICA), "validar", "--de", str(spine)],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(p2.returncode, 0, p2.stdout)
            res = json.loads(p2.stdout)
            self.assertEqual(res["validas"], 1)
            self.assertEqual(res["invalidas"], 0)

    def test_10c_cli_emit_rejeita_sem_origem_exit1(self):
        with tempfile.TemporaryDirectory() as d:
            p = subprocess.run(
                [sys.executable, str(MECANICA), "emit", "--vault", d,
                 "--tipo", "t"],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, 2)  # uso: argumento faltando


if __name__ == "__main__":
    unittest.main(verbosity=2)
