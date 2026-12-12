#!/usr/bin/env python3
"""
Mecanica — nu-prefilter (FORJA #8)
R77 tríplice + R81 constrained decoding: modelo pydantic ESTREITO do veredito
de triagem pós-task. O hook (tooling/prefilter.py) valida a saída AQUI antes
de imprimir; schema.gbnf é a barreira física do mesmo contrato.
"""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError

MOTIVOS = (
    "resposta_vazia", "exit_status_ausente", "exit_status_ruim", "lixo_tipado",
    "json_invalido", "path_nao_existe", "claims_sem_path", "jev_sem_calibracao",
    "jev_aceito", "jev_reprovou", "jev_confianca_baixa", "offline_fail_closed",
    "entrada_invalida", "erro_interno",
)


class Veredito(BaseModel):
    model_config = ConfigDict(extra="forbid")
    veredito: Literal["aceito_leve", "suspeito"]
    motivo: Literal[MOTIVOS]  # type: ignore[valid-type]
    confidence: float = Field(ge=0.0, le=1.0)
    latency_ms: float = Field(ge=0.0)
    backend: str = Field(pattern=r"^(deterministico|offline|edgejev-neural|adapter-llm|[a-z0-9-]+)$")
    jev_url: Optional[str] = Field(default=None, pattern=r"^https?://[\w.\-:]+/v1/decisions$")
    exit_status: Literal["ok", "failed"]


def validate_output(data: dict) -> Veredito:
    """Valida dict cru; levanta ValidationError em qualquer desvio."""
    return Veredito.model_validate(data)


def validate_json_str(s: str) -> Veredito:
    return Veredito.model_validate_json(s)
