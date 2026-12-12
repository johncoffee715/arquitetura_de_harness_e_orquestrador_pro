# -*- coding: utf-8 -*-
"""Testes orcamento-llamacpp — orçamento determinístico de slots llama.cpp.

Casos falsificáveis (contrato de forja R4, ranking 2026-09-30 #4):
  F1: Qwen3.8-27B IQ3XXS @32k/Q4-KV/MTP3 na Vega 16GB
      => cabe_margem_estreita + classe throughput (nunca reflexo) + ram passa.
  F2: header de GGUF REAL local (35B-A3B-IQ2_XXS) => bytes exatos (drift
      tabela<=2%), kv_layers hibrido do header (ceil(41/4)=11), n_embd_kv 512.
  F3: envelope 27B fecha contra a MEDICAO de terceiro (delta 12.31 GB do
      board peak) dentro de +-5% — a calibracao e' falsificavel.
  F4: GBNF: saida casa; envelope mutado NAO casa (veredito fora do enum).
  F5: nao_cabe: 35B @262144 KV f16 => estoura VRAM e RAM.
  F6: classe reflexo: modelo pequeno residente => cabe + reflexo; denso 8B
      residente com folga => cabe + dense.
  F7: fail-closed: spec sem n_embd_kv => erro nomeando campo; quant
      desconhecido => erro; GGUF inexistente => exit 2.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR))

GGUF_REAIS = sorted(
    Path("{{WORKSPACE}}/modelos LLM").glob("*.gguf"))
GGUF_35B = Path(
    "{{WORKSPACE}}/modelos LLM/"
    "Qwen_Qwen3.6-35B-A3B-IQ2_XXS.gguf")
SCHEMA = SKILL_DIR / "schema.gbnf"
MECANICA = SKILL_DIR / "mecanica.py"

# board da casa (medidas comfyui-jev 2026-09-29 + R60-v3)
BOARD = {"vram_total_mb": 16368, "reserve_mb": 2500,
         "baseline_desktop_mb": 913, "ram_disponivel_mb": 29000}


def _compilar_grammar():
    import importlib.util
    h3 = SKILL_DIR.parent / "h3-cost-gate" / "mecanica.py"
    spec = importlib.util.spec_from_file_location("h3g", h3)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.compilar_grammar(SCHEMA.read_text(encoding="utf-8"))


class TestKVFormula(unittest.TestCase):
    """KV = 2 x kv_layers x n_embd_kv x ctx x bytes_kv — regressao exata."""

    def test_kv_27b_32k_q4(self):
        import mecanica
        # 16 camadas full-attn (64/4, hibrido) x 1024 n_embd_kv x 32k x 2 x 0.5625
        kv = mecanica.kv_bytes(kv_layers=16, n_embd_kv=1024, ctx=32768,
                               kv_quant="q4_0")
        self.assertEqual(kv, 603979776)  # 603.98 MB

    def test_bytes_kv_derivados_da_tabela_ggml(self):
        import mecanica
        self.assertEqual(mecanica.BYTES_KV["q4_0"], 18 / 32)
        self.assertEqual(mecanica.BYTES_KV["q8_0"], 34 / 32)
        self.assertEqual(mecanica.BYTES_KV["f16"], 2.0)


class TestCaso27B(unittest.TestCase):
    """F1 — o caso EXATO do contrato de forja."""

    @classmethod
    def setUpClass(cls):
        import mecanica
        cls.env = mecanica.orcamentar_spec(
            params_b=27.0, quant="IQ3_XXS", arch="qwen3.8-27b",
            ctx=32768, kv_quant="q4_0", mtp=3, **BOARD)

    def test_f1_veredito_estreita(self):
        self.assertEqual(self.env["veredito"], "cabe_margem_estreita")

    def test_f1_classe_throughput_nunca_reflexo(self):
        # gm-vWGhX3aeFcg D4: TTFT ~45s oversize NUNCA e' slot System-1
        self.assertEqual(self.env["classe_slot"], "throughput")

    def test_f1_conta_visivel_na_justificativa(self):
        j = self.env["justificativa"]
        for termo in ("32768", "0.5625", "2048", "3.0625", "16"):
            self.assertIn(termo, j)

    def test_f3_ancora_terceiro_delta_12_31gb(self):
        # b4-m6vE0iLzDec D6: delta acima do baseline = 12.31 GB medidos
        # no RTX 5090; a aritmetica da casa deve fechar em +-5%
        delta_medido_mb = 12.31 * 1000
        drift = abs(self.env["total_mb"] - delta_medido_mb) / delta_medido_mb
        self.assertLessEqual(drift, 0.05,
            f"total {self.env['total_mb']} longe da ancora 12310 MB")

    def test_f1_ram_gate_passa(self):
        self.assertEqual(self.env["ram_gate"], "passa")

    def test_f1_fonte_spec_bpw(self):
        self.assertEqual(self.env["fonte_pesos"], "spec_bpw")


class TestGGUFReal(unittest.TestCase):
    """F2 — header de GGUF REAL local, zero tensor carregado."""

    def setUp(self):
        if not GGUF_REAIS:
            self.fail("nenhum GGUF real em 'modelos LLM' — prova de header "
                      "impossivel (o contrato exige >=1 arquivo real)")
        self.path = GGUF_35B if GGUF_35B.exists() else GGUF_REAIS[0]

    def test_f2_header_campos_reais(self):
        import mecanica
        h = mecanica.ler_header_gguf(self.path)
        self.assertEqual(h["arquitetura"], "qwen35moe")
        self.assertEqual(h["block_count"], 41)
        self.assertEqual(h["n_embd_kv"], 512)      # 2 heads x 256
        self.assertEqual(h["kv_layers"], 11)       # ceil(41/4) hibrido
        self.assertGreater(h["pesos_bytes"], 9e9)  # >9 GB

    def test_f2_bytes_exatos_drift_tabela(self):
        import mecanica
        h = mecanica.ler_header_gguf(self.path)
        self.assertLessEqual(h["drift_tabela"], 0.02)

    def test_f2_envelope_gguf_header(self):
        import mecanica
        env = mecanica.orcamentar_gguf(self.path, ctx=32768,
                                       kv_quant="q4_0", mtp=0, **BOARD)
        self.assertEqual(env["fonte_pesos"], "gguf_header")
        # 10665 + 208 (KV) + 900 (overhead) = 11773 < 12955 util => estreita
        self.assertEqual(env["veredito"], "cabe_margem_estreita")


class TestVereditosLimites(unittest.TestCase):
    """F5/F6 — nao_cabe, offload, reflexo, dense."""

    def test_f5_nao_cabe_35b_f16_estoura_ram(self):
        import mecanica
        env = mecanica.orcamentar_spec(
            params_b=35.0, quant="F16", arch="qwen3.6-35b-a3b",
            ctx=262144, kv_quant="f16", mtp=0, **BOARD)
        self.assertEqual(env["veredito"], "nao_cabe")
        self.assertEqual(env["ram_gate"], "estoura")

    def test_moe_oversize_offload_para_ram(self):
        # 35B IQ2_XXS @262k: pesos 9023 + KV f16 5905 = 14928 MB
        # => estoura util 12955 mas cabe na RAM 26952 => cabe_com_offload
        # (doutrina gm-vWGhX3aeFcg D1/D5: MoE oversize = slot throughput)
        import mecanica
        env = mecanica.orcamentar_spec(
            params_b=35.0, quant="IQ2_XXS", arch="qwen3.6-35b-a3b",
            ctx=262144, kv_quant="f16", mtp=0, **BOARD)
        self.assertEqual(env["veredito"], "cabe_com_offload")
        self.assertEqual(env["classe_slot"], "throughput")

    def test_offload_cabe_na_ram(self):
        import mecanica
        # 27B IQ3XXS @131k: KV 2416 MB => total 14136 > util 12955,
        # mas 14136-900(pesos+kv+mtp) cabe na RAM com headroom
        env = mecanica.orcamentar_spec(
            params_b=27.0, quant="IQ3_XXS", arch="qwen3.8-27b",
            ctx=131072, kv_quant="q4_0", mtp=0, **BOARD)
        self.assertEqual(env["veredito"], "cabe_com_offload")
        self.assertEqual(env["classe_slot"], "throughput")

    def test_f6_reflexo_pequeno_residente(self):
        import mecanica
        env = mecanica.orcamentar_spec(
            params_b=1.2, quant="Q4_K_M", n_layers=16, n_embd_kv=512,
            ctx=32768, kv_quant="q4_0", mtp=0, **BOARD)
        self.assertEqual(env["veredito"], "cabe")
        self.assertEqual(env["classe_slot"], "reflexo")

    def test_f6_dense_grande_residente_com_folga(self):
        import mecanica
        env = mecanica.orcamentar_spec(
            params_b=8.0, quant="Q4_K_M", n_layers=36, n_embd_kv=1024,
            ctx=32768, kv_quant="q4_0", mtp=0, **BOARD)
        self.assertEqual(env["veredito"], "cabe")
        self.assertEqual(env["classe_slot"], "dense")


class TestGBNF(unittest.TestCase):
    """F4 — saida tipada casando 100% com schema.gbnf."""

    @classmethod
    def setUpClass(cls):
        cls.grammar = _compilar_grammar()
        import mecanica
        cls.envs = [
            mecanica.orcamentar_spec(params_b=27.0, quant="IQ3_XXS",
                                     arch="qwen3.8-27b", ctx=32768,
                                     kv_quant="q4_0", mtp=3, **BOARD),
            mecanica.orcamentar_spec(params_b=1.2, quant="Q4_K_M",
                                     n_layers=16, n_embd_kv=512, ctx=8192,
                                     kv_quant="f16", mtp=0, **BOARD),
        ]
        if GGUF_35B.exists():
            cls.envs.append(mecanica.orcamentar_gguf(
                GGUF_35B, ctx=4096, kv_quant="q4_0", mtp=0, **BOARD))

    def test_f4_envelopes_casam(self):
        for env in self.envs:
            with self.subTest(veredito=env["veredito"]):
                self.assertTrue(
                    self.grammar.match(json.dumps(env, ensure_ascii=True)),
                    f"envelope fora da gramatica: {env['veredito']}")

    def test_f4_mutacao_quebra_gramatica(self):
        ruim = dict(self.envs[0])
        ruim["veredito"] = "cabe!"  # fora do enum
        self.assertFalse(
            self.grammar.match(json.dumps(ruim, ensure_ascii=True)))


class TestFailClosed(unittest.TestCase):
    """F7 — entrada incompleta/invalida NAO gera veredito."""

    def test_sem_n_embd_kv(self):
        import mecanica
        with self.assertRaises(ValueError) as ctx:
            mecanica.orcamentar_spec(params_b=9.0, quant="Q4_K_M",
                                     n_layers=36, ctx=4096, kv_quant="q4_0",
                                     mtp=0, **BOARD)
        self.assertIn("n_embd_kv", str(ctx.exception))

    def test_quant_desconhecido(self):
        import mecanica
        with self.assertRaises(ValueError) as ctx:
            mecanica.orcamentar_spec(params_b=9.0, quant="QQ9",
                                     n_layers=36, n_embd_kv=1024,
                                     ctx=4096, kv_quant="q4_0", mtp=0,
                                     **BOARD)
        self.assertIn("quant", str(ctx.exception).lower())

    def test_gguf_inexistente(self):
        r = subprocess.run(
            [sys.executable, str(MECANICA), "--gguf",
             "/tmp/nao-existe.gguf", "--ctx", "4096"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)


class TestCLI(unittest.TestCase):
    """stdout real do CLI: caso default = contrato 27B + self-check GBNF."""

    def test_cli_default_caso_27b(self):
        r = subprocess.run([sys.executable, str(MECANICA)],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        env = json.loads(r.stdout)
        self.assertEqual(env["veredito"], "cabe_margem_estreita")
        self.assertEqual(env["classe_slot"], "throughput")
        grammar = _compilar_grammar()
        self.assertTrue(grammar.match(r.stdout.strip()))

    def test_selftest(self):
        r = subprocess.run([sys.executable, str(MECANICA), "--selftest"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("SELFTEST", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
