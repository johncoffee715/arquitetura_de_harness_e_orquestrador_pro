#!/usr/bin/env python3
"""
mecanica.py — aprimoro-video: receita ComfyUI por cenário com DOIS backbones
PROVADOS (H3 hybrid GGUF + Wan 2.2 TI2V) + orçamento (comfyui-jev importado,
R2) + declaração de isolamento (doutrina do crivo).

Forja 2026-09-26 (executor-f4 — task "QUARTO DE QUARTETOS — VÍDEO").

ROTAS PROVADAS nesta máquina (não re-derivadas — ver gabarito.json):
  1. Wan 2.2 TI2V 832×480×97 — O CANÔNICO DE VÍDEO (3ª prova do fp16,
     2026-09-27, boot canônico): euler/simple/20/cfg 6.0/shift 8 +
     VAEDecodeTiled 256/32/32/8 EXPLÍCITO. 38,84 s/it, 18,03 min, pico
     8,10 GB, mp4 655.410 B (comfyui_8189.log:579-590). Frames
     inspecionados: robô humanóide branco articulado em push-in, junta
     especular, fumaça no 3º frame — subject coerente.
  2. Wan 2.2 TI2V 1280×704×121 (02-wan22-ti2v-mascote-andando.json):
     fp16 + umt5 + shift 8 + uni_pc/simple/20/cfg 6.0 — PROVADO 2×
     (~20 min por 4 s de vídeo, pico 9,3 GB, boot seco). i=27280 é
     divisível por 16 — por isto fatiou bem (OOM 4 não morde).
  3. H3 hybrid (h3-hybrid-gguf-q2k.json): UnetLoaderGGUF ref2va-Q2_K +
     ClipProjLoader (encoder 4B krea2 + proj v3.1) + VAE fp16 + VAE áudio
     fp32 + suíte MiniMaxH3Easy — saída real h3-hybrid-teste_00001_.mp4.
     REVOGADO como backbone de VÍDEO (beco medido — ver recusa abaixo);
     o wiring fica documentado como estudo (livre_h3).

O que a skill RECUSA (fail-closed — inventar aqui seria alucinar capacidade):
  - H3 EM VÍDEO = recusa_escopo:h3_video_beco_medido (2026-09-27, a conta
    fechada): (a) Q2_K a 4 passos = RUÍDO; (b) Q2_K a 20 passos = CAMPO
    LISO LAVADO (laplaciano 4,0–5,4 vs 4,8–7,6, contraste 21 vs 29,
    variância 433–470 vs 845–955 — n=2, 6 frames) — mais passos NÃO
    resgatam a quantização; (c) SUPERADO pela reabertura E2 (2026-09-30):
    o Q4_K_M (10,76 GB) RENDERIZOU COM QUALIDADE no teto 608×352 — o
    antigo '11–12 GB unet + 5,21 GB VAE + 2,5 GB reserve = 18,9–19,9 GB
    > 16 GB' era co-residência mal modelada (R5: o sampling precisa de
    unet + FATIA DE ATENÇÃO, orçamento LINEAR em tokens; teto medido
    E1/E3: 672×384 = OOM 4,95 GiB na fatia, VAE fp16 e int8 idênticos); (d) LoRA sobre GGUF em runtime é inviável
    (ComfyUI-GGUF/nodes.py:44-48 patch pendurado, ops.py:186 torch.mm
    fp32 por forward por camada, nodes.py:97 force_patch_weights mata o
    LowVramPatch — medido: taomate 181,7 MB carrega em 25 s e roda 977 s
    sem fechar a 1ª iteração, GPU 0%; turbo 1,956 GB nem carrega); o merge
    offline (harness/tooling/merge-lora-gguf.py) re-quantiza para Q2_K
    também. H3 segue válido como IMAGEM/áudio acoplado (aprimoro-audio);
    a rota de vídeo REABERTA (2026-09-30, E2) é o livre_h3 com Q4_K_M +
    geometria ≤608×352-class + ref_image_size controlado — o Wan
    (canonico_wan22_ti2v) segue o backbone canônico p/ geometrias grandes.
  - OOM 4 — geometria wan com i INDIVISÍVEL (recusa de grafo): a atenção
    fatiada só fatia se i % steps == 0 (attention.py:446); a ladder
    8/16/32/64 é CEGA. MEDIDO: 960×544×97 -> i=12750 -> matriz CHEIA
    7,27 GiB -> 2 OOMs idênticos; 832×480×97 -> i=9750 %2==0 -> fatia
    2,12 GiB -> SUCCESS. Achatar i não basta: TEM que ser divisível.
    (fatia_attention_split IMPORTADO do comfyui-jev, R2.)
  - FL2VA: os pesos existem (fl2va_pruned-Q2_K e UD-Q2_K_XL, baixados hoje)
    mas o modo FL2VA NÃO existe no MiniMaxH3Easy desta instalação (modos
    verificados AO VIVO: image/reference/digital_human). Sem nó de
    condicionamento provado, ligar é inventar wiring.
  - VAE int8: rota MORTA medida ('unexpected keyword argument
    input_act_weight' no VAEDecode) — negado até no envelope.
  - Prompt H3 com linha em branco: parágrafos viram vídeos diferentes
    (aprendido — README workflows). A receita recusa antes de renderizar.
  - Backend de atenção materializante (OOM 3, MEDIDO 2× 2026-09-26): nó
    ModelAttentionBackend ou attention_override=sdpa no grafo =>
    recusa_escopo ANTES do render — a atenção dense materializa
    i²×heads×bytes (16,6323/15,3218 GiB medidos) e o override do nó vence
    o global (attention.py:217-223 antes de :233).
  - Pós-run: >=1 'lora key not loaded' no log => veredito lixo mesmo com
    status=success e mp4 válido (LoRA no-op = plano amostrado não era o
    plano; medido: 2160 chaves transformer_blocks do Qwen-Image não casam
    nos 50 blocos do H3).
  - TRÊS CLASSES DE 2026-09-27 (medidas no mesmo dia, todas PRE-render):
    (A) boot_sem_args_canonicos — o envelope EXIGE o argv do servidor
    (/system_stats, server.py:739); sem as 5 flags canônicas do
    restart-comfy.sh => recusa listando QUAIS faltam. Sem argv =>
    negativo (fail-closed, nunca assume). Medido: boot 08:23:45 sem
    flags (prev2.log:30-31), 16:56 servidor caído => URLError 111
    DEPOIS do setup.
    (B) latent_rank_incompativel — unet × class_type do nó que alimenta
    latent_image: wan 2.2 (WAN22) só aceita 5D (wan/model.py:693 —
    'expected 5, got 3' medido 2×, 113,51 s perdidos); latent de áudio é
    3D (nodes_audio.py:34), de imagem 4D (nodes.py:1273); H3 exige o
    PAR (video+audio, minimax/model.py:605-606). Nó fora do catálogo ou
    unet sem rank comprovado => NAO_VERIFICADO => recusa (Bow-tie).
    (C) lora_namespace_nao_casa — quando o envelope traz lora, lê SÓ o
    header do safetensors (8B u64 LE + JSON — merge-lora-gguf.py:123-129,
    zero tensor) e conta os módulos que casam com o inventário do unet;
    0 casadas => recusa com a contagem exata ANTES do render. Medido:
    2160 chaves transformer_blocks do Qwen-Image-2512-Lightning ×
    wan/h3 = 0 (no-op total, 4 runs de ruído); caso bom: turbo H3
    624 chaves = 208/208 no Q2_K.

Nenhuma constante de qualidade: steps 4+cfg 1.0 (H3) e 20+cfg 6.0 (Wan) são
os PLANOS PROVADOS, não promessas de qualidade. Q3_K e Q4_K_M GGUF estão SEM
medição — exatamente a pergunta que esta skill instrumentaliza.

API (fail-closed em TUDO — nenhuma função pública levanta exceção):
    receita(mod, cenario, ...)      -> grafo API-format por cenário/família
    plano_de_uso(mb_pesos, util_mb)  -> veredito R28 via comfyui-jev importado
    o_que_foi_isolado(cenario)      -> variáveis fixadas OU confissão de nada
    validar_envelope(env)           -> campo faltando => veredito negativo;
                                       + gates 2026-09-27: argv (boot),
                                       no_latent (rank), lora (namespace)
    validar_grafo(grafo)            -> nós no allow, refs resolvem, DAG,
                                       recusa_escopo p/ backend materializante
    veredito_do_run(evidencia)      -> gate pós-run: bom | lixo (LoRA no-op
                                       => lixo mesmo com success + mp4)
    checar_boot(argv)               -> recusa A: 5 flags canônicas do boot
    checar_latent_rank(unet, no)    -> recusa B: rank do latent × arch
    checar_lora_namespace(lora,unet)-> recusa C: header-only, casadas==0

CLI:
    mecanica.py --receita minimax_h3_ref2va_pruned-Q2_K.gguf h3_hybrid_i2v \
                --prompt "..." --seed 42
    mecanica.py --receita wan2.2_ti2v_5B_fp16.safetensors mascote_i2v_wan \
                --prompt "..." --seed 1 --start-image mascote-walk-16x9.png
    mecanica.py --plano 17348 13868 --cenario h3_hybrid_i2v
    mecanica.py --selftest

stdlib pura. Testes de comportamento: tests/test_aprimoro_video.py.
"""

