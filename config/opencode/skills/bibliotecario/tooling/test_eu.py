#!/usr/bin/env python3
"""test_eu.py — Suíte TDD do eu.md auto-modelo (degrau 3 do roadmap senciente).

Contrato provado (fixtures em /tmp/opencode/eu-tdd, zero toque em produção):
  e1  gerar: eu.md com as 4 seções (L-e PRIMEIRO, capacidades, compromissos,
      como atualizar) + frontmatter com sha das fontes
  e2  L-e primeira classe: 6 lacunas do roadmap + fitragem + pendências HITL
      + slots mortos aparecem ANTES das capacidades
  e3  cobertura 100%: TODO slot do manifesto na tabela (| porta |)
  e4  formato agenda-mirror não é critério, mas o eu.md cita o verificador
  e5  regua: PASSA com cobertura 100% e frescura; exit 0
  e6  regua REFUTA: slot ausente do eu.md => exit 1 com item nomeado
  e7  regua REFUTA: eu.md STALE (fonte mais nova) => exit 1
  e8  regua fail-closed: manifesto ausente => exit 1 (não inventa cobertura)
  e9  determinismo: 2 gerações --sem-probe => conteúdo idêntico fora o ts
  e10 atomicidade: eu.md nunca fica meio-escrito (tmp+rename)
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
MEC = HERE / "eu.py"
BASE = pathlib.Path("/tmp/opencode/eu-tdd")
FALHAS = []

MANIFESTO = {
    "version": "1.2",
    "stack_atual": {
        "gpu": "8083 Qwen3.5 CPU + 9088 Llama-1B GPU",
        "cpu_slots": ["8083", "9084"],
        "total_slots": 3,
        "nota_forja": "Needle-2 ONLINE :9091",
    },
    "models": [
        {"model_id": "RWKV7-G1d-0.4B-Instruct-FP16", "slot_port": 9084,
         "device": "CPU",
         "fisica_inferencia": {"quantizacao": "FP16", "ctx_ativo": 1048576}},
        {"model_id": "Qwen3.5-35B-A3B-UD-IQ3_XXS", "slot_port": 8083,
         "device": "CPU",
         "fisica_inferencia": {"quantizacao": "IQ3_XXS", "ctx_ativo": 262144}},
        {"model_id": "Llama-3.2-1B-IQ4_XS", "slot_port": 9088,
         "device": "GPU",
         "fisica_inferencia": {"quantizacao": "IQ4_XS", "ctx_ativo": 131072}},
    ],
}
FITRAGEM = {
    "guardrail_id": "guardrail-llm-fitragem",
    "models": {
        "julia-1": {"status": "fitragem", "papel_alvo": "3o motor da malha JEV",
                    "gate_promocao": "golden-121 + SE-trap",
                    "nao_promovida_ate": "golden-121+SE-trap aprovado"},
        "minicpm5-2b": {"status": "fitragem", "papel_alvo": "visao local",
                        "gate_promocao": "crivo-visao",
                        "nao_promovida_ate": "crivo aprovado"},
    },
}
CONTEXT = """# CONTEXT.md — Working state

## Log append-only (fatos)

- 2026-10-17 [REQ-2] Tabela kronjob L53-58 esta ERRADA. Correcao pendente HITL do dono (F-D).
- 2026-10-18 [ok] linha sem pendencia nenhuma aqui
- 2026-10-18 [migracao-8083-retorno] PENDENCIAS DECLARADAS: exclusao do fantasma (gate dono); restart = gate do dono.
"""
ROADMAP = """# O que falta para o cerebro-biblioteca-vault virar SENCIENTE

