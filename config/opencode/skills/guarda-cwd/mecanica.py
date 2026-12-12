#!/usr/bin/env python3
"""
Mecânica — guarda-cwd

POR QUE EXISTE: o harness declara `permission.edit = "allow"` (plano, sem escopo
de caminho) e `read/bash = {"*": "allow"}` com deny-list de padrões. Isso é
deny-list, não contenção: `rm -rf /*` é negado, `rm -rf {{DATA_DISK}}/*` passa. Um
agente pode tocar em qualquer path das partições liberadas — inclusive o USB
Ventoy (`external_directory`) e `.git/config`.

O Min Agent (fonte: `aprendizados/DqXWZ4LB-20-transcricao-ES.md`) resolve isso
deixando MCPs/Skills/terminal desligados por padrão: "solo va a poder leer,
escribir, editar archivos y carpetas del directorio actual, no puede salir de
ahi". Aí está a ideia; aqui a implementação com a prova.

O QUE ESTE MÓDULO FAZ (e só isso):
    resolve(path) -> caminho ABSOLUTO e REAL (simula symlink, `..`, ~, $VAR)
    contido(path, raiz) -> o path real está dentro da raiz real?
    verifica(paths, raiz) -> veredito categórico, fail-closed

O QUE ELE NÃO FAZ: não impede nada. É um portão que se pode não usar. A
contenção de verdade no opencode é a config `permission` — ver SKILL.md.

ARMADILHA QUE ELE FECHA: `str(p).startswith(str(raiz))` aceita `/srv/dados-segredo`
para raiz `/srv/dados`. Aqui a comparação é por componente (Path.is_relative_to),
então prefixo de nome não vaza.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterable, List, Optional

# Raiz padrão: o diretório de trabalho do processo. Injetável para teste.
VERSAO = "1.0.0"
SCHEMA = "guarda-cwd/v1"


class Bloqueio(Exception):
    """Path fora da raiz. Fail-closed: exceção, nunca resposta vazia."""


def resolve(caminho: str | os.PathLike, cwd: Optional[Path] = None) -> Path:
    """Caminho -> absoluto e REAL.

    REAL é o ponto: resolve symlink. Sem isso, `cwd/link -> /etc` passa como se
    estivesse dentro da raiz. Também expande `~` e `$VAR` e normaliza `..`.
    Não exige existência: um path a ser criado ainda precisa ser julgado.
    """
    base = Path(cwd) if cwd else Path.cwd()
    p = Path(os.path.expandvars(str(caminho))).expanduser()
    if not p.is_absolute():
        p = base / p
    # strict=False: julga path que ainda não existe (create é o caso comum).
    return Path(os.path.realpath(p))


def contido(caminho_resolvido: Path, raiz_resolvida: Path) -> bool:
    """Compara por COMPONENTE, nunca por string.

    `Path.is_relative_to` é o teste correto: `/srv/dados-seguro` NÃO é relativo
    a `/srv/dados`, porque o componente `dados-seguro` != `dados`.
    """
    try:
        return caminho_resolvido.is_relative_to(raiz_resolvida)
    except (ValueError, OSError):
        return False  #-raiz em disco diferente ou erro -> nega (fail-closed)


def verifica(caminhos: Iterable[str], raiz: Optional[str] = None,
             cwd: Optional[Path] = None) -> dict:
    """Veredito categórico sobre um lote de paths. Fail-closed em tudo.

    Retorna sempre a MESMA forma, em qualquer caminho de código:
        {"ok": bool, "schema": str, "raiz": str,
         "permitidos": [...], "bloqueados": [{"path", "motivo"}], "erro": str|None}
    """
    base = Path(cwd) if cwd else Path.cwd()
    try:
        r = resolve(raiz if raiz is not None else ".", cwd=base)
        if not r.is_dir():
            return {"ok": False, "schema": SCHEMA, "raiz": str(r), "permitidos": [],
                    "bloqueados": [], "erro": f"raiz nao e diretorio: {r}"}
    except Exception as e:                                   # noqa: BLE001
        return {"ok": False, "schema": SCHEMA, "raiz": "", "permitidos": [],
                "bloqueados": [], "erro": f"raiz irresolvivel: {type(e).__name__}"}

    ok_list: List[str] = []
    ruins: List[dict] = []
    for c in caminhos:
        try:
            real = resolve(c, cwd=base)
        except Exception as e:                               # noqa: BLE001
            ruins.append({"path": str(c), "motivo": f"irresolvivel:{type(e).__name__}"})
            continue
        if contido(real, r):
            ok_list.append(str(real))
        else:
            # motivo distingue: saiu pela raiz vs. nem ao menos era relativo
            dentro = real.is_relative_to(base.resolve()) if base.exists() else False
            motivo = "fora-da-raiz" if dentro else "fora-do-escopo"
            ruins.append({"path": str(real), "motivo": motivo})

    return {"ok": not ruins, "schema": SCHEMA, "raiz": str(r),
            "permitidos": ok_list, "bloqueados": ruins, "erro": None}


def toca_dentro(caminhos: Iterable[str], raiz: Optional[str] = None,
                cwd: Optional[Path] = None) -> bool:
    """Bool para gate rápido. False se QUALQUER path estiver fora.

    Aceita `cwd` como `verifica` — sem ele o portão usaria o diretório do
    processo e não conseguiria julgar paths relativos contra outra raiz, que é
    justamente o caso do teste. Gap de API pego pelo proprio TDD.
    """
    return verifica(caminhos, raiz, cwd=cwd)["ok"]


if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    if args and args[0] == "--selftest":
        base = Path.cwd()
        r = verifica(["a.txt", "../fora.txt", "sub/b.txt"], ".", cwd=base)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        sys.exit(0 if r["ok"] is False else 1)
    raiz = None
    paths: List[str] = []
    i = 0
    while i < len(args):
        if args[i] == "--raiz":
            i += 1
            raiz = args[i] if i < len(args) else None
        else:
            paths.append(args[i])
        i += 1
    out = verifica(paths or ["."], raiz)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if out["ok"] else 2)
