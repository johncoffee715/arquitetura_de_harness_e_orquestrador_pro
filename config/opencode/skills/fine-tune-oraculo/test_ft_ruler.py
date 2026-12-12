#!/usr/bin/env python3
"""test_ft_ruler.py — bateria TDD do ft-ruler.py (skill fine-tune-oraculo, quarteto R85).

Contrato testado (CLI real, via subprocess — nada de import mágico):
  congelar: golden válida → envelope ft-ruler.json {versao_ruler, ts_congelamento,
    objetivo, golden_qa, hash_congelado}; re-congelar sem --refazer RECUSA;
    golden vazia/item sem critério = RECUSA_ESCOPO.
  julgar: compara resultados contra o golden congelado → veredito categorical R28
    por item + agregado em escala R34 (0.0000001–100); envelope incompleto,
    hash adulterado, campo faltando ou dados ilegíveis = NAO_VERIFICADO
    fail-closed, NUNCA exceção.

Provenance: helenizado de Sandeco 2026-09-28 (aula fine-tuning, id03d73qImY),
deltas em aprendizados/2026-09-28_hefesto-4videos-deltas.md.
Todo estado em tmp_path — zero estado real (R29 evidência fresca).
"""
import json
import subprocess
import sys
from pathlib import Path

RULER = Path(__file__).resolve().parent / "ft-ruler.py"
GBNF = Path(__file__).resolve().parent / "ruler-veredito.gbnf"
SCHEMA = Path(__file__).resolve().parent / "ft-ruler.schema.json"

ORDEM_CHAVES_JULGAMENTO = [
    "veredito", "nota_r34", "ts_julgamento", "hash_congelado",
    "total_itens", "aprovados", "reprovados", "nao_verificados",
    "recusas_escopo", "itens",
]
VEREDITOS = {"APROVADO_CATEGORICO", "REPROVADO_CATEGORICO",
             "NAO_VERIFICADO", "RECUSA_ESCOPO"}


def run_cli(*args):
    """Roda o CLI real com paths — o contrato é a linha de comando."""
    return subprocess.run(
        [sys.executable, str(RULER), *[str(a) for a in args]],
        capture_output=True, text=True, timeout=60)


def golden_boa(tmp_path, n=2):
    items = [
        {"id": f"q{i+1}",
         "pergunta": f"pergunta {i+1} do oráculo?",
         "resposta_ideal": f"resposta ideal {i+1} com detalhe",
         "criterios": [f"criterio_{i+1}_a", f"criterio_{i+1}_b"]}
        for i in range(n)
    ]
    p = tmp_path / "golden.json"
    p.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return p


def congelar(tmp_path, golden, nota="obj test", refazer=False):
    env = tmp_path / "ft-ruler.json"
    args = ["congelar", "--golden", golden, "--nota", nota, "--envelope", env]
    if refazer:
        args.append("--refazer")
    return run_cli(*args), env


def julgar(tmp_path, resultados, envelope=None):
    env = envelope or (tmp_path / "ft-ruler.json")
    return run_cli("julgar", "--resultados", resultados, "--envelope", env)


def resultados(tmp_path, itens):
    p = tmp_path / "resultados.json"
    p.write_text(json.dumps({"itens": itens}, ensure_ascii=False), encoding="utf-8")
    return p


# ── congelar ─────────────────────────────────────────────────────────

def test_congelar_cria_envelope_completo(tmp_path):
    g = golden_boa(tmp_path)
    r, env = congelar(tmp_path, g, nota="oráculo responde decisões da casa")
    assert r.returncode == 0, r.stderr
    env_doc = json.loads(env.read_text(encoding="utf-8"))
    for campo in ("versao_ruler", "ts_congelamento", "objetivo",
                  "golden_qa", "hash_congelado"):
        assert campo in env_doc, f"campo faltando no envelope: {campo}"
    assert env_doc["objetivo"] == "oráculo responde decisões da casa"
    assert len(env_doc["golden_qa"]) == 2
    assert len(env_doc["hash_congelado"]) == 64  # sha256 hex
    int(env_doc["hash_congelado"], 16)  # hex válido


