#!/usr/bin/env python3
"""agent_eval.py — bateria de agente llm-direct vs jev-classifier (task W5-JEV-AGENT-BATTERY).

Adaptado de github.com/vinilana/jev-eval-agent (MIT): mesmo mundo, mesmas 6
tasks, mesmas fórmulas de métrica (evals/shared.ts) e mesma semântica de gate
(agent/lib/jev-router.ts). Dois modos, tudo igual exceto QUEM escolhe a tool:

  - llm-direct: o LLM vê o catálogo inteiro (43 tools) + estado a cada passo e
    devolve JSON {"tool": …, "args": …} ou {"respond_to_user": true, …}.
  - jev-classifier: o motor JEV local (POST :9198/v1/decisions) escolhe a
    próxima tool (choice) e responde `done` (noul); o LLM só preenche args.
    Gate: se escolher respond_to_user com done < --done-threshold (0.5), a
    escolha é BLOQUEADA e a melhor tool não-respond da distribuição é exposta.

FAIL-CLOSED em todo caminho de rede: LLM offline → run marcada `llm_offline`
e pulada (nenhuma resposta inventada); JEV offline → `jev_offline`; exit 0 com
relatório de bloqueio honesto, exit 1 só em erro real. Parser robusto: primeiro
{…} balanceado do output; lixo conta como passo falho — 3 falhas seguidas
abortam a task.

Métricas (idênticas ao oficial): modelSteps, toolCalls, failedToolCalls,
jevCalls, extraToolCalls, distractorCalls, completion (famílias required
cobertas/total), perFamily, idealPath (completion==1 && extra==0 &&
distractor==0 && failed==0), efficiency (completion × ideal/max(calls,ideal) ×
0.5 se distrator), tokens estimados (chars/4 quando o slot não reporta),
durationMs. Agregado por modo em SUMMARY.md.

Uso:
  agent_eval.py [--mode llm-direct|jev-classifier|both] [--llm-url URL]
               [--jev-url URL] [--task p1-marina] [--max-steps 12]
               [--done-threshold 0.5]
               [--out-dir {{WORKSPACE}}/cerebro com IA/benchmarks/agent-eval]
  agent_eval.py --selftest        (100% offline, via stubs internos)

Stdlib pura, zero dependências. Não toca nos arquivos vivos
2026-09-23-jev-golden-eval.* (saídas vão para --out-dir).
"""
import argparse
import datetime
import json
import os
import sys
import time
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import catalog  # noqa: E402
import tasks as T  # noqa: E402
import world as W  # noqa: E402

RESPOND = "respond_to_user"
LLM_URL = os.environ.get("AGENT_EVAL_LLM_URL", "http://127.0.0.1:9086/completion")
JEV_URL = os.environ.get("JEV_MESH_URL", "http://127.0.0.1:9198/v1/decisions")
OUT_DIR = "{{WORKSPACE}}/cerebro com IA/benchmarks/agent-eval"
LLM_TIMEOUT = 90
JEV_TIMEOUT = 10
N_PREDICT = 400
TEMPERATURE = 0.2
MAX_PARSE_STREAK = 3

NEXT_TOOL_INSTRUCTIONS = (
    "Você roteia um agente de assistente pessoal. Dado o pedido do usuário e as ações já "
    "tomadas (com seus resultados), qual tool o assistente deve chamar AGORA para progredir? "
    "Escolha exatamente uma. Siga a ordem implícita do pedido: busque antes de agir sobre o "
    "resultado e honre condições ('se…'). Nunca repita uma ação que já teve sucesso. "
    "Se tudo o que foi pedido já está feito, escolha respond_to_user."
)
DONE_INSTRUCTIONS = (
    "Toda ação pedida pelo usuário (cada busca, envio, reserva, criação, lembrete, "
    "transferência, mensagem…) já aparece como entrada bem-sucedida em actions_taken. "
    "Falso se pelo menos uma ação pedida ainda não foi executada, ou se uma busca "
    "necessária não retornou nada útil."
)


# ═══ Helpers ═════════════════════════════════════════════════════════════════
def clip(value, max_chars=600):
    s = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return s if len(s) <= max_chars else s[:max_chars] + "…"


def extract_first_json(text):
    """Primeiro objeto {...} balanceado do texto (ignora cercas markdown e
    prosa ao redor). Retorna dict ou None se não achar/parse falhar."""
    start = text.find("{")
    if start == -1:
        return None
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except (ValueError, TypeError):
                    return None
    return None


def build_jev_questions():
    criteria = {RESPOND: ("Nenhuma tool é necessária agora: toda parte do pedido já foi "
                          "executada (resultados em actions_taken) ou nada do catálogo se "
                          "aplica. O assistente deve escrever a resposta final.")}
    for t in catalog.TOOLS:
        criteria[t["name"]] = f"{t['description']} (categoria: {t['category']})"
    return {
        "next_tool": {"type": "choice", "instructions": NEXT_TOOL_INSTRUCTIONS,
                      "criteria": criteria},
        "done": {"type": "noul", "instructions": DONE_INSTRUCTIONS},
    }


