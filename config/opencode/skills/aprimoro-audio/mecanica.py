#!/usr/bin/env python3
"""
mecanica.py — aprimoro-audio: RECUSA DE ESCOPO + a perna de trilha de um
render de vídeo H3 + orçamento herdado (comfyui-jev importado, R2).

Forja 2026-09-26 (executor-f4 — task "QUARTO DE QUARTETOS — ÁUDIO").

ESTA SKILL NÃO É UM GERADOR DE ÁUDIO AUTÔNOMO — e declara isso como escopo.
No MiniMax H3, áudio é CONDICIONAL ao vídeo: o MESMO unet gera vídeo E áudio
no MESMO latent. Prova empírica (video-local/workflows/minimax_h3_r2v_vega.json,
nó 121): `VAEDecodeAudio(samples=[125:0])` onde 125 é o SamplerCustomAdvanced —
a mesma saída 0 que o VAEDecode (nó 122) transforma em frames. Os pesos:
  - `minimax_h3_audio_vae_fp32.safetensors` (605 MB dec) decodifica o latent
    H3 em waveform — carregado como `audio_vae` OBRIGATÓRIO do
    MiniMaxH3EasyModelAdapter no h3-hybrid provado;
  - o ClipProj (v3.1 26 MB dec — provado; celeb-mlp 304 MB dec — sem medição
    nas rotas provadas) NÃO é componente de áudio: projeta embeddings de
    TEXTO 4B→32B no condicionamento do mesmo unet.
Inventar um caminho de áudio autônomo aqui seria alucinar capacidade: os nós
Music3 EXISTEM no /object_info ao vivo (MiniMaxMusic3TextEncode,
EmptyMiniMaxMusic3LatentAudio) mas NÃO EXISTEM pesos Music3 no inventário.

API (fail-closed em TUDO — nenhuma função pública levanta exceção):
    receita(mod, cenario)             -> fragmento de trilha OU recusa
    plano_de_uso(mb_pesos, util_mb)   -> veredito R28 do PAI via comfyui-jev
    o_que_foi_isolado()               -> SEMPRE a confissão: nada isolável
    validar_envelope(env)             -> campo faltando => negativo

CLI:
    mecanica.py --receita minimax_h3_audio_vae_fp32.safetensors trilha_de_video
    mecanica.py --receita minimax_h3_audio_vae_fp32.safetensors musica_autonoma  # => recusa
    mecanica.py --plano 909 13868
    mecanica.py --selftest

stdlib pura. Testes de comportamento: tests/test_aprimoro_audio.py.
"""

import argparse
import importlib.util
import json
import os
import sys

_AQUI = os.path.dirname(os.path.realpath(__file__))
_RAIZ_SKILLS = os.path.dirname(_AQUI)
GABARITO_PATH = os.path.join(_AQUI, "gabarito.json")
GBNF_PATH = os.path.join(_AQUI, "schema.gbnf")
MD_PATH = os.path.join(_AQUI, "SKILL.md")
JEV_MECANICA_PATH = os.path.join(_RAIZ_SKILLS, "comfyui-jev", "mecanica.py")
RESERVE_VRAM_MINIMO_MB = 2500

_QUARTETO_COMPLETO = all(os.path.isfile(p)
                         for p in (MD_PATH, GABARITO_PATH,
                                   os.path.realpath(__file__), GBNF_PATH))

_GAB_CACHE = None


def _fail(motivo, veredito="recusa_escopo", **extra):
    """Envelope negativo de escopo — SEM exceção, SEM invenção."""
    env = {"skill": "aprimoro-audio", "ok": False,
           "veredito": veredito, "motivo": motivo}
    env.update(extra)
    return env


def gabarito():
    global _GAB_CACHE
    if _GAB_CACHE is not None:
        return _GAB_CACHE
    try:
        with open(GABARITO_PATH, encoding="utf-8") as f:
            _GAB_CACHE = json.load(f)
            return _GAB_CACHE
    except Exception:  # noqa: BLE001
        return {}


def _ignicao_ok():
    return _QUARTETO_COMPLETO and bool(gabarito())


