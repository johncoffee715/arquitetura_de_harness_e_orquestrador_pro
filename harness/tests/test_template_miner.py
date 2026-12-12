"""
TDD — template-miner (FORJA #3 / newsletter semanal, proposta 3)

O gap medido: o ComfyUI local (dir "ConfyUI" — typo histórico) tem o pacote
OFICIAL `comfyui_workflow_templates` (594 templates) instalado no venv, mas o
render da casa anda por script avulso — os templates oficiais nunca são
consultados contra o inventário de pesos (~190 GB em ~/pesos confyui).

O teste que importa não é "acha no caminho feliz", é cada forma de mentir:
  prefixo-de-nome  minimax_h3_ref2va_outro NÃO satisfaz ref2va_pruned
  case             QWEN3VL... satisfaz qwen3vl... (basename casefold, sem vazar)
  falha honesta    sem ComfyUI => ok=false com erro, nunca sucesso vazio
  query fantasma   "portal zdo" => ok=false, não inventa template
  asset de input   h3_frame_ref_1.png NÃO entra na lista de pesos
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

MEC = Path.home() / ".config/opencode/skills/template-miner/mecanica.py"
_spec = importlib.util.spec_from_file_location("template_miner", MEC)
tm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tm)


# ── fixture: mini-ComfyUI hermético ─────────────────────────────────────────
# Forma fiel ao real: venv com comfyui_workflow_templates_json/templates,
# extra_model_paths.yaml apontando pesos FORA da árvore do servidor.
TEMPLATE_MINIMAX = {
    "id": "video_minimax_h3_multiframe_reference",
    "nodes": [
        {"id": 119, "type": "VAELoader",
         "widgets_values": ["minimax_h3_video_vae_int8_convrot.safetensors"]},
        {"id": 120, "type": "VAELoader",
         "widgets_values": ["minimax_h3_audio_vae_fp32.safetensors"]},
        {"id": 127, "type": "UNETLoader",
         "widgets_values": ["minimax_h3_ref2va_pruned_int8_convrot.safetensors", "default"]},
        {"id": 128, "type": "CLIPLoader",
         "widgets_values": ["qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "minimax", "default"]},
        {"id": 145, "type": "LoraLoaderModelOnly",
         "widgets_values": ["minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors", 1.0]},
        {"id": 164, "type": "LoadImage",
         "widgets_values": ["h3_frame_ref_1.png", "image"]},
    ],
}

TEMPLATE_WAN = {
    "id": "video_wan22_ti2v",
    "nodes": [
        {"id": 1, "type": "UNETLoader",
         "widgets_values": ["wan2_2_t2v_bf16.safetensors", "default"]},
    ],
}


def monta_fixture(tmp_path: Path) -> Path:
    """Mini-ComfyUI com 1 template oficial, 3 pesos presentes e 3 armadilhas."""
    root = tmp_path / "ConfyUI"
    root.mkdir()
    (root / "folder_paths.py").write_text("# marker de raiz ComfyUI\n")  # validador

    # pesos FORA da árvore do servidor, como no real (~/pesos confyui)
    pesos = tmp_path / "pesos"
    for sub, nome, conteudo in [
        ("vae", "minimax_h3_video_vae_int8_convrot.safetensors", b"VAE-BYTES-123"),
        ("loras", "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors", b"LORA-BYTES"),
        # case armadilha: caixa alta no disco, minúscula no template
        ("clip", "QWEN3VL_32B_minimax_h3_nvfp4_awq.safetensors", b"CLIP-BYTES"),
        # prefixo armadilha: NÃO pode satisfazer o ref2va_pruned do template
        ("unet", "minimax_h3_ref2va_outro.safetensors", b"DECOY"),
    ]:
        (pesos / sub).mkdir(parents=True, exist_ok=True)
        (pesos / sub / nome).write_bytes(conteudo)

    (root / "extra_model_paths.yaml").write_text(
        "casa:\n"
        f"    vae: {pesos / 'vae'}\n"
        f"    loras: {pesos / 'loras'}\n"
        f"    clip: {pesos / 'clip'}\n"
        f"    unet: {pesos / 'unet'}\n"
    )

    # venv simulado com o pacote de templates oficiais
    tdir = (root / "venv-rocm57/lib/python3.11/site-packages/"
            "comfyui_workflow_templates_json/templates")
    tdir.mkdir(parents=True)
    (tdir / "video_minimax_h3_multiframe_reference.json").write_text(
        json.dumps(TEMPLATE_MINIMAX))
    (tdir / "video_wan22_ti2v.json").write_text(json.dumps(TEMPLATE_WAN))
    return root


# ── 1. descoberta do servidor ───────────────────────────────────────────────
def test_descobre_fixture_por_marker(tmp_path):
    monta_fixture(tmp_path)
    r = tm.descobre_comfyui(raiz_busca=tmp_path)
    assert r["ok"] is True
    assert r["escolhido"] == str(tmp_path / "ConfyUI")
    # o "como" documenta a estratégia — glob case-insensitive pegou ConfyUI
    assert r["candidatos"][0]["como"]


def test_rejeita_dir_sem_marker(tmp_path):
    # irmão sem folder_paths.py não é candidato — glob não basta, valida marker
    (tmp_path / "ConfyUI-veia").mkdir()  # nome parecido, sem marker
    r = tm.descobre_comfyui(raiz_busca=tmp_path)
    assert r["ok"] is False
    assert r["erro"]


# ── 2. inventário: arquivo→bytes→sha curto ─────────────────────────────────
def test_inventario_tabela_bytes_sha(tmp_path):
    root = monta_fixture(tmp_path)
    r = tm.inventario(comfyui_root=root)
    assert r["ok"] is True
    por_nome = {p["arquivo"]: p for p in r["pesos"]}
    vae = por_nome["minimax_h3_video_vae_int8_convrot.safetensors"]
    assert vae["bytes"] == len(b"VAE-BYTES-123")
    # sha curto = sha256 do conteúdo (arquivo pequeno) truncado em 8 hex
    assert vae["sha8"] == hashlib.sha256(b"VAE-BYTES-123").hexdigest()[:8]
    assert vae["categoria"] == "vae"
    assert vae["caminho"].startswith(str(tmp_path / "pesos"))


# ── 3+4. a query da newsletter: "minimax reference" ──────────────────────────
def test_query_minimax_reference_acha_template_e_faltantes(tmp_path):
    root = monta_fixture(tmp_path)
    r = tm.query("minimax reference", comfyui_root=root)
    assert r["ok"] is True, r.get("erro")
    assert r["template_id"] == "video_minimax_h3_multiframe_reference"
    # o JSON do template volta inteiro no veredito
    assert r["template"]["id"] == "video_minimax_h3_multiframe_reference"
    assert Path(r["template_path"]).is_file()
    # 5 pesos esperados; 3 presentes, 2 faltantes — exatamente estes:
    assert set(r["faltantes"]) == {
        "minimax_h3_audio_vae_fp32.safetensors",
        "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
    }
    presentes = {p["esperado"] for p in r["pesos"] if p["presente"]}
    assert presentes == {
        "minimax_h3_video_vae_int8_convrot.safetensors",
        "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",  # case match
        "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors",
    }


def test_prefixo_de_nome_nao_vaza(tmp_path):
    # minimax_h3_ref2va_outro.safetensors existe no disco e compartilha o
    # prefixo "minimax_h3_ref2va_" com o peso esperado — NÃO pode valer.
    root = monta_fixture(tmp_path)
    r = tm.query("minimax reference", comfyui_root=root)
    alvo = [p for p in r["pesos"]
            if p["esperado"] == "minimax_h3_ref2va_pruned_int8_convrot.safetensors"]
    assert len(alvo) == 1
    assert alvo[0]["presente"] is False
    assert alvo[0]["caminho"] is None


def test_png_de_input_nao_e_peso(tmp_path):
    root = monta_fixture(tmp_path)
    r = tm.query("minimax reference", comfyui_root=root)
    assert "h3_frame_ref_1.png" not in [p["esperado"] for p in r["pesos"]]


# ── 5. falha honesta ─────────────────────────────────────────────────────────
def test_sem_comfyui_falha_fechada(tmp_path):
    (tmp_path / "vazio").mkdir()
    r = tm.descobre_comfyui(raiz_busca=tmp_path / "vazio")
    assert r["ok"] is False
    assert r["erro"]  # erro preenchido, nunca sucesso omissivo


def test_query_sem_match_nao_inventa(tmp_path):
    root = monta_fixture(tmp_path)
    r = tm.query("portal zdo", comfyui_root=root)
    assert r["ok"] is False
    assert r["template_id"] is None
    assert "portal" in r["erro"].lower() or "template" in r["erro"].lower()


# ── 6. ranking: literal > alias; multi-token AND ──────────────────────────────
def test_query_wan_acerta_segundo_template(tmp_path):
    root = monta_fixture(tmp_path)
    r = tm.query("wan ti2v", comfyui_root=root)
    assert r["ok"] is True
    assert r["template_id"] == "video_wan22_ti2v"
    assert r["faltantes"] == ["wan2_2_t2v_bf16.safetensors"]


def test_token_parcial_nao_basta(tmp_path):
    # "minimax wan" — nenhum template tem os DOIS => falha honesta
    root = monta_fixture(tmp_path)
    r = tm.query("minimax wan", comfyui_root=root)
    assert r["ok"] is False
