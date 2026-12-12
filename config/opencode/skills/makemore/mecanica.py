#!/usr/bin/env python3
"""makemore — gerador deterministico de nomes por modelo bigrama caracter-level.

Helenizado de karpathy/makemore (MIT, Andrej Karpathy — github.com/karpathy/makemore):
a essencia do "one hackable file" (README do repo) reduzida ao nucleo zero-dependencia
da casa: stdlib pura, zero rede em runtime, zero LLM no veredito. O bigrama do original
e uma cadeia de Markov ordem-1 sobre caracteres com sentinela '.' marcando inicio E fim
de palavra — modelo = tabela de contagens de transicao; geracao = caminho '.' -> '.' no
grafo; qualidade = log-loss medio por bigrama (a metrica que unifica bigrama -> MLP ->
RNN -> LSTM -> GRU -> Transformer na serie "Neural Networks: Zero to Hero" do autor).

Diferencas conscientes vs original (refutacao pre-execucao R88 — ver SKILL.md):
- DETERMINISMO: random.Random(seed) + CDF inteiro + bisect (o original usa
  random.choices SEM seed; medido: 2 runs divergem — inaceitavel p/ fixtures da casa).
- REDE: zero em runtime (o original faz urlopen a cada execucao; aqui corpus local).
- GUARD anti-loop adaptativo: max(64, 2*maior_palavra) por nome + teto de tentativas
  (o original e um `while True` nu).
- INEDITOS por default: o proposito do makemore e "make MORE" — nomes que JAH existem
  no corpus sao descartados (--aceitar-existentes desliga).
- SAIDA tipada: 1 linha JSON auto-gateada contra schema.gbnf pelo mini-compilador
  IMPORTADO de h3-cost-gate (R2 — recurso unico global, nunca duplicado).

Uso:
  python3 mecanica.py gerar --n 12 --seed 42 [--corpus PATH] [--aceitar-existentes]
  python3 mecanica.py stats  [--corpus PATH]
  python3 mecanica.py smoke

Codigos de saida (fail-closed, nada de JSON solto sem prova):
  0 ok | 1 failed (geracao incompleta ou smoke falho) | 2 input invalido (stderr)
  3 saida violou schema.gbnf (bug no gate) | 4 compilador GBNF indisponivel (drift).
"""

import argparse
import bisect
import importlib.util
import json
import math
import os
import random
import sys

SENTINELA = "."  # marca inicio E fim de palavra — reservada do protocolo (R88)

_AQUI = os.path.dirname(os.path.realpath(__file__))
_ROOT = os.path.dirname(_AQUI)  # .../config/opencode/skills
ASSET_DEFAULT = os.path.join(_AQUI, "assets", "nomes-en-1000.txt")
GBNF_COMPILER_PATH = os.path.join(_ROOT, "h3-cost-gate", "mecanica.py")
SCHEMA_PATH = os.path.join(_AQUI, "schema.gbnf")


# ─────────────────────────── Corpus e modelo ───────────────────────────

def carregar_corpus(path):
    """Uma palavra por linha (formato names.txt). Fail-closed: arquivo ilegivel,
    zero palavras validas OU palavra contendo a sentinela reservada '.' =>
    ValueError nomeando o problema (o CLI converte em exit 2)."""
    try:
        with open(path, encoding="utf-8") as f:
            linhas = f.read().splitlines()
    except OSError as e:
        raise ValueError("corpus ilegivel: %s (%s)" % (path, e))
    palavras = [l.strip() for l in linhas if l.strip()]
    if not palavras:
        raise ValueError("corpus sem palavras validas: %s" % path)
    for p in palavras:
        if SENTINELA in p:
            raise ValueError("palavra contem a sentinela reservada %r: %r"
                             % (SENTINELA, p[:40]))
    return palavras


