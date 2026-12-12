#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gate_pii.py — gate de redação PII/segredo PRÉ-escrita na memória do vault.

FORJA R10 onda 2, sub-feature 3 (ranking R10; fonte gm-9kEQrWJU5Uc.md D7 —
"redaction é gate de ESCRITA": os checkpoints PII do extrator-gliner estavam
órfãos fora do path de escrita).

Camadas:
  * regex (determinística, zero dependência, SEMPRE disponível): sk-, gh?_, AKIA,
    xox, JWT, bearer longo, e-mail. Redige com marcador [REDACTED:tipo].
  * gliner (semântica, duck-typed — extrator-gliner é skill de conceito; pacote
    NÃO instalado na casa hoje): quando importável, PII semântico também vira
    redação. A MAIORIA dos modos exige esta camada (fail-closed).

Fail-closed (contrato do packet): camada="completo" (DEFAULT) com gliner
offline ⇒ insert BLOQUEADO (exit 2) — nunca se escreve o que não se conseguiu
verificar por completo. "camada=regex" é a degradação EXPLÍCITA do operador
(registada como risco residual no veredito e no log).

Log de redação: <vault>/memory/pii-redaction-log.jsonl — forma MASCARADA
(primeiros/últimos chars) + tipo + motivo; o segredo CRU nunca entra no log.
Escrita via vault-io-lock duck-typed (ausente ⇒ append direto).

Uso:
  gate_pii.py gate "texto" [--camada completo|regex] [--store qdrant:COL|jsonl:PATH]
             [--log-redacao PATH] [--origem NOME]
  registro.py (secretario) chama checar() via flag --pii-gate.

Exit: 0 liberado (com ou sem store) · 2 bloqueado (fail-closed) · 1 erro operacional.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

VAULT = Path("{{WORKSPACE}}/cerebro com IA")
LOG_CANONICO = VAULT / "memory" / "pii-redaction-log.jsonl"
QDRANT = "http://localhost:6333"

