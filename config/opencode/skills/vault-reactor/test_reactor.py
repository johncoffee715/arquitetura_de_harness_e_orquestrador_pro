#!/usr/bin/env python3
"""test_reactor.py — Suíte TDD do vault-reactor (órgão C, mente coletiva do vault).

Contrato provado (fixture: 8 eventos = 2 falha-crítica + 3 deltaáveis + 1 catalogável
+ 2 ignoráveis):
  t1  roteamento por categoria (JEV decide; tabela do fake JEV é o gabarito)
  t2  evento-resultado gravado na espinha POR AÇÃO (loop fechado auditável)
  t3  checkpoint: reinício NUNCA reprocessa (2ª e 3ª rodadas provam)
  t4  fail-closed: JEV offline ⇒ fila preserva 100% + alerta; recuperação drena tudo
  t5  RWKV offline ⇒ heurística documentada (fallback), processamento segue
  t6  agenda due vira evento na espinha (duck-typed; ausente ⇒ duck_error, não crash)
  t7  --emit-fixture materializa o formato da espinha (duck-typing)
  t8  Needle :8097 vivo ⇒ consulta registrada (stdlib continua autoritativo)

Zero toque em produção: tudo em /tmp/opencode/vault-reactor-tdd. stdout real.
"""
import http.server
import json
import pathlib
import shutil
import subprocess
import sys
import threading
import re

HERE = pathlib.Path(__file__).resolve().parent
MEC = HERE / "mecanica.py"
BASE = pathlib.Path("/tmp/opencode/vault-reactor-tdd")

TABELA = {  # gabarito: o que o fake JEV decide por evento (o reactor tem que honrar)
    "E001": "medir_cientista",
    "E002": "delta_aprendiz",
    "E003": "delta_aprendiz",
    "E004": "delta_aprendiz",
    "E005": "delta_aprendiz",
    "E006": "catalogar_bibliotecario",
    "E007": "ignorar",
    "E008": "ignorar",
}
CRITICOS = {"E001", "E002"}
POR_ROTA = {"ignorar": 2, "delta_aprendiz": 4, "catalogar_bibliotecario": 1, "medir_cientista": 1}
# Ordem NO DISCO: E007 E001 E003 E002 E006 E004 E008 E005 — críticos NÃO estão primeiro;
# o reactor tem que reordenar (invariante 2: urgência límbica) mantendo estável o resto.
ORDEM = ["E001", "E002", "E007", "E003", "E006", "E004", "E008", "E005"]
ACOES = {
    "medir_cientista": "contador_medicao",
    "delta_aprendiz": "nota_candidato_gravada",
    "catalogar_bibliotecario": "catalogado",
    "ignorar": "ignorado",
}
NOTA_TXT = (
    "# Nota catalogavel\n\n"
    "Render local da pipeline: validacao de render com pipeline local. "
    "A validacao cobre o render da pipeline local e o render de validacao.\n"
)
EVENTOS = [
    ("E007", "HEARTBEAT", "sessions/sense.jsonl", {"estimulo": "cron-guard heartbeat: 6 vivos, 0 sinais"}),
    ("E001", "FALHA_CRITICA", "tooling/object_info.json", {"estimulo": "comfy-truth: divergencia object_info vs disco no node VAEDecodeTiled"}),
    ("E003", "SESSAO_FIM", "sessions/sessao-x.md", {"estimulo": "sessao encerrou; licao empirica: boot sem flags canonicas causa OOM"}),
    ("E002", "FALHA_CRITICA", ":9088", {"estimulo": "porta morta inesperada: 9088 recusou conexao (esperado vivo)"}),
    ("E006", "NOTA_NOVA", "{nota}", {"estimulo": "nova nota tecnica de render local no vault"}),
    ("E004", "TRANSCRICAO_NOVA", "aprendizados/yt-abc123.md", {"estimulo": "nova transcricao com licao sobre atencao fatiada"}),
    ("E008", "WATCHER_REINDEX", "bibliotecario/tooling/watcher.py", {"estimulo": "watcher reindexou nota existente"}),
    ("E005", "DELTA_BRUTO", "aprendizados/raw/nota.md", {"estimulo": "delta bruto: descuberta empirica sobre KV cache Q4"}),
]
FALHAS = []