def treinar(palavras):
    """Cadeia de Markov ordem-1 com contagens MLE por estado. A ordenacao dos
    destinos por caractere (sorted) FIXA a ordem do CDF — mesmo corpus + mesma
    seed => mesmos nomes, sempre (rebuild 2x = byte-idempotente)."""
    contagens = {}
    total_bigramas = 0
    for w in palavras:
        chs = [SENTINELA] + list(w) + [SENTINELA]
        for ch1, ch2 in zip(chs, chs[1:]):
            destinos = contagens.setdefault(ch1, {})
            destinos[ch2] = destinos.get(ch2, 0) + 1
            total_bigramas += 1
    estados = {}
    bigramas_unicos = 0
    soma_logloss = 0.0
    for ch1, destinos in contagens.items():
        total = sum(destinos.values())
        itens = sorted(destinos.items())
        chars = [c for c, _ in itens]
        cdf, acc = [], 0
        for _, c in itens:
            acc += c
            cdf.append(acc)
        estados[ch1] = (chars, cdf, total)
        bigramas_unicos += len(itens)
        for ch2, c in itens:
            soma_logloss += c * -math.log2(c / total)
    return {
        "estados": estados,
        "palavras": len(palavras),
        "bigramas_unicos": bigramas_unicos,
        "bigramas_totais": total_bigramas,
        "log_loss_bits": soma_logloss / total_bigramas,
    }


def _amostrar(estado, rng):
    """Amostragem por CDF INTEIRO + bisect: randrange(total) -> faixa do CDF.
    Zero floats no caminho de amostragem (o original flutua pesos em
    random.choices — menos auditavel e fragil entre versoes)."""
    chars, cdf, total = estado
    return chars[bisect.bisect_right(cdf, rng.randrange(total))]


def gerar_nome(modelo, rng, guard):
    """Caminho '.' -> '.' no grafo de bigramas. Retorna None se estourar o guard
    (cadeia sem fim em corpus degenerado) — quem chama descarta e re-amostra."""
    out = []
    ch = SENTINELA
    while True:
        ch = _amostrar(modelo["estados"][ch], rng)
        if ch == SENTINELA:
            return "".join(out)
        out.append(ch)
        if len(out) >= guard:
            return None


# ─────────────────────────── Subcomandos ───────────────────────────

def _saida(cmd, corpus, seed, n, modelo, nomes, checks=None, motivo=""):
    return {
        "exit_status": "ok",
        "cmd": cmd,
        "corpus": corpus,
        "seed": seed,
        "n": n,
        "palavras": modelo["palavras"],
        "bigramas_unicos": modelo["bigramas_unicos"],
        "log_loss_bits": round(modelo["log_loss_bits"], 6),
        "nomes": nomes,
        "checks": checks if checks is not None else [],
        "motivo": motivo,
    }


