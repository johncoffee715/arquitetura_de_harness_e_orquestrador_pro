#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""h3-cost-gate — validador pre-submit de prompt MiniMax H3 (FORJA #5, newsletter proposta 5).

GAP que fecha: o hub H3 cobra US$0.13/s SEM regenerar; os 12 contratos do prompt-h3
existiam mas nada bloqueava o submit; o custo nunca era computado antes de pagar.

Fontes (citadas por linha, drift-gate em tests/test_h3_cost_gate.py):
  - skills/prompt-h3/SKILL.md L49-50  -> os 12 contratos (extraidos, nao inventados)
  - skills/prompt-h3/SKILL.md L60-62  -> limites do hub (<=15s; <=9 img + <=3 clipes + <=3 audios)
  - skills/prompt-h3/SKILL.md L63-68  -> tabela de preco e "o hub NAO regenera"

Stdlib pura. Fail-closed: o CLI valida a propria saida contra schema.gbnf antes de
imprimir (violacao => exit 3, nada de JSON solto no consumidor).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# =============================================================================
# 1. Os 12 contratos — EXTRAIDOS de prompt-h3/SKILL.md L49-50 (rotulo_doc = literal)
# =============================================================================
CONTRATOS = [
    {"id": "C01_modo_arquivos", "rotulo_doc": "Modo↔arquivos"},
    {"id": "C02_duracao_exata", "rotulo_doc": "duração exata"},
    {"id": "C03_shot1_sem_timestamp_cortes_crescentes",
     "rotulo_doc": "Shot 1 sem timestamp + cortes crescentes"},
    {"id": "C04_acoes_cabem_no_tempo", "rotulo_doc": "ações cabem no tempo"},
    {"id": "C05_consistencia_identidade", "rotulo_doc": "consistência (identidade/roupa/cenário)"},
    {"id": "C06_falas_em_d", "rotulo_doc": "falas em `<d>`"},
    {"id": "C07_ids_de_voz", "rotulo_doc": "IDs de voz"},
    {"id": "C08_som_vs_musica_separados", "rotulo_doc": "som vs música separados"},
    {"id": "C09_rotulos_6_secoes", "rotulo_doc": "rótulos consistentes nas 6 seções"},
    {"id": "C10_ingles_exceto_dialogo", "rotulo_doc": "inglês (exceto diálogo/texto)"},
    {"id": "C11_bloco_unico_zero_linhas_vazias", "rotulo_doc": "um bloco, zero linhas vazias"},
    {"id": "C12_so_o_prompt_final", "rotulo_doc": "só o prompt final."},
]
_IDS = [c["id"] for c in CONTRATOS]

# =============================================================================
# 2. Tabela de preco e limites — prompt-h3/SKILL.md L60-68 (medidos no hub)
# =============================================================================
PRECO_USD_POR_SEGUNDO = 0.13        # L63-64: "$0.13/s de video final"
IMAGENS_GRATIS = 5                  # L64-65: "5 imagens gratis"
PRECO_USD_IMAGEM_EXTRA = 0.04       # L64-65: "depois $0.04/imagem"
LIMITE_DURACAO_S = 15.0             # L60-61: "geracao <=15 s com som nativo"
LIMITE_IMAGENS, LIMITE_CLIPES, LIMITE_AUDIOS, LIMITE_ARQUIVOS = 9, 3, 3, 12  # L60-62
# L64: "video de INPUT e cobrado" — taxa NAO documentada => claim de piso, nunca inventada.
# L65: "audio de input gratis".
MODO_ARQUIVOS = {  # contrato C01: modo<->arquivos (L25-27, L60-62)
    "T2VA": lambda ri, rc, ra: (ri + rc + ra) == 0,
    "I2VA": lambda ri, rc, ra: (ri, rc, ra) == (1, 0, 0),
    "FL2VA": lambda ri, rc, ra: (ri, rc, ra) == (2, 0, 0),
    "L2VA": lambda ri, rc, ra: (ri, rc, ra) == (1, 0, 0),
    "REF2VA": lambda ri, rc, ra: (ri + rc + ra) >= 1,
}

