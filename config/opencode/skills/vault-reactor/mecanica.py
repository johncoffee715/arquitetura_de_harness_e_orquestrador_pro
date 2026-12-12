#!/usr/bin/env python3
"""mecanica.py — vault-reactor: LOOP REATIVO do vault (órgão C da mente coletiva).

Pipeline por evento (spec C):
  espinha events/YYYY-MM-DD.jsonl (append-only, formato do órgão A)
  → L0   parse: stdlib AUTORITATIVO; Needle :8097 é consulta sombra (só se a porta
          vive — probe antes; morto ⇒ stdlib puro). Gap-map: :8097 é o Needle 2
          VIVO; :9091 é drift da spec antiga.
  → L0.5 classificação semântica: RWKV7 :9084 (GBNF curto);
          offline/resposta inválida ⇒ heurística DOCUMENTADA (fail-open).
  → L1   JEV :9198 decide a rota: ignorar | delta_aprendiz |
          catalogar_bibliotecario | medir_cientista.
          JEV offline/decisão inválida ⇒ FAIL-CLOSED: evento FICA na fila
          (NUNCA drop) + alerta. Nenhum evento é marcado como processado.
  → executor da rota age → resultado volta como evento-resultado na espinha
    (loop fechado auditável).

Urgência límbica (spec invariante 2): tipo FALHA_CRITICA ⇒ prioridade imediata
na fila (processado primeiro; JEV "urgente" registrado no evento-resultado).

Checkpoint persistido (data/reactor-state.json): offsets por arquivo +
done-map + contadores. Reinício NUNCA reprocessa: offset avança só após
processado; done-map protege --from-start de re-executar ações. State fresco
sem --from-start ⇒ lê do FINAL (tail).

Modes: --once (drena e sai; default) · --daemon (loop com debounce; DOCUMENTADO
NO SKILL.md, NÃO registrado em timer/serviço nenhum).

Envelope consumido (canônico do órgão A event-spine): obrigatórios ts/origem/tipo;
opcionais path/ref/payload/run_id. Apenas arquivos diários YYYY-MM-DD.jsonl são
espinha — ilhas cruas no mesmo dir (ex.: nu-prefilter.jsonl) NÃO são consumidas.

Exit: 0 ok · 1 fail-closed/pendentes · 2 uso · 3 resumo fora do schema.gbnf.
"""
import argparse
import ast
import datetime
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
VAULT = pathlib.Path(os.environ.get(
    "VAULT_REACTOR_VAULT", "{{WORKSPACE}}/cerebro com IA"))
DEFAULTS = {
    "spine": VAULT / "events",
    "state": HERE / "data" / "reactor-state.json",
    "inbox": VAULT / "aprendizados" / "inbox",
    "jev": "http://127.0.0.1:9198/v1/decisions",
    "rwkv": "http://127.0.0.1:9084/completion",
    "needle": "http://127.0.0.1:8097/complete",  # gap-map: :8097 VIVO; :9091 é drift
    "catalogar": HERE.parent / "bibliotecario" / "tooling" / "catalogar.py",
    "agenda": HERE.parent / "secretario" / "tooling" / "agenda.py",
    # degrau 3 roadmap senciente (2026-10-23): hook do eu.md auto-modelo
    "eu": HERE.parent / "bibliotecario" / "tooling" / "eu.py",
}
ROTAS = ("ignorar", "delta_aprendiz", "catalogar_bibliotecario", "medir_cientista")
ORIGEM_SELF = "vault-reactor"
ARQUIVO_DIA = re.compile(r"^\d{4}-\d{2}-\d{2}\.jsonl$")
# evento de fecho (commits R113): dispara a regeneração do eu.md (degrau 3).
# Padrão pré-registrado: casa SESSAO_FIM (convenção da fixture própria),
# FECHO_R113/SESSAO_FECHADA futuros e qualquer tipo com 'fecho'.
FECHO_RE = re.compile(r"(?i)(fecho|sessao_fim|sessao_fechada)")
DONE_MAX = 5000

