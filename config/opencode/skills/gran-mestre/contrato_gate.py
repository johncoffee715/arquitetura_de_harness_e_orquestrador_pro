#!/usr/bin/env python3
"""
contrato_gate.py — Gate determinístico dos contratos Forja R8+R9 (2026-09-30).

Zero LLM, stdlib pura, fail-closed. Enforcement dos pacotes de contrato:

  R8 — Contrato F2→F3 "Planejamento Blindado" (planejador-f23/gauntlet-loop/gran-mestre):
       menu 2-3 abordagens + recomendação ANTES do plano · gate de clareza ≤5 perguntas ·
       docs/plans/{design,plan}.md persistidos com `roteador:` no frontmatter ·
       triangulação F3.5 contrato↔plano↔tarefas com veredito tipado.
  R9 — Contrato de retorno v2 "efetividade-first" (gran-mestre):
       contabilidade parcial honesta · relatório nunca-verde com build quebrado ·
       consumidor humano|maquina · matriz de capacidades por papel (spawn, nunca
       broaden) · re-pin de rotas VERIFICADO (session-cloud-route.json), não refeito.

Veredito categórico R28: PASSOU_CATEGORICO | NAO_PASSOU. Exit: 0=PASSOU, 1=NAO_PASSOU,
2=erro de uso (argparse).

Uso:
  contrato_gate.py plan       <dir-com-design/plan.md>   # artefatos F2/F3 + roteador:
  contrato_gate.py triangula  <dir-com-design/plan.md>   # F3.5 tipado
  contrato_gate.py matriz     <packet.json>              # capacidades por papel
  contrato_gate.py relatorio  <report.json>              # retorno v2 nunca-verde
  contrato_gate.py cloud-route <session-cloud-route.json> # integridade do re-pin

Fontes: decisoes/2026-09-30-forja-ranking-do-dia.md (R8/R9) · gm-hA_nD-nB3pY D1/D2 ·
gm-yKdyDmUBIt8 D2 · gm-LbP1OUCOTZQ D1/D3/D4 · gm-6ZmphgDm5KA D3 · gm-_BLcKahtIKA D2 ·
gm-NWoJdKNGJ3Y D2/D4/D5 · gm-I32Hy4AH_Bs D3 · 2026-09-29-modos-plan-build-deltas.md.
"""
import argparse
import json
import re
import sys
from pathlib import Path

PASS = "PASSOU_CATEGORICO"
FAIL = "NAO_PASSOU"

MAX_PERGUNTAS = 5  # F2.2 — gate de clareza: ≤5 perguntas (gm-LbP1OUCOTZQ D4)

# R9 — matriz de capacidades por papel (gm-NWoJdKNGJ3Y D2: spawn, nunca broaden).
CAPABILITY_MATRIX = {
    "planejador-f23": {"muta_codigo": False, "spawn_para_codigo": "executor-f4",
                       "escrita": "docs/plans/ + spec (doc/plano)"},
    "executor-f4": {"muta_codigo": True, "spawn_para_codigo": None,
                    "escrita": "código + testes (TDD, R29)"},
    "juiz-limbico": {"muta_codigo": False, "spawn_para_codigo": "executor-f4",
                     "escrita": "nada — veredito sem mutação"},
    "gran-mestre": {"muta_codigo": False, "spawn_para_codigo": "executor-f4",
                    "escrita": "só governança (CONTEXT.md, vault, logs — R1/R93)"},
}

# R9 — re-pin aplicado 2026-09-29 (2026-09-29-modos-plan-build-deltas.md Delta 4);
# este gate VERIFICA integridade, NÃO refaz o pino.
RE_PIN_ESPERADO = {
    "build": "opencode/mimo-v2.6-flash-free",   # capacidade provada E-002, custo 0
    "plan": "opencode-go/mimo-v2.6-pro",         # claim_sem_evidencia até crivo A/B R103
}


