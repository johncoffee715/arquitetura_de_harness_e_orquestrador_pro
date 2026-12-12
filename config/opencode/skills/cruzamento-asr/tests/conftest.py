#!/usr/bin/env python3
"""conftest.py — fixtures pytest da FORJA #9 (cruzamento-asr).

A docstring de tests/test_glossario.py promete dois modos: o runner
standalone (`python3 tests/test_glossario.py`, que injeta g1/g2/nome/fixture/
planted/alvos/tmp manualmente em main()) E `pytest -q test_glossario.py`.
Sem este arquivo o modo pytest morre em setup ("fixture 'g1'/'nome'/'rel_a'
not found" — achado A2 da re-execução F6). Aqui os MESMOS papéis do runner
resolvem como fixtures; a fonte única das constantes é o próprio módulo de
teste (importado — zero duplicação, zero drift).
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import test_glossario as tg  # noqa: E402  (FIXTURE_A/B, PLANTED_A/B, ALVOS_A/B)

RAIZ_SKILL = TESTS_DIR.parent
GLOSSARIO_PY = RAIZ_SKILL / "tooling" / "glossario.py"


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(GLOSSARIO_PY), *args],
                          capture_output=True, text=True)


@pytest.fixture(scope="module")
def g1(tmp_path_factory) -> Path:
    """Glossário construído 1× por módulo (o runner o constrói em
    test_fontes_glossario; aqui nasce pronto para qualquer ordem de teste)."""
    p = tmp_path_factory.mktemp("cruzamento-asr") / "glossario.json"
    r = _run_cli("build", "--saida", str(p))
    assert r.returncode == 0, f"build falhou: {r.stderr}"
    return p


@pytest.fixture(scope="module")
def g2(tmp_path_factory) -> Path:
    """Caminho do rebuild (test_determinismo reconstrói e compara bytes)."""
    return tmp_path_factory.mktemp("cruzamento-asr") / "glossario2.json"


@pytest.fixture(params=["a", "b"])
def nome(request) -> str:
    """Id do fixture — parametrizado a/b: as duas chamadas do runner
    (test_fixture('a', …) e test_fixture('b', …)) viram dois casos pytest."""
    return request.param


@pytest.fixture
def fixture(nome) -> str:
    return {"a": tg.FIXTURE_A, "b": tg.FIXTURE_B}[nome]


@pytest.fixture
def planted(nome) -> set:
    return {"a": tg.PLANTED_A, "b": tg.PLANTED_B}[nome]


@pytest.fixture
def alvos(nome) -> dict:
    return {"a": tg.ALVOS_A, "b": tg.ALVOS_B}[nome]


@pytest.fixture
def tmp(tmp_path) -> Path:
    """Pasta de trabalho do fixture (o TemporaryDirectory do runner)."""
    return tmp_path


@pytest.fixture(scope="module")
def rel_a(g1) -> dict:
    """Relatório pydantic da correção do FIXTURE_A — o runner o colhe do
    retorno de test_fixture('a', …); aqui cada teste resolve independente."""
    with tempfile.TemporaryDirectory(prefix="cruzamento-asr-rel") as td:
        ent = Path(td) / "fixture-a.txt"
        ent.write_text(tg.FIXTURE_A, encoding="utf-8")
        r = _run_cli("corrigir", str(ent), "--glossario", str(g1), "--json")
        assert r.returncode == 0, f"corrigir falhou: {r.stderr}"
        return json.loads(r.stdout)
