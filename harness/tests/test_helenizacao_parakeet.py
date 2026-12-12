"""TDD do backend Parakeet Redux na skill buzz (R85/R81 — quarteto presente = ignita)."""
import ast
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = Path.home() / ".config/opencode/skills/buzz"
TOOL = ROOT / "tooling" / "transcrever.py"
QUARTETO = ("SKILL.md", "conceito.md", "gabarito.json", "mecanica.md")


def test_quarteto_r77_completo():
    faltan = [f for f in QUARTETO if not (SKILL / f).exists()]
    assert not faltan, f"quarteto incompleto: {faltan}"


def test_skill_declara_parakeet_no_frontmatter():
    """R91: se o backend nao esta na description, a skill nao ignita."""
    head = (SKILL / "SKILL.md").read_text(encoding="utf-8")[:1200]
    assert "Parakeet" in head, "description precisa mencionar Parakeet (regra de ignicao R91)"


def test_skill_tem_escolha_de_backend():
    s = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "Escolha do backend" in s
    assert "Diarização" in s or "diarizacao" in s, "a distinção Parakeet vs Whisper (diarização) é o GAP"
    assert "Whisper" in s, "Whisper continua valendo para diarização/pontuação"


def test_ferramenta_existe_e_compila():
    assert TOOL.exists(), f"ferramenta ausente: {TOOL}"
    ast.parse(TOOL.read_text(encoding="utf-8"))


def test_ferramenta_nao_depende_de_streamlit():
    """AUTOFAGIA: o video ensina um dashboard Streamlit; o harness nao precisa dele."""
    src = TOOL.read_text(encoding="utf-8")
    assert "streamlit" not in src.lower(), "dashboard Streamlit é ruído — a ferramenta é CLI"


def test_ferramenta_checar_dependencias_com_mensagem_util():
    src = TOOL.read_text(encoding="utf-8")
    assert "def check_deps" in src
    assert "onnxruntime" in src and "ffmpeg" in src, "faltam checagens de dep"
    assert "MissingModel" in src, "erro de modelo ausente precisa ser acionável"


def test_ferramenta_reporta_realtime():
    src = TOOL.read_text(encoding="utf-8")
    assert "realtime_x" in src, "métrica de RTF é a evidência que justifica o backend"