GBNF_CLASS = (
    'root ::= "{" ws "\\"rota_sugerida\\"" ws ":" ws rota ws "," '
    'ws "\\"critico\\"" ws ":" ws bool ws "}"\n'
    'rota ::= "\\"ignorar\\"" | "\\"delta_aprendiz\\"" '
    '| "\\"catalogar_bibliotecario\\"" | "\\"medir_cientista\\""\n'
    'bool ::= "true" | "false"\n'
    "ws ::= [ \\t\\n]*\n"
)
# Heurística DOCUMENTADA (fallback do L0.5 — RWKV offline/resposta inválida).
# NUNCA decide a rota: é hint para o JEV + classificador de registro.
_PALAVRAS_DELTA = ("licao", "lição", "aprendizado", "delta", "insight",
                   "descoberta", "descuberta", "transcricao", "transcrição",
                   "sessao encerrou", "evidencia", "evidência")
_PALAVRAS_CRITICO = ("falha_critica", "falha crítica", "divergencia",
                     "divergência", "porta morta", "oom", "corrompido",
                     "recusou conexao", "recusou conexão")


class JevOffline(Exception):
    """Malha JEV inalcançável/sem contrato — fail-closed: fila preserva."""


class DecisaoInvalida(Exception):
    """JEV respondeu rota fora do vocabulário — fail-closed: fila preserva."""


# ── util ──────────────────────────────────────────────────────────────────────
def _agora():
    """ts aware-local (alinhado ao órgão A: arquivo do dia = data do ts)."""
    return datetime.datetime.now().astimezone().isoformat()


def _porta_viva(url, timeout=1.0):
    m = re.match(r"https?://([^/:]+):(\d+)", url or "")
    if not m:
        return False
    try:
        with socket.create_connection((m.group(1), int(m.group(2))), timeout=timeout):
            return True
    except OSError:
        return False


