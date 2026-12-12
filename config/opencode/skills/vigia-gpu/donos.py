#!/usr/bin/env python3
"""
donos.py — atribuição de DONO GPU por amostra do vigia-gpu.

Lê `fuser /dev/dri/*` (PIDs com fd na GPU) e reconcilia com:
  1. /proc/<pid>/cmdline  → nome do processo, comando completo
  2. gabarito.json seção `slots` (mapa porta→papel→placement)

Saída: lista de donos, cada um com {pid, proc, device?, porta?, papel,
residente_gpu, fonte}. Nunca inventa papel: sem mapa ⇒ `papel: "desconhecido"`.
Fallback honesto: sem fuser / sem /dev/dri / fuser falho ⇒ entrada
{"estado": "NAO_VERIFICADO", "motivo": ...} — nunca lista vazia fingindo análise.

BUG VIVO CORRIGIDO (medido 17/10, fuser no CachyOS): os PIDs saem no STDOUT e
os headers "path:" + mensagens de erro saem no STDERR. O parser antigo fazia
regex de dígitos sobre stderr+stdout juntos e EXTRAÍA PIDs FALSOS:
  '0'   do erro "…/dev/dri/card0 não existe."
  '1'   do header "/dev/dri/card1:"  → acusava o systemd (pid 1) como dono!
  '128' do header "/dev/dri/renderD128:"
Regra agora: linha contendo o path "/dev/dri" NUNCA gera PID (defesa em
profundidade — mesmo que alguém alimente stderr por engano no futuro).

READ-ONLY total: nenhum kill, nenhuma escrita em sysfs//proc.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

# Variável de módulo (testável: suite sobrescreve para provar o fallback).
_FUSER_BIN = "fuser"
DRI_DIR = Path("/dev/dri")
NAO_VERIFICADO = "NAO_VERIFICADO"
FONTE = "fuser /dev/dri + /proc/<pid>/cmdline"


# ---------------------------------------------------------------------------
# Fonte do mapa slots (gabarito.json da própria skill)
# ---------------------------------------------------------------------------

def _carregar_slots() -> dict[str, dict[str, str]]:
    """Carrega a seção slots do gabarito.json da skill."""
    gabarito = Path(__file__).resolve().parent / "gabarito.json"
    if not gabarito.exists():
        return {}
    try:
        dados = json.loads(gabarito.read_text(encoding="utf-8"))
        return dados.get("slots", {})
    except (json.JSONDecodeError, OSError):
        return {}


SLOTS = _carregar_slots()


def _porta_para_papel(porta: str | None) -> tuple[str | None, str | None]:
    """Dado uma porta (str), retorna (modelo, papel) do mapa slots ou (None, None)."""
    if porta is None:
        return None, None
    info = SLOTS.get(str(porta))
    if info is None:
        return None, None
    return info.get("modelo"), info.get("papel")


def _pid_cmdline(pid: int) -> str | None:
    """Lê /proc/<pid>/cmdline (argv separados por NUL). Retorna ' ' unido ou None."""
    p = Path(f"/proc/{pid}/cmdline")
    if not p.exists():
        return None
    try:
        bruto = p.read_bytes()
    except OSError:
        return None
    if not bruto:
        return None
    argv = [a.decode("utf-8", errors="replace") for a in bruto.split(b"\x00") if a]
    return " ".join(argv)


def _pids_de_texto(texto: str) -> list[int]:
    """Extrai PIDs de output do fuser — SOMENTE de linhas sem o path /dev/dri.

    O stdout do fuser contém apenas PIDs ('  9714  1175'); o stderr contém
    headers '/dev/dri/xxx:' e erros — linhas com o path são descartadas antes
    do regex (regressão do bug vivo: card1:/renderD128 viravam PIDs 1/128).
    """
    pids: set[int] = set()
    for linha in texto.splitlines():
        if "/dev/dri" in linha:
            continue
        for m in re.finditer(r"\d+", linha):
            pids.add(int(m.group(0)))
    return sorted(pids)


def _nodos_dri() -> list[Path]:
    """Nodos existentes em /dev/dri (card*, renderD*) — [] se o dir não existe."""
    if not DRI_DIR.is_dir():
        return []
    try:
        return sorted(p for p in DRI_DIR.iterdir() if p.exists())
    except OSError:
        return []


def _fuser_por_nodo(nodo: Path) -> tuple[list[int], str | None]:
    """Roda fuser num nodo. Retorna (pids_do_stdout, motivo_erro|None)."""
    try:
        r = subprocess.run(
            [_FUSER_BIN, str(nodo)],
            capture_output=True, text=True, timeout=8,
        )
    except FileNotFoundError:
        return [], "fuser ausente no PATH"
    except (subprocess.TimeoutExpired, OSError) as e:
        return [], f"fuser falhou: {e.__class__.__name__}"
    return _pids_de_texto(r.stdout), None


def apurar_donos() -> list[dict[str, Any]]:
    """Apura quem está com fd na GPU, reconciliando com o mapa de slots.

    Sem fuser / sem /dev/dri / fuser falho em todos os nodos ⇒
    [{estado: NAO_VERIFICADO, motivo, fonte}] (honesto — nunca inventa dono).
    fuser rodou e achou zero processos ⇒ [] (verificado: GPU sem dono).
    """
    nodos = _nodos_dri()
    if not nodos:
        return [{"estado": NAO_VERIFICADO,
                 "motivo": "nenhum nodo /dev/dri/* no sistema",
                 "fonte": FONTE}]
    mapa_pid_nodos: dict[int, list[str]] = {}
    erro: str | None = None
    sucesso = 0
    for nodo in nodos:
        pids, motivo = _fuser_por_nodo(nodo)
        if motivo:
            erro = motivo
            continue
        sucesso += 1
        for pid in pids:
            mapa_pid_nodos.setdefault(pid, [])
            if nodo.name not in mapa_pid_nodos[pid]:
                mapa_pid_nodos[pid].append(nodo.name)
    if not mapa_pid_nodos:
        if sucesso == 0 and erro:
            return [{"estado": NAO_VERIFICADO, "motivo": erro, "fonte": FONTE}]
        return []  # fuser rodou nos nodos: zero donos é resultado, não falha
    donos: list[dict[str, Any]] = []
    for pid, devices in sorted(mapa_pid_nodos.items()):
        cmdline = _pid_cmdline(pid)
        entrada: dict[str, Any] = {
            "pid": pid,
            "proc": cmdline if cmdline else f"<pid {pid} (sem cmdline)>",
            "device": devices[0] if len(devices) == 1 else devices,
            "porta": None,
            "papel": None,
            "residente_gpu": True,
            "fonte": FONTE,
        }
        # Tenta extrair porta do cmdline (ex.: --port 9088 ou :9088)
        porta = None
        if cmdline:
            m = re.search(r"--port\s+(\d+)", cmdline)
            if m:
                porta = m.group(1)
            else:
                m2 = re.search(r":(\d{4})", cmdline)
                if m2:
                    porta = m2.group(1)
        if porta:
            entrada["porta"] = porta
            modelo, papel = _porta_para_papel(porta)
            if modelo:
                entrada["modelo"] = modelo
            entrada["papel"] = papel if papel else "desconhecido"
        else:
            entrada["papel"] = "desconhecido"
            entrada["terceiro"] = True  # não está no mapa de slots
        donos.append(entrada)
    return donos


def donos_para_payload(donos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Formata donos para inclusão no payload do envelope (JSON-safe, enxuto).

    Tolerante a entrada NAO_VERIFICADO (sem pid): preserva o estado —
    nunca KeyError, nunca silencia o motivo.
    """
    payload: list[dict[str, Any]] = []
    for d in donos:
        if d.get("estado") == NAO_VERIFICADO:
            payload.append({"estado": NAO_VERIFICADO,
                            "motivo": str(d.get("motivo", ""))})
            continue
        entrada: dict[str, Any] = {
            "pid": d["pid"],
            "proc": (d["proc"][:140] if d.get("proc") else ""),
            "papel": d.get("papel") or "desconhecido",
            "residente_gpu": d.get("residente_gpu", True),
        }
        if d.get("porta") is not None:
            entrada["porta"] = d["porta"]
        if d.get("device") is not None:
            entrada["device"] = d["device"]
        if d.get("terceiro"):
            entrada["terceiro"] = True
        payload.append(entrada)
    return payload
