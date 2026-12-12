#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ponte-delta-skill — motor determinístico delta-recorrente → skill (FORJA fecha delta 3).

GAP (cerebro com IA/aprendizados/2026-09-30_doc-hermes-agent.md, DELTA 3):
a casa faz experiência → delta → prosa, mas NÃO tem o mecanismo
"delta-recorrente → skill". O Hermes resolve com gatilhos de criação de skill +
linter "lessons, not logs" + write_approval; este motor traz a PONTE que o
Hermes não tem: detector de recorrência determinístico sobre a fila
pending_review/ (R90) + aprendizados/ recentes.

Subcomandos (stdlib pura — ZERO dependência, ZERO LLM no veredito):
  varrer    — varre as fontes, normaliza títulos, agrupa por assinatura,
              conta recorrências e emite os candidatos a skill (limiar 2).
  propor    — gera a proposal folder + template (PROPOSTA.md + proposta.json)
              em pending_review/ponte-delta/<slug>/ — NUNCA escreve em skills/.
  aplicar   — DUMMY: delega a humano/hefesto-forja (exige write_approval já
              anexado em proposta.json; nenhum byte é gravado em skills/).
  smoke     — auto-teste com fixture em /tmp (2 entradas de título normalizado
              idêntico ⇒ exatamente 1 candidato + proposal gerada).

Normalização do título (aceite do packet): regex remove data-padrão
YYYY-MM-DD → pontuação vira espaço → lower → colapsa espaços.
Distância ("≤ 3x dist sem"): distância SIMÉTRICA de tokens normalizados
(len(a ^ b)) ≤ DIST_MAX=3, com sobreposição mínima de 1 token (sem isso,
dois títulos de 1 token distintos casariam por acidente: {"a"} vs {"b"} = 2).

