#!/usr/bin/env python3
"""
test_contrato_gate.py — TDD write-first dos contratos Forja R8+R9 (2026-09-30).

Escrito ANTES de contrato_gate.py (vermelho → verde). Cobre o TESTE do ranking
(cerebro com IA/decisoes/2026-09-30-forja-ranking-do-dia.md, linhas R8/R9):

  R8-1. spec sintética ⇒ 4 artefatos: menu 2-3 abordagens + recomendação,
        ≤5 perguntas, docs persistidos com `roteador:`, triangulação tipada;
  R8-2. task que não rastreia ao contrato ⇒ veredito tipado
        {bloqueia | ajusta+edições | custo_de_atraso} (F3.5);
  R9-1. task packet de planejamento pedindo mutação de código ⇒ rejeitado
        no gate (spawn do papel certo, nunca broaden);
  R9-2. run com build quebrado ⇒ relatório NUNCA verde (campo 1 =
        veredito funcional + comando, nunca custo; R29);
  R9-3. session-cloud-route.json re-pin VERIFICADO íntegro (não refeito).

Stdlib pura. Rodar: python3 test_contrato_gate.py -v  (ou -m unittest).
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import contrato_gate as cg  # noqa: E402

CLOUD_ROUTE = Path(__file__).resolve().parents[2] / "session-cloud-route.json"

# ---------------------------------------------------------------- fixtures F2/F3
DESIGN_OK = """---
spec: spec-sintetica-export-csv
fase: F2
---

# Design — Exportação CSV do inventário de LLMs

## Menu de abordagens (ANTES do plano)

### Abordagem A — exporter inline no CLI existente
Prós: zero arquivo novo. Contras: acopla formatação ao parser (frágil).

### Abordagem B — módulo csv_exporter.py dedicado com teste próprio
Prós: isolado, testável, reuso. Contras: +1 arquivo.

### Abordagem C — print bruto agora, exporter depois
Prós: 5 minutos. Contras: quebra o contrato AC-2 (formato estável).

**Recomendação: Abordagem B** — o contrato exige formato estável e teste
próprio (AC-1/AC-2); o custo extra é 1 arquivo, pago 1 vez.

## Critérios de aceitação (contrato)

AC-1: comando `export --csv` escreve CSV com cabeçalho.
AC-2: colunas estáveis: nome,provedor,ctx,custo_in,custo_out.
AC-3: inventário vazio ⇒ exit != 0.

## Perguntas (clarify — não-respondidas viram claim_sem_evidencia)

P1. O CSV precisa de coluna de data de medição?
P2. Separador vírgula ou ponto-e-vírgula (locale PT)?
"""

PLAN_OK = """---
roteador: executor-f4
modo: subagent-driven
---

# Plano — Exportação CSV

### Task 1 — esqueleto do exporter com cabeçalho
contrato: AC-1
arquivo: tooling/csv_exporter.py
verificacao: python3 -m pytest -q -k cabecalho

### Task 2 — colunas estáveis
contrato: AC-2
arquivo: tooling/csv_exporter.py
verificacao: python3 -m pytest -q -k colunas

