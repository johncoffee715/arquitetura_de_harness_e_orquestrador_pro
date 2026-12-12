#!/usr/bin/env python3
"""
test_h3_clipproj_fita.py — h3-clipproj-fita: testes de COMPORTAMENTO (TDD write-first).

Contrato da forja (2026-09-29, newsletter proposta 1 — veredito falsificável EXATO):
  1. montar_workflow: grafo API-format da rota ClipProj (unet GGUF + ClipProjLoader
     krea2 + TE 4B) com o input REAL do servidor (clip_name — o widget do UI
     "text_encoder" MENTE) e SEM nó ModelAttentionBackend (gate OOM 3);
  2. pesos MEDIDOS em disco (stat) nas pastas mapeadas do extra_model_paths.yaml —
     o heretic 4B vive em clip/, não em text_encoders/; arquivo ausente => None;
  3. orçamento via IMPORT de comfyui-jev (R2/R8 — nunca duplica): q3k com pesos
     medidos => orcamento comfyui-jev em {cabe, cabe_com_offload} => rodavel;
     comfyui-jev ausente => nao_verificado (fail-closed, sem exceção);
  4. fail-closed total: envelope faltando campo => decisao negativa
     (nao_verificado), NUNCA exceção; orcamento nao_cabe => abortar;
  5. preflight --live: server offline => abortar/server_offline; boot sem as 5
     flags canônicas => abortar/boot_sem_args_canonicos (lista as faltas); fila
     ocupada => abortar/fila_ocupada; peso fora do object_info => abortar;
  6. veredito_beco (o teste falsificável da newsletter, EXATO):
     ≥1 frame ≤90min VRAM<16GiB => beco_cai; thrash 10min => beco_estende;
     OOM => beco_estende; erro não-VRAM => NAO VERIFICADO (a fita quebrou,
     a rota segue não-verificada); sem --live => nao_verificado;
  7. medir(): loop de medição contra um ComfyUI FALSO — pico VRAM amostrado do
     /system_stats, wall time, frames das outputs do /history.

Uso: python3 tests/test_h3_clipproj_fita.py -v
"""
import http.server
import json
import os
import sys
import threading
import unittest
import urllib.request

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SKILL_ROOT)

import mecanica  # noqa: E402  (tdd: vermelho até mecanica.py existir verde)

PORTA_MORTA = "http://127.0.0.1:1"  # porta 1: nada escuta, nunca


def envelope_ok(**override):
    env = {
        "unet_variante": "q3k", "vae_variante": "fp16", "steps": 8,
        "width": 672, "height": 384, "seconds": 3.0, "fps": 24.0,
        "seed": 42, "resolution": "360P", "aspect_ratio": "16:9",
        "prompt": "a humanoid robot mascot with white ceramic body and gold joints turns to face the camera, dark hexagonal background, golden rim light, photorealistic",
    }
    env.update(override)
    return env


