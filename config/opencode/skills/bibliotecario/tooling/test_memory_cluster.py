#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_memory_cluster.py — FORJA R10 onda 2 (memory cluster vault), TDD write-first.

Provas falsificáveis (ranking R10 linha 38, fontes gm-9kEQrWJU5Uc D2/D4/D7 +
gm-hyunklF0Xps D1/D2):
  1. outcome-log consultável — seed 10 tasks (5 falha/5 ok) ⇒ "isso já falhou
     antes?" recall ≥4/5 SEM trazer as ok.
  2. recência como ESTÁGIO de busca — golden real: beco H3 27/09 "morto" vs
     30/09 "reaberto"; --janela 7d devolve SÓ a reabertura (filtro por mtime
     ANTES do ranking + colapso de supersessão declarada).
  3. gate PII pré-escrita — sk-fake123/e-mail ⇒ payload no store SEM nenhum dos
     dois + log de redação JSONL (segredo cru NUNCA no log); gate caído
     (gliner offline) ⇒ insert BLOQUEADO (fail-closed).
  4. poda HITL — podar-vault SÓ PROPÕE (justificativa por item); ZERO código de
     deleção; arquivos candidatos continuam existindo após a proposta.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

TOOLING = Path(__file__).resolve().parent
SKILLS = TOOLING.parents[1]                      # .../config/opencode/skills
VAULT = Path("{{WORKSPACE}}/cerebro com IA")
BECO_MORTO = VAULT / "aprendizados" / "2026-09-27-h3-video-beco-sem-saida-a-conta.md"
REABERTURA = VAULT / "aprendizados" / "2026-09-30-h3-video-beco-reaberto-q4km.md"
QDRANT = "http://localhost:6333"
COL_PROVA = "prova_pii_gate_r10"
TMP = Path("/tmp/opencode")


def run_py(modulo, *args, env_extra=None, stdin=None):
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    alvo = modulo if isinstance(modulo, Path) else TOOLING / modulo
    p = subprocess.run([sys.executable, str(alvo), *args],
                       capture_output=True, text=True, timeout=120, env=env,
                       input=stdin)
    return p


def ultimo_json(stdout):
    """CLI da casa emite UM objeto JSON puro (indent=2) — parseia o stdout inteiro;
    fallback: recorta da 1ª linha '{' até o último '}'."""
    try:
        return json.loads(stdout)
    except Exception:
        ini = stdout.find("{")
        fim = stdout.rfind("}")
        assert 0 <= ini < fim, f"sem JSON no stdout: {stdout!r}"
        return json.loads(stdout[ini:fim + 1])


# ── 1. outcome-log consultável ───────────────────────────────────────────────

FALHAS = [  # 5 falhas — query "h3 video render" deve recall ≥4/5
    ("render-h3-video-q2k", "H3 video render Q2_K morto n=3 ruído campo lavado 20 passos"),
    ("render-h3-video-672x384", "H3 video render OOM fatia de atenção 672x384 4,95 GiB"),
    ("render-h3-video-fl2va", "H3 video render FL2VA wiring não provado pesos fora do disco"),
    ("render-h3-video-lora-gguf", "H3 video render LoRA sobre GGUF runtime no-op 977s GPU 0%"),
    ("render-h3-video-prompt-vazio", "H3 video render prompt com linha vazia rejeitado contrato"),
]
OKS = [  # 5 ok — compartilham termos (provam o filtro por natureza do registro)
    ("render-h3-video-q4km-608x352", "H3 video render Q4_K_M 608x352 SUCCESS 2,33s 56f"),
    ("render-h3-audio-acoplado", "H3 audio acoplado VAEDecodeAudio samples render"),
    ("render-wan-832x480", "Wan video render 832x480 SUCCESS 38,84 s/it"),
    ("smoke-qwen-image-21", "Qwen image 2.1 smoke 1024x1024 render ok"),
    ("boot-comfyui-canônico", "boot canônico flags lowvram split-attention ok"),
]


@pytest.fixture()
def log_fixture(tmp_path):
    log = tmp_path / "outcome-log.jsonl"
    import outcome_log
    for ref, txt in FALHAS:
        outcome_log.registrar(task_ref=ref, falha=txt, log_path=str(log), emitir=False)
    for ref, txt in OKS:
        outcome_log.registrar(task_ref=ref, falha=None, ok=True, log_path=str(log), emitir=False)
    return log


def test_outcome_log_recall_4_de_5_sem_oks(log_fixture):
    import outcome_log
    res = outcome_log.consultar("h3 video render", log_path=str(log_fixture))
    alvo = {ref for ref, _ in FALHAS}
    got = {f["task_ref"] for f in res["falhas"]}
    assert len(alvo & got) >= 4, f"recall {len(alvo & got)}/5 < 4/5: {got}"
    oks = {ref for ref, _ in OKS}
    assert not (oks & got), f"trouxe registros ok: {oks & got}"
    assert res["ja_falhou_antes"] is True
    assert res["ok_ignorados"] >= 1, "ok que casou os termos deveria ser ignorada mas contada"


