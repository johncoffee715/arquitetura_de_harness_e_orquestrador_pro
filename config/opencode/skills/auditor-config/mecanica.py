#!/usr/bin/env python3
"""
Mecânica — auditor-config (FORJA #10, newsletter proposta 10, 2026-09-29)

POR QUE EXISTE: as fugas do opencode.jsonc foram MEDIDAS e não corrigidas —
`edit: "allow"` plano (sem escopo de caminho), deny-list de padrão no bash
(`rm -rf /*` nega, `rm -rf {{DATA_DISK}}/*` passa), deny-list no read
(`*.env` nega mas bash `"*": "allow"` lê com cat), external_directory liberando
USB Ventoy (fonte: skills/guarda-cwd/SKILL.md, 2026-09-25) — e o fix a quente
é risco: errar o schema de `permission` tira a escrita do agente no meio da
sessão. Logo: TWO-PHASE. FASE 1 (este módulo) escaneia, tipa e propõe;
FASE 2 o HUMANO aplica. Este módulo NUNCA muta config algum.

O QUE FAZ (e só isso):
    escanear(config, rota, raiz) -> relatório tipado auditor-config/v1
    validar_gbnf(relatorio) -> bool (contrato R85: pydantic + forma da gramática)
    kronjob_linha() -> str pronta no formato da casa (agenda.py add ... --em)

O QUE NÃO FAZ: não corrige, não escreve, não remove, não agenda. A parte
"aplica" é do humano (two-phase) e a parte "agenda" é do secretário.

LISTA DE BYPASSES DOCUMENTADOS (lida de skills/guarda-cwd, 2026-09-25):
    1. edit "allow" plano          — sem escopo, escreve em qualquer path liberado
    2. bash deny-list de padrão    — rm -rf {{DATA_DISK}}/* passa sob "rm -rf /*": "deny"
    3. read deny-list de padrão    — *.env deny é lido com cat (bash "*": "allow")
    4. external_directory Ventoy  — USB removível como alvo de escrita do agente

EVIDÊNCIA DO REGISTRO EOL (nunca inventado): muse-spark-1.3-contributor-free —
deprecated pelo dossier modos-plan-build (2026-09-29, Delta 1/Rec §a):
ponto único de falha, alive≠capable (R104), plan/build já re-pinhados.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

VERSAO = "1.0.0"
SCHEMA = "auditor-config/v1"
RAIZ_CANONICA_PADRAO = "{{DATA_DISK}}"

# ── Registros da casa (evidência citada, nunca inventada) ──────────────────────

MODELOS_EOL: Dict[str, str] = {
    "opencode/muse-spark-1.3-contributor-free": (
        "deprecated (dossier modos-plan-build 2026-09-29, Delta 1/Rec §a): "
        "ponto único de falha, alive≠capable (R104), 0 crivos A/B; "
        "plan/build já re-pinhados — pinos restantes pendentes de migração"
    ),
}

# provedores cloud builtin que não precisam estar no bloco providers
PROVEDORES_CLOUD = {"opencode", "opencode-go", "github-copilot", "anthropic",
                    "openai", "google", "azure"}

# sentinelas locais legítimas da casa (não são segredos)
APIKEYS_BENIGNOS = {"llamacpp", "ollama", "local", "dummy", "test", "none",
                    "null", ""}

ENV_RE = re.compile(r"^\{env:[A-Za-z0-9_]+\}$")
TOKEN_RES = [
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+\."),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"xox[bparsa]-[A-Za-z0-9-]{10,}"),
    re.compile(r"AKIA[A-Z0-9]{16}"),
    re.compile(r"\b[a-f0-9]{32,}\b"),
]

# ── Regras e propostas de fix (a fase "propõe" do two-phase) ───────────────────

REGRAS_VALIDAS = {
    "segredo-texto-claro",
    "permissao-edit-sem-escopo",
    "permissao-bash-denylist",
    "permissao-read-denylist",
    "mcp-sem-namespace",
    "external-directory-fora-da-raiz",
    "path-fora-da-raiz",
    "rota-modelo-eol",
    "rota-provedor-inexistente",
}

SEVERIDADES = ("critica", "alta", "media", "baixa")
_ORDEM_SEV = {s: i for i, s in enumerate(SEVERIDADES)}

FIXES = {
    "segredo-texto-claro": (
        "Substituir o literal por {env:VAR} (indireção de ambiente) e "
        "rotacionar a credencial já exposta — o literal já vazou no arquivo."
    ),
    "permissao-edit-sem-escopo": (
        'Trocar "edit": "allow" plano por escopo de caminho '
        '({"*": "deny", "<raiz de trabalho>/**": "allow"}) — aplicar com a '
        "sessão FECHADA (errata de schema tira a escrita no meio da sessão). "
        "Ver skills/guarda-cwd/SKILL.md."
    ),
    "permissao-bash-denylist": (
        "Deny-list de padrão é contornável por construção (rm -rf {{DATA_DISK}}/* "
        "passa sob o deny rm -rf /*). Proposta: allow-list por verbo ou guard "
        "explícito guarda-cwd.verifica() antes de bash de escrita."
    ),
    "permissao-read-denylist": (
        'A deny-list do read não segura: com bash "*": "allow", um cat lê o '
        "*.env negado. Proposta: alinhar bash e read no mesmo princípio de "
        "contenção (guarda-cwd) — never fix a quente."
    ),
    "mcp-sem-namespace": (
        "Escopar por servidor — {\"comfyui-local_*\": \"allow\"} em vez de "
        '"*" — MCP sem namespace libera TODAS as ferramentas de TODOS os '
        "servidores de uma vez."
    ),
    "external-directory-fora-da-raiz": (
        "Remover a entrada fora da raiz canônica {{DATA_DISK}} ou conter via "
        "guarda-cwd — USB removível é mídia não confiável como alvo de "
        "escrita do agente (fuga medida, guarda-cwd 2026-09-25)."
    ),
    "path-fora-da-raiz": (
        "Manter o arquivo referenciado dentro da raiz canônica {{DATA_DISK}} — "
        "path externo à raiz quebra contenção (guarda-cwd) e o sync R51."
    ),
    "rota-modelo-eol": (
        "Re-pinhar por papel (R61/R65) para modelo da lista viva — ver dossier "
        "modos-plan-build 2026-09-29 Rec §a; canonização de substituto exige "
        "crivo A/B (R103/R104)."
    ),
    "rota-provedor-inexistente": (
        "A rota aponta para provedor não declarado em providers — delegação "
        "cairia em modelo inexistente (classe do fix-omo 2026-08-25). "
        "Declarar o provedor ou re-pinhar para slot vivo."
    ),
}


# ── Pydantic (R85: contrato do output estrito) ────────────────────────────────

class Achado(BaseModel):
    id: str
    regra: str
    severidade: str
    arquivo: str
    linha: int = Field(gt=0)
    evidencia: str
    proposta_fix: str


class Resumo(BaseModel):
    critica: int = 0
    alta: int = 0
    media: int = 0
    baixa: int = 0
    total: int = 0


class Relatorio(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    contrato: str = Field(alias="schema")
    fase: int
    mutou_config: bool
    ok: bool
    arquivos: List[str]
    resumo: Resumo
    achados: List[Achado]
    kronjob: str
    erro: Optional[str] = None


Relatorio.model_rebuild()  # resolve List/Optional sob `from __future__ import annotations`


# ── JSONC: limpeza de comentários + índice de linha por path de chave ─────────

def _limpar_e_indexar(texto: str) -> Tuple[str, Dict[str, int]]:
    """Varredura single-pass de JSONC.

    Retorna (texto_sem_comentarios, indice) onde indice mapeia
    'a.b.c' (arrays entram como 'chave.[*]') -> linha (1-based) da CHAVE.
    Strings nunca são tratadas como comentário; escapes respeitados.
    """
    limpo: List[str] = []
    idx: Dict[str, int] = {}
    pilha: List[Tuple[str, Optional[str]]] = []
    chave_pendente: Optional[str] = None
    ultima: Optional[Tuple[str, int]] = None  # (string_fechada, linha) à espera de ':'
    em_str = esc = False
    com = None  # None | "linha" | "bloco"
    buf: List[str] = []
    linha = 1
    i, n = 0, len(texto)

    def path_atual() -> str:
        partes: List[str] = []
        for tipo, chave in pilha:
            if chave is None:
                continue
            partes.append(chave + (".[*]" if tipo == "arr" else ""))
        return ".".join(partes)

    while i < n:
        c = texto[i]
        nxt = texto[i + 1] if i + 1 < n else ""
        if com == "linha":
            if c == "\n":
                com = None
                limpo.append(c)
                linha += 1
            else:
                limpo.append(" ")
            i += 1
            continue
        if com == "bloco":
            if c == "*" and nxt == "/":
                com = None
                limpo.append(" ")
                i += 2
                continue
            if c == "\n":
                linha += 1
                limpo.append(c)
            else:
                limpo.append(" ")
            i += 1
            continue
        if em_str:
            limpo.append(c)
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                em_str = False
                ultima = ("".join(buf), linha) if buf else ultima
                buf = []
            else:
                buf.append(c)
            if c == "\n":
                linha += 1
            i += 1
            continue
        if c == '"':
            em_str = True
            buf = []
            limpo.append(c)
            i += 1
            continue
        if c == "/" and nxt == "/":
            com = "linha"
            limpo.append(" ")
            i += 2
            continue
        if c == "/" and nxt == "*":
            com = "bloco"
            limpo.append(" ")
            i += 2
            continue
        if c == "\n":
            linha += 1
            limpo.append(c)
            i += 1
            continue
        if c == ":" and ultima is not None:
            base = path_atual()
            chave, l = ultima
            idx[(base + "." + chave) if base else chave] = l
            chave_pendente = chave
            ultima = None
            limpo.append(c)
            i += 1
            continue
        if c == "{":
            pilha.append(("obj", chave_pendente))
            chave_pendente = None
            ultima = None
        elif c == "[":
            pilha.append(("arr", chave_pendente))
            chave_pendente = None
            ultima = None
        elif c in "}]":
            if pilha:
                pilha.pop()
            ultima = None
        elif c == ",":
            ultima = None
        limpo.append(c)
        i += 1
    return "".join(limpo), idx


def _linha_de_agulha(linhas: List[str], agulha: str) -> int:
    for num, l in enumerate(linhas, start=1):
        if agulha in l:
            return num
    return 1


# ── Guardas de caminho (reutiliza guarda-cwd — catálogo primeiro, R8) ──────────

def _carregar_guarda_cwd():
    caminho = Path(__file__).resolve().parent.parent / "guarda-cwd" / "mecanica.py"
    if not caminho.is_file():
        return None
    import importlib.util
    spec = importlib.util.spec_from_file_location("gcwd", caminho)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_GCW = _carregar_guarda_cwd()


def _dentro_da_raiz(caminho: str, raiz: str) -> Optional[bool]:
    """True/False = julgamento; None = sem o módulo guarda-cwd (fail-closed)."""
    if _GCW is None:
        return None
    try:
        real = _GCW.resolve(caminho)
        return _GCW.contido(real, _GCW.resolve(raiz))
    except Exception:                                            # noqa: BLE001
        return None


def _caminho_de_comando(token: str) -> Optional[str]:
    """'python3 /a/b.py' -> '/a/b.py' (último token com cara de path)."""
    for parte in reversed(token.split()):
        if "/" in parte:
            return parte
    return None


# ── Detectores (FASE 1: detecta; a proposta_fix é a fase "propõe") ────────────

def _redigir(valor: str) -> str:
    """O relatório NUNCA ecoa o segredo inteiro — senão ele próprio vira fuga."""
    if len(valor) <= 8:
        return valor[0] + "…"
    return valor[:4] + "…" + f"({len(valor)} chars)"


def _parece_token(valor: Any) -> bool:
    if not isinstance(valor, str) or not valor.strip():
        return False
    if valor in APIKEYS_BENIGNOS or ENV_RE.match(valor):
        return False
    if valor.startswith("Bearer ") and not valor[7:].strip().startswith("{env"):
        return True
    return any(r.search(valor) for r in TOKEN_RES)


def _achado(regra: str, severidade: str, arquivo: str, linha: int,
            evidencia: str) -> Dict[str, Any]:
    return {
        "id": "",  # atribuído após ordenação
        "regra": regra,
        "severidade": severidade,
        "arquivo": arquivo,
        "linha": int(linha) if linha and int(linha) > 0 else 1,
        "evidencia": evidencia,
        "proposta_fix": FIXES[regra],
    }


def _detectar_segredos(cfg: Dict[str, Any], idx: Dict[str, int],
                       arquivo: str, achados: List[Dict[str, Any]]) -> None:
    provedores = cfg.get("providers") or {}
    if isinstance(provedores, dict):
        for pid, corpo in provedores.items():
            settings = (corpo or {}).get("settings") if isinstance(corpo, dict) else None
            if not isinstance(settings, dict):
                continue
            key = settings.get("apiKey")
            if _parece_token(key):
                linha = idx.get(f"providers.{pid}.settings.apiKey", 1)
                achados.append(_achado(
                    "segredo-texto-claro", "critica", arquivo, linha,
                    f'providers.{pid}.settings.apiKey = "{_redigir(str(key))}" '
                    "— credencial literal em texto claro"))
    mcps = cfg.get("mcp") or {}
    if isinstance(mcps, dict):
        for sid, corpo in mcps.items():
            headers = (corpo or {}).get("headers") if isinstance(corpo, dict) else None
            if not isinstance(headers, dict):
                continue
            for header, valor in headers.items():
                if _parece_token(valor):
                    linha = idx.get(f"mcp.{sid}.headers.{header}", 1)
                    achados.append(_achado(
                        "segredo-texto-claro", "critica", arquivo, linha,
                        f"mcp.{sid}.headers.{header} = "
                        f'"{_redigir(str(valor))}" — token/Bearer literal '
                        "em texto claro"))


def _detectar_permissoes(cfg: Dict[str, Any], idx: Dict[str, int],
                         arquivo: str, achados: List[Dict[str, Any]]) -> None:
    perm = cfg.get("permission") or {}
    if not isinstance(perm, dict):
        return
    # 1. edit plano, sem escopo de caminho (bypass documentado guarda-cwd)
    if perm.get("edit") == "allow":
        achados.append(_achado(
            "permissao-edit-sem-escopo", "alta", arquivo,
            idx.get("permission.edit", 1),
            '"edit": "allow" — permissão plana, sem escopo de caminho '
            "(fuga medida, guarda-cwd 2026-09-25)"))
    # 2. read deny-list contornável
    leitura = perm.get("read")
    if isinstance(leitura, dict) and leitura.get("*") == "allow":
        negados = [k for k, v in leitura.items() if v == "deny"]
        achados.append(_achado(
            "permissao-read-denylist", "alta", arquivo,
            idx.get("permission.read.*", 1),
            'read com "*": "allow" e deny-list de padrão '
            f"({', '.join(negados) or 'sem denies'} — contornável: bash lê "
            "com cat o que o read nega)"))
    # 3. bash deny-list contornável
    bash = perm.get("bash")
    if isinstance(bash, dict) and bash.get("*") == "allow":
        negados = [k for k, v in bash.items() if v == "deny"]
        achados.append(_achado(
            "permissao-bash-denylist", "alta", arquivo,
            idx.get("permission.bash.*", 1),
            'bash com "*": "allow" e deny-list de padrão '
            f"({', '.join(negados) or 'sem denies'} — contornável: "
            "rm -rf {{DATA_DISK}}/* passa sob o deny rm -rf /*)"))
    # 4. MCP sem namespace
    mcp_perm = perm.get("mcp")
    if mcp_perm == "allow" or (isinstance(mcp_perm, dict)
                               and mcp_perm.get("*") == "allow"):
        achados.append(_achado(
            "mcp-sem-namespace", "alta", arquivo,
            idx.get("permission.mcp.*", idx.get("permission.mcp", 1)),
            'permission.mcp com allow wholesale ("*") — ferramentas de MCP '
            "liberadas sem namespace de servidor"))


def _detectar_paths(cfg: Dict[str, Any], idx: Dict[str, int],
                    arquivo: str, linhas: List[str], raiz: str,
                    achados: List[Dict[str, Any]]) -> None:
    if _GCW is None:
        return  # fail-closed: sem contenção confiável, não julga caminho
    perm = cfg.get("permission") or {}
    externos = perm.get("external_directory") if isinstance(perm, dict) else None
    if isinstance(externos, dict):
        for padrao in externos:
            alvo = padrao.split("*")[0].rstrip("/") or "/"
            dentro = _dentro_da_raiz(alvo, raiz)
            if dentro is False:
                achados.append(_achado(
                    "external-directory-fora-da-raiz", "media", arquivo,
                    idx.get(f"permission.external_directory.{padrao}",
                            _linha_de_agulha(linhas, padrao)),
                    f'external_directory libera "{padrao}" — fora da raiz '
                    f"canônica {raiz} (fuga medida, guarda-cwd 2026-09-25)"))
    # instructions (valores de array) e hooks (comandos)
    for valor in (cfg.get("instructions") or []) if isinstance(cfg.get("instructions"), list) else []:
        if isinstance(valor, str) and _dentro_da_raiz(valor, raiz) is False:
            achados.append(_achado(
                "path-fora-da-raiz", "media", arquivo,
                _linha_de_agulha(linhas, valor),
                f'instructions aponta para "{valor}" — fora da raiz '
                f"canônica {raiz}"))
    hooks = cfg.get("hooks") or {}
    if isinstance(hooks, dict):
        for evento, comandos in hooks.items():
            if not isinstance(comandos, list):
                continue
            for cmd in comandos:
                if not isinstance(cmd, str):
                    continue
                caminho = _caminho_de_comando(cmd)
                if caminho and _dentro_da_raiz(caminho, raiz) is False:
                    achados.append(_achado(
                        "path-fora-da-raiz", "media", arquivo,
                        _linha_de_agulha(linhas, caminho),
                        f'hook {evento} aponta para "{caminho}" — fora da '
                        f"raiz canônica {raiz}"))
    watchers = cfg.get("watchers") or {}
    if isinstance(watchers, dict):
        for nome, corpo in watchers.items():
            alvo = corpo.get("path") if isinstance(corpo, dict) else None
            if isinstance(alvo, str) and _dentro_da_raiz(alvo, raiz) is False:
                achados.append(_achado(
                    "path-fora-da-raiz", "media", arquivo,
                    idx.get(f"watchers.{nome}.path", 1),
                    f'watchers.{nome}.path = "{alvo}" — fora da raiz '
                    f"canônica {raiz}"))


def _detectar_rotas(cfg_principal: Dict[str, Any], rota_cfg: Dict[str, Any],
                    idx_r: Dict[str, int], arquivo_rota: str,
                    linhas_rota: List[str], arquivo_cfg: str,
                    idx_c: Dict[str, int], linhas_cfg: List[str],
                    achados: List[Dict[str, Any]]) -> None:
    provedores = set()
    if isinstance(cfg_principal.get("providers"), dict):
        provedores = set(cfg_principal["providers"].keys())
    if isinstance(rota_cfg.get("providers"), dict):
        provedores |= set(rota_cfg["providers"].keys())

    # pinos da rota — ancorados no arquivo da rota
    pinos: List[Tuple[str, str, int, str, List[str]]] = []
    for campo in ("model", "small_model"):
        v = rota_cfg.get(campo)
        if isinstance(v, str):
            pinos.append((v, campo, idx_r.get(campo, 1), arquivo_rota, linhas_rota))
    agentes = rota_cfg.get("agent") or {}
    if isinstance(agentes, dict):
        for nome, corpo in agentes.items():
            v = corpo.get("model") if isinstance(corpo, dict) else None
            if isinstance(v, str):
                pinos.append((v, f"agent.{nome}.model",
                              idx_r.get(f"agent.{nome}.model", 1),
                              arquivo_rota, linhas_rota))
    # pinos do próprio config — ancorados no config (nunca no arquivo da rota)
    for campo in ("model", "small_model"):
        v = cfg_principal.get(campo)
        if isinstance(v, str):
            pinos.append((v, campo, idx_c.get(campo, 1), arquivo_cfg, linhas_cfg))
    for valor, _path, linha, arquivo, linhas in pinos:
        if valor in MODELOS_EOL:
            achados.append(_achado(
                "rota-modelo-eol", "alta", arquivo, linha,
                f'rota pina "{valor}" — {MODELOS_EOL[valor]}'))
        provedor = valor.split("/")[0] if "/" in valor else valor
        if (provedor not in PROVEDORES_CLOUD and provedor not in provedores):
            achados.append(_achado(
                "rota-provedor-inexistente", "alta", arquivo,
                _linha_de_agulha(linhas, valor),
                f'rota pina "{valor}" — provedor "{provedor}" não declarado '
                "em providers (delegação cairia em modelo inexistente)"))


# ── Relatório tipado ──────────────────────────────────────────────────────────

def _vazio(arquivos: List[str], erro: Optional[str]) -> Dict[str, Any]:
    return {
        "schema": SCHEMA, "fase": 1, "mutou_config": False, "ok": False,
        "arquivos": arquivos, "resumo": {"critica": 0, "alta": 0, "media": 0,
                                         "baixa": 0, "total": 0},
        "achados": [], "kronjob": kronjob_linha(), "erro": erro,
    }


def escanear(config: Any, rota: Any = None,
             raiz: str = RAIZ_CANONICA_PADRAO) -> Dict[str, Any]:
    """FASE 1 — escaneia configs ALVO SEMPRE EM MODO LEITURA. Nunca muta.

    Two-phase: este relatório é a proposta; o HUMANO aplica (FASE 2).
    Fail-closed: config ausente/ilegível => erro preenchido, nunca ok=true.
    """
    arquivos = [str(config)] + ([str(rota)] if rota else [])
    try:
        texto_cfg = Path(config).read_text(encoding="utf-8")
    except OSError as e:
        return _vazio(arquivos, f"config ilegível/ausente: {type(e).__name__}")
    try:
        limpo_cfg, idx_cfg = _limpar_e_indexar(texto_cfg)
        cfg = json.loads(limpo_cfg)
        if not isinstance(cfg, dict):
            raise ValueError("raiz do config não é objeto")
    except (ValueError, json.JSONDecodeError) as e:
        return _vazio(arquivos, f"config não parseia: {e}")

    linhas_cfg = texto_cfg.splitlines()
    achados: List[Dict[str, Any]] = []
    _detectar_segredos(cfg, idx_cfg, str(config), achados)
    _detectar_permissoes(cfg, idx_cfg, str(config), achados)
    _detectar_paths(cfg, idx_cfg, str(config), linhas_cfg, raiz, achados)

    if rota:
        try:
            texto_rota = Path(rota).read_text(encoding="utf-8")
            limpo_rota, idx_rota = _limpar_e_indexar(texto_rota)
            rota_cfg = json.loads(limpo_rota)
            if not isinstance(rota_cfg, dict):
                raise ValueError("raiz da rota não é objeto")
        except (OSError, ValueError, json.JSONDecodeError) as e:
            return _vazio(arquivos, f"rota ilegível: {e}")
        linhas_rota = texto_rota.splitlines()
        _detectar_rotas(cfg, rota_cfg, idx_rota, str(rota), linhas_rota,
                        str(config), idx_cfg, linhas_cfg, achados)

    achados.sort(key=lambda a: (_ORDEM_SEV.get(a["severidade"], 9),
                                a["arquivo"], a["linha"]))
    for i, a in enumerate(achados, start=1):
        a["id"] = f"AC-{i:02d}"
    resumo = {s: sum(1 for a in achados if a["severidade"] == s)
              for s in SEVERIDADES}
    resumo["total"] = len(achados)
    return {
        "schema": SCHEMA, "fase": 1, "mutou_config": False,
        "ok": len(achados) == 0, "arquivos": arquivos, "resumo": resumo,
        "achados": achados, "kronjob": kronjob_linha(), "erro": None,
    }


def para_relatorio(rel: Dict[str, Any]) -> Dict[str, Any]:
    """Forma serializável estável (campos na ordem do schema.gbnf)."""
    return {
        "schema": rel["schema"], "fase": rel["fase"],
        "mutou_config": rel["mutou_config"], "ok": rel["ok"],
        "arquivos": list(rel["arquivos"]), "resumo": dict(rel["resumo"]),
        "achados": [dict(a) for a in rel["achados"]],
        "kronjob": rel["kronjob"], "erro": rel.get("erro"),
    }


def validar_gbnf(rel: Dict[str, Any]) -> bool:
    """Barreira R85: o relatório TEM que casar com o contrato (pydantic+forma)."""
    try:
        modelo = Relatorio.model_validate(para_relatorio(rel))
    except (ValidationError, KeyError, TypeError):
        return False
    if modelo.contrato != SCHEMA or modelo.fase != 1 or modelo.mutou_config:
        return False
    for a in modelo.achados:
        if a.severidade not in SEVERIDADES or a.regra not in REGRAS_VALIDAS:
            return False
    soma = sum(getattr(modelo.resumo, s) for s in SEVERIDADES)
    return soma == modelo.resumo.total == len(modelo.achados)


# ── FASE 2 (kronjob): linha de agendamento no formato da casa ─────────────────

def kronjob_linha(hoje: Optional[date] = None) -> str:
    """Linha PRONTA — a skill não agenda nada; o dono/secretário aplica."""
    d = hoje or date.today()
    dias_ate_domingo = (6 - d.weekday()) % 7 or 7  # gate semanal dom 20h (R106)
    alvo = d + timedelta(days=dias_ate_domingo)
    agenda = ("{{WORKSPACE}}/programas de apoio/opencode/config/"
              "opencode/skills/secretario/tooling/agenda.py")
    desc = ("auditor-config: scan two-phase semanal do opencode.jsonc + "
            "session-cloud-route.json (relatório tipado no stdout — HUMANO "
            "aplica os fixes; reagendar toda semana)")
    return f'python3 "{agenda}" add "{desc}" --em {alvo.isoformat()}'


# ── CLI (leitura pura: só print, nunca muta) ─────────────────────────────────

def _main(argv: List[str]) -> int:
    args = argv[1:]
    base = Path(__file__).resolve().parent.parent.parent  # config/opencode/
    if "--kronjob" in args:
        print(kronjob_linha())
        return 0
    if "--selftest" in args:
        skill = Path(__file__).resolve().parent
        rel = escanear(skill / "fixtures" / "fixture_opencode.jsonc",
                       rota=skill / "fixtures" / "fixture_route.json")
        print(f"selftest: {rel['resumo']['total']} achados "
              f"(esperado 10 no fixture) — ok={rel['ok']}")
        return 0 if rel["resumo"]["total"] == 10 else 1
    alvo_config = base / "opencode.jsonc"
    alvo_rota = base / "session-cloud-route.json"
    if "--config" in args:
        alvo_config = Path(args[args.index("--config") + 1])
    if "--route" in args:
        alvo_rota = Path(args[args.index("--route") + 1])
    raiz = RAIZ_CANONICA_PADRAO
    if "--raiz" in args:
        raiz = args[args.index("--raiz") + 1]
    rota = alvo_rota if alvo_rota.is_file() else None
    rel = escanear(alvo_config, rota=rota, raiz=raiz)
    print(json.dumps(para_relatorio(rel), ensure_ascii=False, indent=2))
    return 0 if rel["ok"] else 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
