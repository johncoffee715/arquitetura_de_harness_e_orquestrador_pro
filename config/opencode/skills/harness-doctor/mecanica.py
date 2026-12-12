#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""harness-doctor - pre-voo unificado do harness (FORJA R2, ranking 2026-09-30 #2).

GAP que fecha (cada auditor no seu quarteirao, nenhum doctor unico):
  comfy-truth=ComfyUI; auditor-config=jsonc; synclink=regras - NADA auditava em
  UM comando: quarteto R91 (.md/.json/.py/.gbnf) por skill, GBNF parseavel,
  portas :8084-:9198 vivas, paths canonicos R102, versao ComfyUI - ANTES de
  run longo/kronjob (D3 NWoJdKNGJ3Y: "analise para ver se esta tudo certo";
  D5 LbP1OUCOTZQ: pre-requisito duro quebrado no MEIO custa a sessao inteira;
  D2 doc-minimax-h3: piso ComfyUI 0.30.0 ausente dos preflights).

Fail-closed (aborta): quarteto incompleto (R91), frontmatter sem name/description,
gabarito.json nao-parseavel, schema.gbnf nao-compilavel, path canonico ausente.
Fail-open (observa, NAO aborta): porta morta, ComfyUI unreachable, versao sem
semantica - run pode seguir ciente dos riscos.

Reuse por IMPORT (R2 recurso unico global):
  - mini-compilador GBNF Thompson-NFA de skills/h3-cost-gate/mecanica.py
  - consultar_object_info() de skills/comfy-truth/mecanica.py (versao ComfyUI)

Stdlib pura. A propria saida e gateada contra schema.gbnf (violacao => exit 3).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import socket
import sys
import time
from pathlib import Path

# =============================================================================
# 1. Constantes - EVIDENCIADAS por fonte (drift-gate: gabarito.json documenta)
# =============================================================================
BASE_CANONICA = Path("{{WORKSPACE}}")          # R102
SKILLS_DIR_CANONICO = BASE_CANONICA / "programas de apoio/opencode/config/opencode/skills"
TIMEOUT_PORTA_S = 0.5
TIMEOUT_COMFYUI_S = 3.0

# Piso de versao p/ workflows MiniMax H3 - doc-minimax-h3 D2 (doc oficial):
# "Update ComfyUI to version 0.30.0 or later". Gate DOCUMENTADO, observacao (nao aborta).
PISO_COMFYUI_H3 = "0.30.0"

# Portas conhecidas do harness - hardcoded DOCUMENTADA (fonte por linha no gabarito.json;
# llm-inventory.json raiz so lista :9088, insuficiente p/ preflight). Probe = TCP connect
# em 127.0.0.1 (listener existe = viva; honesto, sem inventar servico HTTP).
# DECRETO DO DONO (17/10): porta morta NAO e uma coisa so.
#   on_demand : invocada conforme regra — DESLIGADA E O ESTADO NORMAL
#   sempre_on : deve estar de pe — desligada e FALHA, e agora falha o veredito
# Antes desta separacao as portas eram tratadas iguais: morta era so alerta, e o
# doctor nao distinguia "quebrou" de "nunca deveria estar ligada".
MODO_PORTA = {
    8189: "on_demand",    # ComfyUI — invocado conforme regra (decreto do dono 17/10)
    9188: "on_demand",    # VLM edge — invocado conforme regra (decreto do dono 17/10)
    8083: "on_demand",    # local-orchestrator — DECRETO do dono 17/10
    9099: "sempre_on",    # Needle2 — DECRETO do dono 17/10: sempre on
    9187: "sempre_on",    # jev-adapter HA — DECRETO do dono 17/10: sempre on
    9085: "retirada",     # AUTO-CORRECAO: eu classifiquei como sempre_on por
                          # adjacencia e ESTAVA ERRADO. O manifesto_llm.json diz:
                          # "Judge-3B removido por decisao do usuario (outra sessao)
                          #  — nao re-adicionar". Era LLMJudge-Qwen2.5-3B-Q4_K_M
                          # (1,93 GB, ctx 32k) e o peso NAO esta no disco.
                          # A porta nao esta "fora do ar": foi DESCOMISSIONADA de
                          # proposito. Ausencia dela e o estado CORRETO.
}
# o que NAO esta no mapa herda "sempre_on": e o unico default seguro, porque
# assumir "on_demand" para algo nao classificado e deixar falha passar.
MODO_DEFAULT = "sempre_on"

