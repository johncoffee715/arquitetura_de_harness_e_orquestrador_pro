#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vault-io-lock — coerência super-I/O multi-sessão do vault (FORJA ÓRGÃO B, 2026-09-30).

GAP que fecha (gap-map.md §2 L64-69, 2026-09-30-mente-coletiva-vault): ZERO flock real
no cluster — 7 escritores estruturados todos write_text direto; agenda.py _salvar() =
load-modify-write do arquivo INTEIRO sem lock => lost-update comprovado (L66-69).
SPEC.md §B exige: "sessões concorrentes NUNCA corrompem — escritas entram em fila,
seqüencializadas por chave, com deduplicação por hash de conteúdo. Leitura sempre livre."

Contratos (SPEC.md §B):
  1. escrita serializada POR ALVO via fcntl.flock em <vault>/.locks/<sha1-do-path>.lock
     (alvos distintos paralelizam; leitura sempre livre; flock MORRE com o processo —
     mata o padrão stale-lock do watcher.py L108 medido no gap-map §1).
  2. escrita = tmp+rename atômico DENTRO do lock; run-id two-phase declarar→commitir|abortar
     — o alvo nunca existe meio-escrito (ou inteiro antigo, ou inteiro novo).
  3. dedupe por CONTEÚDO (sha256 do payload): a mesma escrita vinda de 2 sessões = 1 commit
     real; a 2ª recebe dup:true e NÃO toca no arquivo. Toda decisão fica LOGADA no ledger.
  4. evento: anexo JSONL com merge idempotente por linha; integra com event-spine (órgão A,
     FORJA paralela) via IMPORT duck-typed — presente, delega envolvendo no lock por alvo
     (dedupe incluído); ausente, segue sem (fallback local). R8: não refazer o órgão A.

Stdlib pura (invariante 3 da SPEC). Fail-closed: o CLI valida a PRÓPRIA saída contra
schema.gbnf com o compilador IMPORTADO de h3-cost-gate (R2, recurso único global) —
violação => exit 3, nada de JSON solto ao consumidor.

Exit codes: 0 ok · 1 falha operacional · 2 entrada/uso inválido · 3 self-gate violado.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import fcntl
import hashlib
import importlib.util
import json
import os
import sys
import threading
import uuid
from pathlib import Path

VAULT_NOME_CANONICO = "cerebro com IA"   # AGENTS.md R101: o vault do harness
CAMPOS_EVENTO_MINIMOS = ("ts", "origem", "tipo")  # SPEC §A envelope (GBNF cheio é do órgão A)
SPINE_FUNCS = ("anexar", "emitir_evento", "emitir", "anexar_evento", "append_evento")


# =============================================================================
# 1. Resolução de lockroot — <vault>/.locks (SPEC §B) com contenção hermética
# =============================================================================
def _alvo_absoluto(alvo) -> str:
    return os.path.realpath(os.path.abspath(str(alvo)))


def _sha1_path(alvo) -> str:
    """sha1-do-path (SPEC §B): alvo canônico => chaves iguais entre processos."""
    return hashlib.sha1(_alvo_absoluto(alvo).encode("utf-8")).hexdigest()


def lockroot_de(alvo) -> str:
    """Onde vivem os locks do alvo.
    Ordem determinística: $VAULT_ROOT (testes/override) > ancestral 'cerebro com IA'
    (=> <vault>/.locks exato da SPEC) > dir do próprio alvo (.locks/ local — alvos
    fora do vault, ex.: data/agenda.json do secretario, ficam contidos, nunca
    poluem o vault)."""
    env = os.environ.get("VAULT_ROOT")
    if env:
        return os.path.join(env, ".locks")
    p = _alvo_absoluto(alvo)
    while True:
        if os.path.basename(p) == VAULT_NOME_CANONICO:
            return os.path.join(p, ".locks")
        pai = os.path.dirname(p)
        if pai == p:
            break
        p = pai
    return os.path.join(os.path.dirname(_alvo_absoluto(alvo)), ".locks")


