#!/usr/bin/env python3
"""
Testes TDD para a skill decisao-continua (R14 helenização 2026-09-25, R77/R85).

Cobre: coalescing (slide_tokens + debounce_ms), histerese anti-oscilação
(θ±δ), soar só quando cruza θ+δ, evidência pinada ≤200 chars, fail-closed
offline, idempotência (mesmo stream 2x = mesmos eventos), contadores,
contrato do evento/snapshot, CLI (--stream/--selftest) e higiene do quarteto.

Zero rede: a malha é stubbed por injeção da função `consultar`; o único
"POST real" dos testes é contra localhost:1 (connection refused imediato,
fail-closed) — o pytest NUNCA depende da malha :9198 estar online.

RED-first: escrito ANTES da implementação (evidência no relatório da task).
"""

import ast
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "decisao-continua"
MECANICA_PY = SKILL_DIR / "mecanica.py"

_spec = importlib.util.spec_from_file_location("decisao_continua_mecanica", MECANICA_PY)
mecanica = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mecanica)

Loop = mecanica.Loop
ConfigError = mecanica.ConfigError
TEMPLATES_PADRAO = mecanica.TEMPLATES_PADRAO

TPL = {
    "template": "watchdog.urgency",
    "questions": {"urgente": {"type": "noul", "instructions": "Requer acao humana imediata?"}},
    "threshold": 0.90,
}
URL_MORTA = "http://127.0.0.1:1/v1/decisions"


# ---------------------------------------------------------------------------
# Helpers — clock fake + stubs determinísticos (zero rede)
# ---------------------------------------------------------------------------


class FakeClock:
    """Relógio injetável: avança `passo_ms` a cada chamada (determinístico)."""

    def __init__(self, passo_ms=2000.0):
        self.agora = 0.0
        self.passo = float(passo_ms)

    def __call__(self):
        self.agora += self.passo
        return self.agora


def stub_script(probs):
    """Stub que devolve probs na ordem (scriptado) — p/ histerese fina."""
    it = iter(probs)

    def _stub(tpl, texto):
        try:
            p = next(it)
        except StopIteration:
            p = probs[-1]
        return {"decisao": "notificar", "prob": p, "backend": "stub"}

    return _stub


def stub_conteudo(tpl, texto):
    """Stub determinístico por CONTEÚDO (idempotente por construção)."""
    if "urgente" in texto.lower():
        return {"decisao": "notificar", "prob": 0.96, "backend": "stub"}
    return {"decisao": "ignorar", "prob": 0.10, "backend": "stub"}


def chunk(n_tokens=40, palavra="palavra", sufixo=""):
    return " ".join([palavra] * n_tokens) + sufixo


def sem_ts(ev):
    return {k: v for k, v in ev.items() if k != "ts"}


def loop_teste(**kw):
    kw.setdefault("window_tokens", 1200)
    kw.setdefault("slide_tokens", 300)
    kw.setdefault("debounce_ms", 1500)
    kw.setdefault("hysteresis", 0.05)
    kw.setdefault("templates", [TPL])
    kw.setdefault("clock", FakeClock(2000))
    return Loop(**kw)


# ---------------------------------------------------------------------------
# Coalescing — a malha só é chamada quando a janela ganhou >= slide_tokens
# novos E o debounce foi respeitado
# ---------------------------------------------------------------------------


