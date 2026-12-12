#!/usr/bin/env python3
"""test_aprimoro_imagem.py — um teste por comportamento (TDD real).

Roda com `python3 test_aprimoro_imagem.py -v` (runner próprio, stdlib) ou
sob pytest. OBRIGATÓRIOS do contrato da task: (1) declara que não isolou
nada; (2) campo faltando no envelope => veredito negativo SEM exceção.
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
    "aprimoro_imagem_mecanica", os.path.join(_SKILL, "mecanica.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

GAB = json.load(open(os.path.join(_SKILL, "gabarito.json"), encoding="utf-8"))


# ── infra ────────────────────────────────────────────────────────────────────

def _sem_excecao(fn, *a, **kw):
    try:
        return fn(*a, **kw), None
    except Exception as e:  # pragma: no cover — o contrato é NUNCA cair aqui
        return None, e


# ── quarteto / ignição ───────────────────────────────────────────────────────

def test_quarteto_completo_ignicao():
    """R85/R91: sem as 4 peças não há ignição — e aqui elas existem."""
    assert m._QUARTETO_COMPLETO is True
    assert m.gabarito().get("skill") == "aprimoro-imagem"


def test_quarteto_incompleto_recusa_ignicao(monkeyflag=None):
    """R91: com peça faltando, TODA função pública vira recusa, sem exceção."""
    original = m._QUARTETO_COMPLETO
    m._QUARTETO_COMPLETO = False
    try:
        r, e = _sem_excecao(m.receita, "cand-A-qwen21-Q2_K.gguf", "crivo_ab",
                            prompt="x", seed=1)
        assert e is None and r["ok"] is False \
            and "quarteto_incompleto" in r["motivo"]
        p, e = _sem_excecao(m.plano_de_uso, 100, 100)
        assert e is None and p["ok"] is False
    finally:
        m._QUARTETO_COMPLETO = original


# ── receita por cenário (R61) ────────────────────────────────────────────────

def test_receita_crivo_reproduz_pipeline_fixado():
    """crivo_ab == o pipeline do crivo 2026-09-26, byte a byte no KSampler."""
    r, e = _sem_excecao(m.receita, "cand-A-qwen21-Q2_K.gguf", "crivo_ab",
                         prompt="um gato laranja", seed=7)
    assert e is None and r["ok"] is True
    ks = r["grafo"]["15"]["inputs"]
    assert ks["steps"] == 20 and ks["cfg"] == 1.0
    assert ks["sampler_name"] == "euler" and ks["scheduler"] == "simple"
    assert ks["seed"] == 7 and ks["control_after_generate"] == "fixed"
    assert ks["denoise"] == 1.0
    te = r["grafo"]["13"]["inputs"]
    assert te["resolution"] == 1024 and te["negative_prompt"] == ""
    assert r["grafo"]["11"]["inputs"]["clip_name"] == GAB["encoder_fixo"]
    assert r["grafo"]["12"]["inputs"]["vae_name"] == GAB["vae_fixo"]
    assert r["grafo"]["10"]["inputs"]["unet_name"] == "cand-A-qwen21-Q2_K.gguf"
    # latent sai do PRÓPRIO TextEncodeQwenImage21 (output 2) — wiring provado
    assert ks["latent_image"] == ["13", 2]
    assert m.validar_grafo(r["grafo"])["ok"] is True


def test_receita_crivo_exige_prompt_e_seed():
    """Crivo sem prompt/seed => recusa (o crivo FIXA essas variáveis)."""
    r, e = _sem_excecao(m.receita, "cand-A-qwen21-Q2_K.gguf", "crivo_ab")
    assert e is None and r["ok"] is False \
        and "prompt_obrigatorio" in r["motivo"]
    r2, e2 = _sem_excecao(m.receita, "cand-A-qwen21-Q2_K.gguf", "crivo_ab",
                          prompt="x")
    assert e2 is None and r2["ok"] is False \
        and "seed_obrigatoria" in r2["motivo"]


def test_receita_varia_sampling_por_cenario_r61():
    """R61: cenário escolhe sampler/scheduler/prompt — e DECLARA o não-medido."""
    retrato, e1 = _sem_excecao(m.receita, "cand-A-qwen21-Q2_K.gguf",
                                "retrato_editorial", assunto="uma violinista",
                                seed=3)
    produto, e2 = _sem_excecao(m.receita, "cand-A-qwen21-Q2_K.gguf",
                                "produto", assunto="um tênis retrô", seed=3)
    texto, e3 = _sem_excecao(m.receita, "cand-A-qwen21-Q2_K.gguf",
                             "texto_na_imagem", texto="QUARTO DE QUARTETOS",
                             seed=3)
    assert e1 is None and e2 is None and e3 is None
    assert retrato["ok"] and produto["ok"] and texto["ok"]
    # R61 de verdade: planos DIFERENTES por papel
    assert retrato["meta"]["sampler"] == "euler_ancestral"
    assert retrato["meta"]["scheduler"] == "karras"
    assert produto["meta"]["sampler"] == "euler"  # sampling provado p/ produto
    assert texto["meta"]["sampler"] == "euler"
    # hipótese declarada, SEM número:
    assert "sampler euler_ancestral" in retrato["meta"]["nao_medido"]
    assert "template de prompt de produto" in produto["meta"]["nao_medido"]
    # templates distintos por cenário
    assert retrato["meta"]["prompt"] != produto["meta"]["prompt"] \
        != texto["meta"]["prompt"]
    assert "QUARTO DE QUARTETOS" in texto["meta"]["prompt"]
    for r in (retrato, produto, texto):
        assert m.validar_grafo(r["grafo"])["ok"] is True


def test_receita_livre_exige_plano_explicito():
    """livre sem plano => recusa; com plano => grafo com o plano do chamador."""
    r, e = _sem_excecao(m.receita, "cand-A-qwen21-Q2_K.gguf", "livre",
                        prompt="x", seed=1)
    assert e is None and r["ok"] is False \
        and "plano_explicito" in r["motivo"]
    r2, e2 = _sem_excecao(m.receita, "cand-A-qwen21-Q2_K.gguf", "livre",
                          prompt="x", seed=1, sampler="heun",
                          scheduler="beta", steps=12, cfg=1.0)
    assert e2 is None and r2["ok"] is True
    assert r2["meta"]["sampler"] == "heun" \
        and r2["meta"]["steps"] == 12


def test_receita_recusa_mod_fora_do_allow():
    """Mod não-listado (ou ausente do API vivo) => recusa com motivo, sem exceção."""
    for mod in ("qwen-image-2.1-Q4_K_M.gguf", "modelo-inexistente.gguf"):
        r, e = _sem_excecao(m.receita, mod, "crivo_ab", prompt="x", seed=1)
        assert e is None and r["ok"] is False \
            and r["motivo"].startswith("mod_nao_permitido")
    # o Q4_K_M recusado traz o motivo documentado (ausente do /object_info vivo)
    r2, _ = _sem_excecao(m.receita, "qwen-image-2.1-Q4_K_M.gguf", "crivo_ab",
                         prompt="x", seed=1)
    assert "object_info" in r2["motivo"]


def test_receita_nunca_emite_no_do_deny():
    """Nós AUSENTES do /object_info jamais aparecem em nenhum cenário."""
    for cen in GAB["cenarios"]:
        r, _ = _sem_excecao(m.receita, "cand-A-qwen21-Q2_K.gguf", cen,
                            prompt="um teste", seed=1,
                            sampler="heun", scheduler="beta",
                            steps=5, cfg=1.0, assunto="x", texto="x")
        if r.get("ok"):
            tipos = {n["class_type"] for n in r["grafo"].values()}
            assert tipos.isdisjoint(set(GAB["nos"]["deny"])), cen
            assert tipos <= set(GAB["nos"]["allow"]), cen


def test_receita_mods_alternativos_aceitos_com_label_honesto():
    """cand-B/cand-C entram, mas com status NAO_PROVADO explícito (a tese)."""
    for mod in ("cand-B-qwen21-Q2_K.gguf", "cand-C-qwen21-Q3_K_XL.gguf"):
        r, e = _sem_excecao(m.receita, mod, "produto", assunto="uma caneta",
                            seed=2)
        assert e is None and r["ok"] is True
        assert r["meta"]["status_mod"] == "NAO_PROVADO_SOB_OUTROS_PIPELINES"


# ── plano_de_uso (comfyui-jev importado, R2) ─────────────────────────────────

def test_plano_de_uso_caso_real_crivo_cabe():
    """12493 MB (pesos medidos) em util 13868 => cabe, VIA comfyui-jev."""
    p, e = _sem_excecao(m.plano_de_uso, m.pesos_do_crivo_mb(), 13868)
    assert e is None
    assert p["veredito"] == "cabe", p.get("motivo")
    assert "comfyui-jev" in p.get("fonte_unica", "")
    assert p["medidas"]["deficit_mb"] == 0.0


def test_plano_de_uso_com_prompt_enhancer_cabe_com_offload():
    """Hipótese 'e se ligar o PE?': 9471 MB a mais => déficit => offload.
    (o orçamento responde hipóteses; a RECEITA continua recusando ligá-lo)"""
    pesos = {"unet_cand_a": 2466, "encoder_int8": 9351, "vae_bf16": 676,
             "prompt_enhancer_pe": 9471}
    p, e = _sem_excecao(m.plano_de_uso, pesos, 13868)
    assert e is None
    assert p["veredito"] == "cabe_com_offload"
    assert p["medidas"]["deficit_mb"] > 0


def test_plano_de_uso_absurdo_nao_cabe():
    """999999 MB não cabe nem com offload (déficit > RAM) => nao_cabe."""
    p, e = _sem_excecao(m.plano_de_uso, 999999, 13868)
    assert e is None and p["veredito"] == "nao_cabe"


def test_plano_de_uso_sem_jev_fail_closed():
    """comfyui-jev ausente => veredito negativo, SEM exceção (R2/R28)."""
    original = m.JEV_MECANICA_PATH
    m.JEV_MECANICA_PATH = "/tmp/opencode/jev-inexistente.py"
    try:
        p, e = _sem_excecao(m.plano_de_uso, 1000, 13868)
        assert e is None
        assert p["ok"] is False and "jev" in p["motivo"].lower()
    finally:
        m.JEV_MECANICA_PATH = original
    # restaura e confirma que volta a funcionar
    p2, e2 = _sem_excecao(m.plano_de_uso, 1000, 13868)
    assert e2 is None and p2["veredito"] in GAB["veredito_r28"]


def test_plano_de_uso_entrada_ruim_fail_closed():
    """util_mb/pesos inválidos => nao_cabe sem exceção (fail-closed do jev)."""
    for pesos, util in ((None, 13868), ("abc", 13868), (-5, 13868),
                        ({}, 13868), (1000, None), (1000, "x")):
        p, e = _sem_excecao(m.plano_de_uso, pesos, util)
        assert e is None, f"exceção com {pesos!r},{util!r}"
        assert p.get("veredito") == "nao_cabe", f"{pesos!r},{util!r}"


# ── doutrina do crivo: isolamento ──────────────────────────────────────────

def test_o_que_foi_isolado_crivo_lista_as_fixadas():
    """crivo_ab devolve TODAS as variáveis fixadas (steps/cfg/sampler/...)."""
    d = m.o_que_foi_isolado("crivo_ab")
    vars_ = {i["variavel"] for i in d["isolados"]}
    assert {"steps", "cfg", "sampler", "scheduler", "resolucao",
            "vae", "text_encoder"} <= vars_
    fixos = {i["variavel"]: i["valor"] for i in d["isolados"]}
    assert fixos["steps"] == 20 and fixos["cfg"] == 1.0
    assert fixos["sampler"] == "euler" and fixos["scheduler"] == "simple"
    assert "mod" in d["variavel_livre"]


def test_declara_que_nao_isolou_nada():
    """OBRIGATÓRIO: fora do crivo, a skill CONFESSA que não isolou nada."""
    for cen in ("retrato_editorial", "produto", "texto_na_imagem",
                "livre", "cenario_que_nao_existe"):
        d = m.o_que_foi_isolado(cen)
        assert d["isolados"] == [], cen
        assert "NADA" in d["declaracao"], cen
        assert "atribuível" in d["declaracao"].lower() \
            or "atribuivel" in d["declaracao"].lower(), cen


# ── envelope fail-closed (OBRIGATÓRIO) ──────────────────────────────────────

ENVELOPE_VALIDO = {
    "veredito": "cabe",
    "prompt_expandido": "editorial portrait photograph of a violinist, window light",
    "sampler": "euler_ancestral",
    "scheduler": "karras",
    "steps": 20,
    "isolados": ["sampler", "scheduler"],
    "motivo": "plano por papel R61 para retrato editorial",
}


def test_envelope_valido_passa():
    out = m.validar_envelope(dict(ENVELOPE_VALIDO))
    assert out["valido"] is True and out["veredito"] == "cabe"


def test_campo_faltando_no_envelope_veredito_negativo_sem_excecao():
    """OBRIGATÓRIO: cada campo faltando => nao_cabe + motivo, SEM exceção."""
    for campo in GAB["envelope"]["campos_obrigatorios"]:
        env = dict(ENVELOPE_VALIDO)
        del env[campo]
        out, e = _sem_excecao(m.validar_envelope, env)
        assert e is None, campo
        assert out["valido"] is False, campo
        assert out["veredito"] == "nao_cabe", campo
        assert campo in out["motivo"], campo
    # dicionário vazio, None, lista, string — NENHUM pode levantar
    for ruim in ({}, None, [], "veredito", 42,
                 {**ENVELOPE_VALIDO, "steps": "vinte"},
                 {**ENVELOPE_VALIDO, "veredito": "talvez"},
                 {**ENVELOPE_VALIDO, "sampler": "dpm_999"},
                 {**ENVELOPE_VALIDO, "scheduler": "quicksimple"},
                 {**ENVELOPE_VALIDO, "isolados": "sampler"},
                 {**ENVELOPE_VALIDO, "motivo": "  "}):
        out, e = _sem_excecao(m.validar_envelope, ruim)
        assert e is None, repr(ruim)
        assert out["valido"] is False and out["veredito"] == "nao_cabe", repr(ruim)


# ── gramática (barreira física) ──────────────────────────────────────────────

def _lint_gbnf(caminho):
    texto = open(caminho, encoding="utf-8").read()
    linhas = [l.split("#")[0] for l in texto.splitlines()]
    defs = {}
    for l in linhas:
        mm = re.match(r"^([a-zA-Z_][a-zA-Z0-9_-]*)\s*::=", l)
        if mm:
            defs[mm.group(1)] = l
    assert "root" in defs, "gramática sem regra root"
    corpo = "\n".join(l for l in linhas if "::=" in l)
    sem_classes = re.sub(r"\[[^\]]*\]", "", corpo)      # char-classes fora
    sem_strings = re.sub(r'"(?:[^"\\]|\\.)*"', "", sem_classes)  # literais fora
    usados = set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_-]*", sem_strings))
    indefinidos = usados - set(defs)
    assert not indefinidos, f"regras usadas sem definição: {indefinidos}"
    assert texto.count('"') % 2 == 0, "aspas desbalanceadas"
    return defs, texto


def _linha_da_regra(texto, regra):
    """Corpo de uma regra, tolerante ao espaçamento do alinhamento."""
    m2 = re.search(rf"^{regra}\s*::=(.*)$", texto, re.MULTILINE)
    assert m2, f"regra {regra} ausente"
    return m2.group(1)


def test_gbnf_barreira_fisica_lint():
    """schema.gbnf: root existe, toda regra usada está definida, aspas ok."""
    defs, texto = _lint_gbnf(os.path.join(_SKILL, "schema.gbnf"))
    assert {"veredito", "isolados", "str", "steps"} <= set(defs)
    linha_veredito = _linha_da_regra(texto, "veredito")
    # veredito fechado em EXATAMENTE 3 valores (R28 categórico)
    achados = re.findall(r"cabe_com_offload|nao_cabe|cabe", linha_veredito)
    assert sorted(achados) == ["cabe", "cabe_com_offload", "nao_cabe"]


def test_gbnf_casa_com_gabarito():
    """Os enums da gramática == os allow-lists do gabarito (fonte única R77)."""
    _, texto = _lint_gbnf(os.path.join(_SKILL, "schema.gbnf"))
    samplers_g = re.findall(r'\\"([\w]+)\\"',
                            _linha_da_regra(texto, "sampler"))
    assert set(samplers_g) == set(GAB["samplers"]["allow"]), \
        set(samplers_g) ^ set(GAB["samplers"]["allow"])
    scheds_g = re.findall(r'\\"([\w]+)\\"',
                          _linha_da_regra(texto, "scheduler"))
    assert set(scheds_g) == set(GAB["schedulers"]["allow"]), \
        set(scheds_g) ^ set(GAB["schedulers"]["allow"])


# ── anti-invenção ────────────────────────────────────────────────────────────

def test_nenhuma_constante_de_qualidade_inventada():
    """Nenhum número de qualidade nos artefatos — só fatos medidos."""
    padrao = re.compile(r"\b(psnr|ssim|f1|acuracia|acurácia|score|"
                        r"precisao|precisão)\s*[:=]\s*[0-9]", re.IGNORECASE)
    for nome in ("SKILL.md", "gabarito.json", "mecanica.py"):
        texto = open(os.path.join(_SKILL, nome), encoding="utf-8").read()
        assert not padrao.search(texto), f"constante suspeita em {nome}"
    # e o que é hipótese está MARCADO como tal
    texto_md = open(os.path.join(_SKILL, "SKILL.md"), encoding="utf-8").read()
    assert "hipótese de papel" in texto_md
    assert re.search(r"n[oã]o foi medido|n[aã]o medido|ningu[eé]m mediu",
                     texto_md, re.IGNORECASE), "falta a marca de não-medido"


# ── cenário upscale_model (forja R5 mídia-docs 2026-09-30) ────────────────────

def test_upscale_model_contrato_no_gabarito():
    """Cenário pós-geração documentado no contrato + nó do loader no allow."""
    assert "UpscaleModelLoader" in GAB["nos"]["allow"], "loader fora do allow"
    up = GAB.get("cenarios_pos_geracao", {}).get("upscale_model")
    assert up, "contrato upscale_model ausente do gabarito"
    assert "ImageUpscaleWithModel" in up["nos"]
    assert any("fator_upscale" in e for e in up["exige"]), \
        "envelope exige fator declarado"


def test_upscale_model_dry_run_do_envelope():
    """DRY-RUN (sem render): grafo base + cadeia upscale valida; envelope
    com fator declarado passa; fail-closed continua intacto."""
    r = m.receita("cand-A-qwen21-Q2_K.gguf", "crivo_ab",
                  prompt="um gato", seed=7)
    assert r.get("ok") is True, r.get("motivo")
    g = r["grafo"]
    # cadeia pós-geração: 2x→4x encadeado (fator composto 8x declarado)
    g["20"] = {"class_type": "UpscaleModelLoader",
               "inputs": {"model_name": "2xRealESRGAN.pth"}}
    g["21"] = {"class_type": "ImageUpscaleWithModel",
               "inputs": {"upscale_model": ["20", 0], "image": ["16", 0]}}
    g["22"] = {"class_type": "UpscaleModelLoader",
               "inputs": {"model_name": "4xRealESRGAN.pth"}}
    g["23"] = {"class_type": "ImageUpscaleWithModel",
               "inputs": {"upscale_model": ["22", 0], "image": ["21", 0]}}
    g["17"]["inputs"]["images"] = ["23", 0]  # SaveImage consome o 8x
    chk = m.validar_grafo(g)
    assert chk["ok"] is True, chk["erros"]
    env = {"veredito": "cabe",
           "prompt_expandido": "um gato",
           "sampler": "euler", "scheduler": "simple", "steps": 20,
           "isolados": ["fator_upscale: 8 = 2x→4x encadeado "
                        "(UpscaleModelLoader→ImageUpscaleWithModel ×2)"],
           "motivo": "dry-run upscale_model: pós-geração, sem re-render"}
    v = m.validar_envelope(env)
    assert v["valido"] is True, v["motivo"]
    # fail-closed intacto: nó fora do allow => grafo invalidado
    g_ruim = dict(g)
    g_ruim["24"] = {"class_type": "UltimateSDUpscale", "inputs": {}}
    assert m.validar_grafo(g_ruim)["ok"] is False, "deny allow-list furado"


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
