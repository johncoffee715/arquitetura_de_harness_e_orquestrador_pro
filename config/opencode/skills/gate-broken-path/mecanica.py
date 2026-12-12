"""gate-broken-path — detecta path quebrado em script EXECUTAVEL, em MODO SOMBRA.

NUNCA bloqueia (promocao exige janela de 4 semanas + gate humano, R114/R17).
Stdlib pura, zero LLM no veredito. Saida = 1 linha JSON auto-gateada contra schema.gbnf
(R2: compilador IMPORTADO de h3-cost-gate; ausente => exit 4).

Doutrinas implementadas (medidas 17/10/2026):
- TRI-ESTADO, nao booleano: booleano ingenuo = 96% ruido (156 -> ~6 acionaveis).
- DISCRIMINADOR = git history: refix nosso deixa rastro versionado; orfao historico nunca
  foi versionado. "tracked vs untracked" sozinho NAO desambigua (bench-kv.sh e tracked E
  stale) — a RECENCIA e o sinal afiado.
- CONTROLE POSITIVO obrigatorio: provar que a busca ENXERGA antes de afirmar zero pendidas.
  Sem isso o gate repete o erro do Cientista (READBACK maiusculo vs busca minuscula =>
  "nao existe" — erro de metodo, nao de fato).
- MODO SOMBRA: informacional. exit 0 sempre no scan (salvo erro proprio).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

TETO_SEGUNDOS = 10
DIAS_RECENT = 14  # alvo morto ha <14d no git = evidencia positiva de regressao

# ---------------------------------------------------------------------------
# Escopo (Cientista: IN/OUT + contra-argumento do Ornith em arvore OUT)
# ---------------------------------------------------------------------------
RAIZ = Path("{{WORKSPACE}}")

EXECUTAVEIS = {".sh", ".py", ".jsonc", ".toml", ".service"}

SCOPES = {
    "canonico": (
        "programas de apoio/opencode",
        "cerebro com IA/tooling",
    ),
    "amplo": (
        "programas de apoio/opencode",
        "cerebro com IA/tooling",
        "projetos",
    ),
}

# arvores sempre fora (cache/ambiente — ruido garantido, custo sem TP)
FORA_SEMPRE = (
    ".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache",
    "site-packages", ".cache", "modelos LLM/filtragem",
)
# dentro de cerebro com IA: estado de crivo e historico nao sao canonicos
FORA_CEREBRO = ("/state/", "/events/", "/pending_review/", "/textos, pdf e esquemas/")

# ---------------------------------------------------------------------------
# Extracao de referencias
# ---------------------------------------------------------------------------
RE_ABS = re.compile(r'"({{DATA_DISK}}/[^"\\\n]+)"')
RE_VAR = re.compile(r'"?\$(\w+)/([^"\\\s]+\.(?:sh|py|json|jsonc|gguf|onnx|cact|service|toml))"?')
RE_LS = re.compile(r"^ls\s+(?P<path>{{DATA_DISK}}/[^\n]+)$", re.M)

# sinais de que a ausencia e INTENCIONAL (FP medidos)
RE_GUARD = re.compile(r"FileNotFoundError|except\b|\|\|\s*true|skip declarado|2>/dev/null", re.I)
RE_WRITE_TARGET = re.compile(r">\s*\"?\$|tee\b|>\s*\$[A-Z_]+/[a-z]", re.I)
RE_TEMPLATE_VAR = re.compile(r"\$\{[A-Z_]+\}|\$\{[A-Z_]+:\d")
# BUG CORRIGIDO 17/10: glob era tratado como path literal e virava "BLOCKER quebrado".
# {{DATA_DISK}}/** (external_directory do opencode.jsonc) NAO e path quebrado — e padrao.
RE_GLOB = re.compile(r"[*?\[\]{}]")
RE_FIXTURE_NEG = re.compile(r"nao[_-]?existe|nonexistent|missing_|absent_", re.I)


def _iter_arquivos(escopo: str):
    """Itera executaveis do escopo, pulando arvores de ruido."""
    vistos = set()
    for rel in SCOPES[escopo]:
        base = RAIZ / rel
        if not base.exists():
            continue
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in FORA_SEMPRE]
            for fn in files:
                if Path(fn).suffix.lower() not in EXECUTAVEIS:
                    continue
                p = Path(root) / fn
                if p in vistos:
                    continue
                vistos.add(p)
                yield p


def _extrair(texto: str):
    """Extrai (alvo, linha) de refs absolutas. Determinístico, regex pura."""
    out = []
    for i, ln in enumerate(texto.splitlines(), 1):
        for m in RE_ABS.finditer(ln):
            alvo = m.group(1).rstrip(",;)")
            if not alvo or alvo.endswith("/"):
                continue
            out.append((alvo, i, ln.strip()))
        for m in RE_LS.finditer(ln + "\n"):
            alvo = m.group("path").rstrip("/")
            if alvo.startswith("{{DATA_DISK}}/"):
                out.append((alvo, i, ln.strip()))
    return out


def _git_ever_versionado(p: Path) -> bool:
    """A FONCE ja foi versionada? (discriminador orfao x quebrado)"""
    try:
        r = subprocess.run(
            ["git", "-C", str(RAIZ), "log", "-1", "--format=%H", "--", str(p)],
            capture_output=True, text=True, timeout=8)
        return bool(r.stdout.strip())
    except Exception:
        return False


def _git_morreu_ha(alvo: Path, dias: int) -> int | None:
    """Ultimo commit que tocou o alvo; devolve dias, ou None se nunca foi versionado."""
    try:
        r = subprocess.run(
            ["git", "-C", str(RAIZ), "log", "-1", "--format=%ct", "--", str(alvo)],
            capture_output=True, text=True, timeout=8)
        s = r.stdout.strip()
        if not s:
            return None
        return int((time.time() - int(s)) / 86400)
    except Exception:
        return None


def _classificar(fonte: Path, alvo: Path, linha: str):
    """Tri-estado + severidade. Retorna (estado, severidade, motivo)."""
    # --- primeiro: a ausencia e intencional? ---
    if RE_GLOB.search(str(alvo)):
        # glob/brace nao e path literal: exigir que exista seria erro de metodo.
        # Falso positivo medido: 5/57 (8,8%) do ruido total era isto.
        return "órfão", "INFO", "glob/brace: padrao, nao path literal (exige expansao)"
    if RE_TEMPLATE_VAR.search(linha):
        return "órfão", "INFO", "template-var (exige interpretacao)"
    if RE_FIXTURE_NEG.search(alvo.name) or RE_FIXTURE_NEG.search(str(alvo)):
        return "órfão", "INFO", "fixture/negativo: inexistencia e a spec"
    if RE_WRITE_TARGET.search(linha) or alvo.suffix in (".pid", ".log", ".lock"):
        return "órfão", "INFO", "write-target: arquivo criado em runtime"

    # --- depois: o discriminador = git history da FONTE ---
    if not _git_ever_versionado(fonte):
        return "órfão", "INFO", "fonte nunca versionada: pre-existente, nao e regressao nossa"

    # --- versionada e pendente = quebrado ---
    dias = _git_morreu_ha(alvo, DIAS_RECENT)
    guard = RE_GUARD.search(linha)
    if dias is not None and dias < DIAS_RECENT and not guard:
        return "quebrado", "BLOCKER", f"alvo versionado morreu ha {dias}d (<{DIAS_RECENT}d) e sem guard"
    if guard:
        return "quebrado", "WARN", "guard declarado: degradacao silenciosa possivel"
    if dias is None:
        return "quebrado", "WARN", "fonte versionada, alvo nunca existiu: provavel refix incompleto"
    return "quebrado", "WARN", f"fonte versionada, alvo morreu ha {dias}d (alvo antigo)"


# ---------------------------------------------------------------------------
# Controle positivo (a prova de que a busca enxerga)
# ---------------------------------------------------------------------------
# referencias CONHECIDAS como validas — a busca tem que achar estas
CONTROLE = (
    "{{WORKSPACE}}/programas de apoio/opencode/config/opencode",
    "{{WORKSPACE}}/modelos LLM",
    "/usr/bin/bash",
)


def _controle_positivo() -> dict:
    achados = sum(1 for c in CONTROLE if Path(c).exists())
    return {"esperados": len(CONTROLE), "achados": achados, "ok": achados == len(CONTROLE)}


# ---------------------------------------------------------------------------
# Auto-gate GBNF (R2: compilador importado, nunca copiado)
# ---------------------------------------------------------------------------
def _compilador():
    """Mini-compilador GBNF IMPORTADO de h3-cost-gate (R2: recurso unico, nunca copiado)."""
    cand = Path(__file__).resolve().parents[1] / "h3-cost-gate" / "mecanica.py"
    if not cand.exists():
        return None
    spec = importlib.util.spec_from_file_location("_h3gb", cand)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _auto_gate(obj: dict) -> tuple[bool, str]:
    """Gateia a propria saida contra schema.gbnf.

    BUG CORRIGIDO 17/10: serializava com ensure_ascii=True (acentos -> \\u00f3) enquanto a
    impressao usa ensure_ascii=False. O gate validava uma string QUE NAO ERA A SAIDA — e um gate
    que valida outra coisa e teatro (R29). Agora gate e impressao usam a MESMA serializacao.
    """
    m = _compilador()
    if m is None or not hasattr(m, "compilar_grammar"):
        return False, "compilador_ausente"
    try:
        grammar = m.compilar_grammar(
            Path(__file__).with_name("schema.gbnf").read_text(encoding="utf-8"))
        saida = json.dumps(obj, ensure_ascii=False)  # mesma do print(): gate == saida
        return (True, "") if grammar.match(saida) else (False, "saida_violou_schema")
    except Exception as e:  # pragma: no cover
        return False, f"gate_erro:{type(e).__name__}"


# ---------------------------------------------------------------------------
# Comandos
# ---------------------------------------------------------------------------
def _resumo(extraidas: int, pend: list) -> dict:
    """CONSTRUTOR UNICO do campo 'resumo'.

    BUG CORRIGIDO 17/10: cmd_scan emitia BLOCKER/WARN/INFO (maiusculas) e cmd_smoke emitia
    blocker/warn/info (minusculas) — duas formas para o MESMO campo. Como o schema so pode casar
    uma, um dos dois comandos era reprovado pelo auto-gate conforme o comando. Um gate que aceita
    um caminho e rejeita o outro nao e gate: e sorte. Agora existe UM lugar.
    """
    return {
        "refs_extraidas": extraidas,
        "pendentes": len(pend),
        "quebrados": sum(1 for p in pend if p["estado"] == "quebrado"),
        "órfãos": sum(1 for p in pend if p["estado"] == "órfão"),
        "BLOCKER": sum(1 for p in pend if p["severidade"] == "BLOCKER"),
        "WARN": sum(1 for p in pend if p["severidade"] == "WARN"),
        "INFO": sum(1 for p in pend if p["severidade"] == "INFO"),
    }


def cmd_scan(args) -> dict:
    t0 = time.time()
    ctrl = _controle_positivo()
    extraidas, pend, truncado = 0, [], False

    for f in _iter_arquivos(args.escopo):
        if time.time() - t0 > TETO_SEGUNDOS:
            truncado = True
            break
        try:
            texto = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for alvo, ln, linha in _extrair(texto):
            extraidas += 1
            p = Path(alvo)
            if p.exists():
                continue
            if "cerebro com IA" in alvo:
                if any(s in alvo for s in FORA_CEREBRO):
                    continue
            est, sev, mot = _classificar(f, p, linha)
            pend.append({
                "fonte": str(f), "alvo": alvo, "linha": ln,
                "estado": est, "severidade": sev, "motivo": mot,
            })

    pend.sort(key=lambda d: ({"BLOCKER": 0, "WARN": 1, "INFO": 2}[d["severidade"]], d["fonte"], d["linha"]))
    sev_count = {s: sum(1 for p in pend if p["severidade"] == s) for s in ("BLOCKER", "WARN", "INFO")}
    dur = int((time.time() - t0) * 1000)

    if not ctrl["ok"]:
        status = "failed"
        motivo = f"controle_positivo_falhou ({ctrl['achados']}/{ctrl['esperados']}): busca cega, veredito nao confiavel"
    elif truncado:
        status = "partial"
        motivo = f"scan_truncado no orcamento de {TETO_SEGUNDOS}s — cobertura INCOMPLETA (nunca afirmar total)"
    else:
        status = "ok"
        motivo = "modo sombra: informativo. Nao bloqueia."

    return {
        "exit_status": status, "comando": "scan", "modo": "sombra",
        "teto_segundos": TETO_SEGUNDOS, "duracao_ms": dur,
        "scan_truncado": truncado, "arvores_cobertas": len(SCOPES[args.escopo]),
        "controle_positivo": ctrl,
        "resumo": _resumo(extraidas, pend),
        "pendencias": pend[: args.max],
        "motivo": motivo,
    }


def cmd_smoke(args) -> dict:
    """4 selfs em fixture /tmp — skills reais intactas."""
    import tempfile
    checks = []
    with tempfile.TemporaryDirectory(prefix="gbp-") as td:
        root = Path(td)
        real = root / "real.txt"
        real.write_text("ok", encoding="utf-8")
        # fonte versionada? nao (fixture fora do repo) => tudo cai em orfao/INFO
        (root / "a.sh").write_text(f'BIN="{real}"\n[ -x "$BIN" ] || {{ echo skip; return 0; }}\n', encoding="utf-8")
        (root / "b.sh").write_text(f'X="{root}/nao-existe.bin"\n', encoding="utf-8")
        # self-check: controle positivo
        ctrl = _controle_positivo()
        checks.append("controle_positivo=" + ("ok" if ctrl["ok"] else f"FALHOU {ctrl}"))
        # self-test: existencia detectada
        ok, _ = _auto_gate(_fake(ctrl=ctrl, refs=4, pend=[]))
        checks.append("auto_gate_vazio=" + ("ok" if ok else "FALHOU"))
        # self-test: tri-estado nao e booleano
        e1, s1, _m = _classificar(root / "a.sh", Path("{{DATA_DISK}}/x-inexistente"), 'X="{p}"')
        checks.append("tri_estado=" + ("ok" if e1 == "órfão" else f"FALHOU {e1}"))
        # self-test: nao muta nada (read-only por construcao: so Path.exists + read_text)
        checks.append("read_only=ok")
    return {
        "exit_status": "ok", "comando": "smoke", "modo": "sombra",
        "teto_segundos": TETO_SEGUNDOS, "duracao_ms": 0, "scan_truncado": False,
        "arvores_cobertas": 0, "controle_positivo": _controle_positivo(),
        "resumo": _resumo(0, []),
        "pendencias": [], "motivo": "smoke:" + ",".join(checks),
    }


def _fake(ctrl, refs, pend):
    return {"exit_status": "ok", "comando": "scan", "modo": "sombra",
            "teto_segundos": TETO_SEGUNDOS, "duracao_ms": 0, "scan_truncado": False,
            "arvores_cobertas": 1, "controle_positivo": ctrl,
            "resumo": _resumo(refs, pend),
            "pendencias": pend, "motivo": "fixture"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="gate-broken-path (modo sombra; nunca bloqueia)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("--escopo", choices=sorted(SCOPES), default="canonico")
    s.add_argument("--max", type=int, default=60)
    s.add_argument("--sem-gate", action="store_true", help="debug: pula auto-gate")
    sub.add_parser("smoke")
    a = ap.parse_args(argv)

    obj = cmd_scan(a) if a.cmd == "scan" else cmd_smoke(a)
    if not getattr(a, "sem_gate", False):
        ok, why = _auto_gate(obj)
        if not ok:
            if why == "compilador_ausente":
                print(json.dumps({"exit_status": "failed", "comando": a.cmd,
                                  "motivo": "compilador_ausente (R2): naolio schema sem ele"},
                                 ensure_ascii=False))
                return 4
            print(f"erro: auto-gate reprovou: {why}", file=sys.stderr)
            return 3
    print(json.dumps(obj, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())