import argparse
import importlib.util
import json
import os
import re
import struct
import sys
import tempfile

_AQUI = os.path.dirname(os.path.realpath(__file__))
_RAIZ_SKILLS = os.path.dirname(_AQUI)
GABARITO_PATH = os.path.join(_AQUI, "gabarito.json")
GBNF_PATH = os.path.join(_AQUI, "schema.gbnf")
MD_PATH = os.path.join(_AQUI, "SKILL.md")
JEV_MECANICA_PATH = os.path.join(_RAIZ_SKILLS, "comfyui-jev", "mecanica.py")
RESERVE_VRAM_MINIMO_MB = 2500  # intocável (mesmo GPU dirige o monitor KDE)

_QUARTETO_COMPLETO = all(os.path.isfile(p)
                         for p in (MD_PATH, GABARITO_PATH,
                                   os.path.realpath(__file__), GBNF_PATH))

_GAB_CACHE = None


def _fail(motivo, **extra):
    env = {"skill": "aprimoro-video", "ok": False,
           "veredito": "nao_cabe", "motivo": motivo}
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


def _familia_do_cenario(cenario):
    for fam, esp in gabarito().get("familias", {}).items():
        if cenario in esp.get("cenarios", []):
            return fam
    return None


def _oom4_wan(width, height, length):
    """OOM 4 (R2 — fatia_attention_split IMPORTADO do comfyui-jev): a
    geometria wan é renderizável só se a ladder de steps alcança um divisor
    de i = T_lat×(H//32)×(W//32) (nodes_wan.py:1435 + patchify 1,2,2).

    Devolve dict AUDÁVEL: status "passa" (com i/k/consumo) | "recusa"
    (fatia degenerada E matriz cheia > livre na atenção) | "pulada"
    (comfyui-jev sem a API do OOM 4 — análise não roda, aviso no meta,
    nunca exceção: a recusa dura exige a aritmética canônica viva).
    """
    base = {"i": None, "k": None, "consumo_mb": None,
            "matriz_cheia_mb": None, "steps_inicial": None}
    try:
        jev = _importar_jev()
    except Exception:  # noqa: BLE001 — import falho nunca quebra a receita
        jev = None
    api = ("tokens_wan22_ti2v", "fatia_attention_split",
           "WAN22_TI2V_HEADS", "WAN22_TI2V_BYTES", "VRAM_LIVRE_ATENCAO_PADRAO")
    if jev is None or not all(hasattr(jev, a) for a in api):
        return {**base, "status": "pulada",
                "aviso": "comfyui-jev sem a API do OOM 4 — análise de "
                         "divisibilidade não roda (R2: sem aritmética "
                         "canônica não há recusa dura)"}
    try:
        i = jev.tokens_wan22_ti2v(int(width), int(height), int(length))
        f = jev.fatia_attention_split(i, jev.WAN22_TI2V_HEADS,
                                      jev.WAN22_TI2V_BYTES,
                                      jev.VRAM_LIVRE_ATENCAO_PADRAO)
    except Exception:  # noqa: BLE001
        return {**base, "status": "pulada",
                "aviso": "aritmética do OOM 4 falhou — análise não roda"}
    out = {**base, "i": i, "k": f["k"], "consumo_mb": f["consumo_mb"],
           "matriz_cheia_mb": f["matriz_cheia_mb"],
           "steps_inicial": f["steps_inicial"]}
    estoura = f["degenerado"] and f["matriz_cheia_mb"] > \
        jev.VRAM_LIVRE_ATENCAO_PADRAO
    out["status"] = "recusa" if estoura else "passa"
    return out


# ───────────────────────── grafo H3 (espelha o híbrido provado) ───────────────

def _grafo_h3(mod, prompt, seed, sampler, scheduler, steps, cfg, cen,
              width=672, height=384, seconds=3.0, fps=24):
    gab = gabarito()
    return {
        "0": {"class_type": "UnetLoaderGGUF",
              "inputs": {"unet_name": mod}},
        "2": {"class_type": "ClipProjLoader",
              "inputs": {"clip_name": gab.get("encoder_h3", ""),
                          "type": gab.get("clip_proj_h3_tipo", "krea2"),
                          "projection": gab.get("clip_proj_h3", ""),
                          "device": "cuda:0", "mode": "resident"}},
        "3": {"class_type": "VAELoader",
              "inputs": {"vae_name": gab.get("vae_video_h3", "")}},
        "4": {"class_type": "VAELoader",
              "inputs": {"vae_name": gab.get("vae_audio_h3", "")}},
        "5": {"class_type": "MiniMaxH3EasyModelAdapter",
              "inputs": {"ref2va_model": ["0", 0],
                          "text_encoder": ["2", 0],
                          "video_vae": ["3", 0],
                          "audio_vae": ["4", 0]}},
        "6": {"class_type": "MiniMaxH3Easy",
              "inputs": {"h3_bundle": ["5", 0], "mode": "image",
                          "media": None, "prompt": prompt,
                          "negative_prompt": "text, watermark, deformed, "
                                             "extra limbs, blurry, low quality",
                          "resolution": "360P", "aspect_ratio": "16:9",
                          "width": int(width), "height": int(height),
                          "seconds": float(seconds), "fps": int(fps),
                          "advanced": False, "keyframe_role": "first",
                          "ref_image_size": "match",
                          "reference_mention_mode": "index",
                          "prompt_optimizer_settings": "off",
                          "prompt_optimizer_scene_guide": "none",
                          "seed": int(seed)}},
        "7": {"class_type": "MiniMaxH3EasyOutput",
              "inputs": {"h3_context": ["6", 1]}},
        "8": {"class_type": "RandomNoise",
              "inputs": {"noise_seed": int(seed)}},
        "9": {"class_type": "CFGGuider",
              "inputs": {"model": ["6", 0], "positive": ["7", 0],
                          "negative": ["7", 0], "cfg": float(cfg)}},
        "10": {"class_type": "KSamplerSelect",
               "inputs": {"sampler_name": sampler}},
        "11": {"class_type": "BasicScheduler",
               "inputs": {"model": ["6", 0], "scheduler": scheduler,
                           "steps": int(steps), "denoise": 1.0}},
        "12": {"class_type": "SamplerCustomAdvanced",
               "inputs": {"noise": ["8", 0], "guider": ["9", 0],
                           "sampler": ["10", 0], "sigmas": ["11", 0],
                           "latent_image": ["7", 1]}},
        "13": {"class_type": "VAEDecode",
               "inputs": {"samples": ["12", 0], "vae": ["7", 2]}},
        "14": {"class_type": "CreateVideo",
               "inputs": {"images": ["13", 0], "fps": ["7", 4]}},
        "15": {"class_type": "SaveVideo",
               "inputs": {"video": ["14", 0],
                           "filename_prefix": f"aprimoro-video/{cen}",
                           "format": "auto"}},
    }


# ───────────────────────── grafo Wan (espelha o 02 provado) ──────────────────