# ── fakes determinísticos (JEV :9198 · RWKV7 :9084 · Needle :8097) ─────────────
class _Silencio(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok(self, obj):
        payload = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class FakeJev(_Silencio):
    """Decisor L1: roteia por evento_ref do state (contrato /v1/decisions)."""

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        m = re.search(r"evento_ref=(\S+)", body.get("state", ""))
        ref = m.group(1) if m else "?"
        self._ok({"results": {
            "rota": {"choice": TABELA.get(ref, "ignorar"), "confidence": 0.93},
            "urgente": {"value": ref in CRITICOS, "confidence": 0.9}},
            "latency_ms": 1.0, "backend": "fake", "model": "fake-jev"})


class FakeRwkv(_Silencio):
    """Classificador L0.5: devolve JSON GBNF-curto por evento_ref do prompt."""

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        assert isinstance(body.get("grammar"), str) and "rota_sugerida" in body["grammar"], \
            "request sem grammar GBNF (R81/R82)"
        m = re.search(r"evento_ref=(\S+)", body.get("prompt", ""))
        ref = m.group(1) if m else "?"
        self._ok({"content": json.dumps(
            {"rota_sugerida": TABELA.get(ref, "ignorar"), "critico": ref in CRITICOS})})


class FakeNeedle(_Silencio):
    """Needle 2 vivo (:8097): consulta sombra — devolve function call de grafo."""

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self._ok({"type": "call", "function_calls": [
            {"name": "vault_graph_add", "arguments": {"no": "evento"}}]})


def sobe(handler):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"127.0.0.1:{srv.server_address[1]}"


# ── helpers ───────────────────────────────────────────────────────────────────
def fixture(spine_dir, nota):
    spine_dir.mkdir(parents=True, exist_ok=True)
    nota.parent.mkdir(parents=True, exist_ok=True)
    nota.write_text(NOTA_TXT, encoding="utf-8")
    linhas = []
    for i, (ref, tipo, path, payload) in enumerate(EVENTOS):
        ev = {"ts": f"2026-09-30T19:{20 + i:02d}:00+00:00", "origem": "fixture",
              "tipo": tipo, "path": str(nota) if path == "{nota}" else path,
              "ref": ref, "payload": payload}
        linhas.append(json.dumps(ev, ensure_ascii=False))
    (spine_dir / "2026-09-30.jsonl").write_text("\n".join(linhas) + "\n", encoding="utf-8")


def roda(*args):
    r = subprocess.run([sys.executable, str(MEC), *[str(a) for a in args]],
                       capture_output=True, text=True, timeout=180)
    try:
        out = json.loads(r.stdout.strip() or "null")
    except json.JSONDecodeError:
        out = None
    if not isinstance(out, dict):
        out = {"_stdout_bruto": r.stdout[:300], "_stderr": r.stderr[:300]}
    return r.returncode, out


def spine(spine_dir):
    lins = []
    for f in sorted(pathlib.Path(spine_dir).glob("*.jsonl")):
        lins += [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
    return lins


def resultados(spine_dir):
    return [l for l in spine(spine_dir) if l.get("tipo") == "reactor_resultado"]


def check(nome, cond, detalhe=""):
    print(("PASS " if cond else "FAIL ") + nome + (f"  [{detalhe}]" if detalhe else ""),
          flush=True)
    if not cond:
        FALHAS.append(nome)


# ── testes ────────────────────────────────────────────────────────────────────
def t1_t2_t3(urls, nota):
    s, st, inbox = BASE / "s1", BASE / "st1.json", BASE / "inbox1"
    fixture(s, nota)
    args = ["--once", "--spine-dir", s, "--state-file", st, "--inbox-dir", inbox,
            "--jev-url", f"http://{urls['jev']}/v1/decisions",
            "--rwkv-url", f"http://{urls['rwkv']}/completion",
            "--needle-url", "http://127.0.0.1:1/complete"]
    # t1 — roteamento + prioridade límbica
    rc, r = roda("--from-start", *args)
    check("t1-exit0", rc == 0, f"rc={rc} {r}")
    check("t1-lidos8", r.get("lidos") == 8, str(r))
    check("t1-processados8", r.get("processados") == 8, str(r))
    check("t1-por-rota", r.get("por_rota") == POR_ROTA, str(r.get("por_rota")))
    check("t1-criticos-primeiro", r.get("ordem") == ORDEM, str(r.get("ordem")))
    check("t1-flag-criticos", r.get("criticos_primeiro") is True)
    check("t1-sem-pendentes", r.get("pendentes") == 0)
    check("t1-resultados8", r.get("resultados") == 8)
    check("t1-fail-closed-falso", r.get("fail_closed") is False)
    # t2 — evento-resultado por ação (loop fechado auditável)
    rs = {p["payload"]["evento_ref"]: p["payload"] for p in resultados(s)}
    check("t2-refs-completos", set(rs) == set(TABELA), str(sorted(rs)))
    for ref, rota in TABELA.items():
        p = rs.get(ref, {})
        check(f"t2-rota-{ref}", p.get("rota") == rota, f"{p.get('rota')} != {rota}")
        check(f"t2-acao-{ref}", p.get("acao") == ACOES[rota], str(p.get("acao")))
    check("t2-envelope-resultado",
          all(set(("ts", "origem", "tipo", "path", "ref")) <= set(l)
              and l["origem"] == "vault-reactor" for l in resultados(s)))
    check("t2-medir-contador", rs.get("E001", {}).get("detalhe", {}).get("contador") == 1,
          str(rs.get("E001")))
    check("t2-catalogar-tags", bool(rs.get("E006", {}).get("detalhe", {}).get("tags")),
          str(rs.get("E006", {}).get("detalhe")))
    check("t2-l0-stdlib", all(p.get("l0") == "stdlib" for p in rs.values()))
    notas = sorted(inbox.glob("*.md"))
    check("t2-inbox-4-notas", len(notas) == 4, str([p.name for p in notas]))
    for p in notas:
        txt = p.read_text(encoding="utf-8")
        check(f"t2-nota-r108-{p.name[-14:]}", "status: candidato" in txt
              and "fonte:" in txt and "evento_id:" in txt, p.name)
        check(f"t2-nota-existe-{p.name[-14:]}", p.exists() and "delta-candidato" in txt)
    # t3 — checkpoint: reinício NUNCA reprocessa
    rc2, r2 = roda(*args)
    check("t3-2a-rodada-le-so-resultados",
          r2.get("lidos") == 8 and r2.get("processados") == 0, str(r2))
    check("t3-2a-sem-novos-resultados", r2.get("resultados") == 0)
    check("t3-2a-exit0", rc2 == 0, f"rc={rc2}")
    check("t3-spine-16", len(spine(s)) == 16, str(len(spine(s))))
    check("t3-inbox-continua-4", len(list(inbox.glob("*.md"))) == 4)
    rc3, r3 = roda(*args)
    check("t3-3a-rodada-zero", r3.get("lidos") == 0 and r3.get("pendentes") == 0, str(r3))
    stj = json.loads(st.read_text(encoding="utf-8")) if st.exists() else {}
    check("t3-contador-medir-1", stj.get("counters", {}).get("medir_cientista") == 1,
          str(stj.get("counters")))


def t4(urls, nota):
    s, st, inbox = BASE / "s4", BASE / "st4.json", BASE / "inbox4"
    fixture(s, nota)
    orig = (s / "2026-09-30.jsonl").read_bytes()
    rc, r = roda("--once", "--from-start", "--spine-dir", s, "--state-file", st,
                 "--inbox-dir", inbox, "--jev-url", "http://127.0.0.1:1/v1/decisions",
                 "--rwkv-url", f"http://{urls['rwkv']}/completion",
                 "--needle-url", "http://127.0.0.1:1/complete")
    check("t4-exit1", rc == 1, f"rc={rc}")
    check("t4-fail-closed", r.get("fail_closed") is True, str(r))
    check("t4-fila-preserva-8", r.get("pendentes") == 8 and r.get("processados") == 0, str(r))
    check("t4-alerta-menciona-jev", "JEV" in (r.get("alerta") or ""), str(r.get("alerta")))
    agora_bytes = b"".join(p.read_bytes() for p in sorted(s.glob("*.jsonl")))
    check("t4-original-intacto-byte-a-byte", agora_bytes.startswith(orig),
          f"orig={len(orig)} agora={len(agora_bytes)}")
    lins = spine(s)
    check("t4-alerta-na-espinha", lins[-1].get("tipo") == "reactor_alerta",
          str(lins[-1].get("tipo")))
    stj = json.loads(st.read_text(encoding="utf-8")) if st.exists() else {}
    check("t4-offset-zero", stj.get("files", {}).get("2026-09-30.jsonl") == 0,
          str(stj.get("files")))
    check("t4-done-vazio", stj.get("done") == {}, str(len(stj.get("done", {"x": 1}))))
    check("t4-inbox-vazio", len(list(inbox.glob("*.md"))) == 0)
    # recuperação: JEV volta ⇒ fila drena 100% do que preservou
    rc2, r2 = roda("--once", "--spine-dir", s, "--state-file", st, "--inbox-dir", inbox,
                   "--jev-url", f"http://{urls['jev']}/v1/decisions",
                   "--rwkv-url", f"http://{urls['rwkv']}/completion",
                   "--needle-url", "http://127.0.0.1:1/complete")
    check("t4-recupera-exit0", rc2 == 0, f"rc={rc2} {r2}")
    check("t4-recupera-drena-100%",
          r2.get("processados") == 8 and r2.get("pendentes") == 0, str(r2))
    check("t4-recupera-por-rota", r2.get("por_rota") == POR_ROTA, str(r2.get("por_rota")))
    check("t4-recupera-le-alerta-como-self", r2.get("lidos") == 9, str(r2.get("lidos")))
    check("t4-recupera-inbox-4", len(list(inbox.glob("*.md"))) == 4)


def t5(urls, nota):
    s, st, inbox = BASE / "s5", BASE / "st5.json", BASE / "inbox5"
    fixture(s, nota)
    rc, r = roda("--once", "--from-start", "--spine-dir", s, "--state-file", st,
                 "--inbox-dir", inbox, "--jev-url", f"http://{urls['jev']}/v1/decisions",
                 "--rwkv-url", "http://127.0.0.1:1/completion",
                 "--needle-url", "http://127.0.0.1:1/complete")
    check("t5-exit0", rc == 0, f"rc={rc} {r}")
    check("t5-processados8", r.get("processados") == 8, str(r))
    rs = resultados(s)
    check("t5-heuristica-documentada",
          rs and all(p["payload"].get("classificador") == "heuristica-fallback" for p in rs),
          str(rs[0]["payload"].get("classificador") if rs else None))


def t6():
    s6 = BASE / "s6"
    fake = BASE / "agenda_fake.py"
    fake.write_text(
        'import json\n'
        'print(json.dumps({"acao": "agenda_due", "itens": [{"id": "fix1", '
        '"descricao": "gatilho de teste", "quando": "2026-09-30", '
        '"criada_em": "2026-09-30", "feita": False}]}))\n', encoding="utf-8")
    rc, r = roda("--agenda-due", "--spine-dir", s6, "--agenda-path", fake)
    check("t6-exit0", rc == 0, f"rc={rc} {r}")
    check("t6-emite-1", r.get("modo") == "agenda_due" and r.get("emitidos") == 1, str(r))
    lins = spine(s6)
    check("t6-evento-agenda-due",
          lins and lins[-1].get("tipo") == "agenda_due" and lins[-1].get("ref") == "fix1",
          str(lins[-1:] if lins else lins))
    rc2, r2 = roda("--agenda-due", "--spine-dir", s6,
                   "--agenda-path", BASE / "nao-existe.py")
    check("t6-duck-tolerante",
          rc2 == 0 and r2.get("emitidos") == 0 and bool(r2.get("duck_error")), str(r2))


def t7():
    d7 = BASE / "t7"
    rc, r = roda("--emit-fixture", d7)
    check("t7-exit0", rc == 0, f"rc={rc} {r}")
    check("t7-shape", r.get("modo") == "emit_fixture" and r.get("eventos") == 8
          and bool(r.get("nota")), str(r))
    lins = spine(d7)
    check("t7-8-envelopes", len(lins) == 8 and
          all(set(("ts", "origem", "tipo", "path", "ref")) <= set(l) for l in lins),
          str(len(lins)))
    check("t7-2-criticos", sum(1 for l in lins if l.get("tipo") == "FALHA_CRITICA") == 2)
    check("t7-nota-existe", pathlib.Path(r.get("nota", "x")).exists())


def t8(urls, nota):
    s, st, inbox = BASE / "s8", BASE / "st8.json", BASE / "inbox8"
    fixture(s, nota)
    rc, r = roda("--once", "--from-start", "--spine-dir", s, "--state-file", st,
                 "--inbox-dir", inbox, "--jev-url", f"http://{urls['jev']}/v1/decisions",
                 "--rwkv-url", f"http://{urls['rwkv']}/completion",
                 "--needle-url", f"http://{urls['needle']}/complete")
    check("t8-exit0", rc == 0 and r.get("processados") == 8, f"rc={rc} {r}")
    rs = resultados(s)
    check("t8-l0-needle-consultado",
          rs and all(p["payload"].get("l0") == "needle8097+stdlib" for p in rs),
          str(rs[0]["payload"].get("l0") if rs else None))
    check("t8-needle-hint-grafo",
          rs and all(p["payload"].get("needle_hint") == "vault_graph_add" for p in rs),
          str(rs[0]["payload"].get("needle_hint") if rs else None))


def t9(urls):
    """Alinhamento ao órgão A (event-spine REAL): envelope com path/ref OMISSOS
    é válido; ilha crua (ex.: nu-prefilter.jsonl) no mesmo dir NÃO é espinha."""
    s, st, inbox = BASE / "s9", BASE / "st9.json", BASE / "inbox9"
    s.mkdir(parents=True)
    (s / "2026-09-30.jsonl").write_text("\n".join([
        json.dumps({"ts": "2026-09-30T06:07:43-03:00", "origem": "canary-golden",
                    "tipo": "probe_canary", "ref": "ga-inj-001",
                    "payload": {"veredito": "correto", "latencia_ms": 92.0}}),
        json.dumps({"ts": "2026-09-30T07:00:00-03:00", "origem": "outra-sessao",
                    "tipo": "SESSAO_FIM", "run_id": "r-42",
                    "payload": {"estimulo": "sessao sem path nem ref no envelope"}}),
    ]) + "\n", encoding="utf-8")
    ilha = s / "nu-prefilter.jsonl"  # ilha crua no mesmo dir: NÃO é arquivo diário
    ilha.write_text(json.dumps({"ts": "2026-09-30T06:04:14", "template": "x",
                                "veredito": "suspeito"}) + "\n", encoding="utf-8")
    ilha_bytes = ilha.read_bytes()
    rc, r = roda("--once", "--from-start", "--spine-dir", s, "--state-file", st,
                 "--inbox-dir", inbox, "--jev-url", f"http://{urls['jev']}/v1/decisions",
                 "--rwkv-url", f"http://{urls['rwkv']}/completion",
                 "--needle-url", "http://127.0.0.1:1/complete")
    check("t9-exit0", rc == 0, f"rc={rc} {r}")
    check("t9-le-so-diarios", r.get("lidos") == 2 and r.get("processados") == 2, str(r))
    check("t9-ilha-crua-intocada", ilha.read_bytes() == ilha_bytes
          and b"reactor_resultado" not in ilha.read_bytes())
    rs = resultados(s)
    refs = {p["payload"]["evento_ref"] for p in rs}
    check("t9-ref-presente-e-ausente", refs == {"ga-inj-001", "?"}, str(refs))
    check("t9-sem-envelope-invalido", r.get("invalidos") == 0, str(r))


def main():
    if BASE.exists():
        shutil.rmtree(BASE)
    BASE.mkdir(parents=True)
    urls = {"jev": sobe(FakeJev), "rwkv": sobe(FakeRwkv), "needle": sobe(FakeNeedle)}
    nota = BASE / "nota-catalogavel.md"
    t1_t2_t3(urls, nota)
    t4(urls, nota)
    t5(urls, nota)
    t6()
    t7()
    t8(urls, nota)
    t9(urls)
    print(f"SUITE {'OK' if not FALHAS else 'FALHOU'} — {len(FALHAS)} falha(s)", flush=True)
    if FALHAS:
        print("FALHAS: " + ", ".join(FALHAS), flush=True)
    return 0 if not FALHAS else 1


if __name__ == "__main__":
    sys.exit(main())
