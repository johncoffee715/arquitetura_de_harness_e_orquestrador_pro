#!/usr/bin/env python3
"""test_language_gate.py — FIX DE PRODUÇÃO V2→V3 (2026-09-30): EN sangra no corretor.

Falsificação empírica (3 notas do vault, medido ao vivo com glossario.py V2):
  - aprendizados/2026-09-30_gm-tV4VJpnXbPs.md (Delta 1): 16 subs, 15 regressões
    em transcript EN — "so we"->sobe, "run it"->RunID ×4, "an AI"->ANSI,
    "now as"->novas, "to be"->sobe, "show"->Shot, "Okay"->CKay,
    "window"->Windows, "typed"->Type-C; regressoes_estimadas contou 6 de ~15
    (métrica cega p/ function words EN).
  - aprendizados/2026-09-30_gm-2HZOBs4sJlQ.md (Delta 1): merge path vivo em
    EN pós-fix G1-G5 — dois×9 ("do it"), audit×9 ("add it"/"and it"),
    SORT×11 ("so it"), CKay×10, Shot×13, OSes×3, sobe×23.
  - aprendizados/2026-09-30_gm-vvHkFbjJf8A.md (D6): glossário ENVENENADO por
    transcritos corrompidos ingeridos — canonicals "MUCHO"/"ImageN"/"OSes"
    canonizados de citações de lixo ASR (loop auto-reforçante); e alvo PT em
    texto EN: "camera"->"câmera" ×5 (PT-ização de transcript inglês).

Guardas contratados neste fix (V3):
  L1 language-gate — detector de idioma dominante (marcadores PT vs EN,
     threshold documentado: >=16 hits e >=10× o outro; senão inseguro).
     EN => modo ULTRA-CONSERVADOR: só casamento EXATO casefold (normaliza +
     merge d=0); SEM edit-distance (proximidade e merge d=1 mortos) e SEM
     alvo de grafia PT/ES (canonical acentuado sem caixa técnica).
     PT/inseguro => regras atuais (inseguro = PT-conservador).
  L2 fonte-limpa  — rebuild EXCLUI transcritos (pipeline/, transcritos/,
     *transcricao*, *.corrigido.txt) e PURGA canonicals lixo medidos
     (MUCHO/ImageN/OSes/CKay/confyui) do cache: o glossário NÃO se alimenta
     de ASR — fonte = aprendizados/wiki/skills humano-curados.
  L3 métrica bilingue — blocklist engordada com function words EN medidos
     (it/we/an/be/run/need/most/show/okay/window/...) + PT comuns que a caixa
     alta de diffs canonizou (sobe/dois/novas/morto): nunca fonte nem alvo;
     regressoes_estimadas conta PT+EN.
  L4 veredito      — relatório ganha idioma_detectado + modo (mecanica.py e
     schema.gbnf em paridade — quarteto R85).

Casos-guia que DEVEM seguir passando (modo PT): lorá->LoRA, comfy ui->ComfyUI,
vi ram->VRAM, quen->Qwen, Grock->Grok, open spec->OpenSpec, Open Code->opencode;
no modo EN: comfy ui->ComfyUI e web mcp->WebMCP (merge d=0 EXATO) seguem vivos.

Uso: python3 test_language_gate.py   (ou: pytest -q test_language_gate.py)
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

EN_VIDS = ["2HZOBs4sJlQ", "tV4VJpnXbPs", "vvHkFbjJf8A"]      # transcripts INGLESES medidos
PT_VIDS = ["Hhey8XwowEA", "I32Hy4AH_Bs", "hFjJ_woQ9Q8"]      # transcripts PORTUGUESES (golden)

# ---------------------------------------------------------------------------
# L1/L2/L3/L4 — veneno medido nos pares reais (regex; se o ORIGINAL já contém
# o padrão, o assert é pulado — veneno legítimo não é regressão)
# ---------------------------------------------------------------------------
POISON_EN = {
    "tV4VJpnXbPs": [r"\bRunID\b", r"\bANSI\b", r"\bsobe\b", r"\bnovas\b",
                    r"\bCKay\b", r"\bShot\b", r"\bType-C\b"],
    "2HZOBs4sJlQ": [r"\bANSI\b", r"\bsobe\b", r"\bCKay\b", r"\bShot\b",
                    r"\bType-C\b", r"\bdois\b", r"\baudit\b", r"\bSORT\b",
                    r"\bOSes\b", r"\bPAGent\b", r"\bOpenMed\b", r"\bMUCHO\b"],
    "vvHkFbjJf8A": [r"\bCKay\b", r"\bShot\b", r"\bOSes\b", r"\bmorto\b",
                    r"\bcâmera\b", r"\bconfyui\b", r"\bCDANs\b", r"\bMELT\b",
                    r"\bPower\b", r"\bGenerate\b", r"\bEdit\b", r"\bPROBLEMS\b",
                    r"\bfora\b", r"\bImageN\b", r"\bMUCHO\b", r"\bFEED\b",
                    r"\bLITE\b", r"\bPROBABLE\b", r"\bC-LIB\b", r"\bFase\b"],
}
# Fontes EN comuns medidas que DEVEM continuar no texto (o corretor cala)
INTACTOS_EN = {
    "tV4VJpnXbPs": ["run it", "so we", "to be", "an AI", "ow as", "show",
                    "window", "typed"],
    "2HZOBs4sJlQ": ["do it", "add it", "so it", "and it", "ones", "show",
                    "much"],
    "vvHkFbjJf8A": ["uses", "club", "camera", "show", "Okay", "edits",
                    "lower", "generated", "more to"],
}
# Correções LEGÍTIMAS que seguem vivas no modo EN (merge d=0 EXATO)
KEEPERS_EN = {
    "tV4VJpnXbPs": [(r"\bsetup\b", 1)],
    "2HZOBs4sJlQ": [(r"\bWebMCP\b", 10), (r"\bbrowser-use\b", 2),
                    (r"\breadOnlyHint\b", 1)],
    "vvHkFbjJf8A": [(r"\bComfyUI\b", 1), (r"\bLinkedIn\b", 1)],
}
# Canonicals lixo colhidos de transcritos corrompidos (D6 gm-vvHkFbjJf8A):
# purgados do cache reconstruído — a chave inteira sai do glossário.
POISON_CANONICALS = ["MUCHO", "ImageN", "OSes", "CKay", "confyui"]


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(GLOSSARIO_PY), *args],
                           capture_output=True, text=True)


def _termo(canonical: str, classe: str = "acronimo", freq: int = 40) -> dict:
    return {"canonical": canonical, "classe": classe, "freq": freq}


def _gloss(d: dict) -> dict:
    return {G.norm_key(k): v for k, v in d.items()}


def _subs(texto: str, termos: dict, modo: str | None = None):
    novo, subs, _, _ = G.corrigir_texto(texto, termos, modo=modo)
    return novo, subs


def _conta(texto: str, padrao: str) -> int:
    return len(re.findall(padrao, texto))


@pytest.fixture(scope="module")
def glossario_golden(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("lang-gate-gl") / "glossario.json"
    r = run_cli("build", "--saida", str(p))
    assert r.returncode == 0, f"build falhou: {r.stderr}"
    return p


# ---------------------------------------------------------------------------
# L1 — detector de idioma (marcadores PT vs EN, threshold documentado)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("vid", EN_VIDS)
def test_detector_marca_transcripts_en_reais(vid: str) -> None:
    f = VAULT_TRANSCRITOS / f"{vid}.txt"
    if not f.is_file():
        pytest.skip(f"transcrito real ausente: {f}")
    idioma, stats = G.detectar_idioma(f.read_text(encoding="utf-8"))
    assert idioma == "en", \
        f"{vid}: transcript EN detectado como {idioma} ({stats}) — language-gate cego"


@pytest.mark.parametrize("vid", PT_VIDS)
def test_detector_marca_transcripts_pt_reais(vid: str) -> None:
    f = VAULT_TRANSCRITOS / f"{vid}.txt"
    if not f.is_file():
        pytest.skip(f"transcrito real ausente: {f}")
    idioma, stats = G.detectar_idioma(f.read_text(encoding="utf-8"))
    assert idioma == "pt", \
        f"{vid}: transcript PT detectado como {idioma} ({stats}) — falso positivo EN"


def test_detector_threshold_documentado() -> None:
    """Curto demais (sem 16 marcadores) => inseguro => PT-conservador."""
    idioma, _ = G.detectar_idioma("O comfy ui roda o workflow na GPU local")
    assert idioma == "inseguro", "texto curto deve cair no fallback conservador"


# ---------------------------------------------------------------------------
# L1 — modo EN ultra-conservador: unitário com glossário fiel ao medido
# ---------------------------------------------------------------------------
# espelha entradas REAIS do glossario.json V2 (classes medidas no vault)
GLOSS_EN_POISON = _gloss({
    "RunID": _termo("RunID", "no", 20), "ANSI": _termo("ANSI", freq=8),
    "SORT": _termo("SORT", freq=15), "dois": _termo("dois", freq=98),
    "sobe": _termo("sobe", freq=51), "novas": _termo("novas", freq=29),
    "audit": _termo("audit", freq=70), "câmera": _termo("câmera", "termo", 52),
    "ComfyUI": _termo("ComfyUI", "no"), "VRAM": _termo("VRAM"),
})
EN_TXT = ("we are going to run it and so we show an AI do it so it now as "
          "camera comf the typed okay club uses edits lower more to be")


def test_modo_en_ultra_conservador_mata_regressoes_medidas() -> None:
    """EN => SEM edit-distance e SEM alvo PT/ES: só casamento EXATO casefold."""
    novo, subs = _subs(EN_TXT, GLOSS_EN_POISON, modo="en")
    for alvo in ("RunID", "ANSI", "SORT", "dois", "sobe", "novas", "audit",
                 "câmera"):
        assert alvo not in novo, f"modo en ainda corrige para '{alvo}': {subs}"
    # fontes EN comuns intocadas (o corretor CALA no que não é garble técnico)
    for intacto in ("run it", "so we", "an AI", "do it", "so it", "now as",
                    "camera", "typed", "okay", "club", "uses", "edits",
                    "lower", "more to", "to be"):
        assert intacto in novo, f"modo en degradou '{intacto}': {subs}"
    # d=0 EXATO de termo técnico SEGUE vivo no modo EN
    novo2, _ = _subs("the comfy ui and web mcp run", GLOSS_EN_POISON, modo="en")
    assert "ComfyUI" in novo2, "modo en matou merge EXATO comfy ui->ComfyUI (d=0)"


def test_modo_pt_regras_atuais_preservadas() -> None:
    """PT/inseguro => regras atuais: casos-guia do golden seguem vivos."""
    novo, subs = _subs("O comfy ui e o vi ram com o quen e o lorá",
                       _gloss({"ComfyUI": _termo("ComfyUI", "no"),
                               "VRAM": _termo("VRAM"),
                               "Qwen": _termo("Qwen", "termo"),
                               "LoRA": _termo("LoRA", "no")}), modo="pt")
    assert "ComfyUI" in novo and "VRAM" in novo, f"modo pt perdeu merge: {subs}"
    assert "Qwen" in novo and "LoRA" in novo, f"modo pt perdeu proximidade: {subs}"


# ---------------------------------------------------------------------------
# L1 — golden real: os 3 transcripts EN do pipeline granmestre-audit
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("vid", EN_VIDS)
def test_golden_en_sem_regressoes(vid: str, tmp_path: Path,
                                  glossario_golden: Path) -> None:
    orig_path = VAULT_TRANSCRITOS / f"{vid}.txt"
    if not orig_path.is_file():
        pytest.skip(f"transcrito real ausente: {orig_path}")
    ent = tmp_path / f"{vid}.txt"
    shutil.copy(orig_path, ent)
    r = run_cli("corrigir", str(ent), "--glossario", str(glossario_golden),
                "--json")
    assert r.returncode == 0, f"corrigir falhou: {r.stderr}"
    rel = json.loads(r.stdout)
    novo = (tmp_path / f"{vid}.corrigido.txt").read_text(encoding="utf-8")
    original = orig_path.read_text(encoding="utf-8")
    assert rel["metricas"]["modo"] == "en", \
        f"{vid}: CLI não entrou em modo EN: {rel['metricas']}"

    for padrao in POISON_EN[vid]:
        if re.search(padrao, original):
            continue  # veneno legítimo no original não é assert de regressão
        assert not re.search(padrao, novo), \
            f"{vid}: regressão medida AINDA VIVA no corrigido EN: {padrao}"
    for intacto in INTACTOS_EN[vid]:
        assert intacto in novo, \
            f"{vid}: fonte comum EN '{intacto}' sumiu do corrigido (regressão)"
    for padrao, minimo in KEEPERS_EN[vid]:
        assert _conta(novo, padrao) >= minimo, \
            f"{vid}: correção legítima perdida no modo EN: '{padrao}' " \
            f"({_conta(novo, padrao)} < {minimo})"
    mecanica.Relatorio.model_validate(rel)  # quarteto estrito aceita campos novos


# ---------------------------------------------------------------------------
# L2 — fonte-limpa: glossário NÃO se alimenta de ASR (purge do envenenamento)
# ---------------------------------------------------------------------------
def test_fonte_filtra_transcritos_do_pipeline() -> None:
    """coletar_fontes EXCLUI transcritos (pipeline/, transcritos/, *transcricao*,
    *.corrigido.txt) mesmo que o glob os alcance — são a ENTRADA, não fonte."""
    fontes = G.coletar_fontes([str(VAULT_TRANSCRITOS / "*.txt")])
    vazadas = [f for f in fontes if "transcrit" in str(f).lower()
               or "pipeline" in f.parts]
    assert not vazadas, f"transcritos vazaram como fonte do glossário: {vazadas}"


def test_cache_reconstruido_sem_canonicals_lixo(glossario_golden: Path) -> None:
    """Purge (D6 gm-vvHkFbjJf8A): MUCHO/ImageN/OSes/CKay/confyui são lixo de
    ASR canonizado por citações de transcritos corrompidos — não podem estar
    no cache reconstruído (loop auto-reforçante morto na origem)."""
    g = json.loads(glossario_golden.read_text(encoding="utf-8"))
    termos = g["termos"]
    for canon in POISON_CANONICALS:
        chave = G.norm_key(canon)
        assert chave not in termos, \
            f"canonical lixo '{canon}' (chave '{chave}') no cache: {termos.get(chave)}"


# ---------------------------------------------------------------------------
# L3 — métrica bilingue: regressoes_estimadas conta PT + EN
# ---------------------------------------------------------------------------
def test_metrica_bilingue_conta_pt_e_en() -> None:
    """'run id'->RunID (fonte EN 'run') + 'vi ram'->VRAM (fonte PT 'vi'):
    a métrica conta os DOIS — cegueira para EN era o achado do Delta 1."""
    termos = _gloss({"RunID": _termo("RunID", "no", 20),
                     "VRAM": _termo("VRAM")})
    texto = "o run id do boot e o vi ram estourou"
    _, subs = _subs(texto, termos, modo="pt")
    subs_feitas = {(s["antes"], s["depois"]) for s in subs}
    assert ("run id", "RunID") in subs_feitas, f"merge d=0 não disparou: {subs}"
    assert ("vi ram", "VRAM") in subs_feitas, f"keeper vi ram morreu: {subs}"
    n = G._contar_regressoes_estimadas(subs)
    assert n >= 2, \
        f"regressoes_estimadas cega p/ EN: contou {n} de 2 (run=EN, vi=PT): {subs}"


# ---------------------------------------------------------------------------
# L4 — veredito: idioma_detectado + modo no relatório (quarteto em paridade)
# ---------------------------------------------------------------------------
def test_relatorio_idioma_e_modo(tmp_path: Path, glossario_golden: Path) -> None:
    f = VAULT_TRANSCRITOS / "tV4VJpnXbPs.txt"
    if not f.is_file():
        pytest.skip(f"transcrito real ausente: {f}")
    ent = tmp_path / "en.txt"
    shutil.copy(f, ent)
    r = run_cli("corrigir", str(ent), "--glossario", str(glossario_golden),
                "--json")
    assert r.returncode == 0, r.stderr
    rel = json.loads(r.stdout)
    m = rel["metricas"]
    assert m["idioma_detectado"] == "en", f"idioma_detectado ausente/errado: {m}"
    assert m["modo"] == "en", f"modo ausente/errado: {m}"
    mecanica.Relatorio.model_validate(rel)  # mecanica em paridade (extra=forbid)


def main() -> int:
    print("=== cruzamento-asr — language-gate + fonte-limpa + métrica bilingue (V3) ===")
    with tempfile.TemporaryDirectory(prefix="cruzamento-lang-") as td:
        tmp = Path(td)
        gt = tmp / "glossario.json"
        r = run_cli("build", "--saida", str(gt))
        assert r.returncode == 0, r.stderr
        for vid in EN_VIDS:
            d = tmp / vid
            d.mkdir()
            test_detector_marca_transcripts_en_reais(vid)
            test_golden_en_sem_regressoes(vid, d, gt)
            print(f"PASS detector+golden EN {vid}")
        for vid in PT_VIDS:
            test_detector_marca_transcripts_pt_reais(vid)
            print(f"PASS detector PT {vid}")
        test_detector_threshold_documentado()
        print("PASS threshold documentado (curto => inseguro)")
        test_modo_en_ultra_conservador_mata_regressoes_medidas()
        print("PASS modo EN ultra-conservador")
        test_modo_pt_regras_atuais_preservadas()
        print("PASS modo PT preserva regras atuais")
        test_fonte_filtra_transcritos_do_pipeline()
        print("PASS fonte-limpa filtra transcritos")
        test_cache_reconstruido_sem_canonicals_lixo(gt)
        print("PASS purge de canonicals lixo (MUCHO/ImageN/OSes)")
        test_metrica_bilingue_conta_pt_e_en()
        print("PASS métrica bilingue PT+EN")
        d = tmp / "rel"
        d.mkdir()
        test_relatorio_idioma_e_modo(d, gt)
        print("PASS relatório idioma_detectado + modo")
    print("TUDO VERDE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
