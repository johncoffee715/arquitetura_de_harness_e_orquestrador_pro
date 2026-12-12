#!/usr/bin/env python3
"""
Persiste as transcricoes do lote no vault, no padrao ja existente
(`aprendizados/<video_id>-transcricao-<idioma>.md`).

POR QUE EXISTE: o lote roda em /tmp, que e tmpfs = RAM. Um reboot, um
`systemd-tmpfiles` ou um watchdog limpando /tmp joga fora horas de transcricao.
Texto transcrito e o unico insumo do Hefesto; perder e perder trabalho de maquina,
nao recuperavel.

Idempotente: se o arquivo ja existe, nao sobrescreve (a transcricao do vault e a
versao curada; a do lote e a bruta).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path("{{WORKSPACE}}")
LOTE = Path("/tmp/opencode/hefesto-mix-lote")
APREND = RAIZ / "cerebro com IA/aprendizados"

# eixo 4-selfs por assunto (R45/R50: apoio, quem canoniza e o crivo local)
EIXO = {
    "6j_HDyUVpso":  ("S-ca", "L-e", "MiMo-V2.6 distill low-mem: modelo + benchmarks (subordinado ao crivo R87)"),
    "LhJnyS3Q_dc":  ("S-ca", "L-e", "motor de decisao <35 ms: reflexo, calibracao, confianca — eixo da JEV mesh"),
    "DqXWZ4LB-20":  ("S-ca", "L-e", "agente de dev com sandbox por diretorio + lista de arquivos injetada"),
    "n1leVd_IRpU":  ("L-e", "AI gera animacao/VFX sem experiencia — panorama, sem artefato direto"),
    "ZhwUZmveKBA":  ("S-ca", "Google Flow (nuvem) + feature de prompt — extraivel, mas a stack e cloud"),
    "7rzGKcHY1a0":  ("S-ca", "L-e", "portugues; tema a classificar na leitura"),
}


def idioma(texto: str) -> str:
    es = len(re.findall(r"\b(el|la|los|las|que|para|con|una|esto|muy)\b", texto[:4000], re.I))
    pt = len(re.findall(r"\b(você|que|não|com|uma|isso|muito|para|agora)\b", texto[:4000], re.I))
    en = len(re.findall(r"\b(the|and|that|with|this|you|for|are|will)\b", texto[:4000], re.I))
    return max((es, "ES"), (pt, "PT"), (en, "EN"))[1]


def meta(vid: str) -> dict:
    try:
        out = subprocess.run(
            ["yt-dlp", "--dump-single-json", "--skip-download", "--no-warnings",
             f"https://www.youtube.com/watch?v={vid}"],
            capture_output=True, text=True, timeout=600)
        d = json.loads(out.stdout)
        return {"titulo": d.get("title", "?"), "canal": d.get("channel", "?"),
                "publicado": (d.get("upload_date") or "")[:4] + "-" + (d.get("upload_date") or "")[4:6]
                + "-" + (d.get("upload_date") or "")[6:8] if d.get("upload_date") else "?",
                "duracao": d.get("duration_string", "?"), "desc": str(d.get("description") or "")[:200]}
    except Exception:
        return {}


def main() -> int:
    res = json.loads((LOTE / "resultado.json").read_text(encoding="utf-8"))
    salvos, pulados = [], []
    for r in res:
        if not r.get("ok"):
            print(f"  {r['video']}: FALHOU na transcricao, pulado")
            continue
        vid = r["video"]
        txt = Path(r["txt"]).read_text(encoding="utf-8", errors="replace")
        corpo = re.sub(r"^\[[^\]]*\]\s*", "", txt, flags=re.M)
        lang = idioma(txt)
        dst = APREND / f"{vid}-transcricao-{lang}.md"
        if dst.exists():
            pulados.append(dst.name)
            continue
        m = meta(vid)
        # a tupla do EIXO pode vir ("eixo", "assunto") ou ("eixo", "rot", "assunto")
        # — o primeiro elemento e sempre o eixo, o ULTIMO e sempre o assunto.
        bruto = EIXO.get(vid, ("—", "classificar na leitura"))
        eixos, tag = (bruto[0], bruto[0]), bruto[-1]
        etiquetas = ", ".join(dict.fromkeys(eixos))
        doc = f"""---
video_id: {vid}
titulo: "{m.get('titulo', '?').replace(chr(34), chr(39))}"
url: https://www.youtube.com/watch?v={vid}
canal: {m.get('canal', '?')}
publicado: {m.get('publicado', '?')}
duracao: {m.get('duracao', '?')}
palavras: {r.get('palavras', 0)}
idioma: {lang}
transcricao_backend: parakeet-redux
etiquetas_4selfs: [{etiquetas}]
assunto: {tag}
lote: 2026-09-25-hefesto-mix
---

# {m.get('titulo', vid)}

> {tag}
> **APOIO (R45/R50):** vídeo orienta hipótese, quem canoniza é o crivo local (R84/R87).
> Transcrição por Parakeet Redux (ONNX/CPU). Verificações de terminologia:
> `2026-09-25-parakeet-vs-whisper-quem-ganha.md` — o Parakeet **perde** termos
> técnicos contra o Whisper; conferir no vídeo antes de canonizar qualquer número.

{'-' * 4}

"""
        dst.write_text(doc + corpo, encoding="utf-8")
        salvos.append((dst.name, r.get("palavras", 0)))
        print(f"  salvo: {dst.name}  ({r.get('palavras')} palavras)")

    print(f"  --- {len(salvos)} salvos, {len(pulados)} ja existiam")
    return 0


if __name__ == "__main__":
    sys.exit(main())
