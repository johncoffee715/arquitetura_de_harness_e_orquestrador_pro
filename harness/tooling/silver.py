#!/usr/bin/env python3
"""silver.py — Protocolo Silver: two-phase commit para mutações do vault curado.

FASE 1 (propor → decidir): agente cria proposta em revisao/pendente/; humano
decide (aprovar|rejeitar|adiar) — ZERO mutação do gold neste ponto (gate HITL).
FASE 2 (aplicar): só propostas aprovadas tocam o gold, com rastro git por
mutação (auto-commit --only) e verificação de alvo sujo. Conflitos (atualizar
alvo existente) são CONTESTED: nota de comparação + segunda decisão explícita.

Idempotência (E-7): propor contra um target+content_hash já APLICADA →
`IDEMPOTENTE <id>` exit 0, nada criado.

Provenance: helenizado de Wanderloots "What Is An Agentic Librarian?"
(E-7 hash idempotente, E-8 contested, E-11 two-phase, E-15 git transacional) +
Julian Goldie "Hermes Obsidian Is ABSURD!" (write-back loop por job).
Hefesto wave-1, 2026-09-28. PYTHON STDLIB PURA (padrão mecanica.py/crivo-padrao).

Uso:
  silver.py propor --target <rel-no-vault> --operacao criar|atualizar|remover \
      --source <fonte> [--arquivo <path> | --nota "texto"]
  silver.py decidir <id> --veredito aprovar|rejeitar|adiar|aprovar-conflito [--feedback "..."]
  silver.py aplicar [--id <id>] [--todas-aprovadas] [--dry-run]
  silver.py auditar

Exit: 0 ok/idempotente | 1 nada aplicado (itens pulados) | 2 erro fail-closed
"""
import argparse
import datetime
import hashlib
import pathlib
import re
import subprocess
import sys

VAULT_PADRAO = pathlib.Path("{{WORKSPACE}}/cerebro com IA")
OPERACOES = ("criar", "atualizar", "remover")
VEREDITOS_1A = ("aprovar", "rejeitar", "adiar")
STATUS_ACEITOS = ("pendente", "aprovada", "rejeitada", "adiada", "aplicada")
# chaves sem as quais a proposta é lixo (fail-closed, nunca exceção silenciosa)
FM_CORE = ("id", "ts_created", "target", "operacao", "source",
           "content_hash", "status")


class SilverError(Exception):
    """Erro explícito — sempre vira mensagem no stderr, nunca traceback mudo."""


# ------------------------------------------------------------ frontmatter ---
def yaml_quote(valor: str) -> str:
    return '"' + valor.replace("\\", "\\\\").replace('"', '\\"') + '"'


def dump_frontmatter(fm: dict) -> str:
    linhas = ["---"]
    for k, v in fm.items():
        if isinstance(v, list):
            linhas.append(f"{k}: [{' '.join(yaml_quote(str(i)) for i in v)}]"
                          if v else f"{k}: []")
        elif isinstance(v, bool):
            linhas.append(f"{k}: {'true' if v else 'false'}")
        else:
            linhas.append(f"{k}: {yaml_quote(str(v))}")
    linhas.append("---")
    return "\n".join(linhas)


def yaml_unquote(valor: str) -> str:
    return valor.replace('\\"', '"').replace("\\\\", "\\")


def parse_frontmatter(texto: str) -> dict:
    """Parser estrito: dict plano `chave: valor`, listas inline, bools.
    Frontmatter incompleto/ausente → SilverError nomeando o problema."""
    if not texto.startswith("---\n"):
        raise SilverError("sem frontmatter (falta '---' inicial)")
    fim = texto.find("\n---", 4)
    if fim < 0:
        raise SilverError("frontmatter não fechado (falta '---' final)")
    fm: dict = {}
    for linha in texto[4:fim].splitlines():
        if not linha.strip():
            continue
        if ":" not in linha:
            raise SilverError(f"linha sem 'chave: valor': {linha!r}")
        k, v = linha.split(":", 1)
        k, v = k.strip(), v.strip()
        if not k:
            raise SilverError(f"chave vazia na linha {linha!r}")
        if v.startswith("[") and v.endswith("]"):
            dentro = v[1:-1].strip()
            fm[k] = [yaml_unquote(i.strip()) for i in dentro.split('", "')] if dentro else []
        elif v in ("true", "false"):
            fm[k] = (v == "true")
        elif v.startswith('"') and v.endswith('"') and len(v) >= 2:
            fm[k] = yaml_unquote(v[1:-1])
        else:
            fm[k] = v
    faltando = [k for k in FM_CORE if k not in fm]
    if faltando:
        raise SilverError(f"frontmatter incompleto — falta: {', '.join(faltando)}")
    return fm


