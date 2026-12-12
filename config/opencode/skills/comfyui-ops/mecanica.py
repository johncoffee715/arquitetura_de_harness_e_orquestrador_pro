"""mecanica.py — validação de output da skill comfyui-ops."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ComfyOpsAcao(BaseModel):
    tipo: Literal["install", "update", "snapshot", "rollback", "storage_split", "placement", "refresh_defs", "boot_mode"]
    alvo: str
    detalhe: str = ""
    ok: bool = True


class ComfyOpsResultado(BaseModel):
    objetivo: str
    canal: Literal["desktop-stable", "desktop-github", "portable", "cloud", "harness-local"]
    gpu_alvo: str = Field("", description="ex.: nvidia-rtx / amd-gfx906 / intel-cpu")
    acoes: list[ComfyOpsAcao]
    modelos_movidos_com_servidor_ligado: bool = Field(
        False, description="deve ser sempre False — mover peso com server no ar = SIGBUS"
    )
    exit_status: Literal["ok", "failed", "blocked"]
    motivo: str = ""


SCHEMA_JSON = ComfyOpsResultado.model_json_schema()