PORTAS_DOCUMENTADAS = (
    (8083, "local-orchestrator (gran-mestre)"),
    (8189, "ComfyUI canonico (comfy-truth)"),
    (9084, "local-thalamus/ingestor RWKV7 1M (cortex-sensorial)"),
    (9085, "local-judge (juiz-limbico)"),
    (9086, "local-reflexo (reflexo-r42)"),
    (9088, "local-forge/proposer (executor-f4)"),
    (9090, "local-ternary/refuter (refutador-limbico)"),
    (9091, "Needle (acelerador deterministico)"),
    (9092, "Gemma-2-2B refutador-agil (escalao juiz)"),
    (9094, "Qwen3-Embedding-0.6B (secretario)"),
    (9098, "Noema-2B Q4_K_S executor-cego CPU"),
    (9099, "Needle2 secretario-tools"),
    (9187, "jev-adapter HA (motor JEV backup)"),
    (9188, "VLM edge (visao-guardrail)"),
    (9198, "malha JEV edge (/v1/decisions)"),
)

# Paths canonicos - pre-requisitos duros do harness (R102 raiz; R91 skills; R52
# inventario; R101 constituicao; R108 aprendizados). Ausencia = FAIL.
PATHS_CANONICOS = (
    ("programas de apoio", "R102 raiz canonica"),
    ("programas de apoio/opencode/config/opencode/skills", "dir de skills (R91)"),
    ("programas de apoio/opencode/config/opencode/llm-inventory.json", "inventario global (R52)"),
    ("cerebro com IA/regras", "constituicao (R101)"),
    ("cerebro com IA/aprendizados", "deltas aprendiz (R108)"),
)

QUARTETO = ("SKILL.md", "gabarito.json", "mecanica.py", "schema.gbnf")  # R85/R91


class _Skip(Exception):
    """Sinaliza "ja diagnosticado, nao prossiga" — sai do try sem virar gbnf_nao_compila."""
    pass
_IRRELEVANTES = ("__pycache__",)                                        # nunca skill
_RE_NAME = re.compile(r"^name\s*:", re.M)
_RE_DESC = re.compile(r"^description\s*:", re.M)

URL_COMFYUI_PADRAO = "http://127.0.0.1:8189"   # porta canonica medida (comfy-truth)


# =============================================================================
# 2. IMPORT R2 - modulos irmaos carregados por path (sem colisao de 'mecanica')
# =============================================================================
def _carregar_irmao(nome_skill: str, skills_dirs):
    """importlib por arquivo: carrega ../{skill}/mecanica.py com nome unico.
    Procura no proprio pai do doctor E no skills-dir sob scan (portabilidade)."""
    for raiz in skills_dirs:
        alvo = Path(raiz) / nome_skill / "mecanica.py"
        if alvo.is_file():
            spec = importlib.util.spec_from_file_location(
                "harness_doctor_dep_%s" % nome_skill.replace("-", "_"), alvo)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def _deps(skills_dir: Path):
    """(compilador_gbnf, comfy_truth) - None se o irmao sumiu (flagado, nunca oculto)."""
    locais = [Path(__file__).resolve().parent.parent, skills_dir]
    return (_carregar_irmao("h3-cost-gate", locais), _carregar_irmao("comfy-truth", locais))


def _compilar_schema_proprio():
    """Compila o schema.gbnf DO DOCTOR com o compilador de h3-cost-gate (R2)."""
    comp, _ = _deps(Path(__file__).resolve().parent.parent)
    if comp is None:
        raise RuntimeError("h3-cost-gate/mecanica.py indisponivel - compilador R2 sumiu")
    return comp.compilar_grammar(
        (Path(__file__).parent / "schema.gbnf").read_text(encoding="utf-8"))


