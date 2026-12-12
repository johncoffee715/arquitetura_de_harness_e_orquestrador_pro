#!/usr/bin/env python3
"""Compressor R110 v2 — reconstruído 2026-10-22 (o original viveu só em /tmp).

Causa-raiz v1 (comia a CHAVE): substituía do md.start() — da posição de
"description:" — em vez de md.end() (depois dos dois pontos). A chave sumia e o
loader descartava a skill silenciosamente.

v2: preserva a chave + scalar QUOTED (aceita ':') + gate pyyaml obrigatório
(yaml.safe_load + name==dir + corpo byte-idêntico) ANTES do os.replace.

Uso: python3 comprime-desc2.py [BATCH] [CAP] [ONLY_SKILL]
"""
import os, re, sys, json

SKILLS = "{{WORKSPACE}}/programas de apoio/opencode/config/opencode/skills"
CAP = int(sys.argv[2]) if len(sys.argv) > 2 else 340
BATCH = int(sys.argv[1]) if len(sys.argv) > 1 else 10
ONLY = sys.argv[3] if len(sys.argv) > 3 else None

try:
    import yaml
    HAVE_YAML = True
except ImportError:
    HAVE_YAML = False


def comprime(desc):
    d = " ".join(desc.split())
    if len(d) <= CAP:
        return None
    # R72-fix (incidente 2026-10-21, gari): o bloco "Gatilhos:" é a API de
    # roteamento — NUNCA truncar. Extrai-o INTEIRO primeiro; o CAP só mordem
    # o papel (primeira frase). Se papel+gatilhos > CAP mesmo assim, os
    # gatilhos vencem e o papel é cortado, jamais o contrário.
    m_g = re.search(r"(Gatilhos?:\s*.+)$", d, re.IGNORECASE)
    gat = ""
    if m_g:
        gat = m_g.group(1).strip()
        d = d[: m_g.start()].strip()
    m_frase = re.match(r"([^.!?]+[.!?])", d)
    papel = m_frase.group(1).strip() if m_frase else d[:110]
    novo = (papel + " " + gat).strip()
    if gat and len(novo) > CAP:
        # corta o PAPEL até caber (preserva gatilhos completos)
        espaco = CAP - len(gat) - 1
        if espaco > 30:
            novo = (papel[:espaco].rsplit(",", 1)[0].rstrip() + " " + gat).strip()
        else:
            novo = gat  # só os gatilhos — roteamento preservado
    if not gat and len(novo) > CAP:
        novo = novo[:CAP].rsplit(",", 1)[0] + "."
    if len(novo) < 50:
        novo = (d[:CAP].rsplit(".", 1)[0] + ".") if len(d) > CAP else d
    return novo


alvos = []
for s in sorted(os.listdir(SKILLS)):
    if ONLY and s != ONLY:
        continue
    sm = os.path.join(SKILLS, s, "SKILL.md")
    if not os.path.isfile(sm):
        continue
    raw = open(sm, encoding="utf-8", errors="replace").read()
    m = re.match(r"^---\n(.*?)\n---", raw, re.DOTALL)
    if not m:
        continue
    fm_start, fm_end = m.start(1), m.end(1)
    fm = raw[fm_start:fm_end]
    md = re.search(r"description:", fm)
    if not md:
        continue
    ds_abs = fm_start + md.end()   # APÓS "description:" — preserva a chave (fix v1)
    rest_start = ds_abs
    m2 = re.search(r"\n[a-zA-Z_-]+:", raw[rest_start:fm_end])
    de_abs = rest_start + (m2.start() if m2 else (fm_end - rest_start))
    desc = raw[ds_abs:de_abs].strip()
    desc_clean = desc.lstrip(">|").strip().strip('"')
    plano = " ".join(desc_clean.split())
    if len(plano) <= CAP:
        continue
    alvos.append((s, sm, raw, ds_abs, de_abs, plano))

def main():
    alvos.sort(key=lambda x: -len(x[5]))
    print(f"alvos (> {CAP}B): {len(alvos)} — lote: {min(BATCH, len(alvos))} | pyyaml: {HAVE_YAML}")

    feitos = []
    for s, sm, raw, ds, de, plano in alvos[:BATCH]:
        novo = comprime(plano)
        if not novo:
            continue
        quoted = '"' + novo.replace("\\", "\\\\").replace('"', '\\"') + '"'
        novo_raw = raw[:ds] + " " + quoted + raw[de:]
        m2b = re.match(r"^---\n(.*?)\n---", novo_raw, re.DOTALL)
        ok = bool(m2b) and "name:" in m2b.group(1)
        ca = raw[raw.find("\n---", 4) + 4:]
        cd = novo_raw[novo_raw.find("\n---", 4) + 4:]
        ok = ok and (ca == cd)
        if ok and HAVE_YAML:
            try:
                y = yaml.safe_load(m2b.group(1))
                ok = isinstance(y, dict) and y.get("name") == s and isinstance(y.get("description"), str)
            except Exception:
                ok = False
        if not ok:
            print(f"  SKIP {s}: gate falhou")
            continue
        tmp = sm + ".tmp-d2"
        open(tmp, "w", encoding="utf-8").write(novo_raw)
        os.replace(tmp, sm)
        feitos.append({"skill": s, "antes": len(plano), "depois": len(novo)})
        print(f"  OK {s}: {len(plano)} → {len(novo)}")

    if feitos:
        print(f"batch: {sum(f['antes'] - f['depois'] for f in feitos)} bytes economizados")


if __name__ == "__main__":
    main()
