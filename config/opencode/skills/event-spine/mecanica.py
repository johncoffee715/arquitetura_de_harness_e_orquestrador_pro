#!/usr/bin/env python3
"""
event-spine — espinha de eventos do vault (órgão A, mente-coletiva-vault).

FORJA 2026-09-30 · SPEC 'cerebro com IA/pipeline/2026-09-30-mente-coletiva-vault/SPEC.md'
seção A + gap-map §3 GAP #2. Contrato de retorno do packet Executor-F4.

O QUE É: 1 JSONL append-only por dia em <vault>/events/YYYY-MM-DD.jsonl
(data do ts do evento). Cada mudança relevante do vault = 1 evento no
envelope canônico. Adapters convertem as ilhas de log existentes
(nu-prefilter, canary-golden, agenda do secretario, thrash-guard) ao
envelope — ROTEANDO, não reescrevendo (R8).

ENVELOPE CANÔNICO (fonte única deste schema.gbnf):
  {"ts": ISO-8601, "origem": str, "tipo": str,
   "path"?: str, "ref"?: str, "payload"?: objeto, "run_id"?: str}
  - ts/origem/tipo obrigatórios; os demais opcionais, omitidos quando vazios.
  - campo estranho NUNCA no topo — vai dentro de payload.
  - evento sem campo obrigatório => rejeitado COM O CAMPO NOMEADO.
  - registro de ilha sem ts => drop+log (invariante 1 da spec: nunca inventa fonte).

VALIDAÇÃO: dupla barreira — stdlib estrito (validar_evento, sempre) +
schema.gbnf via mini-compilador Thompson-NFA IMPORTADO de h3-cost-gate
(R2 recurso único global, importlib); emit() auto-gateia a PRÓPRIA linha
contra o grammar antes de anexar (violação => exit 3, nada escrito).
Compilador ausente => stdlib segue sozinho (SPEC: "Needle 3 quando online; senão stdlib").

USO:
  python3 mecanica.py emit --origem X --tipo Y [--path P] [--ref R]
                          [--run-id I] [--payload JSON] [--vault DIR]
  python3 mecanica.py ingest --de <ilha.jsonl|ilha.json> [--vault DIR] [--limite N]
  python3 mecanica.py validar --de <spine.jsonl>
  python3 mecanica.py selftest

EXIT: 0 ok · 1 rejeitado/inválido (stdout nomeia o motivo) · 2 uso/entrada
· 3 violação do próprio schema.gbnf (fail-closed, nada escrito).
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
VAULT = Path("{{WORKSPACE}}/cerebro com IA")
EVENTS_DIR_DEFAULT = VAULT / "events"
SCHEMA_GBNF = BASE / "schema.gbnf"
GBNF_COMPILADOR = BASE.parent / "h3-cost-gate" / "mecanica.py"  # R2: único global

CAMPOS_OBRIGATORIOS = ("ts", "origem", "tipo")
CAMPOS_OPCIONAIS = ("path", "ref", "payload", "run_id")
CAMPOS_CANONICOS = CAMPOS_OBRIGATORIOS + CAMPOS_OPCIONAIS

# chaves de timestamp aceitas nas ilhas (primeira que casa, ordem fixa)
_TS_KEYS = ("ts", "timestamp", "criada_em", "quando", "data", "hora", "time")

# adapters por basename EXATO da ilha (gap-map §1): origem, tipo, ref_key
ADAPTERS = {
    "nu-prefilter.jsonl": {"origem": "nu-prefilter", "tipo": "triagem",
                           "ref_key": "template"},
    "canary-log.jsonl": {"origem": "canary-golden", "tipo": "probe_canary",
                         "ref_key": "caso_id"},
    "agenda.json": {"origem": "secretario-agenda", "tipo": "agenda_item",
                    "ref_key": "id"},
    "thrash-guard.jsonl": {"origem": "thrash-guard", "tipo": "thrash_evento",
                           "ref_key": None},
    "session-audit.jsonl": {"origem": "thrash-guard", "tipo": "thrash_audit",
                            "ref_key": None},
}


class EventoInvalido(ValueError):
    """Rejeição com o campo/motivo NOMEADO (fail-closed)."""


# ── validador stdlib estrito (sempre ativo) ──────────────────────────────────

def _parse_ts(valor):
    """-> datetime cônscio de tz (naive => fuso local). Levanta se lixo."""
    if isinstance(valor, bool):
        raise ValueError("bool")
    if isinstance(valor, (int, float)):  # epoch unix
        return datetime.datetime.fromtimestamp(valor).astimezone()
    s = str(valor).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(s)  # ISO-8601
    return dt.astimezone() if dt.tzinfo is None else dt


def validar_evento(ev):
    """-> (ok: bool, motivo: str). Motivo SEMPRE nomeia o campo."""
    if not isinstance(ev, dict):
        return False, "evento_nao_e_objeto"
    for c in CAMPOS_OBRIGATORIOS:
        if c not in ev or ev[c] is None:
            return False, f"campo_obrigatorio_faltando:{c}"
    for c in ev:
        if c not in CAMPOS_CANONICOS:
            return False, f"campo_desconhecido:{c}"
    try:
        _parse_ts(ev["ts"])
    except (ValueError, TypeError, OverflowError):
        return False, f"ts_nao_iso8601:{ev['ts']!r}"
    for c in ("origem", "tipo"):
        if not isinstance(ev[c], str) or not ev[c].strip():
            return False, f"campo_{c}_vazio"
    for c in ("path", "ref", "run_id"):
        if c in ev and not isinstance(ev[c], str):
            return False, f"campo_{c}_nao_string"
    if "payload" in ev and not isinstance(ev["payload"], (dict, list)):
        return False, "payload_nao_e_objeto"
    return True, "ok"


def envelope(origem, tipo, ts=None, path=None, ref=None, payload=None,
             run_id=None):
    """Constrói o envelope canônico na ordem canônica e valida (fail-closed)."""
    if ts is None:
        ts = datetime.datetime.now().astimezone().isoformat()
    else:
        ts = _parse_ts(ts).isoformat()
    ev = {"ts": ts, "origem": origem, "tipo": tipo}
    if path is not None:
        ev["path"] = path
    if ref is not None:
        ev["ref"] = str(ref)
    if payload:  # {} vazio => omite (envelope mínimo)
        ev["payload"] = payload
    if run_id is not None:
        ev["run_id"] = run_id
    ok, motivo = validar_evento(ev)
    if not ok:
        raise EventoInvalido(motivo)
    return ev


def anexar(ev, events_dir=EVENTS_DIR_DEFAULT):
    """Append-only: valida, escreve 1 linha em <events_dir>/<data-do-ts>.jsonl.

    Abre em modo 'a' (nunca reescreve/compacta — a espinha é imutável).
    Escritas de linha inteira em O_APPEND são atômicas p/ o teste de
    2 sessões paralelas da spec.
    """
    ok, motivo = validar_evento(ev)
    if not ok:
        raise EventoInvalido(motivo)
    dia = _parse_ts(ev["ts"]).date().isoformat()
    events_dir = Path(events_dir)
    events_dir.mkdir(parents=True, exist_ok=True)
    destino = events_dir / f"{dia}.jsonl"
    linha = json.dumps(ev, ensure_ascii=False, separators=(",", ":")) + "\n"
    with open(destino, "a", encoding="utf-8") as fh:
        fh.write(linha)
    return destino


# ── barreira GBNF (compilador importado de h3-cost-gate, R2) ──────────────────

def carregar_grammar():
    """Compila schema.gbnf no compilador da casa; None se indisponível."""
    try:
        spec = importlib.util.spec_from_file_location(
            "h3cg_gbnf_compilador", GBNF_COMPILADOR)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.compilar_grammar(
            SCHEMA_GBNF.read_text(encoding="utf-8"))
    except Exception:
        return None


def _linha_casa_grammar(grammar, linha):
    if grammar is None:
        return True  # stdlib já gateou; gbnf é a barreira EXTRA quando online
    return grammar.match(linha)


# ── adapters das ilhas (rotear, não reescrever — R8) ─────────────────────────

def _adapter_de(path):
    nome = Path(path).name
    if nome in ADAPTERS:
        return dict(ADAPTERS[nome])
    return {"origem": Path(nome).stem or "ilha",
            "tipo": "registro_ingest", "ref_key": None}


def _registro_para_evento(rec, adapter):
    """Registro de ilha -> (envelope | None, motivo_do_drop)."""
    if not isinstance(rec, dict):
        return None, "registro_nao_e_objeto"
    ts_val, ts_key = None, None
    for k in _TS_KEYS:
        if k in rec and rec[k] is not None:
            ts_val, ts_key = rec[k], k
            break
    if ts_val is None:
        return None, "sem_ts"
    try:
        ts = _parse_ts(ts_val).isoformat()
    except (ValueError, TypeError, OverflowError):
        return None, f"ts_ilegivel:{ts_val!r}"
    # só a chave que FORNECEU o ts sai do payload; demais datas são DADO
    # (ex.: agenda — criada_em vira ts, quando/data-de-vencimento preserva)
    payload = {k: v for k, v in rec.items() if k != ts_key}
    ref = None
    if adapter["ref_key"]:
        ref = rec.get(adapter["ref_key"])
        if ref is not None:
            ref = str(ref)
            payload.pop(adapter["ref_key"], None)
    try:
        return envelope(origem=adapter["origem"], tipo=adapter["tipo"],
                        ts=ts, ref=ref, payload=payload or None), None
    except EventoInvalido as e:
        return None, str(e)


def ingest(path, events_dir=EVENTS_DIR_DEFAULT, limite=None):
    """Converte uma ilha (jsonl/json) em eventos da espinha.

    Campos estranhos => payload. Registro sem ts => drop+log (invariante 1).
    Nunca muta a ilha — a espinha é cópia roteada (leitura livre).
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(str(path))
    adapter = _adapter_de(path)
    registros = []
    if path.suffix == ".json":
        dados = json.loads(path.read_text(encoding="utf-8"))
        registros = dados if isinstance(dados, list) else [dados]
    else:
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    registros.append(json.loads(ln))
                except json.JSONDecodeError:
                    registros.append(None)  # vira drop com motivo
    if limite is not None:
        registros = registros[:limite]
    grammar = carregar_grammar()
    resumo = {"fonte": str(path), "origem": adapter["origem"],
              "tipo": adapter["tipo"], "registros": len(registros),
              "eventos": 0, "drops": [], "arquivos": {}, "exemplo": None,
              "gbnf": "compilado" if grammar else "indisponivel_stdlib_estrito"}
    for rec in registros:
        ev, motivo = _registro_para_evento(rec, adapter)
        if ev is None:
            resumo["drops"].append(motivo)
            continue
        linha = json.dumps(ev, ensure_ascii=False, separators=(",", ":"))
        if not _linha_casa_grammar(grammar, linha):
            resumo["drops"].append("violacao_schema_gbnf")
            continue
        destino = anexar(ev, events_dir=events_dir)
        resumo["arquivos"][destino.name] = str(destino)
        resumo["eventos"] += 1
        if resumo["exemplo"] is None:
            resumo["exemplo"] = ev
    return resumo


