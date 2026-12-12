#!/usr/bin/env python3
"""TDD write-first — R14 modo MIX (2026-09-21): 3 GAPs helenizados.

Artefatos: vídeo Jev (modo-jev), vídeo+texto GLiNER 2.5 (extrator-gliner),
vídeo+texto Qwen-Image-2.1 (qwen-image-2.1).

Exigências (F3 plano):
  1. skill modo-jev — inferência paralela System One (fork llama.cpp parallel-decision).
  2. skill extrator-gliner — extração de entidades GLiNER 2.5 (Apache-2.0, <300M).
  3. skill qwen-image-2.1 — geração/edição de imagem RGBA nativo (7B, quant 5/6/8-bit).

Cada skill DEVE ter tríade R77: SKILL.md + conceito.md + gabarito.json + mecanica.md,
frontmatter parseável, tags CSV, gabarito JSON válido, e estar no registry v2.
"""

import json
import re
import sys
import unittest
from pathlib import Path

HARNESS = Path(__file__).resolve().parent.parent
REGISTRY = HARNESS / "registry.json"
CONFIG_DIR = Path.home() / ".config" / "opencode"
SKILLS_DIR = CONFIG_DIR / "skills"

GAPS = {
    "modo-jev": {
        "tags_expected": ["paralelo", "jev", "llama-cpp", "system1"],
        "conceito_has": ["logits", "divergem", "kv"],
    },
    "extrator-gliner": {
        "tags_expected": ["extracao", "ner", "gliner", "pii"],
        "conceito_has": ["spans", "rela", "inten"],
    },
    "qwen-image-2.1": {
        "tags_expected": ["image-gen", "rgba", "qwen", "difusao"],
        "conceito_has": ["rgba", "refer", "masc"],
    },
}


def parse_frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n?", text, re.DOTALL)
    if not m:
        raise AssertionError(f"{path}: frontmatter YAML ausente (--- obrigatório)")
    import yaml
    data = yaml.safe_load(m.group(1))
    if not isinstance(data, dict):
        raise AssertionError(f"{path}: frontmatter deve ser mapeamento YAML")
    return data


def tags_as_set(fm: dict) -> set:
    raw = fm.get("tags", [])
    if isinstance(raw, str):
        return {t.strip().lower() for t in raw.split(",") if t.strip()}
    if isinstance(raw, list):
        return {str(t).strip().lower() for t in raw if str(t).strip()}
    return set()


class TestHelenizacaoMix(unittest.TestCase):

    def test_01_skills_existem_no_filesystem(self):
        for name in GAPS:
            skill_dir = SKILLS_DIR / name
            self.assertTrue(skill_dir.is_dir(), f"{name}: diretório ausente")
            for f in ("SKILL.md", "conceito.md", "gabarito.json", "mecanica.md"):
                self.assertTrue((skill_dir / f).is_file(), f"{name}/{f} ausente")
                self.assertGreater((skill_dir / f).stat().st_size, 0, f"{name}/{f} vazio")

    def test_02_frontmatter_parseavel_e_completo(self):
        for name in GAPS:
            fm = parse_frontmatter(SKILLS_DIR / name / "SKILL.md")
            for field in ("name", "description", "mode", "tags", "origin", "metadata"):
                self.assertIn(field, fm, f"{name}: frontmatter sem '{field}'")
            self.assertEqual(fm["name"], name, f"{name}: name != dir")

    def test_03_tags_csv_cobrem_essencia(self):
        for name, spec in GAPS.items():
            fm = parse_frontmatter(SKILLS_DIR / name / "SKILL.md")
            tags = tags_as_set(fm)
            for tag in spec["tags_expected"]:
                self.assertTrue(
                    any(tag in t for t in tags),
                    f"{name}: tag '{tag}' ausente (tags={sorted(tags)})",
                )

    def test_04_gabarito_json_valido(self):
        for name in GAPS:
            g = SKILLS_DIR / name / "gabarito.json"
            data = json.loads(g.read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict, f"{name}: gabarito não é dict")
            self.assertGreater(len(data), 0, f"{name}: gabarito vazio")

    def test_05_conceito_contem_proteina_logica(self):
        for name, spec in GAPS.items():
            text = (SKILLS_DIR / name / "conceito.md").read_text(encoding="utf-8").lower()
            for kw in spec["conceito_has"]:
                self.assertIn(kw, text, f"{name}/conceito.md: sem '{kw}'")

    def test_06_registry_v2_contem_as_3(self):
        self.assertTrue(REGISTRY.exists(), "registry.json não existe — rode rebuild")
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
        names = {s.get("name") for s in data.get("skills", []) if isinstance(s, dict)}
        for name in GAPS:
            self.assertIn(name, names, f"{name}: ausente no registry v2")

    def test_07_nao_duplicou_jev_eval(self):
        """jev-eval é skill distinta (roteador de tools) — não pode ter sido sobrescrita."""
        jev_eval = SKILLS_DIR / "jev-eval" / "SKILL.md"
        self.assertTrue(jev_eval.is_file(), "jev-eval/SKILL.md sumiu (duplicação indevida)")
        text = jev_eval.read_text(encoding="utf-8")
        self.assertIn("jev-eval", text, "jev-eval: conteúdo não confere")


if __name__ == "__main__":
    unittest.main(verbosity=2)