def _importar_jev(caminho=None):
    alvo = caminho or JEV_MECANICA_PATH
    if not os.path.isfile(alvo):
        return None
    spec = importlib.util.spec_from_file_location("comfyui_jev_canonico", alvo)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PLACEHOLDER_LATENT = "<<LATENT_DO_RENDER_DE_VIDEO>>"
PLACEHOLDER_FRAMES = "<<FRAMES_DO_RENDER_DE_VIDEO>>"


# ─────────────────── receita: a perna de trilha (ou a recusa) ────────────────

def receita(mod="minimax_h3_audio_vae_fp32.safetensors",
            cenario="trilha_de_video", fps=24,
            latent_ref=None, frames_ref=None):
    """Só existe UM plano honesto: a trilha acoplada ao render de vídeo.

    Qualquer pedido de áudio autônomo (música, TTS, trilha solta) => recusa
    de escopo com a prova empírica — SEM exceção. O grafo devolvido é
    PARCIAL por construção: os placeholders só se resolvem dentro do grafo
    do pai (saída 0 do SamplerCustomAdvanced e do VAEDecode).
    """
    if not _ignicao_ok():
        return _fail("quarteto_incompleto_r85_r91 — sem ignição",
                    veredito="recusa_escopo")
    gab = gabarito()
    if cenario not in gab.get("cenarios", {}):
        recusados = gab.get("cenarios_recusados", {})
        motivo_base = recusados.get(cenario,
                                    f"cenario fora de escopo: {cenario}")
        return _fail(
            f"recusa_escopo:{motivo_base}",
            veredito="recusa_escopo",
            prova_empirica=gab.get("prova_empirica"),
            cenarios_aceitos=sorted(gab.get("cenarios", {})),
        )
    if mod not in gab.get("mods", {}):
        recusados = gab.get("mods_recusados", {})
        if "music3" in str(mod).lower():
            motivo = recusados.get("minimax_music3", "")
        else:
            motivo = recusados.get("qualquer_outro", "")
        return _fail(f"recusa_escopo:mod_nao_e_perna_de_audio:{mod} — {motivo}",
                     veredito="recusa_escopo",
                     prova_empirica=gab.get("prova_empirica"))

    latent = latent_ref or PLACEHOLDER_LATENT
    frames = frames_ref or PLACEHOLDER_FRAMES
    grafo = {
        "AV": {"class_type": "VAELoader",
               "inputs": {"vae_name": mod}},
        "AA": {"class_type": "VAEDecodeAudio",
               "inputs": {"samples": [latent, 0], "vae": ["AV", 0]}},
        "CV": {"class_type": "CreateVideo",
               "inputs": {"images": [frames, 0], "audio": ["AA", 0],
                          "fps": int(fps)}},
        "SV": {"class_type": "SaveVideo",
               "inputs": {"video": ["CV", 0],
                          "filename_prefix": "aprimoro-audio/trilha",
                          "format": "auto"}},
    }
    check = validar_grafo(grafo, permitir_placeholders=True)
    if not check["ok"]:
        return _fail("grafo_gerado_invalido", veredito="recusa_escopo",
                    erros=check["erros"])
    return {
        "ok": True,
        "skill": "aprimoro-audio",
        "veredito": "acoplado_ao_video",
        "grafo_parcial": True,
        "grafo": grafo,
        "acoplado_a": {
            "latent": [latent, 0],
            "frames": [frames, 0],
            "resolucao_dos_placeholders": (
                "substituir pelo grafo do render de vídeo pai: latent = "
                "saída 0 do SamplerCustomAdvanced (prova: "
                "minimax_h3_r2v_vega.json no 121<-125); frames = saída 0 "
                "do VAEDecode do pai (no 130 CreateVideo recebe 122)"),
        },
        "prova_empirica": gab.get("prova_empirica"),
        "meta": {
            "cenario": cenario, "mod": mod, "fps": int(fps),
            "proven": gab.get("cenarios", {}).get(cenario, {})
                         .get("proven"),
            "nao_medido": list(gab.get("cenarios", {})
                               .get(cenario, {}).get("nao_medido", [])),
            "doutrina": "nenhuma constante de qualidade: o que não foi "
                        "medido está sem número",
        },
    }


