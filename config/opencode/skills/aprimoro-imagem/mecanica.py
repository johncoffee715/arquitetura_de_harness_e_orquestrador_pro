#!/usr/bin/env python3
"""
mecanica.py — aprimoro-imagem: receita ComfyUI por cenário (R61) + orçamento
(importado de comfyui-jev, R2) + declaração de isolamento (doutrina do crivo).

Forja 2026-09-26 (executor-f4 — task "QUARTO DE QUARTETOS — IMAGEM").

O ERRO METODOLÓGICO QUE ESTA SKILL CORRIGE: o crivo A/B de 2026-09-26 variou
UMA variável (quantização do unet) sob UM pipeline fixo (euler/simple, 20
passos, cfg 1.0, 1024×1024 via resolution=1024, VAE bf16, encoder
qwen3vl_8b_int8_convrot). Aquilo mediu QUANTIZAÇÃO, não pipeline: as outras 3
quantizações não foram provadas piores — foram provadas piores SOB aquele
pipeline. Tradução do que o ecossistema LLM já faz para geração:
  R61 sampling por responsabilidade  -> sampler/scheduler/PROMPT por cenário
  prompt expansion                   -> campo prompt_expandido decidido FORA
                                       do grafo (nó PromptExpander AUSENTE)
  R104 criva piso de quantização     -> plano_de_uso diz quando o degrau paga
  crivo com variável declarada       -> o_que_foi_isolado OBRIGA a declarar

PROVADO (medição humana, crivo 2026-09-26): cand-A-qwen21-Q2_K.gguf é o
canônico sob o pipeline fixo. NENHUMA outra afirmação de qualidade existe
aqui: nenhum sampler além de euler foi medido, nenhum cenário de template foi
medido, nenhum número de qualidade foi inventado.

NÃO EXISTE (a skill se recusa a fingir que existe):
  - prompt expansion IN-GRAPH: o modelo PE (9471 MB dec) está no disco mas o
    nó consumidor PromptExpander está AUSENTE do /object_info (verificado ao
    vivo 2026-09-26). Recusa = única opção não-alucinada.
  - qwen-image-2.1-Q4_K_M.gguf: no disco (16:11) mas AUSENTE do /object_info
    vivo (17:0x) — fora do allow até re-verificação.

API (fail-closed em TUDO — nenhuma função pública levanta exceção):
    receita(mod, cenario, ...)      -> grafo ComfyUI API-format por cenário
    plano_de_uso(mb_pesos, util_mb) -> veredito R28 via comfyui-jev importado
    o_que_foi_isolado(cenario)      -> variáveis fixadas OU confissão de nada
    validar_envelope(env)           -> campo faltando => veredito negativo
    validar_grafo(grafo)            -> nós no allow, refs resolvem, DAG

CLI:
    mecanica.py --receita cand-A-qwen21-Q2_K crivo_ab --prompt "..." --seed 7
    mecanica.py --plano 12493 13868
    mecanica.py --isolados crivo_ab
    mecanica.py --selftest

stdlib pura. Testes de comportamento: tests/test_aprimoro_imagem.py.
"""

import argparse
import importlib.util
import json
import os
import sys

# ───────────────────────── caminhos e quarteto (R85/R91) ────────────────────

_AQUI = os.path.dirname(os.path.realpath(__file__))
_RAIZ_SKILLS = os.path.dirname(_AQUI)
GABARITO_PATH = os.path.join(_AQUI, "gabarito.json")
GBNF_PATH = os.path.join(_AQUI, "schema.gbnf")
MD_PATH = os.path.join(_AQUI, "SKILL.md")
JEV_MECANICA_PATH = os.path.join(_RAIZ_SKILLS, "comfyui-jev", "mecanica.py")
# reserve intocável (comfyui-jev): o mesmo GPU dirige o monitor KDE.
RESERVE_VRAM_MINIMO_MB = 2500

