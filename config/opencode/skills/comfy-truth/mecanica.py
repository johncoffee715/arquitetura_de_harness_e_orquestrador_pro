#!/usr/bin/env python3
"""
mecanica.py — comfy-truth: cruzamento fail-closed das fontes de verdade
do ComfyUI local. FORJA #2, newsletter proposta 2.

POR QUE EXISTE (gap MEDIDO na semana de 2026-09-29, não suposto):
4 fontes de verdade mentiram no mesmo dia — (1) UI fantasma, (2) rocm-smi
reportando 0.0 GB, (3) nodes.py truncado com `git status` "limpo",
(4) object_info divergindo do disco (e do log raiz de boot velho: o
comfyui-server.log da raiz do ConfyUI diz 0.36.0/boot de 2026-09-18
enquanto o servidor vivo roda 0.37.0 — medido nesta forja). Cânon da casa:
**object_info + log do ComfyUI é a única verdade**; disco, git, rocm-smi e
UI são SUSPEITOS — cada fonte viva só vale o que o cruzamento confirmar.

O QUE ESTE MÓDULO FAZ (e só isso), em orçamento total <10s:
    achar_pid_comfy(porta)   -> PID do servidor (lê /proc/*/cmdline, nunca adivinha)
    log_do_pid(pid)         -> ONDE o processo loga (readlink /proc/<pid>/fd/1 —
                               o stdout REAL, medido: comfyui-toggle.log)
    consultar_object_info() -> object_info+system_stats vivos; morto => UNREACHABLE
    ler_log()              -> último boot do log (ANSI limpo, boots contados)
    nodes_declarados_*()    -> arquivo físico: bytes vs AST parseável vs chaves
                               da NODE_CLASS_MAPPINGS (fallback textual quando
                               o truncamento quebra o AST)
    git_do_arquivo()        -> status --porcelain, diff --stat e o blob HEAD
                               (a referência do que o arquivo deveria ser)
    verdade()               -> envelope tipado: fonte, verdade_confiavel,
                               divergencias[{campo,esperado,medido,fonte_viva}],
                               node_exato
    validar_envelope()      -> barreira de forma (R77: os enums do GBNF)

O QUE ELE NÃO FAZ: não bloqueia render, não restarta servidor, não edita
arquivo, não confia em git status como prova de conteúdo são, não inventa
node/versão NUNCA (ComfyUI desligado => UNREACHABLE, n_nodes None,
node_exato None — zero fabricação).

ARMADILHA QUE ELE FECHA: `git status` "limpo" só compara stat vs index —
um nodes.py truncado COMMITADO é "limpo" para o git e quebrado para o AST.
A integridade de conteúdo se prova com AST + object_info vivo + referência
(git HEAD ou arquivo íntegro), nunca com porcelain vazio.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

VERSAO = "1.0.0"
SCHEMA = "comfy-truth/v1"

URL_PADRAO = "http://127.0.0.1:8189"   # servidor canônico da casa (medido)
PORTA_PADRAO = 8189
ARQUIVO_PADRAO = "nodes.py"             # alvo padrão do cwd do processo vivo
ORCAMENTO_TOTAL_S = 9.0                  # o contrato da forja é <10s
TIMEOUT_HTTP_S = 4.0
TIMEOUT_GIT_S = 2.0
LIMITE_LOG_TAIL_B = 2_000_000            # logs reais acumulam 32+ boots
LIMITE_ARQUIVO_B = 4_000_000             # nodes.py real: 108.868 B (vega)

FONTE_ENUM = ("object_info+log", "object_info", "log", "NENHUMA")
ESTADO_OI_ENUM = ("VIVA", "UNREACHABLE")
ESTADO_LOG_ENUM = ("PRESENTE", "AUSENTE", "SEM_BOOT")

_RE_ANSI = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")
_RE_BOOT = re.compile(r"\*\* ComfyUI startup time:")
_RE_VERSAO = re.compile(r"ComfyUI version: *(\S+)")
_RE_VRAM = re.compile(r"Total VRAM (\d+) MB")
_RE_MODULO = re.compile(r"### Loading: (\S+)")
_RE_MAPPINGS_LINHA = re.compile(r"(?m)^NODE_CLASS_MAPPINGS\s*[:=]")
_RE_CHAVE = re.compile(r'"([A-Za-z_][A-Za-z0-9_]*)"\s*:')


# ───────────────────────────── orçamento de tempo ────────────────────────────

class _Deadline:
    """Orçamento <10s: cada rede/subprocesso recebe só o que sobra."""

    def __init__(self, total_s: float):
        self._fim = time.monotonic() + float(total_s)

    def restante(self) -> float:
        return self._fim - time.monotonic()

    def fatia(self, querido_s: float) -> float:
        return max(0.05, min(querido_s, self.restante()))

    def estourou(self) -> bool:
        return self.restante() <= 0.0


# ───────────────────── descoberta honesta do processo ────────────────────────

def achar_pid_comfy(porta: int = PORTA_PADRAO) -> int | None:
    """PID do servidor ComfyUI da porta — lendo /proc, sem pgrep, sem adivinhar.

    Casa: argv medido = ['main.py', '--listen', '127.0.0.1', '--port',
    '8189', '--lowvram', '--use-split-cross-attention', '--reserve-vram',
    '2.5', '--disable-pinned-memory', '--disable-async-offload'].
    Sem --port no argv, o default upstream é 8188 — só casa se for a porta
    pedida. Não achou => None (fail-closed: nada é suposto vivo).
    """
    try:
        pids = sorted(os.listdir("/proc"))
    except OSError:
        return None
    for entrada in pids:
        if not entrada.isdigit():
            continue
        try:
            with open(f"/proc/{entrada}/cmdline", "rb") as fh:
                bruto = fh.read()
        except OSError:
            continue
        args = [a.decode("utf-8", "replace") for a in bruto.split(b"\0") if a]
        if "main.py" not in args:
            continue
        porta_proc = None
        for i, a in enumerate(args):
            if a == "--port" and i + 1 < len(args):
                porta_proc = args[i + 1]
            elif a.startswith("--port="):
                porta_proc = a.split("=", 1)[1]
        if (porta_proc or "8188") == str(porta):
            return int(entrada)
    return None


def log_do_pid(pid: int) -> str | None:
    """ONDE o processo loga de verdade: readlink do /proc/<pid>/fd/1.

    Medido nesta casa: fd/1 do PID 73118 resolve para
    ConfyUI-vega/comfyui-toggle.log — não o comfyui-server.log da raiz
    do outro checkout, que é de um boot velho (0.36.0). Se o stdout for
    pipe/tty, não é arquivo: devolve None (não inventa caminho de log).
    """
    try:
        alvo = os.readlink(f"/proc/{int(pid)}/fd/1")
    except (OSError, ValueError):
        return None
    if alvo.startswith("/") and os.path.isfile(alvo):
        return alvo
    return None


def cwd_do_pid(pid: int) -> str | None:
    try:
        return os.readlink(f"/proc/{int(pid)}/cwd")
    except (OSError, ValueError):
        return None


# ───────────────────────────── fonte 1: object_info ──────────────────────────

def _consultar_object_info_full(url_base: str, node: str | None,
                                timeout_s: float):
    """GET /object_info + /system_stats. Morto => UNREACHABLE, zero invenção.

    Devolve (parte_do_envelope, conjunto_de_nodos | None) — o conjunto fica
    FORA do envelope (R70: bruto não sobe), mas serve para corroborar o
    node_exato: o nó que o disco perdeu ainda é servido ao vivo?
    """
    parte = {"url": url_base, "estado": "UNREACHABLE", "ms": None,
             "n_nodes": None, "versao": None, "node_presente": None,
             "argv": None}
    conjunto: set | None = None
    base = (url_base or URL_PADRAO).rstrip("/")
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(f"{base}/object_info",
                                    timeout=timeout_s) as r:
            dados = json.loads(r.read())
        if not isinstance(dados, dict) or not dados:
            raise ValueError("object_info vazio/inválido")
        conjunto = set(dados.keys())
        parte["estado"] = "VIVA"
        parte["n_nodes"] = len(dados)
        if node is not None:
            parte["node_presente"] = node in conjunto
        try:
            with urllib.request.urlopen(f"{base}/system_stats",
                                        timeout=timeout_s) as r:
                stats = json.loads(r.read())
            sistema = stats.get("system") or {}
            parte["versao"] = sistema.get("comfyui_version")
            argv = sistema.get("argv")
            if isinstance(argv, list):
                parte["argv"] = [str(a) for a in argv]
        except Exception:                                  # noqa: BLE001
            pass  # versão fica None — honesto, o estado vivo já foi provado
    except Exception:                                      # noqa: BLE001
        conjunto = None  # UNREACHABLE: NADA é inventado, nem contagem
    parte["ms"] = round((time.monotonic() - t0) * 1000.0, 1)
    return parte, conjunto


def consultar_object_info(url_base: str = URL_PADRAO, node: str | None = None,
                          timeout_s: float = TIMEOUT_HTTP_S) -> dict:
    """API pública: só a parte do envelope (o conjunto bruto não sobe)."""
    parte, _ = _consultar_object_info_full(url_base, node, timeout_s)
    return parte


# ─────────────────────────────── fonte 2: o log ───────────────────────────────

def _strip_ansi(texto: str) -> str:
    return _RE_ANSI.sub("", texto)


def ler_log(caminho: str | None) -> dict:
    """Último boot do log do servidor — o log acumula boots, vale o ÚLTIMO.

    Formatos MEDIDOS no comfyui-toggle.log real (32 boots, cores ANSI):
      '** ComfyUI startup time: 2026-09-29 18:50:14.411'  -> fronteira de boot
      '[INFO] ComfyUI version: 0.37.0'                    -> versão do boot
      '[INFO] Total VRAM 16368 MB, total RAM 31899 MB'    -> verdade de VRAM
      '[INFO] ### Loading: ComfyUI-Manager (V3.42)'      -> módulos no boot
    SEM_BOOT = arquivo existe sem linha de boot (fragmento). Fail-closed:
    tudo que não foi extraído fica None — nunca '0' que parece medição.
    """
    info = {"path": caminho, "estado": "AUSENTE", "boots": None,
            "versao_ultimo_boot": None, "vram_mb_ultimo_boot": None,
            "modulos": None}
    if not caminho or not os.path.isfile(caminho):
        return info
    try:
        tamanho = os.path.getsize(caminho)
        with open(caminho, "rb") as fh:
            if tamanho > LIMITE_LOG_TAIL_B:
                fh.seek(tamanho - LIMITE_LOG_TAIL_B)
            bruto = fh.read(LIMITE_LOG_TAIL_B)
    except OSError:
        return info
    texto = _strip_ansi(bruto.decode("utf-8", "replace"))
    marcas = list(_RE_BOOT.finditer(texto))
    if not marcas:
        info["estado"] = "SEM_BOOT"
        info["boots"] = 0
        return info
    ultimo = texto[marcas[-1].start():]
    m_ver = _RE_VERSAO.search(ultimo)
    m_vram = _RE_VRAM.search(ultimo)
    info["estado"] = "PRESENTE"
    info["boots"] = len(marcas)
    info["versao_ultimo_boot"] = m_ver.group(1) if m_ver else None
    if m_vram:
        try:
            info["vram_mb_ultimo_boot"] = int(m_vram.group(1))
        except ValueError:
            info["vram_mb_ultimo_boot"] = None
    info["modulos"] = len(_RE_MODULO.findall(ultimo))
    return info


# ────────────────────────────── fonte 3: o arquivo ───────────────────────────

def _extrair_nodes_de_fonte(src: str) -> tuple[bool, str | None, list[str]]:
    """(parseável, erro, nodes declarados) de um fonte Python.

    Caminho primário: AST — chaves constantes do dict literal de
    NODE_CLASS_MAPPINGS (o formato do nodes.py real da casa, linha 2068).
    Assignments dinâmicos `NODE_CLASS_MAPPINGS[n] = X` são Subscript, não
    Name, e ficam FORA de propósito: o que conta é o que o dict declarou.
    Fallback textual (truncamento quebrou o AST): varre do ÚLTIMO
    `NODE_CLASS_MAPPINGS =` ancorado em linha até o EOF pelas chaves
    sobreviventes — o corte é sempre no rabo, as chaves que ficaram são as
    que o texto ainda contém.
    """
    try:
        arvore = ast.parse(src)
    except SyntaxError as e:
        linha = e.lineno if e.lineno is not None else 0
        sobreviventes: list[str] = []
        m = None
        for m in _RE_MAPPINGS_LINHA.finditer(src):
            pass
        if m is not None:
            cauda = src[m.end():]
            for chave in _RE_CHAVE.findall(cauda):
                if chave not in sobreviventes:
                    sobreviventes.append(chave)
        return False, f"SyntaxError linha {linha}: {e.msg}", sobreviventes
    except (ValueError, RecursionError, MemoryError):
        return False, "fonte ilegível para o AST", []
    achados: list[str] = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Assign):
            alvos, valor = no.targets, no.value
        elif isinstance(no, ast.AnnAssign):
            alvos, valor = [no.target], no.value
        else:
            continue
        if valor is None or not isinstance(valor, ast.Dict):
            continue
        for alvo in alvos:
            if isinstance(alvo, ast.Name) and alvo.id == "NODE_CLASS_MAPPINGS":
                for chave in valor.keys:
                    if (isinstance(chave, ast.Constant)
                            and isinstance(chave.value, str)
                            and chave.value not in achados):
                        achados.append(chave.value)
    return True, None, achados


def nodes_declarados_no_arquivo(caminho: str | None) -> dict:
    """O arquivo FÍSICO: bytes, AST, chaves declaradas. Truncamento = AST morto.

    'nodes.py truncado' da semana: o corte de bytes mata o parse (no caso do
    fixture plantado, "'{' was never closed") — o tamanho em disco continua
    parecendo razoável e o git continua 'limpo'. É o AST que denuncia.
    """
    saida = {"bytes": None, "parseavel": None, "erro_ast": None,
             "nodes_declarados": [], "erro": None}
    if not caminho or not os.path.isfile(caminho):
        saida["erro"] = "arquivo_ausente"
        return saida
    try:
        tamanho = os.path.getsize(caminho)
    except OSError:
        saida["erro"] = "arquivo_ilegivel"
        return saida
    if tamanho > LIMITE_ARQUIVO_B:
        saida["bytes"] = tamanho
        saida["erro"] = "arquivo_excede_limite"
        return saida
    try:
        with open(caminho, encoding="utf-8", errors="replace") as fh:
            src = fh.read()
    except OSError:
        saida["erro"] = "arquivo_ilegivel"
        return saida
    parseavel, erro, nodes = _extrair_nodes_de_fonte(src)
    saida["bytes"] = tamanho
    saida["parseavel"] = parseavel
    saida["erro_ast"] = erro
    saida["nodes_declarados"] = nodes
    return saida


# ───────────────────────── o git: suspeito com passagem ──────────────────────

def _git(repo: str, *args: str, timeout_s: float) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            ["git", "-C", repo, *args], capture_output=True, text=True,
            timeout=timeout_s)
    except (subprocess.TimeoutExpired, OSError):
        return 1, ""
    return proc.returncode, (proc.stdout or "")


def git_do_arquivo(caminho: str | None, timeout_s: float = TIMEOUT_GIT_S,
                   deadline: _Deadline | None = None) -> dict:
    """status --porcelain, diff --stat e o blob HEAD (a referência em git).

    O blob HEAD é o gabarito do que o arquivo DEVERIA declarar — quando o
    truncado foi commitado (o caso real da semana) o HEAD também é quebrado
    e a referência externa (--referencia) é que salva. Fora de repo: tudo
    None, fail-closed — o tool não inventa git onde não há.
    """
    out = {"status": None, "diff_stat": None, "head_nodes": None}
    if not caminho or not os.path.isfile(caminho):
        return out
    t = timeout_s if deadline is None else deadline.fatia(timeout_s)
    diretorio = os.path.dirname(os.path.abspath(caminho)) or "."
    rc, topo = _git(diretorio, "rev-parse", "--show-toplevel", timeout_s=t)
    if rc != 0 or not topo.strip():
        return out  # SEM REPO — honesto: sem git não há mentira nem prova
    raiz = topo.strip()
    try:
        rel = os.path.relpath(os.path.abspath(caminho), raiz)
    except ValueError:
        return out
    _, status = _git(raiz, "status", "--porcelain", "--", rel, timeout_s=t)
    _, diff = _git(raiz, "diff", "--stat", "--", rel, timeout_s=t)
    out["status"] = status.strip() or "clean"
    out["diff_stat"] = diff.strip() or None
    t2 = timeout_s if deadline is None else deadline.fatia(timeout_s)
    rc, blob = _git(raiz, "show", f"HEAD:{rel}", timeout_s=t2)
    if rc == 0 and blob:
        parseavel, _erro, head_nodes = _extrair_nodes_de_fonte(blob)
        out["head_nodes"] = head_nodes if parseavel else None
    return out


# ─────────────────────────── o cruzamento (o veredito) ───────────────────────

def _div(campo: str, esperado: str, medido: str, fonte_viva: str) -> dict:
    return {"campo": campo, "esperado": esperado, "medido": medido,
            "fonte_viva": fonte_viva}


def verdade(arquivo: str | None = None, referencia: str | None = None,
             node: str | None = None, url: str | None = None,
             log: str | None = None, pid: int | None = None,
             porta: int = PORTA_PADRAO, sem_git: bool = False,
             timeout_total_s: float = ORCAMENTO_TOTAL_S) -> dict:
    """Cruza object_info vivo + log + arquivo físico em um envelope tipado.

    Cânon da casa (newsletter proposta 2): object_info + log é a única
    verdade — verdade_confiavel=true SÓ quando ambos vivos E coerentes (a
    versão do último boot do log == a versão viva do system_stats; o caso
    real medido: log raiz 0.36.0 de boot velho vs servidor vivo 0.37.0 =>
    log demovido, fonte=object_info, verdade_confiavel=false). O disco pode
    divergir à vontade: quem mente é ele — a divergência é LISTADA, e o
    node_exato nomeia o nó que o arquivo perdeu e o servidor ainda serve.
    Fail-closed em tudo: fonte morta não vira chute, vira UNREACHABLE.
    """
    dl = _Deadline(timeout_total_s)
    t0 = time.monotonic()
    divergencias: list[dict] = []
    erro: str | None = None

    # ── descoberta honesta: PID real > chute de caminho ──────────────────
    pid_efetivo = pid if pid is not None else achar_pid_comfy(porta)
    url_efetivo = url if url is not None else URL_PADRAO
    if log is None and pid_efetivo is not None:
        log = log_do_pid(pid_efetivo)
    if arquivo is None and pid_efetivo is not None:
        cwd = cwd_do_pid(pid_efetivo)
        if cwd:
            arquivo = os.path.join(cwd, ARQUIVO_PADRAO)

    # ── fonte 1: object_info vivo (ou UNREACHABLE honesto) ────────────────
    oi, conjunto = _consultar_object_info_full(
        url_efetivo, node, dl.fatia(TIMEOUT_HTTP_S))
    oi_viva = oi["estado"] == "VIVA"

    # ── fonte 2: o log (último boot) ─────────────────────────────────────
    lg = ler_log(log)
    log_ok = lg["estado"] == "PRESENTE"

    # ── fonte 3: o arquivo físico ────────────────────────────────────────
    arq = nodes_declarados_no_arquivo(arquivo)
    git = ({"status": None, "diff_stat": None, "head_nodes": None}
           if sem_git or dl.estourou()
           else git_do_arquivo(arquivo, deadline=dl))
    arq_view = {
        "path": arquivo,
        "bytes": arq["bytes"],
        "parseavel": arq["parseavel"],
        "erro_ast": arq["erro_ast"],
        "nodes_declarados": list(arq["nodes_declarados"]),
        "git_status": git["status"],
        "git_diff_stat": git["diff_stat"],
    }

    # ── referência: o que o arquivo DEVERIA declarar ──────────────────────
    ref_nodes: list[str] = []
    if referencia:
        ref = nodes_declarados_no_arquivo(referencia)
        if ref["parseavel"]:
            ref_nodes = ref["nodes_declarados"]
    if not ref_nodes and git["head_nodes"]:
        ref_nodes = list(git["head_nodes"])

    # ── cânon: as duas testemunhas vivas conferem? ───────────────────────
    versao_ok = None  # None=indemonstrável | True=coerente | False=conflito
    if oi_viva and log_ok:
        if oi["versao"] and lg["versao_ultimo_boot"]:
            versao_ok = oi["versao"] == lg["versao_ultimo_boot"]
            if versao_ok is False:
                divergencias.append(_div(
                    "versao",
                    f"{oi['versao']} (object_info vivo no system_stats)",
                    f"{lg['versao_ultimo_boot']} (log do último boot "
                    "deste processo — log stale não é verdade)",
                    "log"))
        else:
            divergencias.append(_div(
                "versao",
                "cânon object_info+log com versões verificáveis",
                "versão não extraída de "
                + ("object_info" if not oi["versao"] else "log"),
                "object_info+log"))
    if oi_viva and log_ok and versao_ok is True:
        fonte, confiavel = "object_info+log", True
    elif oi_viva:
        fonte, confiavel = "object_info", False
    elif log_ok:
        fonte, confiavel = "log", False
    else:
        fonte, confiavel = "NENHUMA", False
        divergencias.append(_div(
            "canon",
            "object_info vivo + log com boot — a única verdade da casa",
            f"object_info {oi['estado']}; log {lg['estado']}",
            "NENHUMA"))

    # ── o arquivo: truncamento e nós perdidos ────────────────────────────
    node_exato: str | None = None
    if arq_view["parseavel"] is False:
        divergencias.append(_div(
            "parse_ast",
            "arquivo íntegro (AST parseável)",
            f"{arq_view['erro_ast'] or 'parse falhou'} — bytes em disco: "
            f"{arq_view['bytes']}",
            "disco"))
    if arq_view["parseavel"] is None and arq_view["bytes"] is not None:
        divergencias.append(_div(
            "arquivo_fisico",
            f"arquivo legível (≤ {LIMITE_ARQUIVO_B} bytes)",
            f"{arq_view['bytes']} bytes — {arq['erro']}",
            "disco"))
    declarados = arq_view["nodes_declarados"]
    if ref_nodes:
        faltantes = [n for n in ref_nodes if n not in declarados]
        if faltantes:
            divergencias.append(_div(
                "nodes_declarados",
                f"{len(ref_nodes)} nós da referência no arquivo: "
                + ", ".join(ref_nodes),
                f"faltam {len(faltantes)}: " + ", ".join(faltantes)
                + f" — sobrevivem {len(declarados)} de {len(ref_nodes)}",
                "disco"))
            node_exato = faltantes[0]
    # node consultado explicitamente: o disco perdeu mas o servidor serve?
    if node is not None and node not in declarados \
            and oi["node_presente"] is True:
        node_exato = node
    # a mentira do git: 'clean' NUNCA prova conteúdo são
    mentiu_conteudo = (arq_view["parseavel"] is False
                       or bool(ref_nodes and any(
                           n not in declarados for n in ref_nodes)))
    if arq_view["path"] and mentiu_conteudo and git["status"] == "clean":
        divergencias.append(_div(
            "git_status",
            "'clean' não prova conteúdo são: git compara stat vs index — "
            "truncado commitado também é 'limpo'",
            "clean (porcelain vazio; diff --stat "
            f"{git['diff_stat'] or 'vazio'}) enquanto o arquivo diverge",
            "git"))
    # corroboração viva do node_exato: o servidor ainda serve esse nó?
    if node_exato is not None:
        if oi_viva and conjunto is not None:
            presente = node_exato in conjunto
            if oi["node_presente"] is None:
                oi["node_presente"] = presente
            if presente:
                esperado = (f"{node_exato} presente no servidor vivo "
                            "(object_info) e declarado na referência")
            else:
                esperado = f"{node_exato} declarado na referência"
            divergencias.append(_div(
                f"node {node_exato}", esperado,
                "AUSENTE no arquivo em disco"
                + (f" — {arq_view['erro_ast']}" if arq_view["erro_ast"]
                   else ""),
                "object_info" if presente else "referencia"))
        else:
            divergencias.append(_div(
                f"node {node_exato}",
                f"{node_exato} declarado na referência",
                "AUSENTE no arquivo em disco; object_info "
                f"{oi['estado']} — sem testemunha viva",
                "referencia"))
    if dl.estourou():
        erro = "orcamento_10s_estourado"

    envelope = {
        "skill": "comfy-truth",
        "schema": SCHEMA,
        "fonte": fonte,
        "verdade_confiavel": confiavel,
        "divergencias": divergencias,
        "node_exato": node_exato,
        "object_info": oi,
        "log": lg,
        "arquivo": arq_view,
        "tempo_ms": round((time.monotonic() - t0) * 1000.0, 1),
        "erro": erro,
    }
    return envelope


# ───────────────────── barreira de forma (R77/R81) ───────────────────────────

def _e_str(v) -> bool:
    return isinstance(v, str) and bool(v)


def _e_num_ou_none(v) -> bool:
    if v is None:
        return True
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validar_envelope(env) -> dict:
    """Valida a FORMA do envelope contra o contrato do schema.gbnf —
    os mesmos enums, as mesmas chaves. Envelope corrompido nunca passa."""
    erros: list[str] = []
    if not isinstance(env, dict):
        return {"valido": False, "erros": ["envelope não é dict"]}
    if env.get("skill") != "comfy-truth":
        erros.append("skill != comfy-truth")
    if env.get("schema") != SCHEMA:
        erros.append("schema != comfy-truth/v1")
    if env.get("fonte") not in FONTE_ENUM:
        erros.append(f"fonte fora do enum: {env.get('fonte')!r}")
    if not isinstance(env.get("verdade_confiavel"), bool):
        erros.append("verdade_confiavel não é bool")
    divs = env.get("divergencias")
    if not isinstance(divs, list):
        erros.append("divergencias não é lista")
    else:
        for i, d in enumerate(divs):
            if not isinstance(d, dict) or set(d) != {
                    "campo", "esperado", "medido", "fonte_viva"}:
                erros.append(f"divergencias[{i}] com chaves erradas")
            elif not all(_e_str(d[k]) for k in
                         ("campo", "esperado", "medido", "fonte_viva")):
                erros.append(f"divergencias[{i}] com campo vazio")
    ne = env.get("node_exato")
    if ne is not None and not _e_str(ne):
        erros.append("node_exato nem null nem string não-vazia")
    oi = env.get("object_info")
    if not isinstance(oi, dict) or set(oi) != {"url", "estado", "ms",
                                              "n_nodes", "versao",
                                              "node_presente", "argv"}:
        erros.append("object_info com chaves erradas")
    elif (oi["estado"] not in ESTADO_OI_ENUM
          or not _e_num_ou_none(oi["ms"])
          or not _e_num_ou_none(oi["n_nodes"])
          or not isinstance(oi["node_presente"], (bool, type(None)))
          or not (oi["argv"] is None
                  or (isinstance(oi["argv"], list)
                      and all(_e_str(a) for a in oi["argv"])))):
        erros.append("object_info com tipos/enum inválidos")
    lg = env.get("log")
    if not isinstance(lg, dict) or set(lg) != {
            "path", "estado", "boots", "versao_ultimo_boot",
            "vram_mb_ultimo_boot", "modulos"}:
        erros.append("log com chaves erradas")
    elif (lg["estado"] not in ESTADO_LOG_ENUM
          or not _e_num_ou_none(lg["boots"])
          or not _e_num_ou_none(lg["vram_mb_ultimo_boot"])
          or not _e_num_ou_none(lg["modulos"])):
        erros.append("log com tipos/enum inválidos")
    arq = env.get("arquivo")
    if not isinstance(arq, dict) or set(arq) != {
            "path", "bytes", "parseavel", "erro_ast", "nodes_declarados",
            "git_status", "git_diff_stat"}:
        erros.append("arquivo com chaves erradas")
    elif (not _e_num_ou_none(arq["bytes"])
          or not isinstance(arq["parseavel"], (bool, type(None)))
          or not isinstance(arq["nodes_declarados"], list)
          or not all(_e_str(n) for n in arq["nodes_declarados"])
          or not (arq["erro_ast"] is None or _e_str(arq["erro_ast"]))):
        erros.append("arquivo com tipos inválidos")
    if not _e_num_ou_none(env.get("tempo_ms")):
        erros.append("tempo_ms não é número")
    if env.get("erro") is not None and not _e_str(env.get("erro")):
        erros.append("erro nem null nem string")
    return {"valido": not erros, "erros": erros}


# ────────────────────────── selftest hermético (CLI) ─────────────────────────

_FIXTURAS = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                         "tests", "fixtures")
_OI_SELFTEST = {"AlphaNode": {}, "BetaNode": {}, "GammaNode": {}}


def _selftest() -> int:
    """5 checks do contrato da forja — hermético: sobe o fake ComfyUI ele
    próprio, planta o fixture truncado, fecha tudo no fim."""
    import http.server
    import shutil
    import tempfile
    import threading

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802  (API do http.server)
            if self.path == "/object_info":
                corpo = _OI_SELFTEST
            elif self.path == "/system_stats":
                corpo = {"system": {"comfyui_version": "0.37.0",
                                    "argv": ["main.py", "--port", "0"]}}
            else:
                self.send_error(404)
                return
            dado = json.dumps(corpo).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(dado)))
            self.end_headers()
            self.wfile.write(dado)

        def log_message(self, *args):  # silencia o handler no stdout
            pass

    resultados = []

    def check(nome, cond, extra=""):
        resultados.append((nome, bool(cond), extra))
        print(f"[{'PASS' if cond else 'FAIL'}] {nome}{extra}")

    # 1 — fail-closed: porta morta não inventa NADA (porta=1 isola a
    # descoberta de PID do servidor real da casa, se ele estiver no ar)
    env = verdade(url="http://127.0.0.1:1", porta=1, log=None, arquivo=None,
                  referencia=None, timeout_total_s=9.0)
    check("unreachable_zero_invencao",
          env["object_info"]["estado"] == "UNREACHABLE"
          and env["fonte"] == "NENHUMA" and env["node_exato"] is None
          and "GammaNode" not in json.dumps(env))

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    inteiro = os.path.join(_FIXTURAS, "nodes_inteiro.py")
    truncado = os.path.join(_FIXTURAS, "nodes_truncado.py")
    boot = os.path.join(_FIXTURAS, "boot_exemplo.log")
    try:
        # 2 — O teste falsificável da forja: truncado plantado => node exato
        env2 = verdade(arquivo=truncado, referencia=inteiro, log=boot,
                       url=url)
        check("truncado_nomeia_node_exato",
              env2["node_exato"] == "GammaNode"
              and env2["arquivo"]["parseavel"] is False,
              f" -> node_exato={env2['node_exato']!r} "
              f"(esperado 'GammaNode')")
        # 3 — git 'limpo' com truncado commitado: a mentira é flagrada
        with tempfile.TemporaryDirectory(prefix="cttruth-") as tmp:
            shutil.copy(truncado, os.path.join(tmp, "nodes.py"))
            subprocess.run(["git", "-C", tmp, "init", "-q"],
                          capture_output=True, timeout=10)
            subprocess.run(["git", "-C", tmp, "add", "nodes.py"],
                          capture_output=True, timeout=10)
            subprocess.run(["git", "-C", tmp, "commit", "-q", "-m", "t"],
                          capture_output=True, timeout=10,
                          env={**os.environ,
                               "GIT_AUTHOR_NAME": "t",
                               "GIT_AUTHOR_EMAIL": "t@t",
                               "GIT_COMMITTER_NAME": "t",
                               "GIT_COMMITTER_EMAIL": "t@t"})
            env3 = verdade(arquivo=os.path.join(tmp, "nodes.py"),
                           referencia=inteiro, log=boot, url=url)
            campos = [d["campo"] for d in env3["divergencias"]]
            check("git_limpo_flagrado_como_mentira",
                  env3["arquivo"]["git_status"] == "clean"
                  and "git_status" in campos
                  and env3["node_exato"] == "GammaNode")
        # 4 — saudável: verde, zero divergência
        env4 = verdade(arquivo=inteiro, referencia=inteiro, log=boot, url=url)
        check("saudavel_verde", env4["verdade_confiavel"]
              and env4["divergencias"] == [])
        # 5 — log stale: versão conflita, log demovido
        env5 = verdade(arquivo=inteiro, referencia=inteiro,
                       log=os.path.join(_FIXTURAS, "boot_stale.log"),
                       url=url)
        check("log_stale_quebra_o_canon",
              env5["verdade_confiavel"] is False
              and env5["fonte"] == "object_info"
              and any(d["campo"] == "versao"
                     and d["fonte_viva"] == "log"
                     for d in env5["divergencias"]))
    finally:
        srv.shutdown()
    ok = sum(1 for _, c, _ in resultados if c)
    print(f"SELFTEST comfy-truth: {ok}/{len(resultados)} PASS")
    return 0 if ok == len(resultados) else 1


# ─────────────────────────────────── CLI ─────────────────────────────────────

def _cli(argv):
    parser = argparse.ArgumentParser(
        prog="mecanica.py",
        description="comfy-truth: cruza object_info vivo + log + arquivo "
                    "físico do ComfyUI local (fail-closed, <10s).")
    parser.add_argument("--selftest", action="store_true",
                        help="5 checks herméticos do contrato da forja")
    parser.add_argument("--arquivo", default=None,
                        help="arquivo a verificar (default: nodes.py do cwd "
                             "do PID do ComfyUI da porta)")
    parser.add_argument("--referencia", default=None,
                        help="arquivo íntegro de referência (default: blob "
                             "git HEAD do próprio arquivo)")
    parser.add_argument("--node", default=None,
                        help="node específico a cruzar nas fontes")
    parser.add_argument("--log", default=None,
                        help="log do servidor (default: /proc/<pid>/fd/1)")
    parser.add_argument("--url", default=None,
                        help="base do ComfyUI (default: http://127.0.0.1:8189)")
    parser.add_argument("--pid", type=int, default=None)
    parser.add_argument("--porta", type=int, default=PORTA_PADRAO)
    parser.add_argument("--sem-git", action="store_true",
                        help="não consulta git (fonte suspeita desligada)")
    parser.add_argument("--timeout", type=float, default=ORCAMENTO_TOTAL_S)
    args = parser.parse_args(argv)

    if args.selftest:
        return _selftest()
    env = verdade(arquivo=args.arquivo, referencia=args.referencia,
                  node=args.node, url=args.url, log=args.log, pid=args.pid,
                  porta=args.porta, sem_git=args.sem_git,
                  timeout_total_s=args.timeout)
    print(json.dumps(env, ensure_ascii=False, indent=2))
    return 0 if env["verdade_confiavel"] else 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