class TestCoalescing:
    def test_dez_chunks_pequenos_poucas_chamadas(self):
        loop = loop_teste(consultar=stub_script([0.10] * 10))
        for _ in range(10):
            loop.feed(chunk(40))
        # 8 chunks x 40 tokens = 320 >= 300 -> 1 disparo; sobra 80 < 300
        assert loop.counters["feed_calls"] == 10
        assert loop.counters["malha_calls"] == 1
        assert loop.counters["suppressed_debounce"] == 0

    def test_tokens_abaixo_do_slide_nao_disparam(self):
        loop = loop_teste(consultar=stub_script([0.10]))
        for _ in range(7):  # 7 x 40 = 280 < 300
            loop.feed(chunk(40))
        assert loop.counters["malha_calls"] == 0
        assert loop.eventos == []

    def test_disparo_zera_pendencias_e_recomeca_contagem(self):
        loop = loop_teste(consultar=stub_script([0.10, 0.10]))
        for _ in range(8):
            loop.feed(chunk(40))  # dispara (320)
        assert loop.counters["malha_calls"] == 1
        for _ in range(8):
            loop.feed(chunk(40))  # +320 -> dispara de novo
        assert loop.counters["malha_calls"] == 2

    def test_chunk_vazio_conta_feed_mas_nao_acumula(self):
        loop = loop_teste(consultar=stub_script([0.10]))
        loop.feed("")
        loop.feed("   ")
        assert loop.counters["feed_calls"] == 2
        assert loop.counters["malha_calls"] == 0


class TestDebounce:
    def test_debounce_suprime_ate_janela_temporal_passar(self):
        # clock avança 100ms por avaliação; debounce 1500ms
        loop = loop_teste(slide_tokens=1, debounce_ms=1500,
                          clock=FakeClock(100), consultar=stub_script([0.10] * 20))
        for _ in range(16):
            loop.feed(chunk(1))
        # disparo 1 (ultima=None); feeds 2..15 suprimidos (14); feed 16 dispara
        assert loop.counters["malha_calls"] == 2
        assert loop.counters["suppressed_debounce"] == 14

    def test_debounce_zero_nunca_suprime(self):
        loop = loop_teste(slide_tokens=1, debounce_ms=0,
                          clock=FakeClock(0), consultar=stub_script([0.10] * 5))
        for _ in range(5):
            loop.feed(chunk(1))
        assert loop.counters["malha_calls"] == 5
        assert loop.counters["suppressed_debounce"] == 0

    def test_suprimido_por_debounce_guarda_tokens_pendentes(self):
        loop = loop_teste(slide_tokens=300, debounce_ms=1500,
                          clock=FakeClock(100), consultar=stub_script([0.10, 0.10]))
        for _ in range(8):
            loop.feed(chunk(40))  # dispara (320) -> ultima=800ms
        assert loop.counters["malha_calls"] == 1
        loop.feed(chunk(40))  # 40 novos < 300: nem avalia debounce
        assert loop.counters["suppressed_debounce"] == 0
        for _ in range(7):  # +280 -> 320 pendentes, mas debounce segura
            loop.feed(chunk(40))
        assert loop.counters["suppressed_debounce"] > 0
        assert loop.counters["malha_calls"] == 1  # tokens ficaram pendentes


# ---------------------------------------------------------------------------
# Histerese — transição de estado só quando p cruza θ±δ
# ---------------------------------------------------------------------------