def body_of(texto: str) -> str:
    """Corpo da proposta = tudo depois do frontmatter."""
    m = re.match(r"^---\n.*?\n---\n?", texto, re.S)
    return texto[m.end():] if m else texto


def carregar_proposta(path: pathlib.Path) -> dict:
    try:
        texto = path.read_text(encoding="utf-8")
    except OSError as e:
        raise SilverError(f"ilegível: {path} ({e})")
    fm = parse_frontmatter(texto)
    if fm["operacao"] not in OPERACOES:
        raise SilverError(f"{path.name}: operacao inválida: {fm['operacao']!r}")
    if fm["status"] not in STATUS_ACEITOS:
        raise SilverError(f"{path.name}: status inválido: {fm['status']!r}")
    fm["_path"] = path
    fm["_body"] = body_of(texto)
    return fm


def gravar_proposta(fm: dict) -> None:
    """Regrava a proposta preservando o corpo byte-a-byte."""
    limpo = {k: v for k, v in fm.items() if not k.startswith("_")}
    fm["_path"].write_text(dump_frontmatter(limpo) + "\n" + fm["_body"],
                           encoding="utf-8")


# ----------------------------------------------------------------- helpers ---
def validar_target(target: str) -> str:
    """Target é SEMPRE relativo ao vault; caminho absoluto ou com '..' é erro."""
    if target.startswith("/") or target.startswith("\\"):
        raise SilverError(f"target absoluto proibido: {target!r}")
    partes = pathlib.PurePosixPath(target).parts
    if ".." in partes:
        raise SilverError(f"target com '..' proibido: {target!r}")
    if not target.strip():
        raise SilverError("target vazio")
    return target


def slugificar(target: str) -> str:
    base = pathlib.PurePosixPath(target).name
    base = base.rsplit(".", 1)[0] if "." in base else base
    slug = "".join(c if c.isalnum() else "-" for c in base.lower())[:40].strip("-")
    return slug or "proposta"


def agora_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="microseconds")


def repo_root(vault: pathlib.Path) -> pathlib.Path:
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=str(vault),
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SilverError("vault não está num repo git")
    return pathlib.Path(r.stdout.strip())


def git_run(repo: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True)


def target_sujo(repo: pathlib.Path, vault: pathlib.Path, target: str) -> bool:
    """True se o alvo tem mudança não-commitada (qualquer linha do porcelain)."""
    rel = pathlib.PurePosixPath(vault.relative_to(repo)) / target
    r = git_run(repo, "status", "--porcelain", "--", str(rel))
    if r.returncode != 0:  # fail-closed: git doente = alvo sujo
        return True
    return bool(r.stdout.strip())


def scan_propostas(vault: pathlib.Path, subdirs=("pendente", "decididas")) -> list:
    out = []
    for sub in subdirs:
        d = vault / "revisao" / sub
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.md")):
            try:
                out.append(carregar_proposta(p))
            except SilverError as e:
                print(f"AVISO: proposta ilegível ignorada — {e}", file=sys.stderr)
    return out