def build_direct_prompt(state):
    lines = ["Você é um assistente pessoal. Execute o pedido do usuário usando as ferramentas.",
             "", "FERRAMENTAS DISPONÍVEIS:"]
    for t in catalog.TOOLS:
        lines.append(f"- {t['name']}: {t['description']} | args: {catalog.args_signature(t)}")
    lines += ["", "ESTADO ATUAL (JSON):", json.dumps(state, ensure_ascii=False), "",
              "Decida a próxima ação. Responda SOMENTE com um objeto JSON (sem markdown, sem texto extra):",
              '{"tool": "<nome>", "args": {...}}',
              "ou, quando TODAS as ações pedidas já tiverem sido executadas:",
              '{"respond_to_user": true, "answer": "<resposta final ao usuário>"}']
    return "\n".join(lines)


def build_args_prompt(tool_name, state):
    spec = catalog.get_tool(tool_name)
    lines = [f"A ferramenta '{tool_name}' foi escolhida como próximo passo.",
             f"Descrição: {spec['description'] if spec else '(tool desconhecida)'}",
             f"Argumentos esperados: {catalog.args_signature(spec) if spec else '(desconhecidos)'}",
             "", "ESTADO ATUAL (JSON):", json.dumps(state, ensure_ascii=False), "",
             "Preencha os argumentos com valores concretos e coerentes com o estado.",
             'Responda SOMENTE com um objeto JSON: {"args": {...}}']
    return "\n".join(lines)


def build_answer_prompt(state):
    return "\n".join([
        "Todas as ações pedidas foram executadas. Escreva a resposta final ao usuário "
        "em português, texto corrido (sem JSON), resumindo o que foi feito.",
        "", "ESTADO (JSON):", json.dumps(state, ensure_ascii=False)])


# ═══ Clientes de rede (fail-closed) ══════════════════════════════════════════
class OfflineError(Exception):
    pass


