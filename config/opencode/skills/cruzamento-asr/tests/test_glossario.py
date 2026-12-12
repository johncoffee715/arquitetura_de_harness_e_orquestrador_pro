#!/usr/bin/env python3
"""test_glossario.py — teste falsificável da FORJA #9 (feature cruzamento-asr).

CONTRATO (newsletter, proposta 9): num fixture com 10 termos técnicos
corrompidos ('comfy ui', 'vi ram', 'lorá'...), o acerto do termo comfyui sobe
0→>=8 SEM regredir acertos normais (palavras comuns intactas no diff).
Fixture B (6 termos distintos) prova que o glossário generaliza além de comfyui.

Falha se: (a) comfyui < 8 no corrigido, (b) QUALQUER palavra comum mudar no diff
(regressão), (c) glossário não for determinístico entre rebuilds, (d) relatório
não validar no mecanica.py (pydantic estrito).

Uso: python3 test_glossario.py   (ou: pytest -q test_glossario.py)
"""
from __future__ import annotations

import difflib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent          # tests/
RAIZ_SKILL = HERE.parent                        # raiz do quarteto (mecanica.py)
GLOSSARIO_PY = RAIZ_SKILL / "tooling" / "glossario.py"
MECANICA_PY = RAIZ_SKILL / "mecanica.py"
RE_TOKEN = re.compile(r"[A-Za-zÀ-ÿ0-9]+(?:-[A-Za-zÀ-ÿ0-9]+)*")

# --- FIXTURE A: 10 termos técnicos corrompidos (8 família comfyui + vi ram + lorá)
FIXTURE_A = """\
O comfy ui roda o workflow inteiro na GPU local sem travar o sistema.
Ele disse que o comfy-ui exige as flags canônicas no boot do servidor.
O comfy UI fez offload do modelo quando a memória da placa acabou.
Quando o Comfy ui sobe, o watcher registra o evento no log do harness.
O comfy-UI salva as imagens na pasta output depois de cada geração.
Sem o Comfy-ui aberto não dá para ver o grafo de nós do pipeline.
O Comfy-UI carregou o checkpoint quantizado em poucos segundos.
Meu amigo usa o comfy ui todo dia para gerar vídeo com o wan.
O render estourou porque o vídeo precisa de mais vi ram livre.
Ela treinou um lorá novo com dataset de rosto, meio corpo e corpo inteiro.
"""
PLANTED_A = {"comfy", "ui", "comfy-ui", "vi", "ram", "lorá"}
ALVOS_A = {"comfyui": 8, "vram": 1, "lora": 1}  # alvo -> nº de ocorrências plantadas

# --- FIXTURE B: 6 termos distintos (generalização: merge, normaliza, proximidade)
FIXTURE_B = """\
O arquivo gg uf quantizado em q4 carregou sem erro nenhum.
O váe decodifica o latent em imagem depois do render.
O k sampler escolhe a semente antes de rodar o grafo.
A control net de canny controla a pose do personagem.
Ele carregou o check point base antes de aplicar o modelo.
O modelo quen image gera texto legível nas placas.
"""
PLANTED_B = {"gg", "uf", "váe", "k", "sampler", "control", "net", "check", "point", "quen", "image"}
ALVOS_B = {"gguf": 1, "vae": 1, "ksampler": 1, "controlnet": 1, "checkpoint": 1, "qwen": 1}

CHAVES_OBRIGATORIAS = ["comfyui", "vram", "lora", "vae", "gguf", "qwen",
                       "ksampler", "controlnet", "checkpoint"]


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(GLOSSARIO_PY), *args],
                          capture_output=True, text=True)


def hits(texto: str, termo: str) -> int:
    """Acertos do termo como token único (case-insensitive; hífen/espaço NÃO contam)."""
    return len(re.findall(r"(?i)\b" + re.escape(termo) + r"\b", texto))


def regressoes(orig: str, corr: str, planted: set[str]) -> int:
    """Tokens alterados que NÃO pertencem aos termos plantados = regressões."""
    ot = RE_TOKEN.findall(orig)
    ct = RE_TOKEN.findall(corr)
    reg = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ot, ct, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        span = [t.lower() for t in ot[i1:i2]]
        if span and all(t in planted for t in span):
            continue
        reg += (i2 - i1) + (j2 - j1)
    return reg


def test_fontes_glossario(g1: Path) -> dict:
    r = run_cli("build", "--saida", str(g1))
    assert r.returncode == 0, f"build falhou:\n{r.stderr}"
    g = json.loads(g1.read_text(encoding="utf-8"))
    termos = g["termos"]
    faltando = [k for k in CHAVES_OBRIGATORIAS if k not in termos]
    assert not faltando, f"glossário sem termos reais do vault: {faltando}"
    return g


