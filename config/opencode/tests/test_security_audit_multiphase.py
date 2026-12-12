#!/usr/bin/env python3
"""
Testes TDD para security-audit-multiphase (W1-CLOUDFLARE, run-20260923-jev-hefesto-universal-01).

Helenizado de cloudflare/security-audit-skill (MIT, commit c1c8a8c1) via pipeline Hefesto:
essência transcrita (contratos de veredito, ledger determinístico, fail-closed I/O),
implementação reescrita em Python stdlib — zero cópia literal (R14/R71).

Cobertura:
- Quarteto R77/R85 (SKILL.md, conceito.md, gabarito.json, mecanica.md, mecanica.py, schema.gbnf)
- Golden fixtures: 1 confirmed + 1 needs_validation + 1 rejected (devem PASSAR)
- 8 hostile cases: symlink, FIFO, UTF-8 inválido, unicode control, traversal, nesting, oversized,
  severity incompatível (devem ser REJEITADOS fail-closed)
- Contratos por veredito (campos obrigatórios + proibidos), trace ordering, severity rank
- Fingerprint (pattern, duplicata, sort), path safety (incl. lone surrogate — falha F-01 do original)
- Coverage ledger: derivação canônica NFC/percent-encoding, state table, append-only attempts
- CLI exit codes + schema.gbnf parseável (referências resolúveis, root definido)
"""

import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

BASE = Path("{{WORKSPACE}}/programas de apoio/opencode/config/opencode")
SKILL_DIR = BASE / "skills" / "security-audit-multiphase"
MECANICA = SKILL_DIR / "mecanica.py"
FIXTURES = SKILL_DIR / "fixtures"
HOSTILE = FIXTURES / "hostile"