# =============================================================================
# 3. Check 1 - quarteto R91 por skill (+ frontmatter/gabarito/gbnf)
# =============================================================================
def _frontmatter_ok(texto: str):
    """Frontmatter minimo (SKILL_GUIDELINES sec.3): name + description top-level."""
    linhas = texto.splitlines()
    if not linhas or linhas[0].strip() != "---":
        return False
    for i in range(1, len(linhas)):
        if linhas[i].strip() == "---":
            bloco = "\n".join(linhas[1:i])
            return bool(_RE_NAME.search(bloco) and _RE_DESC.search(bloco))
    return False


def escanear_skills(skills_dir: Path, compilador):
    """Varre TODAS as skills do dir (dir com SKILL.md = skill).
    Devolve (por_skill[...], total, ignitas) - falta[] (R91) + problemas[] (R28)."""
    por_skill, total, ignitas = [], 0, 0
    if not skills_dir.is_dir():
        return por_skill, 0, 0
    for entrada in sorted(skills_dir.iterdir()):
        if not entrada.is_dir() or entrada.name in _IRRELEVANTES:
            continue
        # dir e' skill se tem SKILL.md OU qualquer peca do quarteto: dir com
        # gabarito.py+gbnf mas SEM SKILL.md tem que ser FLAGADA (falta R91),
        # nunca sumir do scan silenciosamente.
        if not any((entrada / peca).is_file() for peca in QUARTETO):
            continue  # zero pecas do quarteto: nao parece skill (alerta global)
        total += 1
        falta, problemas = [], []
        for peca in QUARTETO:                                    # R91: 4 pecas ou nao ignita
            if not (entrada / peca).is_file():
                falta.append(peca)
        if "SKILL.md" not in falta and not _frontmatter_ok(
                (entrada / "SKILL.md").read_text(encoding="utf-8", errors="replace")):
            problemas.append("frontmatter_sem_name_ou_description (R91: invisivel ao catalogo)")
        if "gabarito.json" not in falta:
            try:
                json.loads((entrada / "gabarito.json").read_text(encoding="utf-8"))
            except (ValueError, OSError) as e:
                problemas.append("gabarito_nao_parseia: %s" % str(e)[:120])
        if "schema.gbnf" not in falta:
            if compilador is None:
                problemas.append("gbnf_nao_verificado: compilador R2 (h3-cost-gate) indisponivel")
            else:
                try:
                    _txt = (entrada / "schema.gbnf").read_text(encoding="utf-8", errors="replace")
                    # BUG CORRIGIDO 17/10: arquivo que NAO e gramática era reportado como
                    # "gbnf_nao_compila", que e mentira de categoria. Medido: 46/46 dos
                    # "sem regra root" eram pseudo-schema YAML da pipeline de absorcao
                    # ("Token-level constraints..."), nao GBNF. Falha do gerador, nao do
                    # compilador — diagnosticos diferentes, consertos diferentes.
                    if not re.search(r"^\s*[A-Za-z_][A-Za-z0-9_-]*\s*::=", _txt, re.M):
                        primeira = next((l.strip() for l in _txt.splitlines()
                                         if l.strip() and not l.strip().startswith("#")), "")
                        problemas.append(
                            "gbnf_nao_e_grammar: arquivo sem nenhuma regra 'N ::=' — "
                            "primeira linha útil %r" % primeira[:60])
                        raise _Skip()
                    compilador.compilar_grammar(_txt)
                except _Skip:
                    pass
                except Exception as e:                             # noqa: BLE001
                    msg = str(e)[:120]
                    if "recursao" in msg:
                        # recursao e VALIDA em llama.cpp - limite do compilador da casa (R2).
                        # Honestidade: NAO_VERIFICADO => fail-closed, nunca passe cego.
                        problemas.append(
                            "gbnf_nao_verificavel_recursao: %s (valida em llama.cpp; "
                            "limite do compilador da casa R2 - NAO_VERIFICADO => fail-closed)" % msg)
                    else:
                        problemas.append("gbnf_nao_compila: %s" % msg)
        if falta or problemas:
            por_skill.append({"skill": entrada.name, "falta": falta, "problemas": problemas})
        else:
            ignitas += 1
    return por_skill, total, ignitas