def lockfile_de(alvo) -> str:
    return os.path.join(lockroot_de(alvo), _sha1_path(alvo) + ".lock")


def runs_dir_de(alvo) -> str:
    return os.path.join(lockroot_de(alvo), "runs")


def ledger_de(alvo) -> str:
    """Ledger de decisões do alvo (auditoria SPEC §B: toda dedupe/commit/abort logado)."""
    return os.path.join(lockroot_de(alvo), "ledger", _sha1_path(alvo) + ".jsonl")


def _agora() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")


# =============================================================================
# 2. Fila de escrita POR ALVO — flock real; leitura NUNCA passa por aqui
# =============================================================================
_GRAVA = threading.RLock()
_ATIVOS: dict = {}   # sha1-do-path -> [threading.RLock, profundidade, fd]


def _pid_vivo(pid) -> bool:
    try:
        os.kill(int(pid), 0)
    except (ProcessLookupError, ValueError):
        return False
    except OSError:
        return True
    return True


def _varrer_tmps_orfaos(alvo) -> None:
    """Crash-recovery DENTRO do lock: tmps '.<base>.<run_id>.tmp' cujo run marker não
    existe, está abortado, ou tem pid morto (o processo morreu entre declarar e
    commitir) => unlink. Runs VIVOS (declarado + pid vivo) jamais são tocados."""
    alvo = _alvo_absoluto(alvo)
    d, base = os.path.split(alvo)
    if not os.path.isdir(d):
        return
    prefixo = "." + base + "."
    for nome in os.listdir(d):
        if not (nome.startswith(prefixo) and nome.endswith(".tmp")):
            continue
        run_id = nome[len(prefixo):-len(".tmp")]
        marker = os.path.join(runs_dir_de(alvo), run_id + ".json")
        morto = True
        try:
            with open(marker, encoding="utf-8") as f:
                m = json.load(f)
            morto = (m.get("status") == "abortado"
                     or (m.get("status") == "declarado" and not _pid_vivo(m.get("pid", -1))))
        except (OSError, ValueError):
            morto = True   # marker sumiu/ilegível => órfão
        if morto:
            for cam in (os.path.join(d, nome), marker):
                try:
                    os.unlink(cam)
                except OSError:
                    pass


@contextlib.contextmanager
def escrita_trancada(alvo):
    """A fila de escrita do alvo. flock LOCK_EX entre PROCESSOS (morre com o
    processo — sem stale-lock); threads da mesma proc serializam pelo RLock;
    re-entrância na mesma thread é refcount (anexo e high-level compõem sem
    deadlock). LEITURA nunca entra aqui — leitura é sempre livre (SPEC §B)."""
    chave = _sha1_path(alvo)
    with _GRAVA:
        ent = _ATIVOS.setdefault(chave, [threading.RLock(), 0, None])
    ent[0].acquire()
    try:
        if ent[1] == 0:
            lf = lockfile_de(alvo)
            os.makedirs(os.path.dirname(lf), exist_ok=True)
            fd = os.open(lf, os.O_CREAT | os.O_RDWR, 0o644)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)   # espera na fila do alvo
            except BaseException:
                os.close(fd)
                raise
            ent[2] = fd
            try:
                _varrer_tmps_orfaos(alvo)
            except OSError:
                pass   # sweep é higiene: NUNCA aborta a escrita
        ent[1] += 1
        try:
            yield
        finally:
            ent[1] -= 1
            if ent[1] == 0 and ent[2] is not None:
                fcntl.flock(ent[2], fcntl.LOCK_UN)
                os.close(ent[2])
                ent[2] = None
    finally:
        ent[0].release()


# =============================================================================
# 3. Run-id two-phase — declarar → commitir | abortar (nunca meio-escrito)
# =============================================================================
def _remover(cam) -> None:
    try:
        os.unlink(cam)
    except OSError:
        pass