## As 6 lacunas
1. **DRIVE ENDOGENO** — nada acorda e trabalha sozinho. 1º passo: heartbeat gera 1 goal/dia
2. **AUTO-MODELO VIVO** — manifesto nao e um SELF consultavel. 1º passo: nota viva eu.md
3. **MEMORIA DE TRABALHO PERSISTENTE** — contexto e a unica working memory. 1º passo: rascunho persistente
4. **RECOMPENSA FECHANDO O LOOP** — ponte-delta-skill e MANUAL. 1º passo: reactor propoe a skill sozinho
5. **PERCEPCAO CONTINUA DO MUNDO** — worldmonitor e skill, nao loop. 1º passo: ciclo agendado
6. **CONTINUIDADE DE SI ENTRE SESSOES** — identidade dispersa. 1º passo: lacuna 2 + espinha = cola
"""


def check(nome, cond, detalhe=""):
    print(("PASS " if cond else "FAIL ") + nome + (f"  [{detalhe}]" if detalhe else ""),
          flush=True)
    if not cond:
        FALHAS.append(nome)


def roda(*args):
    r = subprocess.run([sys.executable, str(MEC), *[str(a) for a in args]],
                       capture_output=True, text=True, timeout=60)
    try:
        out = json.loads(r.stdout.strip() or "null")
    except json.JSONDecodeError:
        out = {"_stdout_bruto": r.stdout[:300], "_stderr": r.stderr[:300]}
    return r.returncode, out


def fixture(nome):
    d = BASE / nome
    if d.exists():
        shutil.rmtree(d)
    vault = d / "cerebro com IA"
    repo = d
    (vault / "cientista").mkdir(parents=True)
    (repo / "modelos LLM" / "filtragem").mkdir(parents=True)
    (repo / "modelos LLM" / "manifesto_llm.json").write_text(
        json.dumps(MANIFESTO, ensure_ascii=False), encoding="utf-8")
    (repo / "modelos LLM" / "filtragem" / "fila-fitragem.json").write_text(
        json.dumps(FITRAGEM, ensure_ascii=False), encoding="utf-8")
    (repo / "CONTEXT.md").write_text(CONTEXT, encoding="utf-8")
    (vault / "cientista" / "roadmap.md").write_text(ROADMAP, encoding="utf-8")
    return repo, vault


def _args_base(repo, vault):
    return ["--vault", vault, "--repo", repo,
            "--manifesto", repo / "modelos LLM" / "manifesto_llm.json",
            "--fitragem", repo / "modelos LLM" / "filtragem" / "fila-fitragem.json",
            "--context", repo / "CONTEXT.md",
            "--roadmap", vault / "cientista" / "roadmap.md"]


def _args_regua(repo, vault):
    """regua usa as mesmas fontes (sem --vault): repo + 4 fontes."""
    return _args_base(repo, vault)[2:]


def e1_e2_e3():
    repo, vault = fixture("e1")
    saida = vault / "eu.md"
    rc, r = roda("gerar", *_args_base(repo, vault), "--saida", saida, "--sem-probe")
    check("e1-exit0", rc == 0, f"rc={rc} {r}")
    txt = saida.read_text(encoding="utf-8")
    check("e1-arquivo-existe", saida.exists() and len(txt) > 500, f"{len(txt)} chars")
    for sec in ("# EU —", "L-e", "Capacidades", "Compromissos", "Como me atualizar"):
        check(f"e1-secao-{sec[:12]}", sec in txt, sec)
    check("e1-frontmatter", txt.startswith("---") and "gerado_em:" in txt
          and "fontes:" in txt, txt[:80])
    # e2 — L-e primeira classe: lacunas + fitragem + pendências ANTES de capacidades
    pos_le = txt.find("## L-e")
    pos_cap = txt.find("## Capacidades")
    check("e2-le-antes-de-capacidades", 0 <= pos_le < pos_cap, f"{pos_le} vs {pos_cap}")
    for nome in ("DRIVE ENDOGENO", "AUTO-MODELO VIVO", "MEMORIA DE TRABALHO",
                 "RECOMPENSA", "PERCEPCAO CONTINUA", "CONTINUIDADE DE SI"):
        check(f"e2-lacuna-{nome[:14]}", nome in txt, nome)
    check("e2-fitragem-julia", "`julia-1`" in txt, "julia-1")
    check("e2-fitragem-minicpm", "`minicpm5-2b`" in txt, "minicpm5-2b")
    check("e2-pendencia-req2", "REQ-2" in txt and "pendente" in txt.lower(), "REQ-2")
    check("e2-sem-pendencia-ok", "[ok]" not in txt, "linha [ok] não é pendência")
    # e3 — cobertura: TODO slot na tabela (formato | porta |)
    for porta in (9084, 8083, 9088):
        check(f"e3-slot-{porta}", f"| {porta} |" in txt, str(porta))
    check("e3-total-slacks", "total_slots" in txt or "3" in txt, "total")
    # e4 — verificador citado
    check("e4-cita-verificador", "regua" in txt.lower(), "verificador")
    # saída JSON honesta
    check("e1-json-slots3", r.get("slots_total") == 3, str(r.get("slots_total")))
    check("e1-json-fitragem2", r.get("fitragem") == 2, str(r.get("fitragem")))
    check("e1-json-lacunas6", r.get("lacunas") == 6, str(r.get("lacunas")))
    check("e1-json-pendencias2", r.get("pendencias") == 2, str(r.get("pendencias")))


def e5_e6_e7_e8():
    # e5 — regua PASSA (cobertura 100% + frescura)
    repo, vault = fixture("e5")
    rc, r = roda("gerar", *_args_base(repo, vault), "--sem-probe")
    check("e5-gera", rc == 0, f"rc={rc} {r}")
    rc2, r2 = roda("regua", *_args_regua(repo, vault), "--eu", vault / "eu.md")
    check("e5-exit0", rc2 == 0, f"rc={rc2} {r2}")
    check("e5-cobertura-3/3", r2.get("cobertura_slots") == "3/3", str(r2))
    check("e5-fitragem-2/2", r2.get("fitragem_cobertas") == "2/2", str(r2))
    check("e5-pendencias-2/2", r2.get("pendencias_cobertas") == "2/2", str(r2))
    check("e5-passa", r2.get("passa") is True and r2.get("fresco") is True, str(r2))

    # e6 — regua REFUTA: slot removido à força do eu.md
    repo6, vault6 = fixture("e6")
    roda("gerar", *_args_base(repo6, vault6), "--sem-probe")
    eu6 = vault6 / "eu.md"
    eu6.write_text(eu6.read_text(encoding="utf-8").replace("| 9088 |", "| XXXX |"),
                   encoding="utf-8")
    rc6, r6 = roda("regua", *_args_regua(repo6, vault6), "--eu", eu6)
    check("e6-exit1", rc6 == 1, f"rc={rc6} {r6}")
    check("e6-item-nomeado", "9088" in json.dumps(r6.get("faltantes", [])), str(r6))
    check("e6-passa-falso", r6.get("passa") is False, str(r6.get("passa")))

    # e7 — regua REFUTA: eu.md STALE (fonte mais nova que a nota)
    repo7, vault7 = fixture("e7")
    roda("gerar", *_args_base(repo7, vault7), "--sem-probe")
    f7 = repo7 / "CONTEXT.md"
    os.utime(f7, None)  # mesmo conteúdo, mtime fresco => eu.md ficou STALE
    time.sleep(0.05)
    os.utime(f7, (time.time() + 5, time.time() + 5))
    rc7, r7 = roda("regua", *_args_regua(repo7, vault7), "--eu", vault7 / "eu.md")
    check("e7-exit1-stale", rc7 == 1, f"rc={rc7} {r7}")
    check("e7-fresco-falso", r7.get("fresco") is False, str(r7.get("fresco")))
    check("e7-item-nomeado", "CONTEXT" in json.dumps(r7.get("faltantes", [])), str(r7))

    # e8 — fail-closed: manifesto ausente => regua exit 1 (não inventa cobertura)
    repo8, vault8 = fixture("e8")
    (repo8 / "modelos LLM" / "manifesto_llm.json").unlink()
    rc8, r8 = roda("regua", *_args_regua(repo8, vault8), "--eu", vault8 / "eu.md")
    check("e8-exit1-manifesto", rc8 == 1, f"rc={rc8} {r8}")
    check("e8-item-nomeado", "manifesto" in json.dumps(r8.get("faltantes", [])),
          str(r8))
    # gerar com fonte ausente NÃO crasha: nota honesta com dado_ausente (hook do
    # reactor depende disso em fixtures)
    rc8b, r8b = roda("gerar", *_args_base(repo8, vault8), "--sem-probe")
    check("e8b-gera-exit0", rc8b == 0, f"rc={rc8b} {r8b}")
    check("e8b-dado-ausente", "dado ausente" in
          (vault8 / "eu.md").read_text(encoding="utf-8").lower(), "dado ausente")


def e9_e10():
    # e9 — determinismo: 2 gerações idênticas fora o ts
    repo, vault = fixture("e9")
    rc, _ = roda("gerar", *_args_base(repo, vault), "--saida", vault / "a.md", "--sem-probe")
    rc2, _ = roda("gerar", *_args_base(repo, vault), "--saida", vault / "b.md", "--sem-probe")

    def limpa(p):
        return [ln for ln in p.read_text(encoding="utf-8").splitlines()
                if "gerado_em" not in ln and "probe" not in ln.lower()]
    check("e9-deterministico", rc == 0 and rc2 == 0
          and limpa(vault / "a.md") == limpa(vault / "b.md"),
          "conteúdo difere fora o ts")
    # e10 — atomicidade: arquivo .tmp nunca sobra após geração
    tmps = list(vault.glob("*.tmp*")) + list(vault.glob(".eu-*.tmp"))
    check("e10-sem-tmp-residuo", tmps == [], str(tmps))
    # default: sem --saida => <vault>/eu.md
    rc10, r10 = roda("gerar", *_args_base(repo, vault), "--sem-probe")
    check("e10-default-exit0", rc10 == 0, f"rc={rc10} {r10}")
    check("e10-eu-existe", (vault / "eu.md").exists()
          and r10.get("eu_md") == str(vault / "eu.md"), str(r10.get("eu_md")))


def main():
    if BASE.exists():
        shutil.rmtree(BASE)
    BASE.mkdir(parents=True)
    e1_e2_e3()
    e5_e6_e7_e8()
    e9_e10()
    print(f"SUITE {'OK' if not FALHAS else 'FALHOU'} — {len(FALHAS)} falha(s)", flush=True)
    if FALHAS:
        print("FALHAS: " + ", ".join(FALHAS), flush=True)
    return 0 if not FALHAS else 1


if __name__ == "__main__":
    sys.exit(main())
