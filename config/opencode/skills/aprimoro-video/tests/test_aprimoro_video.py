#!/usr/bin/env python3
"""test_aprimoro_video.py — um teste por comportamento (TDD real).

Roda com `python3 test_aprimoro_video.py -v` (runner próprio, stdlib) ou sob
pytest. OBRIGATÓRIOS do contrato da task: (1) declara que não isolou nada;
(2) campo faltando no envelope => veredito negativo SEM exceção.
"""

import importlib.util
import json
import os
import re
import struct
import sys

_AQUI = os.path.dirname(os.path.realpath(__file__))
_SKILL = os.path.dirname(_AQUI)
sys.path.insert(0, _SKILL)

spec = importlib.util.spec_from_file_location(
    "aprimoro_video_mecanica", os.path.join(_SKILL, "mecanica.py"))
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
    assert m.gabarito().get("skill") == "aprimoro-video"


def test_quarteto_incompleto_recusa_ignicao():
    original = m._QUARTETO_COMPLETO
    m._QUARTETO_COMPLETO = False
    try:
        r, e = _sem_excecao(m.receita, "minimax_h3_ref2va_pruned-Q2_K.gguf",
                            "h3_hybrid_i2v", prompt="x", seed=1)
        assert e is None and r["ok"] is False \
            and "quarteto_incompleto" in r["motivo"]
        p, e = _sem_excecao(m.plano_de_uso, 100, 100)
        assert e is None and p["ok"] is False
    finally:
        m._QUARTETO_COMPLETO = original


# ── receita H3 (espelho do híbrido provado) ─────────────────────────────────

def test_h3_video_e_recusa_beco_medido():
    """2026-09-30 (E1-E5, pipeline microsolder-producao): o beco H3-vídeo
    REABRIU POR MEDIÇÃO — H3-vídeo = VIÁVEL via Q4_K_M + geometria
    ≤608×352-class + ref_image_size controlado (E2). O CENÁRIO
    h3_hybrid_i2v segue recusado: é o plano Q2_K (MORTO n=3) na geometria
    672×384 (OOM medido com Q4_K_M, E1/E3) — e o antigo 'aritmeticamente
    impossível' era co-residência mal modelada (R5)."""
    r, e = _sem_excecao(m.receita, "minimax_h3_ref2va_pruned-Q2_K.gguf",
                        "h3_hybrid_i2v", prompt="um mascote acena", seed=42)
    assert e is None and r["ok"] is False
    assert r["motivo"] == "recusa_escopo:h3_video_beco_medido"
    mr = r["motivo_recusa"]
    # a reabertura com condições: E2 (viável) + teto E1/E3 + lição E5 + R5
    assert "REABERTO" in mr and "608×352" in mr
    assert "co-residência mal modelada" in mr
    assert "ref_image_size" in mr
    assert "672×384" in mr and "4,95" in mr
    # o Q2_K segue MORTO (n=3) — o item (b): mais passos NÃO resgatam
    assert "4,0–5,4" in mr and "21 vs 29" in mr
    # o item (d): LoRA sobre GGUF runtime segue morto, com arquivo:linha
    assert "nodes.py:44-48" in mr and "ops.py:186" in mr \
        and "nodes.py:97" in mr
    # as alternativas honestas (Wan canônico, estudo, áudio acoplado)
    assert any("canonico_wan22_ti2v" in a for a in r["alternativas"])
    assert any("livre_h3" in a for a in r["alternativas"])
    assert any("aprimoro-audio" in a for a in r["alternativas"])


def test_h3_video_reaberto_q4km_no_livre_h3_com_condicoes():
    """2026-09-30 (E2, pipeline microsolder-producao): o Q4_K_M PROVA que
    H3-vídeo com qualidade EXISTE na Vega — 512×288→snap 608×352, 2,33 s
    (56f), 20 passos euler/simple cfg 1.0, render success 585 s, JUZ (VLM
    :9188) 3/3 frames coerentes; perfil novo laplaciano 9,80–11,06 (7–8× o
    máx 1,99 do beco) e var_blocos 384–407 (25–50× o máx 18,7). O caminho
    reaberto mora no livre_h3 (plano explícito)."""
    mod = "MiniMax-H3-Ref2VA-Pruned-Q4_K_M.gguf"
    r, e = _sem_excecao(m.receita, mod, "livre_h3", prompt="x", seed=1,
                        sampler="euler", scheduler="simple", steps=20,
                        cfg=1.0)
    assert e is None and r["ok"] is True, r.get("motivo")
    assert r["meta"]["status_mod"] == "PROVADO"
    assert r["grafo"]["0"]["class_type"] == "UnetLoaderGGUF"
    assert r["grafo"]["0"]["inputs"]["unet_name"] == mod
    assert m.validar_grafo(r["grafo"])["ok"] is True
    # o allow-list e o inventário carregam o mod com os recibos
    assert GAB["mods"][mod]["mb_dec"] == 10760
    assert mod in GAB["familias"]["h3"]["mods"]
    assert GAB["pesos_conhecidos_mb_dec"][mod] == 10760
    assert GAB["ranks_latent_por_mod"][mod]["rank"] == "par_h3"
    ns = GAB["lora_namespace_gate"]["unets"][mod]
    assert ns["status"] == "NAO_VERIFICADO"  # runtime LoRA sobre GGUF morto
    # os recibos E1-E5 no gabarito: prova, teto geométrico e lição E5
    rec = GAB["recusas_escopo"]["h3_video_beco_medido"]["recibo_2026_09_30"]
    assert "608×352" in rec["e2_prova_de_conceito"]
    assert "4,95" in rec["e1_e3_teto_geometrico"]
    assert "ref_image_size" in rec["e5_licao_ref_image_size"]
    assert "mal modelada" in rec["r5_conta_revisada"]
    # o cenário livre_h3 carrega a nota do teto e da lição
    liv = GAB["cenarios"]["livre_h3"]["recibo_2026_09_30"]
    assert "608×352" in liv and "ref_image_size" in liv
    # a barra do envelope aceita o mod novo (par provado POR RENDER, E2)
    lr, e2 = _sem_excecao(m.checar_latent_rank, mod, "MiniMaxH3EasyOutput")
    assert e2 is None and lr["ok"] is True and lr["rank_esperado"] == "par_h3"


def test_q3_k_e_candidato_geometria_maior_pos_reabertura():
    """2026-09-30: com o orçamento LINEAR da fatia de atenção, o Q3_K
    (8,72 GB) deixaria mais headroom que o Q4_K_M (10,76 GB) — nunca
    medido, agora RELEVANTE p/ geometria acima do teto 608×352. A antiga
    'MOOT pela aritmética do beco' caiu com a reabertura E2."""
    ev = GAB["mods"]["minimax_h3_ref2va_pruned-Q3_K.gguf"]["evidencia"]
    assert "CANDIDATO-GEOMETRIA-MAIOR" in ev
    status = GAB["correcoes_por_execucao"]["video"]["status_mods_apos_execucao"]
    assert "PROVADO" in status["MiniMax-H3-Ref2VA-Pruned-Q4_K_M.gguf"]
    assert "CANDIDATO-GEOMETRIA-MAIOR" in \
        status["minimax_h3_ref2va_pruned-Q3_K.gguf"]
    corr = GAB["correcoes_por_execucao"]["video"]\
        ["h3_video_reaberto_q4km_condicoes"]
    assert "608×352" in corr["regra"] and "mal modelada" in corr["causa_raiz"]


