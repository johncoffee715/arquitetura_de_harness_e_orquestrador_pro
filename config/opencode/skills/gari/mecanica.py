#!/usr/bin/env python3
"""
Mecanica — gari
R77 triplice + R81 constrained decoding + R98 quarteto de quartetos
Origin: helenizado:hefesto-gari-v1
Upgrade 2026-09-11: gatilho flexível (pergunta direta do user) + referencia_direta R99.
Upgrade 2026-09-16 (gari-eng-01): constrained_generate REAL via :9084 + grammar do disco; fail-closed honesto.
Upgrade 2026-09-25 (W10-GARI-MESH): gari somado à Malha JEV como OBSERVADOR —
  jev_consulta() wrapper fino e fail-closed sobre o cliente canônico
  (jev-mesh/tooling/jev_client.py), 4 templates gari.* em sombra
  (evidencia/novelty/reuso/sessao_podavel) e acumulação de calibração em
  benchmarks/mesh-shadow.jsonl (1 linha por consulta, R103). Sombra NUNCA
  decide: com a malha viva OU morta o verdict é byte-idêntico.
"""

from pydantic import BaseModel, Field, ValidationError, ConfigDict
from typing import Optional, List
import datetime
import json
import os
import re
import pathlib
import subprocess
import urllib.request
import urllib.error

SKILL_DIR = pathlib.Path(__file__).resolve().parent
GRAMMAR_PATH = SKILL_DIR / "schema.gbnf"
SYNC_SCRIPT = pathlib.Path("{{WORKSPACE}}/programas de apoio/opencode/scripts/sync-llm-stack.py")
SNAP_PATH = pathlib.Path("{{WORKSPACE}}/cerebro com IA/decisoes/2026-09-11-sessao-encerrada.md")
BENCH_DIR = pathlib.Path("{{WORKSPACE}}/cerebro com IA/benchmarks")
DECISOES_DIR = pathlib.Path("{{WORKSPACE}}/cerebro com IA/decisoes")
TMP_DIR = pathlib.Path("/tmp/opencode")

# Malha JEV (:9198) — sombra consultiva, fail-closed (W10-GARI-MESH 2026-09-25).
# O gari é OBSERVADOR da malha: consulta em sombra, registra calibração em
# benchmarks/mesh-shadow.jsonl (R103) e o verdict NUNCA depende da resposta.
JEV_MESH_URL_DEFAULT = "http://127.0.0.1:9198/v1/decisions"
JEV_TIMEOUT_S = 3.0            # faxineiro não trava esperando inferência (régua: 2-4s)
JEV_STATE_MAX_CHARS = 400     # medido 2026-09-25: 400c≈0.7s · 500c≈0.9s · 1500c≈4.7s
                              # (latência da malha escala com o state — 1500 estoura
                              #  o timeout e perde a amostra; log trunca em 200 — R63)
JEV_CLIENT_PATH = pathlib.Path(
    "{{WORKSPACE}}/programas de apoio/opencode/config/opencode/"
    "skills/jev-mesh/tooling/jev_client.py")
JEV_TEMPLATES_PATH = pathlib.Path(
    "{{WORKSPACE}}/programas de apoio/opencode/config/opencode/"
    "skills/jev-mesh/tooling/templates.json")
SHADOW_LOG_PATH = BENCH_DIR / "mesh-shadow.jsonl"   # mesmo arquivo do mesh.py (R2)
_jev_client_cache = None

