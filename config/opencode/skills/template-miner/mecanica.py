#!/usr/bin/env python3
"""
Mecânica — template-miner (FORJA #3, newsletter semanal, proposta 3)

POR QUE EXISTE: o ComfyUI da casa (dir "ConfyUI" — typo histórico que escapa
do glob `ComfyUI*`) traz o pacote OFICIAL `comfyui_workflow_templates`
(594 templates no venv-rocm57), mas o render anda por script avulso: os
templates oficiais nunca são cruzados com o inventário de pesos
(~190 GB em ~/pesos confyui via extra_model_paths.yaml). Perguntas como
"o que falta p/ rodar o template oficial X?" hoje exigem abrir o JSON à mão.

O QUE ESTE MÓDULO FAZ (e só isso):
    descobre_comfyui()   -> raiz do servidor instalado (marker folder_paths.py)
    resolve_templates()  -> dir dos templates oficiais (venv > pacote sistema)
    inventario()         -> tabela arquivo -> bytes -> sha curto
    query(consulta)      -> template + pesos FALTANTES (esperado x presente)

O QUE ELE NÃO FAZ: não baixa peso, não edita workflow, não toca config do
servidor. Miner só lê. Nada aqui escreve fora de stdout.

ARMADILHAS QUE ELE FECHA:
    prefixo-de-nome  "minimax_h3_ref2va_outro" NÃO satisfaz "..._pruned..." —
                      o match é de basename EXATO (casefold), nunca substring
    typo do dir      glob `ComfyUI*` case-sensitive perde o "ConfyUI" local —
                      glob_ci + comfy-cli config.ini + scan R102 pegam
    sha curto        sha256(head 1 MiB)[:8] — fingerprint de IDENTIFICAÇÃO,
                      rápido p/ 190 GB; NÃO é hash de integridade (use --sha-full)
    asset de input   LoadImage .png/.mp4 não é peso — filtro por extensão de peso
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterator, Optional

VERSAO = "1.0.0"
SCHEMA = "template-miner/v1"

# extensões que contam como PESO (o resto é asset/config de input)
EXT_PESOS = {".safetensors", ".gguf", ".ckpt", ".pt", ".pth", ".sft", ".bin", ".onnx"}

# nó do workflow -> categoria canônica de models/ (informativa; a presença é
# julgada pelo basename em TODO o inventário, não pela categoria)
NO_PARA_CATEGORIA = {
    "UNETLoader": "unet",
    "VAELoader": "vae",
    "CLIPLoader": "clip",
    "CLIPVisionLoader": "clip_vision",
    "LoraLoader": "loras",
    "LoraLoaderModelOnly": "loras",
    "CheckpointLoaderSimple": "checkpoints",
    "CheckpointLoader": "checkpoints",
    "ControlNetLoader": "controlnet",
    "UpscaleModelLoader": "upscale_models",
}

# aliases documentados (R2: nomenclatura oficial do ComfyUI, não invenção):
# r2v/ref2v = reference-to-video; i2v/t2v/flf2v = modos; max = API Max
ALIASES = {
    "reference": ("reference", "ref2v", "r2v"),
    "i2v": ("i2v", "image2video"),
    "t2v": ("t2v", "text2video"),
    "flf2v": ("flf2v", "firstlast"),
    "ti2v": ("ti2v",),
}

MARKER_RAIZ = "folder_paths.py"
R102_APOIO = Path("{{WORKSPACE}}/programas de apoio")
CABECALHO_SHA = 1024 * 1024  # 1 MiB


# ── utilidades ───────────────────────────────────────────────────────────────
def _glob_ci(base: Path, padrao: str) -> list[Path]:
    """Glob case-INsensitive (Linux: glob nativo perde 'ConfyUI' vs 'ComfyUI')."""
    if not base.is_dir():
        return []
    if padrao.endswith("*"):
        pref = padrao[:-1].lower()
        return sorted(f for f in base.iterdir() if f.name.lower().startswith(pref))
    alvo = padrao.lower()
    return sorted(f for f in base.iterdir() if f.name.lower() == alvo)


def _strings_profundas(obj) -> Iterator[str]:
    """Todo str de widgets_values — pode ser lista aninhada, dict ou escalar."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings_profundas(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _strings_profundas(v)


def _sha8(caminho: Path, completo: bool = False) -> str:
    """sha curto: sha256(head 1 MiB)[:8]. --sha-full hasha o arquivo inteiro."""
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        if completo:
            for bloco in iter(lambda: f.read(1 << 20), b""):
                h.update(bloco)
        else:
            h.update(f.read(CABECALHO_SHA))
    return h.hexdigest()[:8]


