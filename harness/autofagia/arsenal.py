#!/usr/bin/env python3
"""
arsenal v2 — Consulta rica do arsenal de autofagia/helenização (modo MIX).

REFATORAÇÕES CRÍTICAS (v1 → v2):
  • Paths via env var ECC_HARNESS_ROOT (portabilidade)
  • Tratamento de exceção em todas as operações I/O
  • Validação do output de integration.py antes de parsear JSON
  • Saída JSON com ensure_ascii=False (Unicode legível)
  • Lazy evaluation: só processa categorias necessárias
  • Códigos de retorno apropriados (0=sucesso, 1=erro, 2=dados inválidos)
  • Logging estruturado
  • Type hints completos
  • Filtro --pads funciona corretamente (pré-filtra, não pós-filtra)

PROTEGE A JANELA DE CONTEXTO DO ORQUESTRADOR:
  Em vez de ler READMEs/artefatos (100KB+), o orquestrador consulta este
  resumo de metadados — auto-descoberto, sem entrada do usuário.

Combina:
  - harness/registry.json   (auto-descoberta das 6 categorias: plugins, mcp,
    lsp, hooks, skills, subagents)
  - agent-registry.json       (metadados ricos dos alvos helenizados: padrões
    absorvidos, formato orquestrável, origem, tags)

Uso:
  gran-mestre arsenal                     → resumo global
  gran-mestre arsenal --cat skills|hooks  → 1 categoria
  gran-mestre arsenal --fresh             → reconstrói registry antes
  gran-mestre arsenal --json              → saída JSON (para automação)
  gran-mestre arsenal --pads              → só alvos com padrões absorvidos
"""

import argparse
import json
import logging
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ── Configuração ──────────────────────────────────────────────────────────

HOME = Path.home()


def _resolve_harness_root() -> Path:
    """Resolve a raiz do harness sem depender de env var correta.

    Ordem: ECC_HARNESS_ROOT (se existir no disco) → candidatos canônicos
    conhecidos → fallback do default histórico. Evita que --fresh escreva
    o registry no path errado quando a env var está vazia.
    """
    env = os.environ.get("ECC_HARNESS_ROOT", "").strip()
    candidates = []
    if env:
        candidates.append(Path(env))
    candidates += [
        Path("{{WORKSPACE}}"),
        Path("{{DATA_DISK}}"),
    ]
    for cand in candidates:
        try:
            if (cand / "harness" / "autofagia" / "arsenal.py").exists():
                return cand
        except OSError:
            continue
    return Path(env) if env else Path("{{DATA_DISK}}")


HARNESS_ROOT = _resolve_harness_root()
REGISTRY_PATH = HARNESS_ROOT / "harness" / "registry.json"
AGENT_REGISTRY_PATH = (
    HARNESS_ROOT / "opencode" / "config" / "agents" / "gran-mestre" / "agent-registry.json"
)
LOG_DIR = HARNESS_ROOT / "harness" / "logs"

# Raiz do config opencode versionado no repo (fonte secundária; a primária
# é ~/.config/opencode, que é o que o runtime realmente lê).
REPO_OPENCODE = (
    HARNESS_ROOT / "programas de apoio" / "opencode" / "config" / "opencode"
)
REPO_OPENCODE_CANON = Path(
    "{{WORKSPACE}}/programas de apoio/opencode/config/opencode"
)

CATS: List[str] = ["plugins", "mcp", "lsp", "hooks", "skills", "subagents"]

# ── Logging estruturado ───────────────────────────────────────────────────

class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "script": "arsenal",
        }, ensure_ascii=False)


def setup_logging() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("arsenal")
    logger.setLevel(logging.DEBUG)

    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(logging.WARNING)
    handler.setFormatter(JSONFormatter())
    logger.addHandler(handler)

    file_handler = logging.FileHandler(LOG_DIR / "arsenal.log")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(JSONFormatter())
    logger.addHandler(file_handler)

    return logger


LOG = setup_logging()

# ── Data classes ──────────────────────────────────────────────────────────

@dataclass
class HelenizedEntry:
    id: str
    framework: Optional[str]
    padroes: int
    formato: Dict[str, bool]
    tags: List[str]
    status: Optional[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "framework": self.framework,
            "padroes": self.padroes,
            "formato": self.formato,
            "tags": self.tags,
            "status": self.status,
        }


@dataclass
class ArsenalSummary:
    categories: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    helenizados: List[HelenizedEntry] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            **self.categories,
            "helenizados": [h.to_dict() for h in self.helenizados],
            "_meta": self.meta,
        }