# Gatilho flexível: pergunta DIRETA do user sobre pendências, em qualquer ordem.
#
# BUG CORRIGIDO 2026-09-25: a regex antiga era `posso reiniciar OU ainda existem
# pendencias` — ordem fixa. Em 4 formulações naturais testadas, só 1 disparava.
# A forma como o user de fato pergunta e a INVERTIDA:
#   "ainda existem pendencias ou ja posso reiniciar"  -> nao disparava
#   "ja posso reiniciar? ainda tem pendencia?"         -> nao disparava
# Um gatilho que só pega 1 de 4 jeitos de perguntar não é gatilho, é sorte.
#
# A segunda tentativa foi uma regex gigante de concatenação — e ela também
# falhou, porque oeway real tem MODALIDADE entre as metades ("... ou JÁ POSSO
# reiniciar"). A forma que não tem como falhar é NÃO tentar casar a frase
# inteira: o gatilho dispara quando o texto menciona AS DUAS COISAS —
# pendência e reinício. Ordem, pontuação e conectivo deixam de importar.
_PEND   = r"pend[êe]ncias?"
_EXISTE = r"(?:existe(?:m)?|tem|havia|sobrou|ficou|h[áa])"
_REIN   = r"(?:reiniciar|recome[çc]ar|desligar|rebootar)"
RE_PENDENCIA = re.compile(rf"{_EXISTE}[\w\s]{{0,14}}{_PEND}", re.IGNORECASE)
RE_REINICIO  = re.compile(_REIN, re.IGNORECASE)
# backward-compat: o nome antigo é referenciado em testes e docs
TRIGGER_RE = re.compile(rf"(?:{_EXISTE}[\w\s]{{0,14}}{_PEND}|{_REIN})", re.IGNORECASE)