def parse_frontmatter(text: str) -> dict:
    """Frontmatter YAML plano: pares chave: valor entre --- e --- (sem parser externo)."""
    fm = {}
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[3:end].splitlines():
                if ":" in line:
                    k, _, v = line.partition(":")
                    fm[k.strip()] = v.strip()
    return fm


# --------------------------------------------------------------------------- R8
def validate_plan_artifacts(plans_dir) -> dict:
    """Artefatos F2/F3: design.md (menu 2-3 + recomendação + ≤5 perguntas) e
    plan.md persistidos com `roteador:` no frontmatter. Fail-closed por artefato."""
    d = Path(plans_dir)
    problemas = []
    design_p, plan_p = d / "design.md", d / "plan.md"
    if not design_p.exists():
        problemas.append(f"design.md ausente: {design_p}")
    if not plan_p.exists():
        problemas.append(f"plan.md ausente: {plan_p}")
    if problemas:
        return {"veredito": FAIL, "problemas": problemas}

    design = design_p.read_text(encoding="utf-8")
    plan = plan_p.read_text(encoding="utf-8")

    # F3.4 — plano-roteador: o documento nomeia quem executa (gm-_BLcKahtIKA D2)
    fm = parse_frontmatter(plan)
    roteador = fm.get("roteador")
    if not roteador:
        problemas.append("plan.md sem campo `roteador:` no frontmatter "
                         "(plano-roteador — worker novo não sabe quem executa)")

    # F2.1 — menu arquitetural: 2-3 abordagens com recomendação ANTES do plano
    abordagens = re.findall(r"^###\s+Abordagem\b", design, re.M)
    if not (2 <= len(abordagens) <= 3):
        problemas.append(f"menu arquitetural: {len(abordagens)} abordagens — "
                         f"exige 2-3 com recomendação (gm-hA_nD-nB3pY D1)")
    if not re.search(r"[Rr]ecomen[cd]a\w*\s*[:\*]", design):
        problemas.append("menu sem recomendação justificada ('Recomendação: ...' — "
                         "escolha por argumento, nunca por default)")

    # F2.2 — gate de clareza: ≤5 perguntas; não-respondidas ⇒ claim_sem_evidencia
    m = re.search(r"^##\s+Perguntas\b(.*?)(?=^##\s|\Z)", design, re.M | re.S)
    if m:
        perguntas = re.findall(r"^P\d+\b", m.group(1), re.M)
        if len(perguntas) > MAX_PERGUNTAS:
            problemas.append(f"gate de clareza: {len(perguntas)} perguntas > teto "
                             f"{MAX_PERGUNTAS} (gm-LbP1OUCOTZQ D4)")

    return {"veredito": PASS if not problemas else FAIL,
            "checks": {"abordagens": len(abordagens), "roteador": roteador,
                       "perguntas": len(re.findall(r"^P\d+\b", m.group(1), re.M)) if m else 0},
            "problemas": problemas}


def _parse_tasks(plan_text: str) -> list:
    tasks = []
    for b in re.split(r"^###\s+Task\b", plan_text, flags=re.M)[1:]:
        header = b.splitlines()[0].strip() if b.splitlines() else "<sem título>"
        ref = re.search(r"^contrato:\s*(\S+)", b, re.M)
        extra = re.search(r"^escopo:\s*extra\b", b, re.M)
        tasks.append({"task": header,
                     "contrato": ref.group(1) if ref else None,
                     "extra": bool(extra)})
    return tasks


