"""
Mecânica de Ignição (Execution & Validation) — superpowers.
Loop mandatório com review duplo (spec → quality).
Helenizado de obra/superpowers — só o loop; sem cópia literal.
"""

import re
from typing import Any, Dict
from datetime import datetime, timezone
from pydantic import BaseModel, ValidationError


class PowersInput(BaseModel):
    """Input schema: task + review flags."""
    task: str
    spec_ok: bool
    quality_ok: bool


class PowersOutput(BaseModel):
    """Schema for the output."""
    skill_check: bool
    review_1_spec: str
    review_2_quality: str
    finish: str
    validated_at: datetime
    status: str
    validation_details: Dict[str, Any] = {}


def validate_powers_input(input_data: Dict[str, Any]) -> PowersInput:
    """Validates input. Raises ValueError on invalid input."""
    try:
        input_obj = PowersInput(**input_data)
    except ValidationError as e:
        raise ValueError(f"Invalid input format: {str(e)}")
    if not input_obj.task or not input_obj.task.strip():
        raise ValueError("Invalid input: 'task' must be non-empty")
    return input_obj


def aplicar_loop(task: str, spec_ok: bool, quality_ok: bool) -> Dict[str, Any]:
    """Review duplo: spec primeiro, quality depois; finish só com ambos."""
    v = validate_powers_input({"task": task, "spec_ok": spec_ok, "quality_ok": quality_ok})
    r1 = "pass" if v.spec_ok else "blocked"
    r2 = "pass" if (v.spec_ok and v.quality_ok) else "blocked"
    finish = "ship" if (r1 == "pass" and r2 == "pass") else "hold"
    out = PowersOutput(
        skill_check=True,
        review_1_spec=r1,
        review_2_quality=r2,
        finish=finish,
        validated_at=datetime.now(timezone.utc),
        status="success",
        validation_details={"schema_check": True, "stages": ["check", "r1", "r2", "finish"]},
    )
    return out.model_dump(mode="json")


def ignicao(task: str, spec_ok: bool, quality_ok: bool) -> Dict[str, Any]:
    """Função principal: valida → loop → dict."""
    return aplicar_loop(task, spec_ok, quality_ok)


# ---------------------------------------------------------------------------
# v6.4.1/v6.4.2 reabsorvidos (FORJA R11, 2026-09-30)
# Fonte: obra/superpowers v6.4.2 (8ca22db, 2026-09-25) — RELEASE-NOTES.md:5-13 +
# v6.4.1 (#2318 Native execution · #2319 Review Focus) executing/writing-plans SKILL.md.
# Sizing: "2–5min/task" APOSENTADO em v6.4.2 ⇒ "one action with a checkable result".
# ---------------------------------------------------------------------------

MODES = {
    "native": "1 contexto + 1 review whole-branch no fim (mais barato; sem pausa por task)",
    "subagent_driven": "implementer+reviewer frescos por task (mais caro; contexto fresco por task)",
}
_COMPACTION_RISK_TASKS = 12  # acima disso, tasks tardias rodariam em contexto compactado


def handoff(plan_tasks: int, has_subagent_tool: bool, wants_per_task_review: bool = False) -> Dict[str, Any]:
    """Handoff (v6.4.1 #2258/#2318): oferece AS DUAS modalidades, diz o custo de cada
    e recomenda UMA com razão vinda do plano. Sem tool de subagent ⇒ native —
    never fabricate a dispatch."""
    if plan_tasks < 1:
        raise ValueError("plan_tasks < 1: handoff sem tasks não escolhe modo")
    if not has_subagent_tool:
        rec, reason = "native", "no subagent tool no harness — never fabricate a dispatch (v6.4.1)"
    elif wants_per_task_review:
        rec, reason = "subagent_driven", "humano quer gate de review por task"
    elif plan_tasks > _COMPACTION_RISK_TASKS:
        rec, reason = "subagent_driven", f"plano longo ({plan_tasks} tasks): tasks tardias rodariam em contexto compactado"
    else:
        rec, reason = "native", "plano curto/médio: native é o mais barato; 1 review whole-branch no fim"
    return {"modes": dict(MODES), "recommended": rec, "reason": reason}


def plan_proportion_check(plan_text: str, spec_text: str) -> Dict[str, Any]:
    """Self-review de proporção (v6.4.2 #2333): plano várias vezes maior que a spec é
    transcript; corpos de código dominantes ⇒ substituir por assinaturas + asserções.
    Plano = registro de decisões (assinaturas, asserts, valores da spec), não transcript."""
    plan_len = max(len(plan_text), 1)
    spec_len = max(len(spec_text), 1)
    ratio = plan_len / spec_len
    code_chars = sum(len(b) for b in re.findall(r"```.*?```", plan_text, flags=re.DOTALL))
    dominated = (code_chars / plan_len) > 0.5
    several = ratio >= 3
    if several and dominated:
        verdict = "transcript"
    elif several:
        verdict = "desproporcional"
    else:
        verdict = "ok"
    out: Dict[str, Any] = {"verdict": verdict, "ratio": round(ratio, 2), "dominated_by_code": dominated}
    if verdict != "ok":
        out["fix"] = "corpos → assinaturas + asserções de teste (plano registra decisões, não código)"
    return out


def review_focus(items) -> Dict[str, Any]:
    """Review Focus (v6.4.1 #2319): até CINCO inputs/modos de falha que a spec implica
    mas nenhum teste de task exercita, cada um PINADO por um teste na task dona do código."""
    if len(items) > 5:
        return {"valid": False, "reason": "max_5", "items": list(items[:5])}
    if any(not it.get("pinned_by_test") for it in items):
        return {"valid": False, "reason": "unpinned", "items": list(items)}
    return {"valid": True, "reason": None, "items": list(items)}


if __name__ == "__main__":
    import json

    r1 = ignicao("add login", True, True)
    assert r1["finish"] == "ship", r1
    r2 = ignicao("add login", True, False)
    assert r2["finish"] == "hold" and r2["review_2_quality"] == "blocked", r2
    r3 = ignicao("add login", False, True)
    assert r3["review_1_spec"] == "blocked" and r3["finish"] == "hold", r3
    try:
        ignicao("   ", False, False)
        raise SystemExit("FAIL: task vazia deveria rejeitar")
    except ValueError:
        pass
    # v6.4.1/v6.4.2 (FORJA R11)
    h = handoff(6, True)
    assert set(h["modes"]) == {"native", "subagent_driven"} and h["recommended"] == "native", h
    assert handoff(60, True)["recommended"] == "subagent_driven"
    assert handoff(6, False)["recommended"] == "native" and "fabricate" in handoff(6, False)["reason"].lower()
    pp = plan_proportion_check("```python\n" + "code line\n" * 500 + "```", "fazer login")
    assert pp["verdict"] == "transcript" and pp["dominated_by_code"], pp
    assert plan_proportion_check("assinatura + asserções", "fazer login no sistema com sessão e redirect")["verdict"] == "ok"
    rf = review_focus([{"name": "input vazio", "pinned_by_test": "test_login_empty"}])
    assert rf["valid"], rf
    assert not review_focus([{"name": f"i{n}", "pinned_by_test": f"t{n}"} for n in range(6)])["valid"]
    assert not review_focus([{"name": "sem teste"}])["valid"]
    print(json.dumps({"smoke": "ok", "probes": 9, "gates": "handoff/proporção/review-focus (v6.4.1+v6.4.2)"}, ensure_ascii=False))