def test_h3_beco_nao_apaga_as_outras_categorias():
    """A recusa é 'vídeo com qualidade de entrega' — o H3 segue como ESTUDO
    (livre_h3 com plano explícito, wiring intacto) e o gabarito preserva
    tudo (nada foi apagado: é documentado, não apagado)."""
    r, e = _sem_excecao(m.receita, "minimax_h3_ref2va_pruned-Q2_K.gguf",
                        "livre_h3", prompt="x", seed=1, sampler="res_multistep",
                        scheduler="simple", steps=4, cfg=1.0)
    assert e is None and r["ok"] is True, r.get("motivo")
    g = r["grafo"]
    # o wiring provado do híbrido, intacto no caminho de estudo
    assert g["10"]["inputs"]["sampler_name"] == "res_multistep"
    assert g["11"]["inputs"]["steps"] == 4 \
        and g["11"]["inputs"]["scheduler"] == "simple"
    assert g["9"]["inputs"]["cfg"] == 1.0
    cp = g["2"]["inputs"]
    assert cp["clip_name"] == "qwen3-vl-4b-heretic_fp8_e4m3fn.safetensors"
    assert cp["type"] == "krea2"
    assert cp["projection"] == "mmh3-4b-ClipProj-v3.1.safetensors"
    assert g["3"]["inputs"]["vae_name"] == "minimax_h3_video_vae_fp16.safetensors"
    assert g["4"]["inputs"]["vae_name"] == "minimax_h3_audio_vae_fp32.safetensors"
    assert m.validar_grafo(g)["ok"] is True
    # o gabarito preserva o cenário, os mods e os VAEs (documentado, não apagado)
    gab = json.dumps(GAB, ensure_ascii=False)
    assert "h3_hybrid_i2v" in gab and "MiniMaxH3Easy" in gab
    assert "minimax_h3_ref2va_pruned-Q2_K.gguf" in GAB["mods"]
    assert "minimax_h3_video_vae_fp16.safetensors" == GAB["vae_video_h3"]


def test_h3_evidencia_de_frames_registrada_no_gabarito():
    """A folha de frames é a PROVA da recusa (n=2, 6 frames) — registrada
    nas correcoes_por_execucao com os números medidos."""
    corr = GAB["correcoes_por_execucao"]["video"]["h3_video_beco_sem_saida"]
    assert "h3-nolora-01..03.png" in corr["sintoma"] + corr["causa_raiz"]
    assert "h3-20steps-01..03.png" in corr["sintoma"] + corr["causa_raiz"]
    assert "433–470" in corr["causa_raiz"] and "845–955" in corr["causa_raiz"]
    status = GAB["correcoes_por_execucao"]["video"]["status_mods_apos_execucao"]
    assert "RECUSADO" in status["minimax_h3_ref2va_pruned-Q2_K.gguf"]


def test_receita_wan_espelha_02_provado():
    r, e = _sem_excecao(m.receita, "wan2.2_ti2v_5B_fp16.safetensors",
                        "mascote_i2v_wan", prompt="o mascote anda",
                        seed=1, start_image="mascote-walk-16x9.png")
    assert e is None and r["ok"] is True
    g = r["grafo"]
    ks = g["3"]["inputs"]
    assert (ks["sampler_name"], ks["scheduler"], ks["steps"], ks["cfg"]) == \
        ("uni_pc", "simple", 20, 6.0)
    assert ks["control_after_generate"] == "fixed"  # desvio DECLARADO do 02
    assert g["48"]["inputs"]["shift"] == 8.0        # ModelSamplingSD3 provado
    lat = g["55"]["inputs"]
    assert (lat["width"], lat["height"], lat["length"], lat["batch_size"]) == \
        (1280, 704, 121, 1)
    assert lat["start_image"] == ["56", 0]
    # unet passa PELO ModelSamplingSD3 (shift) antes do KSampler
    assert ks["model"] == ["48", 0]
    # negative = a string provada do 02 (não inventada)
    assert g["7"]["inputs"]["text"] == GAB["negativo_wan"]
    assert g["38"]["inputs"]["clip_name"] == "umt5_xxl_fp8_e4m3fn_scaled.safetensors"
    assert g["38"]["inputs"]["type"] == "wan"
    assert g["39"]["inputs"]["vae_name"] == "wan2.2_vae.safetensors"
    assert "recorta o eixo curto" in r["meta"]["aviso_wan_16x9"]
    assert m.validar_grafo(g)["ok"] is True


def test_receita_wan_q4_gguf_troca_loader_e_declara_nao_provado():
    r, e = _sem_excecao(m.receita, "Wan2.2-TI2V-5B-Q4_K_M.gguf",
                        "mascote_i2v_wan", prompt="x", seed=1,
                        start_image="frame-16x9.png")
    assert e is None and r["ok"] is True
    assert r["grafo"]["37"]["class_type"] == "UnetLoaderGGUF"
    assert "weight_dtype" not in r["grafo"]["37"]["inputs"]
    assert r["meta"]["status_mod"] == "NAO_PROVADO"
    assert r["meta"]["nao_medido"]  # baixado hoje: sem medição
    # e o fp16 usa UNETLoader com weight_dtype
    r2, _ = _sem_excecao(m.receita, "wan2.2_ti2v_5B_fp16.safetensors",
                         "mascote_i2v_wan", prompt="x", seed=1,
                         start_image="f.png")
    assert r2["grafo"]["37"]["class_type"] == "UNETLoader"


# ── O CANÔNICO de vídeo: Wan 2.2 TI2V 832×480×97 (3ª prova, boot canônico) ──