# ------------------------------------------------------------------ propor ---
def cmd_propor(args) -> int:
    validar_target(args.target)
    if args.operacao not in OPERACOES:
        raise SilverError(f"operacao inválida: {args.operacao!r} (válidas: {OPERACOES})")
    if args.operacao == "remover":
        if args.arquivo or args.nota:
            raise SilverError("remover não aceita --arquivo/--nota (conteúdo é vazio)")
        conteudo = ""
    else:
        if bool(args.arquivo) == bool(args.nota):
            raise SilverError(f"{args.operacao} exige EXATAMENTE um de --arquivo | "
                             "--nota (conteúdo proposto)")
        if args.arquivo:
            try:
                conteudo = pathlib.Path(args.arquivo).read_text(encoding="utf-8")
            except OSError as e:
                raise SilverError(f"não leu --arquivo: {e}")
        else:
            conteudo = args.nota
        if not conteudo.strip():
            raise SilverError("conteúdo proposto vazio")

    content_hash = hashlib.sha256(conteudo.encode("utf-8")).hexdigest()

    # IDEMPOTÊNCIA (E-7, fail-closed): mesma proposta JÁ APLICADA → não recria
    for p in scan_propostas(args.vault):
        if (p["status"] == "aplicada" and p["target"] == args.target
                and p["content_hash"] == content_hash):
            print(f"IDEMPOTENTE {p['id']}")
            return 0

    pend = args.vault / "revisao" / "pendente"
    pend.mkdir(parents=True, exist_ok=True)
    ts = agora_iso()
    id8 = hashlib.sha256(f"{args.target}|{content_hash}|{ts}".encode()).hexdigest()[:8]
    dia = datetime.date.today().isoformat()
    fm = {
        "id": id8, "ts_created": ts, "target": args.target,
        "operacao": args.operacao, "source": args.source,
        "content_hash": content_hash, "status": "pendente",
        "links": [], "open_questions": [],
    }
    path = pend / f"{dia}-{slugificar(args.target)}-{id8}.md"
    path.write_text(dump_frontmatter(fm) + "\n" + conteudo, encoding="utf-8")
    print(f"PENDENTE {id8} {path}")
    return 0


# ---------------------------------------------------------------- decidir ---
def achar_proposta(vault: pathlib.Path, id8: str, subdirs) -> dict:
    for p in scan_propostas(vault, subdirs):
        if p["id"] == id8:
            return p
    raise SilverError(f"proposta {id8} não encontrada em {list(subdirs)}")


def cmd_decidir(args) -> int:
    v = args.veredito
    if v in VEREDITOS_1A:
        p = achar_proposta(args.vault, args.id, ("pendente",))
        if p["status"] != "pendente":
            raise SilverError(f"{args.id}: status {p['status']!r} já decidida")
        p["status"] = {"aprovar": "aprovada", "rejeitar": "rejeitada",
                       "adiar": "adiada"}[v]
    elif v == "aprovar-conflito":
        p = achar_proposta(args.vault, args.id, ("decididas",))
        if p["status"] != "aprovada" or not p.get("contested"):
            raise SilverError(f"{args.id}: aprovar-conflito exige proposta "
                              "aprovada com contested: true")
    else:
        raise SilverError(f"veredito inválido: {v!r}")
    p["decision"] = v
    p["ts_decided"] = agora_iso()
    if args.feedback:
        p["human_feedback"] = args.feedback
    if v in VEREDITOS_1A:  # move pendente → decididas
        dest = args.vault / "revisao" / "decididas"
        dest.mkdir(parents=True, exist_ok=True)
        p["_path"] = dest / p["_path"].name
    gravar_proposta(p)
    if v in VEREDITOS_1A and p["_path"].parent.name == "decididas":
        (args.vault / "revisao" / "pendente" / p["_path"].name).unlink(missing_ok=True)
    print(f"DECIDIDA {args.id} {v} → {p['_path']}")
    return 0


# ----------------------------------------------------------------- aplicar ---
def commit_silver(repo: pathlib.Path, paths, msg: str) -> None:
    """Auto-commit transacional: --only dos paths tocados (nunca cola de outros).
    Paths existentes são adicionados ANTES — `commit --only` só aceita pathspec
    conhecido do index (arquivo novo sem add = erro 'did not match')."""
    rels = []
    for p in paths:
        rel = str(p.relative_to(repo))
        if p.exists():
            r = git_run(repo, "add", "--", rel)
            if r.returncode != 0:
                raise SilverError(f"git add falhou p/ {rel}: {r.stderr.strip()}")
        rels.append(rel)  # inexistente = remoção já staged pelo git rm
    r = git_run(repo, "commit", "--only", *rels, "-m", msg)
    if r.returncode != 0:
        raise SilverError(f"git commit falhou: {r.stderr.strip()}")