_QUARTETO_COMPLETO = all(os.path.isfile(p)
                         for p in (MD_PATH, GABARITO_PATH,
                                   os.path.realpath(__file__), GBNF_PATH))


def _fail(motivo, **extra):
    """Envelope negativo padrão — SEM exceção, SEM invenção."""
    env = {"skill": "aprimoro-imagem", "ok": False,
           "veredito": "nao_cabe", "motivo": motivo}
    env.update(extra)
    return env


_GAB_CACHE = None


def gabarito():
    """Contrato allow/deny (fonte única R77). Fail-closed: {} se ilegível."""
    global _GAB_CACHE
    if _GAB_CACHE is not None:
        return _GAB_CACHE
    try:
        with open(GABARITO_PATH, encoding="utf-8") as f:
            _GAB_CACHE = json.load(f)
            return _GAB_CACHE
    except Exception:  # noqa: BLE001 — contrato é NUNCA levantar
        return {}


def _ignicao_ok():
    """R91: sem quarteto completo não há ignição — tudo vira recusa."""
    return _QUARTETO_COMPLETO and bool(gabarito())


def _importar_jev(caminho=None):
    """Importa o motor canônico comfyui-jev (R2 — recurso único global).

    Levanta só DENTRO de si; quem chama decide fail-closed.
    """
    alvo = caminho or JEV_MECANICA_PATH
    if not os.path.isfile(alvo):
        return None
    spec = importlib.util.spec_from_file_location("comfyui_jev_canonico", alvo)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ────────────────────────────── grafo base (prova) ───────────────────────────
# Wiring ESPELHADO dos workflows provados (qwen-image-2.1/workflows/
# qwen21_t2i_*.json + crivo 2026-09-26): o latent sai do PRÓPRIO
# TextEncodeQwenImage21 (output 2) — EmptySD3LatentImage não é necessário.
# Nós usados: TODOS do allow-list do gabarito, verificados no /object_info.

def _grafo_base(mod_arquivo, prompt, seed, steps, cfg, sampler, scheduler,
                resolution, negativo, filename_prefix):
    return {
        "10": {"class_type": "UnetLoaderGGUF",
               "inputs": {"unet_name": mod_arquivo}},
        "11": {"class_type": "CLIPLoader",
               "inputs": {"clip_name": gabarito().get("encoder_fixo", ""),
                           "type": "qwen_image", "device": "default"}},
        "12": {"class_type": "VAELoader",
               "inputs": {"vae_name": gabarito().get("vae_fixo", "")}},
        "13": {"class_type": "TextEncodeQwenImage21",
               "inputs": {"clip": ["11", 0], "prompt": prompt,
                           "negative_prompt": negativo,
                           "resolution": int(resolution)}},
        "15": {"class_type": "KSampler",
               "inputs": {"model": ["10", 0], "seed": int(seed),
                           "control_after_generate": "fixed",
                           "steps": int(steps), "cfg": float(cfg),
                           "sampler_name": sampler, "scheduler": scheduler,
                           "positive": ["13", 0], "negative": ["13", 1],
                           "latent_image": ["13", 2], "denoise": 1.0}},
        "16": {"class_type": "VAEDecode",
               "inputs": {"samples": ["15", 0], "vae": ["12", 0]}},
        "17": {"class_type": "SaveImage",
               "inputs": {"images": ["16", 0],
                           "filename_prefix": filename_prefix}},
    }


