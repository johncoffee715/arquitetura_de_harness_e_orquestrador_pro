"""
TDD — gatilho do Gari (R99)

Motivo: o gatilho antigo era `posso reiniciar OU ainda existem pendencias` —
ordem FIXA. Em 4 formulações naturais, só 1 disparava. A forma que o user
realmente usa e a invertida, e ele nao disparava.

Cada teste abaixo e uma forma real de perguntar. Os negativos sao o que
protege: um gatilho que pega TUDO tambem e falha — dispara quando ninguem
perguntou.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

MEC = Path.home() / ".config/opencode/skills/gari/mecanica.py"
_s = importlib.util.spec_from_file_location("gari", MEC)
g = importlib.util.module_from_spec(_s)
_s.loader.exec_module(g)


# ── POSITIVOS: formulações que o user de fato usa ──────────────────────────
POSITIVOS = [
    "posso reiniciar ou ainda existem pendencias",              # a original
    "ainda existem pendencias ou ja posso reiniciar",          # ORDEM INVERTIDA
    "ja posso reiniciar? ainda tem pendencia?",                 # pontua + interrogativa
    "perfeito ainda existem pendencias ou ja posso reiniciar",  # com elogio antes
    "pode reiniciar ou ainda tem alguma pendencia",
    "ainda tem pendencia ou posso desligar",
    "existe alguma pendencia? posso reiniciar",
    "sobrou pendencia? da pra reiniciar",
    "ainda nao existe pendencia, posso reiniciar?",            # negativa
    "posso reiniciar — ainda há pendências?",
    "reiniciar agora ou ainda tem pendencia",
]


def test_todas_as_positivas_disparam():
    falhas = [f for f in POSITIVOS if not g.detect_trigger(f)]
    assert not falhas, f"gatilho NAO disparou em {len(falhas)}/{len(POSITIVOS)}: {falhas}"


# ── NEGATIVOS: não é pergunta de gari ─────────────────────────────────────
NEGATIVOS = [
    "posso reiniciar agora",                       # reiniciar, mas sem falar de pendência
    "vou reiniciar o servidor",                    # narração, não pergunta
    "o video trata de pendencias em geral",        # tema, não pergunta
    "instalar o pacote pendencias-ui",             # nome de pacote
    "",
    "bom dia",
]


def test_nenhuma_negativa_dispara():
    falhas = [f for f in NEGATIVOS if g.detect_trigger(f)]
    assert not falhas, f"gatilho disparou em falso-positivo: {falhas}"


# ── o bug original, nomeado ──────────────────────────────────────────────
def test_ordem_invertida_dispara():
    """A forma que 100% do mundo usa e que a regex antiga perdia."""
    assert g.detect_trigger("ainda existem pendencias ou ja posso reiniciar") is True
    assert g.detect_trigger("ja posso reiniciar? ainda tem pendencia?") is True