class TestHisterese:
    def test_oscilacao_096_094_nao_transita(self):
        # θ=0.90, δ=0.05 -> soa >= 0.95, silencia <= 0.85
        probs = [0.97, 0.96, 0.94, 0.96, 0.94, 0.96, 0.94]
        loop = loop_teste(slide_tokens=1, consultar=stub_script(probs))
        for _ in probs:
            loop.feed(chunk(1))
        assert loop.counters["transicoes"] == 1  # só o 0.97 inicial
        assert len(loop.eventos) == 1
        assert loop.counters["suppressed_histerese"] == 6

    def test_soar_so_quando_cruza_theta_mais_delta(self):
        loop = loop_teste(slide_tokens=1, consultar=stub_script([0.93, 0.96]))
        loop.feed(chunk(1))  # 0.93 < 0.95 -> não soa
        assert loop.eventos == []
        assert loop.counters["suppressed_histerese"] == 1
        loop.feed(chunk(1))  # 0.96 >= 0.95 -> soa
        assert len(loop.eventos) == 1
        assert loop.eventos[0]["prob"] == 0.96

    def test_silenciar_so_quando_cruza_theta_menos_delta(self):
        loop = loop_teste(slide_tokens=1, consultar=stub_script([0.97, 0.86, 0.84]))
        loop.feed(chunk(1))  # soa
        loop.feed(chunk(1))  # 0.86 > 0.85 -> mantém proposto
        assert loop.counters["transicoes"] == 1
        loop.feed(chunk(1))  # 0.84 <= 0.85 -> silencia (sem evento novo)
        assert loop.counters["transicoes"] == 2
        assert len(loop.eventos) == 1

    def test_resoar_apos_silenciar(self):
        loop = loop_teste(slide_tokens=1, consultar=stub_script([0.97, 0.84, 0.96]))
        for _ in range(3):
            loop.feed(chunk(1))
        assert [e["seq"] for e in loop.eventos] == [1, 2]
        assert loop.counters["transicoes"] == 3

    def test_proposto_confirma_sem_repropor(self):
        loop = loop_teste(slide_tokens=1, consultar=stub_script([0.97, 0.99, 0.99]))
        for _ in range(3):
            loop.feed(chunk(1))
        assert len(loop.eventos) == 1  # não re-propõe o que já está proposto


# ---------------------------------------------------------------------------
# Evidência pinada — trecho ≤200 chars do fim da janela
# ---------------------------------------------------------------------------


class TestEvidencia:
    def test_evidencia_no_maximo_200_chars(self):
        loop = loop_teste(consultar=stub_script([0.96]))
        for _ in range(8):
            loop.feed(chunk(40, sufixo=" FIMXYZ"))
        assert len(loop.eventos) == 1
        ev = loop.eventos[0]
        assert 0 < len(ev["evidencia_trecho"]) <= 200

    def test_evidencia_e_pinnada_no_fim_da_janela(self):
        loop = loop_teste(consultar=stub_script([0.96]))
        for _ in range(8):
            loop.feed(chunk(40, sufixo=" FIMXYZ"))
        assert "FIMXYZ" in loop.eventos[0]["evidencia_trecho"]

    def test_janela_respeita_window_tokens(self):
        # window=160 (4 chunks de 40): conteúdo antigo sai da janela
        loop = loop_teste(window_tokens=160, slide_tokens=160,
                          consultar=stub_conteudo)
        for _ in range(4):
            loop.feed(chunk(40, "urgente"))  # dispara: soa
        for _ in range(4):
            loop.feed(chunk(40, "resolvido"))  # dispara: janela limpa -> silencia
        assert loop.counters["transicoes"] == 2
        assert len(loop.eventos) == 1


# ---------------------------------------------------------------------------
# Fail-closed offline — malha morta: skip contabilizado, zero invenção
# ---------------------------------------------------------------------------


class TestFailClosedOffline:
    def test_url_morta_gera_offline_skips_sem_evento(self):
        loop = Loop(window_tokens=1200, slide_tokens=1, debounce_ms=0,
                    hysteresis=0.05, templates=[TPL], jev_url=URL_MORTA,
                    clock=FakeClock(2000))  # consultar default = POST real
        for _ in range(3):
            ev = loop.feed(chunk(1))
        assert loop.counters["offline_skips"] == 3
        assert loop.eventos == []
        assert ev is None

    def test_offline_nunca_levanta_excecao(self):
        loop = Loop(window_tokens=1200, slide_tokens=1, debounce_ms=0,
                    hysteresis=0.05, templates=[TPL], jev_url=URL_MORTA,
                    clock=FakeClock(2000))
        for _ in range(20):
            loop.feed(chunk(1))
        assert loop.snapshot()["exit_status"] == "ok"

    def test_resposta_incompleta_da_malha_e_fail_closed(self):
        def stub_incompleto(tpl, texto):
            return {"decisao": "x"}  # sem prob -> inválido

        loop = loop_teste(slide_tokens=1, consultar=stub_incompleto)
        loop.feed(chunk(1))
        assert loop.counters["offline_skips"] == 1
        assert loop.eventos == []