# =============================================================================
# 4. Check 2 - portas vivas (fail-open: morta = alerta, NUNCA aborta)
# =============================================================================
def probar_portas(portas, timeout_s: float = TIMEOUT_PORTA_S):
    """TCP connect 127.0.0.1 - listener existe = viva. Recusa/filtro = morta."""
    resultado = []
    for porta, servico in portas:
        t0 = time.monotonic()
        viva = False
        try:
            with socket.create_connection(("127.0.0.1", int(porta)), timeout=timeout_s):
                viva = True
        except OSError:
            viva = False
        p = int(porta)
        resultado.append({"porta": p, "servico": servico, "viva": viva,
                          "modo": MODO_PORTA.get(p, MODO_DEFAULT),
                          "ms": round((time.monotonic() - t0) * 1000.0, 1)})
    return resultado


# =============================================================================
# 5. Check 3 - paths canonicos R102 (fail-closed: pre-requisito duro)
# =============================================================================
def checar_paths(base: Path):
    return [{"path": rel, "existe": (base / rel).exists()}
            for rel, _papel in PATHS_CANONICOS]


# =============================================================================
# 6. Check 4 - versao ComfyUI via comfy-truth (IMPORT) + piso H3 documentado
# =============================================================================
def _semver_ok(versao):
    """True/False contra o piso 0.30.0; None = sem semantica (hash tipo b5cc883 -
    honesto: piso nao verificavel, vira claim, NUNCA chute)."""
    if not versao:
        return None
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", str(versao).strip())
    if not m:
        return None
    piso = tuple(int(x) for x in PISO_COMFYUI_H3.split("."))
    atual = tuple(int(g) for g in m.groups())
    return atual >= piso


def versao_comfyui(comfy_truth, url: str = URL_COMFYUI_PADRAO,
                   timeout_s: float = TIMEOUT_COMFYUI_S):
    """Envelope comfyui via consultar_object_info (comfy-truth, R2)."""
    envelope = {"estado": "SKIP", "versao": None, "piso_h3": PISO_COMFYUI_H3,
                "versao_ok": None}
    if comfy_truth is None:
        envelope["estado"] = "DEP_INDISPONIVEL"
        return envelope
    parte = comfy_truth.consultar_object_info(url_base=url, timeout_s=timeout_s)
    envelope["estado"] = parte.get("estado", "UNREACHABLE")
    envelope["versao"] = parte.get("versao")
    envelope["versao_ok"] = _semver_ok(envelope["versao"])
    return envelope


