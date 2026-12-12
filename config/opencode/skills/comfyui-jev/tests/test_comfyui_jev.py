#!/usr/bin/env python3
"""
test_comfyui_jev.py — comfyui-jev: testes de COMPORTAMENTO (TDD write-first).

Contrato da forja (2026-09-26) — números MEDIDOS, não derivados aqui:
  1. orçamento real do H3 (20120 MB de pesos, util 13868) -> cabe_com_offload,
     deficit 6252;
  2. o mesmo orçamento com reserve 0 -> MESMO deficit + aviso de que o reserve
     é intocável (o mesmo GPU dirige o monitor KDE);
  3. atenção do text encoder é quadrática: tokens 2x -> bytes 4x
     (fórmula tokens² × heads × 2);
  4. entrada faltando/inválida -> nao_cabe, NUNCA exceção (fail-closed);
  5. malha JEV offline -> mesmo veredito (fail-closed absoluto; o render nunca
     é bloqueado por causa da malha).

Auto-refutação (R41): alavancas por ordem de custo com bytes poupados,
gates físicos (offload > RAM, ativação > util, atenção > util), pressão
monotônica, registro dos 4 templates em sombra no templates.json canônico,
malha VIVA (fake) que responde "alto risco" e AINDA ASSIM não muda o
veredito, wiring no cliente canônico jev-mesh/tooling/jev_client.py.

Uso: python3 tests/test_comfyui_jev.py -v
"""
import http.server
import json
import os
import subprocess
import sys
import threading
import unittest

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SKILL_ROOT)

import mecanica  # noqa: E402  (tdd: vermelho até mecanica.py existir verde)

JEV_MORTO = "http://127.0.0.1:1/v1/decisions"  # porta 1: nada escuta, nunca


def inventario_h3(**override):
    """O inventário MEDIDO do workflow H3 que OOM-ou duas vezes (2026-09-26)."""
    inv = {
        "vram_total_mb": 16368,        # medido no log do ComfyUI 0.37.0
        "reserve_vram_mb": 2500,       # --reserve-vram 2.5 (obrigatório: display KDE)
        "pesos": {
            "unet_minimax_h3_ref2va_pruned_w4a8": 11226,  # medido em disco
            "text_encoder_qwen3vl_4b_fp8": 5000,
            "video_vae_h3_int8_convrot": 3025,
            "audio_vae_h3_fp32": 578,
            "clip_proj_mmh3_4b_celeb_mlp": 291,
        },
        "width": 960, "height": 544, "frames": 170,   # geometria do OOM 1
        # back-solved do OOM 2: tokens²×32×2 ≈ 3,57 GiB medidos (heads PRESSUPOSTO)
        "prompt_tokens": 7742,
    }
    inv.update(override)
    return inv


def inventario_leve(**override):
    inv = {
        "vram_total_mb": 16368,
        "reserve_vram_mb": 2500,
        "pesos": {"sd15_fp16": 2000},
        "width": 512, "height": 512, "frames": 24,
        "prompt_tokens": 100,
    }
    inv.update(override)
    return inv


# ─────────────────────────────────────────────────────────── 1. caso real ──
class TestOrcamentoReal(unittest.TestCase):
    def test_cabe_com_offload_deficit_6252(self):
        out = mecanica.orcamento(inventario_h3())
        self.assertEqual(out["veredito"], "cabe_com_offload")
        self.assertEqual(round(out["medidas"]["pesos_mb"], 2), 20120.0)
        self.assertEqual(round(out["medidas"]["util_mb"], 2), 13868.0)
        self.assertEqual(round(out["medidas"]["deficit_mb"], 2), 6252.0)

    def test_as_duas_causas_separadas_no_envelope(self):
        out = mecanica.orcamento(inventario_h3())
        # OOM 1: ativação de amostragem (linear em px·frames), ESTIMATIVA
        ativ = out["medidas"]["ativacao_amostragem_mb"]
        self.assertAlmostEqual(ativ * 1e6 / 1024 ** 3, 1.38, delta=0.03)
        # OOM 2: atenção do encoder (quadrática em tokens), fórmula exata
        aten = out["medidas"]["atencao_encoder_mb"]
        self.assertAlmostEqual(aten * 1e6 / 1024 ** 3, 3.57, delta=0.03)
        # e são registradas como coisas DIFERENTES, não um pico único
        self.assertNotAlmostEqual(ativ, aten, delta=100.0)

    def test_estimativa_marcada_como_estimativa(self):
        out = mecanica.orcamento(inventario_h3())
        marcas = json.dumps(out["estimativas"], ensure_ascii=False).lower()
        self.assertIn("estimativa", marcas)
        self.assertIn("recalibr", marcas)  # re-calibração exigida
        self.assertIn("pressuposto", marcas)  # heads=32 não foi medido