def test_receita_canonica_wan_832x480():
    """PROVADA 3× (2 históricas 1280×704 + 1 CANÔNICA 832×480 no boot
    canônico: 38,84 s/it, 18,03 min, pico 8,10 GB, mp4 655.410 B)."""
    r, e = _sem_excecao(m.receita, "wan2.2_ti2v_5B_fp16.safetensors",
                        "canonico_wan22_ti2v", prompt="o mascote anda",
                        seed=101, start_image="mascote-walk-16x9.png")
    assert e is None and r["ok"] is True, r.get("motivo")
    g = r["grafo"]
    ks = g["3"]["inputs"]
    # o plano MEDIDO do run canônico (wan-t1.json, comfyui_8189.log:579-590)
    assert (ks["sampler_name"], ks["scheduler"], ks["steps"], ks["cfg"]) == \
        ("euler", "simple", 20, 6.0)
    assert g["48"]["inputs"]["shift"] == 8.0
    lat = g["55"]["inputs"]
    assert (lat["width"], lat["height"], lat["length"]) == (832, 480, 97)
    # VAEDecodeTiled EXPLÍCITO com os 4 campos (nunca o fallback automático)
    vd = g["16"]
    assert vd["class_type"] == "VAEDecodeTiled"
    assert (vd["inputs"]["tile_size"], vd["inputs"]["overlap"],
            vd["inputs"]["temporal_size"],
            vd["inputs"]["temporal_overlap"]) == (256, 32, 32, 8)
    # a string negativa do run medido (não a do 02 histórico)
    assert g["7"]["inputs"]["text"] == GAB["negativo_wan_canonico"]
    assert m.validar_grafo(g)["ok"] is True
    # o aviso 16:9 segue valendo
    assert "recorta o eixo curto" in r["meta"]["aviso_wan_16x9"]


def test_canonica_meta_traz_o_oom4_com_a_fatia():
    """O meta AUDITA a aritmética: i=9750, k=2 — a divisibilidade que fez o
    832×480 passar onde o 960×544 OOM-ou 2×."""
    r, e = _sem_excecao(m.receita, "wan2.2_ti2v_5B_fp16.safetensors",
                        "canonico_wan22_ti2v", prompt="x", seed=1,
                        start_image="f.png")
    o4 = r["meta"]["attn_oom4"]
    assert o4["status"] == "passa"
    assert o4["i"] == 9750
    assert o4["k"] == 2
    # fatia = matriz/2: 24×9750²×2/2 = 2.281.500.000 B = 2281,5 MB
    assert abs(o4["consumo_mb"] - 2281.5) < 1.0
    assert abs(o4["matriz_cheia_mb"] - 4563.0) < 1.0


def test_recusa_oom4_geometria_indivisivel_960x544():
    """960×544×97 é NÃO: i=17×30×25=12750 (só o 2 divide; a ladder inicial 4
    e as retries 8/16/32/64 nenhuma divide) => matriz CHEIA 7,27 GiB => os 2
    OOMs medidos. A recusa traz a CONTA no motivo."""
    r, e = _sem_excecao(m.receita, "wan2.2_ti2v_5B_fp16.safetensors",
                        "canonico_wan22_ti2v", prompt="x", seed=1,
                        start_image="f.png", width=960, height=544, length=97)
    assert e is None and r["ok"] is False
    assert r["motivo"] == "recusa_escopo:attn_split_oom4"
    mr = r["motivo_recusa"]
    assert "7,27 GiB" in mr and "attention.py:446" in mr
    assert "increasing steps and trying again 8/16/32/64" in mr
    assert r["geometria"]["i"] == 12750
    assert abs(r["geometria"]["matriz_cheia_mb"] - 7803.0) < 1.0
    # e a MESMA recusa morde o cenário mascote (família wan) com override ruim
    r2, e2 = _sem_excecao(m.receita, "wan2.2_ti2v_5B_fp16.safetensors",
                          "mascote_i2v_wan", prompt="x", seed=1,
                          start_image="f.png", width=960, height=544,
                          length=97)
    assert e2 is None and r2["ok"] is False \
        and r2["motivo"] == "recusa_escopo:attn_split_oom4"


def test_mascote_1280x704_nao_dispara_oom4():
    """Sem falso positivo: o palco histórico 1280×704×121 tem i=27280
    DIVISÍVEL por 16 — por isto as 2 provas históricas fatiaram bem."""
    r, e = _sem_excecao(m.receita, "wan2.2_ti2v_5B_fp16.safetensors",
                        "mascote_i2v_wan", prompt="x", seed=1,
                        start_image="f.png")
    assert e is None and r["ok"] is True, r.get("motivo")
    o4 = r["meta"]["attn_oom4"]
    assert o4["status"] == "passa" and o4["i"] == 27280
    assert 27280 % o4["k"] == 0 and o4["k"] >= 8


def test_canonica_plano_de_uso_usa_a_geometria_do_cenario():
    p, e = _sem_excecao(m.plano_de_uso, m.pesos_wan_fp16_mb(), 13868,
                        cenario="canonico_wan22_ti2v")
    assert e is None
    assert p["veredito"] in GAB["veredito_r28"], p.get("motivo")
    assert (p["geometria_da_familia"]["width"],
            p["geometria_da_familia"]["height"],
            p["geometria_da_familia"]["frames"]) == (832, 480, 97)


def test_canonica_declaracao_de_isolamento():
    d = m.o_que_foi_isolado("canonico_wan22_ti2v")
    fixos = {i["variavel"]: i["valor"] for i in d["isolados"]}
    assert fixos["sampler"] == "euler" and fixos["steps"] == 20
    assert "VAEDecodeTiled" in fixos["vae_decode"]
    assert "832×480×97" in fixos["geometria"]
    assert "divis" in d["variavel_livre"]  # geometria divisível é a variável
    assert "REVOGADO" in m.o_que_foi_isolado("h3_hybrid_i2v")["status"]


# ── recusas fail-closed ──────────────────────────────────────────────────────

def test_recusa_fl2va_modo_ausente():
    """FL2VA: pesos existem, nó não — recusa com o motivo ao vivo."""
    for mod in ("minimax_h3_fl2va_pruned-UD-Q2_K_XL.gguf",
                "minimax_h3_fl2va_pruned-Q2_K.gguf"):
        r, e = _sem_excecao(m.receita, mod, "h3_hybrid_i2v",
                            prompt="x", seed=1)
        assert e is None and r["ok"] is False, mod
        assert r["motivo"].startswith("mod_recusado"), mod
        assert "FL2VA" in r["motivo_recusa"], mod
        assert "image/reference/digital_human" in r["motivo_recusa"], mod


def test_recusa_prompt_h3_com_linha_vazia():
    r, e = _sem_excecao(m.receita, "minimax_h3_ref2va_pruned-Q2_K.gguf",
                        "h3_hybrid_i2v",
                        prompt="cena um do mascote\n\ncena dois do mascote",
                        seed=1)
    assert e is None and r["ok"] is False \
        and "bloco_continuo" in r["motivo"]


def test_recusa_mod_de_familia_errada():
    r, e = _sem_excecao(m.receita, "wan2.2_ti2v_5B_fp16.safetensors",
                        "h3_hybrid_i2v", prompt="x", seed=1)
    assert e is None and r["ok"] is False \
        and "familias_diferentes" in r["motivo"]
    r2, e2 = _sem_excecao(m.receita, "minimax_h3_ref2va_pruned-Q2_K.gguf",
                          "mascote_i2v_wan", prompt="x", seed=1,
                          start_image="f.png")
    assert e2 is None and r2["ok"] is False