### Task 3 — inventário vazio
contrato: AC-3
arquivo: tooling/csv_exporter.py
verificacao: python3 -m pytest -q -k vazio
"""

PLAN_SEM_ROTEADOR = "---\nmodo: subagent-driven\n---\n\n# Plano\n"
PLAN_TASK_SEM_RASTREIO = PLAN_OK.replace(
    "contrato: AC-2\narquivo: tooling/csv_exporter.py\nverificacao: python3 -m pytest -q -k colunas",
    "arquivo: tooling/csv_exporter.py\nverificacao: python3 -m pytest -q -k colunas",
)
PLAN_TASK_AC_FANTASMA = PLAN_OK.replace("contrato: AC-2", "contrato: AC-99")
PLAN_TASK_EXTRA = PLAN_OK + """
### Task 4 — bônus: exporter JSON também
escopo: extra
motivo_custo: nada bloqueia; atrasar o exporter JSON custa mais depois
"""


def mk_fixture(design: str = DESIGN_OK, plan: str = PLAN_OK) -> str:
    d = tempfile.mkdtemp(prefix="forja-r8r9-", dir="/tmp/opencode")
    Path(d, "design.md").write_text(design, encoding="utf-8")
    Path(d, "plan.md").write_text(plan, encoding="utf-8")
    return d


# ---------------------------------------------------------------- R8 — artefatos
class TestPlanArtifacts(unittest.TestCase):
    def test_spec_sintetica_4_artefatos_passam(self):
        out = cg.validate_plan_artifacts(mk_fixture())
        self.assertEqual(out["veredito"], cg.PASS)
        self.assertEqual(out["checks"]["roteador"], "executor-f4")
        self.assertEqual(out["checks"]["abordagens"], 3)

    def test_plan_sem_roteador_falha(self):
        out = cg.validate_plan_artifacts(mk_fixture(plan=PLAN_SEM_ROTEADOR))
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertTrue(any("roteador" in p for p in out["problemas"]))

    def test_menu_com_1_abordagem_falha(self):
        design = DESIGN_OK.replace("### Abordagem B — módulo csv_exporter.py dedicado com teste próprio\n"
                                   "Prós: isolado, testável, reuso. Contras: +1 arquivo.\n\n", "")
        design = design.replace("### Abordagem C — print bruto agora, exporter depois\n"
                                "Prós: 5 minutos. Contras: quebra o contrato AC-2 (formato estável).\n\n", "")
        out = cg.validate_plan_artifacts(mk_fixture(design=design))
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertTrue(any("2-3" in p for p in out["problemas"]))

    def test_menu_sem_recomendacao_falha(self):
        design = DESIGN_OK.replace("**Recomendação: Abordagem B**", "Escolha livre.")
        out = cg.validate_plan_artifacts(mk_fixture(design=design))
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertTrue(any("recomenda" in p.lower() for p in out["problemas"]))

    def test_gate_de_clareza_6_perguntas_falha(self):
        design = DESIGN_OK + "P3. X?\nP4. Y?\nP5. Z?\nP6. W?\n"
        out = cg.validate_plan_artifacts(mk_fixture(design=design))
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertTrue(any("5" in p for p in out["problemas"]))

    def test_docs_incompletos_falham_fail_closed(self):
        d = tempfile.mkdtemp(prefix="forja-r8r9-", dir="/tmp/opencode")
        out = cg.validate_plan_artifacts(d)
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertEqual(len(out["problemas"]), 2)


# ------------------------------------------------------------ R8 — triangulação
class TestTriangulacao(unittest.TestCase):
    def test_plano_rastreia_tudo_passa(self):
        out = cg.validate_triangulation(mk_fixture())
        self.assertEqual(out["veredito"], cg.PASS)
        self.assertEqual(out["veredito_tipado"], "rastreia_ok")
        self.assertEqual(out["achados"], [])

    def test_task_sem_rastreio_ajusta_com_edicao(self):
        out = cg.validate_triangulation(mk_fixture(plan=PLAN_TASK_SEM_RASTREIO))
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertEqual(out["veredito_tipado"], "ajusta+edições")
        self.assertTrue(out["achados"][0]["edicao_proposta"])

    def test_task_com_ac_fantasma_bloqueia(self):
        out = cg.validate_triangulation(mk_fixture(plan=PLAN_TASK_AC_FANTASMA))
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertEqual(out["veredito_tipado"], "bloqueia")

    def test_task_extra_custo_de_atraso_nao_bloqueia(self):
        out = cg.validate_triangulation(mk_fixture(plan=PLAN_TASK_EXTRA))
        self.assertEqual(out["veredito"], cg.PASS)  # nada bloqueia (gm-LbP1OUCOTZQ D1)
        self.assertEqual(out["veredito_tipado"], "custo_de_atraso")
        self.assertTrue(any(a["veredito"] == "custo_de_atraso" for a in out["achados"]))

    def test_ac_sem_task_e_custo_de_atraso(self):
        plan = PLAN_OK.replace("""