# ─────────────────────────────────── 2. reserve é intocável por baixo ──────
class TestReserveIntocavel(unittest.TestCase):
    def test_reserve_zero_mesmo_deficit_com_aviso(self):
        out = mecanica.orcamento(inventario_h3(reserve_vram_mb=0))
        self.assertEqual(out["veredito"], "cabe_com_offload")
        self.assertEqual(round(out["medidas"]["deficit_mb"], 2), 6252.0)
        self.assertEqual(out["medidas"]["reserve_efetivo_mb"], 2500)
        self.assertTrue(any("intocável" in a for a in out["avisos"]),
                        msg=f"sem aviso de reserve intocável: {out['avisos']}")

    def test_reserve_acima_do_minimo_respeitado(self):
        out = mecanica.orcamento(inventario_h3(reserve_vram_mb=4000))
        self.assertEqual(out["medidas"]["reserve_efetivo_mb"], 4000)
        self.assertEqual(round(out["medidas"]["util_mb"], 2), 12368.0)
        self.assertEqual(round(out["medidas"]["deficit_mb"], 2), 7752.0)


# ───────────────────────────────── 3. atenção quadrática (OOM 2) ───────────
class TestAtencaoQuadratica(unittest.TestCase):
    def test_formula_exata_tokens2_heads_2bytes(self):
        self.assertAlmostEqual(mecanica.atencao_encoder_mb(1000, 32),
                               1000 ** 2 * 32 * 2 / 1e6, places=9)
        self.assertAlmostEqual(mecanica.atencao_encoder_mb(7742, 32),
                               7742 ** 2 * 32 * 2 / 1e6, places=9)

    def test_2x_tokens_4x_bytes(self):
        a1 = mecanica.atencao_encoder_mb(1000, 32)
        a2 = mecanica.atencao_encoder_mb(2000, 32)
        self.assertAlmostEqual(a2, 4 * a1, places=9)

    def test_2x_prompt_no_inventario_quadruplica(self):
        base = mecanica.orcamento(inventario_h3())["medidas"]["atencao_encoder_mb"]
        dobro = mecanica.orcamento(inventario_h3(prompt_tokens=7742 * 2))
        self.assertAlmostEqual(dobro["medidas"]["atencao_encoder_mb"],
                               4 * base, places=6)


# ──────────────────────── 4. fail-closed: nunca exceção (OOM-proof) ────────
class TestFailClosedEntrada(unittest.TestCase):
    def test_none(self):
        out = mecanica.orcamento(None)
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["motivo"], "entrada_incompleta")

    def test_vazio_e_tipos_errados(self):
        for ruim in ({}, [], "x", 42, {"vram_total_mb": None}):
            out = mecanica.orcamento(ruim)
            self.assertEqual(out["veredito"], "nao_cabe")
            self.assertIn(out["motivo"], ("entrada_incompleta", "entrada_invalida"))

    def test_campo_obrigatorio_faltando(self):
        for campo in ("vram_total_mb", "reserve_vram_mb", "pesos",
                      "width", "height", "frames"):
            inv = inventario_h3()
            del inv[campo]
            out = mecanica.orcamento(inv)
            self.assertEqual(out["veredito"], "nao_cabe", msg=campo)
            self.assertEqual(out["motivo"], "entrada_incompleta", msg=campo)
            self.assertIn(campo, out.get("faltando", []))

    def test_valores_invalidos(self):
        casos = [
            inventario_h3(vram_total_mb="16368"),      # string não é número
            inventario_h3(frames=True),                # bool não é número
            inventario_h3(frames=0),                   # zero frames
            inventario_h3(width=-960),                 # negativo
            inventario_h3(pesos={}),                   # inventário vazio
            inventario_h3(pesos={"unet": "11 GB"}),    # valor não numérico
            inventario_h3(pesos={"unet": -1}),         # peso negativo
            inventario_h3(prompt_tokens=-5),           # tokens negativos
            inventario_h3(attn_heads=0),               # heads zero
        ]
        for inv in casos:
            out = mecanica.orcamento(inv)
            self.assertEqual(out["veredito"], "nao_cabe", msg=json.dumps(inv))
            self.assertIn(out["motivo"], ("entrada_incompleta", "entrada_invalida"))

    def test_reserve_maior_que_vram(self):
        out = mecanica.orcamento(inventario_h3(reserve_vram_mb=16368))
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["motivo"], "util_nao_positiva")


# ─────────────────────────────── 5. malha morta = mesmo veredito ────────────
class TestMalhaFailClosed(unittest.TestCase):
    def test_malha_morta_nao_muda_nada(self):
        sem = mecanica.avaliar(inventario_h3(), sem_jev=True)
        morto = mecanica.avaliar(inventario_h3(), jev_url=JEV_MORTO,
                                 registrar_sombra=False)
        self.assertEqual(sem["orcamento"]["veredito"], "cabe_com_offload")
        self.assertEqual(morto["orcamento"]["veredito"], sem["orcamento"]["veredito"])
        self.assertEqual(morto["orcamento"]["medidas"]["deficit_mb"],
                         sem["orcamento"]["medidas"]["deficit_mb"])
        self.assertEqual(morto["jev"]["backend"], "offline")
        self.assertFalse(morto["jev"]["aplicado"])  # sombra nunca decide

    def test_render_nunca_bloqueado_pela_malha(self):
        # mesmo veredito em todos os modos — a malha é consultiva, não gate
        vereditos = set()
        for kwargs in ({"sem_jev": True},
                       {"jev_url": JEV_MORTO, "registrar_sombra": False}):
            vereditos.add(mecanica.avaliar(inventario_h3(), **kwargs)
                          ["orcamento"]["veredito"])
        self.assertEqual(vereditos, {"cabe_com_offload"})


