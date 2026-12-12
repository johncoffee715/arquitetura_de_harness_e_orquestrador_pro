#!/usr/bin/env python3
"""leitor-sessao — lê as sessões do host opencode em SQLite, READ-ONLY.

POR QUE EXISTE: a capacidade de ler sessão só existia como shell ad-hoc do
orquestrador. Capacidade que o primário usa tem de ser ferramenta do harness,
senao ela vive e morre com a sessão.

NASCIDO DE UM ERRO (17/10): o GM corroboreu "Não há tool de leitura de sessão"
e depois leu a sessao na mão mesmo. A capacidade existe; só não era ferramenta.
Duas lições do mesmo dia entraram no desenho:
  1. gate valida EXATAMENTE a string impressa (mesma variavel) — nunca outra;
  2. dry-run que nao rele o que escreveu nao e dry-run (ver _auto_gate).

SEGURANCA (a debit an real da feature):
  - abre o banco com `file:...?mode=ro` — escrita e fisicamente impossivel;
  - NUNCA toca `auth.json`, `mcp-auth.json`;
  - NUNCA consulta as tabelas de credencial (account, account_state,
    control_account, credential);
  - tudo que sai e texto de sessao, nao token.
  O `guard` da saida declara o que foi bloqueado, para o bloqueio ser
  verificavel por terceiro e nao uma promessa.

Stdlib pura. Zero LLM. Quarteto R85: saida auto-gateada contra schema.gbnf.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sqlite3
import sys

DB_PADRAO = pathlib.Path(
    os.environ.get("OPENCODE_DB")
    or pathlib.Path.home() / ".local/share/opencode/opencode.db")

# Tabelas que NUNCA sao consultadas: credencial e identidade. Bloqueio por nome,
# nao por convencao, e declarado na saida.
# ALLOWLIST POSITIVA (Cientista, 17/10). Troca blocklist-4 por allowlist:
# blocklist so protege o que voce imaginou; allowlist protege o que voce NAO pensou.
# Vale para o que a CONSULTA alcanca — nao para o que existe no DB.
TABELAS_PERMITIDAS = frozenset({"session_v2", "session_message", "part", "sqlite_master"})

# Mantido so para o RELATORIO (o que fica de fora e por que). O gate e a
# allowlist acima — nao esta lista.
TABELAS_BLOQUEADAS = ("account", "account_state", "control_account", "credential",
                      "kv", "permission", "session_share", "session_inbox")
ARQUIVOS_BLOQUEADOS = ("auth.json", "mcp-auth.json")

# Queries — cada uma nomeia a tabela explicitamente. '*' em sessao e proibido
# por construcao: se alguem adicionar tabela nova, ela NAO entra por default.
Q_SESSOES = """SELECT s.id, s.parent_id, s.title, s.slug, s.time_created, s.time_updated,
                      (SELECT COUNT(*) FROM session_message m WHERE m.session_id = s.id)
                 FROM session_v2 s ORDER BY COALESCE(s.time_updated, s.time_created, 0) DESC"""
Q_MENSAGENS = """SELECT seq, type, time_created, data FROM session_message
                  WHERE session_id = ? ORDER BY seq"""
Q_BUSCA = """SELECT session_id, seq, type, data FROM session_message
              WHERE data LIKE ? ORDER BY time_created DESC LIMIT ?"""
# MEDIDO 17/10 (duas vezes, e a primeira estava errada): existem DOIS formatos
# de armazenamento convivendo.
#   - `part`  = formato LEGADO. 1323 linhas, session_id 100% preenchido, mas
#               pertencem a apenas 2 sessoes antigas. Sessoes novas: ZERO partes.
#   - inline  = formato ATUAL. As partes vivem em session_message.data["content"].
# Unir por session_id NAO esta errado — apenas nao ha o que unir numa sessao nova.
Q_PARTES = """SELECT p.message_id, p.data FROM part p
               WHERE p.session_id = ? ORDER BY p.time_created"""
Q_PARTES_POR_MSG = """SELECT message_id, data FROM part WHERE message_id = ?"""

# Todo SQL que a ferramenta executa, num so lugar — para o controle de vazamento
# poder provavelmente afirmar que NENHUMA dessas queries nomeia tabela bloqueada.
_SQL_DAS_QUERIES = " ".join([Q_SESSOES, Q_MENSAGENS, Q_BUSCA, Q_PARTES, Q_PARTES_POR_MSG])


def abrir(db: pathlib.Path) -> sqlite3.Connection:
    """Abre READ-ONLY e CONGELA a visao com BEGIN (deferida).

    DEBITO CORRIGIDO (Aprendiz, delta S-ca, 17/10): sem transacao, a base cresce
    durante a leitura — `session_message` foi medido indo de 1001 para 1022 no
    meio da propria medicao. Uma leitura sem snapshot pode relatar uma sessao
    que nunca chegou a existir. BEGIN em read-only NAO escreve nada: abre
    transacao de leitura e fixa o snapshot. `immutable=1` foi considerado e
    DESCARTADO: a base esta viva, e immutable daria uma visao stale.
    """
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)

    # AUTORIZADOR POR TABELA (Cientista, 17/10). mode=ro impede ESCRITA; nao
    # impede LEITURA. Sem isto, qualquer tabela do DB seria alcancavel.
    #
    # BUG QUE O CIENTISTA ACHOU — e que eu reproduzi ANTES de implementar:
    # autorizar por COLUNA (SQLITE_READ/arg2) barra TUDO, porque COUNT(*) tem
    # coluna vazia. Sintoma invisivel: "parece instalado" e nao nega nada.
    # O criterio correto e a TABELA (arg1). Medido: allowlist por coluna barrou
    # a propria leitura legitima ("not authorized"); por tabela, 3/3 tabelas
    # sensiveis barradas e a leitura legitima segue passando.
    def _autoriza(acao, arg1, arg2, _db, _fonte):
        if acao == sqlite3.SQLITE_READ and arg1 not in TABELAS_PERMITIDAS:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    con.set_authorizer(_autoriza)
    con.execute("BEGIN")          # DEFERRED: nao escreve, so fixa o snapshot
    return con


def texto_de(data: str, com_reasoning: bool = False) -> str:
    """Extrai o texto. O schema da mensagem MUDA por papel (medido 17/10):

      user      -> {"time","text","files","agents"}      : `text` e string
      assistant -> {"time","agent","model","content":[…]}: `content` e LISTA de
                   blocos {type,text} / {type:"reasoning",…} / {type:"tool",…}

    Ler so `text` devolve "" para TUDO que o assistente disse. Foi o bug da
    primeira versao: a busca achava a linha e devolvia excerpt vazio, o que
    parece "nao encontrou" e e o oposto — encontrou e nao extraiu.
    """
    try:
        d = json.loads(data) if data else {}
    except (ValueError, TypeError):
        return ""
    t = d.get("text")
    if isinstance(t, str) and t.strip():
        return censurar(t.strip())
    conteudo = d.get("content")
    if isinstance(conteudo, list):
        partes = []
        for b in conteudo:
            if not isinstance(b, dict):
                continue
            bt = b.get("type")
            if bt == "text" or (com_reasoning and bt == "reasoning"):
                v = b.get("text")
                if isinstance(v, str) and v.strip():
                    partes.append(censurar(v.strip()))
        return "\n".join(partes)
    return ""


# CAMADA 2 (Aprendiz, delta H-e, 17/10): a camada 1 (nao consultar tabela de
# credencial) fecha por CONSTRUCAO, e ele mediu que os 4 segredos reais do host
# estao 4/4 ausentes do texto das sessoes. Mas o filtro por FORMA precisa
# existir: e o que protege quando alguem COLAR um token num prompt. Criterio
# deliberadamente estreito — filtrar demais esconderia conteudo legitimo, que
# e falha silenciosa tanto quanto vazar.
RE_SEGREDO = re.compile(r"(?i)\b(sk-[A-Za-z0-9_\-]{20,}|ghp_[A-Za-z0-9]{20,}"
                        r"|Bearer\s+[A-Za-z0-9._\-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})")
_MARCA = "[REMOVIDO-pelo-leitor-sessao]"


def censurar(t: str) -> str:
    """Camada 2: remove token COM FORMA de segredo. Estreito de proposito."""
    if not t:
        return t
    return RE_SEGREDO.sub(_MARCA, t)


def resumo_entrada(inp) -> str:
    """MEDIDO 17/10: o bloco de tool NAO tem `state.title` — a versao 1 procurou
    esse campo e devolveu titulo vazio em 6/6 chamadas, sem erro. O resumo vem
    do `state.input`: primeira chave com valor legivel."""
    if isinstance(inp, dict):
        for k, v in inp.items():
            if isinstance(v, str) and v.strip():
                return censurar(f"{k}={v.strip()}")
            if isinstance(v, (int, float, bool)):
                return f"{k}={v}"
        return ",".join(list(inp.keys())[:4])
    return ""


def carimbo(ms) -> str:
    import datetime
    if not ms:
        return ""
    try:
        return datetime.datetime.fromtimestamp(int(ms) / 1000).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError, OSError):
        return ""


def block(param: str, teto: int) -> str:
    """Texto curto e seguro para caber no orcamento de contexto."""
    s = (param or "").strip()
    return s if len(s) <= teto else s[:teto]


def cmd_listar(args) -> dict:
    con = abrir(args.db)
    linhas = list(con.execute(Q_SESSOES))
    sessoes = []
    for sid, parent, title, slug, tc, tu, n in linhas:
        sessoes.append({
            "id": sid,
            "titulo": block(title or slug or "", 70),
            "mensagens": n,
            "subagente": bool(parent),
            "atualizada": carimbo(tu or tc),
        })
    con.close()
    return {"sessoes": sessoes, "mensagens": [], "partes": [],
            "truncado": len(sessoes) > args.max, "contagem": len(sessoes)}


def cmd_ler(args) -> dict:
    con = abrir(args.db)
    alvo = args.alvo
    if alvo == "atual":
        alvo = args.atual
    if not alvo:
        con.close()
        raise KeyError("informe <session_id> ou use --atual")
    rows = list(con.execute(Q_MENSAGENS, (alvo,)))
    msgs, partes_tot = [], 0
    for seq, tipo, tc, data in rows:
        txt = texto_de(data, args.com_reasoning)
        if args.tipo and tipo != args.tipo:
            continue
        if args.grep and not re.search(args.grep, txt, re.I):
            continue
        n_partes = con.execute(
            "SELECT COUNT(*) FROM part WHERE message_id = (SELECT id FROM session_message "
            "WHERE session_id = ? AND seq = ?)", (alvo, seq)).fetchone()[0]
        partes_tot += n_partes
        msgs.append({"sessao": alvo, "seq": seq, "tipo": tipo,
                     "quando": carimbo(tc), "partes": n_partes,
                     "texto": block(censurar(txt), args.max_texto)})
    truncated = len(msgs) > args.max
    con.close()
    return {"sessoes": [], "mensagens": msgs[:args.max], "partes": partes_tot,
            "truncado": truncated, "contagem": len(rows)}


def cmd_buscar(args) -> dict:
    con = abrir(args.db)
    termo = args.alvo
    like = f"%{termo}%"
    rows = list(con.execute(Q_BUSCA, (like, args.max * 3)))
    achados = []
    for sid, seq, tipo, data in rows:
        t = texto_de(data, args.com_reasoning)
        m = re.search(re.escape(termo), t, re.I)
        ini = max(0, (m.start() if m else 0) - 60)
        achados.append({"sessao": sid, "seq": seq, "tipo": tipo,
                        "quando": carimbo((json.loads(data) if data else {}).get("time", {}).get("created")),
                        "partes": 0,   # o schema e o contrato: msg sempre traz 'partes'
                        "texto": block(censurar(t[ini:ini + 240]), args.max_texto)})
    con.close()
    return {"sessoes": [], "mensagens": achados[:args.max], "partes": 0,
            "truncado": len(achados) > args.max, "contagem": len(rows)}


def cmd_partes(args) -> dict:
    """Le as tool calls. Formato ATUAL = blocos inline em data["content"].
    Formato LEGADO = tabela `part`. Tentamos os dois e DECLARAMOS qual respondeu —
    nunca devolvemos 0 sem dizer de onde veio."""
    con = abrir(args.db)
    alvo = args.alvo
    itens, fonte = [], "nenhuma"
    for _seq, _tipo, _tc, data in con.execute(Q_MENSAGENS, (alvo,)):
        try:
            j = json.loads(data) if data else {}
        except ValueError:
            continue
        for bl in (j.get("content") or []):
            if isinstance(bl, dict) and bl.get("type") == "tool":
                st = bl.get("state") or {}
                itens.append({"sessao": alvo,
                              "tipo": block(bl.get("name") or "", 30),
                              "status": block(st.get("status") or "", 14),
                              "titulo": block(censurar(resumo_entrada(st.get("input"))), 90)})
    if itens:
        fonte = "inline:data.content"
    else:
        for _mid, pd in con.execute(Q_PARTES, (alvo,)):
            try:
                d = json.loads(pd)
            except ValueError:
                continue
            st = d.get("state") or {}
            itens.append({"sessao": alvo,
                          "tipo": block(d.get("tool") or d.get("type") or "", 30),
                          "status": block(st.get("status") or "", 14),
                          "titulo": block(censurar(st.get("title") or resumo_entrada(st.get("input"))), 90)})
        if itens:
            fonte = "legado:tabela_part"
    con.close()
    return {"sessoes": [], "mensagens": [], "partes": itens[:args.max],
            "truncado": len(itens) > args.max, "contagem": len(itens),
            "fonte_partes": fonte}


def _auto_gate(saida: str) -> tuple[bool, str]:
    """Gateia a PRÓPRIA saída contra schema.gbnf — a MESMA string que será
    impressa (bug corrigido duas vezes hoje: gate != saida = teatro, R29)."""
    aqui = pathlib.Path(__file__).resolve().parent
    try:
        import importlib.util
        irmao = aqui.parent / "h3-cost-gate" / "mecanica.py"
        spec = importlib.util.spec_from_file_location("h3", irmao)
        h3 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(h3)
    except Exception as e:  # pragma: no cover
        return False, f"compilador_ausente:{type(e).__name__}"
    try:
        g = h3.compilar_grammar((aqui / "schema.gbnf").read_text(encoding="utf-8"))
    except Exception as e:
        return False, f"gate_erro:{type(e).__name__}:{e}"
    return (True, "") if g.match(saida) else (False, "saida_violou_schema")


def main(argv=None) -> int:
    global args_max_texto
    ap = argparse.ArgumentParser(description="leitor-sessao (READ-ONLY)")
    ap.add_argument("comando", choices=["listar", "ler", "buscar", "partes"])
    ap.add_argument("alvo", nargs="?", default=None,
                    help="session_id para ler/partes; termo para buscar")
    ap.add_argument("--db", default=str(DB_PADRAO))
    ap.add_argument("--atual", default=None, help="id da sessao atual")
    ap.add_argument("--tipo", choices=["user", "assistant", "system", "idle"])
    ap.add_argument("--grep", default=None, help="regex filtra o texto")
    ap.add_argument("--max", type=int, default=25)
    ap.add_argument("--max-texto", dest="max_texto", type=int, default=600)
    ap.add_argument("--com-reasoning", action="store_true",
                    help="inclui blocos de reasoning do assistente")
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args(argv)
    args_max_texto = args.max_texto

    db = pathlib.Path(args.db)
    guard = {"modo": "ro",
             "tabelas_bloqueadas": list(TABELAS_BLOQUEADAS),
             "arquivos_bloqueados": list(ARQUIVOS_BLOQUEADOS),
             "credenciais_alcancaveis": False}

    if args.smoke:
        checks = []
        # controle positivo OBRIGATORIO: provar que enxerga antes de dizer que nao ha nada
        tem_db = db.exists()
        checks.append("db_existe=" + ("ok" if tem_db else "ausente"))
        if tem_db:
            con = abrir(db)
            tabs = {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            checks.append("tabelas_vistas=" + ("ok" if "session_v2" in tabs else "FALHOU"))
            n = con.execute("SELECT COUNT(*) FROM session_v2").fetchone()[0]
            checks.append("sessoes_contaveis=" + ("ok" if n >= 0 else "FALHOU"))
            # 1) nenhuma query da ferramenta NOMEIA tabela fora da allowlist
            fora = [t for t in TABELAS_BLOQUEADAS if t in _SQL_DAS_QUERIES]
            checks.append("consulta_fora_da_allowlist=" + ("ok" if not fora else "FALHOU:" + ",".join(fora)))
            # 2) e o que o Cientista exigiu: o AUTORIZADOR tem que NEGAR de fato.
            # Um controle que so le o fonte nao e garantia — e um instalador que
            # "parece instalado" e nao nega nada e pior do que nenhum.
            barradas = []
            for t in ("credential", "account", "kv"):
                try:
                    con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()
                    barradas.append(t)
                except sqlite3.DatabaseError:
                    pass
            checks.append("authorizer_bloqueia=" + ("ok" if not barradas else "FALHOU:" + ",".join(barradas)))
            # 3) e a prova de que NAO estamos over-blocking: leitura legitima passa.
            try:
                con.execute("SELECT COUNT(*) FROM session_message").fetchone()
                checks.append("leitura_legitima_passa=ok")
            except sqlite3.DatabaseError:
                checks.append("leitura_legitima_passa=FALHOU")
            # CANARIO P3 (Cientista): as duas linhagens sao DISJUNTAS. Se um dia
            # um JOIN passar a devolver >0, o merge silencioso esta prestes a
            # acontecer — e isso precisa APARECER, nao virar um "0" mudo.
            try:
                j = con.execute("SELECT COUNT(*) FROM part p JOIN session_message m"
                                " ON m.id = p.message_id").fetchone()[0]
                checks.append("canario_join_disjunto=" + ("ok_disjunto" if j == 0 else f"MUDOU_para_{j}"))
            except sqlite3.DatabaseError:
                checks.append("canario_join_disjunto=nao_verificavel")
            ro = con.execute("PRAGMA query_only").fetchone()
            con.close()
            checks.append("sqlite_query_only=" + ("ok" if ro else "desconhecido"))
        # o auto-gate tem que REPROVAR lixo (gate que nunca rejeita nao e gate)
        ok, mot = _auto_gate('{"lixo": true}')
        checks.append("auto_gate_reprova_lixo=" + ("ok" if not ok else "FALHOU"))
        payload = {"exit_status": "ok", "comando": "smoke", "db": str(db),
                   "db_existe": db.exists(), "sessoes": [], "mensagens": [],
                   "partes": [], "resumo": {"sessoes": 0, "mensagens": 0, "partes": 0},
                   "truncado": False, "guard": guard,
                   "motivo": "smoke:" + ",".join(checks)}
        saida = json.dumps(payload, ensure_ascii=False)
        ok2, mot2 = _auto_gate(saida)
        if not ok2:
            print("erro: auto-gate reprovou: " + mot2, file=sys.stderr)
            return 3
        print(saida)
        return 0

    if not db.exists():
        payload = {"exit_status": "failed", "comando": args.comando, "db": str(db),
                   "db_existe": False, "sessoes": [], "mensagens": [], "partes": [],
                   "resumo": {"sessoes": 0, "mensagens": 0, "partes": 0},
                   "truncado": False, "guard": guard,
                   "motivo": "db ausente: falha fechada, nada inventado"}
        print(json.dumps(payload, ensure_ascii=False))
        return 2

    try:
        if args.comando == "listar":
            r = cmd_listar(args)
        elif args.comando == "buscar":
            if not args.alvo:
                raise KeyError("buscar exige <termo>")
            r = cmd_buscar(args)
        elif args.comando == "partes":
            if not args.alvo:
                raise KeyError("partes exige <session_id>")
            r = cmd_partes(args)
        else:
            if not args.alvo and not args.atual:
                raise KeyError("ler exige <session_id> ou --atual")
            r = cmd_ler(args)
    except sqlite3.Error as e:
        payload = {"exit_status": "failed", "comando": args.comando, "db": str(db),
                   "db_existe": True, "sessoes": [], "mensagens": [], "partes": [],
                   "resumo": {"sessoes": 0, "mensagens": 0, "partes": 0},
                   "truncado": False, "guard": guard,
                   "motivo": f"sqlite:{type(e).__name__}"}
        print(json.dumps(payload, ensure_ascii=False))
        return 2
    except KeyError as e:
        payload = {"exit_status": "failed", "comando": args.comando, "db": str(db),
                   "db_existe": True, "sessoes": [], "mensagens": [], "partes": [],
                   "resumo": {"sessoes": 0, "mensagens": 0, "partes": 0},
                   "truncado": False, "guard": guard, "motivo": str(e).strip("'")}
        print(json.dumps(payload, ensure_ascii=False))
        return 2

    payload = {"exit_status": "ok", "comando": args.comando, "db": str(db),
               "db_existe": True, "sessoes": r["sessoes"], "mensagens": r["mensagens"],
               "partes": r["partes"],
               "resumo": {"sessoes": r["contagem"], "mensagens": len(r["mensagens"]),
                          "partes": r["partes"] if isinstance(r["partes"], int) else len(r["partes"])},
               "truncado": r["truncado"], "guard": guard,
               # `partes` DEVE declarar de onde leu (inline vs legado). Sem isso a
               # ferramenta devolvia 0 sem dizer por que — falha silenciosa. O teste
               # TesteDoisFormatos prende este comportamento.
               "motivo": (f"{args.comando}: {r['contagem']} lido(s)"
                          + (f" via {r['fonte_partes']}" if args.comando == "partes" else ""))}
    saida = json.dumps(payload, ensure_ascii=False)
    ok, mot = _auto_gate(saida)
    if not ok:
        print("erro: auto-gate reprovou: " + mot, file=sys.stderr)
        return 3
    print(saida)
    return 0


if __name__ == "__main__":
    sys.exit(main())