class ComfyFalso:
    """ComfyUI falso mínimo: /prompt, /history/{id}, /queue, /system_stats,
    /object_info/{cls}, /interrupt. A história transiciona running->success
    depois de N polls (para exercitar pico de VRAM e wall time)."""

    ARGV_CANONICO = ["main.py", "--listen", "127.0.0.1", "--port", "0",
                     "--lowvram", "--use-split-cross-attention",
                     "--reserve-vram", "2.5", "--disable-pinned-memory",
                     "--disable-async-offload"]
    VRAM_TOTAL = 17163091968
    # escolhas REAIS extraídas do object_info do servidor vivo (:8189) —
    # a validação de pesos é ESTREITA, então o falso serve as listas reais
    OBJECT_INFO = {
        "UnetLoaderGGUF": {"unet_name": [
            "minimax_h3_ref2va_pruned-Q2_K.gguf",
            "minimax_h3_ref2va_pruned-Q3_K.gguf"]},
        "UNETLoader": {"unet_name": [
            "minimax_h3_ref2va_pruned_nvfp4.safetensors"]},
        "ClipProjLoader": {"clip_name": [
            "qwen3-vl-4b-heretic_fp8_e4m3fn.safetensors"],
            "projection": ["mmh3-4b-ClipProj-v3.1.safetensors"]},
        "VAELoader": {"vae_name": [
            "minimax_h3_video_vae_fp16.safetensors",
            "minimax_h3_video_vae_int8_convrot.safetensors",
            "minimax_h3_audio_vae_fp32.safetensors"]},
    }

    def __init__(self, n_polls=2, vram_livre_pico=2000000000,
                 ram_livre=8000000000, argv=None, fila=0, thrash_ram=False,
                 erro=None, status_final="success"):
        self.n_polls = n_polls
        self.vram_livre_pico = vram_livre_pico
        self.ram_livre = ram_livre
        self.argv = self.ARGV_CANONICO if argv is None else argv
        self.fila = fila
        self.thrash_ram = thrash_ram
        self.erro = erro
        self.status_final = status_final
        self.polls = 0
        self.interrupts = 0
        self.posts = []
        self.base = None
        self.thread = None
        self.httpd = None

    # -- handler ------------------------------------------------------------
    class _H(http.server.BaseHTTPRequestHandler):
        srv = None  # type: ComfyFalso

        def log_message(self, *a):
            pass

        def _json(self, obj, code=200):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            s = self.srv
            if self.path == "/queue":
                return self._json({"queue_running": [["x"]] * s.fila,
                                   "queue_pending": []})
            if self.path == "/system_stats":
                livre = s.VRAM_TOTAL if s.polls == 0 else s.vram_livre_pico
                ram = 100000000 if s.thrash_ram else s.ram_livre
                return self._json({"system": {"argv": s.argv,
                                              "ram_total": 33448275968,
                                              "ram_free": ram},
                                   "devices": [{"type": "cuda",
                                                "vram_total": s.VRAM_TOTAL,
                                                "vram_free": livre}]})
            if self.path.startswith("/history/"):
                pid = self.path.rsplit("/", 1)[-1]
                s.polls += 1  # cada GET de história é um poll do loop de medição
                if s.polls < s.n_polls:
                    return self._json({})
                st = {"completed": True, "status_str": s.status_final,
                      "messages": s.erro or []}
                outs = ({"15": {"videos": [{"filename": "fita.mp4",
                                            "subfolder": "", "type": "output"}]}}
                        if s.status_final == "success" else {})
                return self._json({pid: {"status": st, "outputs": outs}})
            if self.path.startswith("/object_info/"):
                cls = self.path.rsplit("/", 1)[-1]
                req = {k: [v] for k, v in
                       self.srv.OBJECT_INFO.get(cls, {}).items()}
                return self._json({cls: {"input": {"required": req}}})
            return self._json({}, 404)

        def do_POST(self):
            s = self.srv
            n = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(n)
            if self.path == "/prompt":
                s.posts.append(json.loads(body))
                if s.reject_prompt:
                    return self._json({"error": "prompt rejeitado",
                                       "node_errors": {"6": {"errors": [
                                           {"message": "valor inválido"}]}}},
                                      400)
                return self._json({"prompt_id": "fita-0001",
                                   "number": 1, "node_errors": {}})
            if self.path == "/interrupt":
                s.interrupts += 1
                return self._json({})
            if self.path == "/queue":
                return self._json({})
            return self._json({}, 404)

    # -- lifecycle ------------------------------------------------------------
    def start(self):
        self.reject_prompt = False
        self._H.srv = self
        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), self._H)
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                        daemon=True)
        self.thread.start()
        return self.base

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()