SECOES_REF2VA = [  # L46-47: "REF2VA (6 secoes, nesta ordem)"
    "subject_definitions:", "summary:", "retention_analysis:",
    "detailed_description:", "overall_soundscape:", "non_diegetic_music:",
]
ROTULO_BASE = ["integrated_multimodal_description:", "overall_soundscape:", "non_diegetic_music:"]  # L33-34
RE_TIMESTAMP = re.compile(r"(\d+(?:\.\d+)?)\s*-?\s*(?:second|sec|s)\b")
RE_SHOT = re.compile(r"\[Shot\s+(\d+)\]")
RE_D_ABRE = re.compile(r"<d>")
RE_D_FECHA = re.compile(r"</d>")
RE_D_SPAN = re.compile(r"<d>(.*?)</d>", re.S)
RE_LANG = re.compile(r"^\s*\[[A-Za-z][A-Za-z ]*\]")
RE_VERBOS_FALA = re.compile(
    r"\b(says|said|sings|whispers|shouts|speaks|screams|chants|narrates|voiceover|voice-over)\b", re.I)
RE_MUSICA = re.compile(r"\b(music|melody|guitar|drums|piano|violin|orchestra|band|soundtrack)\b", re.I)

# =============================================================================
# 3. Mini-compilador GBNF (dialeto llama.cpp) — prova REAL da gramatica, sem deps.
#    Suporta: regras, |, ( ), * + ?, literais "..." (com escapes), classes [...] e
#    [^...] (com ranges e \xHH), e referencias a regras. Match de string inteira via
#    Thompson-NFA + subconjuntos. Recursao de regra => erro (fail-closed).
# =============================================================================
class GbnfError(ValueError):
    pass


class Grammar:
    def __init__(self, rules, frags, eps, trans):
        self.rules = rules           # nome -> (start, end)
        self._frags = frags
        self._eps = eps              # estado -> [estados] (arestas epsilon)
        self._trans = trans          # estado -> [(neg, ranges, alvo)]

    def match(self, texto: str) -> bool:
        s0, fim = self._frags["root"]
        estados = self._fecho({s0})
        for ch in texto:
            o, prox = ord(ch), set()
            for est in estados:
                for neg, ranges, alvo in self._trans[est]:
                    dentro = any(lo <= o <= hi for lo, hi in ranges)
                    if dentro != neg:
                        prox.add(alvo)
            if not prox:
                return False
            estados = self._fecho(prox)
        return fim in estados

    def _fecho(self, base):
        pilha, vistos = list(base), set(base)
        while pilha:
            e = pilha.pop()
            for prox in self._eps[e]:
                if prox not in vistos:
                    vistos.add(prox)
                    pilha.append(prox)
        return vistos


# "-" e o escape canonico da spec GBNF do llama.cpp para hifen literal (em classe
# de caracteres ou fora). FALTAVA aqui, e a omissao reprovava 62 schemas da casa
# no gate do harness-doctor — falso negativo do compilador, nao schema quebrado.
_ESCAPE = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'", "/": "/", "b": "\b", "f": "\f", "0": "\0", "-": "-"}
_NOME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")


def _desescapar(body, i):
    if i + 1 >= len(body):
        raise GbnfError("escape no fim da regra")
    c = body[i + 1]
    if c == "x":
        hh = body[i + 2:i + 4]
        if len(hh) != 2 or not re.fullmatch(r"[0-9a-fA-F]{2}", hh):
            raise GbnfError(f"\\x exige 2 hex: {body[i:i+6]!r}")
        return chr(int(hh, 16)), i + 4
    if c in _ESCAPE:
        return _ESCAPE[c], i + 2
    raise GbnfError(f"escape desconhecido: \\{c}")


