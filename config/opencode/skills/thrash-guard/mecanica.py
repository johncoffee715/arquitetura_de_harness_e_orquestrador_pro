#!/usr/bin/env python3
"""
Mecanica — thrash-guard (FORJA #4)
R77 tríplice + R81 constrained decoding: DecisionRecord pydantic estrito
(extra="forbid") espelhado byte-a-byte em schema.gbnf. Toda linha JSONL do
watcher é validada AQUI antes de tocar disco — linha causal sem validação
não existe (fail-closed).

Origem: forja própria (newsletter semanal proposta 4). Fundamento empírico:
cerebro com IA/aprendizados/2026-08-31-35b-swap-thrash.md (3× >1h perdidos).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

SKILL_DIR = Path(__file__).resolve().parent

# defaults embutidos — gabarito.json é a fonte da verdade; isto é fallback
_FALLBACK_DEFAULTS = {
    "profile": "audit",
    "poll_s": 15,
    "window_s": 240,
    "swap_rate_mb_s": 4.0,
    "mem_pct": 20.0,
    "tag_env": "THRASH_GUARD_TAG",
    "tag_value": "1",
    "log": "/tmp/opencode/thrash-guard.jsonl",
    "budget_s": 600.0,
    "max_runtime_s": 0,
    "lesson_ref": "cerebro com IA/aprendizados/2026-08-31-35b-swap-thrash.md",
}


def load_defaults() -> dict:
    """Defaults vêm do gabarito.json (contrato allow/deny) — single source."""
    try:
        data = json.loads((SKILL_DIR / "gabarito.json").read_text(encoding="utf-8"))
        return data["defaults"]
    except Exception:
        return dict(_FALLBACK_DEFAULTS)


class Evidence(BaseModel):
    """Os 3 sinais monitorados + limiares — a linha causal inteira."""
    model_config = ConfigDict(extra="forbid")

    swap_in_mb_s: float = Field(ge=0, description="taxa swap-in (pswpin) MB/s")
    swap_out_mb_s: float = Field(ge=0, description="taxa swap-out (pswpout) MB/s")
    swap_rate_mb_s: float = Field(ge=0, description="taxa combinada MB/s")
    threshold_swap_mb_s: float = Field(gt=0, description="limiar de swap intenso")
    footprint_mb: float = Field(ge=0, description="VmRSS+VmSwap do alvo em MB")
    mem_pct: float = Field(ge=0, le=100, description="%mem do processo-alvo")
    threshold_mem_pct: float = Field(ge=0, le=100, description="limiar de %mem")
    thrash_started_vt: Optional[float] = Field(default=None, description="vt do início do swap intenso")
    thrash_duration_s: Optional[float] = Field(default=None, description="tempo desde o início do swap intenso")
    window_s: float = Field(gt=0, description="janela de sustentação exigida")


class DecisionRecord(BaseModel):
    """Linha JSONL causal do watcher — espelho exato de schema.gbnf."""
    model_config = ConfigDict(extra="forbid")

    ts: str = Field(description="wall-clock ISO da decisão")
    vt: float = Field(description="relógio de monitoração (epoch real ou virtual do replay)")
    event: Literal[
        "started", "obs", "thrash_start", "thrash_relief",
        "would_abort_audit", "refused_no_tag", "abort_execute",
        "target_exit", "max_runtime", "no_target", "invalid_target",
    ]
    profile: Literal["audit", "execute"]
    pid: Optional[int] = Field(default=None, ge=1)
    tag_env: str
    tag_verified: Optional[bool] = None
    reason: str
    evidence: Optional[Evidence] = None
    budget_s: float = Field(gt=0, description="orçamento newsletter: 600s")
    lesson_ref: str = Field(description="proveniência empírica da decisão")
    action: Literal["none", "SIGTERM"]


def validate_record(data: dict) -> DecisionRecord:
    return DecisionRecord.model_validate(data)


def validate_jsonl_line(line: str) -> DecisionRecord:
    return DecisionRecord.model_validate_json(line)
