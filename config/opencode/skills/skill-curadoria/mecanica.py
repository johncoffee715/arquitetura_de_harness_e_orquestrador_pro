#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill-curadoria/mecanica.py — tracking de uso de skill + curadoria de ciclo de vida.

GAP que fecha (hermes-deep.json, delta 2026-10-01-hermes-ciclo-vida-skill-usage-tracking):
NENHUMA skill da casa rastreia USO de skill — calibra-quarentena mede acuracia
empirica de DECISAO por template (golden-121) e harness-doctor audita integridade
do quarteto/portas/paths (R91); objeto diferente, e' gap NOVO (refutado como fold).
O Hermes Curator faz: sidecar .usage.json por skill (view/use/patch), transicao
deterministica active -> stale (14d) -> arquivo (30d), pinned escapam, NUNCA
auto-delete, ledger de mutacao.

Contrato desta casa (fail-closed):
  * registrar EVENTO SKILL  — view|use|patch em skills/<skill>/.usage.json
    (escrita atomica tmp+rename; round-trip nunca > 30000 bytes; se estourar,
    TRUNCA o historico preservando contadores/estado/pinned — trunc com preservacao)
  * listar                  — tabela por skill (somente leitura)
  * auditoria (scanner)     — quais passam 14d (stale), quais passam 30d
    (arquivo), quais pinned (puladas), quais em carencia (use_count==0: ausencia
    de uso NAO e' prova de descartabilidade); transicoes vao p/ o ledger
  * pin/unpin SKILL         — pinned nunca vira stale nem arquivo
  * arquivar SKILL          — MARCA proposta-archive.md no dir da skill;
    NINGUEM auto-delete (skill dir intacto; apagar e' decisao humana)
  * saida = 1 linha JSON cuja PRIMEIRA chave e' exit_status, auto-gateada contra
    schema.gbnf (compilador IMPORTADO de h3-cost-gate, R2) — violacao => exit 3.

Exit: 0=ok · 1=failed (regra violada/skill inexistente/corrupcao) · 2=uso · 3=saida
fora da gramatica (bug proprio — fail-closed, nada de JSON solto).
Stdlib pura, zero LLM, zero rede. Testes NUNCA tocam skills reais (fixture /tmp).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
SKILLS_DIR_CANONICO = SKILL_DIR.parent

# Limiares — fonte: Hermes Curator (hermes-deep.json docs[2].mine + delta
# "ciclo-vida-skill-usage-tracking": "stale apos 14d sem uso, archived apos 30d;
# pinned ... puladas; use_count==0 tem floor de carencia").
STALE_DIAS = 14
ARQUIVO_DIAS = 30
LIMITE_USO_BYTES = 30000            # criterio de integridade: round-trip <= 30k
HIST_MAX = 32                       # cauda de historico preservada na truncanca
EVENTOS = ("view", "use", "patch")  # closed-set do sidecar Hermes
RE_SKILL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_NAO_SKILL = ("__pycache__",)
PROPOSTA = "proposta-archive.md"


# ══ IMPORT R2 — compilador GBNF (recurso unico global, sem copia) ═════════════
def _carregar_compilador():
    """importlib por arquivo: h3-cost-gate/mecanica.py::compilar_grammar."""
    for alvo in (SKILL_DIR.parent / "h3-cost-gate" / "mecanica.py",):
        if alvo.is_file():
            spec = importlib.util.spec_from_file_location(
                "skill_curadoria_gbnf_%d" % os.getpid(), alvo)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return getattr(mod, "compilar_grammar", None)
    return None


def _grammar():
    compilar = _carregar_compilador()
    if compilar is None:
        raise RuntimeError("h3-cost-gate/mecanica.py indisponivel (R2) — "
                           "gbnf nao verificavel => fail-closed")
    return compilar((SKILL_DIR / "schema.gbnf").read_text(encoding="utf-8"))


# ══ sanidade de texto — saida ASCII puro (o dialeto nao tem escape \\u) ════════
def _san(obj):
    if isinstance(obj, str):
        return obj.encode("ascii", "backslashreplace").decode("ascii")
    if isinstance(obj, (date, datetime)):        # _env recebe `hoje` como date
        return obj.isoformat()                   # p/ JSON; senao TypeError no dump
    if isinstance(obj, dict):
        return {k: _san(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_san(v) for v in obj]
    return obj


def _dumps(obj, chaves_ordenadas=False):
    return json.dumps(obj, ensure_ascii=True, sort_keys=chaves_ordenadas,
                      separators=(",", ":"))


# ══ sidecar .usage.json — leitura, serializacao atomica, integridade ══════════
def _caminho_uso(skills_dir: Path, skill: str) -> Path:
    return skills_dir / skill / ".usage.json"


def _ler_uso(path: Path):
    """dict do sidecar ou None (ausente). JSON invalido => ValueError (fail-closed)."""
    if not path.is_file():
        return None
    try:
        reg = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ValueError("usage_corrompido:%s:%s" % (path.parent.name, e)) from None
    if not isinstance(reg, dict):
        raise ValueError("usage_nao_e_objeto:%s" % path.parent.name)
    return reg


def _novo(skill: str, hoje: str) -> dict:
    return {"skill": skill, "view_count": 0, "use_count": 0, "patch_count": 0,
            "primeiro_evento": hoje, "ultimo_evento": hoje, "last_used_at": None,
            "state": "active", "pinned": False, "arquivado_em": None,
            "historico": []}


def _serializar(reg: dict):
    """(texto, truncado). Round-trip <= LIMITE_USO_BYTES; se estourar, trunca o
    HISTORICO preservando contadores/state/pinned/timestamps (nunca o nucleo)."""
    base = dict(reg)
    hist = list(base.get("historico") or [])
    txt = _dumps({**base, "historico": hist}, chaves_ordenadas=True)
    truncado = False
    while len(txt.encode("utf-8")) > LIMITE_USO_BYTES and hist:
        hist = hist[len(hist) // 2:]          # derruba a metade mais antiga
        truncado = True
        txt = _dumps({**base, "historico": hist}, chaves_ordenadas=True)
    if len(txt.encode("utf-8")) > LIMITE_USO_BYTES:
        nucleo = {k: v for k, v in base.items() if k != "historico"}
        txt = _dumps(nucleo, chaves_ordenadas=True)
        truncado = True
        if len(txt.encode("utf-8")) > LIMITE_USO_BYTES:
            raise ValueError("integridade_30k:%s:core_gt_30k" % base.get("skill"))
    # round-trip: reload + re-serializa precisa continuar <= 30k (criterio)
    volta = json.loads(txt)
    if len(_dumps(volta, chaves_ordenadas=True).encode("utf-8")) > LIMITE_USO_BYTES:
        raise ValueError("integridade_30k:%s:roundtrip_gt_30k" % base.get("skill"))
    return txt, truncado


def _salvar_uso(path: Path, reg: dict) -> bool:
    """Escrita atomica tmp+rename no MESMO dir (alvo nunca meio-escrito)."""
    txt, truncado = _serializar(reg)
    tmp = path.with_name(".%s.tmp.%d" % (path.name, os.getpid()))
    tmp.write_text(txt, encoding="utf-8")
    os.replace(tmp, path)
    return truncado


# ══ ledger de transicoes (JSONL append-only, no proprio dir da skill) ═════════
def _path_ledger(override) -> Path:
    return Path(override) if override else (SKILL_DIR / "ledger.jsonl")


def _ledger(ledger_path: Path, skill: str, de: str, para: str, comando: str) -> None:
    linha = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "skill": skill, "de": de, "para": para, "comando": comando}
    with open(ledger_path, "a", encoding="utf-8") as f:
        f.write(_dumps(linha, chaves_ordenadas=True) + "\n")


def _ledger_linhas(ledger_path: Path) -> int:
    if not ledger_path.is_file():
        return 0
    with open(ledger_path, encoding="utf-8") as f:
        return sum(1 for l in f if l.strip())


# ══ estado derivado — deterministico, SEM relogio proprio (agora e' argumento) ═
def _estado(reg, hoje: date):
    """(state, dias_sem_uso, carencia). Pinned > carencia > 30d > 14d."""
    if reg is None:
        return "nao_rastreada", None, False
    base = reg.get("last_used_at") or reg.get("primeiro_evento") or hoje.isoformat()
    try:
        dias = (hoje - date.fromisoformat(base[:10])).days
    except ValueError:
        return "nao_rastreada", None, False
    carencia = int(reg.get("use_count", 0)) == 0
    if reg.get("pinned"):
        return "active", dias, carencia        # pinned: transicao pulada
    if carencia:
        return "active", dias, True            # sem uso registrado => floor
    if dias >= ARQUIVO_DIAS:
        return "arquivo_proposto", dias, False
    if dias >= STALE_DIAS:
        return "stale", dias, False
    return "active", dias, False


def _descobrir_skills(skills_dir: Path):
    if not skills_dir.is_dir():
        return []
    saida = []
    for e in sorted(skills_dir.iterdir()):
        if not e.is_dir() or e.name in _NAO_SKILL or e.name.startswith("."):
            continue
        if (e / "SKILL.md").is_file() or (e / ".usage.json").is_file():
            saida.append(e.name)
    return saida


def _linha(skill: str, skills_dir: Path, hoje: date):
    path = _caminho_uso(skills_dir, skill)
    reg = _ler_uso(path)                       # ValueError propagada p/ main
    state, dias, _ = _estado(reg, hoje)
    if reg is None:
        return {"skill": skill, "view": 0, "use": 0, "patch": 0,
                "ultimo_evento": None, "dias": None, "state": "nao_rastreada",
                "pinned": False,
                "proposta": (skills_dir / skill / PROPOSTA).is_file(),
                "bytes": 0}
    return {"skill": skill,
            "view": int(reg.get("view_count", 0)),
            "use": int(reg.get("use_count", 0)),
            "patch": int(reg.get("patch_count", 0)),
            "ultimo_evento": reg.get("ultimo_evento"),
            "dias": dias, "state": state,
            "pinned": bool(reg.get("pinned")),
            "proposta": (skills_dir / skill / PROPOSTA).is_file(),
            "bytes": path.stat().st_size}


def _varrer(skills_dir: Path, hoje: date):
    """Todas as skills + listas de curadoria. ValueError propagada (fail-closed)."""
    linhas, stale, arquivo, pinned, carencia = [], [], [], [], []
    for skill in _descobrir_skills(skills_dir):
        ln = _linha(skill, skills_dir, hoje)
        linhas.append(ln)
        if ln["state"] == "nao_rastreada":
            continue
        reg = _ler_uso(_caminho_uso(skills_dir, skill))
        _, _, care = _estado(reg, hoje)
        if ln["pinned"]:
            pinned.append(skill)
        if care:
            carencia.append(skill)
        elif ln["state"] == "stale":
            stale.append(skill)
        elif ln["state"] == "arquivo_proposto":
            arquivo.append(skill)
            stale.append(skill)      # 30d tambem passa do limiar de 14d
    return linhas, stale, arquivo, pinned, carencia


# ══ envelope (ordem das chaves = ordem do root no schema.gbnf) ════════════════
def _env(comando, skill, motivo, hoje, skills_dir, linhas, stale, arquivo,
         pinned, carencia, ledger, ledger_linhas, truncado, erros):
    return {"exit_status": "failed" if erros else "ok",
            "comando": comando, "skill": skill, "motivo": motivo,
            "hoje": hoje, "skills_dir": str(skills_dir),
            "linhas": linhas, "stale": stale, "arquivo": arquivo,
            "pinned": pinned, "carencia": carencia,
            "ledger": str(ledger), "ledger_linhas": ledger_linhas,
            "truncado": truncado, "erros": erros}


# ══ comandos ═════════════════════════════════════════════════════════════════
def _validar_skill(skill: str, erros):
    if not RE_SKILL.match(skill or ""):
        erros.append("skill_nome_invalido:%r" % skill)
        return False
    return True


def cmd_registrar(args, hoje: date) -> dict:
    erros, truncado = [], False
    skills_dir = Path(args.skills_dir)
    alvo = skills_dir / args.skill
    if not _validar_skill(args.skill, erros):
        return _env("registrar", args.skill, "nome de skill invalido (anti path-traversal)",
                    hoje, skills_dir, [], [], [], [], [], _path_ledger(args.ledger),
                    _ledger_linhas(_path_ledger(args.ledger)), False, erros)
    if not alvo.is_dir() or not (alvo / "SKILL.md").is_file():
        erros.append("skill_dir_inexistente:%s" % args.skill)
        return _env("registrar", args.skill, "skill nao existe — nada escrito (fail-closed)",
                    hoje, skills_dir, [], [], [], [], [], _path_ledger(args.ledger),
                    _ledger_linhas(_path_ledger(args.ledger)), False, erros)

    data = date.fromisoformat(args.em) if args.em else hoje
    data_iso = data.isoformat()
    path = _caminho_uso(skills_dir, args.skill)
    try:
        reg = _ler_uso(path) or _novo(args.skill, hoje.isoformat())
    except ValueError as e:
        return _env("registrar", args.skill, "sidecar corrompido — nada escrito",
                    hoje, skills_dir, [], [], [], [], [], _path_ledger(args.ledger),
                    _ledger_linhas(_path_ledger(args.ledger)), False, [str(e)])

    antes, _, _ = _estado(reg, hoje)
    reg["%s_count" % args.evento] = int(reg.get("%s_count" % args.evento, 0)) + 1
    reg["ultimo_evento"] = data_iso
    if args.evento in ("use", "patch"):
        reg["last_used_at"] = data_iso          # view nao renovar o uso
    reg["historico"] = (list(reg.get("historico") or []) +
                        [{"ts": data_iso, "evento": args.evento}])[-HIST_MAX:]
    depois, _, _ = _estado(reg, hoje)
    reg["state"] = depois
    try:
        truncado = _salvar_uso(path, reg)
    except ValueError as e:
        erros.append(str(e))
        return _env("registrar", args.skill, "integridade violada — nada escrito",
                    hoje, skills_dir, [], [], [], [], [], _path_ledger(args.ledger),
                    _ledger_linhas(_path_ledger(args.ledger)), False, erros)

    if depois != antes:
        _ledger(_path_ledger(args.ledger), args.skill, antes, depois, "registrar")
    linhas = [_linha(args.skill, skills_dir, hoje)]
    return _env("registrar", args.skill,
                "evento %s registrado em %s (state %s -> %s)"
                % (args.evento, path.name, antes, depois),
                hoje, skills_dir, linhas, [], [], [], [],
                _path_ledger(args.ledger),
                _ledger_linhas(_path_ledger(args.ledger)), truncado, erros)


def cmd_listar(args, hoje: date) -> dict:
    erros, skills_dir = [], Path(args.skills_dir)
    try:
        linhas, stale, arquivo, pinned, carencia = _varrer(skills_dir, hoje)
    except ValueError as e:
        erros.append(str(e))
        linhas, stale, arquivo, pinned, carencia = [], [], [], [], []
    return _env("listar", None, "tabela por skill (%d skills)" % len(linhas),
                hoje, skills_dir, linhas, stale, arquivo, pinned, carencia,
                _path_ledger(args.ledger),
                _ledger_linhas(_path_ledger(args.ledger)), False, erros)


def cmd_auditoria(args, hoje: date) -> dict:
    """Scanner de curadoria: aplica as transicoes 14d/30d (somente sidecar+ledger)
    e devolve quais passam, quais pinned, quais em carencia. NUNCA apaga nada."""
    erros, skills_dir, ledger = [], Path(args.skills_dir), _path_ledger(args.ledger)
    try:
        linhas, stale, arquivo, pinned, carencia = _varrer(skills_dir, hoje)
    except ValueError as e:
        erros.append(str(e))
        linhas, stale, arquivo, pinned, carencia = [], [], [], [], []

    truncado = False
    if not erros:
        for skill in list(stale) + [s for s in pinned if s not in stale]:
            path = _caminho_uso(skills_dir, skill)
            try:
                reg = _ler_uso(path)
            except ValueError as e:
                erros.append(str(e)); continue
            if reg is None:
                continue
            antes = reg.get("state", "active")
            depois, _, _ = _estado(reg, hoje)
            if depois != antes:
                reg["state"] = depois
                if depois == "arquivo_proposto":
                    reg["arquivado_em"] = hoje.isoformat()
                try:
                    truncado = _salvar_uso(path, reg) or truncado
                except ValueError as e:
                    erros.append(str(e)); continue
                _ledger(ledger, skill, antes, depois, "auditoria")
    linhas = [_linha(s, skills_dir, hoje) if not erros else l
              for s, l in zip([x["skill"] for x in linhas], linhas)] or linhas
    return _env("auditoria", None,
                "stale>=%dd:%d arquivo>=%dd:%d pinned:%d carencia:%d"
                % (STALE_DIAS, len(stale), ARQUIVO_DIAS, len(arquivo),
                   len(pinned), len(carencia)),
                hoje, skills_dir, linhas, stale, arquivo, pinned, carencia,
                ledger, _ledger_linhas(ledger), truncado, erros)


def cmd_pin(args, marcar: bool) -> dict:
    comando = "pin" if marcar else "unpin"
    erros, skills_dir, ledger = [], Path(args.skills_dir), _path_ledger(args.ledger)
    if not _validar_skill(args.skill, erros):
        return _env(comando, args.skill, "nome invalido", hoje := date.today(),
                    skills_dir, [], [], [], [], [], ledger, _ledger_linhas(ledger),
                    False, erros)
    path = _caminho_uso(skills_dir, args.skill)
    if not (skills_dir / args.skill).is_dir():
        erros.append("skill_dir_inexistente:%s" % args.skill)
        return _env(comando, args.skill, "skill nao existe — nada escrito",
                    date.today(), skills_dir, [], [], [], [], [], ledger,
                    _ledger_linhas(ledger), False, erros)
    try:
        reg = _ler_uso(path) or _novo(args.skill, date.today().isoformat())
    except ValueError as e:
        return _env(comando, args.skill, "sidecar corrompido — nada escrito",
                    date.today(), skills_dir, [], [], [], [], [], ledger,
                    _ledger_linhas(ledger), False, [str(e)])
    antes = bool(reg.get("pinned"))
    if antes == marcar:
        return _env(comando, args.skill,
                    "ja estava %s (no-op, ledger intocado)" % ("pinned" if marcar else "livre"),
                    date.today(), skills_dir, [_linha(args.skill, skills_dir, date.today())],
                    [], [], [args.skill] if marcar else [], [], ledger,
                    _ledger_linhas(ledger), False, erros)
    reg["pinned"] = marcar
    reg["state"], _, _ = _estado(reg, date.today())
    try:
        truncado = _salvar_uso(path, reg)
    except ValueError as e:
        erros.append(str(e)); truncado = False
    if not erros:
        _ledger(ledger, args.skill, "pinned=%s" % str(antes).lower(),
                "pinned=%s" % str(marcar).lower(), comando)
    ln = _linha(args.skill, skills_dir, date.today())
    return _env(comando, args.skill,
                "%s %s" % (args.skill, "pinado — nunca vira stale/arquivo"
                           if marcar else "despinado — volta ao ciclo 14d/30d"),
                date.today(), skills_dir, [ln], [], [],
                [args.skill] if ln["pinned"] else [], [], ledger,
                _ledger_linhas(ledger), truncado, erros)


def cmd_arquivar(args, hoje: date) -> dict:
    """MARCA proposta-archive.md na skill (humano decide a remocao). Auto-delete
    proibido: o dir da skill fica 100% intacto; pinned recusa a marcacao."""
    erros, skills_dir, ledger = [], Path(args.skills_dir), _path_ledger(args.ledger)
    if not _validar_skill(args.skill, erros):
        return _env("arquivar", args.skill, "nome invalido", hoje, skills_dir,
                    [], [], [], [], [], ledger, _ledger_linhas(ledger), False, erros)
    dir_skill = skills_dir / args.skill
    if not dir_skill.is_dir():
        erros.append("skill_dir_inexistente:%s" % args.skill)
        return _env("arquivar", args.skill, "skill nao existe — nada escrito",
                    hoje, skills_dir, [], [], [], [], [], ledger,
                    _ledger_linhas(ledger), False, erros)
    path = _caminho_uso(skills_dir, args.skill)
    try:
        reg = _ler_uso(path)
    except ValueError as e:
        erros.append(str(e)); reg = None
    if reg is not None and reg.get("pinned"):
        erros.append("skill_pinned:%s:pinned_nao_arquiva" % args.skill)
        return _env("arquivar", args.skill, "pinned recusa marcacao de arquivo",
                    hoje, skills_dir, [_linha(args.skill, skills_dir, hoje)],
                    [], [], [args.skill], [], ledger, _ledger_linhas(ledger),
                    False, erros)

    marca = dir_skill / PROPOSTA
    if marca.is_file():
        motivo, truncado = "proposta ja marcada (no-op, conteudo intacto)", False
    else:
        _, dias, _ = _estado(reg, hoje)
        marca.write_text(
            "# proposta de arquivo — %s\n\n"
            "Marcado por skill-curadoria em %s (%s dias sem uso, limiar %dd).\n"
            "ESTE E' UMA PROPOSTA: ninguem auto-deleta. A remocao/movecao da skill "
            "e decisao humana (reverta com `unpin`+remocao desta marca ou delete "
            "manual do dir).\n"
            % (args.skill, hoje.isoformat(), dias if dias is not None else "?",
               ARQUIVO_DIAS), encoding="utf-8")
        motivo = "PROPOSTA marcada em %s (skill dir intacta)" % PROPOSTA
        truncado = False
        if reg is not None:
            antes = reg.get("state", "active")
            reg["state"] = "arquivo_proposto"
            reg["arquivado_em"] = hoje.isoformat()
            try:
                truncado = _salvar_uso(path, reg)
                if antes != "arquivo_proposto":
                    _ledger(ledger, args.skill, antes, "arquivo_proposto", "arquivar")
            except ValueError as e:
                erros.append(str(e))
    return _env("arquivar", args.skill, motivo, hoje, skills_dir,
                [_linha(args.skill, skills_dir, hoje)], [], [args.skill], [], [],
                ledger, _ledger_linhas(ledger), truncado, erros)


# ══ selftest — prova do contrato em FIXTURE /tmp (skills reais intactas) ══════
def cmd_selftest(args, hoje: date) -> dict:
    import shutil
    import tempfile
    erros = []
    raiz = Path(tempfile.mkdtemp(prefix="sc-", dir="/tmp/opencode"
                                 if Path("/tmp/opencode").is_dir() else None))
    skills_dir = raiz / "skills"
    ledger = raiz / "ledger.jsonl"
    try:
        for nome in ("alpha", "beta", "gamma", "delta", "epsilon"):
            d = skills_dir / nome
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text("---\nname: %s\n---\n" % nome,
                                        encoding="utf-8")

        def run(argv):
            a = argparse.Namespace(skills_dir=str(skills_dir),
                                   ledger=str(ledger), em=None)
            ns = _parse(argv, a)
            if ns is None:
                erros.append("parse_falhou:%s" % " ".join(argv)); return None
            if ns[0] == "registrar":
                return cmd_registrar(ns[1], hoje)
            if ns[0] == "listar":
                return cmd_listar(ns[1], hoje)
            if ns[0] == "auditoria":
                return cmd_auditoria(ns[1], hoje)
            if ns[0] == "pin":
                return cmd_pin(ns[1], True)
            if ns[0] == "unpin":
                return cmd_pin(ns[1], False)
            if ns[0] == "arquivar":
                return cmd_arquivar(ns[1], hoje)
            erros.append("cmd_desconhecido:%s" % ns[0]); return None

        def check(cond, msg):
            if not cond:
                erros.append(msg)

        q15 = (hoje - __import__("datetime").timedelta(days=15)).isoformat()
        q35 = (hoje - __import__("datetime").timedelta(days=35)).isoformat()

        # CASO 1: registrar -> listar — 2 uses 15 dias atras => stale
        run(["registrar", "use", "alpha", "--em", q15])
        run(["registrar", "use", "alpha", "--em", q15])
        rel = run(["listar"])
        a = next((l for l in rel["linhas"] if l["skill"] == "alpha"), None)
        check(a is not None and a["use"] == 2, "alpha.use!=2 (%r)" % (a,))
        check("alpha" in rel["stale"], "alpha 15d deveria estar em stale")
        check(a and a["state"] == "stale", "alpha.state!=stale (%r)" % (a,))

        # CASO 2: 2 pins nunca stale (mesmo com uso velho)
        for nome in ("beta", "gamma"):
            run(["registrar", "use", nome, "--em", q35])
            run(["registrar", "use", nome, "--em", q35])
            run(["pin", nome])
        aud = run(["auditoria"])
        check("beta" in aud["pinned"] and "gamma" in aud["pinned"],
              "beta/gamma deveriam estar pinned (%r)" % aud["pinned"])
        check("beta" not in aud["stale"] and "gamma" not in aud["stale"],
              "pinned NAO pode estar stale (%r)" % aud["stale"])
        check("beta" not in aud["arquivo"] and "gamma" not in aud["arquivo"],
              "pinned NAO pode estar em arquivo (%r)" % aud["arquivo"])

        # CASO 3: 35d sem pin => arquivo_proposto; 30d limiar
        run(["registrar", "use", "epsilon", "--em", q35])
        aud = run(["auditoria"])
        check("epsilon" in aud["arquivo"], "epsilon 35d deveria passar 30d")
        check((skills_dir / "epsilon" / ".usage.json").is_file(),
              "epsilon sidecar sumiu")

        # CASO 4: arquivar = MARCA, nunca delete
        run(["arquivar", "epsilon"])
        check((skills_dir / "epsilon" / PROPOSTA).is_file(),
              "proposta-archive.md nao marcada")
        check((skills_dir / "epsilon" / "SKILL.md").is_file(),
              "AUTO-DELETE DETECTADO: SKILL.md de epsilon sumiu")
        r = run(["arquivar", "beta"])       # pinned recusa
        check(r and r["exit_status"] == "failed", "arquivar pinned deveria falhar")
        check(not (skills_dir / "beta" / PROPOSTA).is_file(),
              "beta pinned foi marcado")

        # CASO 5: carencia — use_count==0 nunca vai p/ stale/arquivo
        run(["registrar", "view", "delta"])
        aud = run(["auditoria"])
        check("delta" in aud["carencia"], "delta sem use deveria estar em carencia")
        check("delta" not in aud["stale"] and "delta" not in aud["arquivo"],
              "carencia nao pode ir p/ stale/arquivo")

        # CASO 6: integridade 30k com historico inflado
        p = skills_dir / "alpha" / ".usage.json"
        check(p.is_file(), "alpha sem sidecar apos registrar (fixture nao escrita)")
        if p.is_file():
            reg = json.loads(p.read_text(encoding="utf-8"))
            reg["historico"] = [{"ts": "2026-01-01", "evento": "view"}] * 5000
            txt, trunc = _serializar(reg)
            check(len(txt.encode()) <= LIMITE_USO_BYTES, "roundtrip > 30k")
            check(trunc, "historico inflado deveria truncar")
            volta = json.loads(txt)
            check(volta.get("use_count") == 2 and volta.get("pinned") is False,
                  "truncacao perdeu o nucleo (contadores/pinned)")

        # CASO 7: skill inexistente => failed, nada escrito
        r = run(["registrar", "use", "fantasma"])
        check(r and r["exit_status"] == "failed", "skill fantasma deveria falhar")
        check(not (skills_dir / "fantasma").exists(), "criou skill fantasma")

        # CASO 8: self-gate do envelope real
        env = run(["listar"])
        saida = _dumps(_san(env))
        check(_grammar().match(saida), "envelope fora do schema.gbnf")

        check(_ledger_linhas(ledger) > 0, "ledger vazio (transicoes nao logadas)")
    finally:
        shutil.rmtree(raiz, ignore_errors=True)

    return _env("selftest", None,
                "fixture /tmp: %d caso(s) falhou(m)" % len(erros)
                if erros else "8 casos do contrato em fixture /tmp — VERDE",
                hoje, skills_dir, [], [], [], [], [], _path_ledger(args.ledger),
                _ledger_linhas(_path_ledger(args.ledger)), False, erros)


# ══ CLI ══════════════════════════════════════════════════════════════════════
def _parse(argv, base):
    """Interpreta argv p/ (comando, namespace). None = argparse ja errou/exits."""
    ap = argparse.ArgumentParser(
        prog="mecanica.py",
        description="skill-curadoria: tracking de uso (.usage.json view/use/patch) "
                    "+ ciclo active->stale(14d)->arquivo(30d) + pin + ledger; "
                    "NUNCA auto-delete. Saida: 1 linha JSON, exit_status 1a chave.")
    # default None (NAO o canonico): senao o merge de `base` logo abaixo nunca
    # aplica o skills-dir da fixture — getattr(ns,k) nao seria None. Bug medido:
    # selftest rodava contra o skills dir REAL e o sidecar da fixture nunca era
    # escrito (FileNotFoundError no CASO 6).
    ap.add_argument("--skills-dir", default=None,
                    help="dir de skills (default: canonico da casa)")
    ap.add_argument("--ledger", default=None,
                    help="arquivo do ledger de transicoes (default: skill dir)")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("registrar", help="registra view|use|patch numa skill")
    p.add_argument("evento", choices=EVENTOS)
    p.add_argument("skill")
    p.add_argument("--em", default=None, help="data ISO do evento (default: hoje)")

    sub.add_parser("listar", help="tabela por skill (read-only)")
    sub.add_parser("auditoria", help="scanner 14d/30d/pinned/carencia + ledger")
    sub.add_parser("scanner", help="alias de auditoria")

    p = sub.add_parser("pin", help="fixa skill — nunca vira stale/arquivo")
    p.add_argument("skill")
    p = sub.add_parser("unpin", help="devolve skill ao ciclo 14d/30d")
    p.add_argument("skill")
    p = sub.add_parser("arquivar", help="MARCA proposta-archive.md (nunca delete)")
    p.add_argument("skill")
    sub.add_parser("selftest", help="prova do contrato em fixture /tmp")

    try:
        ns = ap.parse_args(argv)
    except SystemExit as e:
        if e.code in (0, None):
            return "help", None
        return "erro", None
    if ns.cmd is None:
        ap.print_help(sys.stdout)
        return "help", None
    for k, v in vars(base).items():
        if not hasattr(ns, k) or getattr(ns, k) is None:
            setattr(ns, k, v)
    if getattr(ns, "skills_dir", None) is None:      # nem base nem argv
        ns.skills_dir = str(SKILLS_DIR_CANONICO)
    return ns.cmd, ns


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    base = argparse.Namespace(skills_dir=str(SKILLS_DIR_CANONICO), ledger=None,
                              em=None)
    cmd, args = _parse(argv, base)
    if cmd == "help":
        return 0
    if cmd == "erro":
        return 2
    # `--em` = data DO EVENTO (backdate p/ testes), NAO a referencia. A
    # referencia e sempre a data real: calcular o estado contra o dia do
    # evento faria `registrar use X --em <hoje-15d>` persistir state=active.
    hoje = date.today()
    if getattr(args, "em", None):
        try:
            date.fromisoformat(args.em)
        except ValueError:
            print("ERRO(2): --em invalido, use YYYY-MM-DD", file=sys.stderr)
            return 2
    skills_dir = Path(args.skills_dir)
    if not skills_dir.is_dir():
        print("ERRO(2): skills-dir nao existe: %s" % skills_dir, file=sys.stderr)
        return 2

    try:
        if cmd == "registrar":
            env = cmd_registrar(args, hoje)
        elif cmd == "listar":
            env = cmd_listar(args, hoje)
        elif cmd in ("auditoria", "scanner"):
            env = cmd_auditoria(args, hoje)
        elif cmd == "pin":
            env = cmd_pin(args, True)
        elif cmd == "unpin":
            env = cmd_pin(args, False)
        elif cmd == "arquivar":
            env = cmd_arquivar(args, hoje)
        elif cmd == "selftest":
            env = cmd_selftest(args, hoje)
        else:                                             # pragma: no cover
            print("ERRO(2): comando desconhecido", file=sys.stderr)
            return 2
    except ValueError as e:
        env = _env(str(cmd), None, "falha fail-closed", hoje.isoformat(),
                   skills_dir, [], [], [], [], [],
                   _path_ledger(args.ledger), 0, False, [str(e)])
    except Exception as e:                          # noqa: BLE001 — contrato:
        # o stdout SEMPRE e 1 linha JSON com exit_status 1a chave; um crash
        # sem JSON e pior que um failed tipado (exit 1, erro bruto em erros[]).
        env = _env(str(cmd), None, "excecao inesperada — fail-closed",
                   hoje.isoformat(), skills_dir, [], [], [], [], [],
                   _path_ledger(args.ledger), 0, False,
                   ["excecao:%s:%s" % (type(e).__name__, e)])

    saida = _dumps(_san(env))               # 1 linha; exit_status = 1a chave
    try:
        grammar = _grammar()
    except Exception as e:                                  # noqa: BLE001
        print("ERRO(3): schema.gbnf nao compilavel (%s) — nada impresso" % e,
              file=sys.stderr)
        return 3
    if not grammar.match(saida):
        print("ERRO(3): saida violou schema.gbnf — bug proprio, JSON suprimido",
              file=sys.stderr)
        return 3
    print(saida)
    return 0 if env["exit_status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