Saída: 1 linha JSON na stdout, validada PRIMEIRO por validador stdlib estrito
e DEPOIS contra schema.gbnf (compilador importado de h3-cost-gate, R2);
violação => exit 3, nada solto. Exit: 0 ok · 1 smoke/assert falhou ·
2 uso/fonte ausente/assinatura não encontrada/gate pendente · 3 violação do
próprio schema.gbnf (ou compilador R2 indisponível — fail-closed).
"""
import argparse
import datetime
import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
VAULT = Path("{{WORKSPACE}}/cerebro com IA")
PENDING_DEFAULT = VAULT / "pending_review"
APREND_DEFAULT = VAULT / "aprendizados"
PROPOSTAS_DEFAULT = PENDING_DEFAULT / "ponte-delta"
SCHEMA_GBNF = BASE / "schema.gbnf"
GBNF_COMPILADOR = BASE.parent / "h3-cost-gate" / "mecanica.py"  # R2: único global

# ── constantes do contrato ───────────────────────────────────────────────────
COMANDOS = ("varrer", "propor", "aplicar", "smoke")
LIMIAR_DEFAULT = 2      # recurrence-threshold=2 (Hermes — gatilho 4 nosso)
DIAS_DEFAULT = 60       # janela de "aprendizados recentes"
DIST_MAX = 3            # "≤ 3x dist sem" → distância simétrica de tokens ≤ 3
SOBREP_MIN = 1          # sobreposição mínima de 1 token (anti-falso-positivo)
TAM_CORPO_MAX = 24000   # linter oversized-body (Hermes: SKILL.md > ~24k chars)
REFS_MAX = 60           # linter references-sprawl (Hermes: >60 arquivos)
INCIDENTE_MIN = 3       # linter incident-log-shape (Hermes: PR#/issue# no corpo)
CRONICA_MIN = 5         # linter crônica: ≥5 datas YYYY-MM-DD no corpo = diário
CAMPOS_TOP = ("comando", "ok", "limiar", "total_analisados", "candidatos")
CAMPOS_OPT = ("fontes", "proposta_path", "motivo", "linter", "detalhes")
CAMPOS_CAND = ("assinatura", "ocorrencias", "titulos", "paths")

RE_DATA = r"\d{4}-\d{2}-\d{2}"
RE_DATA_NOME = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})")
RE_INCIDENTE = re.compile(r"(?i)\b(?:PR|pull\s*request|issue|commit|merge)\s*#?\d+|#\d{3,}")
RE_REF_ARQ = re.compile(r"[\w./\-]+\.(?:md|py|json|jsonl|ts|tsx|js|sh|yaml|yml|toml)")
RE_GATILHO = re.compile(r"(?i)gatilho|trigger|quando|procedimento|checklist|fluxo\s+de\s+trabalho|workflow")


class SaidaInvalida(ValueError):
    """Violação do próprio contrato (fail-closed → exit 3, nada impresso)."""


# ── normalização e distância (entrada determinística, sem LLM) ──────────────

def normalizar(titulo: str) -> str:
    """data-padrão YYYY-MM-DD → pontuação → lower → colapsa espaços."""
    s = re.sub(RE_DATA, " ", str(titulo))   # 1. remove data-padrão
    s = re.sub(r"[\W_]+", " ", s, flags=re.UNICODE)  # 2. pontuação (e _) vira espaço
    s = s.lower()                           # 3. lower
    return " ".join(s.split())              # colapsa espaços


def tokens(norm: str) -> frozenset:
    return frozenset(norm.split())


def distancia(a: frozenset, b: frozenset) -> int:
    """Distância simétrica de conjuntos de tokens normalizados ("dist sem")."""
    return len(a ^ b)


def casam(ta: frozenset, tb: frozenset) -> bool:
    """≤ DIST_MAX de distância E ≥ SOBREP_MIN de sobreposição (não-vazios)."""
    if not ta or not tb:
        return False
    if len(ta & tb) < SOBREP_MIN:
        return False
    return distancia(ta, tb) <= DIST_MAX


# ── leitura das fontes (pending_review = fila R90; aprendizados = recentes) ──

def _frontmatter(texto: str) -> dict:
    fm = {}
    linhas = texto.splitlines()
    if not linhas or linhas[0].strip() != "---":
        return fm
    for ln in linhas[1:]:
        if ln.strip() == "---":
            break
        m = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", ln)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return fm


def extrair_titulo(path: Path, texto: str) -> str:
    fm = _frontmatter(texto)
    if fm.get("titulo"):
        return fm["titulo"]
    if fm.get("assunto"):
        return fm["assunto"]
    for ln in texto.splitlines():
        if ln.startswith("# "):
            return ln[2:].strip()
    return path.stem


def extrair_data(path: Path, texto: str, fm: dict):
    m = re.match(rf"^{RE_DATA}$", fm.get("data", ""))
    if m:
        return m.group(0)
    m = RE_DATA_NOME.search(path.name)
    if m:
        return m.group(1)
    return datetime.datetime.fromtimestamp(path.stat().st_mtime).date().isoformat()


def carregar_registros(dir_path: Path, fonte: str, dias=None):
    """-> list[dict] {path, titulo, norm, tokens, data, fonte}. Só *.md de topo."""
    regs = []
    if not dir_path.is_dir():
        return regs
    hoje = datetime.date.today()
    for path in sorted(dir_path.glob("*.md")):
        try:
            texto = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fm = _frontmatter(texto)
        data = extrair_data(path, texto, fm)
        if dias is not None and fonte == "aprendizados":  # janela só nos recentes
            try:
                d = datetime.date.fromisoformat(data)
                if (hoje - d).days > dias:
                    continue
            except ValueError:
                pass  # data ilegível → inclui (fail-open na leitura, não na contagem)
        titulo = extrair_titulo(path, texto)
        norm = normalizar(titulo)
        regs.append({"path": str(path), "titulo": titulo, "norm": norm,
                     "tokens": tokens(norm), "data": data, "fonte": fonte})
    return regs


# ── agrupamento single-link (union-find determinístico) ──────────────────────

def agrupar(registros):
    """Clusters por ligação simples; devolve clusters ordenados e determinísticos."""
    pai = list(range(len(registros)))

    def achar(i):
        while pai[i] != i:
            pai[i] = pai[pai[i]]
            i = pai[i]
        return i

    for i in range(len(registros)):
        for j in range(i + 1, len(registros)):
            if casam(registros[i]["tokens"], registros[j]["tokens"]):
                ri, rj = achar(i), achar(j)
                if ri != rj:
                    pai[max(ri, rj)] = min(ri, rj)
    grupos = {}
    for i, r in enumerate(registros):
        grupos.setdefault(achar(i), []).append(r)
    clusters = list(grupos.values())
    clusters.sort(key=lambda g: (-len(g), assinatura_de(g)))
    return clusters


def assinatura_de(cluster) -> str:
    """Norm mais frequente (empate → lexicográfica) — determinística."""
    cont = {}
    for r in cluster:
        cont[r["norm"]] = cont.get(r["norm"], 0) + 1
    return sorted(cont.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def candidato_de(cluster, limiar):
    """Cluster → dict candidato (só se tamanho ≥ limiar)."""
    if len(cluster) < limiar:
        return None
    ordenado = sorted(cluster, key=lambda r: r["path"])
    return {"assinatura": assinatura_de(cluster),
            "ocorrencias": len(ordenado),
            "titulos": [r["titulo"] for r in ordenado],
            "paths": [r["path"] for r in ordenado]}


def varredura(pending: Path, aprend: Path, limiar: int, dias: int):
    regs = carregar_registros(pending, "pending_review")
    regs += carregar_registros(aprend, "aprendizados", dias=dias)
    cands = [c for c in (candidato_de(g, limiar) for g in agrupar(regs)) if c]
    fontes = [{"nome": "pending_review", "arquivos": len(carregar_registros(pending, "pending_review"))},
              {"nome": "aprendizados", "arquivos": len(carregar_registros(aprend, "aprendizados", dias=dias))}]
    return regs, cands, fontes


# ── linter "lessons, not logs" (advisory — avisa, nunca bloqueia) ────────────

def linter(corpo: str) -> list:
    """Códigos advisory fixos (ordem determinística). Never-block (Hermes)."""
    codigos = []
    if len(RE_INCIDENTE.findall(corpo)) >= INCIDENTE_MIN:
        codigos.append("incident_log_shape")      # narrativa de incidente/PR#, não lição
    if len(set(RE_REF_ARQ.findall(corpo))) > REFS_MAX:
        codigos.append("references_sprawl")       # >60 referências de arquivo
    if len(corpo) > TAM_CORPO_MAX:
        codigos.append("corpo_grande")            # SKILL.md proposto > ~24k chars
    if not RE_GATILHO.search(corpo):
        codigos.append("sem_gatilho_operacional") # shape operacional exige gatilho
    if len(re.findall(RE_DATA, corpo)) >= CRONICA_MIN:
        codigos.append("cronica_com_datas")       # diário/crônica, não regra
    return codigos


def corpo_da_matéria(paths) -> str:
    pedacos = []
    for p in paths:
        try:
            txt = Path(p).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        partes = txt.split("---")
        # descarta frontmatter (1º bloco se o arquivo começar com ---)
        corpo = partes[2] if len(partes) >= 3 and not partes[0].strip() else txt
        pedacos.append(corpo)
    return "\n".join(pedacos)


# ── barreira GBNF (compilador importado de h3-cost-gate, R2) ─────────────────

def carregar_grammar():
    """-> Grammar | None. None = compilador R2 indisponível (fail-closed no emitir)."""
    try:
        spec = importlib.util.spec_from_file_location("pds_gbnf_compilador", GBNF_COMPILADOR)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.compilar_grammar(SCHEMA_GBNF.read_text(encoding="utf-8"))
    except Exception:
        return None


def validar_std(obj) -> "tuple[bool, str]":
    """Validador stdlib estrito (espelho da gramática). Motivo nomeia a violação."""
    if not isinstance(obj, dict):
        return False, "saida_nao_e_objeto"
    chaves = list(obj.keys())
    if tuple(chaves[:5]) != CAMPOS_TOP:
        return False, f"ordem_campos_obrigatorios:{chaves[:5]}"
    extras = chaves[5:]
    if len(set(extras)) != len(extras):
        return False, "campo_opcional_duplicado"
    for c in extras:
        if c not in CAMPOS_OPT:
            return False, f"campo_desconhecido:{c}"
    if obj["comando"] not in COMANDOS:
        return False, f"comando_invalido:{obj['comando']!r}"
    if not isinstance(obj["ok"], bool):
        return False, "ok_nao_e_bool"
    for c in ("limiar", "total_analisados"):
        if not isinstance(obj[c], int) or isinstance(obj[c], bool) or obj[c] < 0:
            return False, f"{c}_nao_e_inteiro_nao_negativo"
    if not isinstance(obj["candidatos"], list):
        return False, "candidatos_nao_e_lista"
    for cand in obj["candidatos"]:
        if not isinstance(cand, dict) or tuple(cand.keys()) != CAMPOS_CAND:
            return False, f"candidato_chaves_invalidas:{list(cand.keys()) if isinstance(cand, dict) else type(cand).__name__}"
        if not isinstance(cand["assinatura"], str) or not cand["assinatura"].strip():
            return False, "assinatura_vazia"
        if not isinstance(cand["ocorrencias"], int) or cand["ocorrencias"] < 2:
            return False, "ocorrencias_abaixo_do_limiar"
        for k in ("titulos", "paths"):
            if not isinstance(cand[k], list) or not all(isinstance(x, str) for x in cand[k]):
                return False, f"{k}_nao_e_lista_de_strings"
        if len(cand["titulos"]) != cand["ocorrencias"] or len(cand["paths"]) != cand["ocorrencias"]:
            return False, "ocorrencias_nao_casa_com_listas"
    if "fontes" in obj:
        for f in obj["fontes"]:
            if not isinstance(f, dict) or tuple(f.keys()) != ("nome", "arquivos"):
                return False, f"fonte_chaves_invalidas:{list(f.keys()) if isinstance(f, dict) else type(f).__name__}"
            if not isinstance(f["nome"], str) or not isinstance(f["arquivos"], int):
                return False, "fonte_tipos_invalidos"
    for c in ("proposta_path", "motivo"):
        if c in obj and not (obj[c] is None or isinstance(obj[c], str)):
            return False, f"{c}_nao_e_string_ou_null"
    for c in ("linter", "detalhes"):
        if c in obj and not (isinstance(obj[c], list) and all(isinstance(x, str) for x in obj[c])):
            return False, f"{c}_nao_e_lista_de_strings"
    return True, "ok"


def emitir(obj) -> int:
    """Valida (stdlib → GBNF) e imprime 1 linha JSON. Violação → exit 3, nada solto."""
    ok, motivo = validar_std(obj)
    if not ok:
        print(f"erro: violação do contrato stdlib (exit 3): {motivo}", file=sys.stderr)
        return 3
    grammar = carregar_grammar()
    if grammar is None:
        print("erro: compilador GBNF (h3-cost-gate) indisponível — saída NÃO emitida (exit 3)",
              file=sys.stderr)
        return 3
    linha = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    if not grammar.match(linha):
        print("erro: saída viola schema.gbnf — nada solto na stdout (exit 3)", file=sys.stderr)
        return 3
    print(linha)
    return 0


# ── subcomandos ──────────────────────────────────────────────────────────────

def cmd_varrer(a) -> int:
    regs, cands, fontes = varredura(Path(a.pending), Path(a.aprendizados), a.limiar, a.dias)
    obj = {"comando": "varrer", "ok": True, "limiar": a.limiar,
           "total_analisados": len(regs), "candidatos": cands, "fontes": fontes,
           "motivo": None}
    return emitir(obj)


def _slug(sig: str) -> str:
    slug = "".join(c if c.isalnum() else "-" for c in sig.lower())[:48].strip("-")
    return slug or "sem-assinatura"


def cmd_propor(a) -> int:
    regs, cands, fontes = varredura(Path(a.pending), Path(a.aprendizados), a.limiar, a.dias)
    alvo = next((c for c in cands if c["assinatura"] == a.assinatura), None)
    if alvo is None:
        obj = {"comando": "propor", "ok": False, "limiar": a.limiar,
               "total_analisados": len(regs), "candidatos": [],
               "motivo": f"assinatura_nao_encontrada:{a.assinatura!r}", "fontes": fontes}
        return emitir(obj) or 2
    saida = Path(a.saida) / _slug(a.assinatura)
    ppm, pjson = saida / "PROPOSTA.md", saida / "proposta.json"
    if ppm.exists() and pjson.exists():
        obj = {"comando": "propor", "ok": True, "limiar": a.limiar,
               "total_analisados": len(regs), "candidatos": [alvo],
               "proposta_path": str(saida), "motivo": "proposta_ja_existia",
               "linter": [], "fontes": fontes}
        return emitir(obj)
    corpo = corpo_da_matéria(alvo["paths"])
    avisos = linter(corpo)
    hoje = datetime.date.today().isoformat()
    pjson.parent.mkdir(parents=True, exist_ok=True)
    proposta = {
        "tipo": "skill-proposta-ponte-delta",
        "status": "aguarda_gate_humano",
        "criado_em": hoje,
        "assinatura": alvo["assinatura"],
        "ocorrencias": alvo["ocorrencias"],
        "titulos": alvo["titulos"],
        "paths": alvo["paths"],
        "linter": avisos,
        "limiar": a.limiar,
        "rota": ("humano aprova anexando aprovado_por/aprovado_em em proposta.json → "
                 "aplicar delega a hefesto-forja; NENHUMA gravação direta em skills/"),
        "aprovado_por": None,
        "aprovado_em": None,
    }
    pjson.write_text(json.dumps(proposta, ensure_ascii=False, indent=2) + "\n",
                     encoding="utf-8")
    linhas_oc = "\n".join(f"- `{p}` — {t}" for p, t in zip(alvo["paths"], alvo["titulos"]))
    avisos_md = "\n".join(f"- [ ] `{c}`" for c in avisos) or "- [x] nenhum advisory"
    ppm.write_text(f"""---