# ── (a) descoberta do servidor ───────────────────────────────────────────────
def _valida_raiz(p: Path) -> bool:
    return p.is_dir() and (p / MARKER_RAIZ).is_file()


def _do_config_ini(caminho: Path) -> Optional[Path]:
    """comfy-cli registra default_workspace — mais confiável que glob."""
    try:
        texto = caminho.read_text()
    except OSError:
        return None
    m = re.search(r"^\s*default_workspace\s*=\s*(.+)$", texto, re.M)
    if not m:
        return None
    p = Path(m.group(1).strip()).expanduser()
    return p if _valida_raiz(p) else None


def descobre_comfyui(raiz_busca: Optional[Path] = None,
                     config_ini: Optional[Path] = None) -> dict:
    """Raiz do ComfyUI instalado. Fail-closed: sem marker, não é candidato.

    Estratégias em ordem (a primeira válida com templates vira `escolhido`):
      1. raiz_busca (teste/override hermético — só ela é consultada)
      2. comfy-cli config.ini default_workspace
      3. glob ~/ComfyUI* e {{DATA_DISK}}/ComfyUI* (case-insensitive)
      4. scan R102: programas de apoio/ConfyUI*
    """
    formas: list[tuple[str, list[Path]]] = []
    if raiz_busca is not None:
        formas.append(("raiz_busca", _glob_ci(Path(raiz_busca), "ConfyUI*")))
    else:
        ini = Path(config_ini) if config_ini else Path.home() / ".config/comfy-cli/config.ini"
        p = _do_config_ini(ini)
        formas.append(("comfy-cli config.ini", [p] if p else []))
        formas.append(("glob ~ e {{DATA_DISK}}",
                       _glob_ci(Path.home(), "ComfyUI*") + _glob_ci(Path("{{DATA_DISK}}"), "ComfyUI*")))
        formas.append(("scan R102 programas de apoio", _glob_ci(R102_APOIO, "ConfyUI*")))

    candidatos: list[dict] = []
    for como, brutos in formas:
        for p in brutos:
            if _valida_raiz(p) and str(p) not in [c["path"] for c in candidatos]:
                candidatos.append({"path": str(p), "como": como})

    if not candidatos:
        return {"ok": False, "schema": SCHEMA, "candidatos": [], "escolhido": None,
                "erro": (f"nenhum ComfyUI valido (marker {MARKER_RAIZ}) em: "
                         f"{raiz_busca if raiz_busca else '~/ComfyUI*, {{DATA_DISK}}/ComfyUI*, programas de apoio/'}")}

    # preferir candidato que já resolve templates (venv com o pacote oficial)
    escolhido = None
    for c in candidatos:
        if resolve_templates(Path(c["path"]))["ok"]:
            escolhido = c
            break
    if escolhido is None:
        escolhido = candidatos[0]
    return {"ok": True, "schema": SCHEMA, "candidatos": candidatos,
            "escolhido": escolhido["path"], "erro": None}


# ── templates oficiais ────────────────────────────────────────────────────────
def resolve_templates(comfyui_root: Path) -> dict:
    """Dir com os JSONs oficiais: venv do servidor > pacote do python3 global."""
    root = Path(comfyui_root)
    # venv do próprio servidor: <root>/venv*/lib/*/site-packages/comfyui_workflow_templates*/templates
    achados = sorted(root.glob("venv*/lib/*/site-packages/comfyui_workflow_templates_json/templates"))
    achados += sorted(root.glob("venv*/lib/*/site-packages/comfyui_workflow_templates_media_*/templates"))
    # pacote no python3 global (offline ⇒ se instalado; senão falha honesta)
    fonte = "venv do servidor"
    if not achados:
        try:
            saida = subprocess.run(
                [sys.executable, "-c",
                 "import importlib.util as u,sys\n"
                 "s=u.find_spec('comfyui_workflow_templates_json')\n"
                 "print(s.origin if s else '')"],
                capture_output=True, text=True, timeout=30).stdout.strip()
            if saida:
                achados = [Path(saida).parent / "templates"]
                fonte = "pacote do python3 global"
        except (OSError, subprocess.SubprocessError):
            pass
    achados = [d for d in achados if d.is_dir()]
    if not achados:
        return {"ok": False, "schema": SCHEMA, "dirs": [], "fonte": None,
                "erro": ("comfyui_workflow_templates nao encontrado (nem no venv "
                         "do servidor nem no python3 global) — falha honesta")}
    return {"ok": True, "schema": SCHEMA, "dirs": [str(d) for d in achados],
            "fonte": fonte, "erro": None}