def _tokenizar(body):
    toks, i = [], 0
    while i < len(body):
        c = body[i]
        if c.isspace():
            i += 1
        elif c == "#":
            j = body.find("\n", i)
            i = len(body) if j < 0 else j + 1
        elif c == '"':
            i += 1
            buf = []
            while True:
                if i >= len(body):
                    raise GbnfError("literal sem fechamento")
                if body[i] == '"':
                    i += 1
                    break
                if body[i] == "\\":
                    ch, i = _desescapar(body, i)
                    buf.append(ch)
                else:
                    buf.append(body[i])
                    i += 1
            toks.append(("lit", "".join(buf)))
        elif c == "[":
            i += 1
            neg = False
            if i < len(body) and body[i] == "^":
                neg, i = True, i + 1
            ranges = []
            while True:
                if i >= len(body):
                    raise GbnfError("classe sem fechamento")
                if body[i] == "]":
                    i += 1
                    break
                lo, i = _char_classe(body, i)
                if i + 1 < len(body) and body[i] == "-" and body[i + 1] != "]":
                    hi, i = _char_classe(body, i + 1)
                else:
                    hi = lo
                if ord(hi) < ord(lo):
                    raise GbnfError("range invertido na classe")
                ranges.append((ord(lo), ord(hi)))
            toks.append(("class", neg, tuple(ranges)))
        elif c in "()|*+?":
            toks.append(("sym", c))
            i += 1
        else:
            m = _NOME_RE.match(body, i)
            if not m:
                raise GbnfError(f"token invalido: {body[i:i+10]!r}")
            toks.append(("ref", m.group(0)))
            i = m.end()
    return toks


def _char_classe(body, i):
    if body[i] == "\\":
        return _desescapar(body, i)
    return body[i], i + 1


def _parse_toks(toks):
    i = 0

    def alts():
        nonlocal i
        ramos = [seq()]
        while i < len(toks) and toks[i] == ("sym", "|"):
            i += 1
            ramos.append(seq())
        return ramos if len(ramos) > 1 else ramos[0]

    def seq():
        nonlocal i
        itens = []
        while i < len(toks) and toks[i] != ("sym", "|") and toks[i] != ("sym", ")"):
            itens.append(rep())
        if not itens:
            raise GbnfError("sequencia vazia na gramatica")
        return ("seq", itens) if len(itens) > 1 else itens[0]

    def rep():
        nonlocal i
        no = atomo()
        if i < len(toks) and toks[i][0] == "sym" and toks[i][1] in "*+?":
            op = toks[i][1]
            i += 1
            return ("rep", no, op)
        return no

    def atomo():
        nonlocal i
        t = toks[i]
        if t[0] in ("lit", "ref"):
            i += 1
            return t
        if t == ("sym", "("):
            i += 1
            no = alts()
            if i >= len(toks) or toks[i] != ("sym", ")"):
                raise GbnfError("parentese sem fechamento")
            i += 1
            return no
        if t[0] == "class":
            i += 1
            return t
        raise GbnfError(f"atom inesperado: {t}")

    raiz = alts()
    if i != len(toks):
        raise GbnfError(f"sobras na regra: {toks[i:]}")
    return raiz


def compilar_grammar(texto: str) -> Grammar:
    regras, atual = {}, None
    for linha in texto.split("\n"):
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*::=", linha)
        if m:
            atual = m.group(1)
            regras[atual] = linha[m.end():]
        elif linha.strip() and atual is not None:
            regras[atual] += " " + linha
    if "root" not in regras:
        raise GbnfError("gramatica sem regra root")

    eps, trans = [], []

    def novo():
        eps.append([])
        trans.append([])
        return len(eps) - 1

    def aresta(origem, neg, ranges, alvo):
        trans[origem].append((neg, ranges, alvo))

    # Cada referencia a regra e EXPANDIDA INLINE (copias frescas do AST). Compartilhar
    # o frag entre sites e' bug: regra que casa vazio (ws: [ \t\n]*) deixa o no-final
    # alcancavel por epsilon e as arestas de continuacao de TODOS os sites se poluem
    # entre si (provado no debug: "{}" casava o root inteiro). Recursao => erro.
    asts = {}
    for nome, corpo in regras.items():
        try:
            asts[nome] = _parse_toks(_tokenizar(corpo))
        except GbnfError as e:
            raise GbnfError(f"regra {nome}: {e}") from None

    def compilar_no(no, pilha):
        if isinstance(no, list):  # alternativa (|): lista de ramos
            s, e = novo(), novo()
            for ramo in no:
                fs, fe = compilar_no(ramo, pilha)
                eps[s].append(fs)
                eps[fe].append(e)
            return s, e
        tipo = no[0]
        if tipo == "lit":
            s, e = novo(), novo()
            origem = s
            for ch in no[1]:
                alvo = novo()
                aresta(origem, False, ((ord(ch), ord(ch)),), alvo)
                origem = alvo
            eps[origem].append(e)
            return s, e
        if tipo == "class":
            s, e = novo(), novo()
            aresta(s, no[1], no[2], e)
            return s, e
        if tipo == "ref":
            nome = no[1]
            if nome not in asts:
                raise GbnfError(f"regra referenciada e inexistente: {nome}")
            if nome in pilha:
                raise GbnfError(f"recursao detectada na regra: {nome}")
            return compilar_no(asts[nome], pilha | {nome})
        if tipo == "seq":
            s, _ = novo(), novo()
            origem = s
            for filho in no[1]:
                fs, fe = compilar_no(filho, pilha)
                eps[origem].append(fs)
                origem = fe
            e = novo()
            eps[origem].append(e)
            return s, e
        if tipo == "rep":
            fs, fe = compilar_no(no[1], pilha)
            s, e = novo(), novo()
            eps[s].append(fs)
            eps[fe].append(e)
            if no[2] in "*?":
                eps[s].append(e)
            if no[2] in "*+":
                eps[e].append(fs)
            return s, e
        raise GbnfError(f"no desconhecido: {no!r}")

    raiz_s, raiz_e = compilar_no(asts["root"], frozenset({"root"}))
    return Grammar(regras, {"root": (raiz_s, raiz_e)}, eps, trans)