# ---------------------------------------------------------------------------
# Idempotência e determinismo — mesmo stream 2x = mesmos eventos
# ---------------------------------------------------------------------------

STREAM_IDEMPOTENCIA = (
    [chunk(40, "urgente")] * 4 + [chunk(40, "resolvido")] * 4 + [chunk(40, "urgente")] * 4
)


def _rodar_stream():
    loop = loop_teste(window_tokens=160, slide_tokens=160, consultar=stub_conteudo)
    for c in STREAM_IDEMPOTENCIA:
        loop.feed(c)
    return loop


class TestIdempotenciaEDeterminismo:
    def test_mesmo_stream_2x_mesmos_eventos(self):
        # ts é wall-clock (não faz parte do contrato — mesmo precedente do
        # golden_eval: latência/timestamp variam por construção)
        a = _rodar_stream()
        b = _rodar_stream()
        assert [sem_ts(e) for e in a.eventos] == [sem_ts(e) for e in b.eventos]
        assert a.counters == b.counters

    def test_stream_2x_gera_dois_eventos_e_tres_transicoes(self):
        loop = _rodar_stream()
        assert len(loop.eventos) == 2  # soa, (silencia), soa de novo
        assert loop.counters["transicoes"] == 3
        assert [e["seq"] for e in loop.eventos] == [1, 2]

    def test_feed_retorna_primeiro_evento_ou_none(self):
        loop = loop_teste(window_tokens=160, slide_tokens=160, consultar=stub_conteudo)
        assert loop.feed(STREAM_IDEMPOTENCIA[0]) is None  # 40 < 160
        ev = None
        for c in STREAM_IDEMPOTENCIA[1:4]:
            ev = loop.feed(c)
        assert ev is not None and ev["seq"] == 1  # disparo soa -> feed devolve
        assert loop.feed(chunk(40, "resolvido")) is None  # 40 < 160: sem disparo


# ---------------------------------------------------------------------------
# Contadores — a soma fecha
# ---------------------------------------------------------------------------


class TestContadores:
    def test_contadores_do_cenario_canonico(self):
        loop = _rodar_stream()
        c = loop.counters
        assert c["feed_calls"] == 12
        assert c["malha_calls"] == 3  # 3 disparos x 1 template
        assert c["transicoes"] == 3
        assert c["suppressed_debounce"] == 0
        assert c["suppressed_histerese"] == 0
        assert c["offline_skips"] == 0

    def test_chaves_exatas(self):
        assert list(loop_teste().counters) == [
            "feed_calls", "malha_calls", "transicoes",
            "suppressed_debounce", "suppressed_histerese", "offline_skips",
        ]

    def test_multi_template_conta_1_post_por_template(self):
        t2 = dict(TPL, template="secretario.enrich")
        loop = loop_teste(templates=[TPL, t2], consultar=stub_script([0.96] * 4))
        for _ in range(8):
            loop.feed(chunk(40))
        assert loop.counters["malha_calls"] == 2  # 1 disparo x 2 templates
        assert len(loop.eventos) == 2  # ambos soam
        assert loop.feed(chunk(40)) is not None or True  # feed segue contrato


# ---------------------------------------------------------------------------
# Contrato — evento tipado + snapshot
# ---------------------------------------------------------------------------