def aplicar_uma(p: dict, vault: pathlib.Path, dry_run: bool) -> str:
    """Aplica UMA proposta aprovada. Retorna 'aplicada|contested|pulou:<motivo>'."""
    repo = repo_root(vault)
    target_rel = validar_target(p["target"])
    target = vault / target_rel
    repo_rel = pathlib.PurePosixPath(vault.relative_to(repo)) / target_rel
    pid, op, decisao = p["id"], p["operacao"], p.get("decision", "")

    if p["status"] != "aprovada":
        return f"pulou:status={p['status']}"
    if decisao == "aprovar" and p.get("contested"):
        return "pulou:contested aguarda `decidir --veredito aprovar-conflito`"
    if decisao not in ("aprovar", "aprovar-conflito"):
        return f"pulou:decision={decisao!r}"

    if target_sujo(repo, vault, target_rel):
        print(f"AVISO: {pid} PULOU — target sujo (não commitado): {target_rel}")
        return "pulou:target sujo"

    if op == "criar":
        if target.exists():
            print(f"AVISO: {pid} PULOU — criar mas target já existe: {target_rel}")
            return "pulou:target existe (criar nunca sobrescreve)"
        if dry_run:
            return "dry-run:criaria"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(p["_body"], encoding="utf-8")
        git_run(repo, "add", "--", str(repo_rel))
        p["status"], p["ts_applied"] = "aplicada", agora_iso()
        gravar_proposta(p)
        commit_silver(repo, [target, p["_path"]],
                      f"silver(apply): {pid} → {target_rel}")
        return "aplicada"

    if op == "remover":
        if not target.exists():
            print(f"AVISO: {pid} PULOU — remover mas target não existe: {target_rel}")
            return "pulou:target não existe"
        if dry_run:
            return "dry-run:removeria"
        r = git_run(repo, "rm", "-q", "--", str(repo_rel))
        if r.returncode != 0:
            raise SilverError(f"{pid}: git rm falhou: {r.stderr.strip()}")
        p["status"], p["ts_applied"] = "aplicada", agora_iso()
        gravar_proposta(p)
        commit_silver(repo, [target, p["_path"]],
                      f"silver(apply): {pid} → {target_rel}")
        return "aplicada"

    # operacao == atualizar
    if not target.exists():
        print(f"AVISO: {pid} PULOU — atualizar mas target não existe: {target_rel}")
        return "pulou:target não existe (use operacao criar)"
    if decisao == "aprovar":
        # CONTESTED PATH (E-8): jamais sobrescreve gold com uma decisão só
        if dry_run:
            return "dry-run:contestaria (nota de conflito)"
        conflitos = vault / "revisao" / "conflitos"
        conflitos.mkdir(parents=True, exist_ok=True)
        atual = target.read_text(encoding="utf-8")
        nota = conflitos / f"{pid}.md"
        nota.write_text(
            f"# Conflito Silver — proposta {pid}\n\n"
            f"- target: `{target_rel}`\n- operacao: atualizar\n"
            f"- proposta: `{p['_path'].relative_to(vault)}`\n\n"
            f"## Antes\n\n{atual}\n\n## Proposto\n\n{p['_body']}\n",
            encoding="utf-8")
        p["contested"] = True
        gravar_proposta(p)
        git_run(repo, "add", "--", str(nota.relative_to(repo)),
                str(p["_path"].relative_to(repo)))
        commit_silver(repo, [nota, p["_path"]],
                      f"silver(conflict): {pid} → {target_rel}")
        print(f"CONTESTED {pid} — gold intacto; conflito em {nota.relative_to(vault)}")
        return "contested"
    # decisao == aprovar-conflito: segunda decisão explícita dada — aplica
    if dry_run:
        return "dry-run:sobrescreveria (aprovar-conflito)"
    target.write_text(p["_body"], encoding="utf-8")
    p["status"], p["ts_applied"] = "aplicada", agora_iso()
    gravar_proposta(p)
    commit_silver(repo, [target, p["_path"]],
                  f"silver(apply): {pid} → {target_rel}")
    return "aplicada"