# ───────────────────── 6. gates físicos: quando é nao_cabe de verdade ───────
class TestGatesFisicos(unittest.TestCase):
    def test_offload_nao_cabe_na_ram(self):
        out = mecanica.orcamento(inventario_h3(ram_disponivel_mb=1000))
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["motivo"], "offload_nao_cabe_na_ram")

    def test_ativacao_excede_vram_util(self):
        # 960×544×6000f = 35x a geometria que OOM-ou: impossível até com
        # TODOS os pesos offloaded
        out = mecanica.orcamento(inventario_h3(frames=6000))
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["motivo"], "ativacao_amostragem_excede_vram")

    def test_atencao_excede_vram_util(self):
        # tokens²×heads×2: prompt gigante -> matriz maior que a VRAM útil toda
        out = mecanica.orcamento(inventario_h3(prompt_tokens=50000))
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["motivo"], "atencao_encoder_excede_vram")

    def test_caso_leve_cabe_sem_offload(self):
        out = mecanica.orcamento(inventario_leve())
        self.assertEqual(out["veredito"], "cabe")
        self.assertEqual(round(out["medidas"]["deficit_mb"], 2), 0.0)


# ─────────────────────────────────── 7. pressão monotônica (0–100) ─────────
class TestPressao(unittest.TestCase):
    def test_real_satura_leve_nao(self):
        real = mecanica.orcamento(inventario_h3())["pressao_0_100"]
        leve = mecanica.orcamento(inventario_leve())["pressao_0_100"]
        self.assertEqual(real, 100)  # o caso real BATEU no teto (medido: 2 OOMs)
        self.assertLess(leve, 100)
        self.assertGreater(real, leve)