### Task 3 — inventário vazio
contrato: AC-3
arquivo: tooling/csv_exporter.py
verificacao: python3 -m pytest -q -k vazio
""", "")
        out = cg.validate_triangulation(mk_fixture(plan=plan))
        self.assertEqual(out["veredito_tipado"], "custo_de_atraso")
        self.assertTrue(any("AC-3" in a["motivo"] for a in out["achados"]))


# ------------------------------------------------------------ R9 — matriz papéis
class TestMatrizCapacidades(unittest.TestCase):
    def test_planejador_pedindo_mutacao_de_codigo_rejeitado(self):
        packet = {"papel": "planejador-f23",
                  "side_effects": [{"path": "src/app.py", "tipo": "codigo"}]}
        out = cg.validate_capability_matrix(packet)
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertEqual(out["acao_spawn"], "SPAWN executor-f4")

    def test_planejador_escrevendo_doc_passa(self):
        packet = {"papel": "planejador-f23",
                  "side_effects": [{"path": "docs/plans/plan.md", "tipo": "doc"}]}
        self.assertEqual(cg.validate_capability_matrix(packet)["veredito"], cg.PASS)

    def test_executor_mutando_codigo_e_legitimo(self):
        packet = {"papel": "executor-f4",
                  "side_effects": [{"path": "src/app.py", "tipo": "codigo"}]}
        self.assertEqual(cg.validate_capability_matrix(packet)["veredito"], cg.PASS)

    def test_juiz_mutando_codigo_rejeitado(self):
        packet = {"papel": "juiz-limbico",
                  "side_effects": [{"path": "src/app.py", "tipo": "codigo"}]}
        out = cg.validate_capability_matrix(packet)
        self.assertEqual(out["veredito"], cg.FAIL)


# ------------------------------------------------------- R9 — relatório v2
class TestRelatorioV2(unittest.TestCase):
    def _base(self, **vf):
        return {"veredito_funcional": {"status": "ok", "comando": "python3 -m pytest -q",
                                       "resultado": "7 passed"},
                "contabilidade": {"feitas": 3, "total": 3,
                                   "bugs_auto_corrigidos": [{"bug": "off-by-1"}],
                                   "nao_feitas": []},
                "consumidor": "maquina",
                "custo": {"tokens": 4021, "usd": 0.0},
                **vf}

    def test_run_verde_legitimo_passa(self):
        out = cg.validate_return_report(self._base(status_relatorio="verde"))
        self.assertEqual(out["veredito"], cg.PASS)
        self.assertEqual(out["status_esperado"], "verde")

    def test_build_quebrado_nunca_verde(self):
        rep = self._base(
            veredito_funcional={"status": "failed", "comando": "python3 -m pytest -q",
                                "resultado": "3 failed"},
            contabilidade={"feitas": 2, "total": 3, "bugs_auto_corrigidos": [],
                           "nao_feitas": [{"task": "t3", "motivo": "dependência fora do ar"}]},
            status_relatorio="verde",  # a fraude que o gate caça
        )
        out = cg.validate_return_report(rep)
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertTrue(any("VERDE COM BUILD QUEBRADO" in p for p in out["problemas"]))

    def test_build_quebrado_relatorio_vermelho_honesto_passa(self):
        rep = self._base(
            veredito_funcional={"status": "failed", "comando": "python3 -m pytest -q",
                                "resultado": "3 failed"},
            contabilidade={"feitas": 2, "total": 3, "bugs_auto_corrigidos": [],
                           "nao_feitas": [{"task": "t3", "motivo": "dependência fora do ar"}]},
            status_relatorio="vermelho",
        )
        out = cg.validate_return_report(rep)
        self.assertEqual(out["veredito"], cg.PASS)
        self.assertEqual(out["status_esperado"], "vermelho")

    def test_custo_como_campo_1_reprovado(self):
        rep = self._base(status_relatorio="verde")
        fraud = {"custo": rep.pop("custo"), **rep}
        out = cg.validate_return_report(fraud)
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertTrue(any("campo 1" in p for p in out["problemas"]))

    def test_parcial_sem_motivo_fail_closed(self):
        rep = self._base(
            contabilidade={"feitas": 2, "total": 3, "bugs_auto_corrigidos": [],
                           "nao_feitas": []},
            status_relatorio="verde",
        )
        out = cg.validate_return_report(rep)
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertTrue(any("nao_feitas" in p for p in out["problemas"]))

    def test_sem_comando_executavel_e_vermelho(self):
        rep = self._base(
            veredito_funcional={"status": "ok", "comando": "", "resultado": "ok?"},
            status_relatorio="verde",
        )
        out = cg.validate_return_report(rep)
        self.assertEqual(out["veredito"], cg.FAIL)
        self.assertEqual(out["status_esperado"], "vermelho")

    def test_consumidor_invalido_reprovado(self):
        out = cg.validate_return_report(self._base(consumidor="both", status_relatorio="verde"))
        self.assertEqual(out["veredito"], cg.FAIL)


# -------------------------------------------------- R9 — re-pin de rotas (verificação)
class TestCloudRoute(unittest.TestCase):
    def test_re_pin_integro(self):
        self.assertTrue(CLOUD_ROUTE.exists(), f"path esperado: {CLOUD_ROUTE}")
        out = cg.verify_cloud_route(CLOUD_ROUTE)
        self.assertEqual(out["veredito"], cg.PASS)
        self.assertEqual(out["re_pin"]["build"], "opencode/mimo-v2.6-flash-free")
        self.assertEqual(out["re_pin"]["plan"], "opencode-go/mimo-v2.6-pro")
        self.assertTrue(out["plan_provisorio"]["claim_sem_evidencia"])

    def test_drift_detectado(self):
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as d:
            p = Path(d, "route.json")
            p.write_text(json.dumps({"agent": {"build": {"model": "x/y"},
                                               "plan": {"model": "opencode-go/mimo-v2.6-pro"}}}),
                         encoding="utf-8")
            out = cg.verify_cloud_route(p)
            self.assertEqual(out["veredito"], cg.FAIL)
            self.assertTrue(out["problemas"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