def cmd_gerar(args):
    corpus_path = args.corpus or ASSET_DEFAULT
    palavras = carregar_corpus(corpus_path)
    modelo = treinar(palavras)
    guard = max(64, 2 * max(len(w) for w in palavras))
    min_len = max(3, min(len(w) for w in palavras) // 2)
    rng = random.Random(args.seed)
    if args.aceitar_existentes:
        vistos = None
    else:
        vistos = {w.casefold() for w in palavras}
    nomes = []
    tentativas = 0
    max_tentativas = 20 * args.n + 64
    while len(nomes) < args.n and tentativas < max_tentativas:
        tentativas += 1
        nome = gerar_nome(modelo, rng, guard)
        if not nome:
            continue
        # bigram puro degenera em saidas de 1-2 chars (medido 17/10: 3/12 no
        # corpus EN-1000 seed 42): '.' compete com todas as letras na 1a e ultima
        # posicao. O filtro de IGUALDADE ao corpus nao pega esse caso — precisa
        # de plausibilidade de comprimento, aplicada aqui (nao em gerar_nome,
        # que nao conhece o corpus).
        if len(nome) < min_len:
            continue
        cf = nome.casefold()
        if vistos is not None and cf in vistos:
            continue
        nomes.append(nome)
        if vistos is not None:
            vistos.add(cf)  # lote sem duplicatas mesmo sem --aceitar-existentes
    saida = _saida("gerar", corpus_path, args.seed, args.n, modelo, nomes)
    if len(nomes) < args.n:
        saida["exit_status"] = "failed"
        saida["motivo"] = ("corpus esgotado: %d/%d nomes ineditos em %d tentativas "
                           "(use --aceitar-existentes ou um corpus maior)"
                           % (len(nomes), args.n, tentativas))
    return saida


def cmd_stats(args):
    corpus_path = args.corpus or ASSET_DEFAULT
    palavras = carregar_corpus(corpus_path)
    modelo = treinar(palavras)
    return _saida("stats", corpus_path, 0, 0, modelo, [])


def cmd_smoke(_args):
    """4 selfs (self-check/self-test/self-verify/self-gate) em FIXTURE /tmp —
    skills reais jamais tocadas. Fixture sintetica deterministica (conteudo
    fixo, idempotente) alimenta todos os checks."""
    fixture_dir = "/tmp/opencode/makemore-smoke"
    os.makedirs(fixture_dir, exist_ok=True)
    fixture = os.path.join(fixture_dir, "corpus-fixture.txt")
    with open(fixture, "w", encoding="utf-8") as f:
        f.write("\n".join(["ana", "anna", "annabel", "abel", "bela", "bla",
                           "nena", "lena", "lana", "nel"]) + "\n")
    checks = []
    palavras = carregar_corpus(fixture)
    modelo = treinar(palavras)
    guard = max(64, 2 * max(len(w) for w in palavras))

    # self-check + self-test: determinismo (mesma seed => mesmo lote, byte a byte)
    r1 = [gerar_nome(modelo, random.Random(42), guard) for _ in range(16)]
    r2 = [gerar_nome(modelo, random.Random(42), guard) for _ in range(16)]
    checks.append("determinismo=" + ("ok" if r1 == r2
                                     else "FALHO: 2 runs seed 42 divergem"))

    # self-test: nomes so contem caracteres do alfabeto do corpus
    vocab = set("".join(palavras))
    ok_vocab = all(set(nm) <= vocab for nm in r1 if nm)
    checks.append("vocabulario=" + ("ok" if ok_vocab
                                   else "FALHO: nome fora do alfabeto do corpus"))

    # self-test: fail-closed de corpus inexistente
    try:
        carregar_corpus(os.path.join(fixture_dir, "nao-existe.txt"))
        checks.append("fail_closed=FALHO: corpus inexistente nao rejeitado")
    except ValueError:
        checks.append("fail_closed=ok")

    # self-verify: rebuild 2x do modelo => identico (idempotencia estrutural)
    modelo2 = treinar(palavras)
    ok_rb = (modelo["estados"] == modelo2["estados"]
             and modelo["log_loss_bits"] == modelo2["log_loss_bits"]
             and modelo["bigramas_unicos"] == modelo2["bigramas_unicos"])
    checks.append("rebuild_deterministico=" + ("ok" if ok_rb else "FALHO"))

    saida = _saida("smoke", fixture, 42, 0, modelo, [], checks)
    falhas = [c for c in checks if "FALHO" in c]
    if falhas:
        saida["exit_status"] = "failed"
        saida["motivo"] = "smoke falhou: " + "; ".join(falhas)
    else:
        saida["motivo"] = "4 selfs ok em fixture /tmp (skills reais intactas)"
    # self-gate acontece no main(): esta saida tambem e auto-gateada pelo GBNF
    return saida


# ─────────────────────────── CLI self-gated ───────────────────────────

def _importar_gbnf():
    """IMPORTA o mini-compilador GBNF de h3-cost-gate (R2/R8 — recurso unico
    global, padrao Forja #5; nunca duplicado). Fail-closed com simbolo NOMEADO:
    modulo ausente/quebrado OU `compilar_grammar` renomeado (drift da fonte)
    => None + motivo em `_importar_gbnf.motivo`; o CLI devolve exit 4 SEM
    imprimir JSON — sem prova nao ha saida ungada."""
    cache = getattr(_importar_gbnf, "_cache", None)
    if cache is not None:
        return cache
    _importar_gbnf.motivo = ""
    try:
        spec = importlib.util.spec_from_file_location(
            "gbnf_compiler_casa", GBNF_COMPILER_PATH)
        if not spec or not spec.loader:
            _importar_gbnf.motivo = ("h3-cost-gate/mecanica.py sem spec/loader "
                                     "(arquivo movido?)")
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if not hasattr(mod, "compilar_grammar"):   # drift-gate de simbolo
            _importar_gbnf.motivo = ("simbolo `compilar_grammar` ausente em "
                                      "h3-cost-gate/mecanica.py (renomeado?)")
            return None
    except Exception as e:                          # noqa: BLE001
        _importar_gbnf.motivo = ("h3-cost-gate/mecanica.py quebrou ao carregar: "
                                 + type(e).__name__)
        return None
    _importar_gbnf._cache = mod
    return mod


def _san(valor):
    """Numeros serializaveis sem notacao exponencial (o `number` do GBNF nao
    casa 1e-05); floats sao arredondados a 6 decimais e inteiros-float viram
    int — mesmo padrao _sanitizar/_san_num das Forjas #5/#8 da casa."""
    if isinstance(valor, dict):
        return {str(k): _san(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_san(v) for v in valor]
    if isinstance(valor, float):
        if valor != valor or valor in (float("inf"), float("-inf")):
            return 0
        valor = round(valor, 6)
        if valor == int(valor):
            return int(valor)
    return valor


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0]
        if __doc__ else "makemore — gerador de nomes bigrama",
        prog="makemore")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_gerar = sub.add_parser(
        "gerar", help="gera N nomes ineditos com seed deterministica")
    p_gerar.add_argument("--n", type=int, default=10,
                         help="quantos nomes (1..1000, default 10)")
    p_gerar.add_argument("--seed", type=int, default=42,
                         help="semente do PRNG (default 42; negativa vale)")
    p_gerar.add_argument("--corpus",
                         help="arquivo 1-palavra-por-linha (default: asset "
                              "nomes-en-1000.txt embutido)")
    p_gerar.add_argument("--aceitar-existentes", action="store_true",
                         help="desliga o filtro de nomes que jah existem no "
                              "corpus (comportamento do original)")

    p_stats = sub.add_parser(
        "stats", help="modelo do corpus: palavras, bigramas, log-loss (treino)")
    p_stats.add_argument("--corpus",
                         help="arquivo do corpus (default: asset embutido)")

    sub.add_parser(
        "smoke", help="self-teste dos 4 selfs em fixture /tmp (nao toca "
                      "skills reais)")

    args = ap.parse_args(argv)

    n = getattr(args, "n", 0)
    if getattr(args, "cmd", None) == "gerar" and not (1 <= n <= 1000):
        print("erro: --n deve estar em 1..1000", file=sys.stderr)
        return 2

    try:
        if args.cmd == "gerar":
            out = cmd_gerar(args)
        elif args.cmd == "stats":
            out = cmd_stats(args)
        else:
            out = cmd_smoke(args)
    except ValueError as e:
        print("erro: %s" % e, file=sys.stderr)
        return 2

    saida = json.dumps(_san(out), ensure_ascii=False, separators=(",", ":"))

    gbnf = _importar_gbnf()
    if gbnf is None:
        print("AVISO: compilador GBNF (h3-cost-gate) indisponivel — %s; "
              "fail-closed: sem saida ungada" % getattr(_importar_gbnf, "motivo",
                                                        ""),
              file=sys.stderr)
        return 4
    try:
        with open(SCHEMA_PATH, encoding="utf-8") as f:
            grammar = gbnf.compilar_grammar(f.read())
    except Exception as e:                           # noqa: BLE001
        print("erro: schema.gbnf nao compila no mini-compilador da casa: %s"
              % type(e).__name__, file=sys.stderr)
        return 3
    if not grammar.match(saida):  # self-gate fail-closed (padrao Forja #5)
        print("erro: saida violou schema.gbnf — bug no gate, nada enviado ao "
              "consumidor", file=sys.stderr)
        return 3
    print(saida)
    return 0 if out["exit_status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