# ── validação de arquivo da espinha ──────────────────────────────────────────

def validar_arquivo(path, events_dir=EVENTS_DIR_DEFAULT):
    """Varre 1 arquivo da espinha linha a linha (stdlib + gbnf). Read-only."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(str(path))
    grammar = carregar_grammar()
    resumo = {"arquivo": str(path), "linhas": 0, "validas": 0,
              "invalidas": 0, "gbnf": "compilado" if grammar else
              "indisponivel_stdlib_estrito", "problemas": []}
    with open(path, encoding="utf-8") as fh:
        for i, ln in enumerate(fh, 1):
            ln = ln.strip()
            if not ln:
                continue
            resumo["linhas"] += 1
            motivo = None
            try:
                ev = json.loads(ln)
            except json.JSONDecodeError:
                motivo = "linha_json_invalida"
                ev = None
            if motivo is None:
                ok, motivo = validar_evento(ev)
                if ok:
                    if not _linha_casa_grammar(grammar, ln):
                        motivo, ok = "violacao_schema_gbnf", False
            if motivo == "ok":
                resumo["validas"] += 1
            else:
                resumo["invalidas"] += 1
                if len(resumo["problemas"]) < 5:
                    resumo["problemas"].append({"linha": i, "motivo": motivo})
    return resumo


# ── self-test (prova exigida pelo packet: campo nomeado na rejeição) ──────────

def _selftest():
    prova = []

    def caso(nome, fn):
        try:
            fn()
            prova.append(f"PASS {nome}")
            return True
        except AssertionError as e:
            prova.append(f"FAIL {nome}: {e}")
            return False

    import tempfile
    tmp = tempfile.TemporaryDirectory(prefix="event-spine-selftest-")
    vault = Path(tmp.name) / "events"
    todos = True

    def _rejeita_sem(nome, ev, campo):
        ok, motivo = validar_evento(ev)
        assert not ok, f"aceitou sem {campo}"
        assert campo in motivo, f"motivo {motivo!r} não nomeia {campo}"
        prova.append(f"PASS rejeita_{nome} -> {motivo}")

    _rejeita_sem("sem_tipo", {"ts": "2026-09-30T10:00:00+00:00",
                              "origem": "x"}, "tipo")
    _rejeita_sem("sem_origem", {"ts": "2026-09-30T10:00:00+00:00",
                                "tipo": "t"}, "origem")
    _rejeita_sem("sem_ts", {"origem": "x", "tipo": "t"}, "ts")

    def campo_desconhecido():
        ok, motivo = validar_evento(
            {"ts": "2026-09-30T10:00:00+00:00", "origem": "x", "tipo": "t",
             "avulso": 1})
        assert not ok and "avulso" in motivo, f"campo estranho no topo: {motivo}"
    todos &= caso("rejeita_campo_desconhecido", campo_desconhecido)

    def emit_anexa():
        ev = envelope(origem="selftest", tipo="arquivo_criado",
                      path="/tmp/x.md")
        dest = anexar(ev, events_dir=vault)
        assert dest.exists() and dest.name == \
            datetime.datetime.now().astimezone().date().isoformat() + ".jsonl"
        ok, _ = validar_evento(json.loads(dest.read_text().strip()))
        assert ok
    todos &= caso("emit_anexa_no_dia", emit_anexa)

    def ilha_para_envelope():
        fixture = Path(tmp.name) / "canary-log.jsonl"
        fixture.write_text(json.dumps(
            {"ts": "2026-09-30T06:07:43", "caso_id": "ga-inj-001",
             "veredito": "correto", "latencia_ms": 92.0}) + "\n",
            encoding="utf-8")
        res = ingest(fixture, events_dir=vault)
        assert res["eventos"] == 1 and res["drops"] == []
        assert res["exemplo"]["ref"] == "ga-inj-001"
        assert res["exemplo"]["payload"]["veredito"] == "correto"
    todos &= caso("ingest_fixtura_canary", ilha_para_envelope)

    def drop_sem_ts():
        fixture = Path(tmp.name) / "thrash-guard.jsonl"
        fixture.write_text(json.dumps({"acao": "would_abort"}) + "\n",
                           encoding="utf-8")
        res = ingest(fixture, events_dir=vault)
        assert res["eventos"] == 0 and res["drops"] == ["sem_ts"]
    todos &= caso("drop_sem_ts_nunca_inventa", drop_sem_ts)

    def gbnf_casa():
        g = carregar_grammar()
        if g is None:
            prova.append("SKIP gbnf_indisponivel (stdlib estrito ativo)")
            return
        ev = envelope(origem="selftest", tipo="t", payload={"a": [1, None]})
        linha = json.dumps(ev, ensure_ascii=False, separators=(",", ":"))
        assert g.match(linha), "linha canônica fora do schema"
        assert not g.match(json.dumps({"ts": "2026-09-30T10:00:00+00:00",
                                       "origem": "x"})), "sem tipo passou"
    todos &= caso("schema_gbnf_casa_e_discrimina", gbnf_casa)

    tmp.cleanup()
    prova.append("SELFTEST " + ("OK" if todos else "FALHOU"))
    print("\n".join(prova))
    return 0 if todos else 1


# ── CLI ─────────────────────────────────────────────────────────────────────

def _erro_exit(codigo, motivo):
    print(motivo, file=sys.stderr)
    return codigo


def main(argv=None):
    ap = argparse.ArgumentParser(prog="event-spine",
                                 description=__doc__.splitlines()[1])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_emit = sub.add_parser("emit", help="emite 1 evento na espinha")
    p_emit.add_argument("--origem", required=True)
    p_emit.add_argument("--tipo", required=True)
    p_emit.add_argument("--path")
    p_emit.add_argument("--ref")
    p_emit.add_argument("--run-id", dest="run_id")
    p_emit.add_argument("--payload", help="JSON objeto/array")
    p_emit.add_argument("--vault", default=str(EVENTS_DIR_DEFAULT),
                        help="dir events (default: vault da casa)")

    p_ing = sub.add_parser("ingest", help="converte 1 ilha em eventos")
    p_ing.add_argument("--de", required=True, help="ilha .jsonl/.json")
    p_ing.add_argument("--vault", default=str(EVENTS_DIR_DEFAULT))
    p_ing.add_argument("--limite", type=int, default=None)

    p_val = sub.add_parser("validar", help="valida 1 arquivo da espinha")
    p_val.add_argument("--de", required=True)

    sub.add_parser("selftest", help="prova do contrato (rejeição nomeada)")

    args = ap.parse_args(argv)

    if args.cmd == "emit":
        payload = None
        if args.payload is not None:
            try:
                payload = json.loads(args.payload)
            except json.JSONDecodeError as e:
                return _erro_exit(2, f"payload_json_invalido:{e}")
            if not isinstance(payload, (dict, list)):
                return _erro_exit(2, "payload_nao_e_objeto")
        try:
            ev = envelope(origem=args.origem, tipo=args.tipo, path=args.path,
                          ref=args.ref, payload=payload, run_id=args.run_id)
        except EventoInvalido as e:
            print(f"rejeitado: {e}")
            return 1
        linha = json.dumps(ev, ensure_ascii=False, separators=(",", ":"))
        if not _linha_casa_grammar(carregar_grammar(), linha):
            print(f"rejeitado: violacao_schema_gbnf (nada escrito)")
            return 3
        destino = anexar(ev, events_dir=Path(args.vault))
        print(linha)
        print(f"anexado: {destino}", file=sys.stderr)
        return 0

    if args.cmd == "ingest":
        try:
            res = ingest(Path(args.de), events_dir=Path(args.vault),
                         limite=args.limite)
        except FileNotFoundError:
            return _erro_exit(2, f"fonte_nao_existe:{args.de}")
        except json.JSONDecodeError as e:
            return _erro_exit(2, f"fonte_json_invalida:{e}")
        print(json.dumps(res, ensure_ascii=False, indent=None))
        return 0 if res["eventos"] > 0 else 1

    if args.cmd == "validar":
        try:
            res = validar_arquivo(Path(args.de))
        except FileNotFoundError:
            return _erro_exit(2, f"arquivo_nao_existe:{args.de}")
        print(json.dumps(res, ensure_ascii=False, indent=None))
        return 0 if res["invalidas"] == 0 else 1

    if args.cmd == "selftest":
        return _selftest()
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