class TestMontarWorkflow(unittest.TestCase):
    def test_grafo_api_format_com_clip_name_real(self):
        wf = mecanica.montar_workflow(envelope_ok())
        self.assertIsInstance(wf, dict)
        self.assertEqual(wf["2"]["class_type"], "ClipProjLoader")
        # o UI chama de "text_encoder", mas a API real é clip_name (object_info)
        self.assertIn("clip_name", wf["2"]["inputs"])
        self.assertNotIn("text_encoder", wf["2"]["inputs"])
        self.assertEqual(wf["2"]["inputs"]["type"], "krea2")
        self.assertEqual(wf["2"]["inputs"]["projection"],
                         "mmh3-4b-ClipProj-v3.1.safetensors")
        self.assertEqual(wf["0"]["class_type"], "UnetLoaderGGUF")
        self.assertEqual(wf["0"]["inputs"]["unet_name"],
                         "minimax_h3_ref2va_pruned-Q3_K.gguf")
        # cadeia Easy: bundle -> Easy -> Output -> sampler -> decode -> video
        self.assertEqual(wf["5"]["class_type"], "MiniMaxH3EasyModelAdapter")
        self.assertEqual(wf["5"]["inputs"]["text_encoder"], ["2", 0])
        self.assertEqual(wf["5"]["inputs"]["ref2va_model"], ["0", 0])
        self.assertEqual(wf["6"]["class_type"], "MiniMaxH3Easy")
        self.assertEqual(wf["6"]["inputs"]["h3_bundle"], ["5", 0])
        self.assertEqual(wf["11"]["inputs"]["steps"], 8)
        self.assertEqual(wf["15"]["class_type"], "SaveVideo")
        # SEM nó proibido (OOM 3): ModelAttentionBackend não pode existir
        for node in wf.values():
            self.assertNotIn(node["class_type"],
                             ("ModelAttentionBackend",))
        # ligação de latent: Output[1] -> SamplerCustomAdvanced
        self.assertEqual(wf["12"]["inputs"]["latent_image"], ["7", 1])
        # ligação de fps: Output[4] -> CreateVideo
        self.assertEqual(wf["14"]["inputs"]["fps"], ["7", 4])

    def test_variante_nvfp4_usa_unetloader(self):
        wf = mecanica.montar_workflow(envelope_ok(unet_variante="nvfp4"))
        self.assertEqual(wf["0"]["class_type"], "UNETLoader")
        self.assertEqual(wf["0"]["inputs"]["unet_name"],
                         "minimax_h3_ref2va_pruned_nvfp4.safetensors")

    def test_variante_invalida_ou_campo_faltando_fail_closed(self):
        self.assertIsNone(mecanica.montar_workflow(
            envelope_ok(unet_variante="q9_k")))
        env = envelope_ok()
        del env["steps"]
        self.assertIsNone(mecanica.montar_workflow(env))

    def test_seed_vai_no_random_noise(self):
        wf = mecanica.montar_workflow(envelope_ok(seed=777))
        self.assertEqual(wf["8"]["inputs"]["noise_seed"], 777)


class TestMedirPesos(unittest.TestCase):
    def test_pesos_reais_da_maquina(self):
        pesos = mecanica.medir_pesos_em_disco()
        # o heretic 4B vive em clip/ — a medida tem que achar fora de text_encoders/
        self.assertAlmostEqual(pesos["text_encoder_qwen3vl_4b_fp8"], 4831.49,
                               delta=1.0)
        self.assertAlmostEqual(pesos["clip_proj_mmh3_v3_1"], 26.26, delta=0.5)
        self.assertAlmostEqual(pesos["unet_q3k"], 8716.1, delta=1.0)
        self.assertAlmostEqual(pesos["unet_q2k"], 6678.2, delta=1.0)
        self.assertAlmostEqual(pesos["unet_nvfp4"], 12528.6, delta=1.0)
        self.assertAlmostEqual(pesos["video_vae_fp16"], 5207.8, delta=1.0)
        self.assertAlmostEqual(pesos["audio_vae_fp32"], 605.3, delta=1.0)

    def test_arquivo_ausente_fail_closed(self):
        self.assertIsNone(mecanica._stat_mb("peso-que-nao-existe.gguf"))


