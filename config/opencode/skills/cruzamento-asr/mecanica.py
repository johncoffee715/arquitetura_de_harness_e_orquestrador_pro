#!/usr/bin/env python3
"""mecanica.py — validação de saída estrita da skill cruzamento-asr (quarteto R85).

Modelo pydantic do relatório emitido por tooling/glossario.py. Constrained
decoding (R81/R82): o CLI valida TODO relatório aqui antes de imprimir —
relatório sem antes/depois, distância > 1 ou campo extra NÃO passa.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


class Substituicao(BaseModel):
    """Uma troca aplicada no texto — log obrigatório antes/depois.

    V1.3: op 'titulo' é a única que admite distancia até 3 — o casamento de
    proper noun do titles.tsv (ground truth do próprio vídeo, gm-vvHkFbjJf8A
    D7: 'C Dance'->Seedance é d=3, o ASR ouviu 'See dance'). As 3 ops
    clássicas continuam d<=1."""
    model_config = ConfigDict(extra="forbid")

    linha: int
    antes: str
    depois: str
    op: Literal["merge", "normaliza", "proximidade", "titulo"]
    distancia: int

    @field_validator("linha")
    @classmethod
    def _linha_ok(cls, v: int) -> int:
        if v < 1:
            raise ValueError("linha deve ser >= 1")
        return v

    @field_validator("distancia")
    @classmethod
    def _dist_ok(cls, v: int) -> int:
        if v not in (0, 1, 2, 3):
            raise ValueError("distancia deve ser 0, 1, 2 ou 3 (conservadorismo)")
        return v

    @model_validator(mode="after")
    def _dist_por_op(self) -> "Substituicao":
        if self.distancia == 2 and self.op != "titulo":
            raise ValueError(
                "distancia=2 só existe na op 'titulo' (titles.tsv d<=3); "
                "merge/normaliza/proximidade seguem d<=1")
        if self.distancia == 3 and self.op != "titulo":
            raise ValueError(
                "distancia=3 só existe na op 'titulo' (proper nouns do título)")
        if self.op == "titulo" and self.distancia == 0:
            raise ValueError("op 'titulo' com d=0 é case-only: não é troca")
        return self

    @field_validator("antes", "depois")
    @classmethod
    def _nao_vazio(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("antes/depois nao podem ser vazios")
        return v


class TermoNaoResolvido(BaseModel):
    """V1.3 — segmento SUSPEITO que ficou no corrigido (o corretor V1.2
    silenciava sobre garble não-casado e o downstream citava como fato —
    gm-Hhey8XwowEA Delta 3, R29 corroído na raiz). É lista de revisão p/
    claim_sem_evidencia, NÃO veredito de erro."""
    model_config = ConfigDict(extra="forbid")

    linha: int
    segmento: str
    motivo: Literal["quase_termo", "maiusculo_desconhecido",
                    "repetido_desconhecido"]
    ocorrencias: int
    alvo_sugerido: str  # "" quando não há sugestão técnica a d<=2

    @field_validator("linha")
    @classmethod
    def _linha_ok(cls, v: int) -> int:
        if v < 1:
            raise ValueError("linha deve ser >= 1")
        return v

    @field_validator("ocorrencias")
    @classmethod
    def _ocorr_ok(cls, v: int) -> int:
        if v < 1:
            raise ValueError("ocorrencias deve ser >= 1")
        return v

    @field_validator("segmento")
    @classmethod
    def _seg_ok(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("segmento nao pode ser vazio")
        return v


class Metricas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tokens_lidos: int
    substituicoes: int
    # G5 (fix 2026-09-30): nº de substituições cuja FONTE é palavra PT/EN
    # comum da blocklist — transparência pós-falsificação empírica (o claim
    # "blocklist nunca é fonte" caiu nos pares reais do granmestre-audit).
    # L3 (V3): blocklist bilingue — a métrica conta PT+EN (era cega para
    # function words EN: contava 6 das 15 regressões do gm-tV4VJpnXbPs).
    regressoes_estimadas: int
    termos: int
    linhas: int
    glossario_reconstruido: bool
    # L1/L4 (V3, language-gate): idioma dominante detectado do documento e o
    # modo de correção aplicado. 'inseguro' (curto/misto) cai no modo
    # 'pt' (PT-conservador); 'en' => ultra-conservador (só casamento exato).
    idioma_detectado: Literal["pt", "en", "inseguro"]
    modo: Literal["pt", "en"]

    @field_validator("regressoes_estimadas")
    @classmethod
    def _reg_ok(cls, v: int) -> int:
        if v < 0:
            raise ValueError("regressoes_estimadas deve ser >= 0")
        return v


class Relatorio(BaseModel):
    """Relatório estrito de uma correção — saída canônica da skill.

    V1.3: titulo_fonte (ligação arquivo↔titles.tsv, "" quando não há) e
    termo_nao_resolvido[] (saída tipada do detector)."""
    model_config = ConfigDict(extra="forbid")

    ferramenta: Literal["glossario"]
    arquivo: str
    titulo_fonte: str = ""
    substituicoes: list[Substituicao]
    termo_nao_resolvido: list[TermoNaoResolvido] = []
    metricas: Metricas

    @field_validator("substituicoes")
    @classmethod
    def _subs_ok(cls, v: list[Substituicao]) -> list[Substituicao]:
        for s in v:
            if s.antes.lower() == s.depois.lower():
                raise ValueError("substituicao sem troca real")
        return v