def _indice_templates(templates_dir: Optional[Path], comfyui_root: Optional[Path]) -> dict:
    """{template_id: path_json} lendo os dirs resolvidos. Fail-closed."""
    dirs: list[Path] = []
    if templates_dir is not None:
        dirs = [Path(templates_dir)]
    else:
        r = resolve_templates(Path(comfyui_root))  # type: ignore[arg-type]
        if not r["ok"]:
            return {"ok": False, "erro": r["erro"], "indice": {}}
        dirs = [Path(d) for d in r["dirs"]]
    indice: dict[str, str] = {}
    for d in dirs:
        for j in sorted(d.glob("*.json")):
            indice.setdefault(j.stem, str(j))
    if not indice:
        return {"ok": False, "erro": f"nenhum template .json em {[str(d) for d in dirs]}", "indice": {}}
    return {"ok": True, "erro": None, "indice": indice}


# ── (b) inventário de pesos ──────────────────────────────────────────────────
def _dirs_de_modelos(comfyui_root: Path) -> list[tuple[str, Path]]:
    """(categoria, dir): extra_model_paths.yaml + models/ nativos do servidor."""
    pares: list[tuple[str, Path]] = []
    yaml = Path(comfyui_root) / "extra_model_paths.yaml"
    if yaml.is_file():
        try:
            for linha in yaml.read_text().splitlines():
                m = re.match(r"^\s+(\w[\w]*)\s*:\s*(\S.*)$", linha)
                if m:
                    p = Path(m.group(2).strip().strip("'\"")).expanduser()
                    if p.is_dir():
                        pares.append((m.group(1), p))
        except OSError:
            pass
    nativo = Path(comfyui_root) / "models"
    if nativo.is_dir():
        for sub in sorted(nativo.iterdir()):
            if sub.is_dir():
                pares.append((sub.name, sub))
    # dedup por path real
    vistos: set[str] = set()
    out: list[tuple[str, Path]] = []
    for cat, p in pares:
        chave = str(p)
        if chave not in vistos:
            vistos.add(chave)
            out.append((cat, p))
    return out


def inventario(comfyui_root: Optional[Path] = None, sha_full: bool = False) -> dict:
    """Tabela arquivo -> bytes -> sha curto, sobre os dirs de models."""
    if comfyui_root is None:
        d = descobre_comfyui()
        if not d["ok"]:
            return {"ok": False, "schema": SCHEMA, "n": 0, "pesos": [],
                    "erro": d["erro"]}
        comfyui_root = Path(d["escolhido"])

    pesos: list[dict] = []
    vistos: set[str] = set()
    outros = 0
    for categoria, d in _dirs_de_modelos(Path(comfyui_root)):
        if not d.is_dir():
            continue
        for f in sorted(d.rglob("*")):
            if not f.is_file() or f.name.startswith("."):
                continue
            real = str(f)
            if real in vistos:
                continue
            vistos.add(real)
            if f.suffix.lower() not in EXT_PESOS:
                outros += 1
                continue
            try:
                bytes_ = f.stat().st_size
                sha8 = _sha8(f, completo=sha_full)
            except OSError as e:                                   # noqa: BLE001
                outros += 1
                continue
            pesos.append({"arquivo": f.name, "categoria": categoria,
                          "bytes": bytes_, "sha8": sha8, "caminho": real})
    return {"ok": True, "schema": SCHEMA, "comfyui_root": str(comfyui_root),
            "n": len(pesos), "outros_arquivos": outros,
            "pesos": pesos, "erro": None}


# ── (c) query tipada ─────────────────────────────────────────────────────────
def extrai_pesos_esperados(template: dict) -> list[dict]:
    """Strings de peso nos nós loader do template (assets .png/.mp4 ficam fora)."""
    achados: list[dict] = []
    for no in template.get("nodes", []):
        tipo = no.get("type", "")
        for s in _strings_profundas(no.get("widgets_values")):
            nome = Path(s.replace("\\", "/")).name
            if Path(nome).suffix.lower() in EXT_PESOS:
                achados.append({"esperado": nome,
                                "categoria": NO_PARA_CATEGORIA.get(tipo, "desconhecida"),
                                "no_id": no.get("id")})
    # dedup preservando ordem (mesmo peso em 2 nós conta 1 vez)
    vistos: set[str] = set()
    out = []
    for a in achados:
        if a["esperado"] not in vistos:
            vistos.add(a["esperado"])
            out.append(a)
    return out


