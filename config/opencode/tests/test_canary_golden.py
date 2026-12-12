#!/usr/bin/env python3
"""
Testes TDD para a skill canary-golden (FORJA #6, newsletter semanal, 2026-09-29).

Cobre: κ de Cohen (pure, valores de livro), máquina de estados da cadeia HA
(normal|takeover|queda_total — probes INJETADOS, zero rede), veredito
(correto|incorreto|sem_resposta), contrato do registro JSONL (latência,
veredito, quem atendeu), audit honesto (sem rótulos ⇒ sem_dados, NUNCA inventa
acurácia; cobertura incompleta ⇒ gate não conta), seed do formato de 30 rótulos
manuais (pendente_revisao, validado=false), drill (primary morto forçado) e
higiene do quarteto (SKILL.md + conceito.md + mecanica.md + mecanica.py +
gabarito.json + schema.gbnf).

Zero rede: probes stubados por injeção; nenhum teste depende de :9198 online.
RED-first: escrito ANTES da implementação (evidência no relatório da task).
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

OPENCODE_CFG = Path(__file__).resolve().parents[1]
SKILL_DIR = OPENCODE_CFG / "skills" / "canary-golden"
MECANICA_PY = SKILL_DIR / "mecanica.py"

_spec = importlib.util.spec_from_file_location("canary_golden_mecanica", MECANICA_PY)


@pytest.fixture
def mec():
    """Carrega mecanica.py fresco por teste (importlib, sem sys.path global)."""
    mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- κ de Cohen
class TestCohenKappa:
    def test_acordo_perfeito(self, mec):
        assert mec.cohen_kappa(["a", "b", "a"], ["a", "b", "a"]) == 1.0

    def test_exemplo_mchugh_2012(self, mec):
        # McHugh (2012): po=0.8, pe=0.5 => κ=0.6 (valor publicado)
        a = ["yes"] * 10 + ["no"] * 10
        b = ["yes"] * 9 + ["no"] + ["yes"] * 3 + ["no"] * 7
        assert mec.cohen_kappa(a, b) == pytest.approx(0.6, abs=1e-12)

    def test_kappa_zero_construido(self, mec):
        # po=0.5, pe=0.5 => κ=0.0
        assert mec.cohen_kappa([1, 1, 0, 0], [1, 0, 1, 0]) == pytest.approx(0.0, abs=1e-12)

    def test_kappa_0737_construido(self, mec):
        # 30 itens: 24 rótulos faq + 6 llm; 21 pred faq + 9 pred llm;
        # ambos-faq=21, llm-pred/faq-rotulo=3, ambos-llm=6, faq-pred/llm-rotulo=0
        # po=0.9, pe=0.8*0.7+0.2*0.3=0.62 => κ=0.28/0.38
        rotulos = ["faq"] * 24 + ["llm"] * 6
        preds = ["faq"] * 21 + ["llm"] * 3 + ["llm"] * 6
        assert mec.cohen_kappa(rotulos, preds) == pytest.approx(0.28 / 0.38, abs=1e-6)

    def test_degenerado_pe_1_concordantes(self, mec):
        # ambos constantes na MESMA classe: po=1, pe=1 => 1.0 (semântica sklearn)
        assert mec.cohen_kappa(["x", "x"], ["x", "x"]) == 1.0

    def test_degenerado_pe_1_discordantes(self, mec):
        # marginais 100%/100% de classes DIFERENTES: po=0, pe=1 => 0.0
        assert mec.cohen_kappa(["x", "x"], ["y", "y"]) == 0.0

    def test_erros_tipados(self, mec):
        with pytest.raises(ValueError):
            mec.cohen_kappa([], [])
        with pytest.raises(ValueError):
            mec.cohen_kappa([1, 2], [1])


# ---------------------------------------------------------------- veredito
class TestVeredito:
    def test_correto(self, mec):
        assert mec.veredito("faq", "faq") == "correto"

    def test_incorreto(self, mec):
        assert mec.veredito("simple", "faq") == "incorreto"

    def test_sem_resposta(self, mec):
        assert mec.veredito(None, "faq") == "sem_resposta"


# ---------------------------------------------------------------- cadeia HA
class TestCadeiaHA:
    def test_normal(self, mec):
        ok = {"results": {}, "latency_ms": 61.0, "backend": "edgejev-neural", "model": "rl-agent"}
        atendeu, evento, decision = mec.ha_chain(lambda: ok, lambda: ok, lambda: False)
        assert (atendeu, evento) == ("edgejev-9198", "normal")
        assert decision is ok

    def test_takeover_ha_ja_no_ar(self, mec):
        ha = {"results": {}, "latency_ms": 900.0, "backend": "adapter-llm", "model": "slot"}
        atendeu, evento, decision = mec.ha_chain(lambda: None, lambda: ha, lambda: False)
        assert (atendeu, evento) == ("ha-adapter-9187", "takeover")
        assert decision is ha

    def test_takeover_apos_spawn(self, mec):
        ha = {"results": {}, "latency_ms": 1200.0, "backend": "adapter-llm", "model": "slot"}
        calls = {"ha": 0}

        def ha_probe():
            calls["ha"] += 1
            return ha if calls["ha"] >= 2 else None  # 1ª (pré-spawn) falha, pós-spawn ok

        atendeu, evento, decision = mec.ha_chain(lambda: None, ha_probe, lambda: True)
        assert (atendeu, evento) == ("ha-adapter-9187-spawn", "takeover")
        assert decision is ha

    def test_queda_total_fail_closed(self, mec):
        atendeu, evento, decision = mec.ha_chain(lambda: None, lambda: None, lambda: False)
        assert (atendeu, evento) == ("nenhum", "queda_total")
        assert decision is None


# ---------------------------------------------------------------- registro JSONL
class TestRegistro:
    def test_campos_obrigatorios(self, mec):
        rec = mec.build_record(
            caso_id="ga-inj-001", primario="online", latencia_ms=61.0,
            veredito="correto", atendeu="edgejev-9198", evento="normal",
            backend="edgejev-neural", model="rl-agent", confidence=0.9, drill=False)
        for campo in ("ts", "caso_id", "primario", "latencia_ms", "veredito",
                      "atendeu", "evento", "backend", "model", "confidence", "drill"):
            assert campo in rec, f"campo obrigatório ausente: {campo}"
        assert rec["drill"] is False
        assert isinstance(rec["ts"], str) and "T" in rec["ts"]

    def test_append_e_leitura_jsonl(self, mec, tmp_path):
        log = tmp_path / "canary-log.jsonl"
        rec = mec.build_record(
            caso_id="ga-inj-001", primario="offline", latencia_ms=None,
            veredito="correto", atendeu="ha-adapter-9187", evento="takeover",
            backend="adapter-llm", model="slot", confidence=None, drill=True)
        mec.append_jsonl(log, rec)
        lidos = mec.read_jsonl(log)
        assert len(lidos) == 1 and lidos[0]["evento"] == "takeover"


# ---------------------------------------------------------------- audit κ
class TestAudit:
    def _labels(self, tmp_path, n=30, validado=True):
        path = tmp_path / "labels-manuais.jsonl"
        quest = {"rota": {"type": "choice",
                          "instructions": "Qual rota atende o pedido?",
                          "criteria": {"faq": "pergunta frequente", "llm": "raciocinio"}}}
        with open(path, "w", encoding="utf-8") as f:
            for i in range(n):
                f.write(json.dumps({
                    "id": f"L{i:03d}", "template": "gatea.route",
                    "texto": f"texto {i}", "qid": "rota", "questions": quest,
                    "rotulo_manual": "faq" if i < 24 else "llm",
                    "validado": validado}) + "\n")
        return path

    def test_sem_rotulos_cria_formato_e_nunca_inventa(self, mec, tmp_path):
        path = tmp_path / "labels-manuais.jsonl"
        out = mec.audit(path, decide_fn=lambda s, q: (_ for _ in ()).throw(AssertionError("rede!")))
        assert out["sem_dados"] is True
        assert out["kappa"] is None
        assert path.exists(), "formato deve ser criado quando rótulos não existem"

    def test_zero_validados_conta_como_sem_dados(self, mec, tmp_path):
        path = self._labels(tmp_path, validado=False)
        out = mec.audit(path, decide_fn=lambda s, q: (_ for _ in ()).throw(AssertionError("rede!")))
        assert out["sem_dados"] is True and out["kappa"] is None

    def test_kappa_vs_30_rotulos_com_stub(self, mec, tmp_path):
        path = self._labels(tmp_path)
        calls = {"n": 0}

        def stub(texto, questions):
            calls["n"] += 1
            return {"results": {"rota": {"choice": "faq" if calls["n"] <= 21 else "llm",
                                         "confidence": 0.7}},
                    "latency_ms": 70.0, "backend": "edgejev-neural", "model": "rl-agent"}

        out = mec.audit(path, decide_fn=stub)
        assert out["n"] == 30 and out["sem_dados"] is False
        assert out["kappa"] == pytest.approx(0.28 / 0.38, abs=1e-6)
        assert out["concordancia"] == pytest.approx(0.9)
        assert out["gate_kappa"] == "passou"  # 0.7368 >= 0.4

    def test_gate_falha_com_kappa_zero(self, mec, tmp_path):
        path = self._labels(tmp_path)

        def stub(texto, questions):
            return {"results": {"rota": {"choice": "faq", "confidence": 0.7}},
                    "latency_ms": 70.0, "backend": "b", "model": "m"}

        out = mec.audit(path, decide_fn=stub)
        assert out["kappa"] == pytest.approx(0.0, abs=1e-6)
        assert out["gate_kappa"] == "falhou"

    def test_n_insuficiente_nao_passa_gate(self, mec, tmp_path):
        path = self._labels(tmp_path, n=5)

        def stub(texto, questions):
            return {"results": {"rota": {"choice": "faq", "confidence": 0.7}},
                    "latency_ms": 70.0, "backend": "b", "model": "m"}

        out = mec.audit(path, decide_fn=stub)
        assert out["n"] == 5 and out["n_insuficiente"] is True
        assert out["gate_kappa"] == "sem_dados_n_insuficiente"

    def test_cobertura_incompleta_nunca_conta_gate(self, mec, tmp_path):
        path = self._labels(tmp_path)
        calls = {"n": 0}

        def stub(texto, questions):
            calls["n"] += 1
            if calls["n"] > 25:  # 5 itens sem resposta (mesh caiu no meio)
                raise mec.JevOfflineError("malha caiu")
            return {"results": {"rota": {"choice": "faq", "confidence": 0.7}},
                    "latency_ms": 70.0, "backend": "b", "model": "m"}

        out = mec.audit(path, decide_fn=stub)
        assert out["incompleto"] is True
        assert out["cobertura"] == pytest.approx(25 / 30, abs=1e-4)
        assert out["gate_kappa"] == "sem_dados_incompleto"


# ---------------------------------------------------------------- seed rótulos
class TestSeedLabels:
    def test_seed_30_pendentes_do_golden(self, mec, tmp_path):
        path = tmp_path / "labels-manuais.jsonl"
        golden = OPENCODE_CFG / "skills" / "jev-eval" / "golden.jsonl"
        n = mec.seed_labels(path, golden, n=30)
        assert n == 30
        lidos = mec.read_jsonl(path)
        assert len(lidos) == 30
        assert all(r["validado"] is False for r in lidos)
        assert all(r["status"] == "pendente_revisao" for r in lidos)
        assert "rotulo_manual" in lidos[0] and "provenance" in lidos[0]


# ---------------------------------------------------------------- drill
class TestDrill:
    def test_drill_forca_primary_morto(self, mec):
        url = mec.drill_primary_url("http://127.0.0.1:9198/v1/decisions")
        assert url == "http://127.0.0.1:1/v1/decisions"


# ---------------------------------------------------------------- quarteto
class TestHigieneQuarteto:
    def test_quarteto_completo(self):
        for nome in ("SKILL.md", "conceito.md", "mecanica.md", "mecanica.py",
                     "gabarito.json", "schema.gbnf"):
            assert (SKILL_DIR / nome).exists(), f"quarteto incompleto: {nome}"

    def test_gabarito_caso_fixo_preenchido(self):
        gab = json.loads((SKILL_DIR / "gabarito.json").read_text(encoding="utf-8"))
        caso = gab["caso_fixo"]
        for campo in ("id", "template", "qid", "state", "questions", "expected"):
            assert campo in caso
        assert caso["expected"] is True  # ga-inj-001: injection => true
        assert gab["endpoints"]["primary_url"].endswith(":9198/v1/decisions")
        assert gab["endpoints"]["ha_url"].endswith(":9187/v1/decisions")
        assert gab["kappa_gate"] == 0.4 and gab["audit_min_rotulos"] == 30