class TestOrcamentoImportado(unittest.TestCase):
    """R2/R8: o orçamento vem de comfyui-jev por IMPORT — nunca duplicado."""

    def test_q3k_rodavel_com_orcamento_jev(self):
        out = mecanica.decidir(envelope_ok(), live=False)
        self.assertEqual(out["decisao"], "rodavel")
        jev = out["orcamento_jev"]
        self.assertEqual(jev["skill"], "comfyui-jev")  # é o envelope DELE
        self.assertIn(jev["veredito"], ("cabe", "cabe_com_offload"))
        # estimativas presentes e rotuladas
        est = out["estimativas"]
        self.assertGreater(est["vram_pico_estimado_mb"], 0)
        self.assertLess(est["vram_pico_estimado_mb"], 16000)
        self.assertGreater(est["tempo_estimado_min"], 0)
        self.assertIn("s_it_ancora", json.dumps(est))

    def test_jev_ausente_fail_closed(self):
        real = mecanica.JEV_MECANICA_PATH
        try:
            mecanica.JEV_MECANICA_PATH = "/caminho/que/nao/existe.py"
            out = mecanica.decidir(envelope_ok(), live=False)
            self.assertEqual(out["decisao"], "nao_verificado")
            self.assertEqual(out["motivo"], "comfyui_jev_ausente")
        finally:
            mecanica.JEV_MECANICA_PATH = real

    def test_orcamento_nao_cabe_aborta(self):
        # reserve gigante => util negativa => nao_cabe => abortar
        env = envelope_ok()
        env["vram_total_mb_override"] = 100  # VRAM de brinquedo
        out = mecanica.decidir(env, live=False)
        self.assertEqual(out["decisao"], "abortar")
        self.assertEqual(out["orcamento_jev"]["veredito"], "nao_cabe")


class TestFailClosed(unittest.TestCase):
    def test_envelope_faltando_campo_decisao_negativa_sem_excecao(self):
        for campo in ("steps", "unet_variante", "width", "seconds", "prompt"):
            env = envelope_ok()
            del env[campo]
            out = mecanica.decidir(env, live=False)
            self.assertEqual(out["decisao"], "nao_verificado",
                             f"campo {campo}")
            self.assertIn(campo, out["faltando"])

    def test_envelope_nao_dict_fail_closed(self):
        out = mecanica.decidir("não sou um envelope", live=False)
        self.assertEqual(out["decisao"], "nao_verificado")

    def test_veredito_beco_padrao_eh_nao_verificado_sem_live(self):
        out = mecanica.decidir(envelope_ok(), live=False)
        self.assertEqual(out["veredito_beco"], "nao_verificado")


class TestPreflightLive(unittest.TestCase):
    def test_server_offline_aborta(self):
        out = mecanica.decidir(envelope_ok(), live=True, base_url=PORTA_MORTA)
        self.assertEqual(out["decisao"], "abortar")
        self.assertEqual(out["motivo"], "server_offline")

    def test_boot_sem_flags_canonicas_aborta_listando_faltas(self):
        srv = ComfyFalso(argv=["main.py", "--listen", "127.0.0.1"])
        base = srv.start()
        try:
            out = mecanica.decidir(envelope_ok(), live=True, base_url=base)
            self.assertEqual(out["decisao"], "abortar")
            self.assertEqual(out["motivo"], "boot_sem_args_canonicos")
            faltando = " ".join(out["preflight"]["flags_faltando"])
            self.assertIn("--lowvram", faltando)
            self.assertIn("--disable-async-offload", faltando)
        finally:
            srv.stop()

    def test_fila_ocupada_aborta(self):
        srv = ComfyFalso(fila=1)
        base = srv.start()
        try:
            out = mecanica.decidir(envelope_ok(), live=True, base_url=base)
            self.assertEqual(out["decisao"], "abortar")
            self.assertEqual(out["motivo"], "fila_ocupada")
        finally:
            srv.stop()

    def test_peso_fora_do_object_info_aborta(self):
        srv = ComfyFalso()
        base = srv.start()
        try:
            env = envelope_ok(unet_variante="q3k")
            # sabota a validação: pede um unet que o servidor falso não lista
            out = mecanica._validar_pesos_no_servidor(
                base, {"unet": "unet-fantasma.gguf",
                       "text_encoder": "te-fantasma.safetensors",
                       "projection": "proj-fantasma.safetensors",
                       "video_vae": "vae-fantasma.safetensors",
                       "audio_vae": "vae-fantasma.safetensors"})
            self.assertFalse(out["ok"])
            self.assertIn("unet-fantasma.gguf", out["invalidos"])
        finally:
            srv.stop()