# ──────────────────────────── 8. alavancas por ORDEM DE CUSTO ──────────────
class TestAlavancas(unittest.TestCase):
    def setUp(self):
        self.orc = mecanica.orcamento(inventario_h3())
        self.lv = mecanica.alavancas(self.orc)

    def test_ordem_fixa_por_custo_de_qualidade(self):
        self.assertEqual([l["alavanca"] for l in self.lv], [
            "use_split_cross_attention",   # custo 0, já ativo
            "baixar_frames",               # mais pesa na ativação, vídeo curto dói menos
            "baixar_resolucao",            # passo múltiplo de 16 (patch alignment)
            "encurtar_prompt",             # só se o gargalo for o encoder
            "trocar_unet_gguf_q2_k",       # último recurso, exige outro workflow
        ])
        self.assertEqual([l["ordem"] for l in self.lv], [1, 2, 3, 4, 5])

    def test_bytes_poupados_por_alavanca_no_caso_real(self):
        orc, (l1, l2, l3, l4, l5) = self.orc, self.lv
        ativ = orc["medidas"]["ativacao_amostragem_mb"]
        aten = orc["medidas"]["atencao_encoder_mb"]
        # 1: split já ativo — o teto que evita é a matriz da atenção
        self.assertTrue(l1["aplicavel"])
        self.assertAlmostEqual(l1["bytes_poupados_mb"], aten, places=2)
        # 2: frames 170 -> 128 (75%): ativação linear em frames
        self.assertTrue(l2["aplicavel"])
        self.assertEqual(l2["alvo"]["frames"], 128)
        self.assertAlmostEqual(l2["bytes_poupados_mb"],
                               ativ * (1 - 128 / 170), places=2)
        self.assertGreater(l2["bytes_por_frame_mb"], 0)
        # 3: resolução em passo de 16: 960->864, 544->480
        self.assertTrue(l3["aplicavel"])
        self.assertEqual((l3["alvo"]["width"], l3["alvo"]["height"]), (864, 480))
        self.assertEqual(l3["alvo"]["width"] % 16, 0)
        self.assertEqual(l3["alvo"]["height"] % 16, 0)
        self.assertAlmostEqual(l3["bytes_poupados_mb"],
                               ativ * (1 - 864 * 480 / (960 * 544)), places=2)
        # 4: no caso real o gargalo É o encoder (atencao > ativacao)
        self.assertTrue(l4["aplicavel"])
        self.assertAlmostEqual(l4["bytes_poupados_mb"], aten * 0.75, places=2)
        self.assertEqual(l4["alvo"]["prompt_tokens"], 7742 // 2)
        # 5: unet w4a8 11226 -> GGUF Q2_K 6400 = 4826 MB
        self.assertTrue(l5["aplicavel"])
        self.assertEqual(round(l5["bytes_poupados_mb"], 2), 4826.0)
        self.assertIn("último recurso", l5["detalhe"])

    def test_prompt_lever_so_quando_encoder_e_o_gargalo(self):
        # gargalo na AMOSTRAGEM (ativação >> atenção): encurtar prompt não serve
        orc = mecanica.orcamento(inventario_h3(prompt_tokens=100))
        l4 = [l for l in mecanica.alavancas(orc) if l["ordem"] == 4][0]
        self.assertFalse(l4["aplicavel"])

    def test_sem_unet_gguf_nao_aplicavel(self):
        orc = mecanica.orcamento(inventario_leve())  # pesos sem "unet"
        l5 = [l for l in mecanica.alavancas(orc) if l["ordem"] == 5][0]
        self.assertFalse(l5["aplicavel"])

    def test_resolucao_ja_minima_nao_aplicavel(self):
        orc = mecanica.orcamento(inventario_leve(width=16, height=16))
        l3 = [l for l in mecanica.alavancas(orc) if l["ordem"] == 3][0]
        self.assertFalse(l3["aplicavel"])

    def test_alavancas_em_orcamento_fail_closed_nao_estoura(self):
        lv = mecanica.alavancas(mecanica.orcamento({}))
        self.assertEqual(len(lv), 5)


# ─────────────── 9. wiring: cliente canônico + templates em sombra ─────────
class TestWiringJeV(unittest.TestCase):
    def test_cliente_canonico_do_jev_mesh(self):
        mod = mecanica._carregar_jev_client()
        real = os.path.realpath(mod.__file__)
        self.assertIn(os.path.join("jev-mesh", "tooling", "jev_client.py"), real)
        self.assertTrue(hasattr(mod, "decide"))
        self.assertTrue(hasattr(mod, "JevOfflineError"))

    def test_4_templates_registrados_em_sombra(self):
        with open(mecanica.TEMPLATES_PATH, encoding="utf-8") as f:
            tpl = json.load(f)
        mod = mecanica._carregar_jev_client()
        for nome in ("comfyui.oom_risco", "comfyui.alavanca",
                     "comfyui.offload_viavel", "comfyui.prompt_curto"):
            self.assertIn(nome, tpl, msg=nome)
            self.assertEqual(tpl[nome]["status"], "sombra", msg=nome)
            self.assertTrue(mod.validate_questions(tpl[nome]["questions"]),
                            msg=f"questions de {nome} inválidas")

    def test_validados_preservados(self):
        with open(mecanica.TEMPLATES_PATH, encoding="utf-8") as f:
            tpl = json.load(f)
        self.assertEqual(tpl["watchdog.urgency"]["status"], "validado")
        self.assertEqual(tpl["secretario.enrich"]["status"], "validado")

    def test_estado_jev_e_resumo_numerico_compacto(self):
        estado = mecanica.estado_jev(mecanica.orcamento(inventario_h3()))
        for chave in ("util_mb", "pesos_mb", "deficit_mb", "tokens",
                      "frames", "px"):
            self.assertIn(chave, estado)
        for valor in estado.values():  # SÓ números: nada de workflow/prompt
            self.assertIsInstance(valor, (int, float))
        self.assertLess(len(json.dumps(estado)), 400)  # barato e auditável


# ─────────────── 10. malha VIVA dizendo "alto" NÃO muda o veredito ─────────
class TestMalhaVivaNaoGateia(unittest.TestCase):
    def test_fake_mesh_alto_risco_veredito_intacto(self):
        class _FakeMesh(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                n = int(self.headers.get("Content-Length", 0))
                self.rfile.read(n)
                corpo = json.dumps({
                    "results": {
                        "risco": {"value": "alto", "probability": 1.0},
                        "alavanca": {"value": True, "probability": 1.0},
                        "offload_viavel": {"value": False, "probability": 1.0},
                        "prompt_curto": {"value": True, "probability": 1.0},
                    },
                    "latency_ms": 3.0, "backend": "fake-mesh", "model": "stub",
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def log_message(self, *args):
                pass

        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeMesh)
        url = f"http://127.0.0.1:{httpd.server_address[1]}/v1/decisions"
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            out = mecanica.avaliar(inventario_h3(), jev_url=url,
                                   registrar_sombra=False)
            self.assertEqual(out["orcamento"]["veredito"], "cabe_com_offload")
            self.assertEqual(out["jev"]["backend"], "fake-mesh")
            self.assertFalse(out["jev"]["aplicado"])  # sombra: nunca decide
            for lamina in out["jev"]["laminas"].values():
                self.assertIsNone(lamina["decisao"])
        finally:
            httpd.shutdown()
            httpd.server_close()


# ─────────────────────────────────── 11. CLI de verdade ────────────────────
class TestCLI(unittest.TestCase):
    def test_caso_real_no_stdout(self):
        r = subprocess.run(
            [sys.executable, os.path.join(SKILL_ROOT, "mecanica.py"), "--sem-jev"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, msg=r.stderr)
        envelope = json.loads(r.stdout)
        self.assertEqual(envelope["orcamento"]["veredito"], "cabe_com_offload")
        self.assertEqual(round(envelope["orcamento"]["medidas"]["deficit_mb"], 2),
                         6252.0)

    def test_selftest_embutido(self):
        r = subprocess.run(
            [sys.executable, os.path.join(SKILL_ROOT, "mecanica.py"), "--selftest"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("SELFTEST OK", r.stdout)


# ───────────── 12. OOM 3 — atenção dense do unet materializada (2026-09-26) ──
# Os 2 OOMs MEDIDOS hoje (comfyui_8189.log:2299 e :4678): nó
# ModelAttentionBackend no grafo => override vence o global
# (attention.py:217-223 antes de :233) => pytorch/sdpa materializa a matriz
# b·h·i·i em fp32: i=8929 -> 16,6323 GiB; i=8570 -> 15,3218 GiB.
class TestOOM3AtencaoUnetMaterializada(unittest.TestCase):
    def test_ponto_medido_8929(self):
        gib = mecanica.atencao_unet_dense_mb(8929, 56, 4) * 1e6 / 1024 ** 3
        self.assertAlmostEqual(gib, 16.6323, delta=1e-3)

    def test_ponto_medido_8570(self):
        gib = mecanica.atencao_unet_dense_mb(8570, 56, 4) * 1e6 / 1024 ** 3
        self.assertAlmostEqual(gib, 15.3218, delta=1e-3)

    def test_bf16_e_metade_dos_bytes_do_fp32(self):
        fp32 = mecanica.atencao_unet_dense_mb(8929, 56, 4)
        bf16 = mecanica.atencao_unet_dense_mb(8929, 56, 2)
        self.assertAlmostEqual(bf16, fp32 / 2, places=6)

    def test_lei_i_video_mais_2x_ref_mais_text(self):
        # composição ARBITRÁRIA que soma o i MEDIDO (a lei é v + 2r + t);
        # o dobro pesa na REF, não no vídeo/texto
        self.assertEqual(mecanica.tokens_attn_i(5888, 1024, 993), 8929)
        self.assertAlmostEqual(
            mecanica.atencao_unet_dense_mb(mecanica.tokens_attn_i(5888, 1024, 993), 56, 4),
            mecanica.atencao_unet_dense_mb(8929, 56, 4), places=9)

    def test_backend_pytorch_nao_cabe_independente_de_px_frames(self):
        # geometria MÍNIMA (16×16×1): o gate é i², px/frames não salvam
        inv = inventario_leve(width=16, height=16, frames=1,
                              attn_backend="pytorch attention",
                              attn_tokens_video=5888, attn_tokens_ref=1024,
                              attn_tokens_text=993)
        out = mecanica.orcamento(inv)
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["motivo"], "atencao_unet_materializada_excede_vram")
        self.assertEqual(out["attn_backend"], "pytorch attention")
        gib = out["medidas"]["atencao_unet_mb"] * 1e6 / 1024 ** 3
        self.assertAlmostEqual(gib, 16.6323, delta=1e-3)

    def test_backend_sdpa_ggufloaderkj_tambem_materializa(self):
        inv = inventario_leve(attn_backend="sdpa",
                              attn_tokens_video=5888, attn_tokens_ref=1024,
                              attn_tokens_text=993)
        self.assertEqual(mecanica.orcamento(inv)["veredito"], "nao_cabe")

    def test_backend_kitchen_sem_kernel_gfx906_e_pytorch_no_fim(self):
        # 'comfy kitchen attention' não tem kernel compilado no gfx906 e o
        # nó cai para pytorch (nodes_model_advanced.py:407-409) — materializa
        inv = inventario_leve(attn_backend="comfy kitchen attention",
                              attn_tokens_video=5888, attn_tokens_ref=1024,
                              attn_tokens_text=993)
        out = mecanica.orcamento(inv)
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertTrue(any("kitchen" in a.lower() for a in out["avisos"]),
                        msg=f"sem aviso kitchen: {out['avisos']}")

    def test_backend_split_nao_dispara_oom3(self):
        inv = inventario_leve(attn_backend="split attention",
                              attn_tokens_video=5888, attn_tokens_ref=1024,
                              attn_tokens_text=993)
        out = mecanica.orcamento(inv)
        self.assertEqual(out["veredito"], "cabe")  # sem gate falso
        self.assertIsNone(out["medidas"]["atencao_unet_mb"])

    def test_materializante_sem_tokens_nao_prova_que_cabe(self):
        # fail-closed: backend materializante + tokens ausentes => nao_cabe
        inv = inventario_leve(attn_backend="pytorch attention")
        out = mecanica.orcamento(inv)
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["motivo"], "attn_backend_materializante_sem_tokens")

    def test_backend_desconhecido_e_entrada_invalida(self):
        for ruim in ("cudnn flash", "", 42, True):
            out = mecanica.orcamento(inventario_leve(attn_backend=ruim))
            self.assertEqual(out["veredito"], "nao_cabe", msg=repr(ruim))
            self.assertEqual(out["motivo"], "entrada_invalida", msg=repr(ruim))
            self.assertIn("attn_backend", out["invalidos"], msg=repr(ruim))

    def test_override_vence_global_documentado_no_envelope(self):
        # a doutrina tem que estar no envelope: attention.py:217-223 (o
        # override do nó) roda ANTES de :233 (o global do boot) — com o nó
        # no grafo o --use-split-cross-attention NUNCA roda
        inv = inventario_leve(attn_backend="pytorch attention",
                              attn_tokens_video=5888, attn_tokens_ref=1024,
                              attn_tokens_text=993)
        out = mecanica.orcamento(inv)
        docs = " ".join(out["avisos"]) + json.dumps(out["estimativas"],
                                                   ensure_ascii=False)
        self.assertIn("217", docs)
        self.assertIn("233", docs)
        self.assertIn("i²", docs)  # a lei no envelope

    def test_atencao_unet_entra_no_pico_e_no_estado_jev(self):
        # i pequeno que CABE: 2000²×56×4 B = 896 MB — registrado no pico
        inv = inventario_leve(attn_backend="pytorch attention",
                              attn_tokens_video=2000, attn_tokens_ref=0,
                              attn_tokens_text=0)
        out = mecanica.orcamento(inv)
        self.assertEqual(round(out["medidas"]["atencao_unet_mb"], 1), 896.0)
        self.assertGreaterEqual(out["pressao_0_100"], 7)  # pico conta o OOM 3
        estado = mecanica.estado_jev(out)
        self.assertEqual(estado["atencao_unet_mb"], 896.0)
        for valor in estado.values():  # segue SÓ numérico
            self.assertIsInstance(valor, (int, float))


# ── 13. OOM 4 — a atenção fatiada só fatia se i divide (2026-09-27) ────────
# MEDIDO no Wan 2.2 TI2V fp16 (boot canônico): 960×544×97 -> i=12750,
# matriz cheia 7,803e9 B = 7,27 GiB -> 2 OOMs idênticos (ladder 8/16/32/64,
# comfyui_8189.prev.log:180-186); 832×480×97 -> i=9750, steps inicial 2
# divide -> fatia 2,12 GiB -> SUCCESS (38,84 s/it, 18,03 min). A linha que
# degenera é a attention.py:446; a alloc é o einsum da :453.
class TestOOM4AtencaoFatiadaDivisibilidade(unittest.TestCase):
    LIVRE = mecanica.VRAM_LIVRE_ATENCAO_PADRAO  # 7502 MB medidos

    def test_i_wan22_dois_pontos_medidos(self):
        # fórmula VERIFICADA: nodes_wan.py:1435 (T_lat, H/16, W/16, 48ch) +
        # patchify (1,2,2) (model_detection.py:744, wan/model.py:505)
        self.assertEqual(mecanica.tokens_wan22_ti2v(960, 544, 97), 12750)
        self.assertEqual(mecanica.tokens_wan22_ti2v(832, 480, 97), 9750)
        # o palco histórico: 1280×704×121 é divisível por 16 (27280%16=0) —
        # por isso as 2 provas históricas fatiaram bem
        self.assertEqual(mecanica.tokens_wan22_ti2v(1280, 704, 121), 27280)
        self.assertEqual(27280 % 16, 0)

    def test_t_lat_formula_do_codigo(self):
        # nodes_wan.py:1435: ((length-1)//4)+1 — 97 frames -> 25 latentes
        for frames, t_lat in ((97, 25), (121, 31), (73, 19), (1, 1)):
            self.assertEqual((frames - 1) // 4 + 1, t_lat, frames)

    def test_matriz_cheia_12750_e_o_alloc_exato_do_oom(self):
        f = mecanica.fatia_attention_split(12750, 24, 2, self.LIVRE)
        # 12750²×24×2 = 7.803e9 B EXATOS (o alloc "7.27 GiB" do log é o
        # arredondamento PyTorch de 7,2671 GiB)
        self.assertAlmostEqual(f["matriz_cheia_mb"] * 1e6, 7.803e9, delta=1.0)
        g = f["matriz_cheia_mb"] * 1e6 / 1024 ** 3
        self.assertAlmostEqual(g, 7.2671, delta=1e-3)
        self.assertEqual(round(g, 2), 7.27)  # o número citado no log

    def test_12750_degenerado_k1_ladder_cega(self):
        # 12750 = 2×6375: o 2 divide, mas a ladder inicial é 4 (pressão de
        # memória: 3×7803/7502 = 3,12) e SÓ SOBE — nunca desce ao 2. A
        # cegueira É a lei: divisível por 2 não salva quando a ladder
        # começa acima.
        f = mecanica.fatia_attention_split(12750, 24, 2, self.LIVRE)
        self.assertEqual(f["k"], 1)
        self.assertTrue(f["degenerado"])
        self.assertEqual(f["steps_inicial"], 4)
        self.assertEqual(f["consumo_mb"], f["matriz_cheia_mb"])
        self.assertEqual(12750 % 2, 0)   # o paradoxo documentado
        self.assertIn("446", " ".join([f["motivo"]]))

    def test_9750_fatiado_k2_e_cabe(self):
        f = mecanica.fatia_attention_split(9750, 24, 2, self.LIVRE)
        self.assertEqual(f["k"], 2)
        self.assertFalse(f["degenerado"])
        self.assertEqual(f["steps_inicial"], 2)
        # fatia = matriz/2 = 2281,5 MB = 2,1248 GiB (o SUCCESS medido)
        self.assertAlmostEqual(f["consumo_mb"], 2281.5, delta=1.0)
        self.assertAlmostEqual(f["consumo_mb"] * 1e6 / 1024 ** 3,
                                2.1248, delta=1e-3)
        self.assertAlmostEqual(f["consumo_mb"] * 2, f["matriz_cheia_mb"],
                                places=6)

    def test_i_impar_degenerado_por_construcao(self):
        # nenhum i ímpar tem divisor potência de 2: degenerado em QUALQUER
        # ladder — por construção. 864×480×49 -> 27×15×13 = 5265 (ímpar).
        self.assertEqual(mecanica.tokens_wan22_ti2v(864, 480, 49) % 2, 1)
        f = mecanica.fatia_attention_split(5265, 24, 2, 500)
        self.assertTrue(f["degenerado"])
        self.assertEqual(f["k"], 1)
        self.assertIn("ímpar", f["motivo"])

    def test_matriz_pequena_cabe_inteira_sem_fatiar(self):
        # 3·matriz <= livre => steps=1 (attention.py:421-425): nada degenera
        f = mecanica.fatia_attention_split(5265, 24, 2, self.LIVRE)
        self.assertFalse(f["degenerado"])
        self.assertEqual(f["k"], 1)
        self.assertEqual(f["steps_inicial"], 1)
        self.assertEqual(f["consumo_mb"], f["matriz_cheia_mb"])

    def test_steps_iniciais_acima_de_64_raise_imediato(self):
        # attention.py:429-432: steps inicial > 64 => RuntimeError antes de
        # qualquer tentativa — gate honesto de geografia impossível
        f = mecanica.fatia_attention_split(5265, 24, 2, 30)
        self.assertTrue(f["degenerado"])
        self.assertGreater(f["steps_inicial"], 64)
        self.assertIn("429-432", f["motivo"])

    def test_livre_maior_deixa_a_ladder_comecar_mais_baixo(self):
        # a MESMA i com mais VRAM livre: steps inicial desce e o 2 vira
        # alcançável — é por isso que o OOM é condicional à pressão
        f = mecanica.fatia_attention_split(12750, 24, 2, 20000)
        self.assertEqual(f["k"], 2)
        self.assertFalse(f["degenerado"])

    def test_gate_orcamento_960x544_nao_cabe(self):
        inv = self._inv_wan(960, 544)
        out = mecanica.orcamento(inv)
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["motivo"], "attn_split_degenerado_i_indivisivel")
        self.assertEqual(out["medidas"]["attn_split_k"], 1)
        self.assertIsNotNone(out["medidas"]["vram_livre_atencao_mb"])
        # a linha da lei citada no envelope (R28 com arquivo:linha)
        self.assertTrue(any("446" in a for a in out["avisos"]),
                        msg=out["avisos"])

    def test_gate_orcamento_832x480_passa_com_a_fatia(self):
        out = mecanica.orcamento(self._inv_wan(832, 480))
        self.assertNotEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["medidas"]["attn_split_k"], 2)
        self.assertAlmostEqual(out["medidas"]["atencao_unet_mb"],
                               2281.5, delta=1.0)
        self.assertEqual(out["geometria"]["familia_unet"], "wan22_ti2v")

    def test_backend_materializante_continua_ganhando_do_oom4(self):
        # pytorch/sdpa no grafo: OOM 3 (matriz SEMPRE cheia), não OOM 4
        inv = self._inv_wan(832, 480, attn_backend="pytorch attention")
        out = mecanica.orcamento(inv)
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["motivo"], "attn_backend_materializante_sem_tokens")

    def test_familia_desconhecida_e_entrada_invalida(self):
        for ruim in ("h3", "wan21", "", 42, True):
            out = mecanica.orcamento(self._inv_wan(832, 480,
                                                  familia_unet=ruim))
            self.assertEqual(out["veredito"], "nao_cabe", repr(ruim))
            self.assertIn("familia_unet", out["invalidos"], repr(ruim))

    def test_tokens_unet_explicitos_disparam_o_gate_tambem(self):
        # i explícito (sem família): o caller informa heads/bytes — sem
        # eles o default é o do H3 (56/fp32). Os DOIS números do Wan:
        inv = self._inv_wan(832, 480)
        inv.pop("familia_unet")
        inv.update(attn_tokens_unet=12750, attn_backend="split attention",
                   attn_heads_unet=24, attn_dtype_bytes=2)
        out = mecanica.orcamento(inv)
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["motivo"], "attn_split_degenerado_i_indivisivel")

    @staticmethod
    def _inv_wan(width, height, **extra):
        inv = {
            "vram_total_mb": 16368, "reserve_vram_mb": 2500,
            "pesos": {"unet_wan22_fp16": 9537, "umt5_xxl_fp8": 6420,
                      "vae_wan": 1344},
            "width": width, "height": height, "frames": 97,
            "prompt_tokens": 512,
            "familia_unet": "wan22_ti2v",
        }
        inv.update(extra)
        return inv


class TestCoresidenciaPipeline(unittest.TestCase):
    """Co-residência do pipeline (MEDIDO 2026-09-29, pipeline microsolder,
    boot canônico 5 flags, Firefox fechado, baseline VRAM 913 MB):
    no Wan TI2V sob --lowvram o encoder WanTEModel (6.419 MB) e o VAE
    WanVAE (1.344 MB) ficam RESIDENTES durante TODA a amostragem — o unet
    (último da fila de load) nunca vê a util inteira: o loader mediu
    "6.399 MB usable, 6.381 loaded, 3.155 MB offloaded"
    (comfyui-toggle.log). O termo do orçamento (R5):
      unet_efetivo = VRAM_total − baseline_desktop − reserve
                     − encoder_coresidente − VAE
    e o déficit REAL do unet passa a considerar a co-residência."""

    @staticmethod
    def _inv_coresid(**extra):
        inv = {
            "vram_total_mb": 16368, "reserve_vram_mb": 2500,
            # unet = 6381 loaded + 3155 offloaded (log de 2026-09-29)
            "pesos": {"unet_wan22_fp16": 9536, "umt5_xxl_fp8": 6419,
                      "vae_wan": 1344},
            "coresidentes": ["umt5_xxl_fp8", "vae_wan"],
            "baseline_desktop_mb": 913,  # medido hoje, Firefox fechado
            "width": 1280, "height": 704, "frames": 121,
            "prompt_tokens": 512,
            "familia_unet": "wan22_ti2v",
        }
        inv.update(extra)
        return inv

    def test_termo_coresidencia_calculado(self):
        # R5: unet_efetivo = 16368 − 913 − 2500 − (6419 + 1344) = 5192
        # (piso teórico conservador; o usable REAL medido do loader foi
        # 6399 — reserve/baseline não são alocações simultâneas)
        out = mecanica.orcamento(self._inv_coresid())
        m = out["medidas"]
        self.assertEqual(round(m["coresidencia_mb"], 1), 7763.0)
        self.assertEqual(round(m["unet_efetivo_mb"], 1), 5192.0)
        self.assertEqual(round(m["baseline_desktop_mb"], 1), 913.0)
        # plano: 17299 − 13868 = 3431; com co-residência+baseline: 4344
        self.assertEqual(round(m["deficit_mb"], 1), 3431.0)
        self.assertEqual(round(m["deficit_coresidencia_mb"], 1), 4344.0)
        self.assertEqual(out["veredito"], "cabe_com_offload")

    def test_aviso_cita_medicao_e_flag_ineficaz(self):
        # o aviso DEVE carregar o recibo do log (6399 usable / 3155
        # offloaded) e a nota R2: --disable-smart-memory é INEFICAZ sob
        # --lowvram (cli_args.py:192) — não repetir o teste.
        out = mecanica.orcamento(self._inv_coresid())
        aviso = " ".join(out["avisos"])
        self.assertIn("co-resid", aviso)
        self.assertIn("6399", aviso)
        self.assertIn("3155", aviso)
        self.assertIn("--disable-smart-memory", aviso)

    def test_sem_campos_novos_comportamento_inalterado(self):
        # sem coresidentes/baseline: deficit_coresidencia == 0, sem aviso
        # de co-residência — contratos antigos NÃO podem mudar.
        base = self._inv_coresid()
        base.pop("coresidentes")
        base.pop("baseline_desktop_mb")
        out = mecanica.orcamento(base)
        self.assertEqual(out["medidas"]["deficit_coresidencia_mb"], 0.0)
        self.assertEqual(round(out["medidas"]["deficit_mb"], 1), 3431.0)
        self.assertFalse(any("co-resid" in a for a in out["avisos"]))

    def test_coresidente_fora_dos_pesos_fail_closed(self):
        for ruim in (["encoder_fantasma"], [], "umt5_xxl_fp8", 42, [7]):
            out = mecanica.orcamento(self._inv_coresid(coresidentes=ruim))
            self.assertEqual(out["veredito"], "nao_cabe", repr(ruim))
            self.assertEqual(out["motivo"], "entrada_invalida", repr(ruim))
            self.assertIn("coresidentes", out["invalidos"], repr(ruim))

    def test_baseline_invalido_fail_closed(self):
        out = mecanica.orcamento(self._inv_coresid(baseline_desktop_mb=-5))
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertIn("baseline_desktop_mb", out["invalidos"])

    def test_plano_cabe_mas_coresidencia_empurra_unet(self):
        # pesos_total (13000) < util (13868): o PLANO cabe — mas com
        # baseline 913 + encoder co-residente, o unet (10000) não cabe nos
        # 9955 MB que sobram => offload DO UNET por co-residência.
        inv = {
            "vram_total_mb": 16368, "reserve_vram_mb": 2500,
            "pesos": {"unet_x": 10000, "enc_x": 3000},
            "coresidentes": ["enc_x"],
            "baseline_desktop_mb": 913,
            "width": 832, "height": 480, "frames": 97,
            "prompt_tokens": 100,
        }
        out = mecanica.orcamento(inv)
        m = out["medidas"]
        self.assertEqual(round(m["deficit_mb"], 1), 0.0)
        self.assertEqual(round(m["deficit_coresidencia_mb"], 1), 45.0)
        self.assertEqual(round(m["unet_efetivo_mb"], 1), 9955.0)
        self.assertEqual(out["veredito"], "cabe_com_offload")
        self.assertEqual(out["motivo"], "coresidencia_empurra_unet_p_offload")

    def test_gate_ram_usa_o_maximo_dos_dois_deficits(self):
        # RAM apertada: o deficit de co-residência (maior) é o que decide
        # o gate físico do offload — não o deficit de plano (menor).
        out = mecanica.orcamento(self._inv_coresid(ram_disponivel_mb=4000))
        self.assertEqual(out["veredito"], "nao_cabe")
        self.assertEqual(out["motivo"], "offload_nao_cabe_na_ram")


if __name__ == "__main__":
    unittest.main(verbosity=2)
