#!/usr/bin/env python3
"""
mecanica.py — h3-clipproj-fita: a FITA (1-shot MEDIR→MUDAR) da rota H3 ClipProj+TE 4B.

Forja 2026-09-29 (executor-f4, newsletter semanal 22-29/set, proposta 1).
O GAP (evidência): a rota H3 via ClipProj+TE 4B — validada por TERCEIRO em
NVIDIA de 8 GB (35 min, 540p, 8 passos; nota
aprendizados/2026-09-25-h3-8gb-validacao-willian.md) — NUNCA foi medida
nesta Vega Pro VII 16 GB, porque o loader quebrava (NameError em
_apply_clip_projection, corrigido 25/09: fixes-stack-comfyui.md item 1).
"Inválido" vale só pras rotas int8/GGUF testadas (beco n=3 = Q2_K —
aprendizados/2026-09-27-h3-video-beco-sem-saida-a-conta.md); a rota
ClipProj segue NÃO-VERIFICADA. A fita existe para mover isso:

  TESTE FALSIFICÁVEL (newsletter 2026-09-29, EXATO):
    ≥1 frame ≤90 min, VRAM pico < 16 GiB  ⇒  BECO CAI
    thrash 10 min                          ⇒  BECO ESTENDE

O que a fita faz (1-shot, decide e acabou):
  (a) MONTA o workflow ComfyUI API-format da rota ClipProj a partir das
      notas LOCAIS (workflows/comfyui/05-h3-hybrid-clipproj-q2k.json,
      corrigido contra o object_info do servidor VIVO: o widget do UI
      diz "text_encoder", a API real é "clip_name");
  (b) consulta o ORÇAMENTO via IMPORT de comfyui-jev (R2/R8 — nunca
      duplica: orcamento(), atencao_encoder_mb etc. são DELES);
  (c) emite decisão tipada (GBNF): nao_verificado | rodavel | abortar,
      com VRAM/tempo ESTIMADOS (âncoras rotuladas, nunca invenção);
  (d) --live dispara o job no ComfyUI local (:8189 — portas verificadas
      2026-09-29: :8188 MORTO, :8189 VIVO com boot canônico 5 flags) SE
      online, medindo pico de VRAM (system_stats — canon da semana: 3
      fontes mentiram, object_info+log é a única verdade), wall time,
      frames entregues e thrash (RAM livre < limiar), CORTANDO o job no
      orçamento (protective interrupt) a partir do veredito.

FAIL-CLOSED TOTAL: envelope faltando campo ⇒ veredito negativo
(nao_verificado), SEM exceção. Nada aqui promove "beco_cai" sem medição
--live real; estimativa é estimativa (rotulada), medição é medição.

API:
    montar_workflow(envelope) -> grafo API-format | None (fail-closed)
    medir_pesos_em_disco() -> {papel: MB} (stat REAL nas pastas mapeadas)
    decidir(envelope, live=False, base_url=...) -> envelope R28+GBNF
    medir(base_url, workflow, ...) -> medição do job (pico/wall/frames/thrash)
    veredito_beco(medicao) -> (beco_cai|beco_estende|nao_verificado, motivo)

CLI:
    mecanica.py                    # dry-run da rota padrão (q3k) — não dispara
    mecanica.py --live             # 1-shot: dispara, mede, veredita, corta
    mecanica.py --envelope e.json  # envelope próprio (fail-closed)
    mecanica.py --live --unet nvfp4 --steps 8

stdlib pura. Testes de comportamento: tests/test_h3_clipproj_fita.py.
"""

import argparse
import importlib.util
import json
import math
import os
import sys
import time
import urllib.request

MB = 1_000_000  # MB decimal (10^6 B) — mesma aritmética de comfyui-jev
GIB = 1 << 30

# ─────────────── constantes: a rota (evidência local, 2026-09-29) ───────────────

# Porta canônica MEDIDA 2026-09-29 (ss -ltnp): :8188 MORTO, :8189 VIVO com
# argv ['main.py','--listen','127.0.0.1','--port','8189','--lowvram',
# '--use-split-cross-attention','--reserve-vram','2.5','--disable-pinned-memory',
# '--disable-async-offload'] — boot canônico completo (5 flags).
BASE_URL_PADRAO = "http://127.0.0.1:8189"

# As 5 flags canônicas do boot (gate da aprimoro-video 2026-09-27,
# boot_sem_args_canonicos; fonte: /system_stats system.argv, server.py:739).
FLAGS_CANONICAS = ("--lowvram", "--use-split-cross-attention",
                   "--reserve-vram", "--disable-pinned-memory",
                   "--disable-async-offload")

PESOS_RAIZ_PADRAO = "{{HOME}}/pesos confyui"
PESOS_SUBDIRS = ("diffusion_models", "clip", "text_encoders", "clip_projections",
                 "vae", "unet", "checkpoints")
EXTRA_MODEL_PATHS = ("{{WORKSPACE}}/programas de apoio/"
                     "ConfyUI-vega/extra_model_paths.yaml")

# Arquivos da rota (nome = verdade do object_info vivo :8189, 2026-09-29).
TE_4B_HERETIC = "qwen3-vl-4b-heretic_fp8_e4m3fn.safetensors"      # clip/
CLIPPROJ_V3_1 = "mmh3-4b-ClipProj-v3.1.safetensors"               # clip_projections/
CLIPPROJ_TYPE = "krea2"  # o 4B é linhagem Krea 2, NÃO MiniMax (nota 25/09)
VAE_VIDEO_FP16 = "minimax_h3_video_vae_fp16.safetensors"
VAE_VIDEO_INT8 = "minimax_h3_video_vae_int8_convrot.safetensors"
VAE_AUDIO_FP32 = "minimax_h3_audio_vae_fp32.safetensors"