def validar_grafo(grafo):
    """Validação determinística: nós no allow, refs resolvem, acíclico."""
    if not isinstance(grafo, dict) or not grafo:
        return {"ok": False, "motivo": "grafo_vazio_ou_invalido",
                "erros": ["grafo"]}
    gab = gabarito()
    allow = set(gab.get("nos", {}).get("allow", []))
    deny = set(gab.get("nos", {}).get("deny", []))
    erros = []
    for nid, no in grafo.items():
        ct = no.get("class_type") if isinstance(no, dict) else None
        if not ct:
            erros.append(f"{nid}:class_type")
            continue
        if ct in deny:
            erros.append(f"{nid}:{ct} esta_no_deny")
        elif allow and ct not in allow:
            erros.append(f"{nid}:{ct} fora_do_allow")
        for campo, val in (no.get("inputs") or {}).items():
            if isinstance(val, list) and len(val) == 2:
                ref, slot = val
                if str(ref) not in grafo:
                    erros.append(f"{nid}.{campo} -> no_inexistente {ref}")
                elif not isinstance(slot, int):
                    erros.append(f"{nid}.{campo} slot_nao_int")
    # DAG (Kahn): ciclo = grafo impossível de executar
    if not erros:
        graus = {nid: 0 for nid in grafo}
        for nid, no in grafo.items():
            for val in (no.get("inputs") or {}).values():
                if isinstance(val, list) and len(val) == 2 and str(val[0]) in grafo:
                    graus[nid] += 1
        fila = [nid for nid, g in graus.items() if g == 0]
        vistos = 0
        while fila:
            atual = fila.pop()
            vistos += 1
            for nid, no in grafo.items():
                for val in (no.get("inputs") or {}).values():
                    if isinstance(val, list) and len(val) == 2 and str(val[0]) == atual:
                        graus[nid] -= 1
                        if graus[nid] == 0:
                            fila.append(nid)
        if vistos != len(grafo):
            erros.append("ciclo_no_grafo")
    return {"ok": not erros, "motivo": "grafo_valido" if not erros
            else "grafo_invalido", "erros": erros}


# ─────────────────────────── receita por cenário (R61) ───────────────────────

