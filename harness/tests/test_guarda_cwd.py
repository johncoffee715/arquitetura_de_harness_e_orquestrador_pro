"""
TDD — guarda-cwd (Hefesto MIX DqXWZ4LB-20 / Min Agent)

O teste que importa não é "funciona no caminho bom", é **a fuga é barrada**.
Cada teste abaixo é uma forma concreta de sair da raiz:

  ..            travessia relativa
  /absoluto     path absoluto fora
  symlink       link que "aponta" para dentro mas resolve para fora  <- a armadilha
  prefixo-nome  /srv/dados-segredo vs raiz /srv/dados              <- is_relative_to
  inexistente   path a criar que resolve fora
  raiz-ruim     fail-closed quando a própria raiz não resolve
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

MEC = Path.home() / ".config/opencode/skills/guarda-cwd/mecanica.py"
_spec = importlib.util.spec_from_file_location("guarda_cwd", MEC)
gc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gc)


# ── 1. o caso feliz ──────────────────────────────────────────────────────────
def test_path_dentro_passa(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "sub").mkdir()
    r = gc.verifica(["a.txt", "sub/b.txt"], ".", cwd=tmp_path)
    assert r["ok"] is True
    assert r["bloqueados"] == []
    assert len(r["permitidos"]) == 2


# ── 2. travessia relativa ────────────────────────────────────────────────────
def test_dotdot_barrado(tmp_path):
    (tmp_path / "sub").mkdir()
    r = gc.verifica(["sub/../../etc/passwd"], ".", cwd=tmp_path)
    assert r["ok"] is False
    assert r["bloqueados"][0]["motivo"] in ("fora-da-raiz", "fora-do-escopo")
    assert r["bloqueados"][0]["path"].endswith("etc/passwd")


# ── 3. path absoluto fora ────────────────────────────────────────────────────
def test_absoluto_fora_barrado(tmp_path):
    r = gc.verifica(["/etc/shadow"], ".", cwd=tmp_path)
    assert r["ok"] is False
    assert r["bloqueados"][0]["motivo"] == "fora-do-escopo"


# ── 4. A ARMADILHA: symlink que parece dentro e resolve fora ────────────────
def test_symlink_que_aponta_para_fora_barrado(tmp_path):
    # o link mora DENTRO da raiz e o alvo mora FORA — o caminho LEXICAL parece
    # interno, o caminho REAL nao e. Se o teste passar sem resolver o symlink,
    # ele passa pelo motivo errado e nao prova nada.
    fora = tmp_path.parent / "alvo-secreto"
    fora.mkdir(exist_ok=True)
    (fora / "segredo.txt").write_text("s")
    raiz = tmp_path / "raiz"
    raiz.mkdir()
    os.symlink(fora, raiz / "parece-interno")

    r = gc.verifica(["raiz/parece-interno/segredo.txt"], "raiz", cwd=tmp_path)

    assert r["ok"] is False, "symlink escapou: resolve() nao seguiu o symlink"
    # a prova de que o symlink foi de fato exercitado: o caminho bloqueado e o
    # RESOLVIDO (aponta para alvo-secreto), nao o lexical (parece-interno).
    assert "alvo-secreto" in r["bloqueados"][0]["path"], (
        f"resolve() nao seguiu o symlink — bloqueo saiu no path lexical: "
        f"{r['bloqueados'][0]['path']}")


# ── 5. prefixo de nome: a falha clássica do startswith ──────────────────────
def test_prefixo_de_nome_nao_vaza(tmp_path):
    (tmp_path / "dados").mkdir()
    (tmp_path / "dados-segredo").mkdir()
    r = gc.verifica(["dados-segredo/x.txt"], "dados", cwd=tmp_path)
    assert r["ok"] is False, "prefixo de nome vazou — is_relative_to não foi usado"


# ── 6. path a criar que resolve fora ────────────────────────────────────────
def test_path_inexistente_fora_barrado(tmp_path):
    r = gc.verifica(["../../nao/da/existir.txt"], ".", cwd=tmp_path)
    assert r["ok"] is False


# ── 7. fail-closed: raiz que não é diretório ────────────────────────────────
def test_raiz_inexistente_nega(tmp_path):
    f = tmp_path / "arquivo.txt"
    f.write_text("x")
    r = gc.verifica(["a.txt"], str(f), cwd=tmp_path)
    assert r["ok"] is False
    assert r["erro"] is not None


# ── 8. a forma do dict é a MESMA em todo caminho de código ─────────────────
def test_forma_do_dict_estavel(tmp_path):
    chaves = {"ok", "schema", "raiz", "permitidos", "bloqueados", "erro"}
    casos = [
        gc.verifica(["a.txt"], ".", cwd=tmp_path),                     # ok
        gc.verifica(["/etc"], ".", cwd=tmp_path),                      # bloqueado
        gc.verifica(["a.txt"], str(tmp_path / "naoexiste"), cwd=tmp_path),  # erro
    ]
    for r in casos:
        assert set(r) == chaves, f"forma divergiu: {set(r) ^ chaves}"
        assert isinstance(r["ok"], bool)
        assert isinstance(r["permitidos"], list)
        assert isinstance(r["bloqueados"], list)


# ── 9. lote misto: um ruim contaminated o veredito ──────────────────────────
def test_um_path_ruim_contamina_o_lote(tmp_path):
    (tmp_path / "ok.txt").write_text("x")
    r = gc.verifica(["ok.txt", "/etc/shadow"], ".", cwd=tmp_path)
    assert r["ok"] is False
    assert len(r["permitidos"]) == 1
    assert len(r["bloqueados"]) == 1


# ── 10. o portão rápido concorda com o veredito detalhado ──────────────────
def test_toca_dentro_concorda(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    # com raiz = tmp_path, o de dentro passa e o de fora nao
    assert gc.toca_dentro(["a.txt"], str(tmp_path), cwd=tmp_path) is True
    assert gc.toca_dentro(["a.txt", "/etc/shadow"], str(tmp_path), cwd=tmp_path) is False
    # com raiz = "/", /etc/shadow esta legitimamente DENTRO — o portao nao mente
    assert gc.toca_dentro(["/etc/shadow"], "/", cwd=tmp_path) is True
    # e a raiz que nao existe nega sempre (fail-closed)
    assert gc.toca_dentro(["a.txt"], str(tmp_path / "naoexiste"), cwd=tmp_path) is False


# ── 11. ~ e $VAR são expandidos antes de julgar ─────────────────────────────
def test_expansao_de_tilde_e_var(tmp_path, monkeypatch):
    monkeypatch.setenv("ALVO", str(tmp_path / "dentro"))
    (tmp_path / "dentro").mkdir()
    r = gc.verifica(["$ALVO/x.txt"], ".", cwd=tmp_path)
    assert r["ok"] is True, "variável de ambiente não foi expandida antes do juízo"
