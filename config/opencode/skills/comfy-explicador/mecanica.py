#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""comfy-explicador - explica nodes e gargalos de um workflow ComfyUI (API-format)
contra o object_info VIVO, sem LLM e sem render (FORJA hefesto-mix 2026-10-02, C2).

GAP que fecha (triagem JEV 2026-10-02_mix-universal-triage-jev.md candidato 2):
o ComfyUI Agent oficial (beta, cloud-only) explica nodes/workflows e acha gargalo
(video youtube/RarmR8C9mr8), mas (a) ignora o botao "perguntar" e executa na
ambiguidade (L99-102), (b) demora 5-10 min por workflow (L1044-1050) e (c) e
cloud-only. A casa ja tem a fonte viva (comfy-truth: object_info :8189 + log =
unica verdade) - falta a camada explicadora DETERMINISTICA local.

Proveniencia S-ca [H-e]:
  - video youtube/RarmR8C9mr8 (raw/2026-10-02-mix-universal/RarmR8C9mr8.txt):
    L35-36 (explica node: classe + o que recebe), L843-851 (gargalo = estagio de
    video/sampling, "o video e 90% do tempo"), L862-866 (refinador LLM à toa no
    grafo: apagar o modelo agiliza), L883-896 (alavancas: steps 25->15/18,
    resolucao), L900-914 (frames/modelo mais leve/LoRA), L99-102 (agente oficial
    executou sem perguntar - gate de ambiguidade obrigatorio).
  - delta cerebro com IA/aprendizados/2026-10-02_yt-RarmR8C9mr8.md D1/D2/D3/D5.

Recursos por IMPORT (R2/R8 - NUNCA duplicados, importados ou citados):
  - compilador GBNF Thompson-NFA  <- skills/h3-cost-gate/mecanica.py (compilar_grammar)
  - object_info vivo              <- skills/comfy-truth/mecanica.py
    (_consultar_object_info_full: GET /object_info + GET /system_stats, read-only)

Contratos fixos (maleabilidade 0):
  - ZERO LLM: tudo deterministico; stdlib pura; <10s; READ-ONLY total
    (nenhum POST, nenhum /prompt, nenhum render).
  - Gate de ambiguidade OBRIGATORIO: no fora do object_info, campo faltando,
    link pendurado ou workflow ambiguo => item NAO_VERIFICADO, nunca inventado;
    envelope com campo ausente => veredito negativo (REJEITADO) sem excecao.
  - Saida: 1 linha JSON ASCII auto-gateada contra schema.gbnf (violacao => exit 3,
    nada de JSON solto no consumidor).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import tempfile
import threading
import unicodedata
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
_RAIZ_CANONICA = Path("{{WORKSPACE}}")                # R102
SKILLS_DIR_CANONICO = _RAIZ_CANONICA / "programas de apoio/opencode/config/opencode/skills"
ORCAMENTO_TOTAL_S = 9.0        # contrato <10s (2 GETs de ate 4s + parse local)
TIMEOUT_MAX_S = 4.0             # teto do timeout por GET (comfy-truth TIMEOUT_HTTP_S)

# =============================================================================
# 1. Dependencias R2 - importlib por arquivo (padrao ponte-delta/harness-doctor)
# =============================================================================
def _carregar_irmao(nome: str):
    """Carrega skills/{nome}/mecanica.py (R2: recurso unico global).
    Tenta: irmao do proprio dir (quando canonizada em skills/) e o dir canonico
    R102 (quando a skill vive em pending_review/). Nao achou => None (fail-closed)."""
    for raiz in (BASE.parent, SKILLS_DIR_CANONICO):
        alvo = raiz / nome / "mecanica.py"
        if alvo.is_file():
            try:
                spec = importlib.util.spec_from_file_location(
                    "comfy_explicador_dep_%s" % nome.replace("-", "_"), alvo)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod
            except Exception:                                       # noqa: BLE001
                return None
    return None


def _deps():
    comp = _carregar_irmao("h3-cost-gate")    # compilador GBNF (R2 unico global)
    truth = _carregar_irmao("comfy-truth")    # object_info vivo (R2, canon da casa)
    return comp, truth


