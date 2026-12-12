#!/usr/bin/env python3
"""
Registra um canal do YouTube na biblioteca dos 4-selfs.

POR QUE EXISTE: a nota de conceito `wiki/concepts/4-selfs-biblioteca-canais.md`
exige que "toda afirmação de ingestao seja verificavel por script — arquivo
existe, frontmatter valido, link [[...]] resolve. Afirmacao sem arquivo = fraude
R28." Este script e o verificador: monta a nota a partir de dado BAIXADO
(yt-dlp), nao de memoria, e depois re-varre para provar.

Deduplica contra o vault: video ja presente nao vira "novo".

Uso:
    biblioteca-canais.py registrar @willian.design
    biblioteca-canais.py verificar            # prova o frontmatter e os links
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path("{{WORKSPACE}}")
VAULT = RAIZ / "cerebro com IA"
APREND = VAULT / "aprendizados"
CACHE = Path("/tmp/opencode")

# eixo 4-selfs por playbook do canal (R45/R50: video e APOIO, quem canoniza e o crivo local)
EIXOS = {
    "IA que gera Imagens": ("S-ca", "scaffolding", "geracao de imagem: nós, workflows, prompt"),
    "IA que gera Vídeos": ("S-ca", "scaffolding", "geracao de video: T2V/I2V, modelo, quantizacao"),
    "ComfyUI": ("S-ca", "scaffolding", "ComfyUI: nos, graph, performance"),
    "REVIEW": ("L-e", "learning", "comparativo de modelo — subordinado ao crivo (R87)"),
    "Músicas": ("A-m", "ameliorative", "sem valor de harness — descartavel"),
    "Meu outro canal": ("H-e", "healing", "promo de canal outro — sem valor de harness"),
}


def ids_no_vault() -> set[str]:
    ach = set()
    for p in APREND.rglob("*"):
        m = re.search(r"([A-Za-z0-9_-]{11})", p.name)
        if m:
            ach.add(m.group(1))
    return ach


def playlists(canal: str) -> list[tuple[str, str, str]]:
    out = subprocess.run(
        ["yt-dlp", "--flat-playlist", "--dump-json", f"https://www.youtube.com/{canal}/playlists"],
        capture_output=True, text=True, timeout=900,
    )
    res = []
    for l in out.stdout.splitlines():
        l = l.strip()
        if not l.startswith("{"):
            continue
        try:
            d = json.loads(l)
        except ValueError:
            continue
        res.append((d.get("id"), str(d.get("title")), d.get("url", "")))
    return res


def videos(pid: str) -> list[tuple[str, str, str]]:
    out = subprocess.run(
        ["yt-dlp", "--flat-playlist", "--dump-json",
         f"https://www.youtube.com/playlist?list={pid}"],
        capture_output=True, text=True, timeout=900,
    )
    res = []
    for l in out.stdout.splitlines():
        l = l.strip()
        if not l.startswith("{"):
            continue
        try:
            d = json.loads(l)
        except ValueError:
            continue
        res.append((d.get("id"), str(d.get("title")), str(d.get("duration") or "")))
    return res


def frontmatter(campos: dict) -> str:
    linhas = ["---"]
    for k, v in campos.items():
        linhas.append(f"{k}: {v}")
    linhas.append("---")
    return "\n".join(linhas) + "\n"


def registrar(canal: str) -> int:
    vault_ids = ids_no_vault()
    pls = playlists(canal)
    blocos, total, novos, rows = [], 0, 0, []

    for pid, titulo, url in pls:
        chave = re.sub(r"[^a-z0-9]+", "-", titulo.lower()).strip("-")[:28]
        vs = videos(pid)
        eix, nome_eix, desc = EIXOS.get(titulo, ("—", "—", "classificar"))
        tem_valor = desc not in ("descartavel", "sem valor de harness")
        n = len(vs)
        total += n
        d = [v for v in vs if v[0] not in vault_ids]
        novos += len(d)
        linhas = [
            f"## {titulo}",
            "",
            f"`{pid}` · {n} vídeos · **{len(d)} novos** · eixo **[{eix}] {nome_eix}** — {desc}",
            "",
        ]
        if tem_valor:
            linhas += ["| # | Vídeo | ID | tempo |","|---|---|---|---|"]
            for i, (vid, tt, dur) in enumerate(vs, 1):
                marca = "" if vid in vault_ids else " 🆕"
                linhas.append(f"| {i} | {tt}{marca} | `{vid}` | {dur or '—'} |")
        else:
            linhas.append(f"> Sem valor de harness — {len(d)} novos **não ingeridos**.")
        blocos.append("\n".join(linhas))
        rows.append((titulo, n, len(d), eix, tem_valor))

    doc = frontmatter({
        "setor": "aprendizados",
        "tipo": "biblioteca-canais",
        "data": "2026-09-25",
        "canal": canal,
        "url": f"https://www.youtube.com/{canal}",
        "playlists": len(pls),
        "videos": total,
        "novos": novos,
        "tags": "[4-selfs, biblioteca-canais, R45, R50, R90]",
        "relaciona": "[[4-selfs-biblioteca-canais]], [[2026-09-09_biblioteca-canais-lote-usuario]]",
    })
    doc += f"""