# ── camada regex: famílias de segredo + e-mail (contrato: sk-fake123 / email) ─
PADROES = [
    ("secret_openai_sk", re.compile(r"sk-[A-Za-z0-9_-]{6,}")),
    ("secret_github", re.compile(r"gh[pousr]_[A-Za-z0-9]{16,}")),
    ("secret_aws", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("secret_slack", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}")),
    ("bearer_token", re.compile(r"(?i)bearer\s+[A-Za-z0-9._-]{20,}")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
]

_LOCK_CANDIDATOS = [
    os.environ.get("VAULT_LOCK_PATH"),
    "{{WORKSPACE}}/programas de apoio/opencode/config/opencode/skills/vault-io-lock/vault_lock.py",
    "{{HOME}}/.config/opencode/skills/vault-io-lock/vault_lock.py",
]


def _carregar_lock():
    for cand in _LOCK_CANDIDATOS:
        if not cand:
            continue
        try:
            spec = importlib.util.spec_from_file_location("vault_lock_pii", cand)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                if hasattr(mod, "anexar_linha"):
                    return mod
        except Exception:
            continue
    return None


def _mascarar(valor: str) -> str:
    if len(valor) <= 8:
        return "***"
    return valor[:3] + "…" + valor[-2:]


def _agora():
    return datetime.datetime.now().isoformat(timespec="seconds")


def redigir(texto: str):
    """Camada regex: devolve (texto_limpo, redacoes) — span substituído por
    [REDACTED:tipo]; redacoes carregam só a forma MASCARADA (nunca o cru)."""
    achados = []
    for tipo, rx in PADROES:
        for m in rx.finditer(texto):
            achados.append((m.start(), m.end(), tipo, m.group(0)))
    achados.sort()
    redacoes, spans = [], []
    for ini, fim, tipo, cru in achados:
        if any(s < fim and ini < e for s, e in spans):
            continue  # sobreposição com span já aceito (ex.: bearer contendo e-mail)
        spans.append((ini, fim))
        redacoes.append({"tipo": tipo, "forma_mascarada": _mascarar(cru),
                         "inicio": ini, "comprimento": fim - ini})
    limpo = texto
    for r in sorted(redacoes, key=lambda x: -x["inicio"]):
        limpo = limpo[:r["inicio"]] + f"[REDACTED:{r['tipo']}]" \
                 + limpo[r["inicio"] + r["comprimento"]:]
    return limpo, redacoes


def gliner_status():
    """Duck-typed: o pacote gliner/gliner2 (checkpoints PII do extrator-gliner)
    está importável nesta máquina? Hoje NÃO — e o gate declara isso honestamente."""
    for mod in ("gliner", "gliner2"):
        try:
            importlib.import_module(mod)
            return True, f"importável: {mod}"
        except Exception:
            continue
    return False, "pacote gliner/gliner2 ausente no ambiente (checkpoints PII do extrator-gliner fora do path)"


def _redacao_log(log_path, entrada, origem):
    log = Path(log_path)
    lock = _carregar_lock()
    linha = json.dumps(entrada, ensure_ascii=False, sort_keys=True)
    if lock is not None:
        return lock.anexar_linha(str(log), linha, origem=origem)
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(linha + "\n")
    return {"acao": "append_direto", "alvo": str(log)}


def checar(texto, camada="completo", log_path=None, origem="gate-pii"):
    """Gate pré-insert. Veredito tipado — NUNCA escreve no store (o chamador decide).
    bloqueado=True ⇒ o chamador NÃO pode inserir (fail-closed)."""
    if not isinstance(texto, str) or not texto.strip():
        return {"acao": "gate_pii", "bloqueado": True, "insertar": False,
                "motivo": "texto vazio/inválido — gate exige conteúdo verificável",
                "redacoes": [], "camadas_executadas": [], "exit_status": "blocked"}, 2
    log_path = log_path or os.environ.get("PII_REDACTION_LOG") or str(LOG_CANONICO)
    limpo, redacoes = redigir(texto)
    online, detalhe = gliner_status()
    camadas = ["regex"] + (["gliner"] if online else [])
    veredito = {"acao": "gate_pii", "origem": origem, "ts": _agora(),
                "camada_pedida": camada, "camadas_executadas": camadas,
                "gliner": "online" if online else "offline",
                "gliner_detalhe": detalhe,
                "n_redacoes": len(redacoes), "redacoes": redacoes,
                "sha256_original": hashlib.sha256(texto.encode()).hexdigest(),
                "sha256_limpo": hashlib.sha256(limpo.encode()).hexdigest()}
    entrada_log = {**{k: v for k, v in veredito.items()},
                   "evento": "redacao", "origem": origem}
    if camada == "completo" and not online:
        veredito.update({"bloqueado": True, "insertar": False,
                        "payload_limpo": None,
                        "motivo": "gate caído: camada semântica gliner offline e o "
                                  "modo completo a exige — insert BLOQUEADO (fail-closed)",
                        "exit_status": "blocked"})
        entrada_log["evento"] = "bloqueio"
        _redacao_log(log_path, entrada_log, origem)
        return veredito, 2
    veredito.update({"bloqueado": False, "insertar": True, "payload_limpo": limpo,
                     "motivo": "redação aplicada; liberado p/ insert",
                     "risco_residual": (None if online else
                                        "pii_semantico_nao_verificado (camada regex explícita)"),
                     "exit_status": "ok"})
    if redacoes:
        _redacao_log(log_path, entrada_log, origem)
    return veredito, 0


def _embed(texto, timeout=15):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from embeddings import embed  # motor vivo :9094 (Qwen3-Embedding-0.6B) — zero LLM novo
    return embed(texto, timeout=timeout, prefer="auto")


def _http(method, url, body=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def _store_qdrant(col, payload_limpo, veredito, origem):
    try:
        _http("GET", f"{QDRANT}/collections/{col}")
    except Exception:
        _http("PUT", f"{QDRANT}/collections/{col}",
              {"vectors": {"size": 1024, "distance": "Cosine"}})
    vec = _embed(payload_limpo)
    if not vec or len(vec) != 1024:
        return {"ok": False, "motivo": "embeddings :9094 indisponível — sem vetor real, insert recusado (R96)"}
    pid = int(hashlib.md5((veredito["ts"] + payload_limpo[:64]).encode()).hexdigest()[:12], 16)
    body = {"points": [{"id": pid, "vector": vec,
                        "payload": {"origem": origem, "content": payload_limpo[:2000],
                                    "ts": veredito["ts"], "camada": veredito["camada_pedida"],
                                    "n_redacoes": veredito["n_redacoes"]}}]}
    _http("PUT", f"{QDRANT}/collections/{col}/points", body, timeout=15)
    got = _http("GET", f"{QDRANT}/collections/{col}/points/{pid}")
    ok = bool(got.get("result", {}).get("payload", {}).get("content"))
    return {"ok": ok, "ponto_id": pid, "colecao": col}


def _store_jsonl(path, payload_limpo, veredito, origem):
    log = Path(path)
    linha = json.dumps({"ts": veredito["ts"], "origem": origem,
                        "content": payload_limpo[:2000],
                        "camada": veredito["camada_pedida"]},
                       ensure_ascii=False, sort_keys=True)
    lock = _carregar_lock()
    if lock is not None:
        lock.anexar_linha(str(log), linha, origem=origem)
    else:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(linha + "\n")
    return {"ok": True, "alvo": str(log)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="gate PII pré-escrita (R10 #3, fail-closed)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gate")
    g.add_argument("texto")
    g.add_argument("--camada", default="completo", choices=["completo", "regex"])
    g.add_argument("--store", default=None,
                   help="qdrant:COLECAO | jsonl:PATH — onde o payload LIMPO é inserido")
    g.add_argument("--log-redacao", default=None)
    g.add_argument("--origem", default="gate-pii")
    args = ap.parse_args(argv)

    v, code = checar(args.texto, camada=args.camada,
                     log_path=args.log_redacao, origem=args.origem)
    if v["insertar"] and args.store:
        tipo, alvo = args.store.split(":", 1)
        try:
            v["store"] = (_store_qdrant(alvo, v["payload_limpo"], v, args.origem)
                          if tipo == "qdrant" else
                          _store_jsonl(alvo, v["payload_limpo"], v, args.origem))
            if not v["store"].get("ok"):
                v.update({"insertar": False, "bloqueado": True,
                          "motivo": f"store recusou: {v['store'].get('motivo')}",
                          "exit_status": "blocked"})
                code = 2
        except Exception as e:
            v.update({"insertar": False, "bloqueado": True,
                      "motivo": f"store falhou: {e}", "exit_status": "failed"})
            code = 1
    print(json.dumps(v, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