def _score_id(id_: str, tokens: list[str]) -> Optional[float]:
    """AND: TODOS os tokens têm de bater (literal=1.0, alias=0.5). None=sem match."""
    id_min = id_.lower()
    total = 0.0
    for t in tokens:
        if t in id_min:
            total += 1.0
        elif any(a in id_min for a in ALIASES.get(t, ())):
            total += 0.5
        else:
            return None
    return total


def query(consulta: str, comfyui_root: Optional[Path] = None,
          templates_dir: Optional[Path] = None, sha_full: bool = False) -> dict:
    """'minimax reference' => JSON do template + pesos FALTANTES. Fail-closed."""
    forma = {"ok": False, "schema": SCHEMA, "consulta": consulta,
             "comfyui_root": None, "template_id": None, "template_path": None,
             "template": None, "pesos": [], "faltantes": [],
             "outros_candidatos": [], "n_inventario": 0, "erro": None}

    if not consulta or not consulta.strip():
        forma["erro"] = "consulta vazia"
        return forma

    if comfyui_root is None:
        d = descobre_comfyui()
        if not d["ok"]:
            forma["erro"] = d["erro"]
            return forma
        comfyui_root = Path(d["escolhido"])
    forma["comfyui_root"] = str(comfyui_root)

    t = _indice_templates(templates_dir, comfyui_root)
    if not t["ok"]:
        forma["erro"] = t["erro"]
        return forma

    tokens = [tk for tk in re.split(r"[\s_\-]+", consulta.strip().lower()) if tk]
    ranked = []
    for tid, path in t["indice"].items():
        s = _score_id(tid, tokens)
        if s is not None:
            # mais score, depois id mais curto (mais específico), depois alfabético
            ranked.append((-s, len(tid), tid, path))
    if not ranked:
        forma["erro"] = (f"nenhum template oficial contem todos os tokens "
                         f"{tokens} — nada inventado")
        return forma
    ranked.sort()
    tid, path = ranked[0][2], ranked[0][3]
    forma["outros_candidatos"] = [{"template_id": r[2], "path": r[3]}
                                  for r in ranked[1:6]]

    try:
        template = json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as e:                     # noqa: BLE001
        forma["erro"] = f"template ilegivel: {type(e).__name__}"
        return forma

    inv = inventario(comfyui_root=Path(comfyui_root), sha_full=sha_full)
    if not inv["ok"]:
        forma["erro"] = inv["erro"]
        return forma
    forma["n_inventario"] = inv["n"]

    por_base = {p["arquivo"].casefold(): p for p in inv["pesos"]}
    pesos, faltantes = [], []
    for esp in extrai_pesos_esperados(template):
        achado = por_base.get(esp["esperado"].casefold())
        pesos.append({"esperado": esp["esperado"], "categoria": esp["categoria"],
                      "no_id": esp["no_id"], "presente": achado is not None,
                      "caminho": achado["caminho"] if achado else None,
                      "bytes": achado["bytes"] if achado else None,
                      "sha8": achado["sha8"] if achado else None})
        if achado is None:
            faltantes.append(esp["esperado"])

    forma.update({"ok": True, "template_id": tid, "template_path": path,
                  "template": template, "pesos": pesos, "faltantes": faltantes,
                  "erro": None})
    return forma


# ── CLI ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    argv = sys.argv[1:]
    flags: dict[str, Optional[str]] = {"--comfyui-root": None, "--templates-dir": None,
                                       "--raiz-busca": None}
    sha_full = False
    pos: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in flags:
            i += 1
            flags[a] = argv[i] if i < len(argv) else None
        elif a == "--sha-full":
            sha_full = True
        else:
            pos.append(a)
        i += 1

    cmd = pos[0] if pos else ""
    root = Path(flags["--comfyui-root"]) if flags["--comfyui-root"] else None
    tdir = Path(flags["--templates-dir"]) if flags["--templates-dir"] else None

    if cmd == "resolve":
        rbusca = Path(flags["--raiz-busca"]) if flags["--raiz-busca"] else None
        out = descobre_comfyui(raiz_busca=rbusca)
    elif cmd == "inventario":
        out = inventario(comfyui_root=root, sha_full=sha_full)
    elif cmd == "query" and len(pos) > 1:
        out = query(" ".join(pos[1:]), comfyui_root=root, templates_dir=tdir,
                    sha_full=sha_full)
    else:
        out = {"ok": False, "schema": SCHEMA, "erro":
               "uso: mecanica.py resolve [--raiz-busca D] | inventario [--comfyui-root D] "
               "| query TEXTO [--comfyui-root D] [--templates-dir D] [--sha-full]"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if out.get("ok") else 2)