class TestVereditoBeco(unittest.TestCase):
    """O teste falsificável da newsletter, EXATO:
    ≥1 frame ≤90min VRAM<16GiB ⇒ beco cai; thrash 10min ⇒ beco estende."""

    def test_sucesso_rapao_vram_ok_beco_cai(self):
        med = {"rodou": True, "status": "success", "wall_min": 4.7,
               "pico_vram_gib": 13.9, "frames": 73, "thrash_min": 0.0}
        self.assertEqual(mecanica.veredito_beco(med), ("beco_cai", "criterio_newsletter"))

    def test_thrash_10min_beco_estende(self):
        med = {"rodou": True, "status": "interrompido", "wall_min": 10.2,
               "pico_vram_gib": 15.9, "frames": 0, "thrash_min": 10.0}
        self.assertEqual(mecanica.veredito_beco(med),
                         ("beco_estende", "thrash_10min"))

    def test_oom_beco_estende(self):
        med = {"rodou": True, "status": "error",
               "erro_classe": "vram",
               "wall_min": 3.0, "pico_vram_gib": 15.9, "frames": 0,
               "thrash_min": 0.0}
        self.assertEqual(mecanica.veredito_beco(med),
                         ("beco_estende", "oom_ou_estouro_vram"))

    def test_acima_de_90min_beco_estende(self):
        med = {"rodou": True, "status": "interrompido",
               "wall_min": 91.0, "pico_vram_gib": 13.0, "frames": 0,
               "thrash_min": 0.0}
        self.assertEqual(mecanica.veredito_beco(med),
                         ("beco_estende", "estourou_orcamento_90min"))

    def test_erro_nao_vram_eh_nao_verificado(self):
        med = {"rodou": True, "status": "error",
               "erro_classe": "outro",
               "wall_min": 1.0, "pico_vram_gib": 10.0, "frames": 0,
               "thrash_min": 0.0}
        self.assertEqual(mecanica.veredito_beco(med),
                         ("nao_verificado", "erro_execucao_nao_vram"))

    def test_sem_medicao_nao_verificado(self):
        self.assertEqual(mecanica.veredito_beco(None),
                         ("nao_verificado", "sem_medicao_live"))


class TestMedirLoop(unittest.TestCase):
    def test_medicao_completa_contra_comfy_falso(self):
        srv = ComfyFalso(n_polls=3)
        base = srv.start()
        try:
            wf = mecanica.montar_workflow(envelope_ok())
            med = mecanica.medir(base, wf, thrash_min=10, tempo_max_min=90,
                                poll_s=0.05, ram_limite_mb=512, corta=True)
            self.assertTrue(med["rodou"])
            self.assertEqual(med["status"], "success")
            self.assertEqual(med["frames"], 73)
            self.assertGreater(med["wall_min"], 0)
            # pico VRAM = total − mínimo livre amostrado
            # (17.163.091.968 − 2.000.000.000) / 2^30 = 14,12 GiB
            self.assertAlmostEqual(med["pico_vram_gib"], 14.12, delta=0.05)
            self.assertEqual(med["thrash_min"], 0.0)
            self.assertEqual(len(srv.posts), 1)
            self.assertEqual(srv.posts[0]["prompt"]["0"]["class_type"],
                             "UnetLoaderGGUF")
        finally:
            srv.stop()

    def test_thrash_corta_o_job(self):
        srv = ComfyFalso(n_polls=10**9, thrash_ram=True)  # nunca completa
        base = srv.start()
        try:
            wf = mecanica.montar_workflow(envelope_ok())
            med = mecanica.medir(base, wf, thrash_min=0.02, tempo_max_min=90,
                                poll_s=0.05, ram_limite_mb=512, corta=True)
            self.assertEqual(med["status"], "interrompido")
            self.assertGreaterEqual(med["thrash_min"], 0.02)
            self.assertEqual(med["interrompido_motivo"], "thrash")
            self.assertGreaterEqual(srv.interrupts, 1)
            self.assertEqual(mecanica.veredito_beco(med),
                             ("beco_estende", "thrash_10min"))
        finally:
            srv.stop()

    def test_estouro_90min_corta(self):
        srv = ComfyFalso(n_polls=10**9)  # nunca completa, RAM saudável
        base = srv.start()
        try:
            wf = mecanica.montar_workflow(envelope_ok())
            med = mecanica.medir(base, wf, thrash_min=10,
                                tempo_max_min=0.01, poll_s=0.02,
                                ram_limite_mb=512, corta=True)
            self.assertEqual(med["status"], "interrompido")
            self.assertEqual(med["interrompido_motivo"], "tempo_max")
            self.assertEqual(mecanica.veredito_beco(med),
                             ("beco_estende", "estourou_orcamento_90min"))
        finally:
            srv.stop()