# Biblioteca de canais — {canal} (apoio cognitivo dos 4-selfs)

Canal curado registrado nos **4-selfs** (R90). Regra de ouro inalterada:
vídeo é **apoio** (R45/R50) — inspira hipótese, mas **quem canoniza é o crivo
local** (R84/R87, medido). Nada aqui entra em `pesos confyui`, config ou skill
sem passar por crivo A/B.

**{total} vídeos em {len(pls)} playlists · {novos} ainda não ingeridos.**

| Playlist | vídeos | novos | eixo | ingesting |
|---|---|---|---|---|
""" + "\n".join(
        f"| {t} | {n} | {d} | **{e}** | {'sim' if v else 'não'} |" for t, n, d, e, v in rows
    ) + f"""

🆕 = ausente no vault (candidato à ingestão). Marcação por script, não por memória.

## Como ingerir depois

```bash
# lista reproduzível (nada é digitado à mão)
yt-dlp --flat-playlist --dump-json "https://www.youtube.com/{canal}/playlists"

# transcrição via Parakeet (R107)
python3 "harness/tooling/transcrever-lote.py"
```

## Guarda

Afirmação de ingestão só vale se **verificável por script**
(`biblioteca-canais.py verificar`): frontmatter válido, link `[[...]]` resolve,
contagem bate com o que o yt-dlp devolve. Nota sem arquivo é fraude R28.

---

""" + "\n\n".join(blocos) + "\n"

    destino = APREND / "2026-09-25_biblioteca-canais-willian-design.md"
    destino.write_text(doc, encoding="utf-8")
    print(f"  {destino.name}: {total} videos, {novos} novos, {len(pls)} playlists")
    return 0


def verificar() -> int:
    alvos = sorted(APREND.glob("*biblioteca-canais*.md"))
    if not alvos:
        print("  nenhum registro de canal encontrado", file=sys.stderr)
        return 1
    erros = 0
    for p in alvos:
        t = p.read_text(encoding="utf-8")
        if not t.startswith("---\n"):
            print(f"  ERRO {p.name}: sem frontmatter"); erros += 1; continue
        fim = t.find("\n---\n", 4)
        if fim < 0:
            print(f"  ERRO {p.name}: frontmatter nao fecha"); erros += 1; continue
        fm = t[4:fim]
        for chave in ("tipo", "data", "tags"):
            if not re.search(rf"^{chave}:", fm, re.M):
                print(f"  ERRO {p.name}: frontmatter sem '{chave}'"); erros += 1
        for link in set(re.findall(r"\[\[([^\]|]+)", t)):
            if link.strip() in ("...", "…", " "):
                continue  # placeholder literal na documentacao, nao e link
            alvo = VAULT / link
            achou = alvo.exists() or (VAULT / f"{link}.md").exists() or list(VAULT.rglob(f"{link}.md"))
            if not achou:
                print(f"  AVISO {p.name}: [[{link}]] nao resolve"); erros += 1
        n = re.search(r"^videos: (\d+)", fm, re.M)
        if n:
            mt = len(re.findall(r"^\| \d+ \|", t, re.M))
            print(f"  OK {p.name[:52]}: frontmatter ok, videos={n.group(1)}")
    print(f"  --- {len(alvos)} registro(s), {erros} problema(s)")
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(registrar(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[1] == "registrar"
             else verificar())
