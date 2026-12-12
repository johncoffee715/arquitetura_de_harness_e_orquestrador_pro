#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""llms-harness — bundle llms.txt/llms-full.txt one-shot do harness (FORJA R7).

GAP que fecha (ranking 2026-09-30 #7, decisoes/2026-09-30-forja-ranking-do-dia.md
L35; doc-hermes-agent.md D2/DELTA 2): o indice de 100+ skills e MANUAL (R101,
tabela escrita a mao) e NAO existe bundle machine-readable one-shot para injetar
em LLM novo (onboarding R76) ou subagente fresco. O Hermes Agent gera /llms.txt +
/llms-full.txt fresh a cada deploy — padrao publicamente validado; esta skill
traz o mesmo padrao para o harness, com rebuild por sha256 (padrao glossario.py).

Contrato (4 pecas):
  1. build          — percorre skills/*/SKILL.md extraindo name + description
                      (1 linha) + categoria; gera bundle Markdown ordenado por
                      (categoria, nome) — R75: categoria > nome. DUAS variantes:
                      llms.txt (1 linha/skill) e llms-full.txt (corpos
                      concatenados). Deterministico: zero timestamps, fontes
                      ordenadas, sha256 estavel sem mudancas.
  2. build --regras — inclui cerebro com IA/regras/*.md (conta-as; 1 linha/regra
                      no curto, corpo verbatim no full).
  3. rebuild-by-sha — cache no padrao glossario.py: manifesto path->sha256 das
                      fontes; sem mudanca => cache_hit (nao re-render).
  4. selfcheck      — TESTE FACTUAL (subagente simulado? NAO — teatro nao prova
                      cobertura): bundle contem N skills (n = ls real de
                      SKILL.md) + TODAS as skills do opencode.jsonc skills-block
                      presentes + 0 duplicadas + as 5 conhecidas do gabarito.

Politica de falha EXPLICITA (R28):
  fail-closed (exit 1): cobertura != ls real, duplicadas, skill do jsonc
      ausente, conhecida ausente, jsonc ilegivel (NAO_VERIFICADO nunca passa
      cego), bundle ausente no selfcheck. NUNCA trunca o bundle para caber em
      limite — truncar e mentir por omicao: o limite e reportado como orcamento
      de injecao e o CONSUMIDOR decide (curto p/ roteamento, full p/ ingestao).
  fail-open (alerta, exit 0): frontmatter quebrado (skill entra com fallback
      honesto), excede limite de bytes, name != dirname, dir com pecas de
      quarteto mas sem SKILL.md — o bundle segue COMPLETO, observacoes no
      envelope.

Stdlib pura. A propria saida e gateada contra schema.gbnf pelo mini-compilador
Thompson-NFA IMPORTADO de h3-cost-gate (R2 recurso unico global, importlib por
arquivo — sem copia). Violacao => exit 3, nada de JSON solto.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import re
import sys
import unicodedata
from pathlib import Path

# =============================================================================
# 1. Constantes — paths canonicos R102/R101 + nomes do bundle (padrao Hermes)
# =============================================================================
BASE_CANONICA = Path("{{WORKSPACE}}")
SKILLS_DIR_CANONICO = BASE_CANONICA / "programas de apoio/opencode/config/opencode/skills"
REGRAS_DIR_CANONICO = BASE_CANONICA / "cerebro com IA/regras"
JSONC_CANONICO = BASE_CANONICA / "programas de apoio/opencode/config/opencode/opencode.jsonc"
AQUI = Path(__file__).resolve().parent

NOME_CURTO = "llms.txt"
NOME_FULL = "llms-full.txt"
NOME_MANIFESTO = "bundle-manifest.json"
VERSAO_FORMATO = 1

# Limites de injecao (bytes) — NAO truncam nada: so reportam se o bundle excede
# o orcamento do consumidor (curto = contexto de roteamento; full = ingestao).
LIMITE_CURTO_PADRAO = 262144   # 256 KiB
LIMITE_FULL_PADRAO = 4194304   # 4 MiB

# 5 skills conhecidas da casa (TESTE EXATO do ranking: grep presente no bundle).
# Fonte por linha no gabarito.json — drift-gate da casa.
CONHECIDAS_PADRAO = ("harness-doctor", "comfy-truth", "crivo-padrao",
                     "bibliotecario", "gari")

_IRRELEVANTES = ("__pycache__",)
_RE_HEADING = re.compile(r"^#\s+(.+)$", re.M)
_RE_LINHA_SKILL = re.compile(r"^- \[([^\]]+)\] ([^:\n]+): (.*)$")
_RE_LINHA_REGRA = re.compile(r"^- \[regra\] ([^:\n]+): (.*)$")
_RE_ENTRY_FULL = re.compile(r"^%%llms-harness: (skill|regra) (.+)%%$")
_BLOCOS_ESCALARES = frozenset({">", "|", ">-", "|-", ">+", "|+"})


def _conhecidas_do_gabarito() -> tuple:
    """CONHECIDAS_PADRAO pode vir do gabarito.json (drift-gate da casa)."""
    try:
        g = json.loads((AQUI / "gabarito.json").read_text(encoding="utf-8"))
        lista = tuple(g.get("conhecidas", []))
        return lista if len(lista) >= 5 else CONHECIDAS_PADRAO
    except (OSError, ValueError):
        return CONHECIDAS_PADRAO


# =============================================================================
# 2. sha256 + rebuild-by-sha (padrao glossario.py — cache por manifesto)
# =============================================================================
def sha256_arquivo(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 16), b""):
            h.update(bloco)
    return h.hexdigest()


# =============================================================================
# 3. Parser de frontmatter — cobre TODAS as formas medidas nos 160 SKILL.md:
#    plain, quoted, block scalar (>, >-, |), nested metadata.category e o
#    formato JSON legacy (awesome-llm-apps/memory-recall).
# =============================================================================
def _bloco_escalar(linhas: list[str], i: int) -> tuple[list[str], int]:
    """Consume as linhas indentadas de um block scalar (> ou |)."""
    corpo: list[str] = []
    n = len(linhas)
    while i < n:
        l = linhas[i]
        if not l.strip():
            corpo.append("")
            i += 1
            continue
        if l[:1] in (" ", "\t"):
            corpo.append(l)
            i += 1
            continue
        break
    while corpo and not corpo[-1].strip():
        corpo.pop()
    ind = min((len(l) - len(l.lstrip()) for l in corpo if l.strip()), default=0)
    return [l[ind:] if l.strip() else "" for l in corpo], i


def _valor_escalar(bruto: str) -> str:
    bruto = bruto.strip()
    if len(bruto) >= 2 and bruto[0] == bruto[-1] and bruto[0] in "\"'":
        return bruto[1:-1]
    return bruto


def parse_frontmatter(texto: str) -> dict:
    """Frontmatter YAML-minimo -> dict plano (nested vira 'pai.filho').

    Nao e um parser YAML completo E NAO FINGE SER: cobre exatamente as formas
    medidas no corpus real (plain/quoted/bloco/nested 1 nivel). SKILL.md em
    JSON (formato R84 antigo) cai no fallback json.loads. Sem frontmatter -> {}.
    """
    texto = texto.lstrip("\n")
    if texto.startswith("{"):
        try:
            d = json.loads(texto)
            if isinstance(d, dict):
                return {k: v for k, v in d.items() if isinstance(v, str)}
        except ValueError:
            pass
        return {}
    linhas = texto.splitlines()
    if not linhas or linhas[0].strip() != "---":
        return {}
    fm: dict = {}
    pai = None
    i = 1
    while i < len(linhas) and linhas[i].strip() != "---":
        linha = linhas[i]
        m = re.match(r"^([A-Za-z0-9_.-]+):\s*(.*)$", linha)
        if m and not linha[:1].isspace():
            chave, bruto = m.group(1), m.group(2).strip()
            pai = None
            if bruto in _BLOCOS_ESCALARES:
                corpo, i = _bloco_escalar(linhas, i + 1)
                fm[chave] = " ".join(corpo) if ">" in bruto else "\n".join(corpo)
                continue   # i JA aponta p/ a proxima linha (bug medido: sem
                           # o continue, o i+=1 do fundo pulava a chave seguinte)
            else:
                fm[chave] = _valor_escalar(bruto)
                if not fm[chave]:
                    pai = chave          # 'metadata:' vazio: filhos indentados
        elif pai and linha[:1].isspace():
            m2 = re.match(r"^\s+([A-Za-z0-9_.-]+):\s*(.*)$", linha)
            if m2:
                fm[f"{pai}.{m2.group(1)}"] = _valor_escalar(m2.group(2))
        i += 1
    return fm


def _linha_1(s: str) -> str:
    """Colapsa para 1 linha fisica (quebras -> espaco unico)."""
    return " ".join(s.split())


# =============================================================================
# 4. Extracao — skills (n = ls real de SKILL.md) e regras (conta-as)
# =============================================================================
def extrair_skill(dir_skill: Path) -> dict:
    """name + description(1 linha) + categoria de um dir com SKILL.md.

    Fallbacks HONESTOS (fail-open — a skill entra no bundle, o problema vira
    alerta; cobertura nunca sofre pelo frontmatter quebrado):
      nome        -> fm.name | dirname (path-resolvavel pelo consumidor)
      description -> fm.description | 1o heading # do corpo | marcador R91
      categoria   -> fm.category | fm['metadata.category'] | 'sem-categoria'
    """
    p = dir_skill / "SKILL.md"
    texto = p.read_text(encoding="utf-8", errors="replace")
    fm = parse_frontmatter(texto)
    problemas = []
    nome = _linha_1(fm.get("name", "")) or dir_skill.name
    desc = _linha_1(fm.get("description", ""))
    if not desc:
        m = _RE_HEADING.search(texto)
        desc = _linha_1(m.group(1)) if m else ""
    if not desc:
        desc = "(sem description - invisivel ao catalogo R91)"
    cat = _linha_1(str(fm.get("category") or fm.get("metadata.category") or ""))
    cat = cat or "sem-categoria"
    if not fm:
        problemas.append("sem_frontmatter (fallback: dirname + 1o heading)")
    elif not fm.get("name"):
        problemas.append("sem_name (fallback: dirname)")
    elif fm.get("name") != dir_skill.name:
        problemas.append("name_diverge_do_dir (bundle usa dirname)")
    if not fm.get("description"):
        problemas.append("sem_description (fallback: heading/marcador R91)")
    return {"nome": nome, "descricao": desc, "categoria": cat,
            "problemas": problemas, "dir": dir_skill.name,
            "path_original": p, "sha256": sha256_arquivo(p)}


def escanear_skills(skills_dir: Path) -> tuple[list[dict], list[str]]:
    """(skills ordenadas por (categoria, nome), invisiveis[]).

    skill = dir COM SKILL.md (n = ls real; a unidade do catalogo). Dirs com
    pecas de quarteto mas SEM SKILL.md sao 'invisiveis' — alerta honesto, nao
    entram no bundle (sem fonte para extrair). Dirs sem nenhuma peca
    (.pytest_cache) nem alerta: nao sao skill.
    """
    skills_dir = Path(skills_dir)
    skills, invisiveis = [], []
    if not skills_dir.is_dir():
        return skills, invisiveis
    for entrada in sorted(skills_dir.iterdir()):
        if not entrada.is_dir() or entrada.name in _IRRELEVANTES:
            continue
        if (entrada / "SKILL.md").is_file():
            skills.append(extrair_skill(entrada))
        elif any((entrada / p).is_file() for p in
                 ("gabarito.json", "mecanica.py", "schema.gbnf", "mecanica.md")):
            invisiveis.append(entrada.name)
    skills.sort(key=lambda s: (s["categoria"].casefold(), s["nome"].casefold(), s["nome"]))
    return skills, invisiveis


def extrair_regras(regras_dir: Path) -> list[dict]:
    """regras/*.md -> [{id: stem, titulo: 1o heading H1 | stem}] ordenado."""
    regras_dir = Path(regras_dir)
    if not regras_dir.is_dir():
        return []
    out = []
    for p in sorted(regras_dir.glob("*.md")):
        texto = p.read_text(encoding="utf-8", errors="replace")
        m = _RE_HEADING.search(texto)
        titulo = _linha_1(m.group(1)) if m else p.stem
        out.append({"id": p.stem, "titulo": titulo, "path": p})
    return out


# =============================================================================
# 5. Render — duas variantes, deterministico (zero timestamps, tudo ordenado)
# =============================================================================
def _cabecalho(titulo: str, curto: bool, n_regras: int | None) -> list[str]:
    linhas = [
        titulo,
        "",
        "> Bundle machine-readable one-shot do harness: TODAS as skills"
        + (" (1 linha cada)." if curto else " com corpos concatenados."),
        "> Injecao one-shot no onboarding de LLM novo (R76) e no prompt de subagentes",
        "> frescos — o consumidor responde 'quais skills cobrem X' SEM ls do filesystem.",
        "> Padrao llms.txt publicamente validado (Hermes Agent, doc-hermes-agent.md D2).",
        "> Gerado por skills/llms-harness/mecanica.py — deterministico: sha256 estavel",
        "> sem mudancas nas fontes (rebuild por manifesto, padrao glossario.py);",
        "> zero timestamps — o conteudo so muda quando as fontes mudam.",
    ]
    if n_regras is not None:
        linhas.append("> Regras do vault incluidas (R101): %d notas de cerebro com IA/regras/." % n_regras)
    linhas.append("")
    return linhas


def render_curto(skills: list[dict], regras: list[dict] | None,
                 max_desc: int = 0) -> str:
    """llms.txt — 1 linha por skill (e por regra): '[categoria] nome: desc'."""
    linhas = _cabecalho("# llms-harness — bundle one-shot do harness (llms.txt)",
                        True, None if regras is None else len(regras))
    linhas.append("## Skills (%d)" % len(skills))
    linhas.append("")
    for s in skills:
        d = s["descricao"]
        if max_desc and len(d) > max_desc:
            d = d[:max_desc].rstrip() + " [...]"
        linhas.append("- [%s] %s: %s" % (s["categoria"], s["nome"], d))
    if regras is not None:
        linhas.append("")
        linhas.append("## Regras (%d)" % len(regras))
        linhas.append("")
        for r in regras:
            linhas.append("- [regra] %s: %s" % (r["id"], r["titulo"]))
    return "\n".join(linhas) + "\n"


def render_full(skills: list[dict], regras: list[dict] | None) -> str:
    """llms-full.txt — corpos concatenados (SKILL.md verbatim + regras).

    Entradas delimitadas por '%%llms-harness: skill|regra <id>%%' — colisao
    ZERO medida no corpus (grep '^%%' em 160 SKILL.md e 89 regras = 0): o
    selfcheck conta entradas sem depender de heuristica de heading.
    """
    linhas = _cabecalho("# llms-harness — corpos one-shot do harness (llms-full.txt)",
                        False, None if regras is None else len(regras))
    linhas.append("## Skills (%d)" % len(skills))
    linhas.append("")
    for s in skills:
        corpo = s["path_original"].read_text(encoding="utf-8", errors="replace")
        linhas.append("## [%s] %s" % (s["categoria"], s["nome"]))
        linhas.append("")
        # concatenacao, NAO %-format: "%%" em format-string colapsa p/ "%"
        # (bug medido no primeiro run vermelho — marcador de parse virou %solo)
        linhas.append("%%llms-harness: skill " + s["nome"] + "%%")
        linhas.append(corpo.rstrip())
        linhas.append("%%llms-harness: fim%%")
        linhas.append("")
        linhas.append("---")
        linhas.append("")
    if regras is not None:
        linhas.append("## Regras (%d)" % len(regras))
        linhas.append("")
        for r in regras:
            corpo = r["path"].read_text(encoding="utf-8", errors="replace")
            linhas.append("## [regra] %s" % r["id"])
            linhas.append("")
            linhas.append("%%llms-harness: regra " + r["id"] + "%%")
            linhas.append(corpo.rstrip())
            linhas.append("%%llms-harness: fim%%")
            linhas.append("")
            linhas.append("---")
            linhas.append("")
    return "\n".join(linhas).rstrip() + "\n"


# =============================================================================
# 6. Parse de volta — selfcheck FACTUAL: parseia o que foi escrito, nao confia
# =============================================================================
def parsear_curto(texto: str) -> tuple[int, dict, list, int, dict]:
    """(header_skills, {nome:(cat,desc)}, duplicadas[], header_regras, {id:titulo}).

    Duplicada = 2+ linhas com o MESMO nome extraido — o dict guarda a 1a
    ocorrencia e o nome vai para duplicadas (0 duplicadas e o contrato).
    """
    secao = None
    header_skills, header_regras = -1, -1
    skills: dict = {}
    regras: dict = {}
    duplicadas: list = []
    for linha in texto.splitlines():
        m = re.match(r"^## Skills \((\d+)\)$", linha)
        if m:
            secao, header_skills = "skills", int(m.group(1))
            continue
        m = re.match(r"^## Regras \((\d+)\)$", linha)
        if m:
            secao, header_regras = "regras", int(m.group(1))
            continue
        if secao == "skills":
            m = _RE_LINHA_SKILL.match(linha)
            if m:
                if m.group(2) in skills:
                    duplicadas.append(m.group(2))
                else:
                    skills[m.group(2)] = (m.group(1), m.group(3))
        elif secao == "regras":
            m = _RE_LINHA_REGRA.match(linha)
            if m:
                regras[m.group(1)] = m.group(2)
    return header_skills, skills, duplicadas, header_regras, regras


def parsear_full(texto: str) -> tuple[int, int]:
    """(n_entries skill, n_entries regra) pelos delimitadores %%."""
    n_skills = n_regras = 0
    for linha in texto.splitlines():
        m = _RE_ENTRY_FULL.match(linha)
        if m:
            if m.group(1) == "skill":
                n_skills += 1
            else:
                n_regras += 1
    return n_skills, n_regras


# =============================================================================
# 7. opencode.jsonc — skills-block (comentarios // e /* */ fora de strings)
# =============================================================================
def _cortar_comentarios_jsonc(src: str) -> str:
    out = []
    em_string = False
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if em_string:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(src[i + 1])
                i += 2
                continue
            if c == '"':
                em_string = False
            i += 1
            continue
        if c == '"':
            em_string = True
            out.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "/":
            while i < n and src[i] != "\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "*":
            i += 2
            while i + 1 < n and not (src[i] == "*" and src[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def ler_skills_do_jsonc(caminho: Path) -> tuple[list[str], str | None]:
    """(nomes_ordenados, erro|None) do bloco 'skills' do opencode.jsonc.

    Aceita dict {nome: {...}} (formato atual, 34 entradas) ou lista
    [nome | {name|id}] — o contrato e o BLOCO, nao a forma. Ilegivel =>
    erro => fail-closed (NAO_VERIFICADO nunca passa cego).
    """
    try:
        d = json.loads(_cortar_comentarios_jsonc(
            Path(caminho).read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        return [], "jsonc_nao_parseavel: %s" % str(e)[:100]
    bloco = d.get("skills") if isinstance(d, dict) else None
    if bloco is None:
        return [], "jsonc_sem_bloco_skills (NAO_VERIFICAVEL => fail-closed)"
    if isinstance(bloco, dict):
        return sorted(str(k) for k in bloco), None
    if isinstance(bloco, list):
        nomes = []
        for item in bloco:
            if isinstance(item, str):
                nomes.append(item)
            elif isinstance(item, dict):
                nomes.append(str(item.get("name") or item.get("id") or ""))
        return sorted(n for n in nomes if n), None
    return [], "jsonc_bloco_skills_ilegivel (tipo %s)" % type(bloco).__name__


# =============================================================================
# 8. run() — build (render+cache) e selfcheck (read-only), envelope tipado
# =============================================================================
def _carregar_compilador_gbnf(skills_dir: Path):
    """Importa compilar_grammar de h3-cost-gate (R2 — recurso unico global)."""
    for raiz in (AQUI.parent, Path(skills_dir)):
        alvo = raiz / "h3-cost-gate" / "mecanica.py"
        if alvo.is_file():
            spec = importlib.util.spec_from_file_location(
                "llms_harness_dep_h3_cost_gate", alvo)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod.compilar_grammar
    return None


def _manifesto_fontes(skills: list[dict], regras: list[dict] | None) -> dict:
    fontes: dict[str, str] = {}
    for s in skills:
        fontes[str(s["path_original"])] = s["sha256"]
    if regras is not None:
        for r in regras:
            fontes[str(r["path"])] = sha256_arquivo(r["path"])
    return fontes


def _renderizar_escrever(saida_dir: Path, skills: list[dict],
                          regras: list[dict] | None, incluir_regras: bool,
                          fontes: dict, max_desc: int) -> None:
    saida_dir.mkdir(parents=True, exist_ok=True)
    (saida_dir / NOME_CURTO).write_text(
        render_curto(skills, regras, max_desc), encoding="utf-8")
    (saida_dir / NOME_FULL).write_text(
        render_full(skills, regras), encoding="utf-8")
    (saida_dir / NOME_MANIFESTO).write_text(
        json.dumps({"versao": VERSAO_FORMATO, "incluir_regras": incluir_regras,
                    "fontes": fontes},
                   ensure_ascii=False, sort_keys=True, indent=1),
        encoding="utf-8")


def _cache_valido(saida_dir: Path, fontes: dict, incluir_regras: bool) -> bool:
    man_p = saida_dir / NOME_MANIFESTO
    if not (man_p.is_file() and (saida_dir / NOME_CURTO).is_file()
            and (saida_dir / NOME_FULL).is_file()):
        return False
    try:
        man = json.loads(man_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (man.get("versao") == VERSAO_FORMATO
            and bool(man.get("incluir_regras")) == incluir_regras
            and man.get("fontes") == fontes)


def _bundle_info(saida_dir: Path, nome: str, n_skills: int, n_regras: int) -> dict:
    p = saida_dir / nome
    if not p.is_file():
        return {"path": str(p), "bytes": 0, "sha256": "",
                "skills": n_skills, "regras": n_regras}
    return {"path": str(p), "bytes": p.stat().st_size,
            "sha256": sha256_arquivo(p), "skills": n_skills, "regras": n_regras}


def run(skills_dir: Path = SKILLS_DIR_CANONICO,
        regras_dir: Path = REGRAS_DIR_CANONICO,
        jsonc: Path = JSONC_CANONICO,
        saida_dir: Path | None = None,
        incluir_regras: bool = False,
        forcar: bool = False,
        conhecidas: tuple | list | None = None,
        limite_curto: int = LIMITE_CURTO_PADRAO,
        limite_full: int = LIMITE_FULL_PADRAO,
        max_desc: int = 0,
        comando: str = "build") -> dict:
    skills_dir, regras_dir, jsonc = Path(skills_dir), Path(regras_dir), Path(jsonc)
    saida_dir = Path(saida_dir) if saida_dir is not None else AQUI
    if conhecidas is None:
        conhecidas = _conhecidas_do_gabarito()
    conhecidas = tuple(c for c in conhecidas if c)

    # -- fontes (n = ls real de SKILL.md) ------------------------------------
    skills, invisiveis = escanear_skills(skills_dir)
    regras_todas = extrair_regras(regras_dir)
    regras = regras_todas if incluir_regras else None
    regras_disponiveis = len(regras_todas)
    fontes = _manifesto_fontes(skills, regras)

    # -- selfcheck: READ-ONLY; adota o contrato do manifesto (o bundle pode
    #    ter sido construido com --regras — o selfcheck valida o que EXISTE,
    #    nao o que a flag diria); bundle ausente => fail-closed --------------
    curto_p, full_p = saida_dir / NOME_CURTO, saida_dir / NOME_FULL
    if comando != "build":
        try:
            _man = json.loads((saida_dir / NOME_MANIFESTO).read_text(encoding="utf-8"))
            incluir_regras = bool(_man.get("incluir_regras"))
        except (OSError, ValueError):
            incluir_regras = False   # sem manifesto: regras ficam NAO-EXIGIDAS
        fontes = _manifesto_fontes(skills, regras_todas if incluir_regras else None)
        regras = regras_todas if incluir_regras else None
        if not (curto_p.is_file() and full_p.is_file()):
            return _envelope(
                comando=comando, veredito="FAIL", rebuild=False,
                cache_hit=_cache_valido(saida_dir, fontes, incluir_regras),
                skills_total=len(skills), skills_bundle=0,
                regras_disponiveis=regras_disponiveis, regras_bundle=0,
                duplicadas=[], jsonc_total=0, jsonc_faltantes=[],
                conhecidas_faltantes=[], dentro_curto=False, dentro_full=False,
                sem_frontmatter=[], alertas=[],
                motivo="FAIL: bundle ausente em %s — selfcheck exige build previo "
                       "(R29 evidencia fresca)" % saida_dir,
                curto=_bundle_info(saida_dir, NOME_CURTO, 0, 0),
                full=_bundle_info(saida_dir, NOME_FULL, 0, 0))

    # -- build: cache por sha, senao render ----------------------------------
    rebuild = False
    cache_hit = _cache_valido(saida_dir, fontes, incluir_regras)
    if comando == "build" and (forcar or not cache_hit):
        _renderizar_escrever(saida_dir, skills, regras, incluir_regras,
                             fontes, max_desc)
        rebuild = True

    # -- selfcheck FACTUAL: parseia o que foi escrito -------------------------
    for _tentativa in (1, 2):   # 2a via so quando o cache esta podre (build)
        texto_curto = curto_p.read_text(encoding="utf-8", errors="replace")
        texto_full = full_p.read_text(encoding="utf-8", errors="replace")
        h_n, s_dict, dup, h_r, r_dict = parsear_curto(texto_curto)
        f_s, f_r = parsear_full(texto_full)
        estrutural = (h_n != len(s_dict) or len(s_dict) != len(skills)
                      or f_s != len(skills))
        if (comando == "build" and cache_hit and not rebuild and estrutural):
            # cache podre (bundle apagado/tamperado): re-render UMA vez
            _renderizar_escrever(saida_dir, skills, regras, incluir_regras,
                                 fontes, max_desc)
            rebuild = True
            continue
        break

    # -- checks fail-closed (a cobertura e o contrato) ------------------------
    falhas: list[str] = []
    if h_n != len(s_dict):
        falhas.append("header_curto (%d) != linhas de skill (%d)" % (h_n, len(s_dict)))
    if len(s_dict) != len(skills):
        falhas.append("curto cobre %d/%d skills (n = ls real de SKILL.md)"
                      % (len(s_dict), len(skills)))
    if f_s != len(skills):
        falhas.append("full cobre %d/%d skills" % (f_s, len(skills)))
    if dup:
        falhas.append("duplicadas: %s" % ", ".join(sorted(set(dup))))
    if incluir_regras:
        if h_r != len(r_dict) or len(r_dict) != regras_disponiveis:
            falhas.append("curto cobre %d/%d regras" % (len(r_dict), regras_disponiveis))
        if f_r != regras_disponiveis:
            falhas.append("full cobre %d/%d regras" % (f_r, regras_disponiveis))

    jsonc_nomes, jsonc_erro = ler_skills_do_jsonc(jsonc)
    if jsonc_erro:
        falhas.append(jsonc_erro)
        jsonc_faltantes = []
    else:
        jsonc_faltantes = [n for n in jsonc_nomes if n not in s_dict]
        if jsonc_faltantes:
            falhas.append("opencode.jsonc skills-block: %d/%d ausentes do bundle"
                          % (len(jsonc_faltantes), len(jsonc_nomes)))
    conhecidas_faltantes = [c for c in conhecidas if c not in s_dict]
    if conhecidas_faltantes:
        falhas.append("conhecidas ausentes: %s" % ", ".join(conhecidas_faltantes))

    # -- alertas fail-open (observacao, NUNCA abaixa a cobertura) -------------
    sem_frontmatter = [s["nome"] for s in skills if s["problemas"]]
    alertas = ["%s: %s" % (s["nome"], "; ".join(s["problemas"]))
               for s in skills if s["problemas"]]
    alertas += ["dir '%s' tem pecas de quarteto mas SEM SKILL.md — invisivel "
                "ao bundle e ao catalogo (R91)" % inv for inv in invisiveis]
    bytes_curto = curto_p.stat().st_size if curto_p.is_file() else 0
    bytes_full = full_p.stat().st_size if full_p.is_file() else 0
    dentro_curto, dentro_full = bytes_curto <= limite_curto, bytes_full <= limite_full
    if not dentro_curto:
        alertas.append("llms.txt excede limite de injecao: %d > %d bytes — NAO "
                       "truncado (mentir por omissao e pior que ficar grande); "
                       "consumidor decide (R28)" % (bytes_curto, limite_curto))
    if not dentro_full:
        alertas.append("llms-full.txt excede limite de injecao: %d > %d bytes — "
                       "NAO truncado; consumidor decide (R28)" % (bytes_full, limite_full))

    veredito = "FAIL" if falhas else ("OK_COM_ALERTAS" if alertas else "OK")
    regras_str = ("%d/%d regras" % (len(r_dict), regras_disponiveis)) \
        if incluir_regras else "0 regras (sem --regras)"
    if falhas:
        motivo = ("FAIL: %s — bundle rejeitado (fail-closed R28); detalhes em "
                  "duplicadas/jsonc_faltantes/conhecidas_faltantes" % "; ".join(falhas))
    elif alertas:
        motivo = ("OK_COM_ALERTAS: cobertura 100%% (%d/%d skills ls-real + %s + "
                  "%d/%d jsonc + conhecidas %d/%d) com %d alerta(s) de observacao "
                  "(fail-open — bundle COMPLETO, consumidor le os alertas)"
                  % (len(s_dict), len(skills), regras_str,
                     len(jsonc_nomes) - len(jsonc_faltantes), len(jsonc_nomes),
                     len(conhecidas) - len(conhecidas_faltantes), len(conhecidas),
                     len(alertas)))
    else:
        motivo = ("OK: bundle deterministico cobre %d/%d skills ls-real + %s + "
                  "%d/%d do jsonc skills-block + conhecidas %d/%d; sha256 estavel "
                  "por rebuild (padrao glossario.py) — pronto p/ injecao one-shot "
                  "(R76/R101)" % (len(s_dict), len(skills), regras_str,
                                  len(jsonc_nomes), len(jsonc_nomes),
                                  len(conhecidas), len(conhecidas)))

    return _envelope(
        comando=comando, veredito=veredito, rebuild=rebuild, cache_hit=cache_hit,
        skills_total=len(skills), skills_bundle=len(s_dict),
        regras_disponiveis=regras_disponiveis,
        regras_bundle=len(r_dict) if incluir_regras else 0,
        duplicadas=sorted(set(dup)), jsonc_total=len(jsonc_nomes),
        jsonc_faltantes=jsonc_faltantes,
        conhecidas_faltantes=conhecidas_faltantes,
        dentro_curto=dentro_curto, dentro_full=dentro_full,
        sem_frontmatter=sem_frontmatter, alertas=alertas, motivo=motivo,
        curto=_bundle_info(saida_dir, NOME_CURTO, len(s_dict),
                           len(r_dict) if incluir_regras else 0),
        full=_bundle_info(saida_dir, NOME_FULL, f_s,
                          f_r if incluir_regras else 0))


def _envelope(*, comando, veredito, rebuild, cache_hit, skills_total,
              skills_bundle, regras_disponiveis, regras_bundle, duplicadas,
              jsonc_total, jsonc_faltantes, conhecidas_faltantes,
              dentro_curto, dentro_full, sem_frontmatter, alertas, motivo,
              curto, full):
    """Monta o envelope NA ORDEM do schema.gbnf (gate fail-closed no CLI)."""
    return {
        "comando": comando,
        "veredito": veredito,
        "rebuild": rebuild,
        "cache_hit": cache_hit,
        "bundles": {"curto": curto, "full": full},
        "skills_total": skills_total,
        "skills_bundle": skills_bundle,
        "regras_disponiveis": regras_disponiveis,
        "regras_bundle": regras_bundle,
        "duplicadas": duplicadas,
        "jsonc_total": jsonc_total,
        "jsonc_faltantes": jsonc_faltantes,
        "conhecidas_faltantes": conhecidas_faltantes,
        "dentro_limite": {"curto": dentro_curto, "full": dentro_full},
        "sem_frontmatter": sem_frontmatter,
        "alertas": alertas,
        "motivo": motivo,
    }


# =============================================================================
# 10. query — ponte BM25 -> context-selector (R95 onboarding)
#     O bundle llms.txt E o corpus; o context-selector consome por contrato
#     (searchable_text = nome + categoria + descricao; SEM vector DB, SEM LLM).
#     BM25 puro stdlib (k1=1.5, b=0.75 — valores da especificacao da ponte;
#     o context-selector documenta k1=0.9/b=0.4 p/ o proprio catalogo de tools,
#     aqui o corpus e 1-linha/skill e a calibracao da ponte manda).
# =============================================================================
K1_QUERY = 1.5
B_QUERY = 0.75

# Stopwords minimas pt/en hardcoded (tokens funcionais que poluem o rank;
# lista FECHADA e visivel — drift = diff neste frozenset, nunca threshold).
STOPWORDS_QUERY = frozenset(
    "a o e de do da em um uma para com por que se os as ao nos nas no na dos "
    "das este esta isso entre sobre muito sem sob sua seu elas eles num numa "
    "pelo pela como mais ou ser ter foi sao e-o the an and or of to in for "
    "with on is are as by from at be it this that these those vs".split())


def dobrar_ascii(s: str) -> str:
    """NFKD + drop nao-ascii: 'orçamento' -> 'orcamento' (recall > pureza)."""
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")


def tokenizar_busca(s: str) -> list[str]:
    """minusculo + split nao-alnum + stopwords (ordem preservada, com repeticao)."""
    return [t for t in re.findall(r"[a-z0-9]+", dobrar_ascii(s.lower()))
            if t not in STOPWORDS_QUERY]


def carregar_corpus_llms(curto_path: Path) -> list[dict]:
    """llms.txt -> [{nome, categoria, descricao, linha}] (SO skills; regras fora).

    Linha de regra ('- [regra] ...') casa _RE_LINHA_SKILL com cat='regra' —
    filtrada aqui: o top da query e SKILLS, nunca regras (contrato da ponte).
    """
    docs = []
    for linha in Path(curto_path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = _RE_LINHA_SKILL.match(linha)
        if m and m.group(1) != "regra":
            docs.append({"nome": m.group(2), "categoria": m.group(1),
                         "descricao": m.group(3), "linha": linha})
    return docs


def bm25_pontuar(docs_tokens: list[list[str]], qterms: list[str],
                 k1: float = K1_QUERY, b: float = B_QUERY) -> list[float]:
    """BM25 Robertson-Zarate stdlib: IDF log((N-df+0.5)/(df+0.5)+1)."""
    n = len(docs_tokens)
    if not n or not qterms:
        return [0.0] * n
    df: dict[str, int] = {}
    for toks in docs_tokens:
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    media_dl = sum(len(t) for t in docs_tokens) / n
    out = []
    for toks in docs_tokens:
        tf: dict[str, int] = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        dl = len(toks)
        s = 0.0
        for q in qterms:
            f = tf.get(q, 0)
            if not f:
                continue
            idf = math.log((n - df[q] + 0.5) / (df[q] + 0.5) + 1)
            denom = f + k1 * (1 - b + b * dl / media_dl) if media_dl else f + k1
            s += idf * (f * (k1 + 1) / denom)
        out.append(s)
    return out


def run_query(saida_dir: Path = AQUI, texto: str = "",
              top_n: int = 5) -> dict:
    """query BM25 sobre o llms.txt EXISTENTE (nunca re-renderiza aqui).

    llms.txt ausente => KeyError('sem_bundle') — o CLI traduz p/ exit 3
    'rode build antes' (fail-closed: query sem corpus e chute, nunca passa).
    Rebuild entre queries pode RE-ORDENAR o top — normal BOM (corpus mudou).
    """
    curto_p = Path(saida_dir) / NOME_CURTO
    if not curto_p.is_file():
        raise KeyError("sem_bundle: %s ausente — rode build antes (fail-closed)"
                       % curto_p)
    docs = carregar_corpus_llms(curto_p)
    qterms = tokenizar_busca(texto)
    toks_docs = [tokenizar_busca("%s %s %s" % (d["nome"], d["categoria"], d["descricao"]))
                 for d in docs]
    scores = bm25_pontuar(toks_docs, qterms)
    ordem = sorted(range(len(docs)), key=lambda i: (-scores[i], docs[i]["nome"]))
    top = [{"nome": docs[i]["nome"], "score": round(scores[i], 4),
            "linha": docs[i]["linha"]}
           for i in ordem[:max(1, top_n)] if scores[i] > 0]
    return {"comando": "query",
            "veredito": "ok" if top else "vazio",
            "query": texto,
            "top": top}


# =============================================================================
# 11. CLI — stdout = 1 JSON gateado contra schema.gbnf (R2/R85)
#     exit 0=OK/OK_COM_ALERTAS/ok/vazio, 1=FAIL, 2=uso,
#     3=schema/compilador/sem-bundle (fail-closed)
# =============================================================================
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="llms-harness: bundle llms.txt/llms-full.txt one-shot do "
                    "harness (skills + regras, rebuild por sha256, selfcheck factual)")
    ap.add_argument("--skills-dir", default=str(SKILLS_DIR_CANONICO),
                    help="dir de skills (default: canonico R102)")
    ap.add_argument("--regras-dir", default=str(REGRAS_DIR_CANONICO),
                    help="dir de regras R101 (default: cerebro com IA/regras)")
    ap.add_argument("--jsonc", default=str(JSONC_CANONICO),
                    help="opencode.jsonc com o skills-block (default: canonico)")
    ap.add_argument("--saida-dir", default=None,
                    help="dir dos bundles + manifesto (default: dir da skill)")
    ap.add_argument("--conhecidas", default=None,
                    help="lista 'a,b,c' p/ o grep de conhecidas (default: gabarito)")
    sub = ap.add_subparsers(dest="comando")
    b = sub.add_parser("build", help="gera/reusa os bundles + selfcheck factual")
    b.add_argument("--regras", action="store_true",
                   help="inclui cerebro com IA/regras/*.md (conta-as)")
    b.add_argument("--forcar", action="store_true",
                   help="ignora o cache e re-renderiza (prova de determinismo)")
    b.add_argument("--limite-curto", type=int, default=LIMITE_CURTO_PADRAO)
    b.add_argument("--limite-full", type=int, default=LIMITE_FULL_PADRAO)
    b.add_argument("--max-desc", type=int, default=0,
                   help="trunca description em N chars (default: inteira, 1 linha)")
    sub.add_parser("selfcheck", help="valida bundles EXISTENTES (read-only)")
    q = sub.add_parser("query", help="BM25 sobre o llms.txt (ponte context-selector R95)")
    q.add_argument("texto", nargs="?", default="",
                   help="texto da consulta (subcomando query; sem flag --q)")
    q.add_argument("--top", type=int, default=5,
                   help="quantos skills no top (default: 5)")
    q.add_argument("--saida-dir", default=argparse.SUPPRESS,
                   help="dir onde esta o llms.txt (default: dir da skill; "
                        "SUPPRESS p/ nao clobberar o --saida-dir global)")
    args = ap.parse_args(argv)

    skills_dir = Path(args.skills_dir)
    if not skills_dir.is_dir():
        print("erro: skills-dir nao existe: %s" % skills_dir, file=sys.stderr)
        return 2
    conhecidas = (tuple(c.strip() for c in args.conhecidas.split(",") if c.strip())
                  if args.conhecidas else None)
    if (args.comando or "build") == "query":
        saida_q = Path(args.saida_dir) if args.saida_dir else AQUI
        try:
            dec = run_query(saida_dir=saida_q, texto=args.texto, top_n=args.top)
        except KeyError as e:
            print("erro: %s" % e, file=sys.stderr)
            return 3
        saida = json.dumps(dec, ensure_ascii=True)
        compilador = _carregar_compilador_gbnf(skills_dir)
        if compilador is None:
            print("erro: compilador GBNF (h3-cost-gate) indisponivel — saida NAO "
                  "gateada, nada enviado ao consumidor (fail-closed)", file=sys.stderr)
            return 3
        try:
            grammar = compilador((AQUI / "schema.gbnf").read_text(encoding="utf-8"))
        except Exception as e:                                      # noqa: BLE001
            print("erro: schema.gbnf nao compilavel (%s) — bug na skill" % e,
                  file=sys.stderr)
            return 3
        if not grammar.match(saida):
            print("erro: envelope violou schema.gbnf — bug na skill, nada de JSON "
                  "solto (fail-closed)", file=sys.stderr)
            return 3
        print(saida)
        return 0
    kw = {}
    if args.comando in (None, "build"):
        kw = {"incluir_regras": getattr(args, "regras", False),
              "forcar": getattr(args, "forcar", False),
              "limite_curto": getattr(args, "limite_curto", LIMITE_CURTO_PADRAO),
              "limite_full": getattr(args, "limite_full", LIMITE_FULL_PADRAO),
              "max_desc": getattr(args, "max_desc", 0)}

    dec = run(skills_dir=skills_dir, regras_dir=Path(args.regras_dir),
              jsonc=Path(args.jsonc),
              saida_dir=Path(args.saida_dir) if args.saida_dir else None,
              conhecidas=conhecidas, comando=args.comando or "build", **kw)

    saida = json.dumps(dec, ensure_ascii=True)   # ASCII: gbnf da casa nao tem \u
    compilador = _carregar_compilador_gbnf(skills_dir)
    if compilador is None:
        print("erro: compilador GBNF (h3-cost-gate) indisponivel — saida NAO "
              "gateada, nada enviado ao consumidor (fail-closed)", file=sys.stderr)
        return 3
    try:
        grammar = compilador((AQUI / "schema.gbnf").read_text(encoding="utf-8"))
    except Exception as e:                                          # noqa: BLE001
        print("erro: schema.gbnf nao compilavel (%s) — bug na skill" % e,
              file=sys.stderr)
        return 3
    if not grammar.match(saida):
        print("erro: envelope violou schema.gbnf — bug na skill, nada de JSON "
              "solto (fail-closed)", file=sys.stderr)
        return 3
    print(saida)
    return 0 if dec["veredito"] in ("OK", "OK_COM_ALERTAS", "ok", "vazio") else 1


if __name__ == "__main__":
    sys.exit(main())