def test_recongelar_sem_refazer_falha_e_envelope_intacto(tmp_path):
    g = golden_boa(tmp_path)
    r1, env = congelar(tmp_path, g)
    assert r1.returncode == 0
    antes = env.read_text(encoding="utf-8")
    r2, _ = congelar(tmp_path, g, nota="tentativa de mexer na régua")
    assert r2.returncode != 0, "re-congelamento sem --refazer deve RECUSAR"
    assert "congelado" in (r2.stdout + r2.stderr).lower()
    assert env.read_text(encoding="utf-8") == antes, "envelope foi mutado!"


def test_recongelar_com_refazer_ok(tmp_path):
    g1 = golden_boa(tmp_path)
    r1, env = congelar(tmp_path, g1)
    assert r1.returncode == 0
    g2 = golden_boa(tmp_path, n=3)
    g2 = tmp_path / "golden.json"
    g2.write_text(json.dumps([
        {"id": "qx", "pergunta": "p", "resposta_ideal": "r", "criterios": ["c1"]},
    ], ensure_ascii=False), encoding="utf-8")
    r2, _ = congelar(tmp_path, g2, refazer=True)
    assert r2.returncode == 0, r2.stderr
    env_doc = json.loads(env.read_text(encoding="utf-8"))
    assert len(env_doc["golden_qa"]) == 1


def test_congelar_golden_vazio_recusa(tmp_path):
    g = tmp_path / "golden.json"
    g.write_text("[]", encoding="utf-8")
    env = tmp_path / "ft-ruler.json"
    r = run_cli("congelar", "--golden", g, "--nota", "x", "--envelope", env)
    assert r.returncode == 2, "golden vazia = RECUSA_ESCOPO (exit 2)"
    assert "RECUSA_ESCOPO" in (r.stdout + r.stderr)
    assert not env.exists(), "recusa não pode gravar envelope"


def test_congelar_item_sem_criterio_nem_resposta_recusa(tmp_path):
    g = tmp_path / "golden.json"
    g.write_text(json.dumps([
        {"id": "q1", "pergunta": "pergunta?", "criterios": ["ok"]},
        {"id": "q2", "pergunta": "pergunta 2?"},
    ], ensure_ascii=False), encoding="utf-8")
    env = tmp_path / "ft-ruler.json"
    r = run_cli("congelar", "--golden", g, "--nota", "x", "--envelope", env)
    assert r.returncode == 2, "item sem critério = golden fail-closed"
    assert not env.exists()


def test_congelar_golden_ilegivel_recusa(tmp_path):
    g = tmp_path / "golden.json"
    g.write_text("{isso não é json", encoding="utf-8")
    r = run_cli("congelar", "--golden", g, "--nota", "x",
                "--envelope", tmp_path / "ft-ruler.json")
    assert r.returncode == 2


# ── julgar: vereditos por item ──────────────────────────────────────

def test_julgar_aprovado_categorico_nota_100(tmp_path):
    g = golden_boa(tmp_path)
    r, env = congelar(tmp_path, g)
    assert r.returncode == 0
    res = resultados(tmp_path, [
        {"id": "q1", "resposta": "criterio_1_a e criterio_1_b presentes"},
        {"id": "q2", "resposta": "CRITERIO_2_A + criterio_2_b (case-insensitive)"},
    ])
    r = julgar(tmp_path, res)
    assert r.returncode == 0, r.stdout + r.stderr
    out = json.loads(r.stdout)
    assert out["veredito"] == "APROVADO_CATEGORICO"
    assert out["nota_r34"] == 100
    assert out["aprovados"] == 2 and out["total_itens"] == 2
    for item in out["itens"]:
        assert item["veredito"] == "APROVADO_CATEGORICO"