# =============================================================================
# 4. Validador dos 12 contratos (proxies deterministicos, fail fechado por contrato)
# =============================================================================
def _normalizar(prompt: str) -> str:
    return prompt.replace("\r\n", "\n")


def _linhas(prompt: str):
    texto = prompt[:-1] if prompt.endswith("\n") else prompt  # \n final de arquivo nao e' linha vazia
    return texto.split("\n")


def _segmentos_shots(prompt):
    """[(n, texto_do_segmento)] — segmento = do rotulo [Shot N] ate o proximo rotulo."""
    marcas = list(RE_SHOT.finditer(prompt))
    segs = []
    for k, m in enumerate(marcas):
        fim = marcas[k + 1].start() if k + 1 < len(marcas) else len(prompt)
        segs.append((int(m.group(1)), prompt[m.end():fim]))
    return segs


def _bloco(prompt, rotulo, proximos):
    i = prompt.find(rotulo)
    if i < 0:
        return None
    fim = len(prompt)
    for prox in proximos:
        j = prompt.find(prox, i + len(rotulo))
        if j >= 0:
            fim = min(fim, j)
    return prompt[i + len(rotulo):fim]


def checar_contratos(prompt, modo, duracao_s, ri, rc, ra):
    falhas, texto = [], _normalizar(prompt)
    linhas = _linhas(texto)
    segs = _segmentos_shots(texto)

    def falha(cid):
        falhas.append(cid)

    # C01 modo<->arquivos (L50; limites L60-62; <Picture>/<Subject> <= refs declarados)
    if not MODO_ARQUIVOS[modo](ri, rc, ra) \
            or not (ri <= LIMITE_IMAGENS and rc <= LIMITE_CLIPES and ra <= LIMITE_AUDIOS
                    and ri + rc + ra <= LIMITE_ARQUIVOS):
        falha(_IDS[0])
    pics = [int(n) for n in re.findall(r"<Picture\s+(\d+)>", texto)]
    subs = [int(n) for n in re.findall(r"<Subject\s+(\d+)>", texto)]
    if (pics and max(pics) > ri) or (subs and max(subs) > ri + rc):
        falha(_IDS[0])

    # C02 duracao exata (L50; limite <=15s L60-61)
    if not (0 < duracao_s <= LIMITE_DURACAO_S):
        falha(_IDS[1])

    # C03 Shot 1 sem timestamp + cortes crescentes (L50; L37)
    nums = [n for n, _ in segs]
    if not nums or nums != list(range(1, len(nums) + 1)):
        falha(_IDS[2])
    else:
        cortes = []
        for n, seg in segs:
            ts = [float(t) for t in RE_TIMESTAMP.findall(seg)]
            if n == 1 and ts:
                falha(_IDS[2])
            elif n >= 2:
                if not ts:
                    falha(_IDS[2])
                else:
                    cortes.append(ts[0])
        if any(b <= a for a, b in zip(cortes, cortes[1:])):
            falha(_IDS[2])

    # C04 acoes cabem no tempo (L50; proxy: todo timestamp <= duracao, L37)
    if any(float(t) > duracao_s for _, seg in segs for t in RE_TIMESTAMP.findall(seg)):
        falha(_IDS[3])

    # C05 consistencia (L50; proxy: todo <Subject N> citado esta definido em subject_definitions)
    definidos = set()
    bloco_sub = _bloco(texto, "subject_definitions:", SECOES_REF2VA[1:] + ROTULO_BASE[:1])
    if bloco_sub:
        definidos = {int(n) for n in re.findall(r"<Subject\s+(\d+)>", bloco_sub)}
    if set(subs) - definidos:
        falha(_IDS[4])

    # C06 falas em <d> (L50; L20-21, L43: <d>[Language] ...</d>)
    if len(RE_D_ABRE.findall(texto)) != len(RE_D_FECHA.findall(texto)):
        falha(_IDS[5])
    else:
        spans = RE_D_SPAN.findall(texto)
        if RE_VERBOS_FALA.search(texto) and not spans:
            falha(_IDS[5])
        if any(not RE_LANG.match(sp) for sp in spans):
            falha(_IDS[5])

    # C07 IDs de voz (L50; L42: IDs estaveis — proxy: par Subject->voz sem conflito)
    pares = re.findall(r"<Subject\s+(\d+)>\s*\(S(\d+)\)", texto)
    subj_para_voz, voz_para_subj = {}, {}
    for s, v in pares:
        subj_para_voz.setdefault(s, set()).add(v)
        voz_para_subj.setdefault(v, set()).add(s)
    if any(len(v) > 1 for v in subj_para_voz.values()) or any(len(s) > 1 for s in voz_para_subj.values()):
        falha(_IDS[6])
    elif RE_D_SPAN.search(texto) and not re.search(r"\(S\d+\)", texto):
        falha(_IDS[6])

    # C08 som vs musica separados (L50; L33-34: os 2 campos existem, separados)
    pos_oss, pos_ndm = texto.find("overall_soundscape:"), texto.find("non_diegetic_music:")
    if pos_oss < 0 or pos_ndm < 0:
        falha(_IDS[7])
    else:
        if modo != "REF2VA":
            pos_imd = texto.find("integrated_multimodal_description:")
            if not (0 <= pos_imd < pos_oss < pos_ndm):
                falha(_IDS[7])
        bloco_oss = _bloco(texto, "overall_soundscape:", SECOES_REF2VA[:5] + ROTULO_BASE[:1])
        valor_ndm = _bloco(texto, "non_diegetic_music:", SECOES_REF2VA[:5] + ROTULO_BASE[:2])
        if bloco_oss and valor_ndm and RE_MUSICA.search(bloco_oss) \
                and valor_ndm.strip().split("\n")[0].strip().upper() == "N/A":
            falha(_IDS[7])

    # C09 rotulos consistentes nas 6 secoes (L50; L46-47: REF2VA, nesta ordem)
    if modo == "REF2VA":
        pos = [texto.find(rot) for rot in SECOES_REF2VA]
        if any(p < 0 for p in pos) or any(b <= a for a, b in zip(pos, pos[1:])):
            falha(_IDS[8])

    # C10 ingles exceto dialogo/texto (L50; L20: fora de <d> e de aspas, so ASCII)
    fora = RE_D_SPAN.sub(" ", texto)
    fora = re.sub(r'"[^"\n]*"', " ", fora)
    if any(ord(ch) > 0x7F for ch in fora):
        falha(_IDS[9])

    # C11 um bloco, zero linhas vazias (L50; L21: linha vazia = outro video no WanGP/ComfyUI)
    if any(not l.strip() for l in linhas):
        falha(_IDS[10])

    # C12 so o prompt final (L50; L21: sem titulo, sem #, sem explicacoes)
    if any(l.lstrip().startswith("#") or "```" in l
           or l.lstrip().lower().startswith(("prompt:", "here is", "aqui está", "aqui esta", "segue o prompt"))
           for l in linhas):
        falha(_IDS[11])

    return falhas


