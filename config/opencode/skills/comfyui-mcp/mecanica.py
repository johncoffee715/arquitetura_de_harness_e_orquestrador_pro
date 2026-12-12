"""mecanica.py — validação de output estrito da skill comfyui-mcp.

Todo resultado de uma sessão ComfyUI-MCP é um plano/relatório tipado:
comando interpretado, ações efetuadas com evidência, e artefato final em output/.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ComfyMcpAcao(BaseModel):
    tipo: Literal["install_dep", "workflow_gen", "iterate", "run", "close", "pipeline"]
    alvo: str = Field(..., description="modelo/workflow/pasta tocada")
    evidencia: str = Field(..., description="path:linha ou saída verificável")
    ok: bool = True


class ComfyMcpResultado(BaseModel):
    pedido: str
    acoes: list[ComfyMcpAcao]
    artefatos_em_output: list[str] = Field(
        default_factory=list, description="paths relativos em ComfyUI/output/"
    )
    edicoes_fora_do_pedido: list[str] = Field(
        default_factory=list, description="qualquer edição não solicitada — deve ser vazio"
    )
    exit_status: Literal["ok", "failed", "blocked"]
    motivo: str = ""


SCHEMA_JSON = ComfyMcpResultado.model_json_schema()