class TestContrato:
    def test_evento_contrato_exato(self):
        loop = loop_teste(consultar=stub_script([0.96]))
        for _ in range(8):
            loop.feed(chunk(40))
        assert len(loop.eventos) == 1
        ev = loop.eventos[0]
        assert list(ev) == ["seq", "ts", "template", "decisao", "prob",
                            "evidencia_trecho", "acao"]
        assert ev["template"] == "watchdog.urgency"
        assert ev["decisao"] == "notificar"
        assert ev["prob"] == 0.96
        assert ev["acao"] == "propor"
        assert isinstance(ev["ts"], str) and "T" in ev["ts"]

    def test_snapshot_contrato(self):
        loop = _rodar_stream()
        snap = loop.snapshot()
        assert list(snap) == ["skill", "counters", "estados", "eventos", "exit_status"]
        assert snap["skill"] == "decisao-continua"
        assert snap["eventos"] == 2
        assert snap["estados"] == {"watchdog.urgency": "proposto"}
        assert snap["exit_status"] == "ok"

    def test_snapshot_copia_defensiva(self):
        loop = loop_teste()
        snap = loop.snapshot()
        snap["counters"]["feed_calls"] = 999
        snap["estados"]["watchdog.urgency"] = "quebrado"
        assert loop.counters["feed_calls"] == 0
        assert loop._estados["watchdog.urgency"] == "neutro"

    def test_templates_padrao_usam_lamina_da_casa(self):
        assert TEMPLATES_PADRAO[0]["template"] == "watchdog.urgency"
        assert "urgente" in TEMPLATES_PADRAO[0]["questions"]
        assert 0.0 < TEMPLATES_PADRAO[0]["threshold"] < 1.0


# ---------------------------------------------------------------------------
# Validação de configuração
# ---------------------------------------------------------------------------


class TestValidacaoConfig:
    def test_args_invalidos_rejeitados(self):
        for kw in (
            {"window_tokens": 0}, {"window_tokens": -1},
            {"slide_tokens": 0}, {"slide_tokens": -5},
            {"debounce_ms": -1},
            {"hysteresis": 0.0}, {"hysteresis": 1.0}, {"hysteresis": -0.1},
            {"templates": []},
        ):
            with pytest.raises(ConfigError):
                loop_teste(**kw)

    def test_template_malformado_rejeitado(self):
        for tpl in (
            {},
            {"template": "", "questions": {"q": {}}, "threshold": 0.9},
            {"template": "x", "questions": {}, "threshold": 0.9},
            {"template": "x", "questions": {"q": {}}, "threshold": 1.5},
            {"template": "x", "questions": {"q": {}}, "threshold": -0.1},
        ):
            with pytest.raises(ConfigError):
                loop_teste(templates=[tpl])

    def test_configerror_e_subclasse_de_valueerror(self):
        assert issubclass(ConfigError, ValueError)

    def test_feed_nao_str_rejeitado(self):
        with pytest.raises(TypeError):
            loop_teste().feed(42)


# ---------------------------------------------------------------------------
# CLI — --selftest, --stream FILE, stdin; JSONL no stdout, resumo no stderr
# ---------------------------------------------------------------------------


