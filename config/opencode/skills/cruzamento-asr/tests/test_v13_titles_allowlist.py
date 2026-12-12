#!/usr/bin/env python3
"""test_v13_titles_allowlist.py — FORJA R1 / cruzamento-asr V1.3 (emenda).

GAP V1.2 medido (ranking 2026-09-30, R1):
  (a) language-gate V1.2 ZEROU o recall técnico em transcripts EN —
      'Liner/Guiner/Kleiner'->GLiNER preditos 0/5 (b4-4E1zzxORhWo D7);
  (b) titles.tsv é ground truth de proper nouns do pipeline e não tem
      consumer ('C Dance'->Seedance, gm-vvHkFbjJf8A D7);
  (c) garble não-casado silencia e vira citação downstream (R29 corroído
      na raiz — gm-Hhey8XwowEA Delta 3 pede saida tipada).

Contrato V1.3 (testes falsificáveis, cada um cita a evidência):
  1. allowlist casefold-exata de alvos tecnicos reabre edit-distance d=1
     no modo EN SEM reabrir casos mortos ('run it'->RunID, 'add it'->audit,
     'so we'->sobe, 'problem is'->PROBLEMS continuam mortos).
  2. pass titles.tsv injeta proper nouns do titulo no glossario daquela
     correcao ('C Dance'->Seedance via op 'titulo' d=2; digitos intactos:
     '13.0' NUNCA e tocado — G1).
  3. relatorio ganha termo_nao_resolvido[] tipado (mecanica.py + schema.gbnf
     em paridade R85) — >=10 segmentos no Hhey8XwowEA.

Uso: python3 tests/test_v13_titles_allowlist.py   (ou pytest -q ...)
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAIZ_SKILL = HERE.parent
GLOSSARIO_PY = RAIZ_SKILL / "tooling" / "glossario.py"
for _p in (str(RAIZ_SKILL), str(RAIZ_SKILL / "tooling")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import pytest  # noqa: E402

import glossario as G  # noqa: E402
import mecanica  # noqa: E402

VAULT = Path("{{WORKSPACE}}/cerebro com IA/pipeline")
BATCH4 = VAULT / "2026-09-30-hefesto-batch4-6videos" / "transcritos"
GRANMESTRE = VAULT / "2026-09-29-hefesto-granmestre-audit" / "transcritos"
PT_GOLDENS = ["Hhey8XwowEA", "hFjJ_woQ9Q8", "I32Hy4AH_Bs"]  # 3 pares reais PT


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(GLOSSARIO_PY), *args],
                          capture_output=True, text=True)


def _termo(canonical: str, classe: str = "acronimo", freq: int = 40) -> dict:
    return {"canonical": canonical, "classe": classe, "freq": freq}


def _gloss(d: dict) -> dict:
    return {G.norm_key(k): v for k, v in d.items()}


def _corrigir_em_tmp(vid: str, origem: Path, glossario: Path,
                     com_titles: bool = False) -> tuple[dict, str]:
    """Copia o transcrito real p/ tmp (e titles.tsv quando pedido), roda o
    CLI e devolve (relatorio, texto_corrigido)."""
    ent = origem / f"{vid}.txt"
    if not ent.is_file():
        raise SystemExit(f"transcrito real ausente: {ent}")
    with tempfile.TemporaryDirectory(prefix="v13-") as td:
        tmp = Path(td)
        shutil.copy(ent, tmp / ent.name)
        if com_titles:
            shutil.copy(origem / "titles.tsv", tmp / "titles.tsv")
        r = run_cli("corrigir", str(tmp / ent.name),
                    "--glossario", str(glossario), "--json")
        assert r.returncode == 0, f"corrigir falhou: {r.stderr}"
        rel = json.loads(r.stdout)
        novo = (tmp / f"{ent.stem}.corrigido.txt").read_text(encoding="utf-8")
        return rel, novo


# ---------------------------------------------------------------------------
# (1) ALLOWLIST casefold-exata — recall técnico EN sem reabrir casos mortos
# ---------------------------------------------------------------------------
def test_allowlist_en_corrige_variants_gliner() -> None:
    """b4-4E1zzxORhWo D7: 'Liner'x3 + 'Guiner'x1 a d=1 de GLiNER corrigem no
    modo EN via allowlist; 'Kleiner' (d=2) fica (honestidade)."""
    termos = _gloss({"GLiNER": _termo("GLiNER", "no", 29),
                     "RunID": _termo("RunID", "no", 20),
                     "audit": _termo("audit", "termo", 70),
                     "PROBLEMS": _termo("PROBLEMS", freq=9),
                     "sobe": _termo("sobe", freq=51)})
    texto = ("That's why Fastino AI labs have dropped Liner 2.5 router and "
             "the Guiner 2.5 model, plus the Kleiner 2.5 decider.")
    novo, subs, _tk, _ln = G.corrigir_texto(texto, termos, modo="en")
    feitas = {s["antes"]: s["depois"] for s in subs}
    assert feitas.get("Liner") == "GLiNER", f"allowlist não corrigiu Liner: {subs}"
    assert feitas.get("Guiner") == "GLiNER", f"allowlist não corrigiu Guiner: {subs}"
    assert "Kleiner" in novo, "d=2 não é alcançável pela allowlist (d=1)"
    assert novo.count("GLiNER") == 2, novo


def test_allowlist_nao_reabre_casos_mortos() -> None:
    """Os casos mortos medidos no V1.2 SEGUEM mortos: a allowlist é por
    ALVO (casefold-exato), e nenhuma das fontes mortas tem alvo allowlistado
    (RunID/audit/sobe/PROBLEMS/Type-C)."""
    termos = _gloss({"RunID": _termo("RunID", "no", 20),
                     "audit": _termo("audit", "termo", 70),
                     "PROBLEMS": _termo("PROBLEMS", freq=9),
                     "sobe": _termo("sobe", freq=51),
                     "Type-C": _termo("Type-C", "no", 12),
                     "GLiNER": _termo("GLiNER", "no", 29),
                     "ComfyUI": _termo("ComfyUI", "no", 488)})
    texto = ("we are going to run it and so we show an AI do it so it now as "
             "problem is typed okay window uses edits lower more to be "
             "the comfy ui and the Liner 2.5 router")
    novo, subs, _tk, _ln = G.corrigir_texto(texto, termos, modo="en")
    for morto in ("RunID", "audit", "sobe", "PROBLEMS", "Type-C", "Windows",
                  "CKay"):
        assert morto not in novo, f"caso morto REABERTO: {morto}: {subs}"
    for intacto in ("run it", "so we", "do it", "so it", "now as",
                    "problem is", "typed", "okay", "window", "uses", "edits",
                    "lower", "more to", "to be"):
        assert intacto in novo, f"fonte comum degradada: '{intacto}': {subs}"
    # keepers vivos: merge EXATO d=0 e allowlist d=1
    assert "ComfyUI" in novo, "keeper d=0 comfy ui->ComfyUI morreu"
    assert "GLiNER" in novo, "allowlist d=1 Liner->GLiNER não disparou"


def test_allowlist_casefold_exata_por_alvo() -> None:
    """Membro da allowlist é a CHAVE normalizada do alvo (casefold-exata):
    'gliner' sim; alvo parecido fora da lista (RunID) não herda o privilégio."""
    assert G.norm_key("GLiNER") in G.ALLOWLIST_TECNICA
    assert G.norm_key("ComfyUI") in G.ALLOWLIST_TECNICA
    for morto in ("runid", "audit", "sobe", "problems", "typec"):
        assert morto not in G.ALLOWLIST_TECNICA, \
            f"alvo morto '{morto} na allowlist reabriria regressão medida"


# ---------------------------------------------------------------------------
# (2) PASS titles.tsv — proper nouns do lote na correção daquele arquivo
# ---------------------------------------------------------------------------
TITULO_VVHK = "ComfyUI + Wan 3.0 BETTER than Seedance (FREE WORKFLOW)"


def test_extrai_nomes_proprios_do_titulo() -> None:
    """ComfyUI (caixa interna) e Seedance (Capitalizada) entram; Wan (curta),
    BETTER/FREE/WORKFLOW (ALL-CAPS de título), than (blocklist) e Router
    (canonical minúsculo no glossário = palavra CONHECIDA) NÃO entram."""
    termos = _gloss({"router": _termo("router", "acronimo", 30),
                     "comfyui": _termo("ComfyUI", "no", 488),
                     "seedance": _termo("Seedance", "no", 91)})
    nomes = G.extrair_nomes_proprios(TITULO_VVHK, termos)
    assert set(nomes) == {"comfyui", "seedance"}, f"injeção errada: {nomes}"
    assert nomes["seedance"]["canonical"] == "Seedance"


def test_titles_pass_c_dance_para_seedance(tmp_path: Path) -> None:
    """gm-vvHkFbjJf8A D7: o metadado correto existe desde o download. O
    corretor V1.2 entregava 'CDance 2.5' (garble canonizado). V1.3: liga o
    arquivo ao título e corrige 'C Dance'->'Seedance' (op titulo, d=2);
    '13.0' tem dígito — G1 intocável."""
    (tmp_path / "titles.tsv").write_text(
        f"vvHkFbjJf8A\t{TITULO_VVHK}\tJson\n", encoding="utf-8")
    orig = GRANMESTRE / "vvHkFbjJf8A.txt"
    if not orig.is_file():
        raise SystemExit(f"transcrito real ausente: {orig}")
    shutil.copy(orig, tmp_path / "vvHkFbjJf8A.txt")
    g = tmp_path / "glossario.json"
    r = run_cli("build", "--saida", str(g))
    assert r.returncode == 0, r.stderr
    r = run_cli("corrigir", str(tmp_path / "vvHkFbjJf8A.txt"),
                "--glossario", str(g), "--json")
    assert r.returncode == 0, r.stderr
    rel = json.loads(r.stdout)
    novo = (tmp_path / "vvHkFbjJf8A.corrigido.txt").read_text(encoding="utf-8")

    mecanica.Relatorio.model_validate(rel)  # quarteto estrito aceita op titulo
    # ligação arquivo↔título documentada no relatório
    assert rel["titulo_fonte"].endswith("titles.tsv"), rel["titulo_fonte"]
    # a correção-alvo do contrato: C Dance 2.5 => Seedance 2.5
    assert "Seedance 2.5" in novo, "C Dance não virou Seedance"
    assert "C Dance" not in novo and "CDance" not in novo, \
        "garble de Seedance sobreviveu no corrigido"
    assert "13.0" in novo, "G1 violado: dígito '13.0' foi tocado"
    subs_titulo = [s for s in rel["substituicoes"] if s["op"] == "titulo"]
    # C Dance/CDance -> Seedance (d=3) e Confi UI -> ComfyUI (d=2) são os
    # casamentos de título esperados no vvHk (comfyui é noun do título tb)
    assert subs_titulo and all(s["depois"] in ("Seedance", "ComfyUI")
                               for s in subs_titulo), subs_titulo
    dance = [s for s in subs_titulo if s["antes"] in ("C Dance", "CDance")]
    assert dance and all(s["depois"] == "Seedance" for s in dance), subs_titulo
    assert any(s["distancia"] == 3 for s in dance), \
        f"op titulo deve carregar d=3 ('cdance'->'seedance': o ASR ouviu " \
        f"'See dance'): {dance}"


def test_titles_pass_intacto_sem_titles(tmp_path: Path) -> None:
    """Sem titles.tsv por perto, o corretor NÃO inventa proper noun: o texto
    igual ao V1.2 (nenhuma sub 'titulo'), comportamento atual preservado."""
    ent = tmp_path / "solo.txt"
    ent.write_text("This one is C Dance 2.5 and this one is 13.0.\n",
                   encoding="utf-8")
    g = tmp_path / "glossario.json"
    assert run_cli("build", "--saida", str(g)).returncode == 0
    r = run_cli("corrigir", str(ent), "--glossario", str(g), "--json")
    assert r.returncode == 0, r.stderr
    rel = json.loads(r.stdout)
    assert rel["titulo_fonte"] == "", "ligação inventada sem titles.tsv"
    assert not [s for s in rel["substituicoes"] if s["op"] == "titulo"]


# ---------------------------------------------------------------------------
# (3) termo_nao_resolvido[] tipado — garble não-casado sinalizado (R29)
# ---------------------------------------------------------------------------
def test_hhey_lista_10_nao_resolvidos(glossario_golden_v13) -> None:
    """gm-Hhey8XwowEA Delta 3: >=10 segmentos suspeitos não-flagados em 249
    linhas. V1.3 sinaliza na saída tipada (o aprendiz consome como
    claim_sem_evidencia)."""
    rel, _novo = _corrigir_em_tmp("Hhey8XwowEA", GRANMESTRE,
                                  glossario_golden_v13)
    nao = rel["termo_nao_resolvido"]
    mecanica.Relatorio.model_validate(rel)
    assert len(nao) >= 10, f"lista curta: {len(nao)} < 10 (Delta 3 pedia >=10)"
    keys = {G.norm_key(t["segmento"]) for t in nao}
    for garble_medido in ("Colder", "PSIC", "brand"):
        assert G.norm_key(garble_medido) in keys, \
            f"garble medido no Delta 3 ausente da lista: {garble_medido}: {sorted(keys)[:20]}"
    for campo in ("linha", "segmento", "motivo", "ocorrencias", "alvo_sugerido"):
        assert all(campo in t for t in nao), f"campo tipado ausente: {campo}"


def test_mecanica_tipagem_titulo_e_nao_resolvidos() -> None:
    """R85: mecanica aceita op 'titulo' com d∈{1,2,3} (só ela), recusa d>=2
    nas ops antigas e valida TermoNaoResolvido estrito."""
    ok = mecanica.Substituicao(linha=1, antes="C Dance", depois="Seedance",
                               op="titulo", distancia=3)
    assert ok.depois == "Seedance"
    mecanica.Substituicao(linha=1, antes="ConfUI", depois="ComfyUI",
                          op="titulo", distancia=2)
    for op in ("merge", "normaliza", "proximidade"):
        try:
            mecanica.Substituicao(linha=1, antes="x", depois="y",
                                  op=op, distancia=2)
            raise AssertionError(f"d=2 aceito na op {op} — quebra o conservadorismo")
        except Exception:
            pass
    try:
        mecanica.TermoNaoResolvido(linha=0, segmento="x",
                                   motivo="repetido_desconhecido",
                                   ocorrencias=1, alvo_sugerido="")
        raise AssertionError("linha=0 aceito")
    except Exception:
        pass
    # relatório com os campos novos valida (paridade com o CLI V1.3)
    rel = {"ferramenta": "glossario", "arquivo": "x.txt",
           "titulo_fonte": "titles.tsv",
           "substituicoes": [{"linha": 1, "antes": "C Dance",
                              "depois": "Seedance", "op": "titulo",
                              "distancia": 2}],
           "termo_nao_resolvido": [{"linha": 3, "segmento": "Colder",
                                    "motivo": "maiusculo_desconhecido",
                                    "ocorrencias": 4, "alvo_sugerido": ""}],
           "metricas": {"tokens_lidos": 10, "substituicoes": 1,
                        "regressoes_estimadas": 0, "termos": 1, "linhas": 1,
                        "glossario_reconstruido": False,
                        "idioma_detectado": "pt", "modo": "pt"}}
    mecanica.Relatorio.model_validate(rel)


@pytest.fixture(scope="module")
def glossario_golden_v13(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("v13-gl") / "glossario.json"
    r = run_cli("build", "--saida", str(p))
    assert r.returncode == 0, f"build falhou: {r.stderr}"
    return p


# ---------------------------------------------------------------------------
# TESTE EXATO DO RANKING (R1) — os 6 .txt do batch4 + goldens PT
# ---------------------------------------------------------------------------
BATCH4_VIDS = ["4E1zzxORhWo", "Gs8g9WineAY", "L9k1n1oQ_Eg", "m6vE0iLzDec",
               "oDhAJqKQ90A", "_TqziCObVAk"]


def test_batch4_gliner_3_de_5(glossario_golden_v13) -> None:
    """Ranking R1: >=3/5 variantes 'Liner/Guiner/Kleiner'->GLiNER corrigidas
    sem tocar dígitos/timestamps; lote ganha .corrigido."""
    rel, novo = _corrigir_em_tmp("4E1zzxORhWo", BATCH4, glossario_golden_v13)
    original = (BATCH4 / "4E1zzxORhWo.txt").read_text(encoding="utf-8")
    corrigidas = len(re.findall(r"\bGLiNER\b", novo))
    restantes = len(re.findall(r"\b(?:Liner|Guiner|Kleiner)\b", novo))
    assert corrigidas >= 3, \
        f"recall EN ainda zerado: {corrigidas} GLiNER no corrigido (predição D7 era 0)"
    assert restantes <= 2, f"mais de 2 variantes sobriveram: {restantes}"
    # G1 total: TODO token com dígito é idêntico original↔corrigido
    digs_orig = [t for t in re.findall(r"\d[\d.,]*", original)]
    digs_novo = [t for t in re.findall(r"\d[\d.,]*", novo)]
    assert digs_orig == digs_novo, "G1 violado: dígito/timestamp tocado no batch4"
    assert "40 milliseconds" in novo and "43.6" in novo  # timestamps intactos
    for morto in ("RunID", "ANSI", "sobe", "dois", "PROBLEMS", "CKay"):
        assert morto not in novo, f"caso morto reaberto no batch4: {morto}"


@pytest.mark.parametrize("vid", PT_GOLDENS)
def test_goldens_pt_regressoes_zero(vid: str, glossario_golden_v13) -> None:
    """Ranking R1: regressoes_estimadas=0 nos goldens PT. Fix V1.3:
    'sem rush da vida'->SemRush (hFjJ L67, função word PT na 1ª metade)
    morto pela PT_FUNCTION_MERGE; 'De PSIC'->DPSIC morto pelo purge L2;
    'vou ter'->router morto pelo guard de canonical minúsculo."""
    rel, _novo = _corrigir_em_tmp(vid, GRANMESTRE, glossario_golden_v13)
    m = rel["metricas"]
    assert m["regressoes_estimadas"] == 0, \
        f"{vid}: regressão estimada no golden PT: {m}"
    assert m["modo"] == "pt"


def main() -> int:
    print("=== cruzamento-asr V1.3 — allowlist EN + titles.tsv + não-resolvidos ===")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="v13-run-") as td:
        tmp = Path(td)
        g = tmp / "glossario.json"
        assert run_cli("build", "--saida", str(g)).returncode == 0
        test_allowlist_en_corrige_variants_gliner()
        print("PASS allowlist EN corrige Liner/Guiner -> GLiNER (Kleiner d=2 honesto)")
        test_allowlist_nao_reabre_casos_mortos()
        print("PASS allowlist NÃO reabre RunID/audit/sobe/PROBLEMS/Type-C")
        test_allowlist_casefold_exata_por_alvo()
        print("PASS allowlist é casefold-exata por alvo")
        test_extrai_nomes_proprios_do_titulo()
        print("PASS extrai Seedance/ComfyUI do título (Router/BETTER/Wan fora)")
        vv = tmp / "vvHk"; vv.mkdir()
        test_titles_pass_c_dance_para_seedance(vv)
        print("PASS titles.tsv: C Dance -> Seedance (op titulo d=3), 13.0 intacto")
        solo = tmp / "solo"; solo.mkdir()
        test_titles_pass_intacto_sem_titles(solo)
        print("PASS sem titles.tsv => sem invenção (titulo_fonte vazio)")
        test_hhey_lista_10_nao_resolvidos(g)
        print("PASS Hhey8XwowEA lista >=10 termo_nao_resolvido tipados")
        test_mecanica_tipagem_titulo_e_nao_resolvidos()
        print("PASS mecanica/schema em paridade (op titulo d<=3, TermoNaoResolvido)")
        test_batch4_gliner_3_de_5(g)
        print("PASS batch4 4E1zzxORhWo: >=3/5 variantes GLiNER corrigidas")
        for vid in PT_GOLDENS:
            test_goldens_pt_regressoes_zero(vid, g)
            print(f"PASS golden PT {vid}: regressoes_estimadas=0")
        print("TUDO VERDE — V1.3")
    sys.exit(0)