class Output(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trigger: str = Field(description="Pergunta direta do user detectada")
    referencia_direta: str = Field(default="R99", description="Referência direta ao requisito Gari")
    verdict: str = Field(pattern=r"^Pode reiniciar — zero pendências\.$")
    saved: List[str] = Field(default_factory=list)
    stored: Optional[str] = None
    cleaned: List[str] = Field(default_factory=list)
    skill: str = Field(default="gari", pattern=r"^[a-z0-9-]+$")


def detect_trigger(text: str) -> bool:
    """A pergunta de gari menciona AS DUAS COISAS: pendência e reinício.

    Não casamos a frase inteira de propósito — a tentativa anterior (regex de
    concatenação) falhou justamente no texto real, que tem modalidade no meio
    ("... ou JÁ POSSO reiniciar"). Exigir os dois topics, em qualquer ordem,
    com qualquer pontuação, é o que não tem como falhar.
    """
    t = text or ""
    return bool(RE_PENDENCIA.search(t) and RE_REINICIO.search(t))


def validate_output(data: dict) -> Output:
    return Output.model_validate(data)

def validate_json_str(s: str) -> Output:
    if " False" in s or " True" in s:
        raise ValueError("capital boolean")
    return Output.model_validate_json(s)

def _load_grammar() -> str:
    return GRAMMAR_PATH.read_text(encoding="utf-8")

def constrained_generate(prompt: str, max_retries=3, endpoint="http://127.0.0.1:9084", timeout=60) -> Output:
    """Geração constrangida REAL: POST no :9084 com grammar do disco; fail-closed honesto."""
    if max_retries < 1:
        raise RuntimeError("max_retries<1")
    grammar = _load_grammar()
    system = ("Papel: faxineiro deterministico. Responder SOMENTE com o JSON do schema "
              "(trigger, referencia_direta=R99, verdict, saved[], cleaned[]). Sem prosa, sem markdown.")
    body = json.dumps({
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": 256,
        "grammar": grammar,
    }).encode("utf-8")
    last: Exception = RuntimeError("retry-esgotado")
    for _ in range(max_retries):
        try:
            req = urllib.request.Request(
                endpoint.rstrip("/") + "/v1/chat/completions",
                data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                resp = json.loads(r.read().decode("utf-8", "replace"))
            text = resp["choices"][0]["message"]["content"].strip()
            return Output.model_validate_json(text)
        except (ValidationError, ValueError, KeyError, IndexError,
                urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last = e
    raise last

def salvar() -> dict:
    """Flush + sonda Qdrant + sync-check + snapshot. Retorna {saved: [...], sonda: {...}}."""
    saved = ["vault"]  # vault é filesystem; Qdrant faz WAL ~5s — apenas sonda
    sonda: dict = {"qdrant_http": None, "sync_check": None}
    try:
        with urllib.request.urlopen("http://127.0.0.1:6333/collections", timeout=5) as r:
            sonda["qdrant_http"] = r.status
            if r.status == 200:
                saved.append("qdrant")
    except Exception as e:
        sonda["qdrant_http"] = f"falha:{type(e).__name__}"
    if SYNC_SCRIPT.exists():
        try:
            p = subprocess.run(["python3", str(SYNC_SCRIPT), "--check"],
                               timeout=10, capture_output=True, text=True)
            sonda["sync_check"] = p.returncode
        except Exception as e:
            sonda["sync_check"] = f"falha:{type(e).__name__}"
    else:
        sonda["sync_check"] = "script-inexistente"
    if SNAP_PATH.exists():
        saved.append("manifesto")
    return {"saved": saved, "sonda": sonda}

def armazenar() -> dict:
    """Confere pérolas quant/qualit na biblioteca (contagem real, dirs ausentes = 0)."""
    b = list(BENCH_DIR.glob("*.md")) if BENCH_DIR.is_dir() else []
    d = list(DECISOES_DIR.glob("*.md")) if DECISOES_DIR.is_dir() else []
    return {"stored": f"benchmarks:{len(b)}+decisoes:{len(d)}", "quant": len(b), "qualit": len(d)}

def limpar() -> dict:
    """Remove SÓ voláteis: patch_*.py em /tmp/opencode + __pycache__ da skill. Conta remoções reais."""
    import shutil
    alvos = []
    if TMP_DIR.is_dir():
        alvos += sorted(TMP_DIR.glob("patch_*.py"))
    alvos += sorted(SKILL_DIR.glob("__pycache__"))
    cleaned = []
    for p in alvos:
        try:
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p)
            else:
                p.unlink()
            cleaned.append(p.name)
        except Exception:
            pass
    return {"cleaned": cleaned}

def perolas_hoje() -> dict:
    """R109 (incidente 2026-09-23 rito-sem-perolas): fail-closed — sem snapshot
    do dia, a ignição NÃO emite contract (exit 2). Retorna {ok, path, aviso}."""
    import sys as _sys
    hoje = datetime.date.today().isoformat()
    path = DECISOES_DIR / f"{hoje}-sessao-encerrada.md"
    try:
        mds = [p for p in DECISOES_DIR.glob("*.md") if p.is_file()]
        ultima = max((p.stat().st_mtime for p in mds), default=0)
        horas = (datetime.datetime.now().timestamp() - ultima) / 3600 if ultima else 99
        if horas > 6:
            print(f"aviso R109: nada em decisoes/ há {horas:.1f}h (sessão sem escrita?)",
                  file=_sys.stderr, flush=True)
    except Exception:
        pass
    return {"ok": path.exists(), "path": str(path)}


# ── Malha JEV — observação em sombra, fail-closed (W10-GARI-MESH) ────────────

def _jev_degrade(erro: str, backend: str = "degrade") -> dict:
    """Observação degradada, categórica (R28): malha morta, template ausente,
    contrato violado — nada disso derruba o gari; vira dado, não exceção."""
    return {"ok": False, "results": {}, "latency_ms": 0.0, "backend": backend,
            "model": "?", "erro": erro}


def _jev_client():
    """Carrega o cliente canônico jev_client.py por CAMINHO ABSOLUTO via
    importlib (o gari não tem jev-mesh no sys.path). Path sumiu / módulo
    quebrado => ImportError — o chamador trata (fail-closed, nunca propaga)."""
    global _jev_client_cache
    if _jev_client_cache is not None:
        return _jev_client_cache
    import importlib.util
    import sys as _sys
    if not JEV_CLIENT_PATH.is_file():
        raise ImportError(f"cliente canônico ausente: {JEV_CLIENT_PATH}")
    spec = importlib.util.spec_from_file_location("gari_jev_client", JEV_CLIENT_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"spec inválido: {JEV_CLIENT_PATH}")
    mod = importlib.util.module_from_spec(spec)
    _sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    _jev_client_cache = mod
    return mod


def _jev_log_sombra(template: str, state: str, obs: dict, label=None) -> None:
    """Append de 1 linha JSON em benchmarks/mesh-shadow.jsonl (calibração R103).
    Falha de log NUNCA propaga: a sombra perde a amostra, o gari nunca perde o rito."""
    try:
        BENCH_DIR.mkdir(parents=True, exist_ok=True)   # benchmarks/ ausente → cria
        line = {"ts": datetime.datetime.now().isoformat(),
                "template": template,
                "state": str(state)[:200],              # R63: state truncado no log
                "results": obs["results"],
                "latency_ms": obs["latency_ms"],
                "backend": obs["backend"],
                "model": obs["model"]}
        if label is not None:
            line["label"] = label   # ground truth determinístico quando existe
        with open(SHADOW_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception:
        pass


def jev_consulta(template: str, state: str, *, questions=None,
                 timeout=JEV_TIMEOUT_S, label=None) -> dict:
    """Consulta consultiva à malha JEV — wrapper fino e FAIL-CLOSED sobre o
    cliente canônico (W10-GARI-MESH). NUNCA levanta: retorna SEMPRE
    {"ok", "results", "latency_ms", "backend", "model", "erro"} — a MESMA
    estrutura em todos os caminhos (online/offline/erro); é isso que garante
    que o gari não quebra.
      - template: nome em templates.json (usa as questions do catálogo) OU
        questions próprias via parâmetro (nesse caso loga como sombra);
      - questions inválidas => degrada ANTES de gastar rede (espelho cliente);
      - rede/timeout/HTTP≠2xx => backend "offline"; template ausente/import
        quebrado/contrato violado => backend "degrade" (trânsito categórico R28).
    Sombra nunca decide: registra em mesh-shadow.jsonl e o verdict segue igual."""
    try:
        client = _jev_client()
    except Exception as e:
        return _jev_degrade(f"import jev_client falhou: {type(e).__name__}: {e}")
    sombra = True
    if questions is None:
        try:
            with open(JEV_TEMPLATES_PATH, encoding="utf-8") as f:
                catalogo = json.load(f)
        except Exception as e:
            return _jev_degrade(f"templates.json ilegível: {type(e).__name__}: {e}")
        spec = catalogo.get(template) if isinstance(catalogo, dict) else None
        if not isinstance(spec, dict) or template.startswith("_"):
            return _jev_degrade(f"template inexistente: {template}")
        questions = spec.get("questions")
        sombra = spec.get("status") == "sombra"
    if not client.validate_questions(questions):
        return _jev_degrade('questions inválidas (contrato JEV: choice/score '
                            "exigem criteria) — rede intocada")
    url = os.environ.get("JEV_MESH_URL", JEV_MESH_URL_DEFAULT)
    try:
        out = client.decide(url, state, questions, timeout=timeout)
    except Exception as e:
        if isinstance(e, getattr(client, "JevInvalidResponse", type(None))):
            return _jev_degrade(f"contrato violado: {e}")
        return _jev_degrade(f"{type(e).__name__}: {e}", backend="offline")
    obs = {"ok": True, "results": out["results"], "latency_ms": out["latency_ms"],
           "backend": out["backend"], "model": out["model"], "erro": None}
    if sombra:
        _jev_log_sombra(template, state, obs, label=label)
    return obs


def jev_sombra_sessao(perolas: dict) -> dict:
    """Observação SOMBRA da sessão na malha JEV — os 4 templates gari.*
    (W10-GARI-MESH). Fire-and-forget: consulta, registra e o rito NÃO lê
    nada daqui (sombra nunca decide). O label de gari.sessao_podavel é o
    ground truth determinístico do R109 (perolas_hoje) — calibração com
    rótulo real desde a primeira amostra. Retorna {template: observação}
    apenas para auditoria do chamador."""
    obs = {}
    try:
        hoje = datetime.date.today().isoformat()
        try:
            snapshot = pathlib.Path(str(perolas.get("path", ""))).read_text(
                encoding="utf-8", errors="replace")[:JEV_STATE_MAX_CHARS]
        except Exception:
            snapshot = ""
        if not snapshot.strip():
            snapshot = "sessao sem snapshot de perolas"
        state_podavel = (f"Sessao de {hoje}. Snapshot esperado: "
                         f"decisoes/{hoje}-sessao-encerrada.md. "
                         f"Existe: {'sim' if perolas.get('ok') else 'nao'}.")
        consultas = (
            ("gari.pearl_evidence", snapshot, None),
            ("gari.pearl_novelty", snapshot, None),
            ("gari.pearl_reuso", snapshot, None),
            ("gari.sessao_podavel", state_podavel,
             {"podavel": bool(perolas.get("ok"))}),
        )
        for template, state, label in consultas:
            obs[template] = jev_consulta(template, state, label=label)
    except Exception as e:  # defesa em profundidade: sombra JAMAIS derruba o gari
        obs["gari.sombra"] = _jev_degrade(
            f"falha na observação: {type(e).__name__}: {e}")
    return obs


def _ignicao() -> int:
    """Rito completo: gate R109 → sombra JEV (observa, nunca decide) →
    salvar → armazenar → limpar → contract. Saída byte-idêntica ao rito
    pré-JEV: a sombra não emite nada no stdout/stderr."""
    ph = perolas_hoje()
    if not ph["ok"]:
        print(json.dumps({"exit_status": "blocked",
                          "erro": f"R109: faltam perolas de hoje ({ph['path']}) — "
                                  "escreva o snapshot antes do veredito"},
                         ensure_ascii=False), flush=True)
        return 2
    try:
        jev_sombra_sessao(ph)   # W10-GARI-MESH: observa e registra; nunca decide
    except Exception:
        pass                    # defesa em profundidade — a malha não derruba o gari
    sv = salvar()
    ar = armazenar()
    li = limpar()
    prompt = ("Pergunta direta: posso reiniciar ou ainda existem pendencias (R99). "
              f"Emita o contract JSON com saved={json.dumps(sv['saved'])} "
              f"cleaned={json.dumps(li['cleaned'])}.")
    out = constrained_generate(prompt)
    print(json.dumps({"saved": sv, "stored": ar, "cleaned": li,
                      "contract": out.model_dump()}, ensure_ascii=False))
    return 0


if __name__=="__main__":
    import sys
    args = sys.argv[1:]
    if "--ignicao" in args:
        sys.exit(_ignicao())
    elif args:
        text = " ".join(args)
        hit = detect_trigger(text)
        print(json.dumps({"trigger_detectado": hit, "referencia_direta": "R99" if hit else None}, ensure_ascii=False))
    else:
        offline_probe = {"trigger": "posso reiniciar ou ainda existem pendencias",
                         "referencia_direta": "R99",
                         "verdict": "Pode reiniciar — zero pendências.",
                         "saved": ["vault", "qdrant", "manifesto"],
                         "stored": "benchmarks+decisoes", "cleaned": [], "skill": "gari"}
        validate_output(offline_probe)
        grammar = _load_grammar()
        assert "Pode reiniciar — zero pendências." in grammar and "R99" in grammar
        print(json.dumps({"smoke": "OK",
                          "detect_self": detect_trigger("posso reiniciar ou ainda existem pendencias"),
                          "grammar_ok": True, "offline_probe_ok": True,
                          "rede": "nao-tocada"}, ensure_ascii=False))
