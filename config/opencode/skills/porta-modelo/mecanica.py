#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""porta-modelo - 4 gates fail-closed de integridade de onboarding (FORJA R6, 2026-09-30).

GAP que fecha (decisoes/2026-09-30-forja-ranking-do-dia.md #6): a porta cobria
formato -> paths -> smoke -> grade -> baseline -> promocao, mas NAO validava:
  (1) familia tokenizer + chat_template sobrevivendo ao conversor (manifest-diff);
  (2) pin EXATO de dependencia para modelo com custom code;
  (3) par (clip_name, unet) catalogado antes do render;
  (4) upscale_models + OpenModelDB no estagio Paths.

Fontes (dados + citacoes vivem em gabarito.json - cada gate carrega a sua):
  - gm-vWGhX3aeFcg DELTA 3    -> conversor descarta tokenizer/chat_template (3 modos crescentes)
  - b4-_TqziCObVAk DELTA 3    -> pin Transformers 4.57.1 exato; versao nova quebra custom code
  - b3-5qnaVPrfqd4 D7         -> pe_* silencioso x KSampler tardio (2 modalidades sem gate)
  - doc-comfy-upscale-lora D5 -> pasta upscale_models + OpenModelDB ausentes do estagio Paths

Stdlib pura, self-contained (R2: nada importado de skill vizinha; PROIBIDO config
compartilhada - catalogo de pares e familia de manifest sao recursos DESTA skill).
Fail-closed em 3 camadas: gabarito/gramatica ilegiveis => exit 2; saida que viola
schema.gbnf => exit 3 (nada de JSON solto no consumidor); veredito vermelho => exit 1.

Uso:
  mecanica.py check-manifest --fonte DIR --output DIR   # gate 1, ANTES do estagio 3 (smoke)
  mecanica.py check-pin --baseline F [--ambiente F]     # gate 2, estagio 6 (baseline)
  mecanica.py check-pairing --clip NOME --unet NOME     # gate 3, pre-render/pre-submit
  mecanica.py check-paths [--skill-md F]                # gate 4, drift-gate do estagio Paths
  mecanica.py self-test                                  # fixtures reais em /tmp/opencode
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

VERDES = {"PASS", "VERIFICADO"}

# =============================================================================
# 1. Mini-compilador GBNF (dialeto llama.cpp) - prova REAL da gramatica, sem deps.
#    Copia local do padrao da casa (h3-cost-gate/thrash-guard usam o mesmo dialeto;
#    skill nao importa codigo de skill vizinha - R2). Suporta: regras, |, ( ), * + ?,
#    literais "..." (com escapes), classes [...] e [^...] (ranges e \xHH), referencias
#    a regras. Match de string inteira via Thompson-NFA + subconjuntos. Recursao => erro.
# =============================================================================
class GbnfError(ValueError):
    pass


class Grammar:
    def __init__(self, rules, frags, eps, trans):
        self.rules = rules           # nome -> corpo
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


_ESCAPE = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'", "/": "/", "b": "\b", "f": "\f", "0": "\0"}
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

    # Cada referencia a regra e EXPANDIDA INLINE (copias frescas do AST): regra que
    # casa vazio (ws) deixa o no-final alcancavel por epsilon e as arestas dos
    # sites se poluem entre si. Recursao => erro (fail-closed).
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
# 2. Os 4 gates - decisao tipada {gate, veredito, itens, motivo, fonte}
# =============================================================================
def _dec(gate, veredito, itens, motivo, fonte):
    return {"gate": gate, "veredito": veredito, "itens": itens, "motivo": motivo,
            "fonte": fonte}


def gate_manifest(fonte_dir: Path, output_dir: Path, gab: dict) -> dict:
    """GATE 1 - manifest-diff do conversor (fonte: gm-vWGhX3aeFcg DELTA 3, FreeToken).

    O ft-checkpoint NAO copiou chat_template.jinja e a familia tokenizer - os 5
    arquivos foram resgatados NA MAO do repo HF. Sem o gate a falha sobe em 3 modos
    CRESCENTES: (1) erro duro 'tokenizer.chat_template is not set'; (2) 'prompt must
    contain at least one token' com a familia incompleta; (3) gibberish silencioso.
    Por isso o gate dispara ANTES do estagio 3 (smoke), nomeando cada faltoso."""
    cfg = gab["manifest_diff"]
    fonte_files = {p.name for p in fonte_dir.iterdir() if p.is_file()}
    out_files = {p.name for p in output_dir.iterdir() if p.is_file()}
    itens = []
    # regra dura: chat_template verificavel no output (arquivo OU embutido)
    ct_ok = bool(set(cfg["chat_template_equivalentes"]) & out_files)
    if not ct_ok and "tokenizer_config.json" in out_files:
        try:
            tc = json.loads((output_dir / "tokenizer_config.json").read_text(encoding="utf-8"))
            ct_ok = isinstance(tc, dict) and bool(tc.get("chat_template"))
        except (OSError, ValueError):
            ct_ok = False  # fail-closed: ilegivel = ausente
    if not ct_ok:
        itens.append(cfg["chat_template_nome_canonico"])
    # nucleo incondicional da familia tokenizer
    for f in cfg["familia_obrigatoria_output"]:
        if f not in out_files:
            itens.append(f)
    for grupo in cfg["familia_tokenizer_alternativas"]:
        if not (set(grupo) & out_files):
            itens.append("|".join(grupo))
    # diff: familia condicional presente na fonte e descartada no output
    for f in cfg["familia_condicional_fonte"]:
        if f in fonte_files and f not in out_files:
            itens.append(f)
    if not itens:
        return _dec("manifest_diff", "PASS", [],
                   "manifest fechado: chat_template verificavel (arquivo ou embutido em "
                   "tokenizer_config.json) + familia tokenizer completa; conversao liberada "
                   "para o estagio 3 (smoke tiny)",
                   cfg["_fonte"])
    modos = " | ".join(cfg["modos_de_falha"])
    return _dec("manifest_diff", "FAIL", sorted(dict.fromkeys(itens)),
                ("conversor descartou artefato(s) do manifest ANTES do smoke: %s - sem o "
                 "gate a falha sobe em 3 modos crescentes: %s" % (", ".join(sorted(dict.fromkeys(itens))), modos)),
                cfg["_fonte"])


_PIN_EXATO = re.compile(r"[0-9A-Za-z][0-9A-Za-z._+-]*")
_PIN_VAGO = re.compile(r"[<>=^~*~\s]|==")


def gate_pin(baseline: dict, ambiente: dict | None, gab: dict) -> dict:
    """GATE 2 - pin de dependencia exato (fonte: b4-_TqziCObVAk DELTA 3, TeleOCR).

    'Use Transformers version 4.57.1. The newest version breaks the model's custom
    code.' Modelo HF com custom code e refem do pin; quebra por upgrade de lib e
    SILENCIOSA - capturada no baseline (estagio 6), nunca no suporte. Versao nova
    do ambiente != pin => RE_PROVA_OBRIGATORIA (estagios 3+5 re-rodam)."""
    cfg = gab["pin_dependencia"]
    custom = bool(baseline.get("custom_code"))
    pins = {str(k): str(v) for k, v in (baseline.get("pins") or {}).items()}
    if custom and not pins:
        return _dec("pin_dependencia", "FAIL", ["pins"],
                    "baseline sem pin exato: modelo com custom_code=true e refem do pin "
                    "(Transformers 4.57.1 EXATO - 'The newest version breaks the model's "
                    "custom code'); registrar pins={lib: versao exata} no estagio 6",
                    cfg["_fonte"])
    vago = ["%s: pin vago '%s' - pin EXATO exigido (sem >=, ^, ~, *, espacos)"
            % (k, v) for k, v in sorted(pins.items())
            if not _PIN_EXATO.fullmatch(v) or _PIN_VAGO.search(v)]
    diverg = []
    if ambiente is not None:
        for chave, valor in sorted(pins.items()):
            if chave not in ambiente:
                diverg.append("%s: ambiente nao reporta a versao - verificacao impossivel "
                              "(fail-closed)" % chave)
            elif str(ambiente[chave]) != valor:
                diverg.append("%s: pin %s != ambiente %s" % (chave, valor, ambiente[chave]))
    if vago:
        return _dec("pin_dependencia", "FAIL", vago,
                    "pin nao-exato no baseline: constraint vaga nao e pin - upgrade de lib "
                    "e quebra silenciosa do custom code (TeleOCR, Transformers 4.57.1)",
                    cfg["_fonte"])
    if diverg:
        return _dec("pin_dependencia", "RE_PROVA_OBRIGATORIA", diverg,
                    "versao do ambiente divergiu do pin do baseline: re-prova obrigatoria - "
                    "estagios 3 (smoke tiny) e 5 (grade visual) re-rodam antes de QUALQUER "
                    "render real; a versao mais nova quebra o custom code do modelo",
                    cfg["_fonte"])
    if not custom and not pins:
        return _dec("pin_dependencia", "PASS", [],
                    "modelo sem custom code - pin nao exigido (gate aplicavel a "
                    "trust_remote_code/custom code)", cfg["_fonte"])
    return _dec("pin_dependencia", "PASS", [],
                "pin exato registrado no baseline e ambiente confere - quebra silenciosa "
                "por upgrade de lib e capturada aqui, nunca no suporte", cfg["_fonte"])


def _casa(padrao: str, nome: str) -> bool:
    """Substring casefold SEM normalizar -/_ (regra do gabarito): candidato da
    fitragem com dashes NAO herda o veredito do par validado com underscores."""
    return padrao.casefold() in nome.casefold()


def gate_pairing(clip: str, unet: str, gab: dict) -> dict:
    """GATE 3 - pairing (clip_name, unet) pre-render (fonte: b3-5qnaVPrfqd4 D7).

    Duas modalidades de falha SEM gate: SILENCIOSA (pe_* = prompt enhancer no
    CLIPLoader => ruido RGB puro SEM erro nenhum; qwen-image-2.1 L71-74) x TARDIA
    (encoder de tamanho errado carrega, grafo sobe e explode SO no KSampler -
    render inteiro perdido; 8B no Z-Image). Par fora do catalogo =>
    NAO_VERIFICADO => recusa pre-render, padrao boot_sem_args_canonicos."""
    cfg = gab["pairing_clip_unet"]
    par = "clip='%s' x unet='%s'" % (clip, unet)
    for ved in cfg["pares_vedados"]:
        if _casa(ved["clip_padrao"], clip) and _casa(ved["unet_padrao"], unet):
            return _dec("pairing_clip_unet", "VEDADO", [par],
                        ("par VEDADO, modalidade %s: %s - recusa pre-render; usar o encoder "
                         "catalogado no gabarito.json" % (ved["modalidade"], ved["fonte"])),
                        cfg["_fonte"])
    for con in cfg["pares_conhecidos"]:
        if _casa(con["clip_padrao"], clip) and _casa(con["unet_padrao"], unet):
            return _dec("pairing_clip_unet", "VERIFICADO", [par],
                        ("par catalogado (%s): %s - liberado para o submit"
                         % (con["status"], con["fonte"])),
                        cfg["_fonte"])
    return _dec("pairing_clip_unet", "NAO_VERIFICADO", [par],
                ("par NAO catalogado (nem conhecido nem vedado) => recusa pre-render "
                 "fail-closed (padrao boot_sem_args_canonicos), nomeando: %s; catalogar no "
                 "estagio 7 (promocao) com evidencia de render, ou trocar por par "
                 "catalogado - as 2 modalidades que o gate previne: pe_* silencioso (ruido "
                 "RGB sem erro) x KSampler tardio (explode so no sampling, render perdido)"
                 % par),
                cfg["_fonte"])


def gate_paths(skill_md_text: str, gab: dict) -> dict:
    """GATE 4 - estagio Paths lista upscale_models + OpenModelDB (fonte:
    doc-comfy-upscale-lora DELTA 5, doc oficial ComfyUI tutorials/basic/upscale).

    Drift-gate do doc: a pasta upscale_models ja mapeada no extra_model_paths.yaml
    estava VAZIA porque o estagio Paths nunca a listou. Se a linha sumir da skill,
    este gate dispara de novo."""
    cfg = gab["paths_upscale"]
    itens = []
    if cfg["pasta"] not in skill_md_text:
        itens.append("%s ausente do estagio Paths" % cfg["pasta"])
    if "openmodeldb" not in skill_md_text.casefold():
        itens.append("OpenModelDB ausente do estagio Paths")
    if itens:
        return _dec("paths_upscale", "FAIL", itens,
                    ("estagio Paths incompleto: o doc oficial manda salvar modelos de "
                     "upscale (%s) em ComfyUI/models/upscale_models baixados do OpenModelDB "
                     "(openmodeldb.info) - sem a linha, a pasta mapeada fica vazia e nenhum "
                     "modelo de upscale entra" % cfg["formato"]),
                    cfg["_fonte"])
    return _dec("paths_upscale", "PASS", [],
                ("estagio Paths lista upscale_models + OpenModelDB (fonte canonica nova, "
                 "nao e HF nem CivitAI; %s; fator de magnificacao = metadado de escolha)"
                 % cfg["formato"]),
                cfg["_fonte"])


# =============================================================================
# 3. Emissao fail-closed (self-check contra schema.gbnf) + CLI
# =============================================================================
def _emitir(dec: dict, grammar: Grammar) -> int:
    saida = json.dumps(dec, ensure_ascii=True)  # ASCII puro: chars do gbnf nao tem \u
    if not grammar.match(saida):  # fail-closed: a saida do gate tb e' gateada
        print("erro: saida violou schema.gbnf - bug no gate, nada enviado ao consumidor",
              file=sys.stderr)
        return 3
    print(saida)
    return 0 if dec["veredito"] in VERDES else 1


def _carregar_quarteto(raiz: Path):
    """Gabarito + gramatica sao pernas do quarteto (R85/R91): ilegiveis => exit 2."""
    try:
        gab = json.loads((raiz / "gabarito.json").read_text(encoding="utf-8"))
        grammar = compilar_grammar((raiz / "schema.gbnf").read_text(encoding="utf-8"))
    except (OSError, ValueError, GbnfError) as e:
        print("erro: quarteto incompleto (gabarito.json/schema.gbnf ilegiveis): %s" % e,
              file=sys.stderr)
        sys.exit(2)
    return gab, grammar


def cmd_manifest(args, gab, grammar) -> int:
    fonte, output = Path(args.fonte), Path(args.output)
    if not fonte.is_dir() or not output.is_dir():
        print("erro: --fonte e --output precisam ser diretorios existentes", file=sys.stderr)
        return 2
    return _emitir(gate_manifest(fonte, output, gab), grammar)


def cmd_pin(args, gab, grammar) -> int:
    try:
        baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        ambiente = json.loads(Path(args.ambiente).read_text(encoding="utf-8")) \
            if args.ambiente else None
    except (OSError, ValueError) as e:
        print("erro: nao consegui ler baseline/ambiente: %s" % e, file=sys.stderr)
        return 2
    return _emitir(gate_pin(baseline, ambiente, gab), grammar)


def cmd_pairing(args, gab, grammar) -> int:
    return _emitir(gate_pairing(args.clip, args.unet, gab), grammar)


def cmd_paths(args, gab, grammar) -> int:
    try:
        texto = Path(args.skill_md).read_text(encoding="utf-8")
    except OSError as e:
        print("erro: nao consegui ler o SKILL.md: %s" % e, file=sys.stderr)
        return 2
    return _emitir(gate_paths(texto, gab), grammar)


# =============================================================================
# 4. self-test - fixtures reais em /tmp/opencode (TDD: cada gate com caso
#    vermelho nomeando + caso verde; toda decisao passa pelo grammar.match)
# =============================================================================
BASE_FIX = Path("/tmp/opencode/porta-modelo-gates")


def _fixtures(base: Path):
    base.mkdir(parents=True, exist_ok=True)
    fonte = base / "fonte"
    fonte.mkdir(exist_ok=True)
    arquivos_fonte = {
        "config.json": '{"arch": "demo"}',
        "tokenizer.json": '{"vocab": {}}',
        "vocab.json": '{}',
        # layout moderno: chat_template mora em arquivo PROPRIO, nao embutido
        "tokenizer_config.json": '{"model_max_length": 32768}',
        "chat_template.jinja": "{% for m in messages %}{{ m.content }}{% endfor %}",
    }
    for nome, corpo in arquivos_fonte.items():
        (fonte / nome).write_text(corpo, encoding="utf-8")
    integro = base / "output_integro"
    integro.mkdir(exist_ok=True)
    for nome, corpo in arquivos_fonte.items():
        (integro / nome).write_text(corpo, encoding="utf-8")
    capado = base / "output_capado"
    capado.mkdir(exist_ok=True)
    for nome in ["config.json", "tokenizer.json", "vocab.json", "tokenizer_config.json"]:
        (capado / nome).write_text(arquivos_fonte[nome], encoding="utf-8")
    # sem chat_template.jinja E tokenizer_config.json sem campo chat_template
    embutido = base / "output_embutido"
    embutido.mkdir(exist_ok=True)
    for nome in ["config.json", "tokenizer.json", "vocab.json"]:
        (embutido / nome).write_text(arquivos_fonte[nome], encoding="utf-8")
    (embutido / "tokenizer_config.json").write_text(
        '{"model_max_length": 32768, "chat_template": "{% for m in messages %}"}',
        encoding="utf-8")
    return fonte, integro, capado, embutido


def cmd_self_test(_, gab, grammar) -> int:
    shutil.rmtree(BASE_FIX, ignore_errors=True)
    fonte, integro, capado, embutido = _fixtures(BASE_FIX)
    baseline_pin = {"modelo": "teleocr-1.2b-demo", "custom_code": True,
                    "pins": {"transformers": "4.57.1"}}
    casos = [
        # (nome, decisao, veredito esperado, substring que PROVA o nomeio)
        ("manifest_capado_FAIL_nomeando",
         gate_manifest(fonte, capado, gab), "FAIL", "chat_template.jinja"),
        ("manifest_integro_PASS",
         gate_manifest(fonte, integro, gab), "PASS", None),
        ("manifest_embutido_PASS_por_equivalencia",
         gate_manifest(fonte, embutido, gab), "PASS", None),
        ("pin_divergente_RE_PROVA_nomeando",
         gate_pin(baseline_pin, {"transformers": "4.58.0"}, gab),
         "RE_PROVA_OBRIGATORIA", "transformers"),
        ("pin_integro_PASS",
         gate_pin(baseline_pin, {"transformers": "4.57.1"}, gab), "PASS", None),
        ("pin_vago_FAIL",
         gate_pin({"custom_code": True, "pins": {"transformers": ">=4.57"}}, None, gab),
         "FAIL", "transformers"),
        ("pin_ausente_FAIL_custom_code",
         gate_pin({"custom_code": True}, None, gab), "FAIL", "pins"),
        ("par_estranho_NAO_VERIFICADO_recusa_nomeando",
         gate_pairing("clip_gpt2_base.safetensors", "z_image_turbo_bf16.safetensors", gab),
         "NAO_VERIFICADO", "clip_gpt2_base.safetensors"),
        ("par_vedado_tardio",
         gate_pairing("qwen3vl_8b_bf16.safetensors", "z_image_turbo_bf16.safetensors", gab),
         "VEDADO", "TARDIO"),
        ("par_vedado_silencioso",
         gate_pairing("qwen3.5_9b_qwen_image_2.1_pe_bf16.safetensors",
                      "qwen_image_2.1_bf16.safetensors", gab),
         "VEDADO", "SILENCIOSO"),
        ("par_conhecido_VERIFICADO",
         gate_pairing("qwen3vl_4b_fp8_scaled.safetensors",
                      "qwen_image_2.1_bf16.safetensors", gab),
         "VERIFICADO", None),
        ("paths_emenda_PASS",
         gate_paths((Path(__file__).parent / "SKILL.md").read_text(encoding="utf-8"), gab),
         "PASS", None),
    ]
    quebrados = []
    for nome, dec, esperado, prova in casos:
        saida = json.dumps(dec, ensure_ascii=True)
        ok = dec["veredito"] == esperado and grammar.match(saida)
        if ok and prova:
            ok = any(prova in it for it in dec["itens"]) or prova in dec["motivo"]
        print("[%s] %s: %s" % ("OK  " if ok else "ERRO", nome, saida))
        if not ok:
            quebrados.append(nome)
    resumo = ("self-test: %d/%d casos OK (fixtures em %s; vermelhos disparam nomeando, "
              "verdes fecham)" % (len(casos) - len(quebrados), len(casos), BASE_FIX))
    print(resumo if not quebrados else "self-test QUEBROU: %s" % ", ".join(quebrados))
    return 0 if not quebrados else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="porta-modelo - gates de integridade (forja R6)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("check-manifest",
                       help="gate 1: manifest-diff do conversor, ANTES do smoke")
    m.add_argument("--fonte", required=True, help="dir do manifest-fonte (repo HF)")
    m.add_argument("--output", required=True, help="dir da conversao/download")
    p = sub.add_parser("check-pin",
                       help="gate 2: pin exato de dependencia no baseline")
    p.add_argument("--baseline", required=True, help="baseline.json do estagio 6")
    p.add_argument("--ambiente", help="env.json com as versoes ATUAIS")
    pa = sub.add_parser("check-pairing",
                        help="gate 3: par (clip_name, unet) pre-render")
    pa.add_argument("--clip", required=True, help="clip_name do CLIPLoader")
    pa.add_argument("--unet", required=True, help="unet_name do loader")
    pt = sub.add_parser("check-paths", help="gate 4: estagio Paths lista upscale_models+OpenModelDB")
    pt.add_argument("--skill-md", default=str(Path(__file__).parent / "SKILL.md"))
    sub.add_parser("self-test", help="fixtures + vereditos esperados (TDD)")
    args = ap.parse_args(argv)
    gab, grammar = _carregar_quarteto(Path(__file__).parent)
    return {"check-manifest": cmd_manifest, "check-pin": cmd_pin,
            "check-pairing": cmd_pairing, "check-paths": cmd_paths,
            "self-test": cmd_self_test}[args.cmd](args, gab, grammar)


if __name__ == "__main__":
    sys.exit(main())