def test_julgar_reprovado_categorico_com_faltantes(tmp_path):
    g = golden_boa(tmp_path)
    congelar(tmp_path, g)
    res = resultados(tmp_path, [
        {"id": "q1", "resposta": "criterio_1_a só — falta o b"},
        {"id": "q2", "resposta": "criterio_2_a e criterio_2_b ok"},
    ])
    r = julgar(tmp_path, res)
    assert r.returncode == 1, "reprovado = exit 1"
    out = json.loads(r.stdout)
    assert out["veredito"] == "REPROVADO_CATEGORICO"
    item_q1 = next(i for i in out["itens"] if i["id"] == "q1")
    assert item_q1["veredito"] == "REPROVADO_CATEGORICO"
    assert "criterio_1_b" in item_q1["criterios_faltantes"]
    assert item_q1["criterios_ok"] == 1 and item_q1["criterios_total"] == 2
    assert out["aprovados"] == 1 and out["reprovados"] == 1


def test_julgar_piso_r34_nunca_zero(tmp_path):
    g = golden_boa(tmp_path)
    congelar(tmp_path, g)
    res = resultados(tmp_path, [
        {"id": "q1", "resposta": "nada relevante"},
        {"id": "q2", "resposta": "tampouco"},
    ])
    r = julgar(tmp_path, res)
    assert r.returncode == 1
    out = json.loads(r.stdout)
    assert out["nota_r34"] == 0.0000001, "piso R34 — nota nunca é zero"


def test_nota_r34_sempre_no_range_r34(tmp_path):
    g = golden_boa(tmp_path, n=4)
    congelar(tmp_path, g)
    res = resultados(tmp_path, [
        {"id": "q1", "resposta": "criterio_1_a criterio_1_b"},
        {"id": "q2", "resposta": "criterio_2_a criterio_2_b"},
        {"id": "q3", "resposta": "sem nada"},
        {"id": "q4", "resposta": "criterio_4_a criterio_4_b"},
    ])
    r = julgar(tmp_path, res)
    out = json.loads(r.stdout)
    assert 0.0000001 <= out["nota_r34"] <= 100
    assert out["nota_r34"] == 75.0  # 3/4 aprovados


# ── julgar: fail-closed (nunca exceção) ──────────────────────────────

def test_julgar_envelope_campo_faltando_nao_verificado(tmp_path):
    g = golden_boa(tmp_path)
    congelar(tmp_path, g)
    env = tmp_path / "ft-ruler.json"
    doc = json.loads(env.read_text(encoding="utf-8"))
    del doc["objetivo"]  # campo faltando
    env.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    res = resultados(tmp_path, [{"id": "q1", "resposta": "criterio_1_a criterio_1_b"}])
    r = julgar(tmp_path, res)
    assert r.returncode == 4, "envelope incompleto = NAO_VERIFICADO (exit 4)"
    out = json.loads(r.stdout)  # stdout continua JSON válido — nunca exceção
    assert out["veredito"] == "NAO_VERIFICADO"


def test_julgar_envelope_hash_adulterado_nao_verificado(tmp_path):
    g = golden_boa(tmp_path)
    congelar(tmp_path, g)
    env = tmp_path / "ft-ruler.json"
    doc = json.loads(env.read_text(encoding="utf-8"))
    doc["hash_congelado"] = "0" * 64  # adulterado
    env.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    res = resultados(tmp_path, [{"id": "q1", "resposta": "criterio_1_a criterio_1_b"}])
    r = julgar(tmp_path, res)
    assert r.returncode == 4
    assert json.loads(r.stdout)["veredito"] == "NAO_VERIFICADO"


def test_julgar_golden_mutada_pos_congelamento_nao_verificado(tmp_path):
    """Mutar golden_qa DENTRO do envelope quebra o hash → congelado é congelado."""
    g = golden_boa(tmp_path)
    congelar(tmp_path, g)
    env = tmp_path / "ft-ruler.json"
    doc = json.loads(env.read_text(encoding="utf-8"))
    doc["golden_qa"][0]["criterios"].append("criterio_extra_de_perto")
    env.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    res = resultados(tmp_path, [{"id": "q1", "resposta": "criterio_1_a criterio_1_b criterio_extra_de_perto"}])
    r = julgar(tmp_path, res)
    assert r.returncode == 4
    assert json.loads(r.stdout)["veredito"] == "NAO_VERIFICADO"