UNET_POR_VARIANTE = {
    "q2k":   {"arquivo": "minimax_h3_ref2va_pruned-Q2_K.gguf",
              "loader": "UnetLoaderGGUF", "papel": "unet_q2k"},
    "q3k":   {"arquivo": "minimax_h3_ref2va_pruned-Q3_K.gguf",
              "loader": "UnetLoaderGGUF", "papel": "unet_q3k"},
    "nvfp4": {"arquivo": "minimax_h3_ref2va_pruned_nvfp4.safetensors",
              "loader": "UNETLoader", "papel": "unet_nvfp4"},
}
VAE_POR_VARIANTE = {"fp16": VAE_VIDEO_FP16, "int8": VAE_VIDEO_INT8}

# Teste falsificável da newsletter (EXATO — não parafrasear):
CRITERIO_BECO_CAI = ">=1 frame <=90min VRAM<16GiB"
CRITERIO_BECO_ESTENDE = "thrash 10min"
FONTE_FALSIFICACAO = ("newsletter semanal 22-29/set/2026, proposta 1 "
                      "(decisoes/2026-09-29-newsletter-semanal-22-29set.md)")
TEMPO_MAX_MIN = 90.0       # orçamento do teste (min)
THRASH_MIN = 10.0          # janela de thrash do teste (min)
VRAM_LIMITE_GIB = 16.0     # teto do teste (GiB)
RAM_LIMITE_MB_PADRAO = 512.0   # RAM livre abaixo disso = assinatura de thrash
POLL_S_PADRAO = 5.0

# Âncoras de ESTIMATIVA (rotuladas — nunca medição disfarçada):
S_IT_ANCORA_VEGA = 35.28   # MEDIDO 2026-09-27 (D5): Q2_K 608×352, 73 frames,
                           # 4/4 it a 35,28 s/it — única âncora Vega do H3.
ANCHORA_TEMPO = ("estimativa = steps × 35,28 s/it (âncora VEGA Q2_K 608×352 "
                 "73f, MEDIDO 2026-09-27 D5) + sem âncora de load/decode — "
                 "PISO grosseiro, não previsão; Q3_K não tem âncora própria")
ANCHORA_TOKENS = 7742      # back-solved do OOM 2 (comfyui-jev) @ 960×544×170f
ANCHORA_TOKENS_GEOM = (960, 544, 170)
VRAM_TOTAL_MB_PADRAO = 16368  # comfyui-jev: MEDIDO no log (Vega Pro VII 16GB)

CAMPOS_OBRIGATORIOS = ("unet_variante", "vae_variante", "steps", "width",
                       "height", "seconds", "fps", "seed", "resolution",
                       "aspect_ratio", "prompt")

ENVELOPE_PADRAO = {  # a rota das notas (05-h3-hybrid-clipproj-q2k.json),
    # com steps=8 (default do template Krea2/H3 — nota 25/09; 4 passos sem
    # LoRA é inutilizável) e unet Q3_K (o meio NÃO-testado da escada que
    # CABE na VRAM — o beco n=3 só mediu Q2_K; D2).
    "unet_variante": "q3k", "vae_variante": "fp16", "steps": 8,
    "width": 672, "height": 384, "seconds": 3.0, "fps": 24.0,
    "seed": 42, "resolution": "360P", "aspect_ratio": "16:9",
    "prompt": ("a humanoid robot mascot with white ceramic body and gold "
               "joints turns to face the camera, dark hexagonal background, "
               "golden rim light, photorealistic"),
}

_Root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
JEV_MECANICA_PATH = os.path.join(_Root, "comfyui-jev", "mecanica.py")

_FONTE_MEDICOES = (
    "2026-09-29 (frescas, stat + object_info vivo :8189): Q3_K 8.716,1 MB | "
    "Q2_K 6.678,2 MB | nvfp4 12.528,6 MB | TE 4B heretic 4.831,5 MB (clip/, "
    "não text_encoders/) | ClipProj v3.1 26,3 MB (o 291 MB do inventário "
    "comfyui-jev era o celeb-mlp) | VAE vídeo fp16 5.207,8 MB | VAE áudio "
    "fp32 605,3 MB; s/it âncora Vega 35,28 (D5 2026-09-27); rota validada "
    "por terceiro NVIDIA 8GB/35min (nota 25/09); beco n=3 = Q2_K (nota "
    "2026-09-27) — ClipProj NÃO-VERIFICADA até a fita correr"
)


# ───────────────────────────── helpers puros ─────────────────────────────

def _num(valor, minimo=None):
    """Coage número honesto ou devolve None (fail-closed; bool não é número)."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    v = float(valor)
    if not math.isfinite(v):
        return None
    if minimo is not None and v < minimo:
        return None
    return v


def _pesos_raiz():
    """Lê a raiz dos pesos do extra_model_paths.yaml (fonte canônica);
    fallback hardcoded se o yaml sumir. Nunca inventa path."""
    try:
        with open(EXTRA_MODEL_PATHS, encoding="utf-8") as f:
            for linha in f:
                linha = linha.strip()
                if linha.endswith(":") and "/" in linha:
                    cand = linha[:-1].strip()
                    if os.path.isdir(cand):
                        return cand
    except OSError:
        pass
    return PESOS_RAIZ_PADRAO


def _stat_mb(nome_arquivo):
    """Stat REAL de um peso nas pastas mapeadas. None se ausente
    (fail-closed: sem tamanho não há orçamento)."""
    raiz = _pesos_raiz()
    for sub in PESOS_SUBDIRS:
        caminho = os.path.join(raiz, sub, nome_arquivo)
        try:
            return os.path.getsize(caminho) / MB
        except OSError:
            continue
    return None


def medir_pesos_em_disco():
    """Mede (stat fresco) TODOS os pesos da rota, por papel. Papel ausente
    em disco => None (o caller decide fail-closed)."""
    papeis = {
        "text_encoder_qwen3vl_4b_fp8": TE_4B_HERETIC,
        "clip_proj_mmh3_v3_1": CLIPPROJ_V3_1,
        "video_vae_fp16": VAE_VIDEO_FP16,
        "video_vae_int8": VAE_VIDEO_INT8,
        "audio_vae_fp32": VAE_AUDIO_FP32,
    }
    for variante, spec in UNET_POR_VARIANTE.items():
        papeis[f"unet_{variante}"] = spec["arquivo"]
    return {papel: _stat_mb(nome) for papel, nome in papeis.items()}


# ─────────────────────── workflow API-format (a rota) ───────────────────────
# Grafo derivado de workflows/comfyui/05-h3-hybrid-clipproj-q2k.json (notas
# locais) e corrigido contra o object_info VIVO (:8189, 2026-09-29):
# ClipProjLoader pede clip_name/type/projection/device/mode (o widget
# "text_encoder" do UI é só rótulo); MiniMaxH3Easy NÃO tem negative_prompt
# nem seed na API (CFG 1.0: positive==negative; seed mora no RandomNoise).
# O nó órfão MiniMaxH3EasyLoader do UI (carregaria o TE 32B à toa) NÃO
# entra: em API-format todo nó presente EXECUTA.
# GATE OOM 3: este grafo é PROIBIDO de carregar ModelAttentionBackend —
# o boot canônico já processa com split; o nó materializante (i²×56×4,
# 16,6323 GiB medido) é o que matou o H3 em 26/09.

def montar_workflow(envelope):
    """Monta o grafo API-format da rota ClipProj. Envelope inválido =>
    None (fail-closed, NUNCA exceção)."""
    if not isinstance(envelope, dict):
        return None
    faltando = [c for c in CAMPOS_OBRIGATORIOS if envelope.get(c) is None]
    if faltando:
        return None
    variante = envelope["unet_variante"]
    if variante not in UNET_POR_VARIANTE:
        return None
    vae_var = envelope["vae_variante"]
    if vae_var not in VAE_POR_VARIANTE:
        return None
    steps = _num(envelope["steps"], minimo=1)
    width = _num(envelope["width"], minimo=16)
    height = _num(envelope["height"], minimo=16)
    seconds = _num(envelope["seconds"], minimo=0.1)
    fps = _num(envelope["fps"], minimo=1)
    seed = _num(envelope["seed"], minimo=0)
    if any(v is None for v in (steps, width, height, seconds, fps, seed)):
        return None
    for campo in ("resolution", "aspect_ratio", "prompt"):
        if not isinstance(envelope[campo], str) or not envelope[campo].strip():
            return None
    steps, seed = int(steps), int(seed)

    spec = UNET_POR_VARIANTE[variante]
    wf = {}
    if spec["loader"] == "UNETLoader":
        wf["0"] = {"class_type": "UNETLoader",
                   "inputs": {"unet_name": spec["arquivo"],
                              "weight_dtype": "default"}}
    else:
        wf["0"] = {"class_type": "UnetLoaderGGUF",
                   "inputs": {"unet_name": spec["arquivo"]}}
    wf["2"] = {"class_type": "ClipProjLoader",
               "inputs": {"clip_name": TE_4B_HERETIC, "type": CLIPPROJ_TYPE,
                          "projection": CLIPPROJ_V3_1, "device": "cuda:0",
                          "mode": "resident"}}
    wf["3"] = {"class_type": "VAELoader",
               "inputs": {"vae_name": VAE_POR_VARIANTE[vae_var]}}
    wf["4"] = {"class_type": "VAELoader", "inputs": {"vae_name": VAE_AUDIO_FP32}}
    wf["5"] = {"class_type": "MiniMaxH3EasyModelAdapter",
               "inputs": {"text_encoder": ["2", 0], "video_vae": ["3", 0],
                          "audio_vae": ["4", 0], "ref2va_model": ["0", 0]}}
    wf["6"] = {"class_type": "MiniMaxH3Easy",
               "inputs": {"h3_bundle": ["5", 0], "mode": "image",
                          "prompt": envelope["prompt"],
                          "resolution": envelope["resolution"],
                          "aspect_ratio": envelope["aspect_ratio"],
                          "width": int(width), "height": int(height),
                          "seconds": seconds, "advanced": False, "fps": fps,
                          "keyframe_role": "first", "ref_image_size": "match",
                          "reference_mention_mode": "index",
                          "prompt_optimizer_settings": False,
                          "prompt_optimizer_scene_guide": "none"}}
    wf["7"] = {"class_type": "MiniMaxH3EasyOutput",
               "inputs": {"h3_context": ["6", 1]}}
    wf["8"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}}
    wf["9"] = {"class_type": "CFGGuider",
               "inputs": {"model": ["6", 0], "positive": ["7", 0],
                          "negative": ["7", 0], "cfg": 1.0}}
    wf["10"] = {"class_type": "KSamplerSelect",
                "inputs": {"sampler_name": "res_multistep"}}
    wf["11"] = {"class_type": "BasicScheduler",
                "inputs": {"model": ["6", 0], "scheduler": "simple",
                           "steps": steps, "denoise": 1.0}}
    wf["12"] = {"class_type": "SamplerCustomAdvanced",
                "inputs": {"noise": ["8", 0], "guider": ["9", 0],
                           "sampler": ["10", 0], "sigmas": ["11", 0],
                           "latent_image": ["7", 1]}}
    wf["13"] = {"class_type": "VAEDecode",
                "inputs": {"samples": ["12", 0], "vae": ["7", 2]}}
    wf["14"] = {"class_type": "CreateVideo",
                "inputs": {"images": ["13", 0], "fps": ["7", 4]}}
    wf["15"] = {"class_type": "SaveVideo",
                "inputs": {"video": ["14", 0],
                           "filename_prefix": "h3-clipproj-fita",
                           "format": "auto", "codec": "auto"}}
    return wf


def _frames_esperados(workflow):
    """Frames declarados do grafo: int(seconds×fps)+1 (bater 73 no H3
    3s@24fps, D5). Falha => None (fail-closed)."""
    try:
        sec = _num(workflow["6"]["inputs"]["seconds"], minimo=0.1)
        fps = _num(workflow["6"]["inputs"]["fps"], minimo=1)
        if sec is None or fps is None:
            return None
        return int(sec * fps) + 1
    except (KeyError, TypeError):
        return None


# ───────────────────────────── HTTP (stdlib) ─────────────────────────────

def _http(base_url, caminho, metodo="GET", corpo=None, timeout=8):
    """(status, obj) — exceções viram (None, None). Fail-closed, sem crash."""
    try:
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(
            base_url.rstrip("/") + caminho, data=dados, method=metodo,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            bruto = r.read()
            try:
                return r.status, json.loads(bruto)
            except (ValueError, UnicodeDecodeError):
                return r.status, None
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except Exception:
            return e.code, None
    except Exception:
        return None, None


def _importar_jev():
    """IMPORTA o orçamento canônico de comfyui-jev (R2/R8 — nunca duplica).
    Ausente/quebrado => None (fail-closed: quem chama decide)."""
    caminho = os.path.realpath(JEV_MECANICA_PATH)
    cache = getattr(_importar_jev, "_cache", None)
    if cache and cache[0] == caminho:
        return cache[1]
    try:
        spec = importlib.util.spec_from_file_location(
            "comfyui_jev_canonico", caminho)
        if not spec or not spec.loader:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception:
        return None
    _importar_jev._cache = (caminho, mod)
    return mod


# ───────────── validação dos pesos no object_info VIVO (canon comfy-truth) ─────────────

_MAPA_VALIDACAO = {
    # papel do envelope -> (classe, parâmetro) onde o object_info lista o arquivo
    "unet": (("UnetLoaderGGUF", "unet_name"), ("UNETLoader", "unet_name")),
    "text_encoder": (("ClipProjLoader", "clip_name"),),
    "projection": (("ClipProjLoader", "projection"),),
    "video_vae": (("VAELoader", "vae_name"),),
    "audio_vae": (("VAELoader", "vae_name"),),
}

_OBJECT_INFO_CACHE = {}


def _opcoes_object_info(base_url, classe, param):
    """Lista de opções VIVA de /object_info/{classe} para o parâmetro.
    HTTP falhou => [] (fail-closed: sem lista ninguém é válido)."""
    chave = (base_url, classe, param)
    if chave in _OBJECT_INFO_CACHE:
        return _OBJECT_INFO_CACHE[chave]
    status, dados = _http(base_url, "/object_info/" + classe, timeout=8)
    lista = []
    if status == 200 and isinstance(dados, dict):
        node = dados.get(classe)
        if isinstance(node, dict):
            req = (node.get("input") or {}).get("required")
            if isinstance(req, dict):
                val = req.get(param)
                if isinstance(val, list) and val and isinstance(val[0], list):
                    lista = [x for x in val[0] if isinstance(x, str)]
    _OBJECT_INFO_CACHE[chave] = lista
    return lista


def _validar_pesos_no_servidor(base_url, pesos):
    """Confere os arquivos da rota contra o object_info do servidor VIVO
    (o disco pode mentir; UI pode mentir; object_info+log é a verdade).
    {"ok": bool, "invalidos": [arquivos], "disponiveis": {papel: (classe, param)}}.
    Fail-closed: papel desconhecido/vazio/fora da lista => invalid."""
    invalidos, disponiveis = [], {}
    if not isinstance(pesos, dict) or not pesos:
        return {"ok": False, "invalidos": ["(sem pesos)"], "disponiveis": {}}
    for papel in sorted(pesos):
        arquivo = pesos[papel]
        if not isinstance(arquivo, str) or not arquivo:
            invalidos.append("%s:(vazio)" % papel)
            continue
        achou = None
        for classe, param in _MAPA_VALIDACAO.get(papel, ()):
            if arquivo in _opcoes_object_info(base_url, classe, param):
                achou = (classe, param)
                break
        if achou is None:
            invalidos.append(arquivo)
        else:
            disponiveis[papel] = achou
    return {"ok": not invalidos, "invalidos": invalidos,
            "disponiveis": disponiveis}


# ───────────────────── estimativas (ROTULADAS, nunca medição) ─────────────────────

def _san_num(valor, casas=4):
    """Número serializável SEM notação exponencial (o number do GBNF não
    casa "1e-05"): arredonda; |x| < 1e-4 vira 0.0. Não-numero passa reto."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return valor
    if isinstance(valor, int):
        return valor
    if not math.isfinite(valor):
        return 0.0
    v = round(float(valor), casas)
    if 0.0 < abs(v) < 0.0001:
        return 0.0
    return v