def receita(mod, cenario="crivo_ab", prompt=None, seed=None, assunto=None,
            texto=None, resolution=None, sampler=None, scheduler=None,
            steps=None, cfg=None):
    """Grafo ComfyUI API-format com sampling escolhido pelo CENÁRIO.

    Fail-closed: mod/cenário fora do contrato, parâmetro exigido ausente ou
    quarteto incompleto => {"ok": False, ...}, NUNCA exceção.
    """
    if not _ignicao_ok():
        return _fail("quarteto_incompleto_r85_r91 — sem ignição")
    gab = gabarito()
    mods = gab.get("mods", {})
    cenarios = gab.get("cenarios", {})
    if mod not in mods:
        recusados = gab.get("mods_recusados", {})
        extra = (f" (motivo: {recusados[mod]})" if mod in recusados else "")
        return _fail(f"mod_nao_permitido:{mod}{extra}",
                     permitidos=sorted(mods))
    if cenario not in cenarios:
        return _fail(f"cenario_nao_permitido:{cenario}",
                     permitidos=sorted(cenarios))

    esp = cenarios[cenario]
    exige = set(esp.get("exige", []))
    # seed: no crivo é do chamador (reprodutibilidade obrigatória); nos
    # demais, default declarado 0 — nunca inventado silenciosamente.
    seed_efetiva = seed if seed is not None else (None if "seed" in exige else 0)
    if "prompt" in exige and not prompt:
        return _fail("prompt_obrigatorio_neste_cenario", cenario=cenario)
    if "seed" in exige and seed is None:
        return _fail("seed_obrigatoria_neste_cenario",
                     cenario=cenario)
    if "assunto_ou_prompt" in exige and not (prompt or assunto):
        return _fail("exige_prompt_ou_assunto", cenario=cenario)
    if "texto_ou_prompt" in exige and not (prompt or texto):
        return _fail("exige_prompt_ou_texto", cenario=cenario)

    if cenario == "livre":
        faltando = [c for c in ("sampler", "scheduler", "steps", "cfg")
                    if locals().get(c) is None]
        if faltando:
            return _fail("cenario_livre_exige_plano_explicito",
                         faltando=faltando)
        if sampler not in gab.get("samplers", {}).get("allow", []):
            return _fail(f"sampler_fora_do_allow:{sampler}")
        if scheduler not in gab.get("schedulers", {}).get("allow", []):
            return _fail(f"scheduler_fora_do_allow:{scheduler}")

    # prompt final: verbatim > template preenchido
    template = esp.get("template")
    prompt_final = prompt
    aviso_template = None
    if prompt_final is None and template:
        prompt_final = template
        if "{assunto}" in template:
            if assunto:
                prompt_final = template.replace("{assunto}", str(assunto))
            else:
                return _fail("template_exige_assunto", cenario=cenario)
        if "{texto}" in template:
            if texto:
                prompt_final = prompt_final.replace("{texto}", str(texto))
            else:
                return _fail("template_exige_texto", cenario=cenario)
        aviso_template = f"template de cenário aplicado ({cenario})"

    sampler_e = esp.get("sampler", sampler)
    scheduler_e = esp.get("scheduler", scheduler)
    steps_e = esp.get("steps", steps)
    cfg_e = esp.get("cfg", cfg)
    resolution_e = esp.get("resolution", 1024) if resolution is None else resolution
    if sampler_e not in gab.get("samplers", {}).get("allow", []):
        return _fail(f"sampler_fora_do_allow:{sampler_e}")
    if scheduler_e not in gab.get("schedulers", {}).get("allow", []):
        return _fail(f"scheduler_fora_do_allow:{scheduler_e}")

    prefixo = f"aprimoro-imagem/{cenario}"
    grafo = _grafo_base(mod, prompt_final, seed_efetiva, steps_e, cfg_e,
                        sampler_e, scheduler_e, resolution_e,
                        gab.get("negativo_padrao", ""), prefixo)
    check = validar_grafo(grafo)
    if not check["ok"]:
        return _fail("grafo_gerado_invalido", erros=check["erros"])

    return {
        "ok": True,
        "skill": "aprimoro-imagem",
        "grafo": grafo,
        "meta": {
            "cenario": cenario, "mod": mod,
            "status_mod": mods[mod].get("status"),
            "sampler": sampler_e, "scheduler": scheduler_e,
            "steps": steps_e, "cfg": float(cfg_e),
            "resolution": int(resolution_e), "seed": int(seed_efetiva),
            "prompt": prompt_final,
            "aviso_template": aviso_template,
            "proven": esp.get("proven"),
            "nao_medido": list(esp.get("nao_medido", [])),
            "variavel_livre": esp.get("variavel_livre"),
            "doutrina": "nenhuma constante de qualidade: o que não foi "
                        "medido está sem número",
        },
    }


# ──────────────────────────── orçamento (via comfyui-jev) ────────────────────

def plano_de_uso(mb_pesos, util_mb, geometria=None):
    """Veredito categórico R28 (cabe|cabe_com_offload|nao_cabe).

    NÃO reimplementa nada: importa comfyui-jev (R2 recurso único global) e
    monta o inventário. util_mb => vram_total = util + reserve 2500 (o
    reserve é intocável por baixo — mesmo GPU dirige o monitor KDE).
    Fail-closed: jev ausente/entrada ruim => nao_cabe, NUNCA exceção.
    """
    if not _ignicao_ok():
        return _fail("quarteto_incompleto_r85_r91 — sem ignição")
    gab = gabarito()
    geo = dict(gab.get("geometria_padrao", {"width": 1024, "height": 1024,
                                            "frames": 1}))
    if geometria:
        geo.update(geometria)

    if isinstance(mb_pesos, dict):
        pesos = {str(k): v for k, v in mb_pesos.items()}
    else:
        pesos = {"pesos_total": mb_pesos}

    inventario = {
        "vram_total_mb": (util_mb + RESERVE_VRAM_MINIMO_MB)
                          if isinstance(util_mb, (int, float))
                          and not isinstance(util_mb, bool) else None,
        "reserve_vram_mb": RESERVE_VRAM_MINIMO_MB,
        "pesos": pesos,
        "width": geo.get("width"), "height": geo.get("height"),
        "frames": geo.get("frames"),
    }
    try:
        jev = _importar_jev()
        if jev is None:
            return _fail("comfyui_jev_indisponivel",
                         caminho_esperado=JEV_MECANICA_PATH)
        envelope = jev.orcamento(inventario)
        envelope["fonte_unica"] = (f"comfyui-jev/mecanica.py IMPORTADO "
                                   f"(R2), nao reimplementado — veredito e "
                                   f"medidas sao da aritmetica do jev")
        return envelope
    except Exception as e:  # noqa: BLE001 — contrato: NUNCA exceção
        return _fail(f"erro_no_orcamento_jev:{type(e).__name__}",
                     erro_bruto=str(e)[:200])