def test_outcome_log_recuperada_marca_rota_viva(log_fixture):
    import outcome_log
    outcome_log.recuperada("render-h3-video-q2k", quando="2026-09-30",
                            log_path=str(log_fixture), emitir=False)
    res = outcome_log.consultar("q2k", log_path=str(log_fixture))
    alvo = [f for f in res["falhas"] if f["task_ref"] == "render-h3-video-q2k"]
    assert alvo and alvo[0]["recuperada_em"] == "2026-09-30"
    assert alvo[0]["rota_morta"] is False


def test_outcome_log_formato_tipado_e_lock(log_fixture):
    linhas = [json.loads(l) for l in log_fixture.read_text().splitlines() if l.strip()]
    for r in linhas:
        assert {"ts", "task_ref", "falha", "resultado"} <= set(r)
    assert sum(1 for r in linhas if r["resultado"] == "falha") == 5
    assert sum(1 for r in linhas if r["resultado"] == "ok") == 5


# ── 2. recência como ESTÁGIO de busca (golden real do vault) ─────────────────

def _refs(args):
    p = run_py("consultar.py", "video beco h3", "--top-n", "30", *args)
    assert p.returncode == 0, p.stderr
    return ultimo_json(p.stdout)


def test_janela_sem_flag_traz_o_beco_morto():
    """Baseline: sem --janela o comportamento é o atual — beco-morto compete."""
    if not BECO_MORTO.exists():
        pytest.skip("golden real ausente")
    out = _refs([])
    paths = [r["path"] for r in out["references"]]
    assert str(BECO_MORTO) in paths, "beco-morto deveria estar no baseline sem janela"


def test_janela_7d_devolve_so_a_reabertura():
    """--janela 7d: filtro por mtime ANTES do ranking + colapso por supersessão
    DECLARADA ⇒ do par contraditório sobrevive só a reabertura (estado atual)."""
    if not (BECO_MORTO.exists() and REABERTURA.exists()):
        pytest.skip("golden real ausente")
    out = _refs(["--janela", "7d"])
    paths = [r["path"] for r in out["references"]]
    assert str(REABERTURA) in paths, "reabertura ausente com --janela 7d"
    assert str(BECO_MORTO) not in paths, "beco-morto sobreviveu à janela+supersessão"
    assert out["janela"]["ativa"] is True
    sup = json.dumps(out["janela"].get("supersessao", []))
    assert "beco-sem-saida" in sup, f"supersessão não declarada no output: {sup}"


# ── 3. gate PII pré-escrita (fail-closed) ─────────────────────────────────────

TEXTO_PII = ("prompt de teste com chave sk-fake123 inline e contato "
             "joao@exemplo-pessoal.com no meio do texto render")


def test_gate_pii_redige_secret_e_email(tmp_path):
    import gate_pii
    v, code = gate_pii.checar(TEXTO_PII, camada="regex",
                              log_path=str(tmp_path / "redaction.jsonl"))
    assert v["bloqueado"] is False and v["insertar"] is True
    assert "sk-fake123" not in v["payload_limpo"]
    assert "joao@exemplo-pessoal.com" not in v["payload_limpo"]
    assert len(v["redacoes"]) == 2
    log = tmp_path / "redaction.jsonl"
    linhas = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
    assert linhas and len(linhas[-1]["redacoes"]) == 2
    bruto = log.read_text()
    assert "sk-fake123" not in bruto and "joao@exemplo-pessoal.com" not in bruto, \
        "log de redação vazou o segredo cru"


def test_gate_pii_fail_closed_gliner_offline(tmp_path):
    import gate_pii
    online, _ = gate_pii.gliner_status()
    if online:
        pytest.skip("gliner online neste ambiente — fail-closed testado offline")
    v, code = gate_pii.checar("texto limpo sem padroes", camada="completo",
                              log_path=str(tmp_path / "redaction.jsonl"))
    assert code == 2 and v["bloqueado"] is True and v["insertar"] is False
    assert "fail-closed" in v["motivo"].lower() or "offline" in v["motivo"].lower()
    p = run_py("gate_pii.py", "gate", TEXTO_PII,
               "--log-redacao", str(tmp_path / "r.jsonl"))
    assert p.returncode == 2, "insert deveria sair bloqueado (exit 2) com gate caído"


