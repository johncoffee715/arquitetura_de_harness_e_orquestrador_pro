#!/usr/bin/env python3
"""QUINTETO COGNITIVO (R111) — 5 elos no input/saída do orquestrador.
RWKV7 :9084 classifica · JEV :9198 decide em sombra · Embedding :9094+Qdrant acha redundância ·
Needle3 :9099 + Needle2 :9091 extraem/validam JSON estrito. Fail-open por elo (tela morta
não muda o veredito); NUNCA trunca sozinho — só sugere. Auto-gate GBNF (compilador R2 importado)."""
import argparse, importlib.util, json, os, re, sys, tempfile, threading, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
TELEMETRIA = Path("{{WORKSPACE}}/cerebro com IA/harness/cadeia-quinteto-telemetria.jsonl")
TETO = 10_000
ELOS = ["rwkv7", "jev", "embedding", "needle3", "needle2"]
GRAMMAR = BASE / "schema-cadeia.gbnf"
COMPILADOR = BASE.parent / "h3-cost-gate" / "mecanica.py"
R2, JEV_URL, EMB_URL, N3, N2 = (os.environ.get("R2_URL", "http://127.0.0.1:9084"),
    os.environ.get("JEV_URL", "http://127.0.0.1:9198"), os.environ.get("EMB_URL", "http://127.0.0.1:9094"),
    int(os.environ.get("N3_PORT", "9099")), int(os.environ.get("N2_PORT", "9091")))

GRAMMAR_CLS = r'''
root ::= "{" ws "\"intencao\":" ws str "," ws "\"tipo\":" ws str ws "}"
str ::= "\"" [ -!#-[\]-~]{0,80} "\""
ws ::= " "?
'''

def _post(url, payload, timeout, headers=None):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode()), round((time.time() - t0) * 1000)

def _get(url, timeout=2):
    t0 = time.time()
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, round((time.time() - t0) * 1000)

# ── ELO 1 · RWKV7 classifica o input (llama.cpp + grammar; senão extrai o 1º {...}) ─────
def elo_rwkv7(texto, dry=False):
    if dry: return {"nome": "rwkv7", "papel": "classificar", "ok": True, "dry": True}, 0
    try:
        o, ms = _post(R2 + "/v1/chat/completions", {
            "messages": [{"role": "user", "content":
                'Classifique o texto. Responda SÓ JSON {"intencao":"<acao pedida>","tipo":"pergunta|instrucao|contexto|conversa"}.\n\n' + texto[:3000]}],
            "max_tokens": 90, "temperature": 0.1, "grammar": GRAMMAR_CLS}, 15)
        c = o["choices"][0]["message"]["content"]
        m = re.search(r"\{[^{}]*\}", c)
        cls = json.loads(m.group(0)) if m else {}
        eco = (not cls) or any(t in str(cls) for t in ("<", ">", "|", "..."))
        if eco:  # o slot nao aplicou grammar e ecoou o gabarito — nao inventa rotulo
            cls = {"tipo": "indeterminado", "motivo": "slot devolveu o gabarito (grammar nao aplicada neste endpoint)"}
        return {"nome": "rwkv7", "papel": "classificar", "ok": True, "ms": ms, "classe": cls}, ms
    except Exception as e:
        return {"nome": "rwkv7", "papel": "classificar", "ok": False, "elo_ausente": str(e)[:60]}, None

# ── ELO 2 · JEV decide em sombra (cliente da casa importado, R2) ──────────────────────
def elo_jev(texto, dry=False):
    if dry: return {"nome": "jev", "papel": "rota-sombra", "ok": True, "dry": True}, 0
    try:
        spec = importlib.util.spec_from_file_location("jev_client", BASE.parent / "jev-mesh" / "tooling" / "jev_client.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        q = {"prioridade": {"type": "enum", "instructions": "urgência da otimização do prompt",
                            "criteria": "rótulo de urgência para comprimir o prompt inicial",
                            "enum": ["baixa", "media", "alta"]}}
        t0 = time.time()
        out = mod.decide(JEV_URL + "/v1/decisions", texto[:1500], q, timeout=8)
        ms = round((time.time() - t0) * 1000)
        vals = {k: (v.get("value") if isinstance(v, dict) else v) for k, v in (out or {}).items()}
        return {"nome": "jev", "papel": "rota-sombra", "ok": True, "ms": ms, "respostas": vals,
                "nota": "SOMBRA — propõe, não decide (R103)"}, ms
    except Exception as e:
        return {"nome": "jev", "papel": "rota-sombra", "ok": False, "elo_ausente": str(e)[:60]}, None