tipo: skill-proposta
status: aguarda_gate_humano
assinatura: "{alvo['assinatura']}"
ocorrencias: {alvo['ocorrencias']}
criado_em: {hoje}
---

# PROPOSTA DE SKILL — {alvo['assinatura']}

> Gerada por **ponte-delta-skill** (fecha o delta 3 do doc-hermes-agent).
> **GATE (write_approval):** nada é gravado em `skills/` sem aprovação humana.
> Esta pasta é matéria-prima para a **hefesto-forja**, não uma skill pronta.

## Matéria-prima (deltas recorrentes detectados)

{linhas_oc}

## Linter "lessons, not logs" (advisory — avisa, nunca bloqueia)

{avisos_md}

## 1. Lição generalizável (regra operacional — NÃO diário/log)

<!-- Escrever a regra que vale para TODO caso do padrão; sem narrativa de incidente. -->

## 2. WHY / mecanismo (1 cláusula, presa ao passo afetado)

<!-- Por que a regra funciona (mecanismo), não a história de quando deu errado. -->

## 3. Gatilhos de ativação (4)

- [ ] G1 (Hermes): workflow multi-step não-trivial que vale repetir
- [ ] G2 (Hermes): dead-end/erro encontrado o caminho que funciona
- [ ] G3 (Hermes): o dono corrigiu a abordagem
- [ ] G4 (nossa, recurrence-threshold={a.limiar}): este padrão apareceu {alvo['ocorrencias']}× no vault