def test_gate_pii_store_qdrant_limpo():
    """Prova end-to-end: payload no Qdrant SEM nenhum dos dois (ranking R10)."""
    import gate_pii
    p = run_py("gate_pii.py", "gate", TEXTO_PII, "--camada", "regex",
               "--store", f"qdrant:{COL_PROVA}")
    assert p.returncode == 0, p.stdout + p.stderr
    v = ultimo_json(p.stdout)
    assert v["insertar"] is True and v["store"]["ponto_id"]
    with urllib.request.urlopen(
            f"{QDRANT}/collections/{COL_PROVA}/points/scroll", timeout=10,
            data=json.dumps({"limit": 100, "with_payload": True,
                             "with_vector": False}).encode()) as r:
        pts = json.load(r)["result"]["points"]
    conteudos = " ".join(p.get("payload", {}).get("content", "") for p in pts)
    assert "sk-fake123" not in conteudos
    assert "joao@exemplo-pessoal.com" not in conteudos


def test_registro_com_pii_gate_bloqueado_sem_upsert():
    """secretario registro.py --pii-gate: gate caído ⇒ SEM upsert (fail-closed)."""
    import gate_pii
    online, _ = gate_pii.gliner_status()
    if online:
        pytest.skip("gliner online neste ambiente")
    marcador = f"prova-r10-pii-gate-{os.getpid()}"
    p = run_py(SKILLS / "secretario" / "tooling" / "registro.py",
               f"{marcador} {TEXTO_PII}", "--pii-gate", "--tags", "prova-r10")
    assert p.returncode == 2, f"esperado blocked exit 2: {p.stdout}"
    assert json.loads(p.stdout.strip().splitlines()[-1])["bloqueado"] is True
    with urllib.request.urlopen(
            f"{QDRANT}/collections/bibliotecario_1024/points/scroll", timeout=15,
            data=json.dumps({"limit": 2000, "with_payload": True,
                             "with_vector": False}).encode()) as r:
        pts = json.load(r)["result"]["points"]
    assert not any(marcador in (p_.get("payload", {}).get("content", "") or "")
                   for p_ in pts), "upsert aconteceu apesar do gate bloqueado"


# ── 4. poda HITL — só propõe, NUNCA deleta ────────────────────────────────────

def test_podar_vault_propoe_e_nunca_deleta(tmp_path):
    src = (TOOLING / "podar_vault.py").read_text(encoding="utf-8")
    assert not re.search(r"os\.remove|\.unlink\(|rmtree|shutil\.rmtree", src), \
        "podar_vault.py contém primitiva de deleção"
    saida = tmp_path / "poda-proposta-teste.md"
    p = run_py("podar_vault.py", "--stale-dias", "120", "--saida", str(saida))
    assert p.returncode == 0, p.stderr
    v = ultimo_json(p.stdout)
    assert v["acao"] == "proposta_poda"
    assert v["deletados"] == 0
    assert "deleta" in v["aviso_ao_dono"].lower() or "humano" in v["aviso_ao_dono"].lower()
    for c in v["candidatos"]:
        assert c["justificativa"] and c["criterios"]
        assert Path(c["path"]).exists(), "candidato foi deletado — PROIBIDO"
    assert saida.exists() or not v["candidatos"]


def test_podar_vault_candidato_continca_existindo(tmp_path):
    p = run_py("podar_vault.py", "--stale-dias", "45", "--saida",
               str(tmp_path / "p2.md"))
    v = ultimo_json(p.stdout)
    for c in v["candidatos"]:
        assert Path(c["path"]).stat().st_size > 0, "nota candidata sumiu do disco"


# ── 5. captura no hook pós-task (nu-prefilter ⇒ outcome-log) ────────────────

def test_prefilter_captura_falha_vira_memoria():
    TMP.mkdir(exist_ok=True)
    log = TMP / "outcome-hook-teste.jsonl"
    if log.exists():
        log.unlink()  # fixture de teste própria — não é nota do vault
    hook = SKILLS / "nu-prefilter" / "tooling" / "prefilter.py"
    env = {"OUTCOME_LOG_PATH": str(log)}
    falho = {"task": "task-prova-r10-captura",
             "result": {"text": "execução parcial com erro no meio", "exit_status": 1}}
    p = subprocess.run([sys.executable, str(hook)], input=json.dumps(falho),
                       capture_output=True, text=True, timeout=60,
                       env={**os.environ, **env})
    assert p.returncode in (0, 1)
    linhas = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
    cap = [l for l in linhas if l["task_ref"] == "task-prova-r10-captura"]
    assert cap and cap[-1]["resultado"] == "falha" and cap[-1]["falha"]
    antes = len(linhas)
    ok = {"task": "task-prova-r10-controle",
          "result": {"text": "feito com evidência", "exit_status": "ok"}}
    subprocess.run([sys.executable, str(hook)], input=json.dumps(ok),
                   capture_output=True, text=True, timeout=60,
                   env={**os.environ, **env})
    linhas2 = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
    assert not [l for l in linhas2 if l["task_ref"] == "task-prova-r10-controle"], \
        "task OK capturada como falha"
