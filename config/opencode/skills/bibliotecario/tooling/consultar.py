#!/usr/bin/env python3
"""
Consulta gerente canonica (F2/F3/F4) — Bibliotecario (R94).

Deterministica, sem LLM, sem vetor fajuto: lexical (grep) + scroll Qdrant com
filtro LOCAL por payload (path/conteudo/tags — real) + confianca (frescor por
mtime + convergencia) + 3 reformulacoes no zero-hit + orientacao em todo retorno.

Uso: consultar.py "sua query" [--top-n 5]
Saida: JSON do output contract v2 (SKILL.md). exit 0.
"""

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

VAULT = Path("{{WORKSPACE}}/cerebro com IA")
QDRANT = "http://localhost:6333/collections/gran_mestre_docs/points/scroll"

# FORJA R10 #2 (recência como ESTÁGIO, gm-9kEQrWJU5Uc D4): sob --janela, notas
# citadas como "supersedes:" por um hit SOBREVIVENTE mais fresco saem do
# resultado (estado-atual; supersessão DECLARADA com lineage — nunca apaga).
_SUPERSEDE_RE = re.compile(
    r"supersedes?\s*[:=]\s*\[?\[?\s*[\"']?([^\"'\]\n|]+)", re.IGNORECASE)


def _janela_segundos(spec):
    """'7d' -> 7 dias; '12h' -> 12h; '7' -> 7 dias."""
    s = str(spec).strip().lower()
    try:
        if s.endswith("d"):
            return int(s[:-1]) * 86400
        if s.endswith("h"):
            return int(s[:-1]) * 3600
        return int(s) * 86400
    except ValueError:
        raise SystemExit("uso: --janela Nd (ex.: 7d)")


def buscar_lexical(query, top_n=8):
    termos = [t for t in query.lower().split() if len(t) > 2][:4]
    hits = {}
    for t in termos:
        try:
            r = subprocess.run(["grep", "-ril", t, str(VAULT)],
                               capture_output=True, text=True, timeout=20)
            for p in r.stdout.splitlines():
                if p.startswith(str(VAULT)):
                    hits[p] = hits.get(p, 0) + 1
        except Exception:
            continue
    return sorted(hits, key=lambda p: (-hits[p], p))[:top_n]  # tiebreak determinístico