# =============================================================================
# 2. Sanitizacao ASCII - a saida casa 100% com chars do schema.gbnf (sem \u)
# =============================================================================
def _ascii(texto) -> str:
    if not isinstance(texto, str):
        texto = str(texto)
    out = []
    for ch in unicodedata.normalize("NFKD", texto):
        if unicodedata.combining(ch):
            continue
        o = ord(ch)
        if 32 <= o <= 126:
            out.append(ch)
        elif o > 126:
            out.append("?")
        # o < 32 (controle): dropado - json.dumps escaparia como \uXXXX
    return "".join(out)


def _num(v):
    """Numero honesto ou None (bool NAO e numero aqui)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    return None


# =============================================================================
# 3. Papel por classe - tabela deterministica (video L35-36: classe + o que recebe)
#    ORDEM IMPORTA (LoraLoader contem "Loader"). Classe fora da tabela => "outro",
#    sem invencao - o que a tabela nao cobre fica explicito.
# =============================================================================
_REGRAS_PAPEL = [
    (re.compile(r"KSampler|SamplerCustom|MiniMaxH3Easy$|ImageToVideo$|TextToVideo$"), "amostragem"),
    (re.compile(r"^VAE"), "vae"),
    (re.compile(r"^CLIP"), "clip"),
    (re.compile(r"ModelAttentionBackend"), "atencao"),
    (re.compile(r"PromptExpander|RefinePrompt|PromptRefine"), "refinador"),
    (re.compile(r"Latent"), "latent"),
    (re.compile(r"LoraLoader|LoRA"), "lora"),
    (re.compile(r"^LoadImage|^LoadVideo|^ImageFrom"), "entrada"),
    (re.compile(r"Loader|ModelAdapter"), "carregador"),
    (re.compile(r"^Save|^Create|Output$"), "saida"),
    (re.compile(r"^Conditioning"), "condicionamento"),
]


def _papel(classe: str) -> str:
    for rx, papel in _REGRAS_PAPEL:
        if rx.search(classe):
            return papel
    return "outro"


# =============================================================================
# 4. Formato do workflow - API-format = dict plano id -> {class_type, inputs}
#    (ground truth da casa: workflows/comfyui/h3-hybrid-gguf-q2k.json).
#    UI-format (nodes: LISTA) => REJEITADO com dica de conversao.
# =============================================================================
def _detectar_formato(dados) -> str:
    if isinstance(dados, dict) and isinstance(dados.get("nodes"), list):
        return "ui"
    if isinstance(dados, dict):
        for v in dados.values():
            if isinstance(v, dict) and isinstance(v.get("class_type"), str) and v["class_type"]:
                return "api"
    return "nao_reconhecido"


def _entradas_ligadas_e_penduradas(entradas: dict, ids: set):
    ligadas, pendurados = [], set()
    for nome, valor in entradas.items():
        if isinstance(valor, list) and len(valor) == 2:
            ligadas.append(_ascii(nome))
            alvo = str(valor[0])
            if alvo not in ids:
                pendurados.add(_ascii(alvo))
    return ligadas, pendurados


def _no_saida(nid, valor, conjunto, ids: set) -> dict:
    """Um no do envelope. TODA razao de nao-verificacao vira nota (nunca inventada)."""
    classe, entradas, razoes = "", {}, []
    if not isinstance(valor, dict):
        razoes.append("valor do no nao e um objeto")
    else:
        ct = valor.get("class_type")
        if isinstance(ct, str) and ct:
            classe = ct
        else:
            razoes.append("campo class_type ausente ou invalido")
        ei = valor.get("inputs")
        if isinstance(ei, dict):
            entradas = ei
        else:
            razoes.append("campo inputs ausente ou invalido")
    ligadas, pendurados = ((), set())
    if entradas:
        ligadas, pendurados = _entradas_ligadas_e_penduradas(entradas, ids)
        if pendurados:
            razoes.append("links para id(s) inexistente(s): %s"
                          % ",".join(sorted(pendurados))[:60])
    if classe:
        if conjunto is None:
            razoes.append("object_info UNREACHABLE - classe nao verificavel")
        elif classe not in conjunto:
            razoes.append("classe fora do object_info vivo")
    return {
        "id": _ascii(str(nid)),
        "classe": _ascii(classe),
        "papel": _papel(classe) if classe else "",
        "entradas_ligadas": list(ligadas),
        "estado": "NAO_VERIFICADO" if razoes else "VERIFICADO",
        "nota": _ascii("; ".join(razoes)),
    }


# =============================================================================
# 5. Gargalos por classe - inferencia deterministica (NAO medição de runtime)
#    Fontes por sinal (citadas por linha, drift-gate no selftest):
#      steps 25->15/18 .... video RarmR8C9mr8 L883-888 ("o resultado nao muda
#                           quase nada") - alavanca confirmada 1:1 pelo agente
#                           oficial (delta D2) e pelo comfyui-jev.
#      frames .............. video L900-908 ("reduzir resolucao, reduzir duracao
#                           de video, reduzir steps ou modelo mais leve").
#      resolucao .......... video L888-896 + teto local H3 Q4_K_M 608x352-class
#                           (aprimoro-video E1-E5).
#      vae tiled .......... canon aprimoro-video: VAEDecodeTiled 256/32/32/8.
#      clip longo ........ comfyui-jev OOM 2 (atencao do TE quadratica em tokens).
#      atencao override .. comfyui-jev OOM 3 (atencao dense materializada,
#                           16,63 GiB medidos); h3-clipproj-fita: templates
#                           corrigidos vao SEM ModelAttentionBackend.
#      refinador LLM ..... video L862-866 ("apagar mesmo o modelo que carrega
#                           agiliza bastante") + aprimoro-imagem (PE 9471MB sem
#                           consumidor in-graph = recusado).
# =============================================================================
_LENTO_FRAMES = 60          # > 60 frames e estagio de video pesado
_GEOMETRIA_MIN_PX = 500_000  # ~0.5MP: 768x1024 do video entra; 832x480 canon Wan nao
_PROMPT_LONGO = 2_000        # chars no CLIPTextEncode


def _gargalos(nos_validos) -> list:
    """nos_validos: [(id, classe, entradas)] - apenas nos com class_type+inputs ok."""
    itens = []
    tem_frames_video = any(
        (_num(e.get(k)) or 0) > _LENTO_FRAMES
        for _, _, e in nos_validos for k in ("length", "num_frames", "frames"))
    for nid, classe, entradas in nos_validos:
        papel = _papel(classe)
        steps = _num(entradas.get("steps"))
        if papel == "amostragem" and steps is not None and steps >= 25:
            itens.append({"classe": "sampling", "alvo": _ascii(str(nid)),
                          "sinal": "steps_25_ou_mais",
                          "alavanca": "testar steps 15-18 (agente oficial: resultado quase nao muda - video RarmR8C9mr8 L883-888; alavanca comfyui-jev)"})
        if papel == "amostragem" and any(
                (_num(entradas.get(k)) or 0) > _LENTO_FRAMES
                for k in ("length", "num_frames", "frames")):
            itens.append({"classe": "sampling", "alvo": _ascii(str(nid)),
                          "sinal": "frames_60_ou_mais",
                          "alavanca": "reduzir duracao/frames antes de resolucao (video L900-908; alavancas comfyui-jev)"})
        w, h = _num(entradas.get("width")), _num(entradas.get("height"))
        if w and h and w * h >= _GEOMETRIA_MIN_PX:
            itens.append({"classe": "resolucao", "alvo": _ascii(str(nid)),
                          "sinal": "geometria_meio_megapixel_ou_mais",
                          "alavanca": "reduzir resolucao (video L888-896; teto local H3 Q4_K_M = 608x352-class - aprimoro-video)"})
        if classe.startswith("VAEDecode") and "Tiled" not in classe and tem_frames_video:
            itens.append({"classe": "vae", "alvo": _ascii(str(nid)),
                          "sinal": "vae_decode_sem_tiled_em_video",
                          "alavanca": "VAEDecodeTiled 256/32/32/8 (canon aprimoro-video no Wan 2.2 TI2V)"})
        if papel == "clip":
            if any(isinstance(v, str) and len(v) > _PROMPT_LONGO for v in entradas.values()):
                itens.append({"classe": "clip", "alvo": _ascii(str(nid)),
                              "sinal": "prompt_maior_2000_chars",
                              "alavanca": "atencao do text encoder e quadratica em tokens (comfyui-jev OOM 2)"})
        if classe == "ModelAttentionBackend":
            itens.append({"classe": "atencao", "alvo": _ascii(str(nid)),
                          "sinal": "backend_override_presente",
                          "alavanca": "override materializa atencao dense (comfyui-jev OOM 3: 16,63 GiB medidos); templates corrigidos vao SEM o no (h3-clipproj-fita)"})
        if papel == "refinador":
            itens.append({"classe": "refinador", "alvo": _ascii(str(nid)),
                          "sinal": "llm_de_refine_no_grafo",
                          "alavanca": "apagar o modelo carregado do refinador agiliza bastante (video L862-866; aprimoro-imagem: PE 9471MB sem consumidor in-graph = recusado)"})
    return itens


# =============================================================================
# 6. Analise - envelope tipado (ordem das chaves TRAVADA pelo schema.gbnf)
# =============================================================================
def analisar(caminho, url: str, timeout_s: float, truth) -> dict:
    parte, conjunto = truth._consultar_object_info_full(url, None, timeout_s)
    comfy = {"url": _ascii(url), "estado": parte["estado"],
             "ms": parte["ms"], "n_nodes_oi": parte["n_nodes"]}

    erro_leitura, dados = None, None
    try:
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        erro_leitura = _ascii(str(e))[:110]

    formato = "nao_reconhecido"
    nos_saida, gargalos = [], []
    if erro_leitura is None:
        formato = _detectar_formato(dados)

    if erro_leitura is None and formato == "api":
        ids = {str(k) for k in dados.keys()}
        nos_validos = []
        for nid, valor in dados.items():
            nos_saida.append(_no_saida(nid, valor, conjunto, ids))
            if (isinstance(valor, dict) and isinstance(valor.get("class_type"), str)
                    and valor["class_type"] and isinstance(valor.get("inputs"), dict)):
                nos_validos.append((nid, valor["class_type"], valor["inputs"]))
        gargalos = _gargalos(nos_validos)

    nao_verificados = sum(1 for n in nos_saida if n["estado"] == "NAO_VERIFICADO")
    n_nos = len(dados) if isinstance(dados, dict) else 0
    g = len(gargalos)

    if parte["estado"] != "VIVA":
        veredito = "REJEITADO"
        motivo = ("REJEITADO: object_info UNREACHABLE em %s - nenhuma classe e verificavel, "
                  "zero invencao (canon comfy-truth: object_info + log e a unica verdade); "
                  "%d no(s) listados todos NAO_VERIFICADO; gargalos por classe: %d (inferencia "
                  "do arquivo, NAO medicao)" % (comfy["url"], n_nos, g))
    elif erro_leitura is not None:
        veredito = "REJEITADO"
        motivo = "REJEITADO: arquivo ilegivel/JSON invalido: %s" % erro_leitura
    elif formato == "ui":
        veredito = "REJEITADO"
        motivo = ("REJEITADO: formato UI detectado (nodes: lista) - exportar API-format "
                  "(dict plano id->{class_type,inputs}); envelope com campo ausente => "
                  "veredito negativo sem excecao")
    elif formato != "api":
        veredito = "REJEITADO"
        motivo = ("REJEITADO: envelope nao reconhecido (nenhum no com class_type) - workflow "
                  "ambiguo, veredito negativo sem excecao (gate de ambiguidade; video "
                  "RarmR8C9mr8 L99-102: o agente oficial executou na ambiguidade sem perguntar)")
    elif nao_verificados:
        veredito = "COM_NAO_VERIFICADOS"
        motivo = ("%d de %d no(s) NAO_VERIFICADO (gate de ambiguidade: item nunca inventado - "
                  "o agente oficial executou na ambiguidade sem perguntar, video RarmR8C9mr8 "
                  "L99-102, delta D3); gargalos por classe: %d (inferencia, NAO medicao)"
                  % (nao_verificados, n_nos, g))
    else:
        veredito = "OK"
        motivo = ("%d no(s) explicados contra object_info vivo (VIVA, %s ms); 0 NAO_VERIFICADO; "
                  "gargalo(s) por classe: %d (inferencia deterministica por classe/parametro - "
                  "medicao real de runtime e do comfyui-jev no render)"
                  % (n_nos, comfy["ms"], g))

    return {
        "veredito": veredito,
        "comfyui": comfy,
        "workflow": {"path": _ascii(str(caminho)), "formato": formato, "n_nos": n_nos},
        "nos": nos_saida,
        "gargalos": gargalos,
        "nao_verificados": nao_verificados,
        "motivo": motivo,
    }


# =============================================================================
# 7. Selftest - TDD em FIXTURE /tmp/opencode (object_info fake via http.server
#    em porta efemera de 127.0.0.1; o ComfyUI real NUNCA e tocado nos testes).
# =============================================================================
_OI_FIXO = {
    "CheckpointLoaderSimple": {}, "CLIPTextEncode": {}, "EmptyLatentImage": {},
    "KSampler": {}, "VAEDecode": {}, "VAEDecodeTiled": {}, "VAELoader": {},
    "SaveImage": {}, "LoadImage": {}, "ModelAttentionBackend": {},
    "PromptExpander": {}, "MiniMaxH3Easy": {}, "UnetLoaderGGUF": {},
    "WanImageToVideo": {}, "CreateVideo": {},
}


class _Handler(BaseHTTPRequestHandler):
    metodos = []

    def do_GET(self):                                            # noqa: N802 (stdlib)
        _Handler.metodos.append(self.command)
        if self.path.startswith("/object_info"):
            corpo = json.dumps(_OI_FIXO).encode("utf-8")
        elif self.path.startswith("/system_stats"):
            corpo = json.dumps({"system": {"comfyui_version": "0.0.0-fixture",
                                           "argv": []}}).encode("utf-8")
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *args):                               # silencioso
        pass


def _selftest() -> int:
    comp, truth = _deps()
    if comp is None or truth is None:
        print("erro: dependencias R2 (h3-cost-gate, comfy-truth) indisponiveis - selftest abortado",
              file=sys.stderr)
        return 2
    grammar = comp.compilar_grammar((BASE / "schema.gbnf").read_text(encoding="utf-8"))

    raiz = Path(tempfile.mkdtemp(prefix="comfy-explicador-selftest-", dir="/tmp/opencode"))

    wf_ok = {
        "1": {"class_type": "CheckpointLoaderSimple",
              "inputs": {"ckpt_name": "flux.safetensors"}},
        "2": {"class_type": "CLIPTextEncode",
              "inputs": {"text": "influencer realista", "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "ruido", "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage",
              "inputs": {"width": 768, "height": 1024, "batch_size": 1}},
        "5": {"class_type": "KSampler",
              "inputs": {"model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                         "latent_image": ["4", 0], "steps": 25, "cfg": 6.0,
                         "sampler_name": "euler"}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0]}},
        "8": {"class_type": "NodeInventadoXYZ", "inputs": {"x": 1}},
        "9": {"class_type": "VAELoader", "inputs": {"vae_name": "a.safetensors",
                                                    "ref": ["77", 0]}},
    }
    wf_garg = dict(wf_ok)
    wf_garg["10"] = {"class_type": "WanImageToVideo",
                     "inputs": {"positive": ["2", 0], "length": 97, "width": 832,
                                "height": 480}}
    wf_garg["11"] = {"class_type": "ModelAttentionBackend",
                     "inputs": {"model": ["1", 0], "preset": "sdpa"}}
    wf_garg["12"] = {"class_type": "PromptExpander", "inputs": {"text": "expande"}}
    wf_garg["13"] = {"class_type": "CLIPTextEncode",
                     "inputs": {"text": "x" * 2501, "clip": ["1", 1]}}
    wf_limpo = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "m.safetensors"}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "gato", "clip": ["1", 1]}},
        "3": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 512}},
        "4": {"class_type": "KSampler",
              "inputs": {"model": ["1", 0], "positive": ["2", 0], "negative": ["2", 0],
                         "latent_image": ["3", 0], "steps": 15}},
        "5": {"class_type": "SaveImage", "inputs": {"images": ["4", 0]}},
    }
    casos = {
        "wf_ok.json": wf_ok,
        "wf_gargalos.json": wf_garg,
        "wf_limpo.json": wf_limpo,
        "wf_ui.json": {"last_node_id": 0, "nodes": [], "links": []},
        "wf_sem_class_type.json": {"a": {"inputs": {}}, "b": 2},
        "wf_invalido.json": "{ nao e json",
    }
    for nome, conteudo in casos.items():
        raiz.joinpath(nome).write_text(
            conteudo if isinstance(conteudo, str) else json.dumps(conteudo, indent=1),
            encoding="utf-8")

    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    porta = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url_fix = "http://127.0.0.1:%d" % porta

    checks = [0]

    def chk(cond, rotulo):
        checks[0] += 1
        if not cond:
            raise AssertionError(rotulo)

    try:
        # f1 - workflow com 2 problemas: veredito COM_NAO_VERIFICADOS, nada inventado
        d1 = analisar(raiz / "wf_ok.json", url_fix, 1.0, truth)
        chk(grammar.match(json.dumps(d1, ensure_ascii=True)), "f1: saida viola schema.gbnf")
        chk(d1["veredito"] == "COM_NAO_VERIFICADOS", "f1: veredito")
        chk(d1["comfyui"]["estado"] == "VIVA" and d1["workflow"]["formato"] == "api", "f1: estado")
        chk(d1["workflow"]["n_nos"] == 9 and d1["nao_verificados"] == 2, "f1: contagens")
        no5 = next(n for n in d1["nos"] if n["id"] == "5")
        chk(no5["estado"] == "VERIFICADO" and no5["papel"] == "amostragem", "f1: KSampler verificado")
        chk(no5["entradas_ligadas"] == ["model", "positive", "negative", "latent_image"],
            "f1: entradas ligadas (o que o no recebe)")
        no8 = next(n for n in d1["nos"] if n["id"] == "8")
        chk(no8["estado"] == "NAO_VERIFICADO"
            and "classe fora do object_info vivo" in no8["nota"], "f1: classe fora do OI")
        no9 = next(n for n in d1["nos"] if n["id"] == "9")
        chk(no9["estado"] == "NAO_VERIFICADO" and "inexistente(s): 77" in no9["nota"],
            "f1: link pendurado")
        sinais = {(g["classe"], g["sinal"]) for g in d1["gargalos"]}
        chk(("sampling", "steps_25_ou_mais") in sinais, "f1: gargalo steps (L883-888)")
        chk(("resolucao", "geometria_meio_megapixel_ou_mais") in sinais, "f1: gargalo geometria")
        chk(("vae", "vae_decode_sem_tiled_em_video") not in sinais,
            "f1: VAEDecode sem video longo NAO e gargalo contextual")
        # f2 - UNREACHABLE (porta fechada): fail-closed total, todos NAO_VERIFICADO
        d2 = analisar(raiz / "wf_ok.json", "http://127.0.0.1:1", 0.5, truth)
        chk(grammar.match(json.dumps(d2, ensure_ascii=True)), "f2: saida viola schema.gbnf")
        chk(d2["veredito"] == "REJEITADO" and d2["comfyui"]["estado"] == "UNREACHABLE",
            "f2: veredito UNREACHABLE")
        chk(d2["nao_verificados"] == 9, "f2: todos NAO_VERIFICADO")
        chk(all("UNREACHABLE" in n["nota"] for n in d2["nos"]), "f2: nota honesta por no")
        # f3 - formato UI: REJEITADO com dica de conversao
        d3 = analisar(raiz / "wf_ui.json", url_fix, 1.0, truth)
        chk(d3["veredito"] == "REJEITADO" and d3["workflow"]["formato"] == "ui", "f3: formato ui")
        chk("API-format" in d3["motivo"], "f3: dica de conversao")
        # f4 - envelope sem class_type: veredito negativo sem excecao
        d4 = analisar(raiz / "wf_sem_class_type.json", url_fix, 1.0, truth)
        chk(d4["veredito"] == "REJEITADO"
            and d4["workflow"]["formato"] == "nao_reconhecido", "f4: envelope ambiguo")
        # f5 - JSON invalido: REJEITADO
        d5 = analisar(raiz / "wf_invalido.json", url_fix, 1.0, truth)
        chk(d5["veredito"] == "REJEITADO" and d5["nos"] == [], "f5: json invalido")
        # f6 - bateria completa de gargalos por classe
        d6 = analisar(raiz / "wf_gargalos.json", url_fix, 1.0, truth)
        chk(grammar.match(json.dumps(d6, ensure_ascii=True)), "f6: saida viola schema.gbnf")
        sin6 = {(g["classe"], g["sinal"]) for g in d6["gargalos"]}
        chk(("sampling", "frames_60_ou_mais") in sin6, "f6: frames (L900-908)")
        chk(("vae", "vae_decode_sem_tiled_em_video") in sin6, "f6: vae sem tiled contextual")
        chk(("atencao", "backend_override_presente") in sin6, "f6: atencao (comfyui-jev OOM 3)")
        chk(("refinador", "llm_de_refine_no_grafo") in sin6, "f6: refinador (L862-866)")
        chk(("clip", "prompt_maior_2000_chars") in sin6, "f6: clip longo (comfyui-jev OOM 2)")
        # f7 - workflow limpo: veredito OK, zero gargalos
        d7 = analisar(raiz / "wf_limpo.json", url_fix, 1.0, truth)
        chk(d7["veredito"] == "OK" and d7["gargalos"] == [] and d7["nao_verificados"] == 0,
            "f7: workflow limpo")
        chk(grammar.match(json.dumps(d7, ensure_ascii=True)), "f7: saida viola schema.gbnf")
        # f8 - determinismo: 2 rodadas iguais (exceto ms de rede)
        da = analisar(raiz / "wf_ok.json", url_fix, 1.0, truth)
        db = analisar(raiz / "wf_ok.json", url_fix, 1.0, truth)
        da["comfyui"]["ms"] = db["comfyui"]["ms"] = 0
        chk(json.dumps(da, sort_keys=True) == json.dumps(db, sort_keys=True),
            "f8: saida nao deterministica")
        # f9 - read-only no HTTP: so GET (contrato: nada de POST/render)
        chk(_Handler.metodos and all(m == "GET" for m in _Handler.metodos),
            "f9: handler recebeu algo alem de GET")
    except AssertionError as e:
        print("selftest VERMELHO: %s" % e, file=sys.stderr)
        return 1
    finally:
        srv.shutdown()

    print("selftest VERDE: %d checks, 8 casos, fixtures em %s (ComfyUI real NUNCA tocado)"
          % (checks[0], raiz))
    return 0


# =============================================================================
# 8. CLI - saida 1 linha JSON auto-gateada (exit 3 se violar o proprio schema)
# =============================================================================
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="comfy-explicador/mecanica.py",
        description=("Explica nodes e gargalos de workflow ComfyUI (API-format) contra o "
                     "object_info vivo - zero LLM, read-only, gate de ambiguidade "
                     "(item NAO_VERIFICADO nunca inventado)."))
    ap.add_argument("--workflow", help="arquivo JSON do workflow em API-format "
                                       "(dict plano id->{class_type,inputs})")
    ap.add_argument("--url", default=None,
                    help="URL base do ComfyUI (default: canon comfy-truth http://127.0.0.1:8189)")
    ap.add_argument("--timeout", type=float, default=None,
                    help="timeout HTTP por GET em s (default/ teto: 4.0 do comfy-truth)")
    ap.add_argument("--selftest", action="store_true",
                    help="TDD em fixture /tmp/opencode (object_info fake; ComfyUI real "
                         "nunca e tocado nos testes)")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()
    if not args.workflow:
        ap.error("--workflow e obrigatorio (ou use --selftest)")   # exit 2

    comp, truth = _deps()
    if truth is None:
        print("erro: dependencia R2 ausente: comfy-truth/mecanica.py (object_info vivo) - "
              "nada verificado, saida NAO emitida", file=sys.stderr)
        return 2
    if comp is None:
        print("erro: compilador GBNF (h3-cost-gate) indisponivel - saida NAO emitida (exit 3)",
              file=sys.stderr)
        return 3

    url = args.url or truth.URL_PADRAO
    timeout = max(0.1, min(args.timeout if args.timeout is not None
                           else truth.TIMEOUT_HTTP_S, TIMEOUT_MAX_S))

    dec = analisar(args.workflow, url, timeout, truth)

    saida = json.dumps(dec, ensure_ascii=True)   # ASCII puro: chars do gbnf nao tem \u
    try:
        grammar = comp.compilar_grammar((BASE / "schema.gbnf").read_text(encoding="utf-8"))
    except Exception as e:                                        # noqa: BLE001
        print("erro: schema.gbnf nao compilavel (%s) - bug na skill" % e, file=sys.stderr)
        return 3
    if not grammar.match(saida):  # fail-closed: a saida do explicador tb e gateada
        print("erro: saida violou schema.gbnf - bug na skill, nada enviado ao consumidor",
              file=sys.stderr)
        return 3
    print(saida)
    return 0 if dec["veredito"] == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