def _grafo_wan(mod, prompt, seed, sampler, scheduler, steps, cfg, cen,
               start_image, width=1280, height=704, length=121, fps=24,
               shift=8, vae_tiled=None, negativo=None):
    gab = gabarito()
    loader = gab.get("mods", {}).get(mod, {}).get("loader", "UNETLoader")
    inputs_unet = {"unet_name": mod}
    if loader == "UNETLoader":
        inputs_unet["weight_dtype"] = "default"
    if vae_tiled:
        # VAEDecodeTiled EXPLÍCITO com os 4 campos (o fallback automático
        # travou 40 min no Q4_K_M — gabarito.correcoes.vae_decode_tiled)
        decode = {"class_type": vae_tiled.get("node", "VAEDecodeTiled"),
                  "inputs": {"samples": ["3", 0], "vae": ["39", 0],
                             "tile_size": int(vae_tiled.get("tile_size", 256)),
                             "overlap": int(vae_tiled.get("overlap", 32)),
                             "temporal_size": int(vae_tiled.get("temporal_size", 32)),
                             "temporal_overlap": int(vae_tiled.get("temporal_overlap", 8))}}
    else:
        decode = {"class_type": "VAEDecode",
                  "inputs": {"samples": ["3", 0], "vae": ["39", 0]}}
    return {
        "37": {"class_type": loader, "inputs": inputs_unet},
        "38": {"class_type": "CLIPLoader",
               "inputs": {"clip_name": gab.get("encoder_wan", ""),
                           "type": "wan", "device": "default"}},
        "6": {"class_type": "CLIPTextEncode",
              "inputs": {"clip": ["38", 0], "text": prompt}},
        "7": {"class_type": "CLIPTextEncode",
              "inputs": {"clip": ["38", 0],
                          "text": negativo if negativo is not None
                          else gab.get("negativo_wan", "")}},
        "39": {"class_type": "VAELoader",
               "inputs": {"vae_name": gab.get("vae_wan", "")}},
        "56": {"class_type": "LoadImage",
               "inputs": {"image": start_image, "upload": "image"}},
        "55": {"class_type": "Wan22ImageToVideoLatent",
               "inputs": {"vae": ["39", 0], "width": int(width),
                           "height": int(height), "length": int(length),
                           "batch_size": 1, "start_image": ["56", 0]}},
        "48": {"class_type": "ModelSamplingSD3",
               "inputs": {"model": ["37", 0], "shift": float(shift)}},
        "3": {"class_type": "KSampler",
              "inputs": {"model": ["48", 0], "seed": int(seed),
                          "control_after_generate": "fixed",
                          "steps": int(steps), "cfg": float(cfg),
                          "sampler_name": sampler, "scheduler": scheduler,
                          "positive": ["6", 0], "negative": ["7", 0],
                          "latent_image": ["55", 0], "denoise": 1.0}},
        "16": decode,
        "57": {"class_type": "CreateVideo",
               "inputs": {"images": ["16", 0], "fps": int(fps)}},
        "58": {"class_type": "SaveVideo",
               "inputs": {"video": ["57", 0],
                           "filename_prefix": f"aprimoro-video/{cen}",
                           "format": "auto"}},
    }


def validar_grafo(grafo):
    """Nós no allow, refs resolvem, DAG — determinístico, fail-closed.

    OOM 3 (fail-closed, MEDIDO 2× em 2026-09-26): nó ModelAttentionBackend
    ou input attention_override=sdpa => recusa_escopo ANTES do render — a
    atenção dense materializa i²×heads×bytes (16,6323/15,3218 GiB medidos)
    e o override do nó vence o global (attention.py:217-223 antes de :233).
    """
    if not isinstance(grafo, dict) or not grafo:
        return {"ok": False, "motivo": "grafo_vazio_ou_invalido",
                "erros": ["grafo"]}
    gab = gabarito()
    regra_attn = gab.get("attn_backend_materializante", {})
    for nid, no in grafo.items():
        ct = no.get("class_type") if isinstance(no, dict) else None
        inputs = (no.get("inputs") or {}) if isinstance(no, dict) else {}
        override = inputs.get("attention_override")
        if ct == regra_attn.get("detecta", {}).get("class_type",
                                                   "ModelAttentionBackend") \
                or (isinstance(override, str)
                    and override.lower() == str(regra_attn.get("detecta", {})
                                                .get("input_attention_override",
                                                     "sdpa")).lower()):
            return {"ok": False,
                    "veredito": regra_attn.get("veredito", "nao_cabe"),
                    "motivo": regra_attn.get("recusa",
                                             "recusa_escopo:attn_backend_materializante"),
                    "motivo_recusa": regra_attn.get(
                        "motivo", "OOM 3: atencao dense do unet materializa "
                        "i²xheadsxbytes — 2 OOMs medidos (16,6323 e 15,3218 "
                        "GiB); remova o no ModelAttentionBackend"),
                    "erros": [f"{nid}:{ct or 'attention_override=' + str(override)}"]}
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
                if str(val[0]) not in grafo:
                    erros.append(f"{nid}.{campo} -> no_inexistente {val[0]}")
                elif not isinstance(val[1], int):
                    erros.append(f"{nid}.{campo} slot_nao_int")
    if not erros:
        graus = {nid: 0 for nid in grafo}
        for nid, no in grafo.items():
            for val in (no.get("inputs") or {}).values():
                if isinstance(val, list) and len(val) == 2 \
                        and str(val[0]) in grafo:
                    graus[nid] += 1
        fila = [nid for nid, g in graus.items() if g == 0]
        vistos = 0
        while fila:
            atual = fila.pop()
            vistos += 1
            for nid, no in grafo.items():
                for val in (no.get("inputs") or {}).values():
                    if isinstance(val, list) and len(val) == 2 \
                            and str(val[0]) == atual:
                        graus[nid] -= 1
                        if graus[nid] == 0:
                            fila.append(nid)
        if vistos != len(grafo):
            erros.append("ciclo_no_grafo")
    return {"ok": not erros, "motivo": "grafo_valido" if not erros
            else "grafo_invalido", "erros": erros}


# ─────────────────────────────── receita (R61) ───────────────────────────────