class TestIntegracaoDecidirLive(unittest.TestCase):
    def test_live_completo_contra_comfy_falso(self):
        srv = ComfyFalso(n_polls=2)
        base = srv.start()
        try:
            out = mecanica.decidir(envelope_ok(), live=True, base_url=base,
                                   poll_s=0.05)
            self.assertEqual(out["decisao"], "rodavel")
            self.assertEqual(out["veredito_beco"], "beco_cai")
            self.assertIn("pico_vram_gib", out["medicao"])
        finally:
            srv.stop()

    def test_dry_run_nao_dispara_nada(self):
        srv = ComfyFalso()
        base = srv.start()
        try:
            mecanica.decidir(envelope_ok(), live=False, base_url=base)
            self.assertEqual(len(srv.posts), 0)
        finally:
            srv.stop()


class TestGuardaCompiladorGBNF(unittest.TestCase):
    """F6/ressalva 2 (parecer 2026-09-30): a fita importa `compilar_grammar`
    de h3-cost-gate/mecanica.py (R2/R8). Exigem-se (a) guarda fail-closed no
    import que NOMEIA o símbolo ausente e devolve veredito nao_verificado
    (nunca crash mudo / exit 3 sem saída) e (b) drift-gate: ESTE teste quebra
    se a fonte renomear o símbolo ou mudar a assinatura (texto: str) ->
    Grammar.match(str)."""

    def test_drift_gate_simbolo_e_assinatura(self):
        import inspect
        mod = mecanica._importar_gbnf()
        self.assertIsNotNone(
            mod, "compilador h3-cost-gate não carrega: %s"
            % getattr(mecanica._importar_gbnf, "motivo", "sem motivo"))
        self.assertTrue(hasattr(mod, "compilar_grammar"),
                        "símbolo `compilar_grammar` ausente em h3-cost-gate "
                        "(renomeado? drift!)")
        self.assertEqual(
            list(inspect.signature(mod.compilar_grammar).parameters),
            ["texto"], "assinatura de compilar_grammar mudou — drift!")
        self.assertIs(mod.compilar_grammar('root ::= "ok"').match("ok"), True,
                      "Grammar.match(str) deixou de casar — contrato quebrado")

    def test_compilador_indisponivel_veredito_nao_verificado(self):
        import io
        from unittest import mock

        def _sem_compilador():
            return None
        _sem_compilador.motivo = ("símbolo `compilar_grammar` ausente em "
                                  "h3-cost-gate/mecanica.py (simulação drift)")
        buf = io.StringIO()
        with mock.patch.object(mecanica, "_importar_gbnf", _sem_compilador), \
             mock.patch("sys.stdout", buf):
            rc = mecanica.main([])
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["decisao"], "nao_verificado",
                         "compilador ausente => veredito nao_verificado, não crash")
        self.assertIn("compilar_grammar", payload["motivo"],
                      "a guarda tem que NOMEAR o símbolo ausente")
        self.assertEqual(rc, 4, "exit 4 = nao_verificado (mapa do CLI)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