# ── ELO 3 · Embedding+Qdrant: blocos redundantes SUGERIDOS (nunca removidos) ────────────
def elo_embedding(texto, dry=False):
    if dry: return {"nome": "embedding", "papel": "redundancia", "ok": True, "dry": True}, 0
    try:
        chunks = [c.strip() for c in re.split(r"\n{2,}", texto) if len(c.strip()) > 120][:8]
        if not chunks: return {"nome": "embedding", "papel": "redundancia", "ok": True, "vazio": True}, 0
        try:
            emb, ms = _post(EMB_URL + "/v1/embeddings", {"input": chunks}, 30)
            vecs = [d["embedding"] for d in emb["data"]]
        except Exception:
            return {"nome": "embedding", "papel": "redundancia", "ok": False, "elo_ausente": "sem embedder"}, None
        achados = []
        for i, v in enumerate(vecs):
            try:
                req = urllib.request.Request("http://127.0.0.1:6333/collections/bibliotecario_1024/points/search",
                                             data=json.dumps({"vector": v, "limit": 1, "with_payload": True}).encode(),
                                             headers={"Content-Type": "application/json"})
                hits = json.load(urllib.request.urlopen(req, timeout=8)).get("result") or []
                if hits and hits[0].get("score", 0) >= 0.95:
                    p = (hits[0].get("payload") or {}).get("path") or (hits[0].get("payload") or {}).get("source") or "?"
                    achados.append({"trecho": chunks[i][:120], "path": p, "score": round(float(hits[0]["score"]), 3)})
            except Exception:
                break
        return {"nome": "embedding", "papel": "redundancia", "ok": True, "ms": ms,
                "sugestoes": achados, "chars_sugeridos": sum(len(a["trecho"]) for a in achados),
                "nota": "SUGERE com path — nunca trunca sozinho"}, ms
    except Exception as e:
        return {"nome": "embedding", "papel": "redundancia", "ok": False, "elo_ausente": str(e)[:60]}, None

# ── ELO 4 · Needle3/2: extração + validação JSON estrito (L0 syntactic enforcer) ──────
SCHEMA_REQ = {"type": "object", "properties": {
    "requisitos": {"type": "array", "items": {"type": "object", "properties": {
        "tipo": {"type": "string"}, "texto": {"type": "string"}}, "required": ["tipo", "texto"]}}},
    "required": ["requisitos"]}

def _needle(port, texto, dry=False):
    if dry: return {"ok": True, "dry": True, "ms": 0}
    o, ms = _post(f"http://127.0.0.1:{port}/complete", {
        "prompt": f"user\n{json.dumps({'texto': texto[:4000], 'schema': SCHEMA_REQ}, ensure_ascii=False)}\nassistant\n",
        "n_predict": 400, "temperature": 0.0}, 45)
    calls = o.get("function_calls") or []
    args = (calls[0].get("arguments") if calls else {}) or {}
    return {"ok": True, "ms": ms, "call": calls[0].get("name") if calls else None, "args": args}

def elo_needle(texto, dry=False):
    res = {"nome": "needle", "papel": "extracao-estrita"}
    try:
        if dry: return {**res, "ok": True, "dry": True}, 0
        n3 = _needle(N3, texto, dry)
        n3args = n3.get("args") or {}
        util = bool(n3args.get("questions") and any(isinstance(v, dict) for v in n3args["questions"].values())) if isinstance(n3args.get("questions"), dict) else False
        res["needle3"] = {"ok": util, "ms": n3.get("ms"), "call": n3.get("call"),
                         "elo_ausente": None if util else "motor devolveu argumentos placeholder (sem conteúdo utilizável)"}
        try:
            n2 = _needle(N2, texto, dry)
            res["needle2"] = {"ok": bool(n2.get("args")), "ms": n2.get("ms"), "call": n2.get("call"),
                              "elo_ausente": None if n2.get("args") else "sem argumentos de tool (enforcer L0 exige tools)"}
        except Exception as e:
            res["needle2"] = {"ok": False, "elo_ausente": str(e)[:60]}
        args = (n3.get("args") or {})
        reqs = args.get("requisitos") or args.get("payload", {}).get("requisitos") or []
        res["requisitos"] = reqs[:12]
        res["ok"] = True   # responded (conexao viva); utilidade real vai no detalhe
        res["util"] = bool(util or res["needle2"].get("ok", False))
        return res, n3.get("ms") or 0
    except Exception as e:
        return {**res, "ok": False, "elo_ausente": str(e)[:60]}, None

# ── envelope + telemetria ───────────────────────────────────────────────────────────
def _norm(nome, papel, r):
    """forma uniforme p/ grammar fechada: {nome,papel,ok,ms,ausente,detalhe}."""
    det = {k: v for k, v in r.items() if k not in ("nome", "papel", "ok", "ms", "elo_ausente")}
    return {"nome": nome, "papel": papel, "ok": bool(r.get("ok")), "ms": int(r.get("ms") or 0),
            "ausente": (r.get("elo_ausente") or None), "detalhe": json.dumps(det, ensure_ascii=False, separators=(",", ":"))[:900]}

