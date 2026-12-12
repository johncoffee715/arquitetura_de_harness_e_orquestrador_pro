#!/usr/bin/env python3
"""test_regressao_golden.py — REGRESSÕES MEDIDAS em transcritos reais (fix de produção).

Falsificação empírica do corretor (evidência no vault):
  - aprendizados/2026-09-30_gm-Hhey8XwowEA.md (Delta 2): corretor NET-NEGATIVO no golden —
    ~75% das substituições eram degradações: timestamps "1106"->"R106" (dígito casado com
    ID de regra), "pull request"->"Full request", "Em 10 minutos"->"E-010 minutos",
    "decisões"->"decisoes" (typo do vault imposto como alvo), "de novo"->"LENOVO".
  - aprendizados/2026-09-30_gm-hFjJ_woQ9Q8.md (D5): "fácil"->FAIL, "grupo"->GRPO,
    "site"->LITE — falsifica o claim de que "blocklist nunca é fonte".

5 guardas contratados neste fix:
  G1 dígito   — origem ou alvo com dígito => NUNCA substitui (mata timestamps/quantidades:
                1106.60->R106.60, Em 10->E-010, de 20->D820, leva->L2VA).
  G2 caixa    — proximidade com alvo CAIXA-ALTA pura exige casamento EXATO pós strip de
                acentos (grupo≠GRPO, fácil≠FAIL, importantes≠IMPORTANTE, Rive≠RIFE);
                'lorá'->LoRA (d=0 pós acento+caixa) SEGUE passando.
  G3 blocklist — fontes PT/EN comuns medidas nunca são origem (horas, fácil, grupo, site,
                pull, acho, fale, esqueci, medo, fico, novo, ha, cost, mini, bacana, guia,
                melhor, importantes, leva) e alvos palavra-comum (acao, fase, full,
                importante, rapido, esqueca, banana, guide, jamais, melhores) saem do
                índice — 'comfy ui'->ComfyUI segue por merge de bigrama, não por fuzzy.
  G4 higiene  — canonical ASCII-fold de palavra PT ('decisoes'/'principio', typos de path
                do vault) passa a ser a forma ACENTUADA: PT correto nunca é desacentuado.
  G5 métrica  — relatório expõe regressoes_estimadas (substituições com fonte PT-comum).

Casos-guia que DEVEM seguir passando: lorá->LoRA, comfy ui->ComfyUI, vi ram->VRAM,
quen->Qwen, Grock->Grok, Spect Driven->spec-driven, Open Code->opencode,
System On->System-One, váe->VAE, gg uf->GGUF, k sampler->KSampler.

Uso: python3 test_regressao_golden.py   (ou: pytest -q test_regressao_golden.py)
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
RAIZ_SKILL = HERE.parent
GLOSSARIO_PY = RAIZ_SKILL / "tooling" / "glossario.py"
for _p in (str(RAIZ_SKILL), str(RAIZ_SKILL / "tooling")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import glossario as G  # noqa: E402
import mecanica  # noqa: E402

VAULT_TRANSCRITOS = Path(
    "{{WORKSPACE}}/cerebro com IA/pipeline/"
    "2026-09-29-hefesto-granmestre-audit/transcritos")


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(GLOSSARIO_PY), *args],
                           capture_output=True, text=True)


def _termo(canonical: str, classe: str = "acronimo", freq: int = 40) -> dict:
    return {"canonical": canonical, "classe": classe, "freq": freq}


def _gloss(d: dict) -> dict:
    """Dicionário fiel ao glossário real medido (poison + keepers), por norm_key."""
    return {G.norm_key(k): v for k, v in d.items()}


def _subs(texto: str, termos: dict) -> tuple[str, list[dict]]:
    novo, subs, _, _ = G.corrigir_texto(texto, termos)
    return novo, subs


# ---------------------------------------------------------------------------
# G1 — guard dígito: números (timestamps, quantidades, IDs) são intocáveis
# ---------------------------------------------------------------------------
G1_TERMS = _gloss({
    "R106": _termo("R106"), "R107": _termo("R107"), "E-010": _termo("E-010"),
    "E-011": _termo("E-011"), "100K": _termo("100K"), "125B": _termo("125B"),
    "128K": _termo("128K"), "L2VA": _termo("L2VA"), "D820": _termo("D820"),
    "LoRA": _termo("LoRA", "no"),   # caso-guia: sem dígito, segue vivo
})
G1_TXT = (
    "[ 1106.60 - 1107.20 ] o resultado de entrega do Grok 4.5\n"
    "Em 10 minutos ele gastou lá mais quase 25% do plano\n"
    "cerca de 20 análises dentro de cada artigo\n"
    "leva dezenas e centenas de mil segundos\n"
    "Ela treinou um lorá novo com dataset\n"
)


def test_g1_digito_nunca_substitui() -> None:
    novo, subs = _subs(G1_TXT, G1_TERMS)
    for intacto in ("1106.60", "1107.20", "Em 10 minutos", "de 20 análises",
                    "leva dezenas"):
        assert intacto in novo, f"G1: '{intacto}' foi corrompido — subs: {subs}"
    for s in subs:  # nem origem nem alvo pode conter dígito
        assert not any(c.isdigit() for c in s["antes"] + s["depois"]), \
            f"G1: substituição com dígito escapou: {s}"
    assert "lorá" not in novo and "LoRA" in novo, "G1 matou o caso-guia lorá->LoRA"


# ---------------------------------------------------------------------------
# G2 — guard caixa/acento: alvo CAIXA-ALTA em proximidade exige casamento EXATO
# ---------------------------------------------------------------------------
G2_TERMS = _gloss({
    "FAIL": _termo("FAIL"), "GRPO": _termo("GRPO"), "LITE": _termo("LITE"),
    "LENOVO": _termo("LENOVO"), "IMPORTANTE": _termo("IMPORTANTE"),
    "FIFO": _termo("FIFO"), "CEDO": _termo("CEDO"), "RIFE": _termo("RIFE"),
    "PSIC": _termo("PSIC"),
    "LoRA": _termo("LoRA", "no"), "Qwen": _termo("Qwen", "termo"),  # casos-guia
})
G2_TXT = (
    "entrar no nosso grupo do WhatsApp\n"
    "fica muito mais fácil para você criar coisas\n"
    "analisar os dados do site de SEO\n"
    "pode ser feito de novo e denovo\n"
    "umas das coisas mais importantes\n"
    "eu fico com medo do que vai acontecer\n"
    "não façam isso, Rive Colders\n"
    "de PSIC e DPSIC V4\n"
    "Ela treinou um lorá e o quen image\n"
)


def test_g2_caixa_e_acento_exigem_casamento_exato() -> None:
    novo, subs = _subs(G2_TXT, G2_TERMS)
    for intacto in ("grupo", "fácil", "site", "de novo", "denovo", "importantes",
                    "fico", "medo", "Rive", "DPSIC"):
        assert intacto in novo, f"G2: '{intacto}' foi degradado — subs: {subs}"
    # casos-guia: d=0 pós strip de acentos/caixa e alvo não-all-caps SEGUEM
    assert "lorá" not in novo and "LoRA" in novo, "G2 matou lorá->LoRA (d=0)"
    assert "quen" not in novo and "Qwen" in novo, "G2 matou quen->Qwen"


# ---------------------------------------------------------------------------
# G3 — blocklist: fontes comuns medidas + alvos palavra-comum fora do índice
# ---------------------------------------------------------------------------
G3_TERMS = _gloss({
    "Full": _termo("Full"), "Esqueça": _termo("Esqueça"), "Ação": _termo("Ação"),
    "Fase": _termo("Fase"), "rápido": _termo("rápido"), "LoRAs": _termo("LoRAs", "no"),
    "jamais": _termo("jamais", "termo"), "melhores": _termo("melhores", "termo"),
    "importantes": _termo("importantes", "termo"), "Guide": _termo("Guide"),
    "Banana": _termo("Banana"), "MIPI": _termo("MIPI"), "POST": _termo("POST"),
    "ComfyUI": _termo("ComfyUI", "no"), "Grok": _termo("Grok"),  # casos-guia
})
G3_TXT = (
    "o caminho é fazer o pull request para a main\n"
    "eu esqueci e esqueço tudo de novo\n"
    "eu acho que sim\n"
    "Yala fale comigo\n"
    "ele usou a API do Google e a API é paga\n"
    "cinco horas de trabalho\n"
    "há mais 10 anos\n"
    "melhor os resultados\n"
    "importante se pensar bem\n"
    "um guia de uso\n"
    "isto é bacana\n"
    "um mini painel\n"
    "quanto cost no total\n"
    "o comfy ui e o Grock\n"
)


def test_g3_blocklist_fontes_e_alvos_comuns() -> None:
    novo, subs = _subs(G3_TXT, G3_TERMS)
    for intacto in ("pull request", "esqueci", "esqueço", "acho", "fale",
                    "API do Google", "horas", "há mais 10 anos", "melhor os",
                    "importante se", "guia de", "bacana", "mini", "cost"):
        assert intacto in novo, f"G3: '{intacto}' foi degradado — subs: {subs}"
    # casos-guia: merge de bigrama e marca própria SEGUEM (não são palavra comum)
    assert "comfy ui" not in novo and "ComfyUI" in novo, "G3 matou comfy ui->ComfyUI"
    assert "Grock" not in novo and "Grok" in novo, "G3 matou Grock->Grok"


# ---------------------------------------------------------------------------
# G4 — higiene do glossário-fonte: fold×acento ambíguo nunca vira alvo
# ---------------------------------------------------------------------------
def test_g4_canonico_acentuado_mata_typo_de_vault(tmp_path: Path) -> None:
    f1 = tmp_path / "nota1.md"
    f1.write_text(("caminho aprendizados/decisoes/wiki\n" * 12) + ("decisões\n" * 9),
                  encoding="utf-8")
    f2 = tmp_path / "nota2.md"
    f2.write_text(("o principio\n" * 15) + ("princípio\n" * 5)
                  + ("VRAM\n" * 25) + ("LoRA\n" * 20), encoding="utf-8")
    termos = G.construir_glossario([f1, f2])["termos"]

    # fold×acento ambíguos: a chave SAI do glossário (abstenção — nunca alvo)
    assert G.norm_key("decisões") not in termos, \
        "G4: 'decisoes' (path do vault) é alvo — pode desacentuar PT correto"
    assert G.norm_key("princípio") not in termos, \
        "G4: 'principio' é alvo — pode desacentuar PT correto"
    # grafia técnica e acentuada majoritária seguem por frequência
    assert termos[G.norm_key("LoRA")]["canonical"] == "LoRA"
    assert termos[G.norm_key("VRAM")]["canonical"] == "VRAM"

    # PT correto NÃO é desacentuado (o bug medido: 'decisões'->'decisoes')
    novo, subs = _subs("as decisões do princípio", termos)
    assert "decisões" in novo and "princípio" in novo, \
        f"G4 desacentuou PT correto: {subs}"
    assert not subs, f"G4 substituiu em texto correto: {subs}"
    # e o typo genuíno também não é 'corrigido' para nada (abstenção, não troca)
    novo2, subs2 = _subs("as decisoes e o principio errado", termos)
    assert "decisoes" in novo2 and "principio" in novo2, \
        f"G4 opinou em grafia ambígua: {subs2}"
    assert not subs2, f"G4 opinou em grafia ambígua: {subs2}"


# ---------------------------------------------------------------------------
# G5 — métrica de regressão no relatório (transparência R29)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def glossario_golden(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("golden-gl") / "glossario.json"
    r = run_cli("build", "--saida", str(p))
    assert r.returncode == 0, f"build falhou: {r.stderr}"
    return p


def test_g5_regressoes_estimadas_no_relatorio(tmp_path: Path,
                                              glossario_golden: Path) -> None:
    ent = tmp_path / "metrica.txt"
    ent.write_text("O comfy ui roda e o vi ram estourou\n", encoding="utf-8")
    r = run_cli("corrigir", str(ent), "--glossario", str(glossario_golden), "--json")
    assert r.returncode == 0, f"corrigir falhou: {r.stderr}"
    rel = json.loads(r.stdout)
    m = rel["metricas"]
    assert "regressoes_estimadas" in m, "G5: métrica ausente do relatório"
    # 'vi' é PT comum (blocklist) como fonte => estimativa >= 1 (transparência)
    assert m["regressoes_estimadas"] >= 1, f"G5: {m}"
    mecanica.Relatorio.model_validate(rel)  # quarteto estrito aceita o campo novo


# ---------------------------------------------------------------------------
# Golden real — pares .txt medidos do pipeline granmestre-audit (vault)
# ---------------------------------------------------------------------------
POISON = {
    "Hhey8XwowEA": [r"\bFull request\b", r"\bR10[67]\b", r"\bE-0\d{2}\b",
                    r"\b100K\b", r"\b125B\b", r"\b128K\b", r"\bLENOVO\b",
                    r"\bLoRAs\b", r"\bEsqueça\b", r"\bdecisoes\b",
                    r"\bprincipio\b", r"\bLITE\b", r"\bRIFE\b", r"\bPSIC\b"],
    "hFjJ_woQ9Q8": [r"\bGRPO\b", r"\bFAIL\b", r"\bLITE\b", r"\bIMPORTANTE\b",
                    r"\bdecisoes\b", r"\brelevancia\b", r"\bL2VA\b", r"\bD820\b",
                    r"\bFIFO\b", r"\bCEDO\b", r"\bAção\b", r"\bFase\b"],
    "I32Hy4AH_Bs": [r"\bEsqueça\b", r"\bLENOVO\b", r"\bPOST\b", r"\bMIPI\b",
                    r"\bBanana\b", r"\bGuide\b", r"\bGRPO\b", r"\bFIFO\b",
                    r"\btitulo\b", r"\bjamais 10 anos\b"],
}
KEEPERS = {
    "Hhey8XwowEA": [(r"\bspec-driven\b", 1), (r"\bGrok\b", 7), (r"\bopencode\b", 4),
                    (r"\bOpenSpec\b", 2), (r"\bDFlash\b", 1), ("1106.60", 1),
                    ("Em 10 minutos", 1)],
    "hFjJ_woQ9Q8": [(r"\bSystem-One\b", 1), (r"\bGrok\b", 1), ("leva dezenas", 1)],
    "I32Hy4AH_Bs": [("open-source", 1), ("título", 1), ("há mais 10 anos", 1)],
}


def _conta(texto: str, padrao: str) -> int:
    return len(re.findall(padrao, texto))


@pytest.mark.parametrize("vid", sorted(POISON))
def test_golden_real_sem_regressoes(vid: str, tmp_path: Path,
                                    glossario_golden: Path) -> None:
    orig_path = VAULT_TRANSCRITOS / f"{vid}.txt"
    if not orig_path.is_file():
        pytest.skip(f"transcrito real ausente: {orig_path}")
    ent = tmp_path / f"{vid}.txt"  # cópia: o CLI escreve ao lado da entrada
    shutil.copy(orig_path, ent)
    r = run_cli("corrigir", str(ent), "--glossario", str(glossario_golden), "--json")
    assert r.returncode == 0, f"corrigir falhou: {r.stderr}"
    novo = (tmp_path / f"{vid}.corrigido.txt").read_text(encoding="utf-8")
    original = orig_path.read_text(encoding="utf-8")

    for padrao in POISON[vid]:
        if re.search(padrao, original):
            continue  # veneno legítimo no original não é assert de regressão
        assert not re.search(padrao, novo), \
            f"{vid}: regressão medida AINDA VIVA no corrigido: {padrao}"
    for padrao, minimo in KEEPERS[vid]:
        assert _conta(novo, padrao) >= minimo, \
            f"{vid}: correção real perdida: '{padrao}' " \
            f"({ _conta(novo, padrao)} < {minimo})"


def main() -> int:
    print("=== cruzamento-asr — regressões medidas (golden real + guardas) ===")
    with tempfile.TemporaryDirectory(prefix="cruzamento-regressao-") as td:
        tmp = Path(td)
        gt = tmp / "glossario.json"
        r = run_cli("build", "--saida", str(gt))
        assert r.returncode == 0, r.stderr
        for nome, fn in [
            ("G1 dígito", test_g1_digito_nunca_substitui),
            ("G2 caixa/acento", test_g2_caixa_e_acento_exigem_casamento_exato),
            ("G3 blocklist", test_g3_blocklist_fontes_e_alvos_comuns),
        ]:
            fn()
            print(f"PASS {nome}")
        d4 = tmp / "g4"
        d4.mkdir()
        test_g4_canonico_acentuado_mata_typo_de_vault(d4)
        print("PASS G4 higiene do glossário")
        d5 = tmp / "g5"
        d5.mkdir()
        test_g5_regressoes_estimadas_no_relatorio(d5, gt)
        print("PASS G5 métrica regressoes_estimadas")
        for vid in sorted(POISON):
            dv = tmp / vid
            dv.mkdir()
            test_golden_real_sem_regressoes(vid, dv, gt)
            print(f"PASS golden real {vid}")
    print("TUDO VERDE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