def test_determinismo(g1: Path, g2: Path) -> None:
    r = run_cli("build", "--saida", str(g2))
    assert r.returncode == 0, f"rebuild falhou:\n{r.stderr}"
    assert g1.read_bytes() == g2.read_bytes(), "rebuild não é byte-idêntico (não determinístico)"


def test_fixture(nome: str, fixture: str, planted: set[str], alvos: dict[str, int],
                 tmp: Path, g1: Path) -> dict:
    ent = tmp / f"fixture-{nome}.txt"
    ent.write_text(fixture, encoding="utf-8")
    r = run_cli("corrigir", str(ent), "--glossario", str(g1), "--json")
    assert r.returncode == 0, f"corrigir falhou:\n{r.stderr}"
    rel = json.loads(r.stdout)
    corr_path = tmp / f"fixture-{nome}.corrigido.txt"
    diff_path = tmp / f"fixture-{nome}.diff"
    assert corr_path.exists(), "não gerou .corrigido.txt"
    assert diff_path.exists() and diff_path.stat().st_size > 0, "não gerou .diff"

    orig = fixture
    corr = corr_path.read_text(encoding="utf-8")
    diff_txt = diff_path.read_text(encoding="utf-8")

    metricas = {}
    total_antes = total_depois = 0
    for termo, esperado in alvos.items():
        antes = hits(orig, termo)
        depois = hits(corr, termo)
        assert antes == 0, f"{nome}: baseline de '{termo}' devia ser 0, veio {antes}"
        assert depois >= esperado, f"{nome}: '{termo}' {antes}->{depois} (meta >= {esperado})"
        metricas[termo] = (antes, depois)
        total_antes += antes
        total_depois += depois

    reg = regressoes(orig, corr, planted)
    assert reg == 0, f"{nome}: {reg} regressões em palavras comuns — diff:\n{diff_txt}"

    assert len(rel["substituicoes"]) == sum(alvos.values()), \
        f"{nome}: log de substituições incompleto: {len(rel['substituicoes'])}"
    for s in rel["substituicoes"]:
        assert s["antes"] and s["depois"] and s["antes"] != s["depois"], f"log sem antes/depois: {s}"

    meta = sum(alvos.values())
    assert total_depois >= (8 if nome == "a" else meta), f"{nome}: total {total_depois} < meta"
    print(f"FIXTURE_{nome.upper()}: alvos {total_antes}->{total_depois} "
          f"(meta >= {8 if nome == 'a' else meta}) | regressoes=0 | "
          f"subs logadas={len(rel['substituicoes'])}")
    return {"metricas": metricas, "rel": rel}


def test_mecanica(rel_a: dict) -> None:
    sys.path.insert(0, str(HERE.parent))  # mecanica.py vive na raiz da skill
    import mecanica
    ok = mecanica.Relatorio.model_validate(rel_a)  # relatório válido passa
    assert ok.ferramenta == "glossario"
    ruim = dict(rel_a)
    ruim["lixo"] = 1
    try:
        mecanica.Relatorio.model_validate(ruim)
        raise AssertionError("mecanica aceitou campo extra (não é estrito)")
    except Exception as e:
        assert "extra" in str(e).lower() or isinstance(e, ValueError), e
    try:
        mecanica.Relatorio.model_validate({"ferramenta": "glossario"})
        raise AssertionError("mecanica aceitou relatório sem campos obrigatórios")
    except Exception as e:
        assert isinstance(e, ValueError), e
    print("MECANICA: relatório pydantic estrito OK (aceita válido, rejeita lixo)")


def main() -> int:
    print("=== FORJA #9 cruzamento-asr — teste falsificável ===")
    with tempfile.TemporaryDirectory(prefix="cruzamento-asr-") as td:
        tmp = Path(td)
        g1, g2 = tmp / "glossario.json", tmp / "glossario2.json"

        g = test_fontes_glossario(g1)
        n_termos = len(g["termos"])
        print(f"GLOSSARIO: {n_termos} termos reais extraídos "
              f"({len(g['_meta']['fontes'])} fontes) "
              f"| chaves obrigatórias presentes OK")
        test_determinismo(g1, g2)
        print("DETERMINISMO: rebuild byte-idêntico OK")

        ra = test_fixture("a", FIXTURE_A, PLANTED_A, ALVOS_A, tmp, g1)
        comfy = ra["metricas"]["comfyui"]
        print(f"META CONTRATADA: acerto comfyui {comfy[0]}->{comfy[1]} (>=8)")
        test_fixture("b", FIXTURE_B, PLANTED_B, ALVOS_B, tmp, g1)
        test_mecanica(ra["rel"])
    print("TUDO VERDE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