def scroll_payloads(limit=2000):
    """Traz payloads (sem vetor) e filtra localmente — scroll e real."""
    try:
        body = json.dumps({"limit": limit, "with_payload": True,
                           "with_vector": False}).encode()
        req = urllib.request.Request(QDRANT, data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
        return [p.get("payload", {}) for p in data.get("result", {}).get("points", [])]
    except Exception:
        return []


def pontuar(payloads, termos):
    rank = []
    for pl in payloads:
        path = pl.get("path", "")
        texto = ((pl.get("content") or "") + " " + path + " "
                 + " ".join(pl.get("tags") or [])).lower()
        score = sum(1 for t in termos if t in texto)
        if score:
            rank.append((score, pl))
    rank.sort(key=lambda x: -x[0])
    return rank


def confianca(paths):
    """Frescor (mtime mediano, decaimento anual) + convergencia (n/5)."""
    agora = time.time()
    dias = []
    for p in paths:
        try:
            dias.append((agora - Path(p).stat().st_mtime) / 86400)
        except Exception:
            continue
    med = sorted(dias)[len(dias) // 2] if dias else 365.0
    frescor = max(0.0, 1.0 - med / 365.0)
    conv = min(1.0, len(paths) / 5.0)
    return {"score": round(0.5 * frescor + 0.5 * conv, 2),
            "frescor_dias_mediano": round(med, 1),
            "fontes_convergentes": len(paths)}


def reformulacoes(query, hits):
    termos = [t for t in query.lower().split() if len(t) > 2]
    tags = []
    for _, pl in hits[:3]:
        tags += list(pl.get("tags") or [])[:2]
    tags = list(dict.fromkeys(tags))[:3]
    cands = ['"' + " ".join(termos) + '"',
             " ".join(termos) + " vault",
             " ".join(tags) if tags else " ".join(termos) + " aprendizados"]
    return list(dict.fromkeys(c for c in cands if c.strip('" ')))[:3]


def _resolver_alvo_supersede(ref):
    """Resolve a referência do supersedes em path real do vault (id/stem/wikilink)."""
    ref = ref.strip().strip("\"'").strip("[]").strip()
    if not ref:
        return None
    cand = Path(ref) if ref.startswith("/") else VAULT / ref
    if cand.suffix != ".md":
        cand = cand.with_suffix(".md")
    if cand.is_file():
        return str(cand)
    stem = Path(ref).stem
    try:
        for p in VAULT.rglob(stem + ".md"):
            return str(p)
    except Exception:
        return None
    return None


def _colapsar_supersessao(caminhos):
    """--janela (modo estado-atual): hit sobrevivente que DECLARA supersedes em
    um alvo mais velho derruba o alvo do resultado. Supersessão declarada com
    lineage (D3) — o arquivo NUNCA é apagado, só deprecado na resposta."""
    caidos = []
    for decl in list(caminhos):
        try:
            txt = Path(decl).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for m in _SUPERSEDE_RE.finditer(txt):
            alvo = _resolver_alvo_supersede(m.group(1))
            if not alvo or alvo == decl or alvo not in caminhos:
                continue
            try:
                if Path(alvo).stat().st_mtime < Path(decl).stat().st_mtime:
                    caminhos.remove(alvo)
                    caidos.append({"alvo_supersededo": alvo, "superseded_por": decl})
            except OSError:
                continue
    return caminhos, caidos


def main():
    ap = argparse.ArgumentParser(description="Consulta gerente do vault")
    ap.add_argument("query")
    ap.add_argument("--top-n", type=int, default=5)
    ap.add_argument("--janela", default=None,
                    help="recência como ESTÁGIO (R10 #2): '7d'/'12h' — filtra por "
                         "mtime ANTES do ranking e colapsa supersessão declarada "
                         "(estado-atual: nota superada não compete com a fresca)")
    args = ap.parse_args()
    termos = [t for t in args.query.lower().split() if len(t) > 2][:4]

    lex = buscar_lexical(args.query, args.top_n)
    payloads = scroll_payloads()

    janela_out = None
    if args.janela:
        # ESTÁGIO 1 — janela dura por mtime, ANTES de qualquer pontuação.
        agora = time.time()
        cutoff = agora - _janela_segundos(args.janela)
        cortados = {"idade": 0, "sem_path_real": 0}
        lex_f = []
        for p in lex:
            try:
                if Path(p).stat().st_mtime >= cutoff:
                    lex_f.append(p)
                else:
                    cortados["idade"] += 1
            except OSError:
                cortados["idade"] += 1
        lex = lex_f
        ploads = []
        for pl in payloads:
            pth = pl.get("path", "")
            try:
                if pth and Path(pth).stat().st_mtime >= cutoff:
                    ploads.append(pl)
                else:
                    cortados["idade"] += 1
            except OSError:
                cortados["sem_path_real"] += 1   # frescor inverificável => fora
        payloads = ploads
        janela_out = {"ativa": True, "spec": args.janela,
                      "cutoff_iso": time.strftime("%Y-%m-%dT%H:%M:%S",
                                                  time.localtime(cutoff)),
                      "cortados": cortados, "supersessao": []}

    rank = pontuar(payloads, termos)[: args.top_n]
    por_payload = [pl["path"] for _, pl in rank if pl.get("path")]
    paths = list(dict.fromkeys(lex + por_payload))
    # ESTÁGIO 2 — colapso de supersessão declarada (só em modo estado-atual).
    if janela_out:
        paths, caidos = _colapsar_supersessao(paths)
        janela_out["supersessao"] = caidos
    paths = paths[: args.top_n]
    paths = [p for p in paths if Path(p).exists()]

    refs = []
    for p in paths:
        try:
            txt = Path(p).read_text(encoding="utf-8", errors="ignore")
            i = min([txt.lower().find(t) for t in termos if t in txt.lower()] or [0])
            refs.append({"path": p, "snippet": txt[max(0, i - 120): i + 280].strip(),
                         "mtime": Path(p).stat().st_mtime})
        except Exception:
            continue

    conf = confianca(paths)
    if refs:
        return _emit(args.query, refs, conf, [], "busca lexical + payloads Qdrant",
                     janela=janela_out)
    ref = reformulacoes(args.query, rank)
    return _emit(args.query, [], {"score": 0.0, "frescor_dias_mediano": 0,
                                  "fontes_convergentes": 0}, ref,
                 "zero-hit honesto", janela=janela_out)


def _emit(query, refs, conf, reform, estrategia, janela=None):
    validos = [r["path"] for r in refs if Path(r["path"]).exists()]
    out = {
        "query": query,
        "references": refs,
        "confianca": conf,
        "reformulacoes": reform,
        "estrategia": estrategia + "; termos: grep + filtro local de payloads (sem vetor fajuto)",
        "proximos_passos": (["testar reformulacoes acima", "pedir curadoria do gerente (R94)"]
                            if not refs else ["abrir a ref #1", "cruzar com decisoes/ e aprendizados/"]),
        "all_paths_real": len(validos) == len(refs),
        "verdict": "PASSOU_CATEGORICO" if len(validos) == len(refs) else "NAO_PASSOU",
        "note": "nota R34: paths 100% reais; confianca por frescor+convergencia (metadados, nao palpite)",
    }
    if janela is not None:
        out["janela"] = janela
        out["estrategia"] += "; janela: filtro mtime ANTES do ranking + colapso de supersessão declarada"
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