def receita(mod, cenario="h3_hybrid_i2v", prompt=None, seed=None,
            sampler=None, scheduler=None, steps=None, cfg=None,
            start_image=None, seconds=3.0, fps=24, width=None, height=None,
            length=None):
    """Grafo por cenário, com sampling escolhido pelo papel (R61).

    Fail-closed: FL2VA recusado (modo ausente), VAE int8 nunca ligado,
    prompt H3 com linha vazia recusado, mod/cenário de famílias diferentes
    recusado — tudo {"ok": False, ...} SEM exceção.
    """
    if not _ignicao_ok():
        return _fail("quarteto_incompleto_r85_r91 — sem ignição")
    gab = gabarito()
    mods = gab.get("mods", {})
    cenarios = gab.get("cenarios", {})
    recusados = gab.get("mods_recusados", {})
    if mod in recusados:
        return _fail(f"mod_recusado:{mod}", motivo_recusa=recusados[mod])
    if mod not in mods:
        return _fail(f"mod_nao_permitido:{mod}", permitidos=sorted(mods))
    if cenario not in cenarios:
        return _fail(f"cenario_nao_permitido:{cenario}",
                     permitidos=sorted(cenarios))

    fam_cen = _familia_do_cenario(cenario)
    fam_mod = mods[mod].get("familia")
    if fam_cen != fam_mod:
        return _fail(f"mod_e_cenario_de_familias_diferentes "
                     f"(cenario={fam_cen}, mod={fam_mod})")

    esp = cenarios[cenario]
    exige = set(esp.get("exige", []))
    if "prompt" in exige and not prompt:
        return _fail("prompt_obrigatorio_neste_cenario", cenario=cenario)
    if "seed" in exige and seed is None:
        return _fail("seed_obrigatoria_neste_cenario", cenario=cenario)
    if "start_image" in exige and not start_image:
        return _fail("start_image_obrigatoria_neste_cenario (16:9 nativo — "
                     "Wan recorta o eixo curto)", cenario=cenario)
    if fam_cen == "h3" and prompt and "\n\n" in prompt.strip("\n"):
        return _fail("prompt_h3_exige_bloco_continuo (parágrafos com linha "
                     "vazia viram vídeos diferentes — aprendido, ver "
                     "gabarito.regra_prompt_h3)")

    if cenario.startswith("livre"):
        faltando = [c for c in ("sampler", "scheduler", "steps", "cfg")
                    if locals().get(c) is None]
        if faltando:
            return _fail("cenario_livre_exige_plano_explicito",
                         faltando=faltando)

    # H3 em vídeo = REABERTO COM CONDIÇÕES (2026-09-30, pipeline
    # microsolder-producao, E1-E5): este CENÁRIO segue recusado ANTES de
    # qualquer montagem — é o plano Q2_K (MORTO n=3) na geometria 672×384
    # (OOM medido com Q4_K_M, E1/E3). A rota reaberta é o livre_h3 com
    # Q4_K_M + geometria ≤608×352-class + ref_image_size controlado
    # (E2: render success 585 s, JUZ 3/3 frames coerentes).
    rec_h3 = gab.get("recusas_escopo", {}).get("h3_video_beco_medido", {})
    if fam_cen == "h3" and cenario in rec_h3.get("detecta", {}).get(
            "cenarios", ["h3_hybrid_i2v"]):
        return _fail(rec_h3.get("recusa", "recusa_escopo:h3_video_beco_medido"),
                     motivo_recusa=rec_h3.get(
                         "motivo", "H3 é beco sem saída para vídeo nesta "
                         "máquina — a conta está fechada (ver gabarito)"),
                     alternativas=["canonico_wan22_ti2v (o canônico de VÍDEO "
                                   "desta máquina)",
                                   "livre_h3 (estudo — exige plano "
                                   "explícito, sem promessa de qualidade)",
                                   "aprimoro-audio (áudio acoplado ao H3)"])

    sampler_e = esp.get("sampler", sampler)
    scheduler_e = esp.get("scheduler", scheduler)
    steps_e = esp.get("steps", steps)
    cfg_e = esp.get("cfg", cfg)
    if sampler_e not in gab.get("samplers", {}).get("allow", []):
        return _fail(f"sampler_fora_do_allow:{sampler_e}")
    if scheduler_e not in gab.get("schedulers", {}).get("allow", []):
        return _fail(f"scheduler_fora_do_allow:{scheduler_e}")

    if fam_cen == "h3":
        w = width if width else esp.get("width", 672)
        h = height if height else esp.get("height", 384)
        grafo = _grafo_h3(mod, prompt, int(seed if seed is not None else 0),
                          sampler_e, scheduler_e, steps_e, cfg_e, cenario,
                          width=w, height=h, seconds=seconds, fps=fps)
        oom4 = None
    else:
        w = width or esp.get("width", 1280)
        h = height or esp.get("height", 704)
        ln = length or esp.get("length", 121)
        # OOM 4 — recusa de GRAFO: a geometria wan precisa de i divisível
        # por uma potência de 2 alcançável pela ladder do attention_split
        # (attention.py:446; MEDIDO: 960×544×97 => 2 OOMs de 7,27 GiB).
        oom4 = _oom4_wan(w, h, ln)
        if oom4.get("status") == "recusa":
            rec4 = gab.get("recusas_escopo", {}).get("attn_split_oom4", {})
            return _fail(rec4.get("recusa", "recusa_escopo:attn_split_oom4"),
                         motivo_recusa=(rec4.get("motivo", "OOM 4") +
                                        f" [deste grafo: i={oom4['i']:g}, "
                                        f"matriz cheia "
                                        f"{oom4['matriz_cheia_mb']:.0f} MB > "
                                        "livre na atenção; sem divisor na "
                                        "ladder]"),
                         geometria={"width": w, "height": h, "length": ln,
                                    "i": oom4["i"],
                                    "matriz_cheia_mb": oom4["matriz_cheia_mb"]})
        grafo = _grafo_wan(mod, prompt, int(seed if seed is not None else 0),
                           sampler_e, scheduler_e, steps_e, cfg_e, cenario,
                           start_image,
                           width=w, height=h, length=ln, fps=fps,
                           shift=esp.get("shift", 8),
                           vae_tiled=esp.get("vae_decode"),
                           negativo=(gab.get(esp["negativo"])
                                     if esp.get("negativo") else None))
    check = validar_grafo(grafo)
    if not check["ok"]:
        return _fail("grafo_gerado_invalido", erros=check["erros"])

    avisos_meta = []
    if oom4 is not None and oom4.get("status") == "pulada":
        avisos_meta.append(oom4.get("aviso", "análise OOM 4 pulada"))

    return {
        "ok": True,
        "skill": "aprimoro-video",
        "grafo": grafo,
        "meta": {
            "cenario": cenario, "familia": fam_cen, "mod": mod,
            "status_mod": mods[mod].get("status"),
            "sampler": sampler_e, "scheduler": scheduler_e,
            "steps": steps_e, "cfg": float(cfg_e), "seed": int(seed),
            "prompt": prompt,
            "frames": esp.get("frames") or esp.get("length"),
            "fps": fps,
            "proven": esp.get("proven"),
            "nao_medido": list(esp.get("nao_medido", [])),
            "variavel_livre": esp.get("variavel_livre"),
            "attn_oom4": oom4,
            "avisos": avisos_meta,
            "aviso_wan_16x9": (gab.get("regra_frames_wan_16x9")
                                if fam_cen == "wan" else None),
            "doutrina": "nenhuma constante de qualidade: o que não foi "
                        "medido está sem número",
        },
    }


# ──────────────────────────── orçamento (comfyui-jev) ────────────────────────

def plano_de_uso(mb_pesos, util_mb, geometria=None, cenario=None):
    """Veredito R28 importado do comfyui-jev (R2). Geometria por família do
    cenário (h3: 672×384×72; wan: 1280×704×121). Fail-closed total."""
    if not _ignicao_ok():
        return _fail("quarteto_incompleto_r85_r91 — sem ignição")
    gab = gabarito()
    fam = _familia_do_cenario(cenario) if cenario else "h3"
    geo = dict(gab.get("geometrias", {}).get(fam,
                                             {"width": 672, "height": 384,
                                              "frames": 72}))
    # geometria do CENÁRIO vence a da família quando existe (o canônico
    # wan é 832×480×97, não o 1280×704×121 da família)
    esp = gab.get("cenarios", {}).get(cenario or "", {})
    if esp.get("width"):
        geo["width"] = esp["width"]
    if esp.get("height"):
        geo["height"] = esp["height"]
    if esp.get("length"):
        geo["frames"] = esp["length"]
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
        envelope["fonte_unica"] = ("comfyui-jev/mecanica.py IMPORTADO (R2), "
                                   "não reimplementado")
        envelope["geometria_da_familia"] = {"familia": fam, **geo}
        return envelope
    except Exception as e:  # noqa: BLE001
        return _fail(f"erro_no_orcamento_jev:{type(e).__name__}",
                     erro_bruto=str(e)[:200])


def pesos_h3_hybrid_mb():
    """Pesos do backbone H3 provado (medidos em disco, MB decimais)."""
    pk = gabarito().get("pesos_conhecidos_mb_dec", {})
    chaves = ("minimax_h3_ref2va_pruned-Q2_K.gguf",
              "qwen3-vl-4b-heretic_fp8_e4m3fn.safetensors",
              "mmh3-4b-ClipProj-v3.1.safetensors",
              "minimax_h3_video_vae_fp16.safetensors",
              "minimax_h3_audio_vae_fp32.safetensors")
    return sum(pk[c] for c in chaves if c in pk)


def pesos_wan_fp16_mb():
    pk = gabarito().get("pesos_conhecidos_mb_dec", {})
    chaves = ("wan2.2_ti2v_5B_fp16.safetensors",
              "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
              "wan2.2_vae.safetensors")
    return sum(pk[c] for c in chaves if c in pk)


# ──────────────────── doutrina do crivo: isolamento ─────────────────────────