def test_receita_livres_exigem_plano_explicito():
    base = dict(prompt="x", seed=1, start_image="f.png")
    r, e = _sem_excecao(m.receita, "minimax_h3_ref2va_pruned-Q2_K.gguf",
                        "livre_h3", **base)
    assert e is None and r["ok"] is False \
        and "plano_explicito" in r["motivo"]
    r2, e2 = _sem_excecao(m.receita, "wan2.2_ti2v_5B_fp16.safetensors",
                          "livre_wan", **base)
    assert e2 is None and r2["ok"] is False
    r3, e3 = _sem_excecao(m.receita, "minimax_h3_ref2va_pruned-Q2_K.gguf",
                          "livre_h3", sampler="ddim", scheduler="karras",
                          steps=8, cfg=1.5, **base)
    assert e3 is None and r3["ok"] is True
    assert r3["grafo"]["10"]["inputs"]["sampler_name"] == "ddim"
    assert r3["grafo"]["11"]["inputs"]["steps"] == 8


def test_receita_nunca_emite_no_do_deny_nem_vae_int8():
    for mod, cen, extra, espera_ok in (
            ("minimax_h3_ref2va_pruned-Q2_K.gguf", "h3_hybrid_i2v",
             dict(prompt="x", seed=1), False),   # h3 vídeo = recusa beco
            ("minimax_h3_ref2va_pruned-Q3_K.gguf", "h3_hybrid_i2v",
             dict(prompt="x", seed=1), False),   # idem
            ("wan2.2_ti2v_5B_fp16.safetensors", "mascote_i2v_wan",
             dict(prompt="x", seed=1, start_image="f.png"), True),
            ("Wan2.2-TI2V-5B-Q4_K_M.gguf", "mascote_i2v_wan",
             dict(prompt="x", seed=1, start_image="f.png"), True),
            ("wan2.2_ti2v_5B_fp16.safetensors", "canonico_wan22_ti2v",
             dict(prompt="x", seed=1, start_image="f.png"), True)):
        r, _ = _sem_excecao(m.receita, mod, cen, **extra)
        assert r.get("ok") is espera_ok, (mod, cen, r.get("motivo"))
        if not espera_ok:
            continue  # recusa não tem grafo — nada a emitir
        tipos = {n["class_type"] for n in r["grafo"].values()}
        assert tipos.isdisjoint(set(GAB["nos"]["deny"]))
        assert tipos <= set(GAB["nos"]["allow"])
        vae_carregados = [n["inputs"]["vae_name"] for n in r["grafo"].values()
                          if n["class_type"] == "VAELoader"]
        assert all("int8" not in v for v in vae_carregados)


# ── plano_de_uso (comfyui-jev importado, R2) ─────────────────────────────────

def test_plano_h3_cabe_com_offload():
    p, e = _sem_excecao(m.plano_de_uso, m.pesos_h3_hybrid_mb(), 13868,
                        cenario="h3_hybrid_i2v")
    assert e is None
    assert p["veredito"] == "cabe_com_offload", p.get("motivo")
    assert round(p["medidas"]["deficit_mb"]) == 3480
    assert "comfyui-jev" in p["fonte_unica"]
    assert p["geometria_da_familia"]["familia"] == "h3"


def test_plano_wan_q4_cabe_sem_offload():
    """Q4_K_M baixado hoje CABE no orçamento — caber não é estar provado."""
    pk = GAB["pesos_conhecidos_mb_dec"]
    pesos = {"unet_wan_q4": pk["Wan2.2-TI2V-5B-Q4_K_M.gguf"],
             "umt5": pk["umt5_xxl_fp8_e4m3fn_scaled.safetensors"],
             "vae_wan": pk["wan2.2_vae.safetensors"]}
    p, e = _sem_excecao(m.plano_de_uso, pesos, 13868,
                        cenario="mascote_i2v_wan")
    assert e is None
    assert p["veredito"] == "cabe", p.get("motivo")
    assert p["geometria_da_familia"]["frames"] == 121


def test_plano_sem_jev_fail_closed():
    original = m.JEV_MECANICA_PATH
    m.JEV_MECANICA_PATH = "/tmp/opencode/jev-inexistente.py"
    try:
        p, e = _sem_excecao(m.plano_de_uso, 1000, 13868)
        assert e is None
        assert p["ok"] is False and "jev" in p["motivo"].lower()
    finally:
        m.JEV_MECANICA_PATH = original
    p2, e2 = _sem_excecao(m.plano_de_uso, m.pesos_wan_fp16_mb(), 13868,
                           cenario="mascote_i2v_wan")
    assert e2 is None and p2["veredito"] in GAB["veredito_r28"]


def test_plano_entrada_ruim_fail_closed():
    for pesos, util in ((None, 13868), ("x", 13868), (-1, 13868),
                        ({}, 13868), (1000, None), (1000, "y")):
        p, e = _sem_excecao(m.plano_de_uso, pesos, util)
        assert e is None, (pesos, util)
        assert p.get("veredito") == "nao_cabe", (pesos, util)


# ── doutrina do crivo ────────────────────────────────────────────────────────

def test_o_que_foi_isolado_backbones_fixam_o_plano():
    for cen, sampler, steps in (("h3_hybrid_i2v", "res_multistep", 4),
                                ("mascote_i2v_wan", "uni_pc", 20)):
        d = m.o_que_foi_isolado(cen)
        fixos = {i["variavel"]: i["valor"] for i in d["isolados"]}
        assert fixos["sampler"] == sampler and fixos["steps"] == steps
        assert "mod" in d["variavel_livre"], cen


def test_declara_que_nao_isolou_nada():
    """OBRIGATÓRIO: cenários livres e comparações entre famílias = NADA."""
    for cen in ("livre_h3", "livre_wan", "comparacao_h3_vs_wan",
                "cenario_desconhecido"):
        d = m.o_que_foi_isolado(cen)
        assert d["isolados"] == [], cen
        assert "NADA" in d["declaracao"], cen
        assert "atribuível" in d["declaracao"] or \
            "atribuivel" in d["declaracao"].lower(), cen


# ── envelope fail-closed (OBRIGATÓRIO) ──────────────────────────────────────

ARGV_CANONICO = ["main.py", "--listen", "127.0.0.1", "--port", "8189",
                 "--lowvram", "--use-split-cross-attention",
                 "--reserve-vram", "2.5", "--disable-pinned-memory",
                 "--disable-async-offload"]

ENVELOPE_H3 = {
    "veredito": "cabe_com_offload",
    "unet": "minimax_h3_ref2va_pruned-Q2_K.gguf",
    "vae_video": "minimax_h3_video_vae_fp16.safetensors",
    "sampler": "res_multistep",
    "scheduler": "simple",
    "steps": 4,
    "frames": 72,
    "fps": 24,
    "isolados": ["sampler", "steps"],
    "motivo": "backbone h3 provado; quantização é a variável isolada",
    "argv": ARGV_CANONICO,
    "no_latent": "MiniMaxH3EasyOutput",
}