def _ler_ou_vazio(alvo) -> bytes:
    try:
        with open(alvo, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return b""


def _logar(alvo, acao, run=None, extra=None) -> None:
    """Ledger do alvo: TODA decisão de escrita logada (commit|dedupe|anexo|anexo_dup|abort).
    Escrevido sob o lock do ALVO — todos os decisores o seguram."""
    linha = {"ts": _agora(), "alvo": _alvo_absoluto(alvo),
             "acao": acao, "pid": os.getpid()}
    if run:
        linha.update({"run_id": run.get("run_id"), "sha256": run.get("sha256"),
                      "bytes": run.get("bytes"), "origem": run.get("origem")})
    if extra:
        linha.update(extra)
    led = ledger_de(alvo)
    os.makedirs(os.path.dirname(led), exist_ok=True)
    with open(led, "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False, sort_keys=True) + "\n")


def declarar(alvo, conteudo: bytes, origem="vault-io-lock") -> dict:
    """Fase 1 do two-phase: registra a intenção (run marker) e prepara o tmp JUNTO
    do alvo (mesmo filesystem => rename atômico). O ALVO ainda não foi tocado —
    um crash aqui deixa, no máximo, um tmp órfão que o sweep recolhe."""
    if not isinstance(conteudo, (bytes, bytearray)):
        raise TypeError("conteudo deve ser bytes")
    conteudo = bytes(conteudo)
    alvo = _alvo_absoluto(alvo)
    run_id = uuid.uuid4().hex[:16]
    d, base = os.path.split(alvo)
    os.makedirs(d, exist_ok=True)
    os.makedirs(runs_dir_de(alvo), exist_ok=True)
    tmp = os.path.join(d, ".%s.%s.tmp" % (base, run_id))
    marker = os.path.join(runs_dir_de(alvo), run_id + ".json")
    with open(tmp, "wb") as f:
        f.write(conteudo)
        f.flush()
        os.fsync(f.fileno())
    estado = {"run_id": run_id, "alvo": alvo, "sha256": hashlib.sha256(conteudo).hexdigest(),
              "bytes": len(conteudo), "status": "declarado", "pid": os.getpid(),
              "origem": origem, "ts": _agora()}
    with open(marker, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    estado["tmp"], estado["marker"] = tmp, marker
    return estado


def commitir(run: dict) -> dict:
    """Fase 2a: publica o tmp no alvo (os.replace atômico) com dedupe por conteúdo.
    Safe isolada (adquire o fila do alvo) e composta sob escrita_trancada externa
    (re-entrante: o merge do anexo fica lacrado no hold de quem chamou)."""
    alvo = run["alvo"]
    with escrita_trancada(alvo):
        if hashlib.sha256(_ler_ou_vazio(alvo)).hexdigest() == run["sha256"]:
            _logar(alvo, "dedupe", run)          # mesma escrita 2x => 1 commit real
            _remover(run["tmp"])
            _remover(run["marker"])
            return {"acao": "commit", "dup": True, "commits": 0}
        os.replace(run["tmp"], alvo)             # atômico: inteiro-antigo → inteiro-novo
        fd = os.open(alvo, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        _logar(alvo, "commit", run)
        _remover(run["marker"])
        return {"acao": "commit", "dup": False, "commits": 1}


def abortar(run: dict) -> dict:
    """Fase 2b: desiste SEM tocar no alvo — tmp e marker recolhidos, decisão logada."""
    with escrita_trancada(run["alvo"]):
        _logar(run["alvo"], "abort", run)
        _remover(run["tmp"])
        _remover(run["marker"])
        return {"acao": "abort", "commits": 0}


def escrever_bytes(alvo, conteudo: bytes, origem="vault-io-lock") -> dict:
    """Escrita SUBSTITUINDO o alvo: fila por alvo + tmp/rename atômico + dedupe sha256.
    O diretório pai do alvo é criado se não existir (semântica mkdir -p, documentada)."""
    run = declarar(alvo, conteudo, origem=origem)
    res = commitir(run)
    res.update({"acao": "vault_escrever", "alvo": run["alvo"],
                "run_id": run["run_id"], "sha256": run["sha256"],
                "bytes": run["bytes"]})
    return res


# =============================================================================
# 4. Anexo JSONL — merge idempotente por linha (read-merge-write LACRADO no hold)
# =============================================================================
def _canonica(linha: str) -> str:
    """Forma canônica p/ dedupe: JSON re-serializado sort_keys (2 sessões mandando o
    MESMO evento produzem a mesma linha mesmo com ordem de chaves diferente)."""
    try:
        return json.dumps(json.loads(linha), ensure_ascii=False,
                           sort_keys=True, separators=(",", ":"))
    except (ValueError, TypeError):
        return linha.strip()


def anexar_linha(alvo, linha: str, origem="vault-io-lock") -> dict:
    """Anexa 1 linha ao JSONL do alvo com merge idempotente: a mesma linha vinda de
    2 sessões = 1 anexo real (a 2ª recebe dup:true). O read-merge-write inteiro vive
    DENTRO de um único hold do lock do alvo — perder anexo é impossível; o commit é
    two-phase (nunca linha meio-escrita). Custo O(tamanho do arquivo): dia de 5k
    eventos ~ 600 KB por anexo — aceitável no disco local (SPEC inv.3, stdlib-first)."""
    alvo = _alvo_absoluto(alvo)
    linha = _canonica(linha)
    with escrita_trancada(alvo):
        atuais = [l for l in _ler_ou_vazio(alvo).decode("utf-8", errors="replace")
                  .splitlines() if l.strip()]
        if any(_canonica(l) == linha for l in atuais):
            _logar(alvo, "anexo_dup", extra={
                "sha256": hashlib.sha256(linha.encode("utf-8")).hexdigest(),
                "origem": origem, "bytes": len(linha.encode("utf-8"))})
            return {"acao": "vault_anexo", "alvo": alvo, "dup": True,
                    "anexos": 0, "linhas": len(atuais), "run_id": ""}
        novo = "".join(l + "\n" for l in atuais) + linha + "\n"
        run = declarar(alvo, novo.encode("utf-8"), origem=origem)
        res = commitir(run)   # re-entrante: merge já lacrado neste hold
        if res["commits"] != 1:   # pragma: no cover — impossível: conteúdo é novo
            raise RuntimeError("anexo: commit inesperado %r" % (res,))
        return {"acao": "vault_anexo", "alvo": alvo, "dup": False,
                "anexos": 1, "linhas": len(atuais) + 1, "run_id": run["run_id"]}


# =============================================================================
# 5. evento — integração duck-typed com event-spine (órgão A) + fallback local
# =============================================================================
def _carregar_spine():
    """IMPORT duck-typed (task packet: 'se ela existir; ausente ⇒ segue sem').
    Procura $VAULT_SPINE (testes/override) → skills/event-spine/mecanica.py →
    skills/event-spine/event_spine.py; devolve (fn_emissora, events_dir_default|None).
    Spine presente mas quebrado => None (degrada p/ local, nunca trava a emissão)."""
    cand = []
    env = os.environ.get("VAULT_SPINE")
    if env:
        cand.append(env)
    raiz = Path(__file__).resolve().parent.parent
    cand += [str(raiz / "event-spine" / "mecanica.py"),
             str(raiz / "event-spine" / "event_spine.py")]
    for cam in cand:
        if not (cam and os.path.isfile(cam)):
            continue
        try:
            spec = importlib.util.spec_from_file_location("vault_lock_spine", cam)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            for nome in SPINE_FUNCS:
                fn = getattr(mod, nome, None)
                if callable(fn):
                    return fn, getattr(mod, "EVENTS_DIR_DEFAULT", None)
        except Exception:
            return None, None
    return None, None


def _raiz_do_vault() -> str:
    """Vault p/ o fallback local do evento: $VAULT_ROOT > ancestral canônico >
    path absoluto canônico > cwd (só usado quando a espinha não existe)."""
    env = os.environ.get("VAULT_ROOT")
    if env:
        return env
    p = Path(__file__).resolve()
    for ance in list(p.parents):
        cand = ance / VAULT_NOME_CANONICO
        if cand.is_dir():
            return str(cand)
    canon = Path("{{WORKSPACE}}") / VAULT_NOME_CANONICO
    if canon.is_dir():
        return str(canon)
    return os.getcwd()


def emitir_evento(evento: dict, alvo=None, origem="vault-io-lock") -> dict:
    """Roteia o evento:
    - alvo EXPLÍCITO => órgão B cru (lock por alvo + two-phase + dedupe) — é o
      caminho do teste falsificável da SPEC;
    - spine presente => delega (R8) ENVOLVENDO no lock do destino do dia e
      dedupando a linha (o órgão A emite, o órgão B garante a coerência);
    - ausente => fallback local em <vault>/events/YYYY-MM-DD.jsonl, segue sem.
    Exceção da spine PROPAGA fail-closed (nunca cai silenciosamente p/ local —
    risco de dupla rota)."""
    if alvo is None:
        fn, events_dir = _carregar_spine()
        if fn is not None:
            destino = None
            if events_dir is not None:
                ts = str(evento.get("ts", ""))
                if len(ts) >= 10:
                    destino = os.path.join(str(events_dir), ts[:10] + ".jsonl")
            if destino is None:                    # spine sem dir default: delega puro
                fn(evento)
                _ = None
                return {"acao": "vault_evento", "alvo": "", "rota": "event_spine",
                        "run_id": "", "anexos": 1, "dup": False, "linhas": 0}
            with escrita_trancada(destino):        # fila do dia + dedupe por linha
                atuais = [l for l in _ler_ou_vazio(destino)
                          .decode("utf-8", errors="replace").splitlines() if l.strip()]
                linha = _canonica(json.dumps(evento, ensure_ascii=False,
                                             sort_keys=True, separators=(",", ":")))
                if any(_canonica(l) == linha for l in atuais):
                    _logar(destino, "anexo_dup", extra={
                        "sha256": hashlib.sha256(linha.encode("utf-8")).hexdigest(),
                        "origem": origem, "rota": "event_spine"})
                    return {"acao": "vault_evento", "alvo": destino,
                            "rota": "event_spine", "run_id": "",
                            "anexos": 0, "dup": True, "linhas": len(atuais)}
                fn(evento)                        # o órgão A escreve; nós seguramos a fila
                _logar(destino, "anexo", extra={
                    "sha256": hashlib.sha256(linha.encode("utf-8")).hexdigest(),
                    "origem": origem, "rota": "event_spine"})
                return {"acao": "vault_evento", "alvo": destino, "rota": "event_spine",
                        "run_id": "", "anexos": 1, "dup": False,
                        "linhas": len(atuais) + 1}
        alvo = os.path.join(_raiz_do_vault(), "events",
                            datetime.date.today().isoformat() + ".jsonl")
    res = anexar_linha(alvo, json.dumps(evento, ensure_ascii=False,
                                        sort_keys=True, separators=(",", ":")),
                       origem=origem)
    res["acao"] = "vault_evento"
    res["rota"] = "fallback_local"
    return res


# =============================================================================
# 6. Auto-gate — a própria saída é validada contra schema.gbnf (R2 IMPORT)
# =============================================================================
_GATE: list = []


def _gate():
    """Compila a própria schema.gbnf com o compilador da casa (h3-cost-gate, R2).
    Compilador ausente => None (degradação AVISADA no stderr — o lock nunca deixa
    de escrever por causa do gate) · schema com bug => exceção (exit 3 na main)."""
    if _GATE:
        return _GATE[0]
    try:
        cam = Path(__file__).resolve().parent.parent / "h3-cost-gate" / "mecanica.py"
        if not cam.is_file():
            raise FileNotFoundError("compilador R2 ausente: %s" % cam)
        spec = importlib.util.spec_from_file_location("vault_lock_gbnf", cam)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        gram = mod.compilar_grammar(
            (Path(__file__).resolve().parent / "schema.gbnf")
            .read_text(encoding="utf-8"))
    except Exception as e:   # noqa: BLE001 — degradação visível, nunca silenciosa
        print("aviso: auto-gate indisponivel — saida sem validacao GBNF: %s" % e,
              file=sys.stderr)
        _GATE.append(None)
        return None
    _GATE.append(gram)
    return _GATE[0]


def _sanear(texto: str) -> str:
    """Tira chars de controle: a regra `string` do gbnf da casa não tem \\u-escape."""
    return "".join(ch if ord(ch) > 0x1f else " " for ch in str(texto))


# =============================================================================
# 7. CLI — escrever / evento
# =============================================================================
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="vault-io-lock — coerência super-I/O do vault (ÓRGÃO B, SPEC §B)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pe = sub.add_parser("escrever", help="escreve <arquivo-conteudo> em <alvo> "
                        "(fila por alvo + atômico + dedupe sha256; '-' = stdin)")
    pe.add_argument("alvo")
    pe.add_argument("conteudo")
    pv = sub.add_parser("evento", help="emite 1 evento JSONL (spine se existir; "
                        "--alvo => rota local do órgão B)")
    pv.add_argument("evento")
    pv.add_argument("--alvo", default=None)
    args = ap.parse_args(argv)

    try:
        g = _gate()
    except Exception as e:   # noqa: BLE001 — bug no MEU schema: fail-closed duro
        print("erro: schema.gbnf do vault-io-lock nao compila — bug da skill: %s" % e,
              file=sys.stderr)
        return 3

    try:
        if args.cmd == "escrever":
            if args.conteudo == "-":
                conteudo = sys.stdin.buffer.read()
            else:
                with open(args.conteudo, "rb") as f:
                    conteudo = f.read()
            res = escrever_bytes(args.alvo, conteudo, origem="cli")
            out = {"acao": "vault_escrever", "alvo": res["alvo"],
                   "run_id": res["run_id"], "sha256": res["sha256"],
                   "bytes": res["bytes"], "dup": res["dup"],
                   "commits": res["commits"], "exit_status": "ok"}
            code = 0
        else:
            try:
                ev = json.loads(args.evento)
                if (not isinstance(ev, dict)
                        or any(not isinstance(ev.get(k), str) for k in CAMPOS_EVENTO_MINIMOS)):
                    raise ValueError(
                        "evento precisa ser objeto JSON com ts, origem e tipo "
                        "(SPEC §A envelope mínimo; o GBNF cheio é do órgão A)")
            except ValueError as e:
                out = {"acao": "vault_evento", "erro": _sanear(e),
                       "exit_status": "failed"}
                code = 2
            else:
                res = emitir_evento(ev, alvo=args.alvo, origem="cli")
                out = {"acao": "vault_evento", "alvo": _sanear(res["alvo"]),
                       "rota": res["rota"], "run_id": res["run_id"],
                       "anexos": res["anexos"], "dup": res["dup"],
                       "linhas": res["linhas"], "exit_status": "ok"}
                code = 0
    except Exception as e:   # noqa: BLE001 — operacional: envelope tipado + erro bruto
        out = {"acao": "vault_lock", "erro": _sanear("%s: %s" % (type(e).__name__, e)),
               "exit_status": "failed"}
        code = 1

    saida = json.dumps(out, ensure_ascii=False)   # sem \u-escape: raw UTF-8 casa com o gbnf
    if g is not None and not g.match(saida):
        print("erro: saida violou schema.gbnf — bug no vault-io-lock, "
              "nada de JSON solto ao consumidor", file=sys.stderr)
        return 3
    print(saida, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