def _tokens_estimados(prompt):
    """PISO rotulado de tokens do prompt (~1,35 token/palavra — heurística
    comum, NÃO medição desta máquina; mínimo 64 para não subestimar a
    atenção quadrática do encoder)."""
    if not isinstance(prompt, str) or not prompt.strip():
        return 64
    return max(64, int(len(prompt.split()) * 1.35))


def _estimativas(envelope, orc, frames):
    """Pico e tempo ESTIMADOS a partir do orçamento do comfyui-jev —
    rotulados como PISO grosseiro (âncora s/it é do Q2_K 608×352; Q3_K
    não tem âncora própria). Nunca medição."""
    medidas = (orc or {}).get("medidas") or {}
    pesos_mb = _num(medidas.get("pesos_mb"), minimo=0) or 0.0
    deficit = _num(medidas.get("deficit_mb"), minimo=0) or 0.0
    ativ = _num(medidas.get("ativacao_amostragem_mb"), minimo=0) or 0.0
    enc = _num(medidas.get("atencao_encoder_mb"), minimo=0) or 0.0
    residente = max(0.0, pesos_mb - deficit)  # o que fica na VRAM após offload
    steps = _num(envelope.get("steps"), minimo=1) or 1.0
    return {
        "rotulo": ("ESTIMATIVA (piso grosseiro) — NUNCA medição; só o "
                   "modo --live mede de verdade"),
        "vram_pico_estimado_mb": _san_num(residente + ativ + enc),
        "tempo_estimado_min": _san_num(steps * S_IT_ANCORA_VEGA / 60.0),
        "s_it_ancora": _san_num(S_IT_ANCORA_VEGA),
        "ancora_tempo": ANCHORA_TEMPO,
        "frames_esperados": int(frames),
    }