def envelope(lado, texto, dry=False):
    t0 = time.time()
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(fn, texto, dry) for fn in (elo_rwkv7, elo_jev, elo_embedding, elo_needle)]
        res = [f.result() for f in futs]
    elos = [r for r, _ in res]; ausentes = [r.get("nome") for r in elos if not r.get("ok")]
    ms_tot = sum((ms or 0) for _, ms in res)
    charq = sum(len(r.get("requisitos") and json.dumps(r["requisitos"], ensure_ascii=False) or "") for r in elos)
    redund = next((r.get("sugestoes", []) for r in elos if r.get("nome") == "embedding"), [])
    env = {"exit_status": "ok" if not ausentes else "partial", "lado": lado, "chars": len(texto),
           "teto": TETO, "estourou": len(texto) > TETO, "ms_total": int(ms_tot),
           "redundancia_chars": sum(len(a["trecho"]) for a in redund),
           "decisao": "otimizar" if len(texto) > TETO else "prosseguir",
           "elos": [_norm(e.get("nome"), e.get("papel"), e) for e in elos],
           "elos_ausentes": [a for a in ausentes if a],
           "garantia": "nenhum trecho removido automaticamente; truncar = violacao"}
    return env

OBRIG = {"exit_status": str, "lado": str, "chars": int, "teto": int, "estourou": bool,
         "elos": list, "elos_ausentes": list, "redundancia_chars": int, "ms_total": int,
         "decisao": str, "garantia": str}
ELO_F = ("nome", "papel", "ok", "ms", "ausente", "detalhe")

def validar_estrutura(env):
    """gate determinístico fail-closed: envelope incompleto/inválido => nada na stdout, exit 3."""
    if not isinstance(env, dict): return "envelope não é objeto"
    for k, t in OBRIG.items():
        if k not in env: return f"campo ausente: {k}"
        if not isinstance(env[k], t): return f"tipo errado em {k}"
    if env["teto"] != TETO: return "teto divergente"
    if env["exit_status"] not in ("ok", "partial", "erro"): return "exit_status inválido"
    if env["decisao"] not in ("otimizar", "prosseguir"): return "decisao inválida"
    nomes = [e.get("nome") for e in env["elos"] if isinstance(e, dict)]
    if len(env["elos"]) != 4: return f"elos={len(env['elos'])} (esperado 4: rwkv7/jev/embedding/needle)"
    for req in ("rwkv7", "jev", "embedding", "needle"):
        if req not in nomes: return f"elo ausente na lista: {req}"
    for e in env["elos"]:
        if tuple(e.keys()) != ELO_F: return f"chaves do elo {e.get('nome')} fora do schema: {list(e.keys())}"
        if not isinstance(e["ok"], bool) or not isinstance(e["ms"], int): return f"tipos errados em {e['nome']}"
        if e["ausente"] is not None and not isinstance(e["ausente"], str): return "ausente deve ser string|null"
        if not e["ok"] and not e["ausente"]: return f"elo {e['nome']} falhou sem marca de ausente"
        if not e["ok"] and e["nome"] not in env["elos_ausentes"]: return f"elo {e['nome']} ausente fora da lista"
    return None

def emitir(env):
    try:
        spec = importlib.util.spec_from_file_location("gb", COMPILADOR)
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        mod.compilar_grammar(GRAMMAR.read_text(encoding="utf-8"))
    except Exception as e:
        print(json.dumps({"exit_status": "erro", "erro": f"compilador R2 indisponível: {e}"})); return 3
    err = validar_estrutura(env)
    if err:
        print(f"erro: envelope viola gate — {err} (nada na stdout)", file=sys.stderr); return 3
    print(json.dumps(env, ensure_ascii=False, separators=(",", ":"))); return 0

def registrar(env, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "lado": env["lado"],
                            "chars": env["chars"], "estourou": env["estourou"], "ms_total": env["ms_total"],
                            "elos_ausentes": env["elos_ausentes"],
                            "redundancia_chars": env["redundancia_chars"],
                            "decisao": env["decisao"]}, ensure_ascii=False) + "\n")

def main(argv=None):
    p = argparse.ArgumentParser(prog="cadeia", description="QUINTETO COGNITIVO (R111)")
    p.add_argument("--lado", choices=["entrada", "saida"], default="entrada")
    p.add_argument("--arquivo"); p.add_argument("--dry-run", action="store_true")
    p.add_argument("--sem-telemetria", action="store_true"); a = p.parse_args(argv)
    texto = sys.stdin.read() if not a.arquivo else Path(a.arquivo).read_text(encoding="utf-8", errors="ignore")
    env = envelope(a.lado, texto, a.dry_run)
    if not a.sem_telemetria:
        try: registrar(env, TELEMETRIA)
        except Exception: pass
    return emitir(env)

if __name__ == "__main__":
    sys.exit(main())