## 4. Aplicação (humano)

- [ ] Preencher `aprovado_por` e `aprovado_em` em `proposta.json`
- [ ] Rotear à hefesto-forja: `python3 mecanica.py aplicar --proposta {saida}`
""", encoding="utf-8")
    obj = {"comando": "propor", "ok": True, "limiar": a.limiar,
           "total_analisados": len(regs), "candidatos": [alvo],
           "proposta_path": str(saida), "motivo": "proposal_gerada",
           "linter": avisos, "fontes": fontes}
    return emitir(obj)


def cmd_aplicar(a) -> int:
    pasta = Path(a.proposta)
    pj = pasta / "proposta.json"
    if not pj.exists():
        obj = {"comando": "aplicar", "ok": False, "limiar": LIMIAR_DEFAULT,
               "total_analisados": 0, "candidatos": [],
               "motivo": f"proposta_ausente:{pj}", "proposta_path": str(pasta)}
        return emitir(obj) or 2
    try:
        proposta = json.loads(pj.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        obj = {"comando": "aplicar", "ok": False, "limiar": LIMIAR_DEFAULT,
               "total_analisados": 0, "candidatos": [],
               "motivo": "proposta_json_invalido", "proposta_path": str(pasta)}
        return emitir(obj) or 2
    cand = {"assinatura": str(proposta.get("assinatura") or "sem-assinatura"),
            "ocorrencias": int(proposta.get("ocorrencias") or 0),
            "titulos": [str(t) for t in proposta.get("titulos") or []],
            "paths": [str(p) for p in proposta.get("paths") or []]}
    if not proposta.get("aprovado_por"):
        obj = {"comando": "aplicar", "ok": False,
               "limiar": int(proposta.get("limiar") or LIMIAR_DEFAULT),
               "total_analisados": cand["ocorrencias"], "candidatos": [cand],
               "motivo": "gate_humano_pendente: anexe aprovado_por/aprovado_em em proposta.json (write_approval)",
               "proposta_path": str(pasta)}
        return emitir(obj) or 2
    obj = {"comando": "aplicar", "ok": True,
           "limiar": int(proposta.get("limiar") or LIMIAR_DEFAULT),
           "total_analisados": cand["ocorrencias"], "candidatos": [cand],
           "motivo": f"dummy_delegado_hefesto_forja: nenhum byte escrito em skills/ — roteie {pasta} à hefesto-forja com aprovado_por={proposta.get('aprovado_por')}",
           "proposta_path": str(pasta)}
    return emitir(obj)


# ── smoke (fixture em /tmp — TDD falsificável) ───────────────────────────────

def _falha_smoke(motivo: str, fixture: Path) -> int:
    print(f"smoke fixture: {fixture}", file=sys.stderr)
    return emitir({"comando": "smoke", "ok": False, "limiar": LIMIAR_DEFAULT,
                   "total_analisados": 0, "candidatos": [], "motivo": motivo,
                   "detalhes": [str(fixture)]}) or 1


def _run(args) -> "tuple[int, dict]":
    import subprocess
    proc = subprocess.run([sys.executable, str(BASE / "mecanica.py")] + args,
                          capture_output=True, text=True)
    try:
        return proc.returncode, json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else {}
    except (ValueError, IndexError):
        return proc.returncode, {"_stdout": proc.stdout, "_stderr": proc.stderr}


def cmd_smoke(a) -> int:
    raiz = Path(tempfile.mkdtemp(prefix="ponte-delta-", dir="/tmp/opencode"
                                 if Path("/tmp/opencode").is_dir() else "/tmp"))
    pend = raiz / "pending_review"
    apre = raiz / "aprendizados"
    pend.mkdir(parents=True)
    apre.mkdir(parents=True)
    hoje = datetime.date.today()
    antiga = (hoje - datetime.timedelta(days=120)).isoformat()
    d1 = hoje.isoformat()
    d2 = (hoje - datetime.timedelta(days=1)).isoformat()

    def proposta_md(titulo, data, corpo):
        return f"""---