def validar_grafo(grafo, permitir_placeholders=False):
    """Nós no allow, refs resolvem (placeholders declarados), DAG."""
    if not isinstance(grafo, dict) or not grafo:
        return {"ok": False, "motivo": "grafo_vazio_ou_invalido",
                "erros": ["grafo"]}
    gab = gabarito()
    allow = set(gab.get("nos", {}).get("allow", [])) | \
        set(gab.get("nos", {}).get("allow_contexto_pai", []))
    deny = set(gab.get("nos", {}).get("deny", [])) | \
        set(gab.get("nos", {}).get("deny_sem_pesos", []))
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
                ref = str(val[0])
                if ref.startswith("<<"):
                    if not permitir_placeholders:
                        erros.append(f"{nid}.{campo} placeholder_nao_permitido")
                elif ref not in grafo:
                    erros.append(f"{nid}.{campo} -> no_inexistente {ref}")
                elif not isinstance(val[1], int):
                    erros.append(f"{nid}.{campo} slot_nao_int")
    return {"ok": not erros, "motivo": "grafo_valido" if not erros
            else "grafo_invalido", "erros": erros}


# ────────────── orçamento: o áudio mora no orçamento do PAI (R2) ─────────────

def plano_de_uso(mb_pesos, util_mb, geometria=None, cenario="trilha_de_video"):
    """Veredito R28 via comfyui-jev IMPORTADO (R2) — com geometria HERDADA.

    Áudio não tem geometria própria: os pesos de áudio só existem dentro do
    orçamento do render de vídeo pai. Fail-closed total, nunca exceção.
    """
    if not _ignicao_ok():
        return _fail("quarteto_incompleto_r85_r91 — sem ignição",
                     veredito="nao_cabe")
    gab = gabarito()
    geo = dict(gab.get("geometria_herdada", {"width": 672, "height": 384,
                                             "frames": 72}))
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
            return _fail("comfyui_jev_indisponivel", veredito="nao_cabe",
                         caminho_esperado=JEV_MECANICA_PATH)
        envelope = jev.orcamento(inventario)
        envelope["fonte_unica"] = ("comfyui-jev/mecanica.py IMPORTADO (R2), "
                                   "não reimplementado")
        envelope["geometria_herdada"] = {
            "familia": "h3 (render de vídeo pai)", **geo,
            "nota": "áudio não tem geometria própria — o veredito usa a "
                    "geometria do PAI",
        }
        return envelope
    except Exception as e:  # noqa: BLE001
        return _fail(f"erro_no_orcamento_jev:{type(e).__name__}",
                     veredito="nao_cabe", erro_bruto=str(e)[:200])


def pesos_da_trilha_mb():
    """Pesos de áudio da trilha (medidos em disco, MB decimais)."""
    pk = gabarito().get("pesos_conhecidos_mb_dec", {})
    return sum(pk[c] for c in ("minimax_h3_audio_vae_fp32.safetensors",
                               "mmh3-4b-ClipProj-v3.1.safetensors")
               if c in pk)


# ───────── isolamento: a resposta honesta do áudio é NADA isolável ──────────

def o_que_foi_isolado(cenario="trilha_de_video"):
    """NADA de áudio é isolável sem co-variar o vídeo — e é ISSO que declara.

    O áudio nasce do MESMO latent do vídeo (mesmo unet, mesmo seed, mesmo
    sampler, mesmo prompt). Não existe variável de áudio que se mexa sem
    mexer no vídeo junto. A lista é VAZIA por natureza do domínio — não por
    omissão — e a declaração obriga quem medir a confessar a co-variação.
    """
    gab = gabarito()
    prova = gab.get("prova_empirica", "")
    return {
        "isolados": [],
        "variavel_livre": None,
        "declaracao": "NADA de áudio é isolável sem co-variar o vídeo: o "
                      "áudio nasce do MESMO latent do render (mesmo unet, "
                      "seed, sampler e prompt). Os pesos ditos 'de áudio' "
                      "(audio VAE fp32, ClipProj) só existem DENTRO do "
                      "orçamento e do grafo do vídeo pai. Número sem "
                      "variável isolada declarada NÃO é atribuível.",
        "prova_empirica": prova,
    }