def o_que_foi_isolado(cenario="h3_hybrid_i2v"):
    """Variáveis fixadas por família — ou confissão de NADA isolado.

    h3_hybrid_i2v / mascote_i2v_wan: o plano fixado do backbone provado
    (variável livre: mod). Qualquer OUTRO cenário (livre_*, família
    cruzada, desconhecido): lista VAZIA + confissão — comparar H3 com Wan
    ou mexer em N parâmetros não é medição isolada.
    """
    if not _ignicao_ok():
        return {"isolados": [], "variavel_livre": None,
                "declaracao": "quarteto_incompleto_r85_r91 — sem ignição, "
                              "nada declarado"}
    gab = gabarito()
    if cenario == "h3_hybrid_i2v":
        return {
            "status": "REVOGADO como backbone de VÍDEO (o plano Q2_K é o "
                      "beco MORTO n=3 — recusa_escopo:h3_video_beco_medido; "
                      "o plano abaixo é o HISTÓRICO; a rota reaberta "
                      "pós-2026-09-30 é o livre_h3 com Q4_K_M no teto "
                      "608×352-class)",
            "isolados": [
                {"variavel": "prompt", "valor": "fixado pelo chamador"},
                {"variavel": "seed", "valor": "fixada pelo chamador"},
                {"variavel": "sampler", "valor": "res_multistep"},
                {"variavel": "scheduler", "valor": "simple"},
                {"variavel": "steps", "valor": 4},
                {"variavel": "cfg", "valor": 1.0},
                {"variavel": "resolucao", "valor": "360P 16:9 (672×384)"},
                {"variavel": "duracao", "valor": "3,0 s @ 24 fps (72 frames)"},
                {"variavel": "denoise", "valor": 1.0},
                {"variavel": "text_encoder", "valor":
                 f"{gab.get('encoder_h3')} + {gab.get('clip_proj_h3')} "
                 f"(type={gab.get('clip_proj_h3_tipo')})"},
                {"variavel": "vae_video", "valor": gab.get("vae_video_h3")},
                {"variavel": "vae_audio", "valor": gab.get("vae_audio_h3")},
            ],
            "variavel_livre": "mod (unet) — a única variável para re-midir "
                              "quantização de vídeo SOB este backbone",
            "declaracao": "veredito entre unets H3 só vale SOB este backbone "
                          "fixo; comparar H3 com Wan NÃO é medição isolada. "
                          "REVOGADO neste cenário: Q2_K é lixo de "
                          "quantização (4 E 20 passos medidos, n=3) e o "
                          "Q4_K_M, embora VIÁVEL com condições (E2: "
                          "geometria ≤608×352-class + ref_image_size "
                          "controlado), não serve AQUI — a geometria 672×384 "
                          "deste cenário é OOM medido (E1/E3) — ver "
                          "gabarito.h3_video_beco_medido e recibo_2026_09_30",
        }
    if cenario == "canonico_wan22_ti2v":
        return {
            "status": "O CANÔNICO DE VÍDEO DESTA MÁQUINA (3ª prova do fp16, "
                      "boot canônico, 2026-09-27)",
            "isolados": [
                {"variavel": "prompt", "valor": "fixado pelo chamador"},
                {"variavel": "seed", "valor": "fixada pelo chamador"},
                {"variavel": "sampler", "valor": "euler"},
                {"variavel": "scheduler", "valor": "simple"},
                {"variavel": "steps", "valor": 20},
                {"variavel": "cfg", "valor": 6.0},
                {"variavel": "shift", "valor": 8.0},
                {"variavel": "geometria", "valor": "832×480×97 @ 24 fps "
                              "(i=9750, divisível — o OOM 4 não morde)"},
                {"variavel": "vae_decode", "valor": "VAEDecodeTiled "
                              "256/32/32/8 EXPLÍCITO"},
                {"variavel": "boot", "valor": "canônico (--lowvram "
                              "--use-split-cross-attention --reserve-vram 2.5 "
                              "--disable-pinned-memory "
                              "--disable-async-offload)"},
                {"variavel": "text_encoder", "valor": gab.get("encoder_wan")},
                {"variavel": "vae", "valor": gab.get("vae_wan")},
                {"variavel": "negative_prompt", "valor":
                 "string negativa do run medido (negativo_wan_canonico)"},
                {"variavel": "start_image", "valor":
                 "16:9 nativo (Wan recorta o eixo curto — MEDIDO)"},
            ],
            "variavel_livre": "geometria divisível (width/height/length) — "
                              "a única variável que o OOM 4 deixa mover com "
                              "segurança; cada mudança exige re-checar a "
                              "divisibilidade",
            "declaracao": "veredito de qualidade sob ESTE plano (38,84 s/it, "
                          "18,03 min, pico 8,10 GB medidos no boot canônico); "
                          "mudar qualquer fixo quebra a atribuição — e mudar "
                          "geometria sem re-checar a divisibilidade é o "
                          "OOM 4 esperando (960×544×97 = 2 OOMs medidos)",
        }
    if cenario == "mascote_i2v_wan":
        return {
            "isolados": [
                {"variavel": "prompt", "valor": "fixado pelo chamador"},
                {"variavel": "seed", "valor": "fixada pelo chamador"},
                {"variavel": "sampler", "valor": "uni_pc"},
                {"variavel": "scheduler", "valor": "simple"},
                {"variavel": "steps", "valor": 20},
                {"variavel": "cfg", "valor": 6.0},
                {"variavel": "shift", "valor": 8.0},
                {"variavel": "geometria", "valor": "1280×704×121 @ 24 fps"},
                {"variavel": "start_image", "valor":
                 "16:9 nativo (Wan recorta o eixo curto — MEDIDO)"},
                {"variavel": "text_encoder", "valor": gab.get("encoder_wan")},
                {"variavel": "vae", "valor": gab.get("vae_wan")},
                {"variavel": "negative_prompt", "valor":
                 "string negativa provada do workflow 02"},
            ],
            "variavel_livre": "mod (unet) — fp16 provado vs Q4_K_M baixado "
                              "hoje, SOB este backbone",
            "declaracao": "comparar wan fp16 com wan Q4_K_M sob ESTE plano é "
                          "medição isolada de quantização; trocar qualquer "
                          "outra coisa quebra a atribuição",
        }
    return {
        "isolados": [],
        "variavel_livre": None,
        "declaracao": "NADA foi isolado neste cenário: plano livre varia "
                      "sampling de uma vez, e comparar ENTRE famílias (H3 "
                      "vs Wan) muda unet+encoder+VAE+shift+tudo. Número sem "
                      "variável isolada declarada NÃO é atribuível.",
    }


# ──────────── recusas 2026-09-27: boot argv (A) / latent rank (B) / lora (C) ─

def _normalizar_argv(argv):
    """argv do /system_stats é uma LISTA (server.py:739); o report chega às
    vezes como STRING crua ('Arguments: main.py --listen …'). Qualquer outra
    coisa => None — fail-closed: SEM argv não se assume NADA do boot."""
    if isinstance(argv, str):
        toks = argv.split()
        return toks if toks else None
    if isinstance(argv, (list, tuple)) and len(argv) > 0 \
            and all(isinstance(a, str) for a in argv):
        return list(argv)
    return None


def _valor_flag(tokens, flag):
    """Valor de `flag` no argv (token seguinte ou =X); None se ausente."""
    for i, t in enumerate(tokens):
        if t == flag and i + 1 < len(tokens):
            return tokens[i + 1]
        if t.startswith(flag + "="):
            return t[len(flag) + 1:]
    return None


def checar_boot(argv):
    """Recusa A — `recusa_escopo:boot_sem_args_canonicos` (2026-09-27).

    O boot desta máquina tem 5 flags canônicas, cada uma um fix MEDIDO
    (restart-comfy.sh:5-43): --disable-async-offload (deadlock 17 min,
    model_prefetch.py:174), --disable-pinned-memory (trava ROCm 5.7 gfx906),
    --reserve-vram 2.5 (o mesmo GPU dirige o KDE), --use-split-cross-attention
    (OOM 2 do text encoder, attention.py:268), --lowvram (full-load morre).
    Medido: o boot de 2026-09-27 08:23:45 veio SEM elas (prev2.log:30-31
    'async weight offloading' + 'Enabled pinned memory'); às 16:56 o
    servidor estava caído e o render morreu de URLError 111 DEPOIS do setup.

    Fail-closed total: argv ausente/lixo => TODAS as 5 faltando (nunca
    assumir); reserve-vram < 2,5 GB => recusa (mesa congelada).
    """
    gab = gabarito().get("boot_canonico", {})
    flags = list(gab.get("flags", []))
    restart = gab.get("restart_script", "")
    base = {"skill": "aprimoro-video", "restart": restart}
    motivo_rec = gab.get("evidencia", "as 5 flags canônicas do boot — "
                                    "ver restart-comfy.sh")
    toks = _normalizar_argv(argv)
    if toks is None:
        return {**base, "ok": False, "veredito": "nao_cabe",
                "motivo": "recusa_escopo:boot_sem_args_canonicos",
                "motivo_recusa": "sem argv não há prova do boot — "
                                 "fail-closed, NÃO se assume (" + motivo_rec + ")",
                "faltando": flags, "argv": None}
    faltando = [f for f in flags
                if f not in toks and not any(t.startswith(f + "=") for t in toks)]
    det = ""
    if "--reserve-vram" in flags and "--reserve-vram" not in faltando:
        minimo = float(gab.get("reserve_vram_minimo_gb", 2.5))
        val = _valor_flag(toks, "--reserve-vram")
        try:
            gb = float(val)
        except (TypeError, ValueError):
            gb = None
        if gb is None or gb < minimo:
            det = (f" — reserve-vram {val} < {minimo:g} GB: o mesmo GPU "
                   "dirige o monitor do KDE (abaixo disso é mesa congelada, "
                   "restart-comfy.sh:24-27)")
            faltando.append("--reserve-vram>=" + str(minimo))
    if faltando:
        return {**base, "ok": False, "veredito": "nao_cabe",
                "motivo": "recusa_escopo:boot_sem_args_canonicos",
                "motivo_recusa": "boot sem as flags canônicas — cada uma é um "
                                 "fix MEDIDO (" + motivo_rec + ")" + det,
                "faltando": faltando, "argv": toks}
    return {**base, "ok": True, "veredito": "cabe",
            "motivo": "boot canônico: as 5 flags presentes no argv",
            "flags": flags}