# =============================================================================
# 5. Calculadora de custo (fórmula EVIDENCIADA, prompt-h3/SKILL.md L63-65) + hipoteses
# =============================================================================
CLAIM_CLIP = ("clip de input e cobrado mas a taxa nao esta documentada "
              "(prompt-h3 SKILL.md L64) - custo abaixo e PISO, valor real pode ser maior")
CLAIM_NEWSLETTER = (
    "newsletter-proposta-5 afirma custo US$1.97 para 15s com 3 refs; "
    "formula evidenciada (prompt-h3 SKILL.md L63-65) da 15*0.13+max(0,3-5)*0.04=US$1.95; "
    "delta +US$0.02 sem fonte documentada - hipotese registrada, NAO usada no calculo"
)


def calcular_custo(duracao_s, ri, rc, ra):
    """Retorna (custo_usd, formula_str, claims). O 1.97 da newsletter NAO fecha com
    nenhuma fórmula documentada (1.95 com 3 refs gratis; 2.07 se as 3 custassem
    $0.04) — por isso vira hipótese registrada, nunca valor de cálculo."""
    extra_img = max(0, ri - IMAGENS_GRATIS) * PRECO_USD_IMAGEM_EXTRA
    custo = round(duracao_s * PRECO_USD_POR_SEGUNDO + extra_img, 2)
    formula = "%s*0.13+%.2f=US$%.2f" % ("%g" % duracao_s, extra_img, custo)
    claims = []
    if rc > 0:
        claims.append(CLAIM_CLIP)
    if abs(duracao_s - 15.0) < 1e-9 and ri == 3 and rc == 0 and ra == 0:
        claims.append(CLAIM_NEWSLETTER)
    return custo, formula, claims