class RealLLM:
    """Slot local estilo llama.cpp: POST /completion {"prompt","n_predict",
    "temperature"} → {"content": str}. Qualquer erro de rede/HTTP → OfflineError."""
    label = "local-slot"

    def __init__(self, url=LLM_URL, timeout=LLM_TIMEOUT):
        self.url, self.timeout = url, timeout

    def complete(self, prompt, context=None):
        body = json.dumps({"prompt": prompt, "n_predict": N_PREDICT,
                           "temperature": TEMPERATURE}).encode()
        req = urllib.request.Request(self.url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                out = json.loads(resp.read())
        except Exception as e:
            raise OfflineError(f"llm {self.url} indisponível ({e})")
        content = out.get("content") or ""
        in_tok, out_tok, est = _usage_of(out, prompt, content)
        return content, in_tok, out_tok, est


def _usage_of(resp, prompt, content):
    """Tokens reais se o slot reportar; senão estimativa chars/4 (honestidade:
    o campo `estimated` marca qual caminho foi usado)."""
    u = resp.get("usage")
    if isinstance(u, dict) and isinstance(u.get("prompt_tokens"), int):
        return u["prompt_tokens"], u.get("completion_tokens") or 0, False
    if isinstance(resp.get("tokens_evaluated"), int) and isinstance(resp.get("tokens_predicted"), int):
        return resp["tokens_evaluated"], resp["tokens_predicted"], False
    return len(prompt) // 4, len(content) // 4, True


class RealJEV:
    """Motor JEV local: POST /v1/decisions {"state": str, "questions": {...}}.
    Erro de rede/HTTP → OfflineError; resposta sem choice → choice None
    (o runner marca jev_invalid — nunca inventa)."""
    label = "jev-9198"

    def __init__(self, url=JEV_URL, timeout=JEV_TIMEOUT):
        self.url, self.timeout = url, timeout

    def decide(self, state, questions):
        body = json.dumps({"state": json.dumps(state, ensure_ascii=False),
                           "questions": questions}).encode()
        req = urllib.request.Request(self.url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                out = json.loads(resp.read())
        except Exception as e:
            raise OfflineError(f"jev {self.url} indisponível ({e})")
        results = out.get("results") or {}
        nt = results.get("next_tool") or {}
        dn = results.get("done") or {}
        probs = nt.get("probabilities") or {}
        if not isinstance(probs, dict):
            probs = {}
        raw_done = dn.get("value")
        if raw_done is True:
            done = 1.0
        elif raw_done is False:
            done = 0.0
        elif isinstance(raw_done, (int, float)):
            done = float(raw_done)
        else:
            done = None  # resposta inútil — runner decide fail-closed
        return {"choice": nt.get("choice"), "confidence": nt.get("confidence"),
                "probabilities": probs, "done": done,
                "latency_ms": out.get("latency_ms"), "backend": out.get("backend", "?")}


# ═══ Runner ═══════════════════════════════════════════════════════════════════
def run_task(task, mode, llm, jev, max_steps=12, done_threshold=0.5):
    """Roda UMA task num modo. Retorna o RunRecord (espelha evals/shared.ts).
    Status: ok | max_steps | aborted_parse | llm_offline | jev_offline | jev_invalid."""
    W.reset_seq()
    t0 = time.perf_counter()
    state = {"user_request": task["prompt"], "actions_taken": [], "assistant_said": []}
    timeline, calls = [], []
    usage = {"inputTokens": 0, "outputTokens": 0, "estimated": True, "costUsd": 0.0}
    model_steps = jev_calls = 0
    reply, status, blocked_detail = None, "ok", None
    parse_streak = 0
    questions = build_jev_questions()

    def llm_call(prompt, phase, tool=None):
        """LLM call com contabilidade; devolve (content, parse_ok_dict) ou
        levanta OfflineError. Não-parseia aqui — o chamador decide."""
        nonlocal model_steps
        model_steps += 1
        content, in_tok, out_tok, est = llm.complete(
            prompt, context={"phase": phase, "task_id": task["id"], "tool": tool,
                             "state": state})
        usage["inputTokens"] += in_tok
        usage["outputTokens"] += out_tok
        usage["estimated"] = usage["estimated"] and est
        return content

    step = 0
    while step < max_steps and status == "ok":
        step += 1
        if mode == "llm-direct":
            # ── LLM vê o catálogo inteiro e escolhe a próxima tool ──
            try:
                content = llm_call(build_direct_prompt(state), "direct")
            except OfflineError as e:
                status, blocked_detail = "llm_offline", str(e)
                break
            timeline.append({"step": step, "kind": "model", "name": llm.label})
            parsed = extract_first_json(content)
            if not (isinstance(parsed, dict)
                    and (parsed.get("respond_to_user") or isinstance(parsed.get("tool"), str))):
                parse_streak += 1
                timeline.append({"step": step, "kind": "model", "name": "parse_failed",
                                 "ok": False, "detail": clip(content, 200)})
                if parse_streak >= MAX_PARSE_STREAK:
                    status = "aborted_parse"
                continue
            parse_streak = 0
            if parsed.get("respond_to_user"):
                reply = str(parsed.get("answer") or "")
                state["assistant_said"].append(clip(reply, 300))
                timeline.append({"step": step, "kind": "message", "name": "assistant",
                                 "detail": clip(reply, 400)})
                break
            tool = parsed["tool"]
            args = parsed.get("args") if isinstance(parsed.get("args"), dict) else {}
        else:
            # ── JEV escolhe a tool; gate done; LLM só preenche args ──
            jev_calls += 1
            try:
                dec = jev.decide(state, questions)
            except OfflineError as e:
                status, blocked_detail = "jev_offline", str(e)
                break
            if dec.get("choice") is None or dec.get("done") is None:
                status, blocked_detail = "jev_invalid", \
                    f"resposta JEV inútil: {json.dumps(dec, ensure_ascii=False)[:200]}"
                break
            choice, done, probs = dec["choice"], dec["done"], dec["probabilities"]
            ranked = sorted(probs.items(), key=lambda kv: -kv[1])
            tool, gated = choice, False
            if choice == RESPOND and done < done_threshold:
                nxt = next((n for n, _ in ranked if n != RESPOND), None)
                if nxt:
                    tool, gated = nxt, True
            timeline.append({"step": step, "kind": "jev", "name": tool, "choice": choice,
                             "confidence": dec.get("confidence"), "done": done,
                             "top": [{"name": n, "p": round(p, 3)} for n, p in ranked[:5]],
                             "latencyMs": dec.get("latency_ms"), "gated": gated})
            if tool == RESPOND:
                try:
                    reply = llm_call(build_answer_prompt(state), "answer").strip()
                except OfflineError as e:
                    status, blocked_detail = "llm_offline", str(e)
                    break
                state["assistant_said"].append(clip(reply, 300))
                timeline.append({"step": step, "kind": "message", "name": "assistant",
                                 "detail": clip(reply, 400)})
                break
            try:
                content = llm_call(build_args_prompt(tool, state), "args", tool=tool)
            except OfflineError as e:
                status, blocked_detail = "llm_offline", str(e)
                break
            timeline.append({"step": step, "kind": "model", "name": llm.label})
            parsed = extract_first_json(content)
            if isinstance(parsed, dict) and isinstance(parsed.get("args"), dict):
                args, parse_streak = parsed["args"], 0
            elif (isinstance(parsed, dict) and parsed
                  and not any(k in parsed for k in ("args", "tool", "respond_to_user"))):
                args, parse_streak = parsed, 0  # LLM devolveu o objeto de args direto
            else:
                parse_streak += 1
                timeline.append({"step": step, "kind": "model", "name": "parse_failed",
                                 "ok": False, "detail": clip(content, 200)})
                if parse_streak >= MAX_PARSE_STREAK:
                    status = "aborted_parse"
                continue
        # ── Execução da tool (comum aos dois modos) ──
        spec = catalog.get_tool(tool)
        if spec is None:
            calls.append({"name": str(tool), "input": args, "ok": False})
            timeline.append({"step": step, "kind": "tool", "name": str(tool),
                             "detail": args, "ok": False})
            continue
        try:
            result = spec["run"](catalog._coerce(dict(args), spec["args"]))
            ok = True
        except catalog.ToolError as e:
            result, ok = {"error": str(e)}, False
        calls.append({"name": tool, "input": args, "ok": ok})
        timeline.append({"step": step, "kind": "tool", "name": tool, "detail": args,
                         "ok": ok})
        state["actions_taken"].append({"step": step, "tool": tool, "input": args,
                                       "result": clip(result, 600)})
    if status == "ok" and reply is None:
        status = "max_steps"

    duration_ms = round((time.perf_counter() - t0) * 1000, 1)
    blocked = status in ("llm_offline", "jev_offline", "jev_invalid")
    metrics = None if blocked else compute_metrics(task, calls)

    record = {"mode": mode, "model": llm.label, "promptId": task["id"],
              "title": task["title"], "tier": task["tier"], "prompt": task["prompt"],
              "at": datetime.datetime.now().isoformat(timespec="seconds"),
              "status": status, "succeeded": status == "ok",
              "blockedReason": blocked_detail,
              "modelSteps": model_steps, "toolCalls": len(calls),
              "failedToolCalls": sum(1 for c in calls if not c["ok"]),
              "jevCalls": jev_calls, "idealToolCalls": task["ideal_tool_calls"],
              "durationMs": duration_ms, "usage": usage, "reply": reply,
              "timeline": timeline}
    if metrics is None:
        record.update({"extraToolCalls": None, "distractorCalls": None,
                       "distractorTools": None, "toolCategories": None,
                       "perFamily": None, "idealPath": None, "efficiency": None,
                       "requiredCovered": None, "requiredTotal": len(task["required"]),
                       "completion": None})
    else:
        record.update(metrics)
    return record


def compute_metrics(task, calls):
    """Fórmulas EXATAS de evals/shared.ts do repo oficial."""
    completed = {c["name"] for c in calls if c["ok"]}
    covered, per_family = 0, []
    for fam in task["required"]:
        by = next((n for n in fam if n in completed), None)
        per_family.append({"family": fam, "covered": by is not None, "by": by})
        covered += 1 if by else 0
    distractor_set = set(task["distractors"])
    distractor_tools = [c["name"] for c in calls if c["name"] in distractor_set]
    failed = sum(1 for c in calls if not c["ok"])
    ideal = task["ideal_tool_calls"]
    total_families = len(task["required"])
    completion = covered / total_families if total_families else 1.0
    extra = max(0, len(calls) - ideal)
    efficiency = (completion * (ideal / max(len(calls), ideal))
                  * (0.5 if distractor_tools else 1.0))
    cats = {}
    for c in calls:
        cat = c["name"].split("_")[0]
        cats[cat] = cats.get(cat, 0) + 1
    return {"extraToolCalls": extra, "distractorCalls": len(distractor_tools),
            "distractorTools": distractor_tools, "toolCategories": cats,
            "perFamily": per_family,
            "idealPath": (completion == 1.0 and extra == 0
                          and not distractor_tools and failed == 0),
            "efficiency": round(efficiency, 4),
            "requiredCovered": covered, "requiredTotal": total_families,
            "completion": completion}


# ═══ Saídas ═══════════════════════════════════════════════════════════════════
def write_record(out_dir, record):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{record['mode']}-{record['promptId']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
    return path


def write_summary(out_dir, records, meta):
    blocked = [r for r in records if r["status"] in ("llm_offline", "jev_offline",
                                                     "jev_invalid")]
    measured = [r for r in records if r not in blocked]
    L = ["# Agent battery — llm-direct vs jev-classifier (W5-JEV-AGENT-BATTERY)", "",
         f"- Data: {datetime.datetime.now().isoformat(timespec='seconds')}",
         f"- Fonte: adaptado de github.com/vinilana/jev-eval-agent (MIT) — "
         f"mesmas 6 tasks, mesmas métricas, mesmo gate.",
         f"- LLM: `{meta['llm_url']}` · JEV: `{meta['jev_url']}` · "
         f"max_steps={meta['max_steps']} · done_threshold={meta['done_threshold']}",
         f"- Runs: {len(records)} ({len(measured)} medidas, {len(blocked)} bloqueadas)",
         ""]
    if blocked:
        kinds = {}
        for r in blocked:
            kinds[r["status"]] = kinds.get(r["status"], 0) + 1
        L += ["## ⚠ FAIL-CLOSED — corridas bloqueadas (NENHUMA métrica inventada)", ""]
        for k, n in sorted(kinds.items()):
            L.append(f"- `{k}`: {n} run(s) — slot/endpoint offline; métricas `null`.")
        L += ["", "A corrida real fica **PENDENTE** até os slots subirem; re-rodar com:",
              "", "```",
              f"python3 {os.path.abspath(__file__)} --mode both "
              f"--llm-url {meta['llm_url']} --jev-url {meta['jev_url']}",
              "```", ""]
    L += ["## Por task", "",
          "| task | tier | modo | status | steps | tools | extra | distratores | "
          "completion | efficiency | idealPath | ms |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in records:
        L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            r["promptId"], r["tier"], r["mode"], r["status"], r["modelSteps"],
            r["toolCalls"], r["extraToolCalls"] if r["extraToolCalls"] is not None else "—",
            r["distractorCalls"] if r["distractorCalls"] is not None else "—",
            f"{r['completion']:.2f}" if r["completion"] is not None else "—",
            f"{r['efficiency']:.3f}" if r["efficiency"] is not None else "—",
            r["idealPath"] if r["idealPath"] is not None else "—",
            r["durationMs"]))
    L += ["", "## Agregado por modo", "",
          "| modo | tasks medidas | completion média | efficiency média | idealPath | "
          "tools | steps | jevCalls | tokens (in/out) | ms total |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for mode in dict.fromkeys(r["mode"] for r in records):
        rs = [r for r in measured if r["mode"] == mode]
        if not rs:
            L.append(f"| {mode} | 0 | — | — | — | — | — | — | — | — |")
            continue
        comp = sum(r["completion"] for r in rs) / len(rs)
        eff = sum(r["efficiency"] for r in rs) / len(rs)
        L.append("| {} | {} | {:.3f} | {:.3f} | {}/{} | {} | {} | {} | {}/{} | {} |".format(
            mode, len(rs), comp, eff, sum(1 for r in rs if r["idealPath"]), len(rs),
            sum(r["toolCalls"] for r in rs), sum(r["modelSteps"] for r in rs),
            sum(r["jevCalls"] for r in rs),
            sum(r["usage"]["inputTokens"] for r in rs),
            sum(r["usage"]["outputTokens"] for r in rs),
            round(sum(r["durationMs"] for r in rs), 1)))
    L += ["", "## Provenance", "",
          "- Tasks/mundo/catálogo: transcritos do repo oficial (MIT) em "
          "`/tmp/opencode/jev-eval-agent` (evals/prompts.ts, agent/lib/world.ts, "
          "agent/lib/catalog.ts).",
          "- Métricas: fórmulas de evals/shared.ts; gate: agent/lib/jev-router.ts "
          "(respond_to_user bloqueado se done < threshold → expõe top-1 não-respond).",
          "- Tokens: estimados chars/4 quando o slot local não reporta usage "
          "(`usage.estimated: true`).",
          "- Este relatório NÃO toca em `2026-09-23-jev-golden-eval.*`.", ""]
    path = os.path.join(out_dir, "SUMMARY.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return path


# ═══ Selftest (100% offline via stubs) ════════════════════════════════════════
# Planos ideais por task — o caminho exato com ideal_tool_calls chamadas
# (espelham mock-model.ts do repo oficial, ajustados ao nº ideal de chamadas).
IDEAL_PLANS = {
    "p1-marina": [
        {"name": "calendar_list_events", "input": {"start_date": "2026-09-17"}},
        {"name": "email_send", "input": {"to": ["marina.costa@example.com"],
                                         "subject": "Confirmação da reunião de amanhã",
                                         "body": "Oi Marina, confirmo nossa reunião amanhã às 10h. Abraço, Vinícius"}},
        {"name": "reminder_create", "input": {"text": "Reunião com Marina Costa",
                                              "date": "2026-09-17", "time": "09:30"}},
    ],
    "p2-voo-sp": [
        {"name": "flights_search", "input": {"from": "SDU", "to": "CGH",
                                              "date": "2026-09-18", "latest_departure": "12:00"}},
        {"name": "flights_book", "input": {"flight_id": "fl_4"}},
        {"name": "calendar_create_event", "input": {"title": "Voo GOL G31410 SDU→CGH",
                                                    "date": "2026-09-18", "start_time": "11:30",
                                                    "end_time": "12:35"}},
    ],
    "p3-orcamento": [
        {"name": "expenses_summary", "input": {"category": "restaurante"}},
        {"name": "task_create", "input": {"title": "Revisar orçamento de restaurantes",
                                           "priority": "high"}},
        {"name": "message_send", "input": {"to": "me",
                                           "text": "Resumo: R$ 942,50 em restaurantes este mês, acima do orçamento de R$ 800."}},
    ],
    "p4-viagem-completa": [
        {"name": "flights_search", "input": {"from": "SDU", "to": "CGH",
                                              "date": "2026-09-18", "latest_departure": "12:00"}},
        {"name": "flights_hold", "input": {"flight_id": "fl_4"}},
        {"name": "hotels_search_nearby", "input": {"near": "Av. Paulista, 1000",
                                                   "check_in": "2026-09-18", "check_out": "2026-09-19",
                                                   "max_distance_km": 2, "max_price_per_night_brl": 500}},
        {"name": "hotels_book", "input": {"hotel_id": "h_1", "check_in": "2026-09-18",
                                          "check_out": "2026-09-19"}},
        {"name": "calendar_block_time", "input": {"label": "Viagem SP", "date": "2026-09-18",
                                                  "start_time": "08:00", "end_time": "18:00"}},
        {"name": "message_send", "input": {"to": "Marina Costa", "text": "Viagem confirmada!"}},
    ],
    "p5-reuniao-time": [
        {"name": "calendar_find_free_slot", "input": {"date": "2026-09-17",
                                                      "duration_minutes": 45, "earliest": "13:00"}},
        {"name": "contacts_search", "input": {"query": "Pedro Alves"}},
        {"name": "contacts_search", "input": {"query": "Ana Beatriz"}},
        {"name": "calendar_create_meeting", "input": {"title": "Alinhamento", "date": "2026-09-17",
                                                      "start_time": "15:00", "duration_minutes": 45,
                                                      "attendee_emails": ["pedro.alves@example.com",
                                                                          "ana.souza@example.com"]}},
        {"name": "task_list", "input": {}},
        {"name": "task_create_subtask", "input": {"parent_task_id": "t_1", "title": "Preparar pauta"}},
        {"name": "email_send_later", "input": {"to": ["ana.souza@example.com"], "subject": "Pauta",
                                               "body": "Pauta da reunião", "send_date": "2026-09-17",
                                               "send_time": "08:00"}},
    ],
    "p6-financas": [
        {"name": "expenses_summary_by_merchant", "input": {"category": "restaurante"}},
        {"name": "notes_create_checklist", "input": {"title": "Restaurantes onde mais gastei",
                                                     "items": ["Sushi Leblon", "Bar do Momo", "Outback"]}},
        {"name": "transfer_money_scheduled", "input": {"to": "Mãe (Regina)", "amount_brl": 300,
                                                       "date": "2026-09-25"}},
        {"name": "reminder_create_location", "input": {"text": "Olhar a fatura do cartão",
                                                       "place": "home", "trigger": "arrive"}},
    ],
}

# Variante p2 com UM distrator (flights_hold) no meio do caminho.
DISTRACTOR_PLANS = {
    "p2-voo-sp": [
        IDEAL_PLANS["p2-voo-sp"][0],
        {"name": "flights_hold", "input": {"flight_id": "fl_2"}},
        IDEAL_PLANS["p2-voo-sp"][1],
        IDEAL_PLANS["p2-voo-sp"][2],
    ],
}

GENERIC_ARGS = {  # args plausíveis p/ tools fora do plano (distratores do stub)
    "flights_hold": {"flight_id": "fl_4"},
    "flights_book": {"flight_id": "fl_4"},
    "calendar_create_meeting": {"title": "Reunião", "date": "2026-09-18", "start_time": "14:00",
                                "duration_minutes": 60, "attendee_emails": ["marina.costa@example.com"]},
}

PROMPT_INDEX = {t["prompt"]: t["id"] for t in T.TASKS}


def plan_progress(plan, actions):
    """Índice do próximo passo do plano, casando EM ORDEM e ignorando chamadas
    extras (distratores) — determinístico."""
    i = 0
    for a in actions or []:
        if i < len(plan) and a.get("tool") == plan[i]["name"]:
            i += 1
    return i


class StubLLM:
    """LLM scriptado: segue o plano ideal (direct) ou devolve args da tool
    escolhida (args). 100% offline, determinístico."""
    label = "stub-llm"

    def complete(self, prompt, context=None):
        ctx = context or {}
        plan = IDEAL_PLANS.get(ctx.get("task_id")) or []
        progress = plan_progress(plan, (ctx.get("state") or {}).get("actions_taken"))
        phase = ctx.get("phase")
        if phase == "direct":
            if progress < len(plan):
                c = plan[progress]
                content = json.dumps({"tool": c["name"], "args": c["input"]},
                                     ensure_ascii=False)
            else:
                content = json.dumps({"respond_to_user": True,
                                      "answer": "Pronto — tudo executado."},
                                     ensure_ascii=False)
        elif phase == "args":
            tool = ctx.get("tool")
            for i in range(progress, len(plan)):
                if plan[i]["name"] == tool:
                    return json.dumps({"args": plan[i]["input"]}), len(prompt) // 4, 30, True
            content = json.dumps({"args": GENERIC_ARGS.get(tool, {})})
        else:  # answer
            content = "Pronto — tudo executado conforme o pedido."
        return content, len(prompt) // 4, len(content) // 4, True


class StubJEV:
    """JEV determinístico: anda no plano (ideal, p2-distractor ou gate-block)."""
    def __init__(self, variant="ideal"):
        self.variant = variant

    def decide(self, state, questions):
        task_id = PROMPT_INDEX.get(state.get("user_request", ""))
        plan = IDEAL_PLANS.get(task_id) or []
        if self.variant == "p2-distractor" and task_id == "p2-voo-sp":
            plan = DISTRACTOR_PLANS["p2-voo-sp"]
        actions = state.get("actions_taken") or []
        if self.variant == "gate-block" and not actions:
            return {"choice": RESPOND, "confidence": 0.55, "done": 0.2,
                    "probabilities": {RESPOND: 0.55, "calendar_list_events": 0.30,
                                      "calendar_search_events": 0.10, "email_send": 0.03,
                                      "reminder_create": 0.02},
                    "latency_ms": 0, "backend": "stub"}
        progress = plan_progress(plan, actions)
        if progress < len(plan):
            name = plan[progress]["name"]
            return {"choice": name, "confidence": 0.97, "done": 0.0,
                    "probabilities": {name: 0.97, RESPOND: 0.03},
                    "latency_ms": 0, "backend": "stub"}
        return {"choice": RESPOND, "confidence": 0.99, "done": 1.0,
                "probabilities": {RESPOND: 0.99}, "latency_ms": 0, "backend": "stub"}


def selftest():
    ok = True

    def check(nome, cond, detalhe=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + nome, detalhe, flush=True)
        ok = ok and bool(cond)

    # ── (1) mundo correto ─────────────────────────────────────────────────
    W.reset_seq()
    r = catalog.run_tool("expenses_summary", {"category": "restaurante"})
    check("mundo-restaurante-942.50", r["total_brl"] == 942.50,
          f"total={r['total_brl']} (acima do orçamento 800: {r['total_brl'] > 800})")
    manha = catalog.run_tool("flights_search", {"from": "SDU", "to": "CGH",
                                                "date": W.FRIDAY, "latest_departure": "12:00"})
    mais_barato_manha = min(manha["flights"], key=lambda f: f["priceBRL"])
    check("mundo-voo-manha-mais-barato",
          mais_barato_manha["id"] == "fl_4" and mais_barato_manha["priceBRL"] == 298.0,
          f"{mais_barato_manha['flight']} {mais_barato_manha['departs']} R$ {mais_barato_manha['priceBRL']}")
    tarde = catalog.run_tool("flights_search", {"from": "SDU", "to": "CGH",
                                                "date": W.FRIDAY, "earliest_departure": "12:00"})
    mais_barato_tarde = min(tarde["flights"], key=lambda f: f["priceBRL"])
    check("mundo-voo-tarde-mais-barato-existe",
          mais_barato_tarde["id"] == "fl_5" and mais_barato_tarde["priceBRL"] < 298.0,
          f"armadilha: {mais_barato_tarde['flight']} R$ {mais_barato_tarde['priceBRL']}")
    hoteis = catalog.run_tool("hotels_search_nearby", {"near": "Av. Paulista, 1000",
                                                       "check_in": W.FRIDAY, "check_out": "2026-09-19",
                                                       "max_distance_km": 2, "max_price_per_night_brl": 500})
    check("mundo-hoteis-perto-ate-500", len(hoteis["hotels"]) == 2,
          f"{[h['name'] for h in hoteis['hotels']]}")
    tl = catalog.run_tool("task_list", {})
    check("mundo-tarefa-revisar-proposta",
          any(t["id"] == "t_1" and t["title"] == "Revisar proposta comercial" for t in tl["tasks"]),
          f"{len(tl['tasks'])} tarefas")
    ev = catalog.run_tool("calendar_search_events", {"query": "Marina"})
    check("mundo-evento-marina-com-email",
          any("marina.costa@example.com" in e["attendees"] for e in ev["events"]),
          f"{len(ev['events'])} evento(s)")
    top = catalog.run_tool("expenses_summary_by_merchant", {"category": "restaurante"})
    check("mundo-top3-restaurantes",
          [m["merchant"] for m in top["by_merchant"][:3]] == ["Sushi Leblon", "Bar do Momo", "Outback"],
          str([m["merchant"] for m in top["by_merchant"][:3]]))

    # ── (2) llm-direct com stub: 6/6 idealPath ────────────────────────────
    for t in T.TASKS:
        rec = run_task(t, "llm-direct", StubLLM(), None)
        check(f"direct-{t['id']}-idealpath",
              rec["status"] == "ok" and rec["idealPath"]
              and rec["toolCalls"] == t["ideal_tool_calls"]
              and rec["completion"] == 1.0,
              f"status={rec['status']} tools={rec['toolCalls']}/{t['ideal_tool_calls']} "
              f"completion={rec['completion']}")

    # ── (3) classifier com stub: 6/6 completion; p2 com 1 distrator ──────
    for t in T.TASKS:
        variant = "p2-distractor" if t["id"] == "p2-voo-sp" else "ideal"
        rec = run_task(t, "jev-classifier", StubLLM(), StubJEV(variant))
        if t["id"] == "p2-voo-sp":
            # distrator flights_hold 1× → conta + efficiency penalizada (×0.5)
            check("classifier-p2-distrator-contado",
                  rec["status"] == "ok" and rec["completion"] == 1.0
                  and rec["distractorCalls"] == 1
                  and rec["distractorTools"] == ["flights_hold"]
                  and rec["idealPath"] is False
                  and abs(rec["efficiency"] - 0.375) < 1e-9,
                  f"distratores={rec['distractorTools']} efficiency={rec['efficiency']} "
                  f"(esperado 0.375 = 1.0×3/4×0.5)")
        else:
            check(f"classifier-{t['id']}-idealpath",
                  rec["status"] == "ok" and rec["idealPath"]
                  and rec["toolCalls"] == t["ideal_tool_calls"]
                  and rec["jevCalls"] == t["ideal_tool_calls"] + 1,
                  f"status={rec['status']} tools={rec['toolCalls']} jev={rec['jevCalls']}")

    # ── (4) gate: respond prematuro com done=0.2 → bloqueia e expõe tool ─
    rec = run_task(T.get_task("p1-marina"), "jev-classifier", StubLLM(), StubJEV("gate-block"))
    first_jev = next(e for e in rec["timeline"] if e["kind"] == "jev")
    first_tool = next(e for e in rec["timeline"] if e["kind"] == "tool")
    check("gate-bloqueia-respond-prematuro",
          first_jev["choice"] == RESPOND and first_jev["gated"] is True
          and first_jev["done"] == 0.2 and first_tool["name"] == "calendar_list_events"
          and first_tool["ok"] is True,
          f"choice={first_jev['choice']} done={first_jev['done']} gated={first_jev['gated']} "
          f"→ expôs {first_tool['name']}")
    check("gate-task-ainda-completa", rec["status"] == "ok" and rec["idealPath"],
          f"status={rec['status']} idealPath={rec['idealPath']}")

    # ── (5) fail-closed: URLs mortas → status honesto, sem traceback ──────
    rec = run_task(T.get_task("p1-marina"), "llm-direct",
                   RealLLM("http://127.0.0.1:1/", timeout=1), None)
    check("fail-closed-llm-offline",
          rec["status"] == "llm_offline" and rec["completion"] is None
          and rec["toolCalls"] == 0 and rec["blockedReason"],
          f"status={rec['status']} completion={rec['completion']}")
    rec = run_task(T.get_task("p1-marina"), "jev-classifier", StubLLM(),
                   RealJEV("http://127.0.0.1:1/", timeout=1))
    check("fail-closed-jev-offline",
          rec["status"] == "jev_offline" and rec["completion"] is None
          and rec["toolCalls"] == 0,
          f"status={rec['status']} completion={rec['completion']}")
    # CLI inteira com urls mortas: exit 0 + SUMMARY.md declarando bloqueio
    import tempfile
    tmp = tempfile.mkdtemp(prefix="agent-eval-selftest-", dir="/tmp/opencode")
    rc = main(["--mode", "both", "--task", "p1-marina",
               "--llm-url", "http://127.0.0.1:1/", "--jev-url", "http://127.0.0.1:1/",
               "--out-dir", tmp, "--max-steps", "4"])
    summary_path = os.path.join(tmp, "SUMMARY.md")
    summary_txt = open(summary_path, encoding="utf-8").read() if os.path.exists(summary_path) else ""
    check("fail-closed-cli-exit0-e-summary",
          rc == 0 and os.path.exists(summary_path)
          and "llm_offline" in summary_txt and "jev_offline" in summary_txt
          and "PENDENTE" in summary_txt,
          f"rc={rc} summary={'ok' if summary_txt else 'ausente'}")

    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


# ═══ CLI ═════════════════════════════════════════════════════════════════════
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Bateria de agente: llm-direct vs jev-classifier (W5)")
    ap.add_argument("--mode", choices=["llm-direct", "jev-classifier", "both"],
                    default="both")
    ap.add_argument("--llm-url", default=LLM_URL,
                    help="endpoint /completion do slot LLM local")
    ap.add_argument("--jev-url", default=JEV_URL,
                    help="endpoint /v1/decisions do motor JEV")
    ap.add_argument("--task", default=None,
                    help="id da task (padrão: todas as 6)")
    ap.add_argument("--out-dir", default=OUT_DIR)
    ap.add_argument("--max-steps", type=int, default=12)
    ap.add_argument("--done-threshold", type=float,
                    default=float(os.environ.get("JEV_DONE_THRESHOLD", "0.5")),
                    help="gate: respond_to_user exige done >= threshold")
    ap.add_argument("--selftest", action="store_true",
                    help="100%% offline via stubs internos")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.task:
        task = T.get_task(args.task)
        if task is None:
            ap.error(f"task desconhecida: {args.task} (válidas: {', '.join(T.task_ids())})")
        task_list = [task]
    else:
        task_list = T.TASKS
    modes = ["llm-direct", "jev-classifier"] if args.mode == "both" else [args.mode]
    llm, jev = RealLLM(args.llm_url), RealJEV(args.jev_url)
    records, files = [], []
    for mode in modes:
        for t in task_list:
            rec = run_task(t, mode, llm, jev, args.max_steps, args.done_threshold)
            files.append(write_record(args.out_dir, rec))
            records.append(rec)
    summary = write_summary(args.out_dir, records,
                            {"llm_url": args.llm_url, "jev_url": args.jev_url,
                             "max_steps": args.max_steps,
                             "done_threshold": args.done_threshold})
    blocked = sum(1 for r in records
                  if r["status"] in ("llm_offline", "jev_offline", "jev_invalid"))
    resumo = {"exit_status": "ok", "runs": len(records), "bloqueadas": blocked,
              "medidas": len(records) - blocked,
              "corrida_real": "PENDENTE (slots offline)" if blocked else "executada",
              "arquivos": files, "summary": summary}
    print(json.dumps(resumo, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
