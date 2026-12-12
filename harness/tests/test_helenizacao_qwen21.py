#!/usr/bin/env python3
"""TDD write-first — helenização qwen-image-2.1 v2.0.0 (Hefesto packet
2026-09-25): 7 checks do packet + integridade do quarteto R77. As 6 claims
refutadas (A1-A6) devem sumir; o medido empiricamente na Vega Pro VII 16GB
deve entrar."""
import json
import re
import unittest
from pathlib import Path

SKILL_DIR = Path("{{HOME}}/.config/opencode/skills/qwen-image-2.1")
REGISTRY = Path("{{WORKSPACE}}/harness/registry.json")
APRENDIZADO_H3 = Path("{{WORKSPACE}}/cerebro com IA/aprendizados/"
                      "2026-09-25-qwen21-h3-cadeia-livre.md")


def skill_md():
    return (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")


class TestHelenizacaoQwen21(unittest.TestCase):

    def test_01_skill_declara_v2_0_0(self):
        m = re.search(r"^metadata:.*?^\s+version:\s*(\S+)", skill_md(),
                      re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m, "frontmatter metadata.version ausente")
        self.assertEqual(m.group(1), "2.0.0", "skill não declara 2.0.0")

    def test_02_nao_contem_claim_vram_refutada(self):
        self.assertNotIn("24-36GB", skill_md(), "claim A1 refutada ainda presente")

    def test_03_nao_contem_claim_licenca_refutada(self):
        self.assertNotIn("exige licença separada", skill_md(),
                         "claim A2 refutada ainda presente")

    def test_04_contem_cfg_1_0_e_regra_image_1_base(self):
        text = skill_md()
        self.assertIn("cfg 1.0", text, "cfg 1.0 ausente")
        self.assertIn("image 1 = base", text, "regra de ouro E-001 ausente")

    def test_05_workflow_t2i_vega_7_nos_oficial(self):
        wf = json.loads((SKILL_DIR / "workflows" / "qwen21_t2i_vega.json")
                        .read_text(encoding="utf-8"))
        nodes = [v["class_type"] for v in wf.values()]
        self.assertEqual(len(wf), 7, f"esperado 7 nós, achado {len(wf)}")
        self.assertIn("TextEncodeQwenImage21", nodes)
        self.assertNotIn("ModelSamplingAuraFlow", nodes)
        self.assertNotIn("CLIPTextEncode", nodes)
        unet = json.dumps(wf)
        self.assertIn("bf16", unet, "DiT bf16 ausente do workflow")

    def test_06_workflow_edit_vega_existe_e_parseavel(self):
        p = SKILL_DIR / "workflows" / "qwen21_edit_vega.json"
        self.assertTrue(p.exists(), "qwen21_edit_vega.json ausente")
        wf = json.loads(p.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(wf), 7, "edit workflow com nós demais a menos")

    def test_07_registry_contem_skill_e_categoria(self):
        reg = json.loads(REGISTRY.read_text(encoding="utf-8"))
        entries = [s for s in reg.get("skills", []) if s.get("name") == "qwen-image-2.1"]
        self.assertEqual(len(entries), 1, "skill duplicada ou ausente no registry")
        self.assertEqual(entries[0].get("category"), "motor")
        self.assertEqual(entries[0].get("version"), "2.0.0")

    def test_08_workflow_int8_variante_existe(self):
        p = SKILL_DIR / "workflows" / "qwen21_t2i_int8.json"
        self.assertTrue(p.exists(), "qwen21_t2i_int8.json ausente")
        wf = json.loads(p.read_text(encoding="utf-8"))
        self.assertIn("int8_convrot", json.dumps(wf))

    def test_09_numeros_medidos_presentes(self):
        text = skill_md()
        self.assertIn("6.3 min", text, "tempo medido 1024x1024 ausente")
        self.assertIn("10.2", text, "pico VRAM medido ausente")

    def test_10_gabarito_sem_constraint_licenca_refutada(self):
        gab = json.loads((SKILL_DIR / "gabarito.json").read_text(encoding="utf-8"))
        cons = json.dumps(gab.get("constraints", {}))
        self.assertNotIn("requires-separate-license", cons,
                         "gabarito ainda trava licença de saídas (A2)")

    def test_11_aprendizado_h3_cadeia_existe(self):
        self.assertTrue(APRENDIZADO_H3.exists(),
                        "aprendizado E-015..E-017 ausente")

    def test_12_conceito_atualizado_v2(self):
        text = (SKILL_DIR / "conceito.md").read_text(encoding="utf-8")
        self.assertIn("version: 2.0.0", text, "conceito.md não atualizado")


if __name__ == "__main__":
    unittest.main(verbosity=2)