def test_envelope_valido_passa_nas_duas_familias():
    out = m.validar_envelope(dict(ENVELOPE_H3))
    assert out["valido"] is True and out["veredito"] == "cabe_com_offload"
    env_wan = dict(ENVELOPE_H3, unet="wan2.2_ti2v_5B_fp16.safetensors",
                   vae_video="wan2.2_vae.safetensors", sampler="uni_pc",
                   steps=20, frames=121,
                   no_latent="Wan22ImageToVideoLatent")
    out2 = m.validar_envelope(env_wan)
    assert out2["valido"] is True, out2.get("motivo")


def test_campo_faltando_no_envelope_veredito_negativo_sem_excecao():
    for campo in GAB["envelope"]["campos_obrigatorios"]:
        env = dict(ENVELOPE_H3)
        del env[campo]
        out, e = _sem_excecao(m.validar_envelope, env)
        assert e is None, campo
        assert out["valido"] is False and out["veredito"] == "nao_cabe", campo
        assert campo in out["motivo"], campo
    for ruim in ({}, None, [], 7, "x",
                 {**ENVELOPE_H3, "steps": "quatro"},
                 {**ENVELOPE_H3, "veredito": "cabe_talvez"},
                 {**ENVELOPE_H3, "unet": "unet_inventado.gguf"},
                 {**ENVELOPE_H3, "frames": 0},
                 {**ENVELOPE_H3, "fps": 500},
                 {**ENVELOPE_H3, "isolados": "seed"},
                 {**ENVELOPE_H3, "motivo": ""}):
        out, e = _sem_excecao(m.validar_envelope, ruim)
        assert e is None, repr(ruim)
        assert out["valido"] is False and out["veredito"] == "nao_cabe"


def test_envelope_negada_rota_morta_int8():
    """VAE int8 é rota MORTA medida — negado no envelope, sem exceção."""
    env = dict(ENVELOPE_H3,
               vae_video="minimax_h3_video_vae_int8_convrot.safetensors")
    out, e = _sem_excecao(m.validar_envelope, env)
    assert e is None
    assert out["valido"] is False and out["veredito"] == "nao_cabe"
    assert "vae_video" in out["motivo"]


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
    assert {"veredito", "unet", "vaevideo", "isolados"} <= set(defs)
    linha = _linha_da_regra(texto, "veredito")
    achados = re.findall(r"cabe_com_offload|nao_cabe|cabe", linha)
    assert sorted(achados) == ["cabe", "cabe_com_offload", "nao_cabe"]
    # barreira FÍSICA: no CORPO da gramática (sem comentários) rota morta e
    # FL2VA não existem — impossíveis de sair do amostrador
    corpo = "\n".join(l.split("#")[0] for l in texto.splitlines())
    unet_line = _linha_da_regra(corpo, "unet")
    vae_line = _linha_da_regra(corpo, "vaevideo")
    assert "int8" not in vae_line
    assert "fl2va" not in unet_line.lower()
    assert "fl2va" not in corpo.lower()
    assert "int8_convrot" not in corpo


def test_gbnf_casa_com_gabarito():
    _, texto = _lint_gbnf(os.path.join(_SKILL, "schema.gbnf"))
    samplers_g = re.findall(r'\\"([\w.-]+)\\"',
                            _linha_da_regra(texto, "sampler"))
    assert set(samplers_g) == set(GAB["samplers"]["allow"])
    unets_g = re.findall(r'\\"([\w.-]+)\\"', _linha_da_regra(texto, "unet"))
    assert set(unets_g) == set(GAB["mods"].keys())
    scheds_g = re.findall(r'\\"([\w]+)\\"',
                          _linha_da_regra(texto, "scheduler"))
    assert set(scheds_g) == set(GAB["schedulers"]["allow"])


# ── anti-invenção ────────────────────────────────────────────────────────────

def test_nenhuma_constante_de_qualidade_inventada():
    padrao = re.compile(r"\b(psnr|ssim|f1|acuracia|acurácia|score|"
                        r"precisao|precisão)\s*[:=]\s*[0-9]", re.IGNORECASE)
    for nome in ("SKILL.md", "gabarito.json", "mecanica.py"):
        texto = open(os.path.join(_SKILL, nome), encoding="utf-8").read()
        assert not padrao.search(texto), f"constante suspeita em {nome}"
    texto_md = open(os.path.join(_SKILL, "SKILL.md"), encoding="utf-8").read()
    assert "SEM medição" in texto_md or "sem medição" in texto_md
    assert "PROVADO" in texto_md  # proveniência marcada
    # recusas declaradas com o motivo (não recusa muda)
    texto_gab = json.dumps(GAB, ensure_ascii=False)
    assert "input_act_weight" in texto_gab  # rota morta com evidência
    assert "image/reference/digital_human" in texto_gab  # FL2VA com evidência


# ── OOM 3 + LoRA no-op (2026-09-26, 2 OOMs medidos) ───────────────────────────

def _grafo_com_bomba_attn():
    """Nó ModelAttentionBackend enxertado no grafo CANÔNICO wan (o h3 vídeo
    hoje é recusa_escopo, então a bomba é montada sobre o vivo)."""
    r = m.receita("wan2.2_ti2v_5B_fp16.safetensors", "canonico_wan22_ti2v",
                  prompt="x", seed=1, start_image="f.png")
    g = dict(r["grafo"])
    g["34"] = {"class_type": "ModelAttentionBackend",
               "inputs": {"model": ["48", 0],
                          "attention": "pytorch attention"}}
    return g


def test_recusa_escopo_attn_backend_materializante():
    """OOM 3 medido 2×: nó ModelAttentionBackend no grafo => recusa ANTES do
    render, com os números medidos no motivo."""
    out = m.validar_grafo(_grafo_com_bomba_attn())
    assert out["ok"] is False
    assert "recusa_escopo" in out["motivo"]
    assert "16,6323" in out["motivo_recusa"] and "15,3218" in out["motivo_recusa"]
    assert "i²" in out["motivo_recusa"] or "i2" in out["motivo_recusa"]
    # variante GGUFLoaderKJ.attention_override=sdpa: a MESMA bomba
    g2 = dict(_grafo_com_bomba_attn())
    del g2["34"]
    g2["37"]["inputs"]["attention_override"] = "sdpa"
    out2 = m.validar_grafo(g2)
    assert out2["ok"] is False and "recusa_escopo" in out2["motivo"]


def test_receitas_geradas_nao_disparam_recusa_attn():
    """Sem falso positivo: as receitas PROVADAS da skill não têm o nó
    ModelAttentionBackend (nem o h3 de estudo, nem os wan)."""
    casos = [
        ("wan2.2_ti2v_5B_fp16.safetensors", "mascote_i2v_wan",
         dict(prompt="x", seed=1, start_image="f.png")),
        ("wan2.2_ti2v_5B_fp16.safetensors", "canonico_wan22_ti2v",
         dict(prompt="x", seed=1, start_image="f.png")),
        ("Wan2.2-TI2V-5B-Q4_K_M.gguf", "mascote_i2v_wan",
         dict(prompt="x", seed=1, start_image="f.png")),
        ("minimax_h3_ref2va_pruned-Q2_K.gguf", "livre_h3",
         dict(prompt="x", seed=1, sampler="res_multistep",
              scheduler="simple", steps=4, cfg=1.0)),
    ]
    for mod, cen, extra in casos:
        r, e = _sem_excecao(m.receita, mod, cen, **extra)
        assert e is None and r["ok"] is True, (mod, cen, r.get("motivo"))
        assert m.validar_grafo(r["grafo"])["ok"] is True, (mod, cen)