def pesos_do_crivo_mb():
    """Soma dos pesos do pipeline fixo (medidos em disco, MB decimais)."""
    pk = gabarito().get("pesos_conhecidos_mb_dec", {})
    chaves = ("cand-A-qwen21-Q2_K.gguf", "qwen3vl_8b_int8_convrot.safetensors",
              "qwen_image_2.1_vae_bf16.safetensors")
    return sum(pk[c] for c in chaves if c in pk)


# ──────────────────── doutrina do crivo: declaração de isolamento ───────────

def o_que_foi_isolado(cenario="crivo_ab"):
    """Variáveis que o ensemble fixa — ou confissão de que NADA isolou.

    crivo_ab: lista as variáveis fixadas pelo pipeline do crivo 2026-09-26
    (a única variável livre era o mod). Qualquer OUTRO cenário: devolve lista
    VAZIA + declaração explícita de que nada foi isolado — comparar entre
    cenários NÃO é medição isolada, e número sem variável isolada declarada
    não é atribuível.
    """
    if not _ignicao_ok():
        return {"isolados": [], "variavel_livre": None,
                "declaracao": "quarteto_incompleto_r85_r91 — sem ignição, "
                              "nada declarado"}
    if cenario == "crivo_ab":
        gab = gabarito()
        return {
            "isolados": [
                {"variavel": "prompt", "valor": "fixado pelo chamador "
                 "(obrigatório no cenário crivo_ab)"},
                {"variavel": "seed", "valor": "fixada pelo chamador "
                 "(obrigatória no cenário crivo_ab)"},
                {"variavel": "steps", "valor": 20},
                {"variavel": "cfg", "valor": 1.0},
                {"variavel": "resolucao", "valor":
                 "1024×1024 (resolution=1024 no TextEncodeQwenImage21)"},
                {"variavel": "sampler", "valor": "euler"},
                {"variavel": "scheduler", "valor": "simple"},
                {"variavel": "denoise", "valor": 1.0},
                {"variavel": "negative_prompt", "valor": ""},
                {"variavel": "vae", "valor": gab.get("vae_fixo")},
                {"variavel": "text_encoder", "valor": gab.get("encoder_fixo")},
            ],
            "variavel_livre": "mod (quantização do unet) — a ÚNICA que o "
                              "crivo de 2026-09-26 variava",
            "declaracao": "veredito entre mods só vale SOB este pipeline "
                          "fixo; sob outro pipeline, NADA foi provado",
        }
    return {
        "isolados": [],
        "variavel_livre": None,
        "declaracao": "NADA foi isolado neste cenário: o plano de sampling "
                      "por papel (R61) varia sampler+scheduler+prompt ao "
                      "mesmo tempo. Comparação entre cenários NÃO é "
                      "medição isolada. Número sem variável isolada "
                      "declarada NÃO é atribuível — antes de medir, declare "
                      "o que está fixo e o que varia.",
    }


# ─────────────────────── envelope de decisão (fail-closed) ───────────────────

