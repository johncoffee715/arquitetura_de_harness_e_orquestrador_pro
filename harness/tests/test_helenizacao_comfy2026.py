#!/usr/bin/env python3
"""TDD write-first — helenização ComfyUI 2026 (4 skills: controlnet-comfyui,
treinar-lora, inpaint-outpaint, batch-comfyui). R14 (c)/(d)."""
import json
import re
import unittest
from pathlib import Path

SKILLS = Path("{{WORKSPACE}}/programas de apoio/opencode/config/opencode/skills")
REGISTRY = Path("{{WORKSPACE}}/harness/registry.json")
NOVAS = ["controlnet-comfyui", "treinar-lora", "inpaint-outpaint", "batch-comfyui"]
TRIADE = ["SKILL.md", "conceito.md", "gabarito.json", "mecanica.md"]

TAGS_ESPERADAS = {
    "controlnet-comfyui": ["controlnet", "comfyui", "canny", "pose"],
    "treinar-lora": ["lora", "treinamento", "ai-toolkit", "dataset"],
    "inpaint-outpaint": ["inpaint", "outpaint", "mask", "preservacao"],
    "batch-comfyui": ["batch", "comfyui", "sam3", "automacao"],
}

CONCEITO_HAS = {
    "controlnet-comfyui": ["arquiteturas", "peso", "preprocessor", "resize"],
    "treinar-lora": ["diffusers", "token", "passos", "overcooked"],
    "inpaint-outpaint": ["máscara", "stitch", "resolu", "outpaint"],
    "batch-comfyui": ["batch", "sam3", "grow", "incremental"],
}


def registry_lists():
    if not REGISTRY.exists():
        return {"skills": []}
    reg = json.loads(REGISTRY.read_text(encoding="utf-8"))
    return reg


class TestHelenizacaoComfy2026(unittest.TestCase):
    def test_01_skills_existem_no_filesystem(self):
        for name in NOVAS:
            for f in TRIADE:
                p = SKILLS / name / f
                self.assertTrue(p.exists(), f"{name}/{f} ausente")
                self.assertGreater(p.stat().st_size, 400, f"{name}/{f} vazio demais")

    def test_02_frontmatter_parseavel_e_completo(self):
        for name in NOVAS:
            text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---"), f"{name}: sem frontmatter")
            for campo in ["name:", "description:", "mode:", "tags:", "origin:", "metadata:"]:
                self.assertIn(campo, text, f"{name}: campo {campo} ausente")

    def test_03_tags_csv_cobrem_essencia(self):
        for name, termos in TAGS_ESPERADAS.items():
            text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8").lower()
            m = re.search(r"^tags:\s*(.+)$", text, re.MULTILINE)
            self.assertIsNotNone(m, f"{name}: tags ausente")
            tags = m.group(1)
            for t in termos:
                self.assertIn(t, tags, f"{name}: tag '{t}' ausente")

    def test_04_gabarito_json_valido(self):
        for name in NOVAS:
            gab = json.loads((SKILLS / name / "gabarito.json").read_text(encoding="utf-8"))
            self.assertEqual(gab.get("skill"), name)
            self.assertIn("gfor", gab)
            self.assertTrue(gab["gfor"].get("tríade_r77") == TRIADE or
                            gab["gfor"].get("tríade_r77") == ["SKILL.md", "conceito.md", "gabarito.json", "mecanica.md"],
                            f"{name}: tríade R77 incorreta no gabarito")

    def test_05_conceito_contem_proteina_logica(self):
        for name, termos in CONCEITO_HAS.items():
            text = (SKILLS / name / "conceito.md").read_text(encoding="utf-8").lower()
            for t in termos:
                self.assertIn(t, text, f"{name}: conceito sem '{t}'")

    def test_06_registry_v2_contem_as_4(self):
        reg = registry_lists()
        names = [s["name"] for s in reg.get("skills", []) if isinstance(s, dict)]
        for name in NOVAS:
            self.assertIn(name, names, f"{name} ausente do registry v2")

    def test_07_nao_duplicou_skills_existentes(self):
        reg = registry_lists()
        names = [s["name"] for s in reg.get("skills", []) if isinstance(s, dict)]
        # skills existentes que NÃO devem ter sido duplicadas
        for existente in ["qwen-image-2.1", "video-local", "porta-modelo", "porta-engine",
                          "fotografo", "crivo-padrao", "jev-eval", "modo-jev", "extrator-gliner"]:
            count = names.count(existente)
            self.assertEqual(count, 1, f"{existente}: {count} ocorrências (duplicada?)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