def validate_triangulation(plans_dir) -> dict:
    """F3.5 — triangulação par-a-par contrato↔plano↔tarefas (gm-LbP1OUCOTZQ D1).
    Veredito tipado por task não-rastreada:
      bloqueia        — task referencia contrato que NÃO existe no spec (fundação falsa);
      ajusta+edições  — task sem `contrato:` (edição concreta proposta: adicionar rastreio);
      custo_de_atraso — task extra declarada ou AC sem task: nada bloqueia, mas custa
                        mais depois do que agora (fail-open anotado, nunca silencioso)."""
    d = Path(plans_dir)
    problemas = []
    design_p, plan_p = d / "design.md", d / "plan.md"
    if not design_p.exists() or not plan_p.exists():
        return {"veredito": FAIL,
                "problemas": [f"triangulação exige design.md+plan.md em {d}"]}
    acs = re.findall(r"^(AC-\d+)\s*:", design_p.read_text(encoding="utf-8"), re.M)
    tasks = _parse_tasks(plan_p.read_text(encoding="utf-8"))
    achados = []
    for t in tasks:
        if t["extra"] and t["contrato"] is None:
            achados.append({"task": t["task"], "veredito": "custo_de_atraso",
                            "motivo": "task extra declarada (escopo: extra) — nada "
                                      "bloqueia, mas atrasar custa mais depois"})
        elif t["contrato"] is None:
            achados.append({"task": t["task"], "veredito": "ajusta+edições",
                            "edicao_proposta": "adicionar `contrato: AC-n` do spec "
                                               "que cobre esta task antes do 1º despacho"})
            problemas.append(f"task '{t['task']}' não rastreia ao contrato (ajusta+edições)")
        elif t["contrato"] not in acs:
            achados.append({"task": t["task"], "veredito": "bloqueia",
                            "motivo": f"contrato {t['contrato']} não existe no spec"})
            problemas.append(f"task '{t['task']}' referencia {t['contrato']} inexistente (bloqueia)")
    cobertos = {t["contrato"] for t in tasks if t["contrato"] in acs}
    for ac in acs:
        if ac not in cobertos:
            achados.append({"task": f"<cobertura de {ac}>", "veredito": "custo_de_atraso",
                            "motivo": f"{ac} sem task — descobrir o buraco depois custa "
                                      f"mais que cobrir agora"})
    if any(a["veredito"] == "bloqueia" for a in achados):
        tipado = "bloqueia"
    elif any(a["veredito"] == "ajusta+edições" for a in achados):
        tipado = "ajusta+edições"
    elif achados:
        tipado = "custo_de_atraso"
    else:
        tipado = "rastreia_ok"
    return {"veredito": FAIL if problemas else PASS,
            "veredito_tipado": tipado,
            "acs": acs, "tasks": len(tasks),
            "achados": achados, "problemas": problemas}


# --------------------------------------------------------------------------- R9
def validate_capability_matrix(packet: dict) -> dict:
    """Matriz de capacidades por papel (gm-NWoJdKNGJ3Y D2): papel sem mutação de código
    que pede side-effect de código ⇒ NAO_PASSOU + ação SPAWN do papel certo —
    JAMAIS expandir permissão in-sessão (broaden)."""
    papel = packet.get("papel") or packet.get("role")
    side_effects = packet.get("side_effects", [])
    problemas, acao = [], None
    cap = CAPABILITY_MATRIX.get(papel)
    if cap is None:
        problemas.append(f"papel '{papel}' fora da matriz de capacidades")
    elif not cap["muta_codigo"]:
        mutacoes = [s for s in side_effects
                    if str(s.get("tipo", "")).lower() in ("codigo", "código")]
        if mutacoes:
            alvo = mutacoes[0].get("path", "<sem path>")
            problemas.append(f"{papel} NUNCA muta código (side-effect '{alvo}') — "
                             f"escrita legítima: {cap['escrita']}")
            acao = f"SPAWN {cap['spawn_para_codigo']}"
    return {"veredito": FAIL if problemas else PASS,
            "papel": papel, "acao_spawn": acao, "problemas": problemas}