def validar_envelope(env):
    """Valida o envelope do schema.gbnf. Campo faltando/inválido => veredito
    negativo (nao_cabe) + motivo, NUNCA exceção."""
    if not isinstance(env, dict):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "envelope_incompleto:envelope_nao_e_objeto"}
    gab = gabarito()
    spec = gab.get("envelope", {})
    obrigatorios = spec.get("campos_obrigatorios", [])
    for campo in obrigatorios:
        if campo not in env or env[campo] is None:
            return {"valido": False, "veredito": "nao_cabe",
                    "motivo": f"envelope_incompleto:{campo}"}
    vereditos = set(gab.get("veredito_r28", []))
    if env["veredito"] not in vereditos:
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:veredito"}
    if not isinstance(env["prompt_expandido"], str):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:prompt_expandido"}
    if env["sampler"] not in gab.get("samplers", {}).get("allow", []):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:sampler"}
    if env["scheduler"] not in gab.get("schedulers", {}).get("allow", []):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:scheduler"}
    steps = env["steps"]
    if isinstance(steps, bool) or not isinstance(steps, int) \
            or not (1 <= steps <= 10000):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:steps"}
    iso = env["isolados"]
    if not isinstance(iso, list) or any(not isinstance(i, str) for i in iso):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:isolados"}
    if not isinstance(env["motivo"], str) or not env["motivo"].strip():
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:motivo"}
    return {"valido": True, "veredito": env["veredito"],
            "motivo": "envelope_valido", "envelope": env}


# ─────────────────────────────────── CLI ─────────────────────────────────────

def _selftest():
    ok = True

    def check(nome, cond, detalhe=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + nome, detalhe, flush=True)
        ok = ok and cond

    check("quarteto-completo-ignicao", _QUARTETO_COMPLETO and bool(gabarito()))
    r = receita("cand-A-qwen21-Q2_K.gguf", "crivo_ab", prompt="um gato",
                seed=7)
    check("receita-crivo-ok", r.get("ok") is True)
    ks = r["grafo"]["15"]["inputs"]
    check("crivo-fixado", ks["steps"] == 20 and ks["cfg"] == 1.0
          and ks["sampler_name"] == "euler" and ks["scheduler"] == "simple",
          f"steps={ks['steps']} cfg={ks['cfg']}")
    check("nao-isolou-nada-fora-do-crivo",
          o_que_foi_isolado("retrato_editorial")["isolados"] == [])
    env = validar_envelope({})
    check("envelope-vazio-negativo", env["valido"] is False
          and env["veredito"] == "nao_cabe", env["motivo"])
    p = plano_de_uso(pesos_do_crivo_mb(), 13868)
    check("plano-crivo-cabe", p.get("veredito") == "cabe",
          f"veredito={p.get('veredito')}")
    pj = plano_de_uso(1, 1)
    check("plano-util-1-negativo", pj.get("veredito") == "nao_cabe",
          f"veredito={pj.get('veredito')}")
    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="aprimoro-imagem: receita por cenário + orçamento + "
                    "declaração de isolamento")
    ap.add_argument("--receita", nargs=2, metavar=("MOD", "CENARIO"),
                    help="ex: --receita cand-A-qwen21-Q2_K crivo_ab")
    ap.add_argument("--prompt")
    ap.add_argument("--assunto")
    ap.add_argument("--texto")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--plano", nargs=2, type=float,
                    metavar=("MB_PESOS", "UTIL_MB"))
    ap.add_argument("--isolados", default="crivo_ab")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return _selftest()
    if args.receita:
        mod, cen = args.receita
        mod_completo = mod if mod.endswith(".gguf") else f"{mod}.gguf"
        out = receita(mod_completo, cen, prompt=args.prompt, seed=args.seed,
                      assunto=args.assunto, texto=args.texto)
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0 if out.get("ok") else 1
    if args.plano:
        print(json.dumps(plano_de_uso(args.plano[0], args.plano[1]),
                         ensure_ascii=False, indent=1))
        return 0
    print(json.dumps(o_que_foi_isolado(args.isolados), ensure_ascii=False,
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