# ─────────────────── O TESTE FALSIFICÁVEL (newsletter, EXATO) ───────────────────

def veredito_beco(medicao):
    """Aplica o teste falsificável da newsletter 22-29/set/2026 SEM parafrasear:

        >=1 frame <=90min VRAM<16GiB  =>  BECO CAI
        thrash 10min                  =>  BECO ESTENDE

    Fail-closed: sem medição --live real => nao_verificado, SEM exceção;
    erro de execução que não seja VRAM => a fita quebrou, a ROTA segue
    não-verificada (não é culpa da rota).
    """
    if not isinstance(medicao, dict) or not medicao.get("rodou"):
        return ("nao_verificado", "sem_medicao_live")
    status = medicao.get("status")
    thrash = _num(medicao.get("thrash_min"), minimo=0) or 0.0
    if thrash >= THRASH_MIN or medicao.get("interrompido_motivo") == "thrash":
        return ("beco_estende", "thrash_10min")
    if status == "success":
        frames = _num(medicao.get("frames"), minimo=0) or 0
        wall = _num(medicao.get("wall_min"), minimo=0) or 0
        vram = _num(medicao.get("pico_vram_gib"), minimo=0) or 0
        if frames >= 1 and wall <= TEMPO_MAX_MIN and vram < VRAM_LIMITE_GIB:
            return ("beco_cai", "criterio_newsletter")
        if wall > TEMPO_MAX_MIN:
            return ("beco_estende", "estourou_orcamento_90min")
        if vram >= VRAM_LIMITE_GIB:
            return ("beco_estende", "oom_ou_estouro_vram")
        return ("nao_verificado", "sucesso_sem_frame")
    if status == "interrompido":
        wall = _num(medicao.get("wall_min"), minimo=0) or 0
        if medicao.get("interrompido_motivo") == "tempo_max" \
                or wall >= TEMPO_MAX_MIN:
            return ("beco_estende", "estourou_orcamento_90min")
        return ("nao_verificado", "interrompido_sem_criterio")
    if status == "error":
        if medicao.get("erro_classe") == "vram":
            return ("beco_estende", "oom_ou_estouro_vram")
        return ("nao_verificado", "erro_execucao_nao_vram")
    return ("nao_verificado", "sem_medicao_live")


# ───────────────────────── medição --live (o MUDAR) ─────────────────────────

def _primeira_erro_msg(messages):
    """Primeira mensagem de erro legível do /history (cap 240 chars)."""
    if not isinstance(messages, (list, tuple)):
        return None
    for item in messages:
        if isinstance(item, (list, tuple)) and len(item) >= 2 \
                and isinstance(item[1], dict):
            for chave in ("exception_message", "error", "message"):
                txt = item[1].get(chave)
                if isinstance(txt, str) and txt.strip():
                    return txt.strip()[:240]
    return None


def _processar_final(med, entrada, workflow):
    """Consome o /history final: vídeos salvos, frames, classe do erro."""
    stt = (entrada.get("status") or {})
    videos = []
    outputs = entrada.get("outputs")
    if isinstance(outputs, dict):
        for node_out in outputs.values():
            if not isinstance(node_out, dict):
                continue
            for v in node_out.get("videos") or []:
                if isinstance(v, dict) and isinstance(v.get("filename"), str):
                    videos.append(v["filename"])
    med["videos"] = videos
    if med["status"] == "success":
        if not videos:  # success sem vídeo salvo = sucesso falso: fail-closed
            med["status"] = "error"
            med["erro_classe"] = "outro"
            med["erro_msg"] = "success_sem_video_salvo"
            return
        # vídeo salvo carrega os frames declarados (seconds×fps+1); sem
        # declaração, cada arquivo conta como >=1 frame entregue
        esperados = _frames_esperados(workflow)
        med["frames"] = esperados if esperados is not None else len(videos)
        return
    bruto = json.dumps(stt.get("messages") or [], ensure_ascii=True).lower()
    if "out of memory" in bruto or "outofmemory" in bruto:
        med["erro_classe"] = "vram"   # HIP/CUDA OOM — o beco estende
    else:
        med["erro_classe"] = "outro"  # não é a rota: é a fita/ambiente
    med["erro_msg"] = _primeira_erro_msg(stt.get("messages"))