def checar_latent_rank(unet, no_latent):
    """Recusa B — `recusa_escopo:latent_rank_incompativel` (2026-09-27).

    Rank de latent é FORMATO de tensor, não orçamento: 'ValueError: not
    enough values to unpack (expected 5, got 3)' em wan/model.py:693
    MEDIDO 2× (08:35:49.329, prev2.log:2306, 113,51 s perdidos; 08:47:24).
    Wan 2.2 (WAN22) só aceita 5D; H3 exige o par (video 5D + audio 3D).
    Bow-tie fail-closed: nó fora do catálogo ou unet sem rank comprovado
    => NAO_VERIFICADO => recusa — nunca passa por falta de prova.
    """
    base = {"skill": "aprimoro-video", "unet": unet, "no_latent": no_latent}
    ranks = gabarito().get("ranks_latent_por_mod", {})
    esp = ranks.get(unet) if isinstance(unet, str) else None
    if not isinstance(esp, dict):
        return {**base, "ok": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:unet (sem rank mapeado no gabarito)"}
    rank_esp = esp.get("rank")
    if rank_esp in (None, "", "NAO_VERIFICADO"):
        return {**base, "ok": False, "veredito": "nao_cabe",
                "motivo": "latent_rank_nao_verificado:unet — o rank de "
                          f"{unet} não está comprovado; NAO_VERIFICADO é "
                          "recusa (Bow-tie fail-closed)",
                "rank_esperado": "NAO_VERIFICADO",
                "evidencia": esp.get("evidencia", "")}
    catalogo = gabarito().get("nos_latent_por_rank", {})
    rank_no = None
    evid_no = ""
    for r, spec in catalogo.items():
        if no_latent in spec.get("nos", []):
            rank_no = r
            evid_no = spec.get("evidencia", "")
            break
    if rank_no is None:
        return {**base, "ok": False, "veredito": "nao_cabe",
                "motivo": f"latent_rank_nao_verificado:no_latent — "
                          f"{no_latent!r} está fora do catálogo de nós "
                          "(nos_latent_por_rank); NAO_VERIFICADO é recusa "
                          "(Bow-tie fail-closed)",
                "rank_esperado": rank_esp, "rank_do_no": "NAO_VERIFICADO",
                "evidencia": esp.get("evidencia", "")}
    if rank_no != rank_esp:
        return {**base, "ok": False, "veredito": "nao_cabe",
                "motivo": "recusa_escopo:latent_rank_incompativel",
                "motivo_recusa": esp.get("motivo", "rank de latent "
                                "incompatível com a arch do unet"),
                "rank_esperado": rank_esp, "rank_do_no": rank_no,
                "evidencia": esp.get("evidencia", ""),
                "evidencia_no": evid_no}
    return {**base, "ok": True, "veredito": "cabe",
            "motivo": f"rank fecha: {no_latent} produz {rank_no}, "
                      f"{unet} espera {rank_esp}",
            "rank_esperado": rank_esp, "rank_do_no": rank_no,
            "evidencia": esp.get("evidencia", "")}


_LORA_DOWN_SUFIXOS = (".lora_down.weight", ".lora_A.weight")


def _header_safetensors(caminho):
    """SÓ o header do safetensors: 8 bytes u64 little-endian + JSON — a
    técnica provada do harness/tooling/merge-lora-gguf.py:123-129
    (SafeTensorsFile). ZERO tensor carregado: milissegundos, CPU only."""
    try:
        with open(caminho, "rb") as f:
            (n,) = struct.unpack("<Q", f.read(8))
            return json.loads(f.read(n))
    except Exception:  # noqa: BLE001 — header ruim = fail-closed
        return None


def _modulos_do_header_lora(header):
    """(módulos com par down/up, nº de chaves) — módulo = chave sem o
    sufixo .lora_down.weight/.lora_A.weight (a mesma extração do
    merge-lora-gguf.py:417-430 build_matches)."""
    ks = [k for k in header if k != "__metadata__"]
    mods = set()
    for k in ks:
        for suf in _LORA_DOWN_SUFIXOS:
            if k.endswith(suf):
                mods.add(k[: -len(suf)])
    return sorted(mods), len(ks)


def _casa_modulo_lora(modulo, inventario):
    """A regra do runtime (comfy/lora.py:188-198): o módulo LoRA precisa do
    prefixo 'diffusion_model.' + bloco no range + sufixo alvo do unet."""
    pref = inventario.get("prefixo_runtime", "diffusion_model.")
    if not modulo.startswith(pref):
        return False
    resto = modulo[len(pref):]
    sufixos = set(inventario.get("sufixos", []))
    for pref_bloco, extremos in inventario.get("blocos", {}).items():
        lo, hi = int(extremos[0]), int(extremos[1])
        mm = re.match("^" + re.escape(pref_bloco) + r"(\d+)\.(.+)$", resto)
        if mm and lo <= int(mm.group(1)) <= hi and mm.group(2) in sufixos:
            return True
    return False


def checar_lora_namespace(lora, unet):
    """Recusa C — `recusa_escopo:lora_namespace_nao_casa` (2026-09-27).

    O LoRA de namespace errado é no-op TOTAL descoberto tarde: 2160 chaves
    'transformer_blocks.*' do Qwen-Image-2512-Lightning não casam NENHUMA
    no wan (blocks.0..29 cross_attn/self_attn/ffn) nem no H3 (blocks.0..49
    attn.qkv_proj/out_proj/mlp.fc1/fc2) — 4 runs de ruído com
    status=success. Header-only: a contagem exata sai ANTES do render.
    Caso bom: turbo H3 (624 chaves/208 módulos) = 208/208 no Q2_K.
    """
    base = {"skill": "aprimoro-video", "unet": unet, "lora": lora}
    gate = gabarito().get("lora_namespace_gate", {})
    inv = gate.get("unets", {}).get(unet) if isinstance(unet, str) else None
    if not isinstance(inv, dict) or inv.get("status") != "COMPROVADO":
        return {**base, "ok": False, "veredito": "nao_cabe",
                "motivo": f"lora_namespace_nao_verificado:unet — {unet} não "
                          "tem inventário COMPROVADO; com lora no envelope, "
                          "NAO_VERIFICADO é recusa (fail-closed)",
                "casadas": 0}
    caminho = None
    if isinstance(lora, str) and os.path.isfile(lora):
        caminho = lora
    elif isinstance(lora, str):
        for d in gate.get("diretorios_lora", []):
            cand = os.path.join(d, lora)
            if os.path.isfile(cand):
                caminho = cand
                break
    if caminho is None:
        return {**base, "ok": False, "veredito": "nao_cabe",
                "motivo": "lora_indisponivel — não achou o arquivo do LoRA "
                          "(nem path direto nem em lora_namespace_gate."
                          "diretorios_lora); fail-closed, não assume",
                "casadas": 0}
    header = _header_safetensors(caminho)
    if not isinstance(header, dict) or not header:
        return {**base, "ok": False, "veredito": "nao_cabe",
                "motivo": "lora_ilegivel — header do safetensors não abriu "
                          "(8B u64 LE + JSON); fail-closed",
                "casadas": 0}
    mods, n_chaves = _modulos_do_header_lora(header)
    casadas = [x for x in mods if _casa_modulo_lora(x, inv)]
    out = {**base, "lora_arquivo": os.path.basename(caminho),
           "chaves_lora": n_chaves, "modulos_lora": len(mods),
           "casadas": len(casadas), "nao_casadas": len(mods) - len(casadas),
           "prefixo_esperado": inv.get("prefixo_runtime", "diffusion_model.")}
    if not casadas:
        return {**out, "ok": False, "veredito": "nao_cabe",
                "motivo": "recusa_escopo:lora_namespace_nao_casa",
                "motivo_recusa": f"0/{len(mods)} módulos casam com {unet} — "
                                 "namespace errado é no-op TOTAL: o render "
                                 "saíria com sucesso e conteúdo sem LoRA "
                                 "(medido 4× em 2026-09-27: 2160 chaves "
                                 "'lora key not loaded' por run)",
                "casadas": 0}
    return {**out, "ok": True, "veredito": "cabe",
            "motivo": f"{len(casadas)}/{len(mods)} módulos casam com {unet} "
                      "(header-only, zero tensor carregado)"}


# ─────────────────────── envelope de decisão (fail-closed) ──────────────────

def veredito_do_run(evidencia):
    """Gate pós-run (fail-closed): status=success + mp4 NÃO bastam.

    Se o log traz >=1 'lora key not loaded', o LoRA foi 100% no-op — o
    plano amostrado NÃO era o plano (medido 2026-09-26: 2160 chaves
    transformer_blocks.0..59 do Qwen-Image-2512-Lightning não casam nos
    50 blocos do H3; 4 passos sem LoRA efetivo é ruído) — e o veredito é
    lixo MESMO com status=success e mp4 válido. Campo faltando =>
    veredito negativo, SEM exceção (a doutrina do envelope).
    """
    base = {"skill": "aprimoro-video"}
    if not isinstance(evidencia, dict):
        return {**base, "veredito": "lixo",
                "motivo": "evidencia_incompleta:evidencia_nao_e_objeto"}
    regra = gabarito().get("lora_no_op", {})
    padrao = regra.get("padrao_log", "lora key not loaded")
    minimo = int(regra.get("min_ocorrencias", 1))
    log = evidencia.get("log")
    status = evidencia.get("status")
    mp4 = evidencia.get("mp4")
    n = log.count(padrao) if isinstance(log, str) else None
    if n is None:
        return {**base, "veredito": "lixo",
                "motivo": "evidencia_incompleta:log (sem log não há prova "
                          "de que o LoRA carregou)"}
    if n >= minimo:
        return {**base, "veredito": regra.get("veredito", "lixo"),
                "motivo": f"lora_no_op:{n}x '{padrao}' — "
                          + regra.get("motivo", "LoRA no-op"),
                "lora_keys_nao_carregadas": n,
                "status": status, "mp4": mp4}
    if status != "success":
        return {**base, "veredito": "lixo",
                "motivo": f"run_sem_sucesso:{status}"}
    if not mp4:
        return {**base, "veredito": "lixo",
                "motivo": "sem_mp4 (status=success sem artefato não é "
                          "evidência)"}
    return {**base, "veredito": "bom",
            "motivo": "run limpo: success + mp4 + zero 'lora key not loaded'",
            "lora_keys_nao_carregadas": 0}


def validar_envelope(env):
    """Campo faltando/inválido => veredito negativo, SEM exceção. O VAE int8
    (rota morta medida) é negado aqui também — não existe envelope honesto
    que o carregue."""
    if not isinstance(env, dict):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "envelope_incompleto:envelope_nao_e_objeto"}
    gab = gabarito()
    spec = gab.get("envelope", {})
    for campo in spec.get("campos_obrigatorios", []):
        if campo not in env or env[campo] is None:
            return {"valido": False, "veredito": "nao_cabe",
                    "motivo": f"envelope_incompleto:{campo}"}
    if env["veredito"] not in set(gab.get("veredito_r28", [])):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:veredito"}
    if env["unet"] not in gab.get("mods", {}):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:unet"}
    rotas_mortas = set(gab.get("rotas_mortas", {}))
    vae_ok = {gab.get("vae_video_h3"), gab.get("vae_wan")}
    if env["vae_video"] in rotas_mortas or env["vae_video"] not in vae_ok:
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:vae_video (rotas mortas medidas "
                          "nunca passam)"}
    if env["sampler"] not in gab.get("samplers", {}).get("allow", []):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:sampler"}
    if env["scheduler"] not in gab.get("schedulers", {}).get("allow", []):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:scheduler"}
    for campo, limite in (("steps", 1000), ("frames", 10000), ("fps", 120)):
        v = env[campo]
        if isinstance(v, bool) or not isinstance(v, int) \
                or not (1 <= v <= limite):
            return {"valido": False, "veredito": "nao_cabe",
                    "motivo": f"campo_invalido:{campo}"}
    iso = env["isolados"]
    if not isinstance(iso, list) or any(not isinstance(i, str) for i in iso):
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:isolados"}
    if not isinstance(env["motivo"], str) or not env["motivo"].strip():
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": "campo_invalido:motivo"}
    # ── gates 2026-09-27 (as 3 classes de falha medidas do dia) ──
    # A: boot — o envelope TEM de trazer o argv; sem argv o loop de
    #    presença acima já negou (fail-closed, nunca assume o boot)
    boot = checar_boot(env["argv"])
    if not boot["ok"]:
        return {"valido": False, "veredito": "nao_cabe",
                "motivo": boot["motivo"],
                "motivo_recusa": boot.get("motivo_recusa", ""),
                "faltando": boot.get("faltando", []),
                "restart": boot.get("restart", "")}
    # B: rank do latent — unet × class_type do nó que alimenta latent_image
    rank = checar_latent_rank(env["unet"], env["no_latent"])
    if not rank["ok"]:
        out = {"valido": False, "veredito": "nao_cabe",
               "motivo": rank["motivo"]}
        for k in ("rank_esperado", "rank_do_no", "motivo_recusa", "evidencia"):
            if rank.get(k) is not None:
                out[k] = rank[k]
        return out
    # C: namespace do LoRA — só quando o plano TEM lora no envelope
    if env.get("lora") is not None:
        ns = checar_lora_namespace(env["lora"], env["unet"])
        if not ns["ok"]:
            return {"valido": False, "veredito": "nao_cabe",
                    "motivo": ns["motivo"],
                    "motivo_recusa": ns.get("motivo_recusa", ""),
                    "chaves_lora": ns.get("chaves_lora"),
                    "modulos_lora": ns.get("modulos_lora"),
                    "casadas": ns.get("casadas", 0),
                    "lora_arquivo": ns.get("lora_arquivo", "")}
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
    # H3 em vídeo: o CENÁRIO h3_hybrid_i2v segue recusado, mas com a
    # doutrina REABERTA COM CONDIÇÕES (2026-09-30, E1-E5) — o beco caiu
    # por medição (E2); Q2_K segue MORTO n=3; a antiga parede
    # "aritmeticamente impossível" era co-residência mal modelada (R5)
    r = receita("minimax_h3_ref2va_pruned-Q2_K.gguf", "h3_hybrid_i2v",
                prompt="um mascote acena", seed=42)
    check("h3-video-recusa-beco-medido",
          r.get("ok") is False
          and "h3_video_beco_medido" in r.get("motivo", "")
          and "REABERTO" in r.get("motivo_recusa", "")
          and "608×352" in r.get("motivo_recusa", "")
          and "co-residência mal modelada" in r.get("motivo_recusa", ""),
          r.get("motivo"))
    check("h3-recusa-aponta-alternativas",
          any("canonico_wan22_ti2v" in a for a in r.get("alternativas", []))
          and any("livre_h3" in a for a in r.get("alternativas", [])),
          str(r.get("alternativas"))[:80])
    # 2026-09-30 (E2, pipeline microsolder-producao): o beco REABRIU — o
    # Q4_K_M é PROVADO no livre_h3 com condições (geometria ≤608×352-class
    # + ref_image_size controlado); JUZ 3/3 frames coerentes
    r4 = receita("MiniMax-H3-Ref2VA-Pruned-Q4_K_M.gguf", "livre_h3",
                 prompt="um robô manipula placa de circuito", seed=1,
                 sampler="euler", scheduler="simple", steps=20, cfg=1.0)
    check("h3-video-reaberto-q4km-livre-h3",
          r4.get("ok") is True
          and r4["meta"]["status_mod"] == "PROVADO"
          and r4["grafo"]["0"]["class_type"] == "UnetLoaderGGUF",
          r4.get("motivo", r4["meta"]["status_mod"]))
    rk = checar_latent_rank("MiniMax-H3-Ref2VA-Pruned-Q4_K_M.gguf",
                            "MiniMaxH3EasyOutput")
    check("h3-q4km-latent-rank-par-provado-por-render",
          rk.get("ok") is True and rk.get("rank_esperado") == "par_h3",
          rk.get("motivo"))
    fl = receita("minimax_h3_fl2va_pruned-UD-Q2_K_XL.gguf", "h3_hybrid_i2v",
                 prompt="x", seed=1)
    check("fl2va-recusado", fl.get("ok") is False
          and "FL2VA" in fl.get("motivo_recusa", ""))
    # O CANÔNICO: Wan 2.2 TI2V 832×480×97 — euler/simple/20/cfg 6.0/shift 8
    # + VAEDecodeTiled com os 4 campos EXPLÍCITOS + i=9750 no meta
    w = receita("wan2.2_ti2v_5B_fp16.safetensors", "canonico_wan22_ti2v",
                prompt="o mascote anda", seed=101,
                start_image="mascote-walk-16x9.png")
    check("receita-canonica-wan-ok", w.get("ok") is True
          and w["grafo"]["3"]["inputs"]["sampler_name"] == "euler"
          and w["grafo"]["3"]["inputs"]["steps"] == 20
          and w["grafo"]["3"]["inputs"]["cfg"] == 6.0
          and w["grafo"]["48"]["inputs"]["shift"] == 8.0
          and w["grafo"]["55"]["inputs"]["length"] == 97
          and (w["grafo"]["55"]["inputs"]["width"],
               w["grafo"]["55"]["inputs"]["height"]) == (832, 480),
          "euler/simple/20/6.0/shift8/832×480×97")
    vd = w["grafo"]["16"]
    check("canonica-vaedecodetiled-4-campos",
          vd["class_type"] == "VAEDecodeTiled"
          and vd["inputs"]["tile_size"] == 256
          and vd["inputs"]["overlap"] == 32
          and vd["inputs"]["temporal_size"] == 32
          and vd["inputs"]["temporal_overlap"] == 8,
          json.dumps(vd["inputs"]))
    check("canonica-oom4-passa-com-fatia",
          w["meta"]["attn_oom4"]["status"] == "passa"
          and w["meta"]["attn_oom4"]["i"] == 9750
          and w["meta"]["attn_oom4"]["k"] == 2,
          f"i={w['meta']['attn_oom4']['i']} k={w['meta']['attn_oom4']['k']}")
    # OOM 4 recusa de grafo: 960×544×97 (i=12750) => NÃO com a conta no motivo
    m = receita("wan2.2_ti2v_5B_fp16.safetensors", "canonico_wan22_ti2v",
                prompt="o mascote anda", seed=1,
                start_image="mascote-walk-16x9.png",
                width=960, height=544, length=97)
    check("oom4-recusa-960x544",
          m.get("ok") is False
          and "attn_split_oom4" in m.get("motivo", "")
          and "7,27 GiB" in m.get("motivo_recusa", "")
          and m.get("geometria", {}).get("i") == 12750,
          m.get("motivo"))
    p = plano_de_uso(pesos_wan_fp16_mb(), 13868, cenario="canonico_wan22_ti2v")
    check("plano-canonico-usa-geometria-do-cenario",
          p.get("veredito") in ("cabe", "cabe_com_offload")
          and p["geometria_da_familia"]["frames"] == 97
          and p["geometria_da_familia"]["width"] == 832,
          f"veredito={p.get('veredito')} geo={p.get('geometria_da_familia')}")
    env = validar_envelope({})
    check("envelope-vazio-negativo", env["valido"] is False
          and env["veredito"] == "nao_cabe", env["motivo"])
    # OOM 3: nó ModelAttentionBackend no grafo => recusa_escopo ANTES do render
    r_ok = receita("wan2.2_ti2v_5B_fp16.safetensors", "canonico_wan22_ti2v",
                   prompt="x", seed=1, start_image="f.png")
    g_bomba = dict(r_ok["grafo"])
    g_bomba["34"] = {"class_type": "ModelAttentionBackend",
                     "inputs": {"model": ["48", 0],
                                "attention": "pytorch attention"}}
    chk = validar_grafo(g_bomba)
    check("oom3-recusa-escopo-attn-backend",
          chk["ok"] is False and "recusa_escopo" in chk["motivo"]
          and "16,6323" in chk["motivo_recusa"],
          chk["motivo"])
    # LoRA no-op: success + mp4 + 1 'lora key not loaded' => lixo
    vr = veredito_do_run({"status": "success", "mp4": "v.mp4",
                          "log": "lora key not loaded: transformer_blocks.0.attn.to_q.alpha"})
    check("lora-no-op-lixo-mesmo-com-success",
          vr["veredito"] == "lixo" and vr["lora_keys_nao_carregadas"] == 1,
          vr["motivo"][:60])
    # ── 2026-09-27 — recusa A: boot sem as 5 flags canônicas ──
    b = checar_boot(["main.py", "--listen", "127.0.0.1", "--port", "8189"])
    check("boot-seco-recusa-5-flags-com-restart",
          b.get("ok") is False and len(b.get("faltando", [])) == 5
          and b.get("restart", "").endswith("restart-comfy.sh")
          and b.get("motivo") == "recusa_escopo:boot_sem_args_canonicos",
          f"faltando={b.get('faltando')}")
    b_none = checar_boot(None)
    check("boot-sem-argv-fail-closed-todas-faltando",
          b_none.get("ok") is False and len(b_none.get("faltando", [])) == 5,
          "sem argv não se assume NADA do boot")
    # ── 2026-09-27 — recusa B: rank do latent (5D do wan vs 3D do áudio) ──
    lr = checar_latent_rank("wan2.2_ti2v_5B_fp16.safetensors",
                            "EmptyLatentAudio")
    check("latent-rank-audio-3d-no-wan-5d-recusa",
          lr.get("ok") is False
          and lr.get("motivo") == "recusa_escopo:latent_rank_incompativel"
          and lr.get("rank_esperado") == "5D"
          and lr.get("rank_do_no") == "3D_audio"
          and "expected 5, got 3" in lr.get("motivo_recusa", ""),
          f"esperado={lr.get('rank_esperado')} recebido={lr.get('rank_do_no')}")
    # ── 2026-09-27 — recusa C: namespace do LoRA (header-only) ──
    fx = os.path.join(tempfile.gettempdir(), "opencode",
                      "apv-selftest-lora.safetensors")
    _fx_header = {
        "diffusion_model.blocks.0.attn.qkv_proj.lora_down.weight":
            {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]},
        "diffusion_model.blocks.0.attn.qkv_proj.lora_up.weight":
            {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]},
        "diffusion_model.blocks.0.attn.qkv_proj.alpha":
            {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]},
        "transformer_blocks.0.attn.to_q.lora_down.weight":
            {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]},
        "transformer_blocks.0.attn.to_q.lora_up.weight":
            {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]},
    }
    try:
        os.makedirs(os.path.dirname(fx), exist_ok=True)
        blob = json.dumps(_fx_header).encode()
        with open(fx, "wb") as f:
            f.write(struct.pack("<Q", len(blob)))
            f.write(blob)
        lc = checar_lora_namespace(fx, "minimax_h3_ref2va_pruned-Q2_K.gguf")
        check("lora-namespace-header-only-casa-e-recusa",
              lc.get("ok") is True and lc.get("casadas") == 1
              and lc.get("modulos_lora") == 2,
              f"casadas={lc.get('casadas')}/{lc.get('modulos_lora')}")
        lw = checar_lora_namespace(fx, "wan2.2_ti2v_5B_fp16.safetensors")
        check("lora-namespace-zero-casadas-recusa-com-contagem",
              lw.get("ok") is False
              and lw.get("motivo") == "recusa_escopo:lora_namespace_nao_casa"
              and lw.get("casadas") == 0,
              f"0/{lw.get('modulos_lora')} no wan")
    finally:
        os.path.exists(fx) and os.remove(fx)
    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="aprimoro-video: receita por cenário + orçamento + "
                    "declaração de isolamento")
    ap.add_argument("--receita", nargs=2, metavar=("MOD", "CENARIO"))
    ap.add_argument("--prompt")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--start-image")
    ap.add_argument("--sampler")
    ap.add_argument("--scheduler")
    ap.add_argument("--steps", type=int)
    ap.add_argument("--cfg", type=float)
    ap.add_argument("--plano", nargs=2, type=float,
                    metavar=("MB_PESOS", "UTIL_MB"))
    ap.add_argument("--cenario", default=None,
                    help="geometria do plano (h3_hybrid_i2v|mascote_i2v_wan)")
    ap.add_argument("--isolados", default="h3_hybrid_i2v")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return _selftest()
    if args.receita:
        mod, cen = args.receita
        out = receita(mod, cen, prompt=args.prompt, seed=args.seed,
                      start_image=args.start_image, sampler=args.sampler,
                      scheduler=args.scheduler, steps=args.steps,
                      cfg=args.cfg)
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0 if out.get("ok") else 1
    if args.plano:
        print(json.dumps(plano_de_uso(args.plano[0], args.plano[1],
                                      cenario=args.cenario),
                         ensure_ascii=False, indent=1))
        return 0
    print(json.dumps(o_que_foi_isolado(args.isolados), ensure_ascii=False,
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