def validate_return_report(report: dict) -> dict:
    """Contrato de retorno v2 — efetividade-first (gm-NWoJdKNGJ3Y D5, gm-LbP1OUCOTZQ D3,
    gm-I32Hy4AH_Bs D3). Regra nunca-verde: build quebrado (ou sem comando executável)
    ⇒ relatório JAMAIS verde, independente do custo."""
    problemas = []
    keys = list(report.keys())
    if not keys or keys[0] != "veredito_funcional":
        problemas.append(f"efetividade-first: campo 1 é "
                         f"'{keys[0] if keys else '<vazio>'}', deve ser 'veredito_funcional' "
                         f"(veredito funcional + comando — nunca custo)")
    vf = report.get("veredito_funcional") or {}
    status_vf, comando = vf.get("status"), vf.get("comando")
    if status_vf not in ("ok", "failed", "blocked"):
        problemas.append(f"veredito_funcional.status inválido: {status_vf!r}")
    if not comando:
        problemas.append("veredito_funcional.comando vazio — run sem comando "
                         "executável é vermelho (R29: evidência fresca)")
    cont = report.get("contabilidade")
    if not (isinstance(cont, dict) and {"feitas", "total",
                                        "bugs_auto_corrigidos", "nao_feitas"} <= set(cont)):
        problemas.append("contabilidade ausente/incompleta: exige {feitas, total, "
                         "bugs_auto_corrigidos, nao_feitas} (74/77 honesto, gm-LbP1OUCOTZQ D3)")
    else:
        if cont["feitas"] != cont["total"] and not cont["nao_feitas"]:
            problemas.append("contabilidade parcial SEM motivo: feitas != total exige "
                             "nao_feitas com motivo (fail-closed)")
    consumidor = report.get("consumidor")
    if consumidor not in ("humano", "maquina"):
        problemas.append(f"consumidor deve ser humano|maquina — veio {consumidor!r} "
                         f"(piso de verbosidade, gm-I32Hy4AH_Bs D3)")
    build_ok = (status_vf == "ok") and bool(comando)
    esperado = "verde" if build_ok else "vermelho"
    status_relatorio = report.get("status_relatorio")
    if not build_ok and status_relatorio == "verde":
        problemas.append("RELATÓRIO VERDE COM BUILD QUEBRADO — proibido: run frugal "
                         "que entrega lixo é placar falso (gm-NWoJdKNGJ3Y D5)")
    return {"veredito": PASS if not problemas else FAIL,
            "status_esperado": esperado, "status_relatorio": status_relatorio,
            "problemas": problemas}


def verify_cloud_route(path) -> dict:
    """R9 — VERIFICA o re-pin de rotas aplicado em 2026-09-29 (não refaz, audita).
    build→flash-free (capacidade provada E-002) · plan→mimo-v2.6-pro
    (claim_sem_evidencia até crivo A/B R103; fallback flash-free)."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    agent = data.get("agent", {})
    medido = {k: (agent.get(k) or {}).get("model") for k in RE_PIN_ESPERADO}
    problemas = [f"{k}: esperado {esperado}, medido {medido[k]}"
                 for k, esperado in RE_PIN_ESPERADO.items() if medido[k] != esperado]
    return {"veredito": PASS if not problemas else FAIL,
            "re_pin": medido,
            "plan_provisorio": {"claim_sem_evidencia": True,
                               "pendencia": "crivo A/B R103 (agenda 2026-10-06)",
                               "fallback": "opencode/mimo-v2.6-flash-free"},
            "problemas": problemas}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Gate dos contratos Forja R8+R9 (R28 categórico)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "triangula"):
        p = sub.add_parser(name)
        p.add_argument("dir", help="dir contendo design.md + plan.md")
    p = sub.add_parser("matriz")
    p.add_argument("packet_json")
    p = sub.add_parser("relatorio")
    p.add_argument("report_json")
    p = sub.add_parser("cloud-route")
    p.add_argument("path")
    args = ap.parse_args(argv)
    if args.cmd == "plan":
        out = validate_plan_artifacts(args.dir)
    elif args.cmd == "triangula":
        out = validate_triangulation(args.dir)
    elif args.cmd == "matriz":
        out = validate_capability_matrix(json.loads(Path(args.packet_json).read_text(encoding="utf-8")))
    elif args.cmd == "relatorio":
        out = validate_return_report(json.loads(Path(args.report_json).read_text(encoding="utf-8")))
    else:
        out = verify_cloud_route(args.path)
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0 if out.get("veredito") == PASS else 1


if __name__ == "__main__":
    sys.exit(main())