def test_veredito_do_run_lora_no_op_e_lixo_apesar_do_success():
    """success + mp4 válido + >=1 'lora key not loaded' => veredito lixo.
    Prova: 2160 chaves transformer_blocks.0..59 (Qwen-Image) não casam em
    H3 (blocks.0..49) — 4 passos sem LoRA efetivo é ruído, não evidência."""
    log = "\n".join(
        f"lora key not loaded: transformer_blocks.{i}.attn.to_q.lora_up.weight"
        for i in range(3))
    out, e = _sem_excecao(m.veredito_do_run, {
        "status": "success", "mp4": "video/ComfyUI/MiniMaxH3_Easy_00001_.mp4",
        "log": log})
    assert e is None
    assert out["veredito"] == "lixo", out
    assert out["lora_keys_nao_carregadas"] == 3
    assert "no-op" in out["motivo"] or "no_op" in out["motivo"]
    assert out["status"] == "success" and out["mp4"]  # o paradoxo documentado


def test_veredito_do_run_limpo_bom_e_fail_closed():
    # run limpo => bom
    out = m.veredito_do_run({"status": "success", "mp4": "v.mp4",
                             "log": "Requested to load MiniMaxH3\nprompt executed"})
    assert out["veredito"] == "bom"
    # status de erro => lixo
    out2 = m.veredito_do_run({"status": "error", "mp4": None, "log": "x"})
    assert out2["veredito"] == "lixo"
    # evidência quebrada => lixo SEM exceção (fail-closed, campo a campo)
    for ruim in (None, {}, [], 7, "x",
                 {"status": "success", "mp4": "v.mp4"},          # sem log
                 {"status": "success", "log": "ok"},             # sem mp4
                 {"mp4": "v.mp4", "log": "ok"},                   # sem status
                 {"status": "success", "mp4": "v.mp4", "log": 42}):
        out3, e = _sem_excecao(m.veredito_do_run, ruim)
        assert e is None, repr(ruim)
        assert out3["veredito"] == "lixo", repr(ruim)


# ── recusas 2026-09-27: boot argv (A) / latent rank (B) / lora namespace (C) ──

DIR_LORAS = "{{HOME}}/pesos confyui/loras"
LORA_2512 = os.path.join(DIR_LORAS,
                         "Qwen-Image-2512-Lightning-4steps-V1.0-fp32.safetensors")
LORA_TURBO = os.path.join(DIR_LORAS,
                          "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors")
FLAGS_5 = ["--lowvram", "--use-split-cross-attention", "--reserve-vram",
           "--disable-pinned-memory", "--disable-async-offload"]
ARGV_SECO = ["main.py", "--listen", "127.0.0.1", "--port", "8189"]


def test_boot_sem_as_5_flags_recusa_com_o_que_falta_e_o_restart():
    """Falha A medida: boot 08:23:45 de 2026-09-27 SEM as flags (prev2.log:30
    'async weight offloading' + :31 'Enabled pinned memory'); reports do
    /system_stats às 08:35:36 e 08:47:24 mostravam só --listen/--port."""
    out, e = _sem_excecao(m.checar_boot, ARGV_SECO)
    assert e is None and out["ok"] is False
    assert out["motivo"] == "recusa_escopo:boot_sem_args_canonicos"
    assert sorted(out["faltando"]) == sorted(FLAGS_5)
    assert out["restart"].endswith("restart-comfy.sh")
    # o gabarito é a fonte das flags (spec = as 5 do restart-comfy.sh:47-48)
    assert sorted(GAB["boot_canonico"]["flags"]) == sorted(FLAGS_5)


def test_boot_report_como_string_tambem_recusa():
    """O report chega como string ('Arguments: main.py --listen …') — a
    normalização aceita lista E string crua."""
    out, e = _sem_excecao(m.checar_boot,
                          "Arguments: main.py --listen 127.0.0.1 --port 8189")
    assert e is None and out["ok"] is False
    assert len(out["faltando"]) == 5


def test_boot_canonico_passa_e_confere_o_argv_do_system_stats():
    out, e = _sem_excecao(m.checar_boot, ARGV_CANONICO)
    assert e is None and out["ok"] is True and out["veredito"] == "cabe"


def test_boot_sem_argv_ou_lixo_fail_closed_nunca_assume():
    """Sem argv não há prova do boot: TODAS as 5 faltam (fail-closed)."""
    for ruim in (None, "", 7, {}, ("--lowvram", 3)):
        out, e = _sem_excecao(m.checar_boot, ruim)
        assert e is None, repr(ruim)
        assert out["ok"] is False, repr(ruim)
        assert len(out["faltando"]) == 5, repr(ruim)
    # lista com UMA flag: só as outras 4 faltam (contagem exata, não binária)
    out4, _ = _sem_excecao(m.checar_boot, ["--lowvram"])
    assert out4["ok"] is False and len(out4["faltando"]) == 4


def test_boot_reserve_vram_abaixo_do_minimo_recusa():
    """reserve < 2,5 GB é troca por mesa congelada: o mesmo GPU dirige o
    KDE (restart-comfy.sh:24-27)."""
    argv_ruim = ["main.py", "--lowvram", "--use-split-cross-attention",
                 "--reserve-vram", "1.0", "--disable-pinned-memory",
                 "--disable-async-offload"]
    out, e = _sem_excecao(m.checar_boot, argv_ruim)
    assert e is None and out["ok"] is False
    assert out["motivo"] == "recusa_escopo:boot_sem_args_canonicos"
    assert "2,5" in out["motivo_recusa"] or "2.5" in out["motivo_recusa"]
    assert "KDE" in out["motivo_recusa"]


def test_latent_rank_audio_no_wan_recusa_com_esperado_e_recebido():
    """Falha B medida 2× (08:35:49.329 prev2.log:2306 e 08:47:24): latent de
    áudio é RANK 3 ([b,64,t] — nodes_audio.py:34) e o WAN22 desempacota 5D
    (wan/model.py:693) => 'expected 5, got 3' após 113,51 s de setup."""
    out, e = _sem_excecao(m.checar_latent_rank,
                          "wan2.2_ti2v_5B_fp16.safetensors", "EmptyLatentAudio")
    assert e is None and out["ok"] is False
    assert out["motivo"] == "recusa_escopo:latent_rank_incompativel"
    assert out["rank_esperado"] == "5D"
    assert out["rank_do_no"] == "3D_audio"
    assert "expected 5, got 3" in out["motivo_recusa"]
    assert "wan/model.py:693" in out["evidencia"]