def medir(base_url, workflow, thrash_min=THRASH_MIN,
          tempo_max_min=TEMPO_MAX_MIN, poll_s=POLL_S_PADRAO,
          ram_limite_mb=RAM_LIMITE_MB_PADRAO, corta=True):
    """Dispara o workflow no ComfyUI e MEDE de verdade: pico de VRAM
    (amostrado do /system_stats — canon comfy-truth), wall time, frames
    entregues (outputs do /history) e thrash (RAM livre abaixo do limiar,
    assinatura do offload descontrolado). CORTA o job (protective
    interrupt) no thrash ou no orçamento de tempo. Fail-closed: sem
    amostra não há pico; sem POST não há medição."""
    med = {"rodou": False, "status": "error", "prompt_id": None,
           "wall_min": 0.0, "pico_vram_gib": 0.0, "frames": 0,
           "thrash_min": 0.0, "interrompido_motivo": None,
           "erro_classe": None, "erro_msg": None, "videos": []}
    if not isinstance(workflow, dict) or not workflow:
        med["erro_msg"] = "workflow_invalido"
        return med
    status, resp = _http(base_url, "/prompt", "POST",
                         {"prompt": workflow, "client_id": "h3-clipproj-fita"},
                         timeout=30)
    if status != 200 or not isinstance(resp, dict) or not resp.get("prompt_id"):
        med["erro_msg"] = ("prompt_rejeitado_400" if status == 400
                           else "post_falhou_%s" % (status or "sem_resposta"))
        return med
    med["rodou"] = True
    pid = str(resp["prompt_id"])
    med["prompt_id"] = pid
    t0 = time.monotonic()
    thrash_acum = 0.0
    pico_bytes = 0.0
    falhas_historia = 0
    while True:
        decorrido_min = (time.monotonic() - t0) / 60.0
        finalizado = None
        st, hist = _http(base_url, "/history/" + pid, timeout=10)
        if st == 200 and isinstance(hist, dict):
            entrada = hist.get(pid)
            if isinstance(entrada, dict):
                stt = entrada.get("status") or {}
                if stt.get("status_str") in ("success", "error"):
                    finalizado = entrada
            falhas_historia = 0
        else:
            falhas_historia += 1
            if falhas_historia >= 3:  # servidor sumiu no meio: fail-closed
                med["status"] = "error"
                med["erro_classe"] = "outro"
                med["erro_msg"] = "history_inacessivel"
                med["wall_min"] = decorrido_min
                med["pico_vram_gib"] = pico_bytes / GIB
                med["thrash_min"] = thrash_acum
                return med
        # amostra VRAM/RAM — o pico é o MÁXIMO amostrado, nunca estimado
        st2, stats = _http(base_url, "/system_stats", timeout=10)
        if st2 == 200 and isinstance(stats, dict):
            for dev in stats.get("devices") or []:
                if isinstance(dev, dict) and dev.get("type") == "cuda":
                    total = _num(dev.get("vram_total"), minimo=1)
                    livre = _num(dev.get("vram_free"), minimo=0)
                    if total is not None and livre is not None:
                        pico_bytes = max(pico_bytes, total - livre)
                    break
            ram_livre = _num((stats.get("system") or {}).get("ram_free"),
                             minimo=0)
            if ram_livre is not None and ram_livre / MB < ram_limite_mb:
                thrash_acum += poll_s / 60.0
        med["pico_vram_gib"] = pico_bytes / GIB
        med["thrash_min"] = thrash_acum
        med["wall_min"] = decorrido_min
        if finalizado is not None:
            med["status"] = (finalizado.get("status") or {}).get("status_str")
            _processar_final(med, finalizado, workflow)
            return med
        if corta and thrash_acum >= thrash_min:
            _http(base_url, "/interrupt", "POST", {}, timeout=8)
            med["status"] = "interrompido"
            med["interrompido_motivo"] = "thrash"
            return med
        if corta and decorrido_min >= tempo_max_min:
            _http(base_url, "/interrupt", "POST", {}, timeout=8)
            med["status"] = "interrompido"
            med["interrompido_motivo"] = "tempo_max"
            return med
        time.sleep(poll_s)


# ───────────────────────── decisão 1-shot (MEDIR→MUDAR) ─────────────────────────

def _envelope_vazio():
    return {
        "skill": "h3-clipproj-fita",
        "decisao": "nao_verificado",
        "motivo": "entrada_invalida",
        "veredito_beco": "nao_verificado",
        "veredito_beco_motivo": "sem_medicao_live",
        "faltando": [],
        "pesos_ausentes": [],
        "rota": {},
        "orcamento_jev": None,
        "estimativas": {},
        "preflight": None,
        "medicao": None,
        "criterio": {
            "beco_cai": CRITERIO_BECO_CAI,
            "beco_estende": CRITERIO_BECO_ESTENDE,
            "tempo_max_min": TEMPO_MAX_MIN,
            "thrash_min": THRASH_MIN,
            "vram_limite_gib": VRAM_LIMITE_GIB,
            "fonte": FONTE_FALSIFICACAO,
        },
        "fonte_medicoes": _FONTE_MEDICOES,
    }


def _jev_projecao(orc):
    """Projeção PLANA do envelope do comfyui-jev (skill/veredito/motivo/
    medidas/pesos/avisos/faltando/invalidos) — os campos que a fita consome.
    O envelope COMPLETO continua sendo DELE (R2/R8): a fita não re-tipa o
    trabalho alheio, só o cita."""
    med = {}
    pesos = {}
    if isinstance(orc, dict):
        if isinstance(orc.get("medidas"), dict):
            for k, v in orc["medidas"].items():
                if v is None or (isinstance(v, (int, float))
                                 and not isinstance(v, bool)):
                    med[str(k)] = None if v is None else _san_num(v)
        if isinstance(orc.get("pesos"), dict):
            for k, v in orc["pesos"].items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    pesos[str(k)] = _san_num(v)
    return {
        "skill": str((orc or {}).get("skill") or "comfyui-jev"),
        "veredito": str((orc or {}).get("veredito") or "nao_cabe"),
        "motivo": str((orc or {}).get("motivo") or "sem_orcamento"),
        "medidas": med,
        "pesos": pesos,
        "avisos": [str(a) for a in ((orc or {}).get("avisos") or [])],
        "faltando": [str(a) for a in ((orc or {}).get("faltando") or [])],
        "invalidos": [str(a) for a in ((orc or {}).get("invalidos") or [])],
    }


