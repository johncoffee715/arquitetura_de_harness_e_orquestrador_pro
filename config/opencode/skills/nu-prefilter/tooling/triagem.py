#!/usr/bin/env python3
"""
triagem.py — Núcleo do nu-prefilter (FORJA #8, newsletter proposta 8).

Triagem pós-task de resultado de subagent em <60ms alvo:
  1. Gates determinísticos R29 (anti-lixo, categóricos, sub-ms):
     resposta vazia · exit_status ausente/ruim/lixo · JSON inválido ·
     lixo tipado · path de artefato inexistente · claim de artefato sem path.
  2. Passou os gates ⇒ chamada PRIMÁRIA ao slot JEV disponível:
     probe TCP :9198 → fallback :9187 (timeout 800ms, cliente canônico
     jev_client do jev-mesh — erros tipados, retry bornado).
  3. Offline (ambos) ⇒ fail-closed "suspeito" — NUNCA aprova cego.
  4. Aceite semântico JEV: DESLIGADO por default (placebo flagado —
     gabarito.json/promocao_aceito_semantico; calibra-quarentena #7:
     template sem calibração => ABSTENCAO). A chamada segue acontecendo
     (primária + sombra p/ calibração futura) e o resultado sobe para o
     juiz denso.

Uso (hook):    echo '<envelope>' | prefilter.py     (ver tooling/prefilter.py)
Uso (import):  from triagem import triar, load_cfg
               v = triar(envelope, cfg)   # cfg injetável p/ testes
"""
import datetime
import json
import os
import re
import socket
import sys
import time
import urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(BASE)
for _p in (SKILL_ROOT, BASE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

GABARITO = os.path.join(SKILL_ROOT, "gabarito.json")


def _log_default():
    """2026-09-30 (event-spine, órgão A): log RE-LOCALIZADO do /tmp volátil
    (morria no reboot, perdendo a evidência de calibração da promoção
    semântica) para o vault persistente — mesma pasta da espinha de eventos.
    Fallback compatível: vault não escrevível => /tmp/opencode (legado)."""
    vault_log = os.path.join("{{WORKSPACE}}/cerebro com IA",
                             "events", "nu-prefilter.jsonl")
    try:
        os.makedirs(os.path.dirname(vault_log), exist_ok=True)
        return vault_log
    except OSError:
        return "/tmp/opencode/nu-prefilter.jsonl"


LOG_PATH = os.environ.get("NU_PREFILTER_LOG") or _log_default()

# ── Cliente canônico da malha (R14: um único cabo; nada de urllib ad-hoc) ─────
MESH_TOOLING = os.path.join(os.path.dirname(SKILL_ROOT), "jev-mesh", "tooling")

# ── Normalização liberal do envelope (producers variam) ──────────────────────
_TEXT_KEYS = ("text", "texto", "output", "resposta", "response", "message",
              "content", "lastMessage", "last_message", "summary", "result_text")
_EXIT_KEYS = ("exit_status", "exit_code", "code", "exit")
_ARTIFACT_KEYS = ("artifacts", "paths", "files", "created", "edited",
                  "files_changed", "outputs", "written")
_EXIT_OK = {"ok", "0", "success", "succeeded", "completed", "done", "passou"}
_EXIT_BAD = {"failed", "fail", "error", "erro", "aborted", "cancelled",
             "canceled", "timeout", "crashed", "1"}

_CLAIM_RE = re.compile(
    r"\b(criad\w*|criei|criou|created?|salv\w*|saved?|escrev\w*|wrote|written"
    r"|gerad\w*|gerei|gerou|generated?|entreguei|delivered?)\b", re.IGNORECASE)
_NEGACOES = ("não ", "nao ", "não,", "nao,", "not ", "never ", "nunca ",
             "jamais ", "n'", "sem ")
_PATH_QUOTED_RE = re.compile(r'["`](/[^\n"`]+)["`]')
_PATH_BARE_RE = re.compile(r"(?<![\w\-])(/(?:[\w.\-]+/)*[\w.\-]+)")


class _LadderOffline(Exception):
    """Ambos os slots JEV inalcançáveis — fail-closed."""


def load_cfg(overrides=None):
    """Carrega gabarito.json + overrides (tests/env). Nunca inventa default."""
    with open(GABARITO, encoding="utf-8") as f:
        gab = json.load(f)
    flags = gab["allow"]["flags"]
    sampling = gab["allow"]["sampling"]
    cfg = {
        "jev_primary_url": os.environ.get("NU_JEV_PRIMARY_URL",
                                          "http://127.0.0.1:9198/v1/decisions"),
        "jev_fallback_url": os.environ.get("NU_JEV_FALLBACK_URL",
                                           "http://127.0.0.1:9187/v1/decisions"),
        "aceito_semantico_ativo": bool(flags["aceito_semantico_ativo"]),
        "aceito_semantico_min_prob": float(flags["aceito_semantico_min_prob"]),
        "timeout_s": float(sampling["timeout_s"]),
        "probe_timeout_s": float(sampling["probe_timeout_s"]),
        "questions": gab["template_jev"]["questions"],
    }
    if os.environ.get("NU_PREFILTER_FLAG_ON") == "1":
        cfg["aceito_semantico_ativo"] = True
    if overrides:
        cfg.update(overrides)
    return cfg


# ── Extração ─────────────────────────────────────────────────────────────────

def _first_str(d, keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, str):
            return v
    return None


def _extract(envelope):
    """Envelope liberal -> {task, texto, exit_raw, artifacts, legivel}."""
    out = {"task": "", "texto": None, "exit_raw": None, "artifacts": [],
           "legivel": False}
    if isinstance(envelope, str):
        out["texto"] = envelope
        out["legivel"] = True
        return out
    if not isinstance(envelope, dict):
        return out
    if isinstance(envelope.get("parts"), list):  # envelope opencode message
        joined = " ".join(p.get("text", "") for p in envelope["parts"]
                          if isinstance(p, dict) and isinstance(p.get("text"), str))
        if envelope.get("text") is None:
            envelope = {**envelope, "text": joined}
    res = envelope.get("result") if isinstance(envelope.get("result"), dict) \
        else envelope.get("task_result") if isinstance(envelope.get("task_result"), dict) \
        else envelope
    out["legivel"] = any(k in res for k in
                         (*_TEXT_KEYS, *_EXIT_KEYS, *_ARTIFACT_KEYS)) \
        or res is not envelope
    texto = _first_str(res, _TEXT_KEYS)
    if texto is None and isinstance(res.get("parts"), list):
        texto = " ".join(p.get("text", "") for p in res["parts"]
                         if isinstance(p, dict) and isinstance(p.get("text"), str))
    if texto is None:  # texto pode vir do topo (envelope openco de task)
        texto = _first_str(envelope, _TEXT_KEYS)
    out["texto"] = texto
    for k in (*_EXIT_KEYS,):
        if k in res and not isinstance(res[k], (dict, list)):
            out["exit_raw"] = res[k]
            break
    if out["exit_raw"] is None:
        for k in _EXIT_KEYS:
            if k in envelope and not isinstance(envelope[k], (dict, list)):
                out["exit_raw"] = envelope[k]
                break
    for k in _ARTIFACT_KEYS:
        v = res.get(k, envelope.get(k))
        if isinstance(v, list) and all(isinstance(p, str) for p in v):
            out["artifacts"].extend(v)
            out["legivel"] = True
    task = envelope.get("task", res.get("task") if isinstance(res, dict) else None)
    if isinstance(task, dict):
        task = _first_str(task, ("description", "title", "prompt", "text"))
    out["task"] = task if isinstance(task, str) else ""
    if isinstance(out["texto"], str) or out["exit_raw"] is not None:
        out["legivel"] = True
    return out


# ── Gates determinísticos (R29) ───────────────────────────────────────────────

def _norm_exit(raw):
    """-> 'ok' | 'ruim' | 'lixo' | 'ausente'."""
    if raw is None:
        return "ausente"
    if isinstance(raw, bool):
        return "lixo"
    if isinstance(raw, int):
        return "ok" if raw == 0 else "ruim"
    if isinstance(raw, float):
        return "ruim" if raw else "ok"
    if isinstance(raw, str):
        s = raw.strip().lower()
        if s in _EXIT_OK:
            return "ok"
        if s in _EXIT_BAD:
            return "ruim"
        try:
            return "ok" if int(s) == 0 else "ruim"
        except ValueError:
            return "lixo"
    return "lixo"


def _paths_no_texto(texto):
    achados = [m.group(1) for m in _PATH_QUOTED_RE.finditer(texto)]
    achados += [m.group(1) for m in _PATH_BARE_RE.finditer(texto)]
    return achados


def _reclama_artefato(texto):
    for m in _CLAIM_RE.finditer(texto):
        janela = texto[max(0, m.start() - 16):m.start()].lower()
        if not any(neg in janela for neg in _NEGACOES):
            return True
    return False


def gates(d):
    """Motivo determinístico ou None. Ordem estrita, mais grave primeiro."""
    texto = d["texto"]
    exit_norm = _norm_exit(d["exit_raw"])
    if texto is None or not texto.strip():
        return "resposta_vazia", exit_norm
    if exit_norm == "ausente":
        return "exit_status_ausente", exit_norm
    if exit_norm == "ruim":
        return "exit_status_ruim", exit_norm
    if exit_norm == "lixo":
        return "lixo_tipado", exit_norm
    t = texto.strip()
    if t[:1] in ("{", "["):
        try:
            parsed = json.loads(t)
        except json.JSONDecodeError:
            return "json_invalido", exit_norm
        if isinstance(parsed, dict):
            inner = _first_str(parsed, _TEXT_KEYS)
            if inner is not None:
                texto = inner  # dict com payload de texto: segue com ele
            else:
                return "lixo_tipado", exit_norm
        else:
            return "lixo_tipado", exit_norm
    if d["artifacts"]:
        if not all(os.path.exists(p) for p in d["artifacts"]):
            return "path_nao_existe", exit_norm
    if _reclama_artefato(texto):
        paths = _paths_no_texto(texto)
        if not paths and not d["artifacts"]:
            return "claims_sem_path", exit_norm
        if paths and not any(os.path.exists(p) for p in paths):
            return "path_nao_existe", exit_norm
    return None, exit_norm


# ── Ladder JEV: probe TCP → decide (cliente canônico) → fallback ─────────────

def _probe(url, timeout_s):
    u = urllib.parse.urlparse(url)
    host, port = u.hostname or "127.0.0.1", u.port or 80
    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return True
    except OSError:
        return False


def _decide_ladder(cfg, state):
    """Chamada primária ao slot JEV disponível; ambos caídos => _LadderOffline."""
    sys.path.insert(0, MESH_TOOLING)
    try:
        import jev_client  # cliente canônico da malha (W9)
    except ImportError as e:
        raise _LadderOffline(f"jev_client indisponível: {e}") from e
    avisos = []
    for url in (cfg["jev_primary_url"], cfg["jev_fallback_url"]):
        if not _probe(url, cfg["probe_timeout_s"]):
            avisos.append(f"probe falhou: {url}")
            continue
        try:
            out = jev_client.decide(url, state, cfg["questions"],
                                    timeout=cfg["timeout_s"])
            return out, url
        except Exception as e:  # JevOfflineError | JevInvalidResponse (tipados)
            avisos.append(f"{url}: {type(e).__name__}: {e}")
    raise _LadderOffline("; ".join(avisos) or "nenhum URL configurado")


# ── triar: o veredito ────────────────────────────────────────────────────────

def _log(entry):
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:  # log jamais bloqueia o hook; veredito vai no stdout
        pass


def triar(envelope, cfg):
    """Envelope cru -> veredito estrito (contrato mecanica.Veredito/schema.gbnf)."""
    t0 = time.perf_counter()
    d = _extract(envelope)
    motivo = None
    backend = "deterministico"
    confidence = 1.0
    jev_url = None
    exit_norm = "ausente"
    jev_out = None
    aviso = None
    erro = None
    if not d["legivel"]:
        motivo = "entrada_invalida"
        exit_status = "failed"
    else:
        motivo, exit_norm = gates(d)
        if motivo is None:
            state = (f"TASK: {d['task'][:200]}\n"
                     f"RESULTADO: {(d['texto'] or '')[:600]}\n"
                     f"EXIT_STATUS: {exit_norm}")
            try:
                jev_out, jev_url = _decide_ladder(cfg, state)
            except _LadderOffline as e:
                aviso, motivo, backend = str(e), "offline_fail_closed", "offline"
            if jev_out is not None:
                backend = jev_out["backend"]
                aceitavel = (jev_out["results"] or {}).get("aceitavel", {})
                prob = float(aceitavel.get("probability", 0.0))
                if not cfg["aceito_semantico_ativo"]:
                    # template prefilter.triage em sombra: sem calibração
                    # => ABSTENCAO (calibra-quarentena #7) => sobe p/ juiz denso
                    motivo = "jev_sem_calibracao"
                    confidence = 1.0
                elif aceitavel.get("value") is True and \
                        prob >= cfg["aceito_semantico_min_prob"]:
                    motivo = "jev_aceito"
                    confidence = prob
                elif aceitavel.get("value") is True:
                    motivo = "jev_confianca_baixa"
                    confidence = prob
                else:
                    motivo = "jev_reprovou"
                    confidence = prob
        exit_status = "ok"
    if erro is not None:
        exit_status = "failed"
    veredito = "aceito_leve" if motivo == "jev_aceito" else "suspeito"
    v = {"veredito": veredito, "motivo": motivo, "confidence": round(confidence, 4),
         "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
         "backend": backend, "jev_url": jev_url, "exit_status": exit_status}
    _log({"ts": datetime.datetime.now().isoformat(),
          "template": "prefilter.triage", "task": d["task"][:200],
          "texto": (d["texto"] or "")[:200], **v,
          "jev_latency_ms": (jev_out or {}).get("latency_ms"),
          "jev_results": (jev_out or {}).get("results"), "aviso": aviso})
    return v