tipo: proposta
status: pendente_gate
titulo: "{titulo}"
data: {data}
---

# PROPOSTA PENDENTE — aguarda gate humano

{corpo}
"""

    (pend / f"{d1}_crivo-painel-duplo_aaa111.md").write_text(
        proposta_md(f"Crivo painel duplo — {d1}", d1,
                    "Gate de crivo para painel duplo: prompt pre-exec + comando pre-exec."), "utf-8")
    (pend / f"{d2}_crivo-painel-duplo_bbb222.md").write_text(
        proposta_md(f"crivo painel duplo ({d2})", d2,
                    "O crivo do painel duplo apareceu de novo — mesma regra operacional."), "utf-8")
    (pend / f"{d1}_relatorio-sono_fff333.md").write_text(
        proposta_md("Relatório sono semanal", d1, "Relatório de sono da semana."), "utf-8")
    # fora da janela (120d) e MESMA assinatura → o filtro de data tem que descartar
    (apre / f"{antiga}_crivo-painel-duplo_fora-da-janela.md").write_text(
        f"---\ndata: {antiga}\ntitulo: Crivo painel duplo — {antiga}\n---\n\n# Miúdo antigo\n", "utf-8")
    # dentro da janela, assinatura distinta
    (apre / f"{d1}_aprendizado-novo_distinto.md").write_text(
        f"---\ndata: {d1}\ntitulo: Aprendizado novo distinto\n---\n\n# X\n", "utf-8")

    def chk(cond, nome, det=""):
        if not cond:
            raise AssertionError(f"{nome}: {det}")
        return 1

    n_asserts = 0
    try:
        # A. normalização (regex do aceite: data-padrão, pontuação, lower)
        chk(normalizar("Crivo painel duplo — 2026-09-30") == "crivo painel duplo",
            "norm_data_pontuacao_lower", normalizar("Crivo painel duplo — 2026-09-30"))
        chk(normalizar(f"crivo painel duplo ({d2})") == "crivo painel duplo",
            "norm_parenteses_data", normalizar(f"crivo painel duplo ({d2})"))
        chk(normalizar("Relatório #42: sono?") == "relatório 42 sono",
            "norm_acento_pontuacao", normalizar("Relatório #42: sono?"))
        n_asserts += 3
        # B. distância (≤3 simétrica + sobreposição ≥1)
        chk(distancia(tokens("crivo painel duplo"), tokens("crivo painel duplo")) == 0,
            "dist_identica_0")
        chk(casam(tokens("crivo painel duplo"), tokens("crivo painel duplos")) is True,
            "dist_1_token_casa")
        chk(casam(tokens("sono"), tokens("relatorio")) is False,
            "falso_positivo_1_token_bloqueado")
        chk(casam(tokens("crivo painel duplo"), tokens("relatorio sono semanal")) is False,
            "disjuntos_nao_casam")
        n_asserts += 4
        # C. varrer: fixture duplicada → EXATAMENTE 1 candidato (lote do aceite)
        rc, out = _run(["varrer", "--pending", str(pend), "--aprendizados", str(apre),
                        "--dias", "60"])
        chk(rc == 0, "varrer_exit_0", f"rc={rc} out={out}")
        chk(out.get("ok") is True, "varrer_ok", str(out))
        chk(out.get("total_analisados") == 4, "varrer_total_4_data_filtrou",
            f"total={out.get('total_analisados')} (120d deveria ser descartado)")
        chk(len(out.get("candidatos", [])) == 1, "varrer_exatamente_1_candidato",
            str(out.get("candidatos")))
        cand = out["candidatos"][0]
        chk(cand["assinatura"] == "crivo painel duplo", "assinatura_normalizada",
            cand["assinatura"])
        chk(cand["ocorrencias"] == 2, "ocorrencias_2", str(cand))
        n_asserts += 7
        # D. propor: proposal folder + template gerados, idempotente
        saida = str(raiz / "propostas")
        rc, out = _run(["propor", "--assinatura", "crivo painel duplo",
                        "--pending", str(pend), "--aprendizados", str(apre),
                        "--dias", "60", "--saida", saida])
        chk(rc == 0 and out.get("motivo") == "proposal_gerada", "propor_gerada",
            f"rc={rc} out={out}")
        pasta = Path(out["proposta_path"])
        chk((pasta / "PROPOSTA.md").exists() and (pasta / "proposta.json").exists(),
            "proposal_folder_com_template")
        prop = json.loads((pasta / "proposta.json").read_text("utf-8"))
        chk(prop["ocorrencias"] == 2 and prop["status"] == "aguarda_gate_humano",
            "proposta_json_conteudo", str(prop))
        chk(isinstance(out.get("linter"), list), "linter_lista", str(out.get("linter")))
        rc, out = _run(["propor", "--assinatura", "crivo painel duplo",
                        "--pending", str(pend), "--aprendizados", str(apre),
                        "--dias", "60", "--saida", saida])
        chk(rc == 0 and out.get("motivo") == "proposta_ja_existia", "propor_idempotente",
            str(out))
        n_asserts += 5
        # E. linter advisory (lessons not logs)
        chk("incident_log_shape" in linter("consertei PR#1234 e issue #5678 e PR #99 de novo"),
            "linter_incident_log")
        chk("sem_gatilho_operacional" in linter("aprendi que ontem funcionou uma vez"),
            "linter_sem_gatilho")
        chk(linter("regra geral: gatilho = arquivo novo em pending_review") == [],
            "linter_limpo_sem_falso_positivo")
        n_asserts += 3
        # F. aplicar: gate humano ANTES (exit 2) e dummy delegado DEPOIS (exit 0)
        rc, out = _run(["aplicar", "--proposta", str(pasta)])
        chk(rc == 2 and str(out.get("motivo", "")).startswith("gate_humano_pendente"),
            "aplicar_gate_pendente", f"rc={rc} out={out}")
        prop["aprovado_por"] = "smoke-test"
        prop["aprovado_em"] = hoje.isoformat()
        (pasta / "proposta.json").write_text(
            json.dumps(prop, ensure_ascii=False, indent=2) + "\n", "utf-8")
        rc, out = _run(["aplicar", "--proposta", str(pasta)])
        chk(rc == 0 and str(out.get("motivo", "")).startswith("dummy_delegado"),
            "aplicar_dummy_delega", f"rc={rc} out={out}")
        chk(not (raiz / "skills").exists(), "aplicar_nunca_grava_skills")
        n_asserts += 3
        # G. varrer vazio → 0 candidatos, exit 0 (fail-open na leitura)
        vazio = raiz / "vazio"
        vazio.mkdir()
        rc, out = _run(["varrer", "--pending", str(vazio), "--aprendizados", str(vazio)])
        chk(rc == 0 and out.get("candidatos") == [] and out.get("total_analisados") == 0,
            "varrer_vazio", str(out))
        n_asserts += 1
    except AssertionError as e:
        return _falha_smoke(f"assert:{e}", raiz)

    grammar = carregar_grammar()
    if grammar is None:
        return _falha_smoke("compilador_r2_indisponivel (h3-cost-gate)", raiz)
    print(f"smoke fixture (evidência): {raiz}", file=sys.stderr)
    return emitir({"comando": "smoke", "ok": True, "limiar": LIMIAR_DEFAULT,
                   "total_analisados": 4, "candidatos": [cand],
                   "motivo": f"smoke_ok:{n_asserts}_asserts_verdes",
                   "linter": [], "detalhes": [str(raiz)]})


# ── CLI ──────────────────────────────────────────────────────────────────────

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ponte-delta-skill/mecanica.py")
    sub = ap.add_subparsers(dest="comando", required=True)

    def comum(p):
        p.add_argument("--pending", default=str(PENDING_DEFAULT),
                       help="fila R90 (default: cerebro com IA/pending_review)")
        p.add_argument("--aprendizados", default=str(APREND_DEFAULT),
                       help="aprendizados/ (default: cerebro com IA/aprendizados)")
        p.add_argument("--limiar", type=int, default=LIMIAR_DEFAULT,
                       help=f"recurrence-threshold (default {LIMIAR_DEFAULT})")
        p.add_argument("--dias", type=int, default=DIAS_DEFAULT,
                       help=f"janela dos aprendizados recentes (default {DIAS_DEFAULT})")

    p_v = sub.add_parser("varrer", help="conta recorrências e emite candidatos")
    comum(p_v)
    p_p = sub.add_parser("propor", help="gera proposal folder + template")
    comum(p_p)
    p_p.add_argument("--assinatura", required=True, help="assinatura normalizada do candidato")
    p_p.add_argument("--saida", default=str(PROPOSTAS_DEFAULT),
                     help="pai das proposal folders (default: pending_review/ponte-delta)")
    p_a = sub.add_parser("aplicar", help="DUMMY: delega a humano/hefesto-forja")
    p_a.add_argument("--proposta", required=True, help="pasta da proposal (contém proposta.json)")
    sub.add_parser("smoke", help="auto-teste com fixture em /tmp")

    a = ap.parse_args(argv)
    if a.comando == "varrer":
        return cmd_varrer(a)
    if a.comando == "propor":
        return cmd_propor(a)
    if a.comando == "aplicar":
        return cmd_aplicar(a)
    return cmd_smoke(a)


if __name__ == "__main__":
    sys.exit(main())
