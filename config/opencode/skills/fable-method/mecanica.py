"""
Mecânica de Ignição (Execution & Validation) — fable-method.
Classify + done_spec com bounds duros (determinístico offline).
Helenizado de Sahir619/fable-method — só o loop; sem cópia literal.
"""

import os
from typing import Any, Dict
from datetime import datetime, timezone
from pydantic import BaseModel, ValidationError


VALID_SHAPES = ("trivial", "question", "task", "plan-first")


class FableInput(BaseModel):
    """Input schema: ask + shape."""
    ask: str
    shape: str


class FableOutput(BaseModel):
    """Schema for the output."""
    classification: str
    done_spec: str
    bounds: Dict[str, int]
    classified_at: datetime
    status: str
    validation_details: Dict[str, Any] = {}


def validate_fable_input(input_data: Dict[str, Any]) -> FableInput:
    """Validates input. Raises ValueError on invalid input."""
    try:
        input_obj = FableInput(**input_data)
    except ValidationError as e:
        raise ValueError(f"Invalid input format: {str(e)}")
    if not input_obj.ask or not input_obj.ask.strip():
        raise ValueError("Invalid input: 'ask' must be non-empty")
    if input_obj.shape not in VALID_SHAPES:
        raise ValueError(f"Invalid shape: must be one of {VALID_SHAPES}")
    return input_obj


DONE_TEMPLATES = {
    "trivial": "do it, run the one obvious check, report in 2 sentences",
    "question": "diagnose only, change nothing, findings + one recommendation",
    "task": "evidence → decide → surgical edits → observed verify (≤3 cycles)",
    "plan-first": "plan artifact with named verifications, STOP for approval",
}


def classificar(ask: str, shape: str) -> Dict[str, Any]:
    """Classifica + done_spec + bounds duros."""
    v = validate_fable_input({"ask": ask, "shape": shape})
    out = FableOutput(
        classification=v.shape,
        done_spec=DONE_TEMPLATES[v.shape],
        bounds={"max_verify_cycles": 3, "max_fruitless_lookups": 2},
        classified_at=datetime.now(timezone.utc),
        status="success",
        validation_details={"schema_check": True},
    )
    return out.model_dump(mode="json")


def ignicao(ask: str, shape: str) -> Dict[str, Any]:
    """Função principal: valida → classifica → dict."""
    return classificar(ask, shape)


# ---------------------------------------------------------------------------
# Gates v1.3/v1.4 reabsorvidos (FORJA R11, 2026-09-30)
# Fonte: Sahir619/fable-method v1.4.0 (88b5cf3, 2026-07-15) — skills/fable-method/SKILL.md:
# Fit gate (v1.4) · authorization/scope/recall/PENDING (v1.3) · twin check + artifact gate (v1.4).
# "Os gates são o produto (resultado de eval observacional — 159 runs), não ornamento."
# ---------------------------------------------------------------------------

_FIT_MAP = {
    "sources_openable": "loop",          # fontes abríveis ⇒ roda o loop (default)
    "technique_unknown": "research_first",   # técnica estabelecida desconhecida ⇒ research antes
    "own_inference_only": "judgment_handback",  # só na própria cabeça ⇒ diz, hand-back honesto
    "specialized_recurring": "make_skill",  # procedimento especializado recorrente ⇒ vira skill
}


def fit_gate(answer_location: str) -> Dict[str, Any]:
    """Fit gate (v1.4, antes do Step 0): roteia o ask para ONDE a resposta mora.
    Rota != 'loop' DEVE ser nomeada no relatório — detour silencioso é
    indistinguível de step pulado. Fallback universal = hand-back honesto."""
    if answer_location not in _FIT_MAP:
        raise ValueError(f"Invalid answer_location: must be one of {sorted(_FIT_MAP)}")
    route = _FIT_MAP[answer_location]
    return {
        "route": route,
        "must_name_in_report": route != "loop",
        "fallback": "hand-back honesto — nunca vestir chute de rigor (failure mode 14)",
    }


_TWINS_TEXT_EXTS = (".py", ".md", ".ts", ".tsx", ".js", ".json", ".yaml", ".yml", ".toml", ".sh", ".txt", ".gbnf")