def decidir(envelope, live=False, base_url=BASE_URL_PADRAO,
            poll_s=POLL_S_PADRAO, tempo_max_min=TEMPO_MAX_MIN,
            thrash_min=THRASH_MIN, ram_limite_mb=RAM_LIMITE_MB_PADRAO):
    """A FITA 1-shot: valida o envelope, mede pesos (stat), consulta o
    orçamento IMPORTADO de comfyui-jev, emite a decisão tipada e — só com
    --live — dispara, mede e veredita o beco. Fail-closed TOTAL: qualquer
    campo/estágio faltando => decisao negativa (nao_verificado|abortar),
    NUNCA exceção, NUNCA beco_cai sem medição real."""
    out = _envelope_vazio()
    # (1) envelope — montar_workflow é o validador (mesma regra do grafo)
    if not isinstance(envelope, dict):
        out["faltando"] = list(CAMPOS_OBRIGATORIOS)
        return out
    faltando = [c for c in CAMPOS_OBRIGATORIOS if envelope.get(c) is None]
    if faltando or montar_workflow(envelope) is None:
        out["faltando"] = faltando or list(CAMPOS_OBRIGATORIOS)
        return out
    variante = envelope["unet_variante"]
    vae_var = envelope["vae_variante"]
    spec = UNET_POR_VARIANTE[variante]
    # (2) pesos da rota EM DISCO (stat fresco; ausente => fail-closed)
    pesos = medir_pesos_em_disco()
    rota_arquivos = {"unet": spec["arquivo"], "text_encoder": TE_4B_HERETIC,
                     "projection": CLIPPROJ_V3_1,
                     "video_vae": VAE_POR_VARIANTE[vae_var],
                     "audio_vae": VAE_AUDIO_FP32}
    chaves = {"unet": spec["papel"],
              "text_encoder": "text_encoder_qwen3vl_4b_fp8",
              "projection": "clip_proj_mmh3_v3_1",
              "video_vae": "video_vae_%s" % vae_var,
              "audio_vae": "audio_vae_fp32"}
    ausentes = [rota_arquivos[p] for p in sorted(rota_arquivos)
                if pesos.get(chaves[p]) is None]
    if ausentes:
        out["motivo"] = "peso_ausente_em_disco"
        out["pesos_ausentes"] = ausentes
        return out
    out["rota"] = {p: _san_num(pesos[chaves[p]]) for p in sorted(rota_arquivos)}
    # (3) orçamento IMPORTADO de comfyui-jev (R2/R8 — nunca duplicado)
    jev = _importar_jev()
    if jev is None:
        out["motivo"] = "comfyui_jev_ausente"
        return out
    frames = int(_num(envelope["seconds"]) * _num(envelope["fps"])) + 1
    inventario = {
        "reserve_vram_mb": getattr(jev, "RESERVE_VRAM_MINIMO_MB", 2500),
        "pesos": {p: pesos[chaves[p]] for p in rota_arquivos},
        "width": int(_num(envelope["width"], minimo=1)),
        "height": int(_num(envelope["height"], minimo=1)),
        "frames": frames,
        "prompt_tokens": _tokens_estimados(envelope["prompt"]),
        "attn_heads": getattr(jev, "ATTN_HEADS_PADRAO", 32),
    }
    vr = _num(envelope.get("vram_total_mb_override"), minimo=1)
    inventario["vram_total_mb"] = (vr if vr is not None
                                   else getattr(jev, "VRAM_TOTAL_MB_PADRAO",
                                                VRAM_TOTAL_MB_PADRAO))
    try:
        orc = jev.orcamento(inventario)
    except Exception:
        orc = None
    if not isinstance(orc, dict):
        out["motivo"] = "comfyui_jev_ausente"
        return out
    out["orcamento_jev"] = _jev_projecao(orc)
    if orc.get("veredito") == "nao_cabe":
        out["decisao"] = "abortar"
        out["motivo"] = "orcamento_nao_cabe"
        return out
    out["estimativas"] = _estimativas(envelope, orc, frames)
    # (4) dry-run TERMINA AQUI: estimativa rotulada; o beco segue NÃO-VERIFICADO
    if not live:
        out["decisao"] = "rodavel"
        out["motivo"] = "ok_estimativa"
        return out
    # (5) preflight --live — a porta real (:8189, MORTA é a :8188; ss -ltnp
    # 2026-09-29), o boot canônico (5 flags), a fila e os pesos no VIVO
    pre = {"online": False, "base_url": base_url, "argv": [],
           "flags_faltando": [], "fila_running": 0, "pesos_invalidos": []}
    out["preflight"] = pre
    st, stats = _http(base_url, "/system_stats", timeout=8)
    if st != 200 or not isinstance(stats, dict) \
            or not isinstance(stats.get("system"), dict):
        out["decisao"] = "abortar"
        out["motivo"] = "server_offline"
        return out
    pre["online"] = True
    argv = stats["system"].get("argv")
    pre["argv"] = [str(a) for a in argv] if isinstance(argv, list) else []
    faltam = [f for f in FLAGS_CANONICAS if f not in pre["argv"]]
    if faltam:
        pre["flags_faltando"] = faltam
        out["decisao"] = "abortar"
        out["motivo"] = "boot_sem_args_canonicos"
        return out
    st, fila = _http(base_url, "/queue", timeout=8)
    running = 0
    if st == 200 and isinstance(fila, dict) \
            and isinstance(fila.get("queue_running"), list):
        running = len(fila["queue_running"])
    pre["fila_running"] = running
    if st != 200 or running > 0:
        out["decisao"] = "abortar"
        out["motivo"] = "fila_ocupada"
        return out
    val = _validar_pesos_no_servidor(base_url, rota_arquivos)
    pre["pesos_invalidos"] = list(val["invalidos"])
    if not val["ok"]:
        out["decisao"] = "abortar"
        out["motivo"] = "peso_fora_do_object_info"
        return out
    # (6) DISPARA, MEDE, CORTA e VEREDITA — 1-shot e acabou
    med = medir(base_url, montar_workflow(envelope), thrash_min=thrash_min,
                tempo_max_min=tempo_max_min, poll_s=poll_s,
                ram_limite_mb=ram_limite_mb, corta=True)
    out["medicao"] = med
    vb, vb_motivo = veredito_beco(med)
    out["veredito_beco"] = vb
    out["veredito_beco_motivo"] = vb_motivo
    if not med["rodou"]:
        out["decisao"] = "abortar"
        out["motivo"] = ("prompt_rejeitado"
                         if "rejeitado" in (med["erro_msg"] or "")
                         else "post_falhou")
    elif med["status"] == "success":
        out["decisao"] = "rodavel"
        out["motivo"] = "ok_medido_live"
    elif med["status"] == "interrompido":
        out["decisao"] = "abortar"
        out["motivo"] = "job_interrompido"
    else:
        out["decisao"] = "abortar"
        out["motivo"] = "job_erro"
    return out