def cmd_aplicar(args) -> int:
    if bool(args.id) == args.todas_aprovadas:
        raise SilverError("exija exatamente um de --id <id8> | --todas-aprovadas")
    if args.id:
        p = achar_proposta(args.vault, args.id, ("pendente", "decididas"))
        if p["status"] != "aprovada":
            raise SilverError(f"{args.id}: status {p['status']!r} — aplicar só "
                              "aceita aprovadas")
        cand = [p]
    else:
        cand = sorted([p for p in scan_propostas(args.vault, ("decididas",))
                      if p["status"] == "aprovada"],
                      key=lambda x: x.get("ts_decided", ""))
    if not cand:
        print("NADA_APLICAR: zero propostas aprovadas")
        return 0
    resultados = [aplicar_uma(p, args.vault, args.dry_run) for p in cand]
    aplicadas = sum(1 for r in resultados if r.startswith("aplicada")
                    or r.startswith("contested") or r.startswith("dry-run"))
    for p, r in zip(cand, resultados):
        print(f"{'[dry-run] ' if args.dry_run else ''}{p['id']}: {r}")
    return 0 if aplicadas else 1


# ----------------------------------------------------------------- auditar ---
def cmd_auditar(args) -> int:
    props = scan_propostas(args.vault)
    pend = [p for p in props if p["status"] == "pendente"]
    aprov = [p for p in props if p["status"] == "aprovada" and not p.get("contested")]
    contest = [p for p in props if p["status"] == "aprovada" and p.get("contested")]
    aplicadas = sorted([p for p in props if p["status"] == "aplicada"],
                       key=lambda x: x.get("ts_applied", ""), reverse=True)[:10]
    fmt = "{:<24} {:>3}  {}"
    print(f"== SILVER auditar — {args.vault} ==")
    print(fmt.format("pendente", len(pend), " ".join(p["id"] for p in pend)))
    print(fmt.format("aprovada_nao_aplicada", len(aprov),
                      " ".join(p["id"] for p in aprov)))
    print(fmt.format("contested", len(contest), " ".join(p["id"] for p in contest)))
    print(fmt.format("aplicada_ultima10", len(aplicadas), ""))
    for p in aplicadas:
        print(f"  {p.get('ts_applied', '?')}  {p['id']}  {p['operacao']:<9} {p['target']}")
    return 0


# --------------------------------------------------------------------- CLI ---
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="silver.py", description=__doc__.splitlines()[0])
    comum = argparse.ArgumentParser(add_help=False)
    comum.add_argument("--vault", default=str(VAULT_PADRAO),
                       help="raiz do vault (default: canônico)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("propor", parents=[comum])
    p1.add_argument("--target", required=True)
    p1.add_argument("--operacao", required=True)
    p1.add_argument("--source", required=True)
    p1.add_argument("--arquivo")
    p1.add_argument("--nota")
    p1.set_defaults(fn=cmd_propor)

    p2 = sub.add_parser("decidir", parents=[comum])
    p2.add_argument("id")
    p2.add_argument("--veredito", required=True)
    p2.add_argument("--feedback")
    p2.set_defaults(fn=cmd_decidir)

    p3 = sub.add_parser("aplicar", parents=[comum])
    p3.add_argument("--id")
    p3.add_argument("--todas-aprovadas", action="store_true")
    p3.add_argument("--dry-run", action="store_true")
    p3.set_defaults(fn=cmd_aplicar)

    p4 = sub.add_parser("auditar", parents=[comum])
    p4.set_defaults(fn=cmd_auditar)

    args = ap.parse_args(argv)
    args.vault = pathlib.Path(args.vault)  # coerção única, todas as cmds usam Path
    try:
        return args.fn(args)
    except SilverError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