# ── JSONC tolerante (opencode.jsonc tem // comentários + trailing commas) ──

_TRAILING_COMMA_RE = re.compile(r",(\s*[}\]])")


def strip_jsonc_comments(text: str) -> str:
    """Remove // linha e /* bloco/ fora de strings (URLs com // preservadas)."""
    out: List[str] = []
    i, n = 0, len(text)
    in_str = False
    esc = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
        else:
            if ch == '"':
                in_str = True
                out.append(ch)
                i += 1
            elif ch == "/" and i + 1 < n and text[i + 1] == "/":
                while i < n and text[i] != "\n":
                    i += 1
            elif ch == "/" and i + 1 < n and text[i + 1] == "*":
                i += 2
                while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                    i += 1
                i += 2
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def load_jsonc(path: Path) -> Dict[str, Any]:
    """Carrega JSONC (comentários + trailing commas tolerados)."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise
    except OSError as e:
        raise RuntimeError(f"Não foi possível ler {path}: {e}")
    cleaned = _TRAILING_COMMA_RE.sub(r"\1", strip_jsonc_comments(text))
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"JSONC inválido em {path}: {e}")
    if not isinstance(data, dict):
        raise RuntimeError(f"JSONC raiz não é objeto em {path}")
    return data


# ── Descoberta direta (fix hefesto-mix-fix-arsenal-registry) ──────────
#
# O registry STALE vinha de delegar a integration.py, que (a) aponta para
# paths inexistentes (opencode.json sem sufixo .jsonc, agent/agents no
# plural, só plugins/ sem plugin/) e (b) imprime só CONTAGENS no stdout,
# que eram persistidas como se fossem o registry. Descoberta agora é
# direta, com fontes reais e campo honesto `_fontes` por categoria.
# Diretório ausente = 0 itens, sem erro.

# LSP por BINÁRIO no PATH — fonte declarada no registry (`_fontes['lsp']`).
# Lista FIXA e explícita (não varre PATH): só entra o que `shutil.which`
# confirmar no disco; ausente = não entra, sem invenção.
LSP_BINARIES: List[Tuple[str, str]] = [   # (linguagem, binário)
    ("rust", "rust-analyzer"),
    ("c/c++", "clangd"),
    ("python", "basedpyright"),
]


def _which(binary: str) -> Optional[str]:
    """Resolve um binário no PATH. Ausente => None (nunca inventa path)."""
    try:
        return shutil.which(binary)
    except (OSError, ValueError) as e:
        LOG.warning(f"which({binary}) falhou: {e}")
        return None


@dataclass
class DiscoverySources:
    jsonc_candidates: List[Path] = field(default_factory=list)
    plugin_dirs: List[Path] = field(default_factory=list)
    agent_dirs: List[Path] = field(default_factory=list)
    skill_dirs: List[Path] = field(default_factory=list)
    lsp_files: List[Path] = field(default_factory=list)
    # (linguagem, binário) declarados p/ descoberta LSP por PATH.
    # Vazio = descoberta só por arquivo (fixtures/testes determinísticos).
    lsp_binaries: List[Tuple[str, str]] = field(default_factory=list)


def default_sources() -> DiscoverySources:
    home_cfg = HOME / ".config" / "opencode"
    repo_candidates = [REPO_OPENCODE, REPO_OPENCODE_CANON]
    repo_cfg = next(
        (p for p in repo_candidates if p.is_dir()),
        REPO_OPENCODE_CANON,
    )
    seen: List[Path] = []
    for p in [home_cfg / "opencode.jsonc", repo_cfg / "opencode.jsonc"]:
        if p not in seen:
            seen.append(p)
    return DiscoverySources(
        jsonc_candidates=seen,
        plugin_dirs=[home_cfg / "plugin", home_cfg / "plugins"],
        agent_dirs=[home_cfg / "agent", repo_cfg / "agent"],
        skill_dirs=[home_cfg / "skills", repo_cfg / "skills"],
        lsp_files=[home_cfg / "lsp.json", repo_cfg / "lsp.json"],
        lsp_binaries=list(LSP_BINARIES),
    )


PLUGIN_SUFFIXES = {".ts", ".js"}

_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---", re.DOTALL)


def _skill_description(skill_md: Path) -> str:
    try:
        content = skill_md.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    m = _FRONTMATTER_RE.match(content)
    if not m:
        return ""
    for line in m.group(1).split("\n"):
        if ":" in line:
            key, value = line.split(":", 1)
            if key.strip() == "description":
                return value.strip().strip('"').strip("'")
    return ""


class Discovery:
    """Descoberta direta das 6 categorias a partir das fontes reais."""

    def __init__(self, sources: Optional[DiscoverySources] = None) -> None:
        self.sources = sources or default_sources()
        self.fontes: Dict[str, str] = {}
        self._jsonc_path: Optional[Path] = None
        self._jsonc_data: Optional[Dict[str, Any]] = None

    # -- opencode.jsonc --

    def jsonc(self) -> Tuple[Optional[Path], Dict[str, Any]]:
        if self._jsonc_data is not None:
            return self._jsonc_path, self._jsonc_data
        for cand in self.sources.jsonc_candidates:
            try:
                if cand.is_file():
                    self._jsonc_path = cand
                    self._jsonc_data = load_jsonc(cand)
                    return self._jsonc_path, self._jsonc_data
            except (RuntimeError, OSError) as e:
                LOG.warning(f"jsonc ignorado ({cand}): {e}")
        self._jsonc_data = {}
        return None, {}

    # -- plugins: plugin/*.ts|js + plugins/*.ts|js --

    def discover_plugins(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        seen: set = set()
        used: List[str] = []
        for d in self.sources.plugin_dirs:
            try:
                if not d.is_dir():
                    continue
            except OSError:
                continue
            used.append(str(d))
            for entry in sorted(d.iterdir()):
                try:
                    if not entry.is_file() or entry.suffix not in PLUGIN_SUFFIXES:
                        continue
                except OSError:
                    continue
                if entry.stem in seen:
                    continue
                seen.add(entry.stem)
                items.append({
                    "name": entry.stem,
                    "filename": entry.name,
                    "type": entry.suffix.lstrip("."),
                    "path": str(entry),
                    "source": str(d),
                })
        self.fontes["plugins"] = f"dir-scan:{'|'.join(used) or 'nenhum-diretorio-encontrado'}"
        return items

    # -- mcp: seção mcp do opencode.jsonc --

    def discover_mcp(self) -> List[Dict[str, Any]]:
        path, cfg = self.jsonc()
        mcp = cfg.get("mcp") or {}
        items = []
        if isinstance(mcp, dict):
            for name, spec in mcp.items():
                if not isinstance(spec, dict):
                    spec = {}
                items.append({
                    "name": name,
                    "type": spec.get("type", ""),
                    "enabled": spec.get("enabled", True),
                })
        self.fontes["mcp"] = f"opencode.jsonc:{path}" if path else (
            f"ausente:{'|'.join(str(c) for c in self.sources.jsonc_candidates)}"
        )
        return items

    # -- hooks: seção hooks do opencode.jsonc → {evento: [cmds]} --

    def discover_hooks(self) -> Dict[str, Any]:
        path, cfg = self.jsonc()
        raw = cfg.get("hooks") or {}
        eventos: Dict[str, List[str]] = {}
        if isinstance(raw, dict):
            for evento, cmds in raw.items():
                if isinstance(cmds, list):
                    eventos[evento] = [str(c) for c in cmds]
                elif cmds is not None:
                    eventos[evento] = [str(cmds)]
        total = sum(len(v) for v in eventos.values())
        self.fontes["hooks"] = f"opencode.jsonc:{path}" if path else (
            f"ausente:{'|'.join(str(c) for c in self.sources.jsonc_candidates)}"
        )
        return {"total": total, "eventos": eventos}

    # -- lsp: seção lsp do jsonc + lsp.json + binário no PATH (declarado) --

    def discover_lsp(self) -> List[Dict[str, Any]]:
        _, cfg = self.jsonc()
        items: List[Dict[str, Any]] = []
        lsp = cfg.get("lsp") or {}
        if isinstance(lsp, dict):
            for lang, spec in lsp.items():
                items.append({"name": lang, "spec": spec})
        for cand in self.sources.lsp_files:
            try:
                if cand.is_file():
                    data = json.loads(cand.read_text(encoding="utf-8"))
                    if isinstance(data, dict):
                        for lang, spec in data.items():
                            if all(i.get("name") != lang for i in items):
                                items.append({"name": lang, "spec": spec, "source": str(cand)})
            except (OSError, json.JSONDecodeError, ValueError) as e:
                LOG.warning(f"lsp ignorado ({cand}): {e}")

        # Binário no PATH (shutil.which) — fonte DECLARADA no registry.
        # Lista explícita em sources.lsp_binaries; binário ausente não gera
        # item (só existe o que existe) e nunca invenção de path.
        declarados: List[Tuple[str, str]] = list(self.sources.lsp_binaries)
        for lang, binary in declarados:
            if any(i.get("name") == lang for i in items):
                continue
            bin_path = _which(binary)
            if not bin_path:
                continue
            items.append({
                "name": lang,
                "language": lang,
                "command": binary,
                "path": bin_path,
                "detected": "binary",
            })

        fonte = "opencode.jsonc+lsp.json"
        if declarados:
            fonte += "+shutil.which[%s]" % "|".join(b for _, b in declarados)
        if not items:
            fonte += " (nenhuma-fonte-com-dados)"
        self.fontes["lsp"] = fonte
        return items

    # -- skills: dirs com SKILL.md (união home + repo, dedupe por nome) --

    def discover_skills(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        seen: set = set()
        used: List[str] = []
        for d in self.sources.skill_dirs:
            try:
                if not d.is_dir():
                    continue
            except OSError:
                continue
            used.append(str(d))
            for sub in sorted(d.iterdir()):
                try:
                    if not sub.is_dir():
                        continue
                    skill_md = sub / "SKILL.md"
                    if not skill_md.is_file():
                        continue
                except OSError:
                    continue
                if sub.name in seen:
                    continue
                seen.add(sub.name)
                items.append({
                    "name": sub.name,
                    "description": _skill_description(skill_md),
                    "path": str(sub),
                    "source": str(d),
                })
        self.fontes["skills"] = f"dir-scan:{'|'.join(used) or 'nenhum-diretorio-encontrado'}"
        return items

    # -- subagents: agent/*.md + agent/*/*.md (união home + repo) --

    def discover_subagents(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        seen: set = set()
        used: List[str] = []
        for d in self.sources.agent_dirs:
            try:
                if not d.is_dir():
                    continue
            except OSError:
                continue
            used.append(str(d))
            try:
                files = sorted(d.glob("*.md")) + sorted(d.glob("*/*.md"))
            except OSError:
                continue
            for f in files:
                try:
                    if not f.is_file() or f.name.startswith("_"):
                        continue
                except OSError:
                    continue
                if f.stem in seen:
                    continue
                seen.add(f.stem)
                items.append({"name": f.stem, "path": str(f), "source": str(d)})
        self.fontes["subagents"] = f"dir-scan:{'|'.join(used) or 'nenhum-diretorio-encontrado'}"
        return items

    def discover_all(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "plugins": self.discover_plugins(),
            "mcp": self.discover_mcp(),
            "lsp": self.discover_lsp(),
            "hooks": self.discover_hooks(),
            "skills": self.discover_skills(),
            "subagents": self.discover_subagents(),
        }
        now = datetime.now(timezone.utc).isoformat()
        data["_fontes"] = dict(self.fontes)
        data["gerado_em"] = now
        data["timestamp"] = now  # alias compat: consumidores antigos liam 'timestamp'
        return data


# ── Registry Loader ───────────────────────────────────────────────────────

class RegistryLoader:
    def __init__(self, registry_path: Path, agent_registry_path: Path) -> None:
        self.registry_path = registry_path
        self.agent_registry_path = agent_registry_path

    def build_fresh(self) -> Dict[str, Any]:
        """Reconstrói o registry via descoberta DIRETA das fontes reais.

        (Antes delegava a integration.py, que aponta para paths inexistentes
        e imprime só contagens — origem do registry STALE.)
        """
        discovery = Discovery()
        data = discovery.discover_all()

        # Persiste com escrita atômica + lock (mesmo padrão do helenize_deploy — R10-predição c)
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.registry_path.with_suffix(".lock")
        import fcntl
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            tmp_fd, tmp = tempfile.mkstemp(dir=self.registry_path.parent, suffix=".tmp")
            try:
                with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                os.replace(tmp, self.registry_path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(fd)
        LOG.info(f"Registry reconstruído e salvo atômicamente: {self.registry_path}")
        return data

    def load(self) -> Dict[str, Any]:
        if not self.registry_path.exists():
            LOG.info("Registry não existe, reconstruindo...")
            return self.build_fresh()

        try:
            text = self.registry_path.read_text(encoding="utf-8")
            return json.loads(text)
        except json.JSONDecodeError as e:
            LOG.error(f"Registry corrompido: {e}")
            raise RuntimeError(f"Registry corrompido em {self.registry_path}: {e}")
        except Exception as e:
            LOG.error(f"Erro lendo registry: {e}")
            raise

    def load_agent_meta(self) -> Dict[str, Any]:
        if not self.agent_registry_path.exists():
            LOG.warning(f"Agent registry não encontrado: {self.agent_registry_path}")
            return {}
        try:
            text = self.agent_registry_path.read_text(encoding="utf-8")
            return json.loads(text)
        except json.JSONDecodeError as e:
            LOG.error(f"Agent registry corrompido: {e}")
            return {}
        except Exception as e:
            LOG.error(f"Erro lendo agent registry: {e}")
            return {}


# ── Summarizer ────────────────────────────────────────────────────────────

def _split_raw(raw: Any) -> Tuple[int, List[Any]]:
    """Normaliza registry cru → (total, itens).

    Aceita int (contagem legada) | list (itens) | dict com 'total'
    (ex. hooks {total, eventos}) | dict mapa {evento: [cmds]} |
    dict genérico {nome: spec}. Chaves privadas (_*) são ignoradas.
    """
    if isinstance(raw, (int, float)):
        return int(raw), []
    if isinstance(raw, list):
        return len(raw), raw
    if isinstance(raw, dict):
        if isinstance(raw.get("total"), (int, float)):
            ev = raw.get("eventos")
            if isinstance(ev, dict):
                flat: List[Any] = [
                    {"name": f"{evento}[{i}]", "evento": evento, "cmd": cmd}
                    for evento, cmds in ev.items()
                    for i, cmd in enumerate(
                        cmds if isinstance(cmds, list) else [cmds]
                    )
                ]
                return int(raw["total"]), flat
            itens = raw.get("itens", [])
            return int(raw["total"]), itens if isinstance(itens, list) else []
        if isinstance(raw.get("eventos"), dict):
            ev = raw["eventos"]
            flat = [
                {"name": f"{evento}[{i}]", "evento": evento, "cmd": cmd}
                for evento, cmds in ev.items()
                for i, cmd in enumerate(
                    cmds if isinstance(cmds, list) else [cmds]
                )
            ]
            return sum(
                len(v) if isinstance(v, list) else 1 for v in ev.values()
            ), flat
        public = {k: v for k, v in raw.items() if not str(k).startswith("_")}
        return len(public), [
            {"name": k, **(v if isinstance(v, dict) else {"value": v})}
            for k, v in public.items()
        ]
    return 0, []


class Summarizer:
    def __init__(self, registry: Dict[str, Any], agent_meta: Dict[str, Any]) -> None:
        self.registry = registry
        self.agent_meta = agent_meta

    def summarize(
        self,
        cat_filter: Optional[str] = None,
        only_with_pads: bool = False,
    ) -> ArsenalSummary:
        summary = ArsenalSummary()

        # Categorias (lazy: só processa a filtrada se especificado)
        # Registry pode vir int (contagem legada) | list (itens) | dict
        # (ex. hooks {total, eventos}).
        cats_to_process = [cat_filter] if cat_filter else CATS
        for cat in cats_to_process:
            if cat is None:
                continue
            raw = self.registry.get(cat, [])
            total, items = _split_raw(raw)
            cat_dict: Dict[str, Any] = {
                "total": total,
                "itens": items,
            }
            if isinstance(raw, dict) and isinstance(raw.get("eventos"), dict):
                cat_dict["eventos"] = raw["eventos"]
            summary.categories[cat] = cat_dict

        # Helenizados
        helenized: List[HelenizedEntry] = []
        for e in self.agent_meta.get("entries", []):
            origem = e.get("origem") or {}
            if origem.get("tipo_origem") != "framework-externo":
                continue

            num_padroes = e.get("numero_padraes", 0)
            if only_with_pads and num_padroes == 0:
                continue

            helenized.append(HelenizedEntry(
                id=e.get("id", "?"),
                framework=origem.get("framework"),
                padroes=num_padroes,
                formato=e.get("formato_orquestravel") or {},
                tags=(e.get("tags") or [])[:3],
                status=e.get("status"),
            ))

        summary.helenizados = helenized
        summary.meta = {
            "fonte_registry": str(REGISTRY_PATH),
            "fonte_agents": str(AGENT_REGISTRY_PATH),
            "total_helenizados": len(helenized),
            "total_artefatos_globais": sum(
                _split_raw(self.registry.get(c))[0] for c in CATS
            ),
            # fontes DECLARADAS por categoria (campo honesto gravado no
            # registry pelo --fresh) — ex.: lsp declara shutil.which[...]
            "fontes": dict(self.registry.get("_fontes") or {}),
            "gerado_em": datetime.now(timezone.utc).isoformat(),
        }
        return summary


# ── Formatter ─────────────────────────────────────────────────────────────

class Formatter:
    @staticmethod
    def format_json(summary: ArsenalSummary) -> str:
        return json.dumps(summary.to_dict(), ensure_ascii=False, indent=1)

    @staticmethod
    def format_pretty(summary: ArsenalSummary, cat_filter: Optional[str] = None) -> str:
        lines: List[str] = []
        m = summary.meta
        lines.append("═══ ARSENAL v2 — Metadados de Orquestração (protege janela de contexto) ═══")
        lines.append(f"Registry: {m['fonte_registry']}")
        lines.append(f"Agent Registry: {m['fonte_agents']}")
        lines.append(f"Gerado: {m['gerado_em']}")
        lines.append(f"TOTAL artefatos (6 cat): {m['total_artefatos_globais']} | Helenizados: {m['total_helenizados']}\n")

        if cat_filter:
            items = summary.categories.get(cat_filter, {}).get("itens", [])
            fonte = (m.get("fontes") or {}).get(cat_filter)
            if fonte:
                lines.append(f"Fonte {cat_filter}: {fonte}")
            lines.append(f"┌─ {cat_filter.upper()} ({len(items)})")
            for it in items:
                nome = it.get("name") or it.get("id") or it.get("path") or str(it)[:60]
                nome = nome.replace(str(HOME), "~") if nome else "?"
                lines.append(f"│   • {nome}")
            lines.append("└")
            return "\n".join(lines)

        for cat in CATS:
            cat_data = summary.categories.get(cat, {})
            total = cat_data.get("total", 0)
            lines.append(f"▸ {cat:<12} {total}")
            if total and cat in ("skills", "subagents", "hooks", "plugins"):
                names = []
                for it in cat_data.get("itens", [])[:8]:
                    n = it.get("name") or it.get("id") or ""
                    n = n.replace(str(HOME), "~") if n else "?"
                    names.append(n)
                lines.append(f"    exemplos: {', '.join(names)}{'…' if total > 8 else ''}")

        lines.append("\n▸ HELENIZADOS (framework-externo, orquestráveis):")
        for h in summary.helenizados:
            f = h.formato
            fm = (
                f"{'S' if f.get('skill') else '.'}"
                f"{'A' if f.get('subagent') else '.'}"
                f"{'H' if f.get('hook') else '.'}"
                f"{'P' if f.get('plugin') else '.'}"
                f"{'M' if f.get('mcp') else '.'}"
                f"{'L' if f.get('lsp') else '.'}"
            )
            lines.append(
                f"    '{h.id}' ← {h.framework or '?'}  "
                f"padrões:{h.padroes}  [{fm}]  {h.status or '?'}")

        return "\n".join(lines)


# ── Main ──────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(
        prog="gran-mestre arsenal",
        description="Consulta rica do arsenal de autofagia/helenização (modo MIX).",
    )
    ap.add_argument("--cat", choices=CATS, help="filtrar por categoria")
    ap.add_argument("--fresh", action="store_true", help="reconstruir registry antes")
    ap.add_argument("--json", action="store_true", help="saída JSON completa")
    ap.add_argument("--pads", action="store_true", help="mostrar só alvos com padrões")
    args = ap.parse_args()

    try:
        loader = RegistryLoader(REGISTRY_PATH, AGENT_REGISTRY_PATH)
        registry = loader.build_fresh() if args.fresh else loader.load()
        agent_meta = loader.load_agent_meta()

        summarizer = Summarizer(registry, agent_meta)
        summary = summarizer.summarize(
            cat_filter=args.cat,
            only_with_pads=args.pads,
        )

        if args.json:
            print(Formatter.format_json(summary))
        else:
            print(Formatter.format_pretty(summary, cat_filter=args.cat))

        return 0

    except FileNotFoundError as e:
        LOG.error(str(e))
        print(f"✗ Arquivo não encontrado: {e}", file=sys.stderr)
        return 1
    except (RuntimeError, json.JSONDecodeError) as e:
        LOG.error(f"Dados inválidos: {e}")
        print(f"✗ Dados inválidos: {e}", file=sys.stderr)
        return 2
    except Exception as e:
        LOG.exception("Erro inesperado")
        print(f"✗ Erro inesperado: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