# ─────────────────────────────── CLI (self-gated) ───────────────────────────────

_AQUI = os.path.dirname(os.path.realpath(__file__))
GBNF_COMPILER_PATH = os.path.join(_Root, "h3-cost-gate", "mecanica.py")
SCHEMA_PATH = os.path.join(_AQUI, "schema.gbnf")


def _importar_gbnf():
    """IMPORTA o mini-compilador GBNF de h3-cost-gate (R2/R8 — padrão da
    casa Forja #5; nunca duplica). Fail-closed com símbolo NOMEADO: módulo
    ausente/quebrado OU `compilar_grammar` renomeado (drift da fonte) =>
    None + motivo registrado em `_importar_gbnf.motivo`; o CLI devolve
    veredito nao_verificado — sem prova não há saída ungada."""
    cache = getattr(_importar_gbnf, "_cache", None)
    if cache is not None:
        return cache
    _importar_gbnf.motivo = ""
    try:
        spec = importlib.util.spec_from_file_location(
            "gbnf_compiler_casa", GBNF_COMPILER_PATH)
        if not spec or not spec.loader:
            _importar_gbnf.motivo = ("h3-cost-gate/mecanica.py sem spec/loader "
                                     "(arquivo movido?)")
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if not hasattr(mod, "compilar_grammar"):   # drift-gate de símbolo
            _importar_gbnf.motivo = ("símbolo `compilar_grammar` ausente em "
                                     "h3-cost-gate/mecanica.py (renomeado?)")
            return None
    except Exception as e:                          # noqa: BLE001
        _importar_gbnf.motivo = ("h3-cost-gate/mecanica.py quebrou ao carregar: "
                                 + type(e).__name__)
        return None
    _importar_gbnf._cache = mod
    return mod


def _sanitizar(valor):
    """Recursivo: garante números serializáveis sem notação exponencial
    (o number do GBNF não casa "1e-05")."""
    if isinstance(valor, dict):
        return {str(k): _sanitizar(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_sanitizar(v) for v in valor]
    return _san_num(valor)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="h3-clipproj-fita — 1-shot MEDIR->MUDAR da rota H3 "
                    "ClipProj+TE 4B (dry-run por padrão; --live dispara)")
    ap.add_argument("--live", action="store_true",
                    help="dispara o job no ComfyUI local, mede pico VRAM/"
                         "tempo/frames/thrash, corta no orçamento e veredita")
    ap.add_argument("--envelope",
                    help="arquivo JSON do envelope (default: rota padrão q3k)")
    ap.add_argument("--unet", choices=sorted(UNET_POR_VARIANTE),
                    help="sobrepõe unet_variante (q2k|q3k|nvfp4)")
    ap.add_argument("--steps", type=int, help="sobrepõe steps")
    ap.add_argument("--base-url", default=BASE_URL_PADRAO)
    ap.add_argument("--poll-s", type=float, default=POLL_S_PADRAO)
    args = ap.parse_args(argv)

    if args.envelope:
        try:
            with open(args.envelope, encoding="utf-8") as f:
                envelope = json.load(f)
        except (OSError, ValueError) as e:
            print("erro: envelope ilegível: %s" % e, file=sys.stderr)
            return 2
        if not isinstance(envelope, dict):
            print("erro: envelope não é objeto JSON", file=sys.stderr)
            return 2
    else:
        envelope = dict(ENVELOPE_PADRAO)
    if args.unet:
        envelope["unet_variante"] = args.unet
    if args.steps is not None:
        envelope["steps"] = args.steps

    out = decidir(envelope, live=args.live, base_url=args.base_url,
                  poll_s=args.poll_s)
    saida = json.dumps(_sanitizar(out), ensure_ascii=True)
    # self-check fail-closed (padrão Forja #5): a própria saída é gateada
    gbnf = _importar_gbnf()
    if gbnf is None:
        # Guarda fail-closed (F6/ressalva 2): compilador ausente, quebrado OU
        # `compilar_grammar` renomeado em h3-cost-gate => sem prova não há
        # saída ungada. O instrumento NÃO fica mudo nem crasheia: devolve
        # veredito nao_verificado NOMEANDO o símbolo esperado (drift visível).
        motivo_falha = getattr(_importar_gbnf, "motivo", "") or "motivo desconhecido"
        print("AVISO: compilador GBNF (h3-cost-gate) indisponível — %s; "
              "fail-closed: veredito nao_verificado" % motivo_falha,
              file=sys.stderr)
        out["decisao"] = "nao_verificado"
        out["motivo"] = "compilador_gbnf_indisponivel: %s" % motivo_falha
        print(json.dumps(_sanitizar(out), ensure_ascii=True))
        return 4
    try:
        with open(SCHEMA_PATH, encoding="utf-8") as f:
            gramatica = gbnf.compilar_grammar(f.read())
    except Exception as e:
        print("erro: schema.gbnf não compila: %s" % e, file=sys.stderr)
        return 3
    if gramatica.match(saida) is not True:
        print("erro: saída violou schema.gbnf — bug na fita, nada enviado "
              "ao consumidor", file=sys.stderr)
        return 3
    print(saida)
    return {"rodavel": 0, "abortar": 1, "nao_verificado": 4}.get(
        out.get("decisao"), 4)


if __name__ == "__main__":
    sys.exit(main())