def test_julgar_id_fora_do_golden_recusa_escopo(tmp_path):
    g = golden_boa(tmp_path)
    congelar(tmp_path, g)
    res = resultados(tmp_path, [
        {"id": "q1", "resposta": "criterio_1_a criterio_1_b"},
        {"id": "q99", "resposta": "resposta de pergunta que não existe na régua"},
    ])
    r = julgar(tmp_path, res)
    assert r.returncode == 2, "resultado fora do golden = RECUSA_ESCOPO (exit 2)"
    out = json.loads(r.stdout)
    assert out["veredito"] == "RECUSA_ESCOPO"
    assert out["recusas_escopo"] == 1


def test_julgar_resultado_sem_resposta_nao_verificado(tmp_path):
    g = golden_boa(tmp_path)
    congelar(tmp_path, g)
    res = resultados(tmp_path, [{"id": "q1"}])  # campo resposta faltando
    r = julgar(tmp_path, res)
    assert r.returncode == 4
    out = json.loads(r.stdout)
    assert out["veredito"] == "NAO_VERIFICADO"
    # q1 sem campo resposta + q2 sem resultado correspondente = 2 não-verificados
    assert out["nao_verificados"] == 2


def test_julgar_golden_sem_resultado_nao_verificado(tmp_path):
    """Item do golden sem resposta correspondente = evidência incompleta."""
    g = golden_boa(tmp_path)
    congelar(tmp_path, g)
    res = resultados(tmp_path, [{"id": "q1", "resposta": "criterio_1_a criterio_1_b"}])
    r = julgar(tmp_path, res)
    assert r.returncode == 4
    out = json.loads(r.stdout)
    item_q2 = next(i for i in out["itens"] if i["id"] == "q2")
    assert item_q2["veredito"] == "NAO_VERIFICADO"


def test_julgar_envelope_inexistente_nao_verificado(tmp_path):
    res = resultados(tmp_path, [{"id": "q1", "resposta": "x"}])
    r = julgar(tmp_path, res, envelope=tmp_path / "nunca_congelado.json")
    assert r.returncode == 4
    assert json.loads(r.stdout)["veredito"] == "NAO_VERIFICADO"


def test_julgar_resultados_ilegiveis_nao_verificado(tmp_path):
    g = golden_boa(tmp_path)
    congelar(tmp_path, g)
    res = tmp_path / "resultados.json"
    res.write_text("{{json quebrado", encoding="utf-8")
    r = julgar(tmp_path, res)
    assert r.returncode == 4
    assert json.loads(r.stdout)["veredito"] == "NAO_VERIFICADO"


# ── contrato do quarteto (gramática + schema + ordem de chaves) ─────

def test_saida_json_ordem_de_chaves_fixa(tmp_path):
    """Ordem de chaves do julgamento = ordem da regra root do ruler-veredito.gbnf."""
    g = golden_boa(tmp_path)
    congelar(tmp_path, g)
    res = resultados(tmp_path, [
        {"id": "q1", "resposta": "criterio_1_a criterio_1_b"},
        {"id": "q2", "resposta": "criterio_2_a criterio_2_b"},
    ])
    r = julgar(tmp_path, res)
    out_raw = json.loads(r.stdout, object_pairs_hook=lambda p: [k for k, _ in p])
    assert out_raw == ORDEM_CHAVES_JULGAMENTO


def test_gbnf_casa_com_vereditos_do_py():
    txt = GBNF.read_text(encoding="utf-8")
    for v in VEREDITOS:
        assert f'"{v}"' in txt, f"ruler-veredito.gbnf sem o veredito {v}"
    assert "root ::=" in txt


def test_schema_exige_campos_do_envelope():
    txt = SCHEMA.read_text(encoding="utf-8")
    for campo in ("versao_ruler", "ts_congelamento", "objetivo",
                  "golden_qa", "hash_congelado"):
        assert campo in txt, f"ft-ruler.schema.json sem o campo {campo}"
    for v in VEREDITOS:
        assert v in txt, f"schema sem o veredito {v}"