# =============================================================================
# 7. run() - envelope tipado (travado por schema.gbnf)
# =============================================================================
def run(skills_dir: Path = SKILLS_DIR_CANONICO, base: Path = BASE_CANONICA,
        portas=None, timeout_porta_s: float = TIMEOUT_PORTA_S,
        sem_comfyui: bool = False, comfyui_url: str = URL_COMFYUI_PADRAO,
        timeout_comfyui_s: float = TIMEOUT_COMFYUI_S) -> dict:
    skills_dir = Path(skills_dir)
    base = Path(base)
    t0 = time.monotonic()

    compilador, comfy_truth = _deps(skills_dir)
    problemas_globais = []
    if compilador is None:
        problemas_globais.append(
            "compilador_gbnf_indisponivel: h3-cost-gate/mecanica.py nao encontrado "
            "(R2) - gbnf das skills NAO verificavel")

    por_skill, total, ignitas = escanear_skills(skills_dir, compilador)
    portas_probe = probar_portas(PORTAS_DOCUMENTADAS if portas is None else portas,
                                 timeout_porta_s)
    paths = checar_paths(base)
    comfy = ({"estado": "SKIP", "versao": None, "piso_h3": PISO_COMFYUI_H3,
              "versao_ok": None}
             if sem_comfyui else versao_comfyui(comfy_truth, comfyui_url,
                                                timeout_comfyui_s))

    # alertas (fail-open: observacao) - nunca mudam veredito para FAIL
    alertas = []
    for p in portas_probe:
        if p["viva"]:
            continue
        modo = p.get("modo", MODO_DEFAULT)
        if modo == "on_demand":
            alertas.append("porta :%d (%s) on_demand DESLIGADA - estado esperado "
                           "(decreto do dono 17/10: invocada conforme regra)"
                           % (p["porta"], p["servico"]))
        elif modo == "retirada":
            alertas.append("porta :%d (%s) DESCOMISSIONADA - ausencia e o estado "
                           "CORRETO (servico retirado por decisao do dono; nao e falha)"
                           % (p["porta"], p["servico"]))
        else:
            problemas_globais.append(
                "porta :%d (%s) sempre_on MORTA - o dono decretou que tem de estar "
                "sempre on (17/10). Isso e FALHA, nao observacao."
                % (p["porta"], p["servico"]))
    for e in (sorted(skills_dir.iterdir()) if skills_dir.is_dir() else []):
        if (e.is_dir() and e.name not in _IRRELEVANTES
                and not any((e / peca).is_file() for peca in QUARTETO)):
            alertas.append("dir '%s' sem nenhuma peca do quarteto - nao parece skill, fora do R91"
                           % e.name)
    if comfy["estado"] == "UNREACHABLE":
        alertas.append("ComfyUI %s UNREACHABLE - versao nao verificada (alerta, nao aborta)"
                       % comfyui_url)
    elif comfy["estado"] == "DEP_INDISPONIVEL":
        alertas.append("comfy-truth/mecanica.py indisponivel - versao ComfyUI nao verificada")
    elif comfy["versao_ok"] is False:
        alertas.append("ComfyUI versao %s < piso H3 %s (doc-minimax-h3 D2) - workflows H3 exigem 0.30.0+"
                       % (comfy["versao"], PISO_COMFYUI_H3))
    elif comfy["versao_ok"] is None and comfy["estado"] == "VIVA":
        alertas.append("ComfyUI versao '%s' sem semantica semver - piso %s nao verificavel (claim honesta)"
                       % (comfy["versao"], PISO_COMFYUI_H3))

    # L3 (dupla 2026-10-22, incidente gari): integridade de gatilhos nas skills
    # classe INPUT (rito obrigatório roteado por input do user). Gatilhos são a
    # API de roteamento — truncados = roteador cego = rito pulado.
    RITOS_INPUT = ("gari", "ltx-25-local-runpod", "orcamento-llamacpp",
                   "porta-engine", "rea-decompilacao-binaria", "treinar-lora")
    ritos_input, ritos_quebrados = [], []
    try:
        for s in RITOS_INPUT:
            sm = skills_dir / s / "SKILL.md"
            if not sm.is_file():
                ritos_quebrados.append({"skill": s, "falta": "SKILL.md"})
                continue
            d_txt = sm.read_text(encoding="utf-8", errors="replace")
            mfm = re.match(r"^---\n(.*?)\n---", d_txt, re.DOTALL)
            desc = ""
            if mfm:
                try:
                    import yaml as _yaml
                    _y = _yaml.safe_load(mfm.group(1))
                    desc = str((_y or {}).get("description", ""))
                except Exception:
                    desc = ""
            tem_gatilhos = ("Gatilhos" in desc) or ("gatilho" in desc.lower())
            gatilho_truncado = bool(re.search(r"[a-záéíóúãõç]{3,}\.(\"|$)", desc)) and not tem_gatilhos
            ritos_input.append({"skill": s, "gatilhos_integros": tem_gatilhos and not gatilho_truncado})
            if not (tem_gatilhos and not gatilho_truncado):
                ritos_quebrados.append({"skill": s, "falta": "gatilhos na description"})
    except Exception:
        pass  # fail-open: a checagem nova não pode derrubar o doctor legado

    # veredito: fail-closed p/ quarteto/estrutura; fail-open p/ portas/comfyui
    paths_faltando = [p["path"] for p in paths if not p["existe"]]
    falhou = bool(por_skill) or bool(problemas_globais) or bool(paths_faltando) or bool(ritos_quebrados)
    if falhou:
        veredito = "FAIL"
        motivo = ("FAIL: %d skill(s) nao ignita(m) (quarteto/frontmatter/parse R91-R28); "
                  "%d path(s) canonico(s) ausente(s); %d problema(s) global(is) - preflight "
                  "ABORTA antes do run longo (LbP1OUCOTZQ D5); detalhes em por_skill/paths"
                  % (len(por_skill), len(paths_faltando), len(problemas_globais)))
    elif alertas:
        veredito = "PASS_COM_ALERTAS"
        motivo = ("PASS_COM_ALERTAS: %d/%d skills ignitas (R91), paths verdes; %d alerta(s) "
                  "de observacao (porta/comfyui) - fail-open, run pode seguir ciente dos riscos"
                  % (ignitas, total, len(alertas)))
    else:
        veredito = "PASS"
        motivo = ("PASS: %d/%d skills ignitas (R91), %d porta(s) viva(s), paths canonicos "
                  "verdes - preflight liberado" % (ignitas, total, len(portas_probe)))

    return {
        "veredito": veredito,
        "duracao_ms": round((time.monotonic() - t0) * 1000.0, 1),
        "skills_dir": str(skills_dir),
        "skills_total": total,
        "skills_ignitas": ignitas,
        "por_skill": por_skill,
        "portas": portas_probe,
        "paths": paths,
        "comfyui": comfy,
        "alertas": alertas,
        "problemas_globais": problemas_globais,
        "ritos_input": "ritos-classe-INPUT integros: %d/%d%s (L3, dupla 2026-10-22)" % (
            len(ritos_input) - len(ritos_quebrados), len(ritos_input),
            ("; QUEBRADOS: " + ", ".join(q["skill"] for q in ritos_quebrados)) if ritos_quebrados else ""),
        "motivo": motivo,
    }


