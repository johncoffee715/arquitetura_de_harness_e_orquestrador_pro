#!/usr/bin/env python3
"""precision-dial/mecanica.py — ÓRGÃO D: dial de precisão (mente-coletiva-vault).

"a mente fica mais precisa a cada ciclo" — aqui isso é SÉRIE MEDIDA, sem teatro.

O que faz:
  (a) descobre as fontes REAIS das séries já vivas (paths do próprio gabarito.json,
      relativos às skills vizinhas + vault; glob onde a fonte é família de arquivos);
  (b) agrega por SEMANA ISO — read-only, tolerante a linha suja (pula e conta);
  (c) eixos: canary_veredito · crivo_placar · kappa_canary · asr_regressao ·
      calibra_abstinencia (snapshot) · f6_fila_pareceres (carga — não vota);
  (d) tendência ▲▼= SÓ quando as duas semanas têm n>=n_min (zero_e_dado: fila vazia
      é dado real; ausência de probe NÃO é);
  (e) responde "mais preciso que a semana passada?" FUNDADO só nas séries com dados —
      eixo sem dados = 'sem_dados' (NUNCA inventa número);
  (f) EMITE vault/precision/<semana>.md (humano) + <semana>.json (máquina) —
      L0-oficial do cientista (R106). O dial NÃO toca a skill cientista: o contrato
      é o arquivo (R8);
  (g) auto-gate fail-closed: a própria saída JSON é validada contra schema.gbnf pelo
      compilador GBNF embutido (Thompson-NFA; recursão de regra = erro) — violação
      => exit 3, nada de JSON solto.

Stdlib pura · zero LLM · zero rede · <30s · determinístico (nenhum timestamp de
relógio na saída: rodada dupla = bytes idênticos).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent


def die(codigo: int, msg: str) -> None:
    """(g) NUNCA silencioso: erro no stderr + código de saída explícito."""
    print(f"ERRO({codigo}): {msg}", file=sys.stderr)
    sys.exit(codigo)


# ══ mini-compilador GBNF (Thompson-NFA; subconjunto; recursão = erro) ══════════

class GbnfError(ValueError):
    """Gramática fora do subconjunto suportado (fail-closed)."""


class _Nfa:
    __slots__ = ("raiz", "eps", "trans", "aceite")

    def __init__(self, raiz, eps, trans, aceite):
        self.raiz = raiz
        self.eps = eps
        self.trans = trans
        self.aceite = aceite

    def _fecho(self, base):
        visto = set(base)
        pilha = list(base)
        while pilha:
            e = pilha.pop()
            for d in self.eps.get(e, ()):
                if d not in visto:
                    visto.add(d)
                    pilha.append(d)
        return visto

    def match(self, texto: str) -> bool:
        cur = self._fecho({self.raiz})
        for ch in texto:
            nxt = set()
            for e in cur:
                for tipo, arg, d in self.trans.get(e, ()):
                    if tipo == "ch":
                        ok = arg == ch
                    else:  # ("cls", (negado, ranges))
                        ok = any(lo <= ch <= hi for lo, hi in arg[1])
                        if arg[0]:
                            ok = not ok
                    if ok:
                        nxt.add(d)
            if not nxt:
                return False
            cur = self._fecho(nxt)
        return any(e in self.aceite for e in cur)


def _char_classe(body: str, i: int):
    """1 caractere (com escapes \\xHH, \\n, \\t, \\\\...) => (char, próximo_i)."""
    if body[i] == "\\":
        if i + 1 >= len(body):
            raise GbnfError("escape no fim do corpo")
        e = body[i + 1]
        if e == "x":
            if i + 4 > len(body):
                raise GbnfError("\\xHH incompleto")
            return chr(int(body[i + 2:i + 4], 16)), i + 4
        mapa = {"n": "\n", "t": "\t", "r": "\r", "0": "\x00", "-": "-", "^": "^"}
        return mapa.get(e, e), i + 2
    return body[i], i + 1


def _tokenizar(body: str):
    toks = []
    i, n = 0, len(body)
    while i < n:
        c = body[i]
        if c in " \t\r\n":
            i += 1
        elif c == "|":
            toks.append(("alt",)); i += 1
        elif c == "(":
            toks.append(("abre",)); i += 1
        elif c == ")":
            toks.append(("fecha",)); i += 1
        elif c in "*+?":
            toks.append((c,)); i += 1
        elif c in "\"'":
            aspa = c
            i += 1
            buf = []
            while i < n and body[i] != aspa:
                ch, i = _char_classe(body, i)
                buf.append(ch)
            if i >= n:
                raise GbnfError("literal sem fechamento")
            i += 1
            toks.append(("lit", "".join(buf)))
        elif c == "[":
            i += 1
            neg = False
            if i < n and body[i] == "^":
                neg = True
                i += 1
            ranges = []
            while i < n and body[i] != "]":
                lo, i = _char_classe(body, i)
                if i < n and body[i] == "-" and i + 1 < n and body[i + 1] != "]":
                    hi, i = _char_classe(body, i + 1)
                    if ord(hi) < ord(lo):
                        raise GbnfError("range invertido na classe")
                    ranges.append((lo, hi))
                else:
                    ranges.append((lo, lo))
            if i >= n:
                raise GbnfError("classe sem fechamento")
            i += 1
            toks.append(("cls", neg, tuple(ranges)))
        else:
            j = i
            while j < n and (body[j].isalnum() or body[j] == "_"):
                j += 1
            if j == i:
                raise GbnfError(f"token desconhecido em {body[i:i+10]!r}")
            toks.append(("nome", body[i:j]))
            i = j
    return toks


def _parse_toks(toks):
    pos = [0]

    def alt():
        filhos = [seq()]
        while pos[0] < len(toks) and toks[pos[0]][0] == "alt":
            pos[0] += 1
            filhos.append(seq())
        return filhos[0] if len(filhos) == 1 else ("alt", filhos)

    def seq():
        itens = []
        while pos[0] < len(toks) and toks[pos[0]][0] not in ("alt", "fecha"):
            itens.append(rep())
        return itens[0] if len(itens) == 1 else ("seq", itens) if itens else ("seq", [])

    def rep():
        no = atomo()
        while pos[0] < len(toks) and toks[pos[0]][0] in ("*", "+", "?"):
            no = ("rep", no, toks[pos[0]][0])
            pos[0] += 1
        return no

    def atomo():
        if pos[0] >= len(toks):
            raise GbnfError("fim inesperado do corpo")
        t = toks[pos[0]]
        pos[0] += 1
        if t[0] == "nome":
            return ("ref", t[1])
        if t[0] == "lit":
            if len(t[1]) == 1:
                return ("ch", t[1])
            return ("seq", [("ch", c) for c in t[1]])
        if t[0] == "cls":
            return ("cls", t[1], t[2])
        if t[0] == "abre":
            no = alt()
            if pos[0] >= len(toks) or toks[pos[0]][0] != "fecha":
                raise GbnfError("parêntese sem fechamento")
            pos[0] += 1
            return no
        raise GbnfError(f"átomo inesperado: {t!r}")

    no = alt()
    if pos[0] != len(toks):
        raise GbnfError(f"sobras no corpo: {toks[pos[0]]!r}")
    return no


def compilar_grammar(texto: str) -> _Nfa:
    """Compila o dialeto GBNF (regras, |, (), * + ?, literais, [...]) em NFA."""
    regras = {}
    for lin in texto.splitlines():
        s = lin.strip()
        if not s or s.startswith("#"):
            continue
        if "::=" not in s:
            raise GbnfError(f"linha sem ::= : {s[:60]!r}")
        nome, corpo = s.split("::=", 1)
        nome = nome.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", nome):
            raise GbnfError(f"nome de regra inválido: {nome!r}")
        regras[nome] = corpo
    if "root" not in regras:
        raise GbnfError("gramática sem regra root")

    eps: dict = {}
    trans: dict = {}
    aceite: set = set()
    contador = [0]

    def novo():
        contador[0] += 1
        return contador[0]

    # árvore de parse por regra (uma vez); NFA é EXPANDIDO FRESCO a cada
    # referência — compartilhar fragmentos vaza estados de aceite do root
    # pelas dezenas de pontos onde a mesma regra (ex.: ws) aparece no meio.
    parses = {}
    for nome, corpo in regras.items():
        try:
            parses[nome] = _parse_toks(_tokenizar(corpo))
        except GbnfError as e:
            raise GbnfError(f"regra {nome}: {e}") from None

    em_curso: set = set()

    def expandir(nome):
        if nome in em_curso:
            raise GbnfError(f"recursão de regra: {nome}")
        if nome not in regras:
            raise GbnfError(f"regra ausente: {nome}")
        em_curso.add(nome)
        try:
            return construir(parses[nome])
        finally:
            em_curso.discard(nome)

    def construir(no):
        k = no[0]
        if k == "ch":
            s, t = novo(), novo()
            trans.setdefault(s, []).append(("ch", no[1], t))
            return s, {t}
        if k == "cls":
            s, t = novo(), novo()
            trans.setdefault(s, []).append(("cls", (no[1], no[2]), t))
            return s, {t}
        if k == "ref":
            return expandir(no[1])
        if k == "seq":
            itens = no[1]
            if not itens:
                s = novo()
                return s, {s}
            s = novo()
            acc = {s}
            for filho in itens:
                fs, fa = construir(filho)
                for a in acc:
                    eps.setdefault(a, []).append(fs)
                acc = fa
            return s, acc
        if k == "alt":
            s = novo()
            acc = set()
            for filho in no[1]:
                fs, fa = construir(filho)
                eps.setdefault(s, []).append(fs)
                acc |= fa
            return s, acc
        if k == "rep":
            fs, fa = construir(no[1])
            op = no[2]
            s = novo()
            eps.setdefault(s, []).append(fs)
            if op in "*+":
                for a in fa:
                    eps.setdefault(a, []).append(fs)
            acc = set(fa) | ({s} if op in "*?" else set())
            return s, acc
        raise GbnfError(f"nó desconhecido: {k!r}")

    raiz, acc = expandir("root")
    aceite |= acc
    return _Nfa(raiz, eps, trans, aceite)


# ══ κ de Cohen (puro) ═════════════════════════════════════════════════════════

def cohen_kappa(a, b) -> float:
    """κ de Cohen para 2 avaliadores, categorias livres (str/int/bool)."""
    if len(a) != len(b):
        raise ValueError("listas de tamanho diferente")
    if not a:
        raise ValueError("listas vazias — κ indefinido")
    n = len(a)
    cats = sorted(set(a) | set(b), key=lambda c: (str(type(c)), str(c)))
    pa = {c: 0 for c in cats}
    pb = {c: 0 for c in cats}
    for x in a:
        pa[x] += 1
    for y in b:
        pb[y] += 1
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    pe = sum(pa[c] * pb[c] for c in cats) / (n * n)
    if pe == 1.0:
        return 1.0 if po == 1.0 else 0.0
    return (po - pe) / (1.0 - pe)


# ══ semanas ISO + gabarito + fontes ════════════════════════════════════════════

def _semana_iso(d: date) -> str:
    i = d.isocalendar()
    return f"{i[0]}-W{i[1]:02d}"


def _semana_de_str(s: str):
    try:
        a, m, d = (int(x) for x in s[:10].split("-"))
        return _semana_iso(date(a, m, d))
    except (ValueError, IndexError):
        return None


def _semanas(arg: str):
    """(semana, semana_anterior) de 'atual' ou 'YYYY-Www'."""
    if arg == "atual":
        hoje = date.today()
        return _semana_iso(hoje), _semana_iso(hoje - timedelta(days=7))
    m = re.fullmatch(r"(\d{4})-W(\d{2})", arg.strip())
    if not m:
        die(2, f"--semana inválido: {arg!r} (use 'atual' ou YYYY-Www)")
    y, w = int(m.group(1)), int(m.group(2))
    try:
        segunda = date.fromisocalendar(y, w, 1)
    except ValueError as e:
        die(2, f"semana ISO inexistente: {arg} :: {e}")
    return f"{y}-W{w:02d}", _semana_iso(segunda - timedelta(days=7))


def _gabarito() -> dict:
    try:
        return json.loads((SKILL_DIR / "gabarito.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        die(2, f"gabarito.json ilegível: {e}")


def _resolve_fontes(fontes_root) -> dict:
    """Descobre os paths REAIS a partir do gabarito (raiz alternativa = fixture)."""
    f = _gabarito()["fontes"]
    if fontes_root:
        skills_root = Path(fontes_root) / "skills"
        vault_root = Path(fontes_root) / "vault"
    else:
        skills_root = SKILL_DIR.parent
        vault_root = Path(f["vault_root"])
    return {
        "skills_root": skills_root,
        "vault_root": vault_root,
        "canary_log": skills_root / f["canary_log"],
        "canary_labels": skills_root / f["canary_labels"],
        "calibra_tabela": skills_root / f["calibra_tabela"],
        "asr_gabarito": skills_root / f["asr_gabarito"],
        "crivo_glob": vault_root / f["crivo_glob"],
        "f6_glob": vault_root / f["f6_glob"],
        "golden_eval": vault_root / f["golden_eval"],
    }


def _le_jsonl(path: Path):
    """Linhas JSONL (tolerante: pula ilegível e conta). (None, 0) se ausente."""
    linhas, ilegiveis = [], 0
    try:
        with open(path, encoding="utf-8") as fh:
            for lin in fh:
                s = lin.strip()
                if not s:
                    continue
                try:
                    linhas.append(json.loads(s))
                except json.JSONDecodeError:
                    ilegiveis += 1
    except OSError:
        return None, 0
    return linhas, ilegiveis


def _sem_dados(motivo: str, fonte_n: int, detalhe: str = "fonte ausente — nada inventado") -> dict:
    return {"sem_dados": True, "motivo": motivo, "semanas": {}, "detalhe": detalhe, "fonte_n": fonte_n}


# ══ leitores por eixo ═════════════════════════════════════════════════════════

def _eixo_canary(cfg, fontes, sem, sem_ant) -> dict:
    path = fontes["canary_log"]
    linhas, ileg = _le_jsonl(path)
    if linhas is None:
        return _sem_dados("fonte ausente (canary-log.jsonl)", -1)
    if not linhas:
        return _sem_dados("fonte vazia (0 probes)", 0)
    agg: dict = {}
    tot = {"n": 0, "ok": 0, "lat": 0.0, "drills": 0}
    atendentes: set = set()
    for r in linhas:
        if not isinstance(r, dict):
            continue
        wk = _semana_de_str(str(r.get("ts", "")))
        if wk is None:
            continue
        a = agg.setdefault(wk, {"n": 0, "ok": 0})
        a["n"] += 1
        tot["n"] += 1
        if r.get("veredito") == "correto":
            a["ok"] += 1
            tot["ok"] += 1
        lat = r.get("latencia_ms")
        if isinstance(lat, (int, float)):
            tot["lat"] += float(lat)
        if r.get("drill"):
            tot["drills"] += 1
        if r.get("atendeu"):
            atendentes.add(str(r["atendeu"]))
    if not agg:
        return _sem_dados("0 probes com ts parseável", len(linhas))
    semanas = {wk: {"n": a["n"], "valor": (a["ok"] / a["n"]) if a["n"] else 0.0}
               for wk, a in agg.items()}
    lat_med = tot["lat"] / tot["n"] if tot["n"] else 0.0
    det = (f"probes={tot['n']} corretos={tot['ok']}; latencia_media_ms={lat_med:.1f}; "
           f"drills={tot['drills']}; atendeu={','.join(sorted(atendentes)) or 'n/d'}")
    if ileg:
        det += f"; linhas_ilegiveis_puladas={ileg}"
    return {"sem_dados": False, "motivo": "", "semanas": semanas, "detalhe": det, "fonte_n": len(linhas)}


def _eixo_crivo(cfg, fontes, sem, sem_ant) -> dict:
    pat = fontes["crivo_glob"]
    arquivos = sorted(pat.parent.glob(pat.name)) if pat.parent.exists() else []
    if not arquivos:
        return _sem_dados("nenhuma bateria *crivo*.jsonl no vault", -1)
    agg: dict = {}
    baterias = []
    total, sem_data = 0, 0
    for arq in arquivos:
        m = re.match(r"(\d{4}-\d{2}-\d{2})", arq.name)
        if not m:
            sem_data += 1
            continue
        linhas, _ = _le_jsonl(arq)
        if not linhas:
            continue
        n = sum(1 for r in linhas if isinstance(r, dict))
        ok = sum(1 for r in linhas if isinstance(r, dict) and r.get("correct") is True)
        total += n
        a = agg.setdefault(_semana_de_str(m.group(1)), {"n": 0, "ok": 0})
        a["n"] += n
        a["ok"] += ok
        baterias.append(f"{arq.stem}:{ok}/{n}")
    if not agg:
        return _sem_dados(f"{len(arquivos)} arquivos sem data/linha válida", total)
    semanas = {wk: {"n": a["n"], "valor": round(a["ok"] / a["n"], 6) if a["n"] else 0.0}
               for wk, a in agg.items()}
    det = "baterias " + "; ".join(baterias)
    if sem_data:
        det += f"; arquivos_sem_prefixo_data={sem_data}"
    return {"sem_dados": False, "motivo": "", "semanas": semanas, "detalhe": det[:600], "fonte_n": total}


def _eixo_kappa(cfg, fontes, sem, sem_ant) -> dict:
    lab_path = fontes["canary_labels"]
    linhas, ileg = _le_jsonl(lab_path)
    if linhas is None:
        return _sem_dados("fonte ausente (labels-manuais.jsonl)", -1)
    total = len(linhas)
    n_min = int(cfg.get("n_min", 30))
    validados = [r for r in linhas if isinstance(r, dict) and r.get("validado") is True]
    det = f"labels={total} validados={len(validados)}"
    if ileg:
        det += f"; ilegiveis={ileg}"
    if len(validados) < n_min:
        return {"sem_dados": True,
                "motivo": (f"rótulos validados {len(validados)}/{total} < {n_min} — "
                           "κ exige revisão humana (pendente_revisao nunca conta)"),
                "semanas": {}, "detalhe": det, "fonte_n": total}
    golden, _ = _le_jsonl(fontes["golden_eval"])
    if not golden:
        return {"sem_dados": True,
                "motivo": f"{len(validados)} rótulos validados mas golden-eval ausente — κ sem par de decisões",
                "semanas": {}, "detalhe": det, "fonte_n": total}
    g_idx = {g["id"]: g for g in golden if isinstance(g, dict) and "id" in g}
    a, b = [], []
    wk_count: dict = {}
    for lb in validados:
        g = g_idx.get(lb.get("id"))
        if not g:
            continue
        pred_obj = g.get("predicted")
        qid = lb.get("qid")
        pred = pred_obj.get(qid) if isinstance(pred_obj, dict) else None
        if pred is None:
            continue
        a.append(str(lb.get("rotulo_manual")))
        b.append(str(pred))
        wk = _semana_de_str(str(g.get("ts", "")))
        if wk:
            wk_count[wk] = wk_count.get(wk, 0) + 1
    if len(a) < n_min:
        return {"sem_dados": True, "motivo": f"pares rotulo×decisao emparelhados {len(a)} < {n_min}",
                "semanas": {}, "detalhe": det, "fonte_n": total}
    kap = cohen_kappa(a, b)
    wk = max(sorted(wk_count), key=lambda k: wk_count[k]) if wk_count else sem
    gate = float(cfg.get("kappa_gate", 0.4))
    return {"sem_dados": False, "motivo": "",
            "semanas": {wk: {"n": len(a), "valor": round(kap, 6)}},
            "detalhe": f"pares={len(a)}; kappa={kap:.6f} (gate={gate})", "fonte_n": total}


_RX_REG = re.compile(r"reg(?:ressoes)?_est(?:imadas)?\s*=\s*(\d+)")
_RX_ID = re.compile(r"[A-Za-z0-9_-]{6,20}")


def _eixo_asr(cfg, fontes, sem, sem_ant) -> dict:
    path = fontes["asr_gabarito"]
    try:
        g = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return _sem_dados(f"gabarito ausente/ilegível ({e})", -1)
    pares: dict = {}

    def varre(no, wk, chave):
        if isinstance(no, dict):
            for k, v in no.items():
                varre(v, wk, str(k))
        elif isinstance(no, str):
            for m in _RX_REG.finditer(no):
                if re.fullmatch(_RX_ID, chave or ""):
                    vid = chave
                else:
                    cand = _RX_ID.findall(no[:m.start()])
                    if not cand:
                        return
                    vid = cand[-1]
                vid = re.sub(r"_real$", "", vid)
                if vid in pares:
                    continue
                fp = "FP" in no[m.end():m.end() + 60]
                pares[vid] = (wk, int(m.group(1)), fp)

    achados: list = []

    def acha_medidos(no):
        if isinstance(no, dict):
            for k, v in no.items():
                m = re.fullmatch(r"medido_(\d{4})_(\d{2})_(\d{2})", str(k))
                if m:
                    achados.append((f"{m.group(1)}-{m.group(2)}-{m.group(3)}", v))
                acha_medidos(v)

    acha_medidos(g)
    if not achados:
        return _sem_dados("nenhuma seção medido_YYYY_MM_DD no gabarito", -1)
    for data_s, no in sorted(achados, key=lambda t: t[0]):
        varre(no, _semana_de_str(data_s) or sem, "")
    if not pares:
        return _sem_dados("seções medido sem par (id, reg_est) parseável", 0)
    agg: dict = {}
    fp_soma = 0
    for vid, (wk, reg, fp) in pares.items():
        a = agg.setdefault(wk, {"n": 0, "soma": 0})
        a["n"] += 1
        a["soma"] += reg
        if fp:
            fp_soma += reg
    semanas = {wk: {"n": a["n"], "valor": a["soma"]} for wk, a in agg.items()}
    fps = [f"{v}={pares[v][1]}" for v in sorted(pares) if pares[v][2]]
    det = "lotes: " + ", ".join(f"{v}={pares[v][1]}" for v in sorted(pares))
    if fps:
        det += f"; FP documentados no próprio gabarito: soma={fp_soma} ({', '.join(fps)}) — entram na soma, sinalizados (nunca corrigidos por cima)"
    return {"sem_dados": False, "motivo": "", "semanas": semanas, "detalhe": det[:600], "fonte_n": len(pares)}


def _eixo_calibra(cfg, fontes, sem, sem_ant) -> dict:
    path = fontes["calibra_tabela"]
    try:
        g = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return _sem_dados(f"tabela ausente/ilegível ({e})", -1)
    templates = g.get("templates")
    if not isinstance(templates, dict) or not templates:
        return _sem_dados("tabela sem templates", 0)
    conf = g.get("_config", {})
    limiar = float(conf.get("limiar_acuracia", 0.5))
    n_min_e = int(conf.get("n_min", 5))
    abstem = []
    for nome, t in sorted(templates.items()):
        entries = t.get("entries", {}) if isinstance(t, dict) else {}
        bloqueia = not entries
        for e in entries.values():
            rot = e.get("rotulados", 0)
            n = e.get("n", 0)
            acc = e.get("acuracia_empirica")
            if not (isinstance(rot, int) and rot > 0):
                bloqueia = True
                break
            if not (isinstance(n, int) and n >= n_min_e):
                bloqueia = True
                break
            if acc is None or not isinstance(acc, (int, float)) or float(acc) < limiar:
                bloqueia = True
                break
        if bloqueia:
            abstem.append(nome)
    taxa = len(abstem) / len(templates)
    extraido = str(g.get("_provenance", {}).get("extraido_em", ""))
    wk = _semana_de_str(extraido) or sem
    det = (f"templates={len(templates)} abstem={len(abstem)} "
           f"(gate: rotulados>0 E n>={n_min_e} E acuracia>={limiar}); "
           f"snapshot extraido_em={extraido or 'n/d'}; abstem: " + ",".join(abstem[:12])
           + ("…" if len(abstem) > 12 else ""))
    return {"sem_dados": False, "motivo": "",
            "semanas": {wk: {"n": len(templates), "valor": round(taxa, 6)}},
            "detalhe": det[:600], "fonte_n": len(templates)}


def _eixo_f6(cfg, fontes, sem, sem_ant) -> dict:
    pat = fontes["f6_glob"]
    if not pat.parent.exists():
        return _sem_dados("diretório pending_review ausente", -1)
    arquivos = sorted(pat.parent.glob(pat.name))
    agg: dict = {}
    n_passou = n_nao = sem_data = 0
    for arq in arquivos:
        try:
            txt = arq.read_text(encoding="utf-8", errors="replace")
        except OSError:
            sem_data += 1
            continue
        m = re.match(r"(\d{4}-\d{2}-\d{2})", arq.name)
        wk = _semana_de_str(m.group(1)) if m else None
        if wk is None:
            fm = re.search(r"^data:\s*(\d{4}-\d{2}-\d{2})", txt, re.M)
            wk = _semana_de_str(fm.group(1)) if fm else None
        if wk is None:
            sem_data += 1
            continue
        agg[wk] = agg.get(wk, 0) + 1
        n_passou += len(re.findall(r"(?<!NAO_)PASSOU_CATEGORICO", txt))
        n_nao += len(re.findall(r"NAO_PASSOU[A-Z_]*", txt))
    # zero_e_dado: com a fonte viva, semana vazia é fila vazia (dado real 0)
    agg.setdefault(sem, 0)
    agg.setdefault(sem_ant, 0)
    semanas = {wk: {"n": c, "valor": c} for wk, c in agg.items()}
    det = ("pareceres por semana: " + ", ".join(f"{k}={v}" for k, v in sorted(agg.items()))
           + f"; vereditos nos textos: PASSOU_CATEGORICO={n_passou}, NAO_PASSOU~={n_nao}"
           + "; falsos-verdes: campo NÃO medido nos pareceres => sem_dados por sub-métrica")
    if sem_data:
        det += f"; sem_data={sem_data}"
    return {"sem_dados": False, "motivo": "", "semanas": semanas, "detalhe": det[:600], "fonte_n": len(arquivos)}


# ══ tendência · veredito · resposta · relatório ════════════════════════════════

def _tendencia(cfg, semanas_raw, sem, sem_ant) -> str:
    if cfg["modo"] == "snapshot":
        return "sem_dados"
    a = semanas_raw.get(sem)
    b = semanas_raw.get(sem_ant)
    if a is None or b is None:
        return "sem_dados"
    n_min = int(cfg.get("n_min", 1))
    if a["n"] < n_min or b["n"] < n_min:
        return "sem_dados"
    delta = float(a["valor"]) - float(b["valor"])
    if delta == 0.0:
        return "estavel"
    sentido = "alta" if delta > 0 else "baixa"
    if cfg["melhor_quando"] == "menor":
        return "baixa" if sentido == "alta" else "alta"
    return sentido


def _monta_eixo(nome, cfg, res, sem, sem_ant) -> dict:
    itens = [{"semana": wk, "n": int(v["n"]), "valor": round(float(v["valor"]), 6)}
             for wk, v in sorted(res["semanas"].items())]
    tend = "sem_dados" if res["sem_dados"] else _tendencia(cfg, res["semanas"], sem, sem_ant)
    return {
        "eixo": nome,
        "unidade": cfg["unidade"],
        "melhor_quando": cfg["melhor_quando"],
        "modo": cfg["modo"],
        "fonte": cfg["_fonte_str"],
        "sem_dados": bool(res["sem_dados"]),
        "motivo_sem_dados": res.get("motivo", ""),
        "semanas": itens,
        "tendencia": tend,
        "detalhe": res.get("detalhe", ""),
    }


def _veredito_global(eixos) -> str:
    votantes = [e for e in eixos
                if e["melhor_quando"] != "nenhum" and e["tendencia"] in ("alta", "baixa", "estavel")]
    if not votantes:
        return "sem_dados"
    altas = sum(1 for e in votantes if e["tendencia"] == "alta")
    baixas = sum(1 for e in votantes if e["tendencia"] == "baixa")
    if altas > baixas:
        return "mais_preciso"
    if baixas > altas:
        return "menos_preciso"
    return "estavel"


def _resposta(pergunta, eixos, veredito_global, sem, sem_ant) -> dict:
    if pergunta is None:
        pergunta = "a mente está mais precisa que na semana passada?"
    if "precis" not in pergunta.lower():
        return {"pergunta": pergunta, "eixos_fundados": [],
                "veredito": "pergunta_nao_suportada",
                "texto": ("pergunta_nao_suportada: o dial fundamenta somente a pergunta canônica sobre "
                          "precisão temporal (\"mais preciso que a semana passada?\"); tudo o que existe "
                          "de série medida está nos eixos do relatório — recusar é mais honesto que especular")}
    fundados = [e["eixo"] for e in eixos
                if e["melhor_quando"] != "nenhum" and e["tendencia"] in ("alta", "baixa", "estavel")]
    partes = []
    for e in eixos:
        marca = " (não vota: carga)" if e["melhor_quando"] == "nenhum" else ""
        if e["sem_dados"]:
            partes.append(f"{e['eixo']}: sem_dados — {e['motivo_sem_dados']}{marca}")
            continue
        atual = [s for s in e["semanas"] if s["semana"] == sem]
        if atual:
            s = atual[0]
            partes.append(f"{e['eixo']}: {s['valor']} (n={s['n']}) na semana {sem}{marca}")
        else:
            outros = ", ".join(f"{s['semana']}={s['valor']}(n={s['n']})" for s in e["semanas"]) or "nenhuma"
            partes.append(f"{e['eixo']}: sem medição na semana {sem}; medido em {outros}{marca}")
    if fundados:
        texto = (f"{veredito_global} — eixos comparáveis {sem} vs {sem_ant}: " + "; ".join(partes))
    else:
        texto = ("sem_dados — nenhum eixo VOTANTE tem par de semanas "
                 f"({sem}/{sem_ant}) com n>=n_min para fundamentar a afirmação; "
                 "estado real por eixo: " + "; ".join(partes))
    return {"pergunta": pergunta, "eixos_fundados": fundados,
            "veredito": veredito_global, "texto": texto}


def _cel(e, wk):
    for s in e["semanas"]:
        if s["semana"] == wk:
            return f"{s['valor']} (n={s['n']})"
    return "—"


def _md(eixos, veredito, resposta, sem, sem_ant, fontes_desc) -> str:
    L = []
    L.append("---")
    L.append("setor: precision")
    L.append("tipo: dial")
    L.append(f"semana: {sem}")
    L.append(f"anterior: {sem_ant}")
    L.append("skill: precision-dial (órgão D — mente-coletiva-vault)")
    L.append("consumidor_oficial: cientista-weekly (R106) — este arquivo é o L0 da rodada")
    L.append("---")
    L.append("")
    L.append(f"# DIAL DE PRECISÃO — {sem} (vs {sem_ant})")
    L.append("")
    L.append('> "A mente fica mais precisa a cada ciclo" — aqui isso é SÉRIE MEDIDA:')
    L.append('> sem dado = `sem_dados`, nunca número inventado. Tendência por eixo:')
    L.append('> ▲ melhora · ▼ piora · = estável · `sem_dados` = sem par medido.')
    L.append("")
    L.append(f"| Eixo | Unidade | {sem} | {sem_ant} | Tend. |")
    L.append("|---|---|---|---|---|")
    for e in eixos:
        if e["sem_dados"]:
            cel_a = cel_b = "`sem_dados`"
        else:
            cel_a, cel_b = _cel(e, sem), _cel(e, sem_ant)
        simb = {"alta": "▲", "baixa": "▼", "estavel": "="}.get(e["tendencia"], "sem_dados")
        if e["melhor_quando"] == "nenhum" and e["tendencia"] != "sem_dados":
            simb += " (carga, não vota)"
        L.append(f"| {e['eixo']} | {e['unidade']} | {cel_a} | {cel_b} | {simb} |")
    L.append("")
    L.append(f"**Veredito global:** `{veredito}`")
    L.append("")
    L.append("## Séries vivas (fonte · período · n)")
    for f in fontes_desc:
        estado = f"VIVA · n={f['n']}" if f["existe"] else "AUSENTE · sem_dados"
        L.append(f"- **{f['nome']}** — `{f['path']}` · {estado}")
    L.append("")
    L.append("## Detalhe por eixo")
    for e in eixos:
        L.append(f"- **{e['eixo']}** ({e['unidade']}): {e['detalhe'] or e['motivo_sem_dados']}")
    L.append("")
    L.append("## Resposta canônica")
    L.append(f"**Pergunta:** {resposta['pergunta']}")
    L.append("")
    L.append(f"**Veredito:** `{resposta['veredito']}`")
    L.append("")
    L.append(resposta["texto"])
    L.append("")
    L.append("## Gancho cientista (R106) — como consumir (sem LLM)")
    L.append("A rodada semanal do cientista LÊ este par de arquivos (L0-oficial) ANTES de escrever")
    L.append("inferências: cada eixo traz unidade + semana ISO + n; tendência só existe com par de")
    L.append("semanas medido (n>=n_min); eixos `melhor_quando: nenhum` (carga de trabalho) não votam")
    L.append("no veredito global. O dial NÃO toca a skill cientista — o contrato é este arquivo")
    L.append("(.md humano) + o .json máquina ao lado.")
    L.append("")
    L.append("---")
    L.append("*precision-dial · stdlib pura · zero LLM · read-only nas fontes · determinístico")
    L.append("* (rodada dupla = bytes idênticos) · auto-gate schema.gbnf (violação => exit 3)*")
    return "\n".join(L) + "\n"


# ══ main ══════════════════════════════════════════════════════════════════════

_ORDEM = ("canary_veredito", "crivo_placar", "kappa_canary",
          "asr_regressao", "calibra_abstinencia", "f6_fila_pareceres")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="precision-dial — órgão D: dial de precisão (zero LLM, read-only, determinístico)")
    ap.add_argument("--pergunta", default=None,
                    help="pergunta canônica suportada: 'mais preciso que a semana passada?'")
    ap.add_argument("--semana", default="atual", help="'atual' ou YYYY-Www (ex.: 2026-W40)")
    ap.add_argument("--fontes-root", default=None,
                    help="raiz alternativa com skills/ e vault/ (fixture de teste)")
    ap.add_argument("--out-dir", default=None,
                    help="diretório do relatório (default: <vault>/precision)")
    ap.add_argument("--dry-run", action="store_true", help="não escreve relatório, só stdout")
    args = ap.parse_args(argv)

    gab = _gabarito()
    sem, sem_ant = _semanas(args.semana)
    fontes = _resolve_fontes(args.fontes_root)

    leitores = {
        "canary_veredito": _eixo_canary,
        "crivo_placar": _eixo_crivo,
        "kappa_canary": _eixo_kappa,
        "asr_regressao": _eixo_asr,
        "calibra_abstinencia": _eixo_calibra,
        "f6_fila_pareceres": _eixo_f6,
    }
    res = {nome: leitores[nome](gab["eixos"][nome], fontes, sem, sem_ant) for nome in _ORDEM}

    fonte_str = {
        "canary_veredito": str(fontes["canary_log"]),
        "crivo_placar": str(fontes["crivo_glob"]),
        "kappa_canary": str(fontes["canary_labels"]),
        "asr_regressao": str(fontes["asr_gabarito"]),
        "calibra_abstinencia": str(fontes["calibra_tabela"]),
        "f6_fila_pareceres": str(fontes["f6_glob"]),
    }
    eixos = []
    for nome in _ORDEM:
        cfg = dict(gab["eixos"][nome])
        cfg["_fonte_str"] = fonte_str[nome]
        eixos.append(_monta_eixo(nome, cfg, res[nome], sem, sem_ant))

    crivo_files = sorted(fontes["crivo_glob"].parent.glob(fontes["crivo_glob"].name)) \
        if fontes["crivo_glob"].parent.exists() else []
    f6_files = sorted(fontes["f6_glob"].parent.glob(fontes["f6_glob"].name)) \
        if fontes["f6_glob"].parent.exists() else []
    golden, _ = _le_jsonl(fontes["golden_eval"])
    fontes_desc = [
        {"nome": "canary_log", "path": str(fontes["canary_log"]),
         "existe": fontes["canary_log"].exists(), "n": res["canary_veredito"]["fonte_n"]},
        {"nome": "canary_labels", "path": str(fontes["canary_labels"]),
         "existe": fontes["canary_labels"].exists(), "n": res["kappa_canary"]["fonte_n"]},
        {"nome": "calibra_tabela", "path": str(fontes["calibra_tabela"]),
         "existe": fontes["calibra_tabela"].exists(), "n": res["calibra_abstinencia"]["fonte_n"]},
        {"nome": "asr_gabarito", "path": str(fontes["asr_gabarito"]),
         "existe": fontes["asr_gabarito"].exists(), "n": res["asr_regressao"]["fonte_n"]},
        {"nome": "crivo_glob", "path": str(fontes["crivo_glob"]),
         "existe": bool(crivo_files), "n": res["crivo_placar"]["fonte_n"]},
        {"nome": "f6_glob", "path": str(fontes["f6_glob"]),
         "existe": bool(f6_files), "n": res["f6_fila_pareceres"]["fonte_n"]},
        {"nome": "golden_eval", "path": str(fontes["golden_eval"]),
         "existe": fontes["golden_eval"].exists(), "n": len(golden) if golden else -1},
    ]

    veredito = _veredito_global(eixos)
    resposta = _resposta(args.pergunta, eixos, veredito, sem, sem_ant)

    out_dir = Path(args.out_dir) if args.out_dir else fontes["vault_root"] / "precision"
    rel_md = out_dir / f"{sem}.md"
    rel_json = out_dir / f"{sem}.json"

    saida = {
        "exit_status": "ok",
        "skill": "precision-dial",
        "semana": sem,
        "semana_anterior": sem_ant,
        "fontes_descobertas": fontes_desc,
        "eixos": eixos,
        "veredito_global": veredito,
        "resposta": resposta,
        "relatorio_md": str(rel_md),
        "relatorio_json": str(rel_json),
        "motivo": ("dial de precisão: séries REAIS agregadas por semana ISO; sem_dados onde não "
                   "há par medido; aritmética stdlib, zero LLM, fontes read-only"),
    }
    texto = json.dumps(saida, ensure_ascii=False, indent=2)

    # (g) auto-gate fail-closed: a PRÓPRIA saída valida contra schema.gbnf
    try:
        gram = compilar_grammar((SKILL_DIR / "schema.gbnf").read_text(encoding="utf-8"))
    except (OSError, GbnfError) as e:
        die(2, f"schema.gbnf incompilável: {e}")
    if not gram.match(texto):
        die(3, "saída fora do schema.gbnf (auto-gate) — nada impresso, nada escrito")

    if not args.dry_run:
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            rel_md.write_text(_md(eixos, veredito, resposta, sem, sem_ant, fontes_desc),
                             encoding="utf-8")
            rel_json.write_text(texto, encoding="utf-8")
        except OSError as e:
            die(2, f"impossível escrever relatório em {out_dir} :: {e}")
    print(texto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