def twin_check(project_root: str, pattern: str) -> Dict[str, Any]:
    """Twin check (v1.4, Step 5c): bug achado num lugar é PRESUMIDO recorrente —
    varre o projeto inteiro pelo constructo errado exato e devolve a linha forçada
    `TWINS: searched <pattern> - found <N> other sites: <files, or "none">`.
    Claim de completude sem busca atrás = failure mode 14."""
    sites: Dict[str, int] = {}
    count = 0
    for dirpath, _dirs, files in os.walk(project_root):
        if ".git" in dirpath:
            continue
        for fname in files:
            path = os.path.join(dirpath, fname)
            if not fname.lower().endswith(_TWINS_TEXT_EXTS):
                continue
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                    text = fh.read()
            except OSError:
                continue
            n = text.count(pattern)
            if n:
                sites[path] = n
                count += n
    if sites:
        listing = ", ".join(sorted(sites))
        line = f"TWINS: searched {pattern} - found {count} other sites: {listing}"
    else:
        line = f"TWINS: searched {pattern} - found 0 other sites: none"
    return {"count": count, "sites": sites, "twins_line": line}


_ARTIFACT_PREFIX = {"intent": "INTENT:", "auth": "AUTH:", "pending": "PENDING:", "twins": "TWINS:"}


def artifact_gate(report: str, owed: Dict[str, bool]) -> Dict[str, Any]:
    """Artifact gate (v1.4, Step 6 terminal): varre o relatório contra o que a run DEVE —
    linha devida e faltando ⇒ cobra mecanicamente. Dispara SÓ quando algo é devido e
    falta; relatório limpo passa intacto (fonte: upstream Step 6, PR #2 comunidade)."""
    unknown = set(owed) - set(_ARTIFACT_PREFIX)
    if unknown:
        raise ValueError(f"Invalid owed keys: {sorted(unknown)} — must be subset of {sorted(_ARTIFACT_PREFIX)}")
    missing = [_ARTIFACT_PREFIX[key] for key, due in owed.items()
               if due and _ARTIFACT_PREFIX[key] not in report]
    fired = bool(missing)
    return {
        "gate_fired": fired,
        "clean": not fired,
        "missing": missing,
        "repair": [f"adicionar linha {m} (devida e ausente)" for m in missing],
    }


if __name__ == "__main__":
    import json
    import tempfile

    r1 = ignicao("fix typo", "trivial")
    assert r1["classification"] == "trivial" and "2 sentences" in r1["done_spec"], r1
    r2 = ignicao("add auth", "plan-first")
    assert "STOP for approval" in r2["done_spec"], r2
    assert r2["bounds"] == {"max_verify_cycles": 3, "max_fruitless_lookups": 2}, r2
    try:
        ignicao("", "task")
        raise SystemExit("FAIL: ask vazio deveria rejeitar")
    except ValueError:
        pass
    try:
        ignicao("x", "epic")
        raise SystemExit("FAIL: shape inválido deveria rejeitar")
    except ValueError:
        pass
    # gates v1.3/v1.4 (FORJA R11)
    assert fit_gate("technique_unknown")["route"] == "research_first"
    assert fit_gate("sources_openable") == {"route": "loop", "must_name_in_report": False,
                                            "fallback": "hand-back honesto — nunca vestir chute de rigor (failure mode 14)"}
    try:
        fit_gate("cabeça")
        raise SystemExit("FAIL: fit inválido deveria rejeitar")
    except ValueError:
        pass
    ag = artifact_gate("done", {"intent": True, "auth": True, "pending": False, "twins": False})
    assert ag["missing"] == ["INTENT:", "AUTH:"] and ag["gate_fired"] and not ag["clean"], ag
    assert artifact_gate('ok\nINTENT: x\nAUTH: user said "y"', {"intent": True, "auth": True})["clean"]
    assert not artifact_gate("nada devido", {})["gate_fired"]
    with tempfile.TemporaryDirectory() as td:
        open(f"{td}/dup.py", "w").write("datetime.utcnow()\n")
        tc = twin_check(td, "datetime.utcnow()")
        assert tc["count"] == 1 and "found 1 other sites" in tc["twins_line"], tc
        assert "none" in twin_check(td, "pattern_inexistente")["twins_line"]
    print(json.dumps({"smoke": "ok", "probes": 11, "gates": "v1.3/v1.4 (FORJA R11)"}, ensure_ascii=False))
