#!/usr/bin/env python3
"""Poda o opencode.db mantendo so o essencial — etapa final do rito Gari.

POR QUE: o Gari extrai o suco (decisoes/YYYY-MM-DD-sessao-encerrada.md + perolas no
vault) e a sessao deixa de ter valor. Mantida no banco, ela cresce sem limite — 45
sessoes e 21 GB de arquivo (19.8 GB deles paginas livres do SQLite).

REGRA (fail-closed): uma sessao so e podada se a data dela TIVER snapshot no vault.
Sem prova de que o suco foi extraido, a sessao permanece. Isso e o que torna o Gari
uma garantia e nao um ritual.

Uso (APOS FECHAR O OPENCODE):
    opencode-db-podar.py                     # mantem so a mais recente
    opencode-db-podar.py --manter 5          # mantem as 5 mais recentes
    opencode-db-podar.py --simular           # mostra o que faria, nao altera nada
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

DB_DIR = Path.home() / ".local/share/opencode"
VAULT = Path("{{WORKSPACE}}/cerebro com IA/decisoes")
TZ = timezone(timedelta(hours=-3))


class Abort(SystemExit):
    pass


def guard_opencode() -> None:
    """Recusa se o APP opencode estiver vivo. Nao basta ver 'opencode' no path:
    o llama.cpp local vive sob programas de apoio/opencode/ e roda o tempo todo
    sem ser o app. So interessa quem tem a base aberta."""
    import os
    import subprocess
    r = subprocess.run(["pgrep", "-x", "opencode"], capture_output=True, text=True)
    pids = [p for p in r.stdout.split() if p and p != str(os.getpid())]
    if pids:
        raise Abort(
            f"ERRO: opencode em execucao (pid {', '.join(pids)}).\n"
            "Feche o opencode e rode de novo - trocar a base viva perderia mensagens."
        )


def snapshots() -> set[str]:
    if not VAULT.exists():
        return set()
    return {p.name[:10] for p in VAULT.glob("*-sessao-encerrada.md")}


def main() -> int:
    ap = argparse.ArgumentParser(description="Poda sessoes do opencode.db mantendo o essencial")
    ap.add_argument("--manter", type=int, default=1, help="quantas sessoes recentes manter (padrao 1)")
    ap.add_argument("--simular", action="store_true", help="nao altera nada, so mostra")
    ap.add_argument("--forcar", action="store_true",
                    help="poda tambem sessoes SEM snapshot (use apos extrair o inventario)")
    ap.add_argument("--db", help="caminho alternativo do opencode.db (p/ sudo, HOME diferente)")
    ap.add_argument("--manter-sessao", default=None,
                    help="id de sessao a preservar alem do contador (ex.: a sessao viva)")
    a = ap.parse_args()

    # FIX 2026-09-27: com sudo o HOME vira /root e o db sumia. --db resolve; a mensagem
    # de erro agora diz o caminho real e sugere a flag, em vez de culpar "nao encontrado".
    db = Path(a.db).expanduser() if a.db else DB_DIR / "opencode.db"
    if not db.exists():
        import os as _os
        _home = Path("/home") / _os.environ.get("SUDO_USER", "") if _os.environ.get("SUDO_USER") else Path.home()
        raise Abort(f"opencode.db nao encontrado em {db.parent} — se voce usou sudo, "
                    f"rode com --db {_home / '.local/share/opencode/opencode.db'}")

    if not a.db:  # a guarda vale para o DB real; uma cópia (--db) não pode ferir o app vivo
        guard_opencode()
    else:
        print(f"  (--db: operando cópia em {db.parent} — guarda do app viva dispensada)")
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    dias = snapshots()
    antes = db.stat().st_size

    sessoes = list(c.execute(
        "select id, time_created from session order by time_created desc"
    ))
    manter_ids = {s[0] for s in sessoes[: a.manter]}
    if a.manter_sessao:
        if not any(s[0] == a.manter_sessao for s in sessoes):
            raise Abort(f"--manter-sessao {a.manter_sessao} nao existe no banco")
        manter_ids.add(a.manter_sessao)
    c.close()
    if not manter_ids:
        raise Abort("nenhuma sessao encontrada — abortando")

    podadas, preservadas, sem_prova = [], [], []
    for sid, ts in sessoes:
        if sid in manter_ids:
            preservadas.append(sid)
            continue
        data = datetime.fromtimestamp(ts / 1000, TZ).strftime("%Y-%m-%d") if ts else ""
        if data and data not in dias and not a.forcar:
            sem_prova.append((sid, data))
            continue
        podadas.append(sid)

    print(f"  arquivo: {antes/1e9:.2f} GB")
    print(f"  snapshots no vault: {len(dias)} dia(s) -> {', '.join(sorted(dias)[-4:]) or 'nenhum'}")
    print(f"  manter: {len(preservadas)}   |  sem prova de suco (PRESERVADAS): {len(sem_prova)}   |  a podar: {len(podadas)}")
    for sid, d in sem_prova[:5]:
        print(f"    preservada {sid[:26]} ({d}) — sem decisoes/{d}-sessao-encerrada.md")
    if a.simular:
        print("  (--simular: nada foi alterado)")
        return 0
    if not podadas:
        print("  nada a podar")
        return 0

    tmp = db.parent / "opencode.podado.db"
    if tmp.exists():
        tmp.unlink()
    # FIX 2026-09-27 (4 bugs em cascata; o 4o era o gravissimo):
    #  1) attach "file:...?mode=ro" em conexão sem uri=True -> "unable to open database: file:...";
    #  2) VACUUM INTO rodava na conexão apontada p/ o tmp (vazio) em vez do original;
    #  3) backup copiado ANTES do checkpoint do -wal -> copia perdia a ultima transacao;
    #  4) O SCRIPT NUNCA APAGAVA NADA: calculava a lista e so compactava o arquivo.
    # Ordem correta e auditavel: checkpoint -> backup PRE-poda -> DELETE (filhos->pais) -> vacuum -> troca.
    w = sqlite3.connect(str(db))            # rw: app fechado => SQLite drena o -wal
    w.execute("pragma wal_checkpoint(TRUNCATE)")
    bak = db.with_suffix(f".pre-podar-{time.strftime('%Y%m%d-%H%M%S')}.bak")
    shutil.copy2(db, bak)
    print(f"  backup: {bak.name}")

    # trilha antes/depois por tabela (auditoria R97)
    TABELAS = ["part", "message", "session_message", "todo", "instruction_state",
               "instruction_entry", "session_inbox", "session_pending", "session_share",
               "session", "session_v2"]
    antes_tab = {t: w.execute(f"select count(*) from {t}").fetchone()[0]
                 for t in TABELAS if w.execute(
                     f"select count(*) from sqlite_master where type='table' and name='{t}'").fetchone()[0]}

    marks = ",".join("?" * len(podadas))
    w.execute("BEGIN IMMEDIATE")
    for t, cols in antes_tab.items():
        if t in ("session", "session_v2"):
            continue
        col = "session_id" if "session_id" in [r[1] for r in w.execute(f"PRAGMA table_info({t})")] else None
        if col:
            w.execute(f"delete from {t} where session_id in ({marks})", podadas)
    # parts orfas de mensagens ja mortas (cobre message_id sem session_id)
    w.execute(f"delete from part where message_id in (select id from message where session_id in ({marks}))", podadas)
    w.execute(f"delete from session where id in ({marks})", podadas)
    # v2: 26 ids orfaos + duplicados que nao estao no keep-set
    if "session_v2" in antes_tab:
        km = ",".join("?" * len(manter_ids))
        w.execute(f"delete from session_v2 where id not in ({km})", sorted(manter_ids))
    # FIX 2026-09-27 (5o bug): entulho de podas anteriores — linhas filhas cujo pai JÁ nao
    # existia (encontradas: 1110 session_message orfas na copia real). A poda por id nao os
    # alcança; a varredura sim. Barriga: qualquer filho sem pai vivo e lixo por definicao.
    for t in ("part", "message", "session_message", "todo", "instruction_state",
              "instruction_entry", "session_inbox", "session_pending", "session_share"):
        if t in antes_tab:
            w.execute(f"delete from {t} where session_id not in (select id from session)")
    w.execute("delete from part where message_id not in (select id from message)")
    w.execute("COMMIT")

    depois_tab = {t: w.execute(f"select count(*) from {t}").fetchone()[0] for t in antes_tab}
    for t in antes_tab:
        if antes_tab[t] != depois_tab[t]:
            print(f"    {t:18s} {antes_tab[t]:7d} -> {depois_tab[t]:7d}")
    w.execute("VACUUM INTO ?", (str(tmp),))
    w.close()
    shutil.move(str(tmp), str(db))
    for ext in ("-wal", "-shm"):
        q = db.with_name(db.name + ext)
        if q.exists():
            q.unlink()

    ic = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute("pragma integrity_check").fetchone()[0]
    depois = db.stat().st_size
    restam = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute("select count(*) from session").fetchone()[0]
    print(f"  DEPOIS: {depois/1e9:.2f} GB | sessoes: {restam} | integrity: {ic}")
    print(f"  LIBERADO: {(antes-depois)/1e9:.1f} GB")
    if ic != "ok":
        print("  AVISO: integrity_check falhou — restaure do backup")
    return 0


if __name__ == "__main__":
    sys.exit(main())