def _post(url, body, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# ── L0 — envelope (contrato do órgão A: ts/origem/tipo obrigatórios) ──────────
def _validar_envelope(ev):
    if not isinstance(ev, dict):
        return ["evento não é objeto JSON"]
    erros = []
    for k in ("ts", "origem", "tipo"):
        v = ev.get(k)
        if not isinstance(v, str) or not v.strip():
            erros.append(f"campo_obrigatorio_faltando:{k}")
    if isinstance(ev.get("ts"), str) and ev.get("ts", "").strip():
        try:
            datetime.datetime.fromisoformat(ev["ts"])
        except ValueError:
            erros.append("ts_nao_e_iso8601")
    for k in ("path", "ref", "run_id"):
        if k in ev and not isinstance(ev[k], str):
            erros.append(f"campo_{k}_nao_e_str")
    return erros


def _l0(ev, linha, needle_vivo, needle_url):
    """L0 — stdlib é AUTORITATIVO; Needle :8097 é consulta sombra (probe antes).
    O contrato HTTP do :8097 não é documentado no vault ⇒ a consulta NUNCA é
    árbitro do envelope (anti-alucinação R29); 1 falha desliga o ciclo inteiro."""
    motor, hint = "stdlib", None
    if needle_vivo[0]:
        try:
            out = _post(needle_url, {"input": f"L0 evento vault: {linha[:300]}"}, timeout=2)
            calls = out.get("function_calls") if isinstance(out, dict) else None
            hint = (calls or [{}])[0].get("name") if calls else None
            motor = "needle8097+stdlib"
        except Exception:
            needle_vivo[0] = False
    return motor, hint


# ── L0.5 — classificação semântica (RWKV7 :9084, GBNF curto) ─────────────────
def _heuristica(ev):
    txt = " ".join([str(ev.get("tipo", "")), str(ev.get("path", "")),
                    str(ev.get("ref", "")),
                    json.dumps(ev.get("payload", ""), ensure_ascii=False)]).lower()
    critico = ev.get("tipo") == "FALHA_CRITICA" or any(p in txt for p in _PALAVRAS_CRITICO)
    if critico:
        return "medir_cientista", True
    if any(p in txt for p in _PALAVRAS_DELTA):
        return "delta_aprendiz", False
    if ev.get("tipo") == "NOTA_NOVA":
        return "catalogar_bibliotecario", False
    return "ignorar", False


def _classificar(ev, rwkv_url):
    ref = str(ev.get("ref") or "?")
    prompt = (f"Classifique o evento do vault em UMA rota e diga se é crítico.\n"
              f"evento_ref={ref}\ntipo={ev.get('tipo')}\norigem={ev.get('origem')}\n"
              f"path={ev.get('path', '')}\n"
              f"payload={json.dumps(ev.get('payload', ''), ensure_ascii=False)[:400]}\n"
              f"Responda apenas o JSON com rota_sugerida em {list(ROTAS)} e critico true|false.")
    try:
        out = _post(rwkv_url, {"prompt": prompt, "grammar": GBNF_CLASS,
                               "n_predict": 64, "temperature": 0.2, "stream": False},
                    timeout=20)
        dados = json.loads((out.get("content") or out.get("completion") or ""))
        rota = dados.get("rota_sugerida")
        if rota not in ROTAS:
            raise ValueError(f"rota fora do vocabulário: {rota!r}")
        critico = bool(dados.get("critico")) or ev.get("tipo") == "FALHA_CRITICA"
        return rota, critico, "rwkv7-9084"
    except Exception:
        rota, critico = _heuristica(ev)
        return rota, critico, "heuristica-fallback"


# ── L1 — JEV :9198 decide a rota (espelho mínimo do contrato /v1/decisions) ──
def _decidir_jev(ev, hint, critico, jev_url):
    ref = str(ev.get("ref") or "?")
    state = (f"evento_ref={ref} tipo={ev.get('tipo')} origem={ev.get('origem')} "
             f"path={ev.get('path', '')} classificacao_rwkv={hint} critico={critico} "
             f"payload={json.dumps(ev.get('payload', ''), ensure_ascii=False)[:300]}")
    questions = {
        "rota": {"type": "choice", "criteria": list(ROTAS)},
        "urgente": {"type": "noul", "instructions":
                     "Evento crítico (falha grave, divergência comfy-truth, porta morta "
                     "inesperada) exige prioridade imediata?"},
    }
    try:
        out = _post(jev_url, {"state": state, "questions": questions}, timeout=10)
    except Exception as e:
        raise JevOffline(f"{type(e).__name__}: {e}") from e
    results = out.get("results") if isinstance(out, dict) else None
    if not isinstance(results, dict):
        raise DecisaoInvalida(f"resposta sem results: {str(out)[:120]}")
    r = results.get("rota", {})
    rota = r.get("choice") or r.get("value")
    if rota not in ROTAS:
        raise DecisaoInvalida(f"rota fora do vocabulário: {rota!r}")
    urgente = bool(results.get("urgente", {}).get("value"))
    return rota, urgente


# ── executores das rotas ──────────────────────────────────────────────────────
def _exec_delta(ev, eid, inbox):
    """Rota delta_aprendiz: nota-candidato em aprendizados/inbox/ (R108: raw de
    delta, NÃO é delta final — o gate do aprendiz decide a promoção)."""
    inbox = pathlib.Path(inbox)
    inbox.mkdir(parents=True, exist_ok=True)
    fp = hashlib.sha1(eid.encode()).hexdigest()[:10]
    hoje = datetime.date.today().isoformat()
    path = inbox / f"{hoje}_{fp}.md"
    if path.exists():
        return {"acao": "nota_candidato_gravada", "detalhe": {"nota": str(path), "dedupe": True}}
    payload = ev.get("payload")
    estimulo = (payload.get("estimulo") if isinstance(payload, dict)
                else str(payload) if payload else "")
    path.write_text(f"""---
tipo: delta-candidato
evento_id: "{eid}"
data: "{hoje}"
origem: "{ev.get('origem', '')}"
fonte: {{ref: "{ev.get('ref', '')}", path: "{ev.get('path', '')}"}}
status: candidato
revisar: true
---

# delta-candidato (R108: raw de delta — NÃO é delta final)

**Estímulo:** {estimulo}
**Fonte:** {ev.get('path', '')} (ref: {ev.get('ref', '')})
**Próximo passo:** aprendiz/mecanica.py valida self/fonte/confiança antes de
promover a delta. Sem evidência = não vira delta (invariante 1 da spec).
""", encoding="utf-8")
    return {"acao": "nota_candidato_gravada", "detalhe": {"nota": str(path)}}


def _exec_catalogar(ev, catalogar_path):
    """Rota catalogar_bibliotecario: delega ao catalogar.py via subprocess."""
    alvo = ev.get("path", "")
    if not pathlib.Path(catalogar_path).exists():
        return {"acao": "falha_executora",
                "detalhe": {"erro": f"catalogar.py ausente: {catalogar_path}"}}
    if not alvo or not pathlib.Path(alvo).exists():
        return {"acao": "falha_executora",
                "detalhe": {"erro": f"path do evento não existe em disco: {alvo!r}"}}
    try:
        r = subprocess.run([sys.executable, str(catalogar_path), alvo],
                           capture_output=True, text=True, timeout=30)
        saida = r.stdout.strip()
        parte = saida.split("=>", 1)[1].strip() if "=>" in saida else "[]"
        tags = ast.literal_eval(parte)
        return {"acao": "catalogado", "detalhe": {"tags": tags}}
    except Exception as e:
        return {"acao": "falha_executora", "detalhe": {"erro": f"catalogar falhou: {e}"}}


def _exec_medir(state):
    """Rota medir_cientista: incrementa contador p/ cientista (commit atômico
    com o done-map no mesmo write do state)."""
    contador = int(state["counters"].get("medir_cientista", 0)) + 1
    return {"acao": "contador_medicao", "detalhe": {"contador": contador}}


# ── espinha (órgão A) ─────────────────────────────────────────────────────────
def _arquivo_hoje(spine_dir):
    dia = datetime.datetime.now().astimezone().date().isoformat()
    return pathlib.Path(spine_dir) / f"{dia}.jsonl"


_IO_LOCK_ANEXAR = None   # cache da delegação duck-typed ao órgão B (vault-io-lock)


def _io_lock_anexar():
    """IMPORT duck-typed do órgão B: presente ⇒ anexos à espinha passam pelo
    flock per-alvo + dedupe por linha canônica (spec B: escrita serializada);
    ausente/quebrado ⇒ None (o loop NUNCA depende do órgão B para viver)."""
    global _IO_LOCK_ANEXAR
    if _IO_LOCK_ANEXAR is not None:
        return _IO_LOCK_ANEXAR[1] if _IO_LOCK_ANEXAR[0] else None
    cam = HERE.parent / "vault-io-lock" / "vault_lock.py"
    ok, fn = False, None
    if cam.exists():
        try:
            spec = importlib.util.spec_from_file_location("vault_reactor_io_lock", cam)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            cand = getattr(mod, "anexar_linha", None)
            if callable(cand):
                ok, fn = True, cand
        except Exception:
            ok, fn = False, None
    _IO_LOCK_ANEXAR = (ok, fn)
    return fn


def _anexar(spine_dir, ev):
    """Append à espinha do dia: delega ao órgão B quando vivo (lock serializado
    + dedupe); fallback stdlib append-only (linha completa, nunca meio-escrita)."""
    spine_dir = pathlib.Path(spine_dir)
    spine_dir.mkdir(parents=True, exist_ok=True)
    linha = json.dumps(ev, ensure_ascii=False)
    fn = _io_lock_anexar()
    if fn is not None:
        try:
            fn(str(_arquivo_hoje(spine_dir)), linha, origem=ORIGEM_SELF)
            return
        except Exception:
            pass  # órgão B quebrou em runtime ⇒ stdlib (fail-open do transporte)
    with _arquivo_hoje(spine_dir).open("a", encoding="utf-8") as f:
        f.write(linha + "\n")


def _evento_resultado(ev, eid, payload):
    alvo = payload["detalhe"].get("nota") or ev.get("path", "") or ""
    return {"ts": _agora(), "origem": ORIGEM_SELF, "tipo": "reactor_resultado",
            "path": str(alvo), "ref": eid, "payload": payload}


def _alerta(data_dir, state, spine_dir, tipo, detalhe):
    """Alerta: sempre auditável (espinha + alerts.jsonl do state dir) — nunca silencia."""
    state["counters"]["alertas"] = int(state["counters"].get("alertas", 0)) + 1
    reg = {"ts": _agora(), "tipo": tipo, "detalhe": detalhe}
    try:
        pathlib.Path(data_dir).mkdir(parents=True, exist_ok=True)
        with (pathlib.Path(data_dir) / "alerts.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    except OSError:
        pass
    _anexar(spine_dir, {"ts": _agora(), "origem": ORIGEM_SELF, "tipo": "reactor_alerta",
                        "path": "", "ref": "ciclo", "payload": reg})
    return reg


# ── state (checkpoint persistido) ─────────────────────────────────────────────
def _carregar_state(p):
    fresh = {"files": {}, "done": {}, "counters": {"medir_cientista": 0, "alertas": 0}}
    if not p.exists():
        return fresh
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return fresh  # state corrompido ⇒ fresh (tail): nunca inventa done
    for k, v in fresh.items():
        d.setdefault(k, v)
    d.setdefault("counters", {}).setdefault("medir_cientista", 0)
    d["counters"].setdefault("alertas", 0)
    return d


def _gravar_state(p, state):
    p.parent.mkdir(parents=True, exist_ok=True)
    while len(state["done"]) > DONE_MAX:
        state["done"].pop(next(iter(state["done"])))
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def _carregar(spine_dir, state, have_state, from_start):
    """Lê a espinha DO CHECKPOINT em diante. Só arquivos diários YYYY-MM-DD.jsonl
    (ilhas cruas no mesmo dir não são espinha). Linha parcial (sem \\n) espera."""
    pend, bases = [], {}
    spine_dir = pathlib.Path(spine_dir)
    if not spine_dir.exists():
        return pend, bases
    for f in sorted(spine_dir.glob("*.jsonl")):
        if not ARQUIVO_DIA.match(f.name):
            continue
        if from_start:
            off = 0
        elif f.name in state["files"]:
            off = int(state["files"][f.name])
        elif have_state:
            off = 0            # arquivo novo: nunca foi processado
        else:
            off = f.stat().st_size  # state fresco ⇒ lê do FINAL
        bases[f.name] = off
        data = f.read_bytes()
        pos = off
        while pos < len(data):
            nl = data.find(b"\n", pos)
            if nl == -1:
                break
            linha = data[pos:nl].decode("utf-8", "replace").strip()
            if linha:
                pend.append({"arquivo": f.name, "ini": pos, "fim": nl + 1, "linha": linha})
            pos = nl + 1
    return pend, bases


def _offsets_finais(state, eventos, bases):
    """Offset por arquivo = maior prefixo CONTÍGUO de eventos done (ordem de
    leitura). Processar crítico antes do resto nunca avança offset além do gap."""
    finais = dict(state["files"])
    por_arq = {}
    for it in eventos:
        por_arq.setdefault(it["arquivo"], []).append(it)
    for fname, base in bases.items():
        off = base
        for it in por_arq.get(fname, []):
            if it.get("done"):
                off = it["fim"]
            else:
                break
        finais[fname] = off
    return finais


def _commit(state, st_path, eventos, bases):
    state["files"] = _offsets_finais(state, eventos, bases)
    _gravar_state(st_path, state)


# ── o ciclo consumidor ────────────────────────────────────────────────────────
def _ciclo(a, state, have_state, st_path, modo):
    spine_dir = pathlib.Path(a.spine_dir)
    # duck-typing da espinha (órgão A): formato materializado se ausente
    spine_dir.mkdir(parents=True, exist_ok=True)
    if not _arquivo_hoje(spine_dir).exists():
        _anexar(spine_dir, {"ts": _agora(), "origem": ORIGEM_SELF,
                            "tipo": "SPINE_BOOTSTRAP", "path": str(spine_dir),
                            "ref": "genesis",
                            "payload": {"estimulo": "espinha materializada pelo "
                                        "vault-reactor (formato órgão A)"}})
    pend, bases = _carregar(spine_dir, state, have_state, a.from_start)
    needle_vivo = [_porta_viva(a.needle_url)]

    eventos = []
    for ln in pend:
        eid = f"{ln['arquivo']}:{ln['ini']}"
        it = {"eid": eid, "done": False, "ev": None, "invalido": None, **ln}
        try:
            ev = json.loads(ln["linha"])
        except json.JSONDecodeError as e:
            it["invalido"] = [f"linha_nao_e_json:{e}"]
            eventos.append(it)
            continue
        it["ev"] = ev
        erros = _validar_envelope(ev)
        if erros:
            it["invalido"] = erros
        elif eid in state["done"]:
            it["done"] = True  # checkpoint: nunca reprocessa
        elif ev.get("origem") == ORIGEM_SELF:
            state["done"][eid] = {"rota": "self-skip", "ts": _agora()}
            it["done"] = True  # resultado/alerta próprio: auditoria, não re-age
        eventos.append(it)

    roteaveis = [it for it in eventos if it["ev"] is not None
                 and not it["invalido"] and not it["done"]]
    invalidos = [it for it in eventos if it["invalido"]]
    # urgência límbica (invariante 2): FALHA_CRITICA primeiro, resto estável
    roteaveis.sort(key=lambda it: (0 if it["ev"].get("tipo") == "FALHA_CRITICA" else 1,
                                   it["arquivo"], it["ini"]))

    resumo = {"modo": modo, "lidos": len(pend), "invalidos": 0, "processados": 0,
              "por_rota": {r: 0 for r in ROTAS}, "criticos_primeiro": True,
              "ordem": [], "pendentes": 0, "resultados": 0,
              "fail_closed": False, "alerta": None}
    flags_crit = []

    # envelopes inválidos: rejeitados COM auditoria (nunca silenciosos, nunca
    # bloqueiam a fila — a linha fica na espinha append-only para sempre)
    for it in invalidos:
        payload = {"evento_id": it["eid"], "evento_ref": "?", "rota": "invalido",
                   "acao": "rejeitado_envelope_invalido", "classificador": "n/a",
                   "urgente_jev": False, "l0": "stdlib", "needle_hint": None,
                   "detalhe": {"erros": it["invalido"]}}
        _anexar(spine_dir, _evento_resultado(it["ev"] or {}, it["eid"], payload))
        _alerta(st_path.parent, state, spine_dir, "envelope_invalido",
                f"{it['eid']}: {it['invalido']}")
        it["done"] = True
        resumo["invalidos"] += 1
        resumo["resultados"] += 1

    for it in roteaveis:
        if resumo["fail_closed"]:
            break
        ev = it["ev"]
        l0motor, needle_hint = _l0(ev, it["linha"], needle_vivo, a.needle_url)
        hint, critico, classificador = _classificar(ev, a.rwkv_url)
        try:
            rota, urgente = _decidir_jev(ev, hint, critico, a.jev_url)
        except JevOffline as e:
            reg = _alerta(st_path.parent, state, spine_dir, "jev_offline",
                          f"malha inalcançável: {e}")
            resumo["fail_closed"] = True
            resumo["alerta"] = (f"JEV offline — FAIL-CLOSED: evento {it['eid']} "
                                f"FICA na fila (nunca drop): {reg['detalhe']}")
            break
        except DecisaoInvalida as e:
            _alerta(st_path.parent, state, spine_dir, "decisao_invalida", str(e))
            resumo["fail_closed"] = True
            resumo["alerta"] = (f"JEV decisão inválida — FAIL-CLOSED: evento "
                                f"{it['eid']} FICA na fila: {e}")
            break
        if rota == "delta_aprendiz":
            out = _exec_delta(ev, it["eid"], a.inbox_dir)
        elif rota == "catalogar_bibliotecario":
            out = _exec_catalogar(ev, a.catalogar)
        elif rota == "medir_cientista":
            out = _exec_medir(state)
        else:
            out = {"acao": "ignorado", "detalhe": {}}
        if out["acao"] == "falha_executora":
            _alerta(st_path.parent, state, spine_dir, "executor",
                    f"{it['eid']}: {out['detalhe']}")
        payload = {"evento_id": it["eid"], "evento_ref": str(ev.get("ref") or "?"),
                   "rota": rota, "acao": out["acao"], "classificador": classificador,
                   "urgente_jev": urgente, "l0": l0motor, "needle_hint": needle_hint,
                   "detalhe": out["detalhe"]}
        _anexar(spine_dir, _evento_resultado(ev, it["eid"], payload))
        if rota == "medir_cientista":
            state["counters"]["medir_cientista"] = out["detalhe"]["contador"]
        state["done"][it["eid"]] = {"rota": rota, "ts": _agora()}
        it["done"] = True
        resumo["processados"] += 1
        resumo["por_rota"][rota] += 1
        resumo["resultados"] += 1
        resumo["ordem"].append(str(ev.get("ref") or it["eid"]))
        flags_crit.append(ev.get("tipo") == "FALHA_CRITICA")
        _commit(state, st_path, eventos, bases)

    resumo["pendentes"] = sum(1 for it in roteaveis if not it["done"])
    idx_crit = [i for i, c in enumerate(flags_crit) if c]
    idx_norm = [i for i, c in enumerate(flags_crit) if not c]
    resumo["criticos_primeiro"] = (not idx_crit or not idx_norm
                                   or max(idx_crit) < min(idx_norm))
    _commit(state, st_path, eventos, bases)
    return resumo


# ── validação da própria saída (schema.gbnf espelhado; nada de JSON solto) ────
def _validar_resumo(r):
    e = []
    if not isinstance(r, dict):
        return ["raiz não é objeto"]
    modo = r.get("modo")
    if modo in ("once", "daemon"):
        for k in ("lidos", "invalidos", "processados", "pendentes", "resultados"):
            if not isinstance(r.get(k), int) or r[k] < 0:
                e.append(f"{k} deve ser int>=0")
        pr = r.get("por_rota")
        if (not isinstance(pr, dict) or set(pr) != set(ROTAS)
                or not all(isinstance(v, int) and v >= 0 for v in pr.values())):
            e.append("por_rota deve ter exatamente as 4 rotas int>=0")
        if not isinstance(r.get("criticos_primeiro"), bool):
            e.append("criticos_primeiro deve ser bool")
        if not isinstance(r.get("fail_closed"), bool):
            e.append("fail_closed deve ser bool")
        if not isinstance(r.get("ordem"), list) or not all(
                isinstance(x, str) for x in r.get("ordem", [])):
            e.append("ordem deve ser lista[str]")
        if r.get("alerta") is not None and not isinstance(r["alerta"], str):
            e.append("alerta deve ser str|null")
    elif modo == "agenda_due":
        if not isinstance(r.get("emitidos"), int) or r["emitidos"] < 0:
            e.append("emitidos deve ser int>=0")
        if r.get("duck_error") is not None and not isinstance(r["duck_error"], str):
            e.append("duck_error deve ser str|null")
    elif modo == "emit_fixture":
        if not isinstance(r.get("dir"), str) or not r["dir"]:
            e.append("dir deve ser str não-vazio")
        if not isinstance(r.get("eventos"), int):
            e.append("eventos deve ser int")
        if not isinstance(r.get("nota"), str):
            e.append("nota deve ser str")
    else:
        e.append(f"modo inválido: {modo!r}")
    return e


def _emitir(resumo, fail=False):
    erros = _validar_resumo(resumo)
    if erros:
        print(json.dumps({"erro_validacao_saida": erros}, ensure_ascii=False),
              file=sys.stderr, flush=True)
        return 3
    print(json.dumps(resumo, ensure_ascii=False), flush=True)
    return 1 if fail else 0


# ── produtor: agenda due vira evento (duck-typed; não reescreve a agenda) ─────
def _agenda_due(a):
    emitidos, duck_error = 0, None
    try:
        r = subprocess.run([sys.executable, str(a.agenda_path), "due"],
                           capture_output=True, text=True, timeout=30)
        data = json.loads(r.stdout)
        for it in data.get("itens", []):
            _anexar(pathlib.Path(a.spine_dir), {
                "ts": _agora(), "origem": "secretario-agenda", "tipo": "agenda_due",
                "path": str(a.agenda_path), "ref": str(it.get("id", "")),
                "payload": {"descricao": it.get("descricao", ""),
                            "quando": it.get("quando", "")}})
            emitidos += 1
    except Exception as e:
        duck_error = f"agenda.py indisponível/incompreensível (duck-typed): {e}"
    return {"modo": "agenda_due", "emitidos": emitidos, "duck_error": duck_error}


# ── fixture própria (duck-typing da espinha) ─────────────────────────────────
FIXTURE_EVENTOS = [
    ("E007", "HEARTBEAT", "sessions/sense.jsonl",
     {"estimulo": "cron-guard heartbeat: 6 vivos, 0 sinais"}),
    ("E001", "FALHA_CRITICA", "tooling/object_info.json",
     {"estimulo": "comfy-truth: divergencia object_info vs disco no node VAEDecodeTiled"}),
    ("E003", "SESSAO_FIM", "sessions/sessao-x.md",
     {"estimulo": "sessao encerrou; licao empirica: boot sem flags canonicas causa OOM"}),
    ("E002", "FALHA_CRITICA", ":9088",
     {"estimulo": "porta morta inesperada: 9088 recusou conexao (esperado vivo)"}),
    ("E006", "NOTA_NOVA", "{nota}",
     {"estimulo": "nova nota tecnica de render local no vault"}),
    ("E004", "TRANSCRICAO_NOVA", "aprendizados/yt-abc123.md",
     {"estimulo": "nova transcricao com licao sobre atencao fatiada"}),
    ("E008", "WATCHER_REINDEX", "bibliotecario/tooling/watcher.py",
     {"estimulo": "watcher reindexou nota existente"}),
    ("E005", "DELTA_BRUTO", "aprendizados/raw/nota.md",
     {"estimulo": "delta bruto: descuberta empirica sobre KV cache Q4"}),
]
FIXTURE_NOTA = ("# Nota catalogavel\n\n"
                "Render local da pipeline: validacao de render com pipeline local. "
                "A validacao cobre o render da pipeline local e o render de validacao.\n")


def _emitir_fixture(d):
    d = pathlib.Path(d)
    d.mkdir(parents=True, exist_ok=True)
    nota = d / "nota-catalogavel.md"
    nota.write_text(FIXTURE_NOTA, encoding="utf-8")
    linhas = []
    for i, (ref, tipo, path, payload) in enumerate(FIXTURE_EVENTOS):
        ev = {"ts": f"2026-09-30T19:{20 + i:02d}:00-03:00", "origem": "fixture",
              "tipo": tipo, "path": str(nota) if path == "{nota}" else path,
              "ref": ref, "payload": payload}
        linhas.append(json.dumps(ev, ensure_ascii=False))
    (d / "2026-09-30.jsonl").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return {"modo": "emit_fixture", "dir": str(d), "eventos": len(linhas),
            "nota": str(nota)}


# ── main ──────────────────────────────────────────────────────────────────────
def _rodar_ciclo(a, modo):
    st_path = pathlib.Path(a.state_file)
    have_state = st_path.exists()
    state = _carregar_state(st_path)
    return _ciclo(a, state, have_state, st_path, modo)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="vault-reactor — loop reativo do vault (órgão C)")
    mod = ap.add_mutually_exclusive_group()
    mod.add_argument("--once", action="store_true",
                      help="drena a fila e sai (default)")
    mod.add_argument("--daemon", action="store_true",
                     help="loop contínuo com debounce — NÃO registrado em timer algum")
    mod.add_argument("--agenda-due", action="store_true",
                     help="produtor: agenda due vira evento na espinha")
    ap.add_argument("--emit-fixture", metavar="DIR",
                    help="escreve fixture própria (8 eventos) em DIR")
    ap.add_argument("--selftest", action="store_true",
                    help="roda a suíte TDD (test_reactor.py)")
    ap.add_argument("--from-start", action="store_true",
                    help="lê do INÍCIO (done-map impede re-executar ações)")
    ap.add_argument("--interval", type=int, default=15,
                    help="debounce do daemon em segundos (default 15)")
    ap.add_argument("--spine-dir", default=str(DEFAULTS["spine"]))
    ap.add_argument("--state-file", default=str(DEFAULTS["state"]))
    ap.add_argument("--inbox-dir", default=str(DEFAULTS["inbox"]))
    ap.add_argument("--jev-url", default=DEFAULTS["jev"])
    ap.add_argument("--rwkv-url", default=DEFAULTS["rwkv"])
    ap.add_argument("--needle-url", default=DEFAULTS["needle"])
    ap.add_argument("--catalogar", default=str(DEFAULTS["catalogar"]))
    ap.add_argument("--agenda-path", default=str(DEFAULTS["agenda"]))
    a = ap.parse_args(argv)

    if a.selftest:
        return subprocess.run([sys.executable, str(HERE / "test_reactor.py")],
                              timeout=600).returncode
    if a.emit_fixture:
        return _emitir(_emitir_fixture(a.emit_fixture))
    if a.agenda_due:
        return _emitir(_agenda_due(a))
    if a.daemon:
        while True:
            try:
                resumo = _rodar_ciclo(a, "daemon")
                _emitir(resumo)
                time.sleep(max(1, a.interval))
            except KeyboardInterrupt:
                return 0
    resumo = _rodar_ciclo(a, "once")
    return _emitir(resumo, fail=resumo["fail_closed"] or resumo["pendentes"] > 0)


if __name__ == "__main__":
    sys.exit(main())