def test_latent_rank_canonico_e_h3_par_passam():
    """O render de referência que PASSOU: Wan22ImageToVideoLatent
    832×480×97 no WAN22; e o híbrido H3 via MiniMaxH3EasyOutput (o par
    (video,audio))."""
    w, e1 = _sem_excecao(m.checar_latent_rank,
                         "wan2.2_ti2v_5B_fp16.safetensors",
                         "Wan22ImageToVideoLatent")
    assert e1 is None and w["ok"] is True and w["rank_esperado"] == "5D"
    q4, e2 = _sem_excecao(m.checar_latent_rank, "Wan2.2-TI2V-5B-Q4_K_M.gguf",
                          "Wan22ImageToVideoLatent")
    assert e2 is None and q4["ok"] is True  # mesma arch WAN22 => 5D
    h, e3 = _sem_excecao(m.checar_latent_rank,
                         "minimax_h3_ref2va_pruned-Q2_K.gguf",
                         "MiniMaxH3EasyOutput")
    assert e3 is None and h["ok"] is True and h["rank_esperado"] == "par_h3"
    # 2026-09-30 (E2): o Q4_K_M tem o par provado POR RENDER (não só arch)
    q4h, e4 = _sem_excecao(m.checar_latent_rank,
                           "MiniMax-H3-Ref2VA-Pruned-Q4_K_M.gguf",
                           "MiniMaxH3EasyOutput")
    assert e4 is None and q4h["ok"] is True \
        and q4h["rank_esperado"] == "par_h3"


def test_latent_rank_imagem_4d_no_wan_e_wan_5d_no_h3_recusam():
    r1, _ = _sem_excecao(m.checar_latent_rank,
                         "wan2.2_ti2v_5B_fp16.safetensors", "EmptyLatentImage")
    assert r1["ok"] is False and r1["rank_do_no"] == "4D"
    r2, _ = _sem_excecao(m.checar_latent_rank,
                         "minimax_h3_ref2va_pruned-Q2_K.gguf",
                         "Wan22ImageToVideoLatent")
    assert r2["ok"] is False and r2["rank_esperado"] == "par_h3" \
        and r2["rank_do_no"] == "5D"


def test_latent_rank_nao_verificado_fail_closed_bow_tie():
    """Nó fora do catálogo ou unet sem rank comprovado => NAO_VERIFICADO =>
    recusa (nunca passa por falta de prova)."""
    out, e = _sem_excecao(m.checar_latent_rank,
                          "wan2.2_ti2v_5B_fp16.safetensors", "NoDoFuturo")
    assert e is None and out["ok"] is False
    assert "NAO_VERIFICADO" in out["motivo"] and "no_latent" in out["motivo"]
    # unet com rank NAO_VERIFICADO (injetado no cache do gabarito)
    gab = m.gabarito()
    backup = gab["ranks_latent_por_mod"]["wan2.2_ti2v_5B_fp16.safetensors"]
    try:
        gab["ranks_latent_por_mod"]["wan2.2_ti2v_5B_fp16.safetensors"] = \
            {"rank": "NAO_VERIFICADO"}
        out2, e2 = _sem_excecao(m.checar_latent_rank,
                                "wan2.2_ti2v_5B_fp16.safetensors",
                                "Wan22ImageToVideoLatent")
        assert e2 is None and out2["ok"] is False
        assert "NAO_VERIFICADO" in out2["motivo"] and "unet" in out2["motivo"]
    finally:
        gab["ranks_latent_por_mod"]["wan2.2_ti2v_5B_fp16.safetensors"] = backup


def test_ranks_por_arch_tem_unpack_comprovado_no_gabarito():
    """O mapa de ranks da instalação: cada linha cita a linha do unpack."""
    mapa = GAB["ranks_latent_por_arch_instalacao"]
    assert mapa["wan22_ti2v"]["rank"] == "5D" \
        and "wan/model.py:693" in mapa["wan22_ti2v"]["unpack"]
    assert mapa["wan22_t2v"]["rank"] == "5D" and not mapa["wan22_t2v"]["pesos"]
    assert "model.py:693" in mapa["wan22_t2v"]["unpack"]
    assert mapa["minimax_h3"]["rank"].startswith("par") \
        and "minimax/model.py:605" in mapa["minimax_h3"]["unpack"]
    assert mapa["qwen_image21"]["rank"] == "4D" \
        and "qwen_image21/model.py:308" in mapa["qwen_image21"]["unpack"]
    assert mapa["qwen_image_2512"]["rank"] == "5D" \
        and "qwen_image/model.py:404" in mapa["qwen_image_2512"]["unpack"]
    # o catálogo de nós: o nó do canônico produce 5D, o de áudio 3D
    assert "Wan22ImageToVideoLatent" in GAB["nos_latent_por_rank"]["5D"]["nos"]
    assert "EmptyLatentImage" in GAB["nos_latent_por_rank"]["4D"]["nos"]
    assert "EmptyLatentAudio" in GAB["nos_latent_por_rank"]["3D_audio"]["nos"]
    assert "MiniMaxH3EasyOutput" in GAB["nos_latent_por_rank"]["par_h3"]["nos"]


def _mini_safetensors(caminho, chaves):
    """Fixture: safetensors com header válido e payload vazio — o gate lê
    SÓ o header (8B u64 LE + JSON), nunca um tensor."""
    header = {k: {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]}
              for k in chaves}
    blob = json.dumps(header).encode()
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, "wb") as f:
        f.write(struct.pack("<Q", len(blob)))
        f.write(blob)


def test_lora_namespace_qwen251_contra_wan_zero_casadas_real():
    """Falha C medida 4× em 2026-09-27: o 2512-Lightning (2160 chaves,
    720 módulos transformer_blocks.0..59) contra o wan (diffusion_model.
    blocks.0..29) = 0 casadas — no-op total descoberto APÓS o render."""
    if not os.path.exists(LORA_2512):
        return  # sem o arquivo real nesta máquina, não há header para ler
    out, e = _sem_excecao(m.checar_lora_namespace, LORA_2512,
                          "wan2.2_ti2v_5B_fp16.safetensors")
    assert e is None and out["ok"] is False
    assert out["motivo"] == "recusa_escopo:lora_namespace_nao_casa"
    assert out["chaves_lora"] == 2160
    assert out["modulos_lora"] == 720
    assert out["casadas"] == 0
    # e contra o H3 também é 0 (transformer_blocks não existe lá)
    out_h3, _ = _sem_excecao(m.checar_lora_namespace, LORA_2512,
                             "minimax_h3_ref2va_pruned-Q2_K.gguf")
    assert out_h3["ok"] is False and out_h3["casadas"] == 0