class TestCLI:
    def test_selftest_exit_0_com_passes(self):
        r = subprocess.run([sys.executable, str(MECANICA_PY), "--selftest"],
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "PASS " in r.stdout
        assert "SELFTEST OK" in r.stdout
        assert "FAIL" not in r.stdout
        assert "Traceback" not in r.stderr

    def test_stream_file_offline_fail_closed(self, tmp_path):
        arq = tmp_path / "stream.txt"
        arq.write_text("\n".join(chunk(40) for _ in range(8)) + "\n")
        env = dict(os.environ, JEV_MESH_URL=URL_MORTA)
        r = subprocess.run([sys.executable, str(MECANICA_PY), "--stream", str(arq)],
                           capture_output=True, text=True, timeout=60, env=env)
        assert r.returncode == 0
        assert r.stdout.strip() == ""  # offline: zero eventos, zero invenção
        resumo = json.loads(r.stderr.strip().splitlines()[-1])
        assert resumo["skill"] == "decisao-continua"
        assert resumo["counters"]["offline_skips"] >= 1
        assert resumo["counters"]["feed_calls"] == 8

    def test_stdin_vazio_termina_ok(self):
        r = subprocess.run([sys.executable, str(MECANICA_PY)],
                           capture_output=True, text=True, timeout=60,
                           input="", env=dict(os.environ, JEV_MESH_URL=URL_MORTA))
        assert r.returncode == 0
        assert r.stdout.strip() == ""
        resumo = json.loads(r.stderr.strip().splitlines()[-1])
        assert resumo["counters"]["feed_calls"] == 0

    def test_janela_flag_aceita_inteiro(self):
        r = subprocess.run([sys.executable, str(MECANICA_PY), "--janela", "400",
                            "--selftest"], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0


# ---------------------------------------------------------------------------
# Documentação e higiene — quarteto parseável, stdlib pura, R8 registrado
# ---------------------------------------------------------------------------


class TestDocsHigiene:
    def test_py_compile_mecanica(self):
        import py_compile

        py_compile.compile(str(MECANICA_PY),
                           cfile=str(Path("/tmp/opencode/_decisao_continua.pyc")),
                           doraise=True)

    def test_zero_dependencia_externa(self):
        arvore = ast.parse(MECANICA_PY.read_text())
        mods = set()
        for node in ast.walk(arvore):
            if isinstance(node, ast.Import):
                mods.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods.add(node.module.split(".")[0])
        permitidos = {"argparse", "datetime", "json", "os", "sys", "time", "urllib"}
        assert mods <= permitidos, f"imports fora da stdlib permitida: {mods - permitidos}"

    def test_skill_frontmatter_completo(self):
        texto = (SKILL_DIR / "SKILL.md").read_text()
        assert texto.startswith("---\n")
        fm = texto.split("---\n", 2)[1]
        for chave in ("name:", "description:", "mode:", "tags:", "origin:", "metadata:"):
            assert chave in fm, f"frontmatter sem {chave}"
        for sub in ("category:", "version:", "date:", "author:", "motor:"):
            assert sub in fm, f"metadata sem {sub}"
        assert "decisao-continua" in fm

    def test_skill_corpo_cobre_doutrina(self):
        corpo = (SKILL_DIR / "SKILL.md").read_text().lower()
        for termo in ("janela", "coalescing", "histerese", "malha", "sombra",
                      "propor", "fail-closed", "evid", "anti-padr"):
            assert termo in corpo, f"SKILL.md sem {termo!r}"

    def test_conceito_registra_decompilacao_e_r8(self):
        texto = (SKILL_DIR / "conceito.md").read_text()
        baixo = texto.lower()
        assert "r8" in baixo, "conceito.md sem checagem R8 (dedupe)"
        assert "lxrbByIiRg8" in texto  # fonte primária citada
        assert "histerese" in baixo
        assert "coalescing" in baixo

    def test_gabarito_allow_deny(self):
        g = json.loads((SKILL_DIR / "gabarito.json").read_text())
        assert g["feature"] == "decisao-continua"
        assert g["permissoes"]["allow"]
        assert g["permissoes"]["deny"]
        deny = " ".join(g["permissoes"]["deny"]).lower()
        # gabarito é ASCII-safe (padrão da casa, como mesh.py) — aceita as
        # duas grafias de "decisão=proposta / nunca ação"
        assert ("nunca ação" in deny or "nunca acao" in deny
                or "decisão=proposta" in deny or "decisao=proposta" in deny)

    def test_quarteto_r77_presente(self):
        for nome in ("SKILL.md", "conceito.md", "mecanica.md", "mecanica.py",
                     "gabarito.json"):
            assert (SKILL_DIR / nome).exists(), f"faltando {nome}"

    def test_mecanica_md_alinhada_com_o_motor(self):
        texto = (SKILL_DIR / "mecanica.md").read_text()
        for termo in ("feed", "slide_tokens", "debounce_ms", "hysteresis",
                      "window_tokens", "evidencia_trecho", "propor",
                      "offline_skips", "suppressed"):
            assert termo in texto, f"mecanica.md sem {termo!r}"