# =============================================================================
# 6. run() + CLI
# =============================================================================
def run(prompt: str, modo: str, duracao_s: float,
        refs_imagem: int = 0, refs_clip: int = 0, refs_audio: int = 0) -> dict:
    """Devolve a decisão tipada {valido, contratos_falhos, custo_estimado_usd,
    claims_sem_evidencia, motivo} — formato travado por schema.gbnf."""
    if modo not in MODO_ARQUIVOS:
        raise ValueError(f"modo desconhecido: {modo!r} (validos: {sorted(MODO_ARQUIVOS)})")
    brutos = checar_contratos(prompt, modo, float(duracao_s), refs_imagem, refs_clip, refs_audio)
    falhas = list(dict.fromkeys(brutos))  # um contrato aparece 1x mesmo com 2 gatilhos
    custo, formula, claims = calcular_custo(float(duracao_s), refs_imagem, refs_clip, refs_audio)
    if falhas:
        motivo = ("rejeitado: %d contrato(s) violado(s): %s; custo do candidato seria %s "
                  "- submit bloqueado, credito poupado (prompt-h3 SKILL.md L65)"
                  % (len(falhas), ", ".join(falhas), formula))
    else:
        motivo = ("12 contratos fechados; custo %s (prompt-h3 SKILL.md L63-65); "
                  "conferir aspect ratio e duracao ANTES do submit (L65-67) - o hub nao regenera"
                  % formula)
    return {
        "valido": not falhas,
        "contratos_falhos": falhas,
        "custo_estimado_usd": custo,
        "claims_sem_evidencia": claims,
        "motivo": motivo,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prompt-file", required=True, help="arquivo do prompt ('-' = stdin)")
    ap.add_argument("--modo", required=True, choices=sorted(MODO_ARQUIVOS))
    ap.add_argument("--duracao-s", type=float, required=True)
    ap.add_argument("--refs-imagem", type=int, default=0)
    ap.add_argument("--refs-clip", type=int, default=0)
    ap.add_argument("--refs-audio", type=int, default=0)
    args = ap.parse_args(argv)

    try:
        prompt = sys.stdin.read() if args.prompt_file == "-" \
            else Path(args.prompt_file).read_text(encoding="utf-8")
    except OSError as e:
        print(f"erro: nao consegui ler o prompt: {e}", file=sys.stderr)
        return 2

    try:
        dec = run(prompt, args.modo, args.duracao_s,
                  args.refs_imagem, args.refs_clip, args.refs_audio)
    except ValueError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2

    saida = json.dumps(dec, ensure_ascii=True)  # ASCII puro: chars do gbnf nao tem \u
    grammar = compilar_grammar((Path(__file__).parent / "schema.gbnf").read_text(encoding="utf-8"))
    if not grammar.match(saida):  # fail-closed: a saida do gate tb e' gateada
        print("erro: saida violou schema.gbnf — bug no gate, nada enviado ao consumidor",
              file=sys.stderr)
        return 3
    print(saida)
    return 0 if dec["valido"] else 1


if __name__ == "__main__":
    sys.exit(main())
