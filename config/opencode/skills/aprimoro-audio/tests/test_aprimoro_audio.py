#!/usr/bin/env python3
"""test_aprimoro_audio.py — um teste por comportamento (TDD real).

Roda com `python3 test_aprimoro_audio.py -v` (runner próprio, stdlib) ou sob
pytest. OBRIGATÓRIOS do contrato da task: (1) declara que não isolou nada;
(2) campo faltando no envelope => veredito negativo SEM exceção. E o
MANDATO da skill de áudio: provar a RECUSA DE ESCOPO (não é geradora
autônoma — é trilha condicional ao vídeo).
"""

import importlib.util
import json
import os
import re
import sys

_AQUI = os.path.dirname(os.path.realpath(__file__))
_SKILL = os.path.dirname(_AQUI)
sys.path.insert(0, _SKILL)

spec = importlib.util.spec_from_file_location(
    "aprimoro_audio_mecanica", os.path.join(_SKILL, "mecanica.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

GAB = json.load(open(os.path.join(_SKILL, "gabarito.json"), encoding="utf-8"))


def _sem_excecao(fn, *a, **kw):
    try:
        return fn(*a, **kw), None
    except Exception as e:  # pragma: no cover
        return None, e


# ── quarteto / ignição ────────────────────────────────────────────────────────

def test_quarteto_completo_ignicao():
    assert m._QUARTETO_COMPLETO is True
    assert m.gabarito().get("skill") == "aprimoro-audio"


def test_quarteto_incompleto_recusa_ignicao():
    original = m._QUARTETO_COMPLETO
    m._QUARTETO_COMPLETO = False
    try:
        r, e = _sem_excecao(m.receita, "minimax_h3_audio_vae_fp32.safetensors",
                            "trilha_de_video")
        assert e is None and r["ok"] is False
        p, e = _sem_excecao(m.plano_de_uso, 100, 100)
        assert e is None and p["ok"] is False \
            and p["veredito"] == "nao_cabe"
    finally:
        m._QUARTETO_COMPLETO = original


# ── RECUSA DE ESCOPO (o mandato da skill) ───────────────────────────────────

def test_recusa_todos_os_cenarios_autonomos():
    """Pedido autônomo => recusa_escopo com motivo, SEM exceção."""
    for cen in ("musica_autonoma", "tts", "gerar_audio_solo",
                "som_de_fundo_livre", "trilha_sem_video",
                "cenario_que_nao_existe"):
        r, e = _sem_excecao(m.receita,
                            "minimax_h3_audio_vae_fp32.safetensors", cen)
        assert e is None, cen
        assert r["ok"] is False and r["veredito"] == "recusa_escopo", cen
        assert r["motivo"].startswith("recusa_escopo"), cen
        assert "trilha_de_video" in r["cenarios_aceitos"], cen


def test_recusa_mod_autonomo_music3_com_motivo_de_pesos():
    """Music3: nós existem ao vivo, pesos NÃO — recusa diz isso."""
    r, e = _sem_excecao(m.receita, "minimax_music3", "musica_autonoma")
    assert e is None and r["ok"] is False
    assert r["veredito"] == "recusa_escopo"
    assert "pesos Music3" in r["motivo"] or "NENHUM peso Music3" in r["motivo"]
    # mod inválido DENTRO do cenário válido => recusa pelo motivo do MOD
    r2, e2 = _sem_excecao(m.receita, "stable-audio-qualquer",
                          "trilha_de_video")
    assert e2 is None and r2["ok"] is False \
        and r2["veredito"] == "recusa_escopo"
    assert "mod_nao_e_perna_de_audio" in r2["motivo"]
    assert "unico peso produtor" in r2["motivo"]


def test_trilha_de_video_gera_fragmento_acoplado():
    """O ÚNICO caminho: fragmento PARCIAL com placeholders obrigatórios."""
    r, e = _sem_excecao(m.receita, "minimax_h3_audio_vae_fp32.safetensors",
                        "trilha_de_video")
    assert e is None and r["ok"] is True
    assert r["veredito"] == "acoplado_ao_video"
    assert r["grafo_parcial"] is True
    g = r["grafo"]
    # o latent vem de FORA (do pai) — placeholder é string "<<...>>"
    samples = g["AA"]["inputs"]["samples"]
    assert samples == [m.PLACEHOLDER_LATENT, 0]
    assert samples[0].startswith("<<")
    assert g["CV"]["inputs"]["images"][0] == m.PLACEHOLDER_FRAMES
    assert g["CV"]["inputs"]["audio"] == ["AA", 0]
    assert g["AV"]["inputs"]["vae_name"] == "minimax_h3_audio_vae_fp32.safetensors"
    assert m.validar_grafo(g, permitir_placeholders=True)["ok"] is True
    # sem placeholders permitidos, o MESMO grafo é inválido (prova o acoplamento)
    assert m.validar_grafo(g, permitir_placeholders=False)["ok"] is False
    # resolução documentada aponta para as saídas do pai (prova empírica)
    res = r["acoplado_a"]["resolucao_dos_placeholders"]
    assert "SamplerCustomAdvanced" in res and "VAEDecode" in res
    assert "minimax_h3_r2v_vega.json" in r["prova_empirica"]


def test_fragmento_nao_tem_fonte_de_latent_propria():
    """Impossível gerar áudio sozinho: nenhum nó do fragmento produz latent."""
    r, _ = _sem_excecao(m.receita, "minimax_h3_audio_vae_fp32.safetensors",
                        "trilha_de_video")
    tipos = {n["class_type"] for n in r["grafo"].values()}
    assert tipos == {"VAELoader", "VAEDecodeAudio", "CreateVideo",
                     "SaveVideo"}
    # e NENHUM nó de áudio autônomo (existentes ao vivo, sem pesos) aparece
    assert tipos.isdisjoint(set(GAB["nos"]["deny_sem_pesos"]))
    # VAEDecodeAudio exige samples de fora — sem pai, sem áudio
    aa = r["grafo"]["AA"]["inputs"]
    assert aa["samples"][0].startswith("<<")


def test_clipproj_esclarecido_como_projecao_de_texto():
    """O ClipProj NÃO é áudio — a skill diz isso em texto e contrato."""
    texto_md = open(os.path.join(_SKILL, "SKILL.md"),
                    encoding="utf-8").read()
    assert "não é componente de áudio" in texto_md
    assert "embeddings de TEXTO" in texto_md or \
        "embeddings de texto" in texto_md.lower()
    gab_txt = json.dumps(GAB, ensure_ascii=False)
    assert "projeta embeddings de TEXTO" in gab_txt
    # as duas variantes com status honesto (v3.1 provada; celeb sem medição)
    var = GAB["proj_de_texto_nao_e_audio"]["variantes"]
    assert "PROVADO" in var["mmh3-4b-ClipProj-v3.1.safetensors"]["status"]
    assert "SEM medi" in var["mmh3-4b-ClipProj-celeb-mlp.safetensors"]["status"]


def test_recusa_declarada_na_ontologia():
    """O .md declara a recusa de escopo como identidade (R85 .md = o que É e
    REJEITA ser)."""
    texto_md = open(os.path.join(_SKILL, "SKILL.md"),
                    encoding="utf-8").read()
    assert "RECUSA DE ESCOPO" in texto_md
    assert "não é um gerador de áudio autônomo" in texto_md
    assert "condicional ao vídeo" in texto_md or \
        "condicional" in texto_md.lower()


# ── isolamento (OBRIGATÓRIO) ─────────────────────────────────────────────────

def test_declara_que_nao_isolou_nada():
    """OBRIGATÓRIO: áudio NÃO tem variável isolável — confissão estrutural."""
    for cen in ("trilha_de_video", "qualquer_cenario"):
        d, e = _sem_excecao(m.o_que_foi_isolado, cen)
        assert e is None
        assert d["isolados"] == [], cen
        assert "NADA" in d["declaracao"], cen
        assert "MESMO latent" in d["declaracao"], cen
        assert "NÃO é atribuível" in d["declaracao"] or \
            "NAO e atribuivel" in d["declaracao"].replace("ão", "ao"), cen


# ── orçamento herdado (comfyui-jev importado, R2) ────────────────────────────

def test_plano_da_trilha_no_orcamento_do_pai():
    p, e = _sem_excecao(m.plano_de_uso, m.pesos_da_trilha_mb(), 13868)
    assert e is None
    assert p["veredito"] == "cabe"
    assert "comfyui-jev" in p["fonte_unica"]
    assert p["geometria_herdada"]["frames"] == 72
    assert "geometria do PAI" in p["geometria_herdada"]["nota"]


def test_plano_do_pai_inteiro_cabe_com_offload():
    """Os pesos de áudio dentro do orçamento do render pai completo."""
    pk = GAB["pesos_conhecidos_mb_dec"]
    pesos = {"unet": pk["minimax_h3_ref2va_pruned-Q2_K.gguf"],
             "encoder_4b": pk["qwen3-vl-4b-heretic_fp8_e4m3fn.safetensors"],
             "video_vae": pk["minimax_h3_video_vae_fp16.safetensors"],
             "audio_vae": pk["minimax_h3_audio_vae_fp32.safetensors"],
             "clip_proj": 26}
    p, e = _sem_excecao(m.plano_de_uso, pesos, 13868)
    assert e is None
    assert p["veredito"] == "cabe_com_offload", p.get("motivo")
    assert p["medidas"]["deficit_mb"] > 0


def test_plano_absurdo_e_entrada_ruim_fail_closed():
    for pesos, util in ((999999, 13868), (None, 13868), ("x", 13868),
                        ({}, 13868), (605, None)):
        p, e = _sem_excecao(m.plano_de_uso, pesos, util)
        assert e is None, (pesos, util)
        assert p.get("veredito") == "nao_cabe", (pesos, util)


def test_plano_sem_jev_fail_closed():
    original = m.JEV_MECANICA_PATH
    m.JEV_MECANICA_PATH = "/tmp/opencode/jev-inexistente.py"
    try:
        p, e = _sem_excecao(m.plano_de_uso, 605, 13868)
        assert e is None
        assert p["ok"] is False and p["veredito"] == "nao_cabe"
        assert "jev" in p["motivo"].lower()
    finally:
        m.JEV_MECANICA_PATH = original


# ── envelope fail-closed (OBRIGATÓRIO) ────────────────────────────────────────

ENVELOPE_VALIDO = {
    "veredito": "acoplado_ao_video",
    "vae_audio": "minimax_h3_audio_vae_fp32.safetensors",
    "proj": "mmh3-4b-ClipProj-v3.1.safetensors",
    "fps": 24,
    "isolados": [],
    "motivo": "trilha decodificada do mesmo latent do render pai",
}


def test_envelope_valido_passa():
    out = m.validar_envelope(dict(ENVELOPE_VALIDO))
    assert out["valido"] is True
    assert out["veredito"] == "acoplado_ao_video"


def test_campo_faltando_no_envelope_veredito_negativo_sem_excecao():
    """OBRIGATÓRIO: cada campo faltando => veredito NEGATIVO, sem exceção."""
    for campo in GAB["envelope"]["campos_obrigatorios"]:
        env = dict(ENVELOPE_VALIDO)
        del env[campo]
        out, e = _sem_excecao(m.validar_envelope, env)
        assert e is None, campo
        assert out["valido"] is False, campo
        assert out["veredito"] == "envelope_incompleto", campo
        assert campo in out["motivo"], campo
    for ruim in ({}, None, [], 3, "x",
                 {**ENVELOPE_VALIDO, "veredito": "cabe"},
                 {**ENVELOPE_VALIDO, "vae_audio": "music3.gguf"},
                 {**ENVELOPE_VALIDO, "proj": "proj_inventada.safetensors"},
                 {**ENVELOPE_VALIDO, "fps": "vinte"},
                 {**ENVELOPE_VALIDO, "fps": 500},
                 {**ENVELOPE_VALIDO, "isolados": "seed"},
                 {**ENVELOPE_VALIDO, "motivo": " "}):
        out, e = _sem_excecao(m.validar_envelope, ruim)
        assert e is None, repr(ruim)
        assert out["valido"] is False, repr(ruim)
        assert out["veredito"] == "envelope_incompleto", repr(ruim)


def test_envelope_aceita_proj_nenhum_para_rota_32b():
    """Pai com encoder 32B não tem ClipProj — 'nenhum' é honesto."""
    env = dict(ENVELOPE_VALIDO, proj="nenhum")
    out = m.validar_envelope(env)
    assert out["valido"] is True


# ── gramática (barreira física) ──────────────────────────────────────────────

def _lint_gbnf(caminho):
    texto = open(caminho, encoding="utf-8").read()
    linhas = [l.split("#")[0] for l in texto.splitlines()]
    defs = {}
    for l in linhas:
        mm = re.match(r"^([a-zA-Z_][a-zA-Z0-9_-]*)\s*::=", l)
        if mm:
            defs[mm.group(1)] = l
    assert "root" in defs
    corpo = "\n".join(l for l in linhas if "::=" in l)
    sem_classes = re.sub(r"\[[^\]]*\]", "", corpo)
    sem_strings = re.sub(r'"(?:[^"\\]|\\.)*"', "", sem_classes)
    usados = set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_-]*", sem_strings))
    indefinidos = usados - set(defs)
    assert not indefinidos, f"regras sem definição: {indefinidos}"
    assert texto.count('"') % 2 == 0
    return defs, texto


def _linha_da_regra(texto, regra):
    m2 = re.search(rf"^{regra}\s*::=(.*)$", texto, re.MULTILINE)
    assert m2, f"regra {regra} ausente"
    return m2.group(1)


def test_gbnf_barreira_fisica_lint_e_fechamentos():
    defs, texto = _lint_gbnf(os.path.join(_SKILL, "schema.gbnf"))
    assert {"veredito", "vaeaudio", "proj", "isolados"} <= set(defs)
    linha = _linha_da_regra(texto, "veredito")
    # 3 valores categóricos, UM único positivo (com o escape da gramática)
    for palavra in ("acoplado_ao_video", "recusa_escopo",
                    "envelope_incompleto"):
        assert f'\\\"{palavra}\\\"' in linha, palavra
    assert len(re.findall(r"acoplado_ao_video|recusa_escopo|"
                          r"envelope_incompleto", linha)) == 3
    # vae_audio fechado no ÚNICO peso produtor de áudio do inventário
    vae_line = _linha_da_regra(texto, "vaeaudio")
    assert "minimax_h3_audio_vae_fp32.safetensors" in vae_line
    assert len(re.findall(r'"[^"]*"', vae_line)) == 2  # abre e fecha um único literal
    # e a gramática NÃO conhece nó nem mod de áudio autônomo
    corpo = "\n".join(l.split("#")[0] for l in texto.splitlines())
    assert "music3" not in corpo.lower()
    assert "stableaudio" not in corpo.lower()


# ── anti-invenção ────────────────────────────────────────────────────────────

def test_nenhuma_constante_de_qualidade_inventada():
    padrao = re.compile(r"\b(psnr|ssim|f1|acuracia|acurácia|score|"
                        r"precisao|precisão)\s*[:=]\s*[0-9]", re.IGNORECASE)
    for nome in ("SKILL.md", "gabarito.json", "mecanica.py"):
        texto = open(os.path.join(_SKILL, nome), encoding="utf-8").read()
        assert not padrao.search(texto), f"constante suspeita em {nome}"
    texto_md = open(os.path.join(_SKILL, "SKILL.md"), encoding="utf-8").read()
    assert "sem número" in texto_md  # o não-medido marcado como sem número


# ── runner ───────────────────────────────────────────────────────────────────

def _main(argv=None):
    verbose = "-v" in (argv or sys.argv[1:])
    fns = [(n, f) for n, f in sorted(globals().items())
           if n.startswith("test_") and callable(f)]
    falhas = 0
    for nome, fn in fns:
        try:
            fn()
            print(("PASS " if verbose else "") + nome, flush=True)
        except AssertionError as e:
            falhas += 1
            print(f"FAIL {nome}: {e}", flush=True)
        except Exception as e:  # noqa: BLE001
            falhas += 1
            print(f"ERRO {nome}: {type(e).__name__}: {e}", flush=True)
    total = len(fns)
    print(f"RESUMO {total - falhas}/{total} OK", flush=True)
    return 0 if falhas == 0 else 1


if __name__ == "__main__":
    sys.exit(_main())