# =============================================================================
# 8. CLI - stdout = 1 JSON gateado; exit 0=PASS/PASS_COM_ALERTAS, 1=FAIL, 2=uso, 3=schema
# =============================================================================
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="harness-doctor: pre-voo unificado - quarteto R91 + portas + paths R102 + ComfyUI")
    ap.add_argument("--skills-dir", default=str(SKILLS_DIR_CANONICO),
                    help="dir de skills a varrer (default: canonico R102)")
    ap.add_argument("--base", default=str(BASE_CANONICA),
                    help="raiz canonica p/ paths R102 (default: {{WORKSPACE}})")
    ap.add_argument("--portas", default=None,
                    help="lista override 'porta:servico,porta:servico' (default: documentadas)")
    ap.add_argument("--sem-portas", action="store_true", help="pula probe de portas")
    ap.add_argument("--sem-comfyui", action="store_true", help="pula checagem de versao ComfyUI")
    ap.add_argument("--comfyui-url", default=URL_COMFYUI_PADRAO)
    ap.add_argument("--timeout-porta", type=float, default=TIMEOUT_PORTA_S)
    args = ap.parse_args(argv)

    skills_dir = Path(args.skills_dir)
    if not skills_dir.is_dir():
        print("erro: skills-dir nao existe: %s" % skills_dir, file=sys.stderr)
        return 2

    portas = [] if args.sem_portas else (
        [(int(p.split(":")[0]), p.split(":", 1)[1]) for p in args.portas.split(",") if p]
        if args.portas else None)

    dec = run(skills_dir=skills_dir, base=Path(args.base), portas=portas,
              timeout_porta_s=args.timeout_porta, sem_comfyui=args.sem_comfyui,
              comfyui_url=args.comfyui_url)

    # BUG CORRIGIDO 17/10: serializava com ensure_ascii=True enquanto o PRINT usa
    # ensure_ascii=False. O gate validava uma string QUE NAO ERA A SAIDA — logo, uma
    # saida legitima com acento/em-dash era reprovada. Gate que valida outra coisa e
    # teatro (R29). Mesma classe ja corrigida em gate-broken-path/mecanica.py:198.
    saida = json.dumps(dec, ensure_ascii=False)  # mesma do print(): gate == saida
    try:
        grammar = _compilar_schema_proprio()
    except Exception as e:                                        # noqa: BLE001
        print("erro: schema.gbnf proprio nao compilavel (%s) - bug no doctor" % e,
              file=sys.stderr)
        return 3
    if not grammar.match(saida):  # fail-closed: a saida do doctor tb e gateada
        print("erro: saida violou schema.gbnf - bug no doctor, nada enviado ao consumidor",
              file=sys.stderr)
        return 3
    print(saida)
    return 0 if dec["veredito"] in ("PASS", "PASS_COM_ALERTAS") else 1


if __name__ == "__main__":
    sys.exit(main())