GOLDEN = {
    "confirmed": FIXTURES / "confirmed.json",
    "needs_validation": FIXTURES / "needs_validation.json",
    "rejected": FIXTURES / "rejected.json",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def mec():
    """Carrega mecanica.py da skill como módulo (path exato, sem sys.path)."""
    spec = importlib.util.spec_from_file_location("sam_mecanica", MECANICA)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_cli(mode, path):
    """Roda o validador CLI fail-closed. Retorna CompletedProcess."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, str(MECANICA), mode, str(path)],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )


def golden_confirmed():
    """Retorna o finding individual (não o documento)."""
    return load_json(GOLDEN["confirmed"])[0]


def clone(doc):
    return json.loads(json.dumps(doc))


# ---------------------------------------------------------------------------
# Estrutura R77/R85 — quarteto + provenance
# ---------------------------------------------------------------------------


class TestStructureQuartet:
    def test_quarteto_r77_existe(self):
        for name in (
            "SKILL.md",
            "conceito.md",
            "gabarito.json",
            "mecanica.md",
            "mecanica.py",
            "schema.gbnf",
        ):
            assert (SKILL_DIR / name).exists(), f"missing quartet file: {name}"

    def test_frontmatter_provenance(self):
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        assert text.startswith("---"), "SKILL.md sem frontmatter YAML"
        fm = text.split("---")[1]
        assert "security-audit-multiphase" in fm
        assert "c1c8a8c1" in fm, "provenance: commit do pin ausente no frontmatter"
        assert "MIT" in fm, "provenance: licença MIT ausente no frontmatter"
        assert "cloudflare/security-audit-skill" in fm

    def test_gabarito_firewall(self):
        g = json.loads((SKILL_DIR / "gabarito.json").read_text(encoding="utf-8"))
        assert g["feature"] == "security-audit-multiphase"
        assert "allow" in g and "deny" in g
        assert "sampling" in g["allow"]
        assert "temp" in g["allow"]["sampling"]
        assert 10 <= len((SKILL_DIR / "gabarito.json").read_text(encoding="utf-8").splitlines()) <= 80

    def test_conceito_doc_valida_vereditos(self):
        text = (SKILL_DIR / "conceito.md").read_text(encoding="utf-8")
        for term in ("confirmed", "needs_validation", "rejected", "coverage_id", "fingerprint"):
            assert term in text, f"conceito.md sem ontologia de: {term}"

    def test_mecanica_md_tem_fases_e_subagentes(self):
        text = (SKILL_DIR / "mecanica.md").read_text(encoding="utf-8")
        for term in ("recon", "hunter", "verifier"):
            assert term in text, f"mecanica.md sem subagente conceitual: {term}"


# ---------------------------------------------------------------------------
# Golden fixtures — os 3 vereditos PASSAM
# ---------------------------------------------------------------------------


class TestGoldenFixtures:
    def test_golden_confirmed_valido(self, mec):
        errors = mec.validate_findings(load_json(GOLDEN["confirmed"]))
        assert errors == [], f"golden confirmed com erros: {errors}"

    def test_golden_needs_validation_valido(self, mec):
        errors = mec.validate_findings(load_json(GOLDEN["needs_validation"]))
        assert errors == [], f"golden needs_validation com erros: {errors}"

    def test_golden_rejected_valido(self, mec):
        errors = mec.validate_findings(load_json(GOLDEN["rejected"]))
        assert errors == [], f"golden rejected com erros: {errors}"

    def test_golden_documento_completo_cli(self, mec):
        doc = [load_json(GOLDEN["rejected"])[0], load_json(GOLDEN["confirmed"])[0]]
        # rejeitado e confirmado têm fingerprints distintos; ordem sort ok
        tmp = pytest.importorskip("tempfile")
        with tmp.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump(sorted(doc, key=lambda f: f["fingerprint"]), fh)
        try:
            result = run_cli("findings", fh.name)
            assert result.returncode == 0, f"CLI FAIL: {result.stderr}"
            assert "PASS" in result.stdout
        finally:
            os.unlink(fh.name)

    def test_ledger_vazio_valido(self, mec):
        assert mec.validate_ledger([]) == []


# ---------------------------------------------------------------------------
# Hostile cases — 8 condições, todas REJEITADAS fail-closed
# ---------------------------------------------------------------------------


class TestHostileStatic:
    """Hostile cases de conteúdo estático: via CLI (pipeline completo fail-closed)."""

    def test_hostile_utf8_invalido(self):
        result = run_cli("findings", HOSTILE / "invalid_utf8.json")
        assert result.returncode == 1
        assert "UTF-8" in result.stderr

    def test_hostile_unicode_control(self):
        result = run_cli("findings", HOSTILE / "unicode_control.json")
        assert result.returncode == 1
        assert "visible" in result.stderr

    def test_hostile_traversal(self):
        result = run_cli("findings", HOSTILE / "traversal.json")
        assert result.returncode == 1
        assert "safe repository-relative" in result.stderr

    def test_hostile_nesting(self):
        result = run_cli("findings", HOSTILE / "nesting.json")
        assert result.returncode == 1
        assert "nesting depth" in result.stderr

    def test_hostile_severity_incompativel(self):
        result = run_cli("findings", HOSTILE / "severity_incompatible.json")
        assert result.returncode == 1
        assert "cannot exceed demonstrated impact" in result.stderr


class TestHostileRuntime:
    """Condições hostis de ARQUIVO criadas em runtime (não versionáveis)."""

    def test_hostile_symlink(self, tmp_path):
        target = tmp_path / "real.json"
        target.write_text(json.dumps([golden_confirmed()]), encoding="utf-8")
        link = tmp_path / "link.json"
        link.symlink_to(target)
        result = run_cli("findings", link)
        assert result.returncode == 1
        assert "symlink" in result.stderr

    def test_hostile_fifo(self, tmp_path):
        fifo = tmp_path / "fifo.json"
        os.mkfifo(fifo)
        result = run_cli("findings", fifo)
        assert result.returncode == 1
        assert "regular file" in result.stderr

    def test_hostile_oversized(self, tmp_path):
        big = tmp_path / "oversized.json"
        doc = [golden_confirmed()]
        doc[0]["description"] = "A" * (6 * 1024 * 1024)
        big.write_text(json.dumps(doc), encoding="utf-8")
        result = run_cli("findings", big)
        assert result.returncode == 1
        assert "byte limit" in result.stderr

    def test_read_rejeita_diretorio(self, mec, tmp_path):
        with pytest.raises(mec.UnsafeInputError):
            mec.read_file_within_limit(tmp_path)


# ---------------------------------------------------------------------------
# Contratos por veredito — campos proibidos e obrigatórios
# ---------------------------------------------------------------------------


class TestVerdictContracts:
    def test_confirmed_com_campo_proibido_blockers(self, mec):
        doc = [golden_confirmed()]
        doc[0]["blockers"] = ["não permitido"]
        errors = mec.validate_findings(doc)
        assert any("must not contain" in e and "blockers" in e for e in errors)

    def test_confirmed_com_campo_proibido_reason(self, mec):
        doc = [golden_confirmed()]
        doc[0]["reason"] = "não permitido"
        errors = mec.validate_findings(doc)
        assert any("must not contain" in e and '"reason"' in e for e in errors)

    def test_needs_validation_com_severity_proibido(self, mec):
        doc = load_json(GOLDEN["needs_validation"])
        doc[0]["severity"] = {"likelihood": {"score": "low", "reason": "x"},
                              "impact": {"score": "low", "reason": "x"},
                              "overall_severity": "low"}
        errors = mec.validate_findings(doc)
        assert any("must not contain" in e and "severity" in e for e in errors)

    def test_needs_validation_sem_plano(self, mec):
        doc = load_json(GOLDEN["needs_validation"])
        doc[0]["validation_plan"] = {}
        errors = mec.validate_findings(doc)
        assert any("validation_plan" in e for e in errors)

    def test_rejected_com_severity_proibido(self, mec):
        doc = load_json(GOLDEN["rejected"])
        doc[0]["severity"] = {"likelihood": {"score": "low", "reason": "x"},
                              "impact": {"score": "low", "reason": "x"},
                              "overall_severity": "low"}
        errors = mec.validate_findings(doc)
        assert any("must not contain" in e and "severity" in e for e in errors)

    def test_verdict_desconhecido(self, mec):
        doc = [golden_confirmed()]
        doc[0]["verdict"] = "maybe"
        errors = mec.validate_findings(doc)
        assert errors, "verdict inválido aceito"

    def test_campo_extra_rejeitado(self, mec):
        doc = [golden_confirmed()]
        doc[0]["extra_field"] = "ruído"
        errors = mec.validate_findings(doc)
        assert any("unexpected field" in e for e in errors)


class TestTraceOrdering:
    def test_trace_multi_step_valido(self, mec):
        doc = [golden_confirmed()]
        errors = mec.validate_findings(doc)
        assert errors == []

    def test_trace_unica_linha_entrypoint(self, mec):
        doc = [golden_confirmed()]
        doc[0]["trace"] = [doc[0]["trace"][0]]
        doc[0]["trace"][0]["kind"] = "entrypoint"
        errors = mec.validate_findings(doc)
        assert errors == []

    def test_trace_termina_sem_sink(self, mec):
        doc = [golden_confirmed()]
        doc[0]["trace"][-1]["kind"] = "propagation"
        errors = mec.validate_findings(doc)
        assert any("sink" in e for e in errors)

    def test_trace_meio_sem_propagation(self, mec):
        doc = [golden_confirmed()]
        doc[0]["trace"][1]["kind"] = "sink"
        errors = mec.validate_findings(doc)
        assert any("propagation" in e for e in errors)

    def test_trace_vazio(self, mec):
        doc = [golden_confirmed()]
        doc[0]["trace"] = []
        errors = mec.validate_findings(doc)
        assert any("trace" in e for e in errors)

    def test_line_zero_ou_negativo(self, mec):
        doc = [golden_confirmed()]
        doc[0]["trace"][0]["line"] = 0
        errors = mec.validate_findings(doc)
        assert any("line" in e for e in errors)


class TestSeverityRank:
    def test_overall_excede_impact(self, mec):
        doc = [golden_confirmed()]
        doc[0]["severity"]["impact"]["score"] = "low"
        doc[0]["severity"]["overall_severity"] = "critical"
        errors = mec.validate_findings(doc)
        assert any("cannot exceed demonstrated impact" in e for e in errors)

    def test_overall_igual_impact_ok(self, mec):
        doc = [golden_confirmed()]
        doc[0]["severity"]["likelihood"]["score"] = "medium"
        doc[0]["severity"]["impact"]["score"] = "high"
        doc[0]["severity"]["overall_severity"] = "high"
        assert mec.validate_findings(doc) == []

    def test_severity_enum_invalido(self, mec):
        doc = [golden_confirmed()]
        doc[0]["severity"]["overall_severity"] = "extreme"
        errors = mec.validate_findings(doc)
        assert any("overall_severity" in e for e in errors)


class TestFingerprintRules:
    def test_fingerprint_pattern_invalido(self, mec):
        doc = [golden_confirmed()]
        doc[0]["fingerprint"] = " lead-space"
        errors = mec.validate_findings(doc)
        assert any("fingerprint" in e and "pattern" in e for e in errors)

    def test_fingerprint_duplicado(self, mec):
        doc = [golden_confirmed(), golden_confirmed()]
        errors = mec.validate_findings(doc)
        assert any("duplicate" in e for e in errors)

    def test_fingerprints_fora_de_ordem(self, mec):
        a = golden_confirmed()  # fingerprint authz/...
        b = load_json(GOLDEN["rejected"])[0]  # fingerprint crypto/...
        errors = mec.validate_findings(sorted([a, b], key=lambda f: f["fingerprint"], reverse=True))
        assert any("sorted" in e for e in errors)

    def test_fingerprint_com_verdict_ou_severity(self, mec):
        doc = [golden_confirmed()]
        doc[0]["fingerprint"] = "authz/leak#high"
        errors = mec.validate_findings(doc)
        assert any("fingerprint" in e and "pattern" in e for e in errors)


class TestPathSafety:
    def test_path_absoluto(self, mec):
        assert not mec.is_safe_relative_source_path("/etc/passwd")

    def test_path_traversal(self, mec):
        assert not mec.is_safe_relative_source_path("../../etc/passwd")

    def test_path_backslash_e_drive(self, mec):
        assert not mec.is_safe_relative_source_path("src\\routes.py")
        assert not mec.is_safe_relative_source_path("C:/src/routes.py")

    def test_path_tilde_e_ponto(self, mec):
        assert not mec.is_safe_relative_source_path("~/.ssh/id_rsa")
        assert not mec.is_safe_relative_source_path("src/./routes.py")
        assert not mec.is_safe_relative_source_path("src/../routes.py")

    def test_path_windows_device(self, mec):
        assert not mec.is_safe_relative_source_path("src/con.py")
        assert not mec.is_safe_relative_source_path("src/aux")

    def test_path_espaco_final(self, mec):
        assert not mec.is_safe_relative_source_path("src/routes.py ")

    def test_path_lone_surrogate_f01(self, mec):
        """F-01 (auditoria adversarial): o original não rejeita lone surrogates
        em campos sem visibleContent — aqui fail-closed em TODAS as strings."""
        assert not mec.is_safe_relative_source_path("src/\ud800bad.py")

    def test_lone_surrogate_em_doc_inteiro(self, mec):
        doc = [golden_confirmed()]
        doc[0]["execution"]["payloads"] = ["\ud800"]
        errors = mec.validate_findings(doc)
        assert any("scalar" in e or "surrogate" in e for e in errors)

    def test_path_valido(self, mec):
        assert mec.is_safe_relative_source_path("src/routes/export.py")
        assert mec.is_safe_relative_source_path("packages/api/lib.rs")


# ---------------------------------------------------------------------------
# Coverage ledger — derivação canônica, state table, append-only
# ---------------------------------------------------------------------------


def make_refs():
    return {
        "surface": "src/routes.py#POST /api/export",
        "boundary": "src/authz.py#require_owner",
        "subsystem": "packages/api",
        "attack_class": "ATTACK-CLASSES.md#Access control",
    }


def make_check(agent="hunter-01", method="source", paths=("src/routes/export.py",)):
    return {
        "agent_id": agent,
        "reviewed_paths": list(paths),
        "invariant": "checagem de dono antes de serializar",
        "method": method,
        "result": "controle ausente na rota",
        "artifact": None if method == "source" else "agents/hunter-01/artifacts/probe.txt",
    }


def make_unit(mec, status="covered", **over):
    refs = make_refs()
    unit = {
        "coverage_id": mec.canonical_coverage_id(refs),
        "canonical_refs": refs,
        "surface": "Rota de exportação",
        "boundary": "require_owner",
        "subsystem": "API",
        "attack_class": "Access control",
        "starting_paths": ["src/routes/export.py"],
        "ordinary_attack_class_block": "ATTACK-CLASSES.md#Access control",
        "selected_companion_blocks": [],
        "excluded_blocks": [],
        "prior_status": "none",
        "attempts": [],
        "wave": 1,
        "status": status,
        "agent_id": None,
        "reviewed_paths": [],
        "local_checks": [],
        "result_fingerprints": [],
        "unresolved": [],
    }
    if status in ("covered", "candidate", "blocked", "in_progress"):
        unit["agent_id"] = "hunter-01"
        unit["reviewed_paths"] = ["src/routes/export.py"]
        unit["local_checks"] = [make_check()]
    if status == "candidate":
        unit["result_fingerprints"] = ["authz/skip-owner-check-export"]
    if status == "blocked":
        unit["unresolved"] = ["fato de deploy ausente da fonte"]
    if status == "deferred":
        unit["unresolved"] = ["budget insuficiente para crítica final"]
    if status == "in_progress":
        unit["reviewed_paths"] = []
        unit["local_checks"] = []
    unit.update(over)
    return unit


class TestCanonicalId:
    def test_percent_encoding_rfc3986(self, mec):
        assert mec.encode_canonical_ref("route:POST /users") == "route%3APOST%20%2Fusers"

    def test_encode_sem_lossy_slug(self, mec):
        assert mec.encode_canonical_ref("route name") != mec.encode_canonical_ref("route-name")

    def test_rejeita_nao_nfc(self, mec):
        with pytest.raises(ValueError):
            mec.encode_canonical_ref("e\u0301")

    def test_rejeita_control(self, mec):
        with pytest.raises(ValueError):
            mec.encode_canonical_ref("bad\U00000000ref")

    def test_rejeita_default_ignorable(self, mec):
        with pytest.raises(ValueError):
            mec.encode_canonical_ref("hidden\u200bref")

    def test_coverage_id_join(self, mec):
        refs = make_refs()
        expected = "::".join(mec.encode_canonical_ref(refs[k]) for k in ("surface", "boundary", "subsystem", "attack_class"))
        assert mec.canonical_coverage_id(refs) == expected

    def test_lifecycle_extra(self, mec):
        refs = make_refs()
        refs["lifecycle"] = "deploy:rollback"
        cid = mec.canonical_coverage_id(refs)
        assert cid.endswith("::deploy%3Arollback")


class TestLedgerStateTable:
    def test_planned_campos_vazios(self, mec):
        assert mec.validate_ledger([make_unit(mec, status="planned")]) == []

    def test_planned_com_owner_invalido(self, mec):
        unit = make_unit(mec, status="planned", agent_id="hunter-01")
        errors = mec.validate_ledger([unit])
        assert any("planned" in e or "agent_id" in e for e in errors)

    def test_covered_sem_checks_invalido(self, mec):
        unit = make_unit(mec, status="covered", local_checks=[], reviewed_paths=[])
        errors = mec.validate_ledger([unit])
        assert errors

    def test_covered_com_fingerprint_invalido(self, mec):
        unit = make_unit(mec, status="covered", result_fingerprints=["x"])
        errors = mec.validate_ledger([unit])
        assert errors

    def test_deferred_sem_motivo_invalido(self, mec):
        unit = make_unit(mec, status="deferred", unresolved=[])
        errors = mec.validate_ledger([unit])
        assert errors

    def test_candidate_valido(self, mec):
        assert mec.validate_ledger([make_unit(mec, status="candidate")]) == []

    def test_blocked_valido(self, mec):
        assert mec.validate_ledger([make_unit(mec, status="blocked")]) == []

    def test_status_desconhecido(self, mec):
        unit = make_unit(mec, status="done")
        errors = mec.validate_ledger([unit])
        assert any("status" in e for e in errors)

    def test_reviewed_paths_deve_ser_uniao_dos_checks(self, mec):
        unit = make_unit(mec, status="covered")
        unit["reviewed_paths"] = ["src/outro.py"]
        errors = mec.validate_ledger([unit])
        assert any("union" in e or "reviewed_paths" in e for e in errors)

    def test_check_local_artifact_deve_ser_owned(self, mec):
        unit = make_unit(mec, status="covered")
        unit["local_checks"] = [make_check(method="local", paths=("src/routes/export.py",))]
        unit["local_checks"][0]["artifact"] = "agents/outro-02/artifacts/probe.txt"
        errors = mec.validate_ledger([unit])
        assert any("artifact" in e for e in errors)

    def test_check_source_artifact_deve_ser_null(self, mec):
        unit = make_unit(mec, status="covered")
        unit["local_checks"] = [make_check()]
        unit["local_checks"][0]["artifact"] = "agents/hunter-01/artifacts/probe.txt"
        errors = mec.validate_ledger([unit])
        assert any("artifact" in e for e in errors)

    def test_agent_id_invalido(self, mec):
        unit = make_unit(mec, status="covered", agent_id="Hunter-01")
        errors = mec.validate_ledger([unit])
        assert any("agent_id" in e for e in errors)

    def test_agent_id_windows_device(self, mec):
        unit = make_unit(mec, status="covered", agent_id="con")
        errors = mec.validate_ledger([unit])
        assert any("agent_id" in e for e in errors)

    def test_coverage_id_duplicado(self, mec):
        errors = mec.validate_ledger([make_unit(mec), make_unit(mec)])
        assert any("duplicate" in e for e in errors)

    def test_colisao_canonica_semantica(self, mec):
        u1 = make_unit(mec)
        u2 = make_unit(mec)
        refs2 = make_refs()
        refs2["surface"] = "src/routes.py#POST /api/v2/export"  # refs diferentes
        u2["canonical_refs"] = refs2
        u2["coverage_id"] = mec.canonical_coverage_id(refs2)
        errors = mec.validate_ledger([u1, u2])
        assert any("collision" in e for e in errors)

    def test_coverage_id_nao_derivado(self, mec):
        unit = make_unit(mec)
        unit["coverage_id"] = "display-label-slug"
        errors = mec.validate_ledger([unit])
        assert any("coverage_id" in e for e in errors)

    def test_ledger_cli_pass(self, mec, tmp_path):
        p = tmp_path / "ledger.json"
        p.write_text(json.dumps([make_unit(mec)]), encoding="utf-8")
        result = run_cli("ledger", p)
        assert result.returncode == 0, result.stderr
        assert "PASS" in result.stdout


class TestLedgerAppendOnly:
    def _attempt(self, mec, wave=1, status="covered"):
        return {
            "wave": wave,
            "status": status,
            "agent_id": "hunter-01",
            "reviewed_paths": ["src/routes/export.py"],
            "local_checks": [make_check()],
            "result_fingerprints": [],
            "unresolved": [],
            "reassignment_reason": "crítica de cobertura: caminho paralelo não verificado",
        }

    def test_attempts_valido(self, mec):
        unit = make_unit(mec, status="covered", wave=2)
        unit["attempts"] = [self._attempt(mec, wave=1)]
        assert mec.validate_ledger([unit]) == []

    def test_attempt_wave_igual_ao_vivo(self, mec):
        unit = make_unit(mec, status="covered", wave=2)
        unit["attempts"] = [self._attempt(mec, wave=2)]
        errors = mec.validate_ledger([unit])
        assert any("wave" in e for e in errors)

    def test_attempts_fora_de_ordem(self, mec):
        unit = make_unit(mec, status="covered", wave=3)
        unit["attempts"] = [self._attempt(mec, wave=2), self._attempt(mec, wave=1)]
        errors = mec.validate_ledger([unit])
        assert any("wave" in e for e in errors)

    def test_attempt_status_invalido(self, mec):
        unit = make_unit(mec, status="covered", wave=2)
        unit["attempts"] = [self._attempt(mec, wave=1, status="planned")]
        errors = mec.validate_ledger([unit])
        assert any("attempts" in e or "status" in e for e in errors)


# ---------------------------------------------------------------------------
# Preflight estrutural (fail-closed antes do parse)
# ---------------------------------------------------------------------------


class TestPreflight:
    def test_truncado(self, mec):
        with pytest.raises(mec.StructureError):
            mec.preflight_json_text("[")

    def test_string_nao_fechada(self, mec):
        with pytest.raises(mec.StructureError):
            mec.preflight_json_text('["unterminated')

    def test_container_desbalanceado(self, mec):
        with pytest.raises(mec.StructureError):
            mec.preflight_json_text('{"field":1]')

    def test_underflow_de_chave(self, mec):
        with pytest.raises(mec.StructureError):
            mec.preflight_json_text('}')

    def test_profundidade_dentro_do_limite(self, mec):
        depth = 64
        text = "[" * depth + "0" + "]" * depth
        mec.preflight_json_text(text)  # não lança

    def test_profundidade_acima_do_limite(self, mec):
        depth = 65
        text = "[" * depth + "0" + "]" * depth
        with pytest.raises(mec.StructureError):
            mec.preflight_json_text(text)


# ---------------------------------------------------------------------------
# CLI — exit codes fail-closed
# ---------------------------------------------------------------------------


class TestCLI:
    def test_findings_ok(self):
        result = run_cli("findings", GOLDEN["confirmed"])
        assert result.returncode == 0
        assert "PASS" in result.stdout

    def test_findings_fail(self):
        result = run_cli("findings", HOSTILE / "traversal.json")
        assert result.returncode == 1
        assert "FAIL" in result.stderr

    def test_arquivo_inexistente(self):
        result = run_cli("findings", "/tmp/opencode/nao-existe-456789.json")
        assert result.returncode == 1

    def test_modo_invalido(self, tmp_path):
        p = tmp_path / "x.json"
        p.write_text("[]", encoding="utf-8")
        result = run_cli("modo-invalido", p)
        assert result.returncode == 1

    def test_erro_cap_100(self, mec):
        docs = []
        base = golden_confirmed()
        for i in range(150):
            d = clone(base)
            d["fingerprint"] = "authz/leak-%03d" % i
            d["title"] = ""  # cada doc gera erro
            docs.append(d)
        docs.sort(key=lambda f: f["fingerprint"])
        errors = mec.validate_findings(docs)
        assert len(errors) <= 100


# ---------------------------------------------------------------------------
# schema.gbnf — parseável, referências resolúveis, 3 vereditos
# ---------------------------------------------------------------------------


def parse_gbnf_rules(text):
    rules = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([a-zA-Z_][a-zA-Z0-9_-]*)\s*::=\s*(.+)$", line)
        if m:
            assert m.group(1) not in rules, f"regra duplicada: {m.group(1)}"
            rules[m.group(1)] = m.group(2)
    return rules


def referenced_symbols(rules):
    refs = set()
    for d in rules.values():
        d = re.sub(r'"(?:[^"\\]|\\.)*"', "", d)  # literais
        d = re.sub(r"\[(?:[^\]\\]|\\.)*\]", "", d)  # classes
        refs.update(re.findall(r"[a-zA-Z_][a-zA-Z0-9_-]*", d))
    return refs


class TestSchemaGbnf:
    def test_root_definido(self):
        rules = parse_gbnf_rules((SKILL_DIR / "schema.gbnf").read_text(encoding="utf-8"))
        assert "root" in rules

    def test_todas_referencias_resolvem(self):
        rules = parse_gbnf_rules((SKILL_DIR / "schema.gbnf").read_text(encoding="utf-8"))
        refs = referenced_symbols(rules)
        missing = refs - set(rules)
        assert not missing, f"símbolos GBNF indefinidos: {sorted(missing)}"

    def test_tres_vereditos_presentes(self):
        text = (SKILL_DIR / "schema.gbnf").read_text(encoding="utf-8")
        for v in ("confirmed", "needs_validation", "rejected"):
            assert v in text, f"schema.gbnf sem veredito {v}"

    def test_campos_chave_presentes(self):
        text = (SKILL_DIR / "schema.gbnf").read_text(encoding="utf-8")
        for field in ("fingerprint", "title", "trace", "evidence"):
            assert field in text

    def test_aspas_balanceadas(self):
        text = (SKILL_DIR / "schema.gbnf").read_text(encoding="utf-8")
        for line in text.splitlines():
            s = line.strip()
            if "::=" in s:
                assert s.count('"') % 2 == 0, f"aspas desbalanceadas: {s}"