# ─────────────────────── envelope de decisão (fail-closed) ──────────────────

def validar_envelope(env):
    """Campo faltando/inválido => veredito envelope_incompleto, SEM exceção.
    `acoplado_ao_video` é o ÚNICO veredito positivo — qualquer porcaria na
    entrada vira negativo, nunca exceção."""
    if not isinstance(env, dict):
        return _env_negativo("envelope_nao_e_objeto")
    gab = gabarito()
    spec = gab.get("envelope", {})
    for campo in spec.get("campos_obrigatorios", []):
        if campo not in env or env[campo] is None:
            return _env_negativo(f"envelope_incompleto:{campo}")
    if env["veredito"] not in set(gab.get("veredito", [])):
        return _env_negativo("campo_invalido:veredito")
    mods = set(gab.get("mods", {}))
    if env["vae_audio"] not in mods:
        return _env_negativo("campo_invalido:vae_audio (só existe UM peso "
                             "produtor de áudio no inventário)")
    projs = set(gab.get("proj_de_texto_nao_e_audio", {})
                .get("variantes", {})) | {"nenhum"}
    if env["proj"] not in projs:
        return _env_negativo("campo_invalido:proj")
    fps = env["fps"]
    if isinstance(fps, bool) or not isinstance(fps, int) \
            or not (1 <= fps <= 120):
        return _env_negativo("campo_invalido:fps")
    iso = env["isolados"]
    if not isinstance(iso, list) or any(not isinstance(i, str) for i in iso):
        return _env_negativo("campo_invalido:isolados")
    if not isinstance(env["motivo"], str) or not env["motivo"].strip():
        return _env_negativo("campo_invalido:motivo")
    return {"valido": True, "veredito": env["veredito"],
            "motivo": "envelope_valido", "envelope": env}


def _env_negativo(motivo):
    return {"valido": False, "veredito": "envelope_incompleto",
            "motivo": motivo}


# ─────────────────────────────────── CLI ─────────────────────────────────────

def _selftest():
    ok = True

    def check(nome, cond, detalhe=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + nome, detalhe, flush=True)
        ok = ok and cond

    check("quarteto-completo-ignicao", _QUARTETO_COMPLETO and bool(gabarito()))
    r = receita("minimax_h3_audio_vae_fp32.safetensors", "trilha_de_video")
    check("trilha-fragmento-acoplado", r.get("ok") is True
          and r.get("grafo_parcial") is True
          and r["grafo"]["AA"]["inputs"]["samples"]
          == [PLACEHOLDER_LATENT, 0], "placeholder obrigatório")
    rec = receita("minimax_music3", "musica_autonoma")
    check("recusa-music3-autonoma", rec.get("ok") is False
          and rec["veredito"] == "recusa_escopo",
          rec.get("motivo", "")[:70])
    iso = o_que_foi_isolado()
    check("nada-isolavel-declarado", iso["isolados"] == []
          and "NADA" in iso["declaracao"])
    env = validar_envelope({})
    check("envelope-vazio-negativo", env["valido"] is False
          and env["veredito"] == "envelope_incompleto", env["motivo"])
    p = plano_de_uso(pesos_da_trilha_mb(), 13868)
    check("plano-trilha-no-orcamento-do-pai",
          p.get("veredito") == "cabe", f"veredito={p.get('veredito')}")
    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="aprimoro-audio: trilha acoplada a render de vídeo H3 "
                    "+ recusa de escopo autônomo")
    ap.add_argument("--receita", nargs=2, metavar=("MOD", "CENARIO"))
    ap.add_argument("--plano", nargs=2, type=float,
                    metavar=("MB_PESOS", "UTIL_MB"))
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return _selftest()
    if args.receita:
        mod, cen = args.receita
        out = receita(mod, cen)
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0 if out.get("ok") else 1
    if args.plano:
        print(json.dumps(plano_de_uso(args.plano[0], args.plano[1]),
                         ensure_ascii=False, indent=1))
        return 0
    print(json.dumps(o_que_foi_isolado(), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