def test_lora_namespace_turbo_contra_h3_casa_as_208_e_contra_wan_zero():
    """O caso BOM: as 624 chaves (208 módulos) diffusion_model.blocks.0..49
    + token_refiner do LoRA H3 turbo CASAM com o H3 Q2_K (208/208, a
    mesma contagem do merge-lora-gguf) e NÃO casam com o wan."""
    if not os.path.exists(LORA_TURBO):
        return
    ok, e = _sem_excecao(m.checar_lora_namespace, LORA_TURBO,
                         "minimax_h3_ref2va_pruned-Q2_K.gguf")
    assert e is None and ok["ok"] is True
    assert ok["casadas"] == 208 and ok["nao_casadas"] == 0
    assert ok["chaves_lora"] == 624
    ruim, _ = _sem_excecao(m.checar_lora_namespace, LORA_TURBO,
                           "wan2.2_ti2v_5B_fp16.safetensors")
    assert ruim["ok"] is False and ruim["casadas"] == 0


def test_lora_namespace_header_only_com_fixture_e_fail_closed():
    """Header-only (zero tensor): fixture sintética + caminhos ruins."""
    fx = "/tmp/opencode/apv-test-lora.safetensors"
    _mini_safetensors(fx, [
        "diffusion_model.blocks.0.attn.qkv_proj.lora_down.weight",
        "diffusion_model.blocks.0.attn.qkv_proj.lora_up.weight",
        "diffusion_model.blocks.0.attn.qkv_proj.alpha",
        "transformer_blocks.0.attn.to_q.lora_down.weight",
        "transformer_blocks.0.attn.to_q.lora_up.weight"])
    try:
        ok, e = _sem_excecao(m.checar_lora_namespace, fx,
                             "minimax_h3_ref2va_pruned-Q2_K.gguf")
        assert e is None and ok["ok"] is True
        assert ok["modulos_lora"] == 2 and ok["casadas"] == 1
        assert ok["nao_casadas"] == 1
        # o mesmo arquivo no wan: 0 casadas (prefixo/blocos errados)
        ruim, _ = _sem_excecao(m.checar_lora_namespace, fx,
                               "wan2.2_ti2v_5B_fp16.safetensors")
        assert ruim["ok"] is False and ruim["casadas"] == 0
    finally:
        os.path.exists(fx) and os.remove(fx)
    # arquivo inexistente e unet sem inventário comprovado: fail-closed
    for ruim, unet in (("/tmp/opencode/nao-existe.safetensors",
                       "wan2.2_ti2v_5B_fp16.safetensors"),
                       (LORA_2512, "Wan2.2-TI2V-5B-Q4_K_M.gguf")):
        out, e = _sem_excecao(m.checar_lora_namespace, ruim, unet)
        assert e is None and out["ok"] is False, (ruim, unet)
    # nome de LoRA resolvido no diretório canônico
    if os.path.exists(LORA_2512):
        by_name, _ = _sem_excecao(m.checar_lora_namespace,
                                  "Qwen-Image-2512-Lightning-4steps-V1.0-fp32.safetensors",
                                  "wan2.2_ti2v_5B_fp16.safetensors")
        assert by_name["ok"] is False and by_name["casadas"] == 0


def test_envelope_agora_exige_argv_e_no_latent_fail_closed():
    """Sem argv não há prova do boot (recusa A); sem no_latent não há como
    auditar o rank (recusa B). O envelope CANÔNICO agora carrega os dois."""
    for campo in ("argv", "no_latent"):
        env = dict(ENVELOPE_H3)
        del env[campo]
        out, e = _sem_excecao(m.validar_envelope, env)
        assert e is None and out["valido"] is False
        assert campo in out["motivo"], campo
    # argv presente mas SECO => recusa de escopo com o que falta
    env = dict(ENVELOPE_H3, argv=ARGV_SECO)
    out, e = _sem_excecao(m.validar_envelope, env)
    assert e is None and out["valido"] is False
    assert out["motivo"] == "recusa_escopo:boot_sem_args_canonicos"
    assert len(out["faltando"]) == 5 and out["restart"].endswith("restart-comfy.sh")
    # nó de latent errado para o unet => recusa de escopo com esperado/recebido
    env = dict(ENVELOPE_H3, no_latent="EmptyLatentAudio")
    out2, e2 = _sem_excecao(m.validar_envelope, env)
    assert e2 is None and out2["valido"] is False
    assert out2["motivo"] == "recusa_escopo:latent_rank_incompativel"
    assert out2["rank_esperado"] == "par_h3" and out2["rank_do_no"] == "3D_audio"


def test_envelope_com_lora_de_namespace_errado_negado_antes_do_render():
    """O envelope que traga lora ganha o gate C: 2160 chaves contra o wan =
    recusa com a contagem exata, ANTES de gastar GPU."""
    if not os.path.exists(LORA_2512):
        return
    env = dict(ENVELOPE_H3, unet="wan2.2_ti2v_5B_fp16.safetensors",
               vae_video="wan2.2_vae.safetensors", sampler="euler",
               steps=20, frames=97, no_latent="Wan22ImageToVideoLatent",
               lora="Qwen-Image-2512-Lightning-4steps-V1.0-fp32.safetensors")
    out, e = _sem_excecao(m.validar_envelope, env)
    assert e is None and out["valido"] is False
    assert out["motivo"] == "recusa_escopo:lora_namespace_nao_casa"
    assert out["casadas"] == 0 and out["modulos_lora"] == 720
    # o mesmo envelope com o LoRA H3 turbo... no wan também recusa (0 casas)
    env2 = dict(env, lora="minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors")
    out2, e2 = _sem_excecao(m.validar_envelope, env2)
    assert e2 is None and out2["valido"] is False \
        and out2["motivo"] == "recusa_escopo:lora_namespace_nao_casa"
    # sem lora no envelope, o gate C não se aplica (render sem LoRA é legítimo)
    out3, e3 = _sem_excecao(m.validar_envelope,
                            {k: v for k, v in env.items() if k != "lora"})
    assert e3 is None and out3["valido"] is True, out3.get("motivo")


def test_gbnf_casa_com_gabarito_estendida():
    _, texto = _lint_gbnf(os.path.join(_SKILL, "schema.gbnf"))
    nos_g = re.findall(r'\\"([\w.]+)\\"', _linha_da_regra(texto, "nolatent"))
    todos_nos = set()
    for esp in GAB["nos_latent_por_rank"].values():
        todos_nos.update(esp["nos"])
    assert set(nos_g) == todos_nos
    # argv: lista de strings (o boot do servidor entra pela gramática)
    assert re.search(r'^argv\s*::=\s*"\[', texto, re.MULTILINE)
    # lora: campo OPCIONAL — regra própria e uso como lora? na root
    lora_g = re.findall(r'\\"([\w.-]+)\\"', _linha_da_regra(texto, "lora"))
    assert lora_g == ["lora"]
    corpo = "\n".join(l.split("#")[0] for l in texto.splitlines())
    assert "lora?" in corpo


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
