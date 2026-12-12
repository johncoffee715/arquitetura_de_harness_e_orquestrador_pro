#!/usr/bin/env python3
"""
Registra no gabarito.json das 3 skills aprimoro-* as correcoes que a execucao
real provou — nao que a validacao estatica previa.

O GABARITO E A FONTE UNICA (R77): o motor le tudo de la. Entao correcao que
nao entra no gabarito nao corrige nada; entra no codigo e diverge do contrato.

POR QUE ISSO EXISTE: as 3 skills montaram grafo e validaram contra
/object_info — e os 3 grafos estavam sintaticamente certos e funcionalmente
mortos. Duas classes de defeito que assinatura NAO pega:

1. CONFIGURACAO QUE OOM-MATA (ClipProjLoader)
   device=cuda:0 + mode=resident punea 4,5 GB na VRAM. O H3 ja e
   cabe_com_offload por 1.019 MB, entao o encoder nao cabe. Medido:
     antes: usable 4548 MB, offload 2295 MB -> OOM em 83,61 s
     depois: usable 6395 MB, offload  328 MB -> render 242,78 s, mp4 de 3,04 s
   /object_info valida que 'cuda:0' e uma opcao VALIDA. Nao valida que ela
   funciona nesta card. Assinatura valida != configuracao que roda.

2. RESTRICAO DE ARQUIVO (LoadImage)
   ComfyUI 0.37 restringe LoadImage ao diretorio de input: path absoluto fora
   de input/ e rejeitado com prompt_outputs_failed_validation. /object_info
   so devolve a assinatura, entao a validacao estatica passa e o /prompt
   devolve 400. A primeira execucao do Wan morreu assim.

Idempotente: rodar de novo nao duplica nada.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

BASE = Path.home() / ".config/opencode/skills"
HOJE = date.today().isoformat()

# ── correcoes que valem para as 3 ─────────────────────────────────────────
COMUM = {
    "armadilha_validacao_estatica": {
        "premissa": "grafo que passa no /object_info roda",
        "falso": "verificar assinatura != verificar comportamento",
        "casos_medidos": [
            "ClipProjLoader device=cuda:0+mode=resident: assinatura valida, "
            "OOM em 83,61 s (util 4.548 MB, offload 2.295 MB)",
            "LoadImage com path absoluto: assinatura valida, /prompt devolve "
            "400 prompt_outputs_failed_validation (ComfyUI 0.37 restringe ao "
            "diretorio de input)",
        ],
        "regra": "so um POST /prompt com saida real marca um no como funcional. "
                 "Ate la, 'validado' significa 'assinatura compila'.",
    },
    "post_executado": {
        "metodo": "POST /prompt + poll de /history ate saida != {}",
        "executor": "harness/tooling/render-recipe.py",
        "por_que_precisa": "a skill monta o grafo e nao renderiza (por desenho "
                           "do executor: nao ocupar a GPU do agente pai). Sem "
                           "executor, 'provado' e afirmacao sem render.",
    },
}

# ── correcoes especificas ──────────────────────────────────────────────────
VIDEO = {
    "clipproj_device": "cpu",
    "clipproj_mode": "streaming",
    "clipproj_motivo": (
        "device=cuda:0 + mode=resident era o que a receita montava. Pune "
        "4.607 MB na VRAM; o H3 ja e cabe_com_offload por 1.019 MB, entao o "
        "encoder tem de sair. Medido em 2026-09-26: antes usable 4.548 MB / "
        "offload 2.295 MB / OOM em 83,61 s; depois usable 6.395 MB / offload "
        "328 MB / render de 242,78 s com mp4 de 3,04 s."
    ),
    "clipproj_medido": {
        "antes": {"usable_mb": 4548, "offload_mb": 2295, "resultado": "OOM 83.61 s"},
        "depois": {"usable_mb": 6395, "offload_mb": 328, "resultado": "sucesso 242.78 s, mp4 3.04 s"},
    },
    "loadimage_regra": {
        "usar": "apenas o NOME do arquivo, relativo ao diretorio de input",
        "proibido": "path absoluto",
        "motivo": "ComfyUI 0.37 restringe LoadImage ao input dir; path absoluto "
                  "e rejeitado no POST /prompt, e a restricao NAO aparece no "
                  "/object_info.",
        "receita_wan_mascote_i2v": "mascote-walk-16x9.png",
    },
    "vae_decode_tiled": {
        "quando": "VAE decode estourar a VRAM",
        "por_que_o_fallback_automatico_nao_serve": (
            "medido 2026-09-26 no Wan Q4_K_M: 'Ran out of memory when regular "
            "VAE decoding, retrying with tiled VAE decoding' e depois 0 bytes de "
            "log por 40 min — o fallback travou, nao completou."
        ),
        "regra": "VAE Decode (Tiled) EXPLICITO no grafo, nunca o automatico. "
                 "E o interrupt deixa thread girando a 799% de CPU que segura a "
                 "fila do prompt seguinte — reiniciar o ComfyUI e obrigatorio "
                 "depois de um interrupt.",
    },
    "fl2va_slot": {
        "valor": "None",
        "motivo": "o peso FL2VA existe e o slot aceita, mas o modo nao existe "
                  "no MiniMaxH3Easy desta instalacao (modos ao vivo: image / "
                  "reference / digital_human). Deixar o peso selecionado e "
                  "armadilha: parece valido e nao ha caminho ate ele.",
    },
    "status_mods_apos_execucao": {
        "minimax_h3_ref2va_pruned-Q2_K.gguf": "PROVADO por execucao real em 2026-09-26",
        "Wan2.2-TI2V-5B-Q4_K_M.gguf": "PARCIAL — 20/20 passos a 135,96 s/it (43,07 min) "
                                       "contra 9,76 s/it de referencia, e OOM no VAE "
                                       "decode. NAO substitui o fp16 ainda.",
        "wan2.2_ti2v_5B_fp16.safetensors": "PROVADO 2x (historico)",
        "minimax_h3_ref2va_pruned-Q3_K.gguf": "NAO_PROVADO",
    },
}

IMAGEM = {
    "unet_canonic": {
        "qwen-image-2.1-Q2_K.gguf": "canonico de ECONOMIA — detalhe 98,85% e contraste 33,2 "
                                     "no prompt 1; +1.956 MB de folga",
        "qwen-image-2.1-Q3_K_XL.gguf": "canonico de QUALIDADE — contraste 44,5 (prompt 2) e "
                                       "61,7 (prompt 3); vence 2 de 3 prompts",
    },
    "regra_seed": "mesma seed entre quantizacoes NAO e a mesma imagem: a quantizacao muda a "
                  "trajetoria de amostragem e o resultado e outro sorteio da distribuicao. "
                  "n >= 2 prompts para escolher, e comparar DENTRO da mesma execucao.",
    "patch_arquitetura": "ComfyUI-GGUF/loader.py: elif any(n.endswith('img_in.weight') ...) -> "
                         "arch_str='qwen_image'. Sem isso o GGUF nao carrega (e bare, kv=0, e o "
                         "detect_arch nao conhece a naming). Backup: loader.py.bak-pre-qwenarch-20260926.",
    "prompt_enhancer_sem_consumidor": {
        "peso": "qwen3.5_9b_qwen_image_2.1_pe_i2i.int8_convrot.safetensors",
        "situacao": "existe no disco, PromptExpander AUSENTE do /object_info — peso sem tomada",
        "regra": "nao declarar prompt expansion no grafo enquanto nao houver consumidor. "
                 "A skill recusa; isso e o comportamento correto.",
    },
    "status_mods_apos_execucao": {
        "cand-A-qwen21-Q2_K.gguf": "NAO_USADO — renomeado para o nome canonico",
        "cand-B-qwen21-Q2_K.gguf": "DESCARTADO — orelha derretida, pior das 4",
        "cand-C-qwen21-Q3_K_XL.gguf": "PROVADO 3x (3 prompts)",
        "qwen-image-2.1-Q4_K_M.gguf": "LIBERADO — papel de base cumprido",
    },
}

AUDIO = {
    "audio_depende_do_video": {
        "veredito": "recusa_escopo mantida",
        "por_que": "audio no H3 e CONDICIONAL ao video: o mesmo unet gera video E audio no "
                   "mesmo latent. Nao existe gerador de audio autonomo aqui.",
        "implicacao_da_correcao": "o ClipProjLoader device=cpu tambem vale aqui — a skill de "
                                  "audio herda o encoder do video, entao herda o mesmo OOM.",
    },
    "herda_de": "aprimoro-video (mesmo bundle h3, mesmo encoder, mesma correcao de device)",
}


def aplicar(skill: str, extra: dict) -> int:
    p = BASE / skill / "gabarito.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d.setdefault("correcoes_por_execucao", {})
    d["correcoes_por_execucao"]["data"] = HOJE
    d["correcoes_por_execucao"]["comum"] = COMUM
    d["correcoes_por_execucao"].update(extra)
    d["data"] = HOJE
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  {skill}: {len(d['correcoes_por_execucao'])} blocos de correcao registrados")
    return 0


def main() -> int:
    aplicar("aprimoro-video", {"video": VIDEO})
    aplicar("aprimoro-imagem", {"imagem": IMAGEM})
    aplicar("aprimoro-audio", {"audio": AUDIO})
    print("  gabaritos sao a FONTE UNICA (R77): o motor le tudo daqui, entao a "
          "correcao entrou no contrato, nao so no codigo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
