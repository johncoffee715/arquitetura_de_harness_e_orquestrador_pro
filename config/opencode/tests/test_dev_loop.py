#!/usr/bin/env python3
"""
Testes TDD para a skill dev-loop (R77/R28/R85).

Cobre: topologia N1/N2/N3, counters, estado, escalonamento (N1->N2->N3),
parsing JSON (gabarito) e GBNF (mini-parser + matcher reais), sem hang,
zero dependência externa.

RED-first: escrito ANTES da implementação (evidência no relatório da task).
"""

import ast
import importlib.util
import inspect
import json
import subprocess
import sys
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "dev-loop"
MECANICA_PY = SKILL_DIR / "mecanica.py"

_spec = importlib.util.spec_from_file_location("dev_loop_mecanica", MECANICA_PY)
mecanica = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mecanica)

DevLoop = mecanica.DevLoop
DevLoopError = mecanica.DevLoopError
InvalidTransitionError = mecanica.InvalidTransitionError
SpecError = mecanica.SpecError
TaskDecompositionError = mecanica.TaskDecompositionError
LoopLimitError = mecanica.LoopLimitError
LEVELS = mecanica.LEVELS
TRANSITIONS = mecanica.TRANSITIONS

SPEC_PADRAO = "Feature de teste com aceite claro."
TASKS_PADRAO = ["task 1", "task 2", "task 3"]


def _ciclo_tdd(loop):
    loop.red()
    loop.green()
    loop.refactor()
    loop.commit()


def _setup_n2(loop, spec=SPEC_PADRAO, tasks=TASKS_PADRAO):
    loop.setup(spec, tasks)


# ---------------------------------------------------------------------------
# Topologia
# ---------------------------------------------------------------------------


class TestTopologia:
    def test_transicoes_cobrem_todos_os_estados(self):
        for level, states in LEVELS.items():
            assert set(TRANSITIONS[level]) == set(states)
            for origem, destinos in TRANSITIONS[level].items():
                for destino in destinos:
                    assert destino in states

    def test_estados_terminais_sem_saida(self):
        for level in TRANSITIONS:
            for estado, destinos in TRANSITIONS[level].items():
                if estado in ("done", "resolved", "abandoned"):
                    assert destinos == ()

    def test_todos_estados_alcancaveis(self):
        entradas = {1: "think", 2: "setup", 3: "human"}
        for level, entrada in entradas.items():
            vistos, fila = {entrada}, [entrada]
            while fila:
                atual = fila.pop()
                for destino in TRANSITIONS[level][atual]:
                    if destino not in vistos:
                        vistos.add(destino)
                        fila.append(destino)
            assert vistos == set(LEVELS[level])

    def test_transicao_invalida_rejeitada(self):
        loop = DevLoop("feature-x")
        with pytest.raises(InvalidTransitionError):
            loop.green()  # green é evento de N2; loop está em N1/think

    def test_evento_de_nivel_errado_rejeitado(self):
        loop = DevLoop("feature-x", level=2)
        with pytest.raises(InvalidTransitionError):
            loop.think("hipótese")  # think é evento de N1

    def test_evento_apos_terminal_rejeitado(self):
        loop = DevLoop("feature-x")
        loop.think("h")
        loop.act()
        loop.observe(True)
        with pytest.raises(InvalidTransitionError):
            loop.think("de novo?")

    def test_api_publica_exata_sem_codigo_morto(self):
        publicos = {
            nome
            for nome, membro in inspect.getmembers(DevLoop, inspect.isfunction)
            if not nome.startswith("_")
        }
        exercitados = {
            "think", "act", "observe", "setup", "red", "green", "refactor",
            "commit", "verify", "spec_changed", "flag_uncertainty", "rollback",
            "human_resolve", "human_abandon", "snapshot", "to_json",
        }
        assert publicos == exercitados


# ---------------------------------------------------------------------------
# N1 — ReAct
# ---------------------------------------------------------------------------


class TestN1ReAct:
    def test_caminho_feliz_termina_done(self):
        loop = DevLoop("feature-x")
        loop.think("hipótese: ajuste pontual")
        assert loop.state == "act"
        loop.act(files=1)
        assert loop.state == "observe"
        loop.observe(True)
        assert loop.level == 1
        assert loop.state == "done"
        assert loop.status == "done"
        snap = loop.snapshot()
        assert snap["exit_status"] == "ok"
        assert snap["counters"]["steps"] == 3

    def test_falha_volta_para_think_e_conta(self):
        loop = DevLoop("feature-x")
        loop.think("h1")
        loop.act()
        loop.observe(False)
        assert loop.state == "think"
        assert loop.snapshot()["counters"]["consecutive_failures"] == 1
        loop.think("h2")
        loop.act()
        loop.observe(False)
        assert loop.snapshot()["counters"]["consecutive_failures"] == 2

    def test_tres_falhas_consecutivas_escalam_para_n2(self):
        loop = DevLoop("feature-x")
        for i in range(3):
            loop.think(f"h{i}")
            loop.act()
            loop.observe(False)
        assert loop.level == 2
        assert loop.state == "setup"
        esc = loop.snapshot()["escalations"]
        assert len(esc) == 1
        assert esc[0] == {"from": 1, "to": 2, "reason": "3-falhas-consecutivas", "step": 9}

    def test_sucesso_zera_falhas_consecutivas(self):
        loop = DevLoop("feature-x")
        loop.think("h")
        loop.act()
        loop.observe(False)
        loop.think("h")
        loop.act()
        loop.observe(True)
        assert loop.snapshot()["counters"]["consecutive_failures"] == 0
        assert loop.state == "done"

    def test_task_cresceu_acima_de_3_arquivos_escala(self):
        loop = DevLoop("feature-x")
        loop.think("h")
        loop.act(files=2)
        loop.observe(False)
        loop.think("h")
        loop.act(files=2)  # total 4 > 3
        assert loop.level == 2
        assert loop.state == "setup"
        assert loop.snapshot()["escalations"][0]["reason"] == "task-cresceu-acima-de-3-arquivos"

    def test_sem_hipotese_clara_escala(self):
        loop = DevLoop("feature-x")
        loop.think("   ")
        assert loop.level == 2
        assert loop.snapshot()["escalations"][0]["reason"] == "sem-hipotese-clara"

    def test_files_negativo_rejeitado(self):
        loop = DevLoop("feature-x")
        loop.think("h")
        with pytest.raises(ValueError):
            loop.act(files=-1)


# ---------------------------------------------------------------------------
# N2 — Mini Loop (spec-driven TDD)
# ---------------------------------------------------------------------------


class TestN2MiniLoop:
    def test_setup_valida_e_entra_no_tdd(self):
        loop = DevLoop("feature-x", level=2)
        _setup_n2(loop)
        assert loop.state == "red"
        assert loop.snapshot()["counters"]["tasks_total"] == 3
        assert loop.snapshot()["counters"]["task_index"] == 0

    def test_ciclo_tdd_completo_termina_done(self):
        loop = DevLoop("feature-x", level=2)
        _setup_n2(loop)
        for _ in range(3):
            _ciclo_tdd(loop)
        assert loop.state == "verify"
        loop.verify(True)
        assert loop.state == "done"
        assert loop.status == "done"
        assert loop.snapshot()["exit_status"] == "ok"

    def test_commit_avanca_task_index(self):
        loop = DevLoop("feature-x", level=2)
        _setup_n2(loop)
        _ciclo_tdd(loop)
        assert loop.snapshot()["counters"]["task_index"] == 1
        assert loop.state == "red"
        _ciclo_tdd(loop)
        _ciclo_tdd(loop)
        assert loop.state == "verify"

    def test_verify_falho_reinicia_ciclo(self):
        loop = DevLoop("feature-x", level=2)
        _setup_n2(loop)
        for _ in range(3):
            _ciclo_tdd(loop)
        loop.verify(False)
        snap = loop.snapshot()
        assert snap["counters"]["tdd_cycles"] == 1
        assert snap["counters"]["task_index"] == 0
        assert loop.state == "red"

    def test_dois_ciclos_tdd_sem_completar_escalam_para_n3(self):
        loop = DevLoop("feature-x", level=2)
        _setup_n2(loop)
        for _ in range(2):
            for _ in range(3):
                _ciclo_tdd(loop)
            loop.verify(False)
        assert loop.level == 3
        assert loop.state == "human"
        esc = loop.snapshot()["escalations"]
        assert esc[-1]["reason"] == "2-ciclos-tdd-sem-completar"
        assert esc[-1]["from"] == 2 and esc[-1]["to"] == 3

    def test_spec_mudou_escala_para_n3(self):
        loop = DevLoop("feature-x", level=2)
        _setup_n2(loop)
        loop.red()
        loop.spec_changed()
        assert loop.level == 3
        assert loop.snapshot()["escalations"][0]["reason"] == "spec-mudou"

    def test_incerteza_arquitetural_escala_para_n3(self):
        loop = DevLoop("feature-x", level=2)
        _setup_n2(loop)
        loop.flag_uncertainty()
        assert loop.level == 3
        assert loop.snapshot()["escalations"][0]["reason"] == "incerteza-arquitetural"

    def test_rollback_em_n2_escala_para_n3(self):
        loop = DevLoop("feature-x", level=2)
        _setup_n2(loop)
        loop.rollback()
        assert loop.level == 3
        assert loop.snapshot()["escalations"][0]["reason"] == "rollback"

    def test_setup_spec_vazia_rejeitada(self):
        loop = DevLoop("feature-x", level=2)
        with pytest.raises(SpecError):
            loop.setup("   ", TASKS_PADRAO)

    def test_setup_spec_mais_de_3_sentencas_rejeitada(self):
        loop = DevLoop("feature-x", level=2)
        with pytest.raises(SpecError):
            loop.setup("Uma. Duas. Três. Quatro.", TASKS_PADRAO)

    def test_setup_menos_de_3_tasks_rejeitada(self):
        loop = DevLoop("feature-x", level=2)
        with pytest.raises(TaskDecompositionError):
            loop.setup(SPEC_PADRAO, ["só uma", "duas"])

    def test_setup_mais_de_5_tasks_rejeitada(self):
        loop = DevLoop("feature-x", level=2)
        with pytest.raises(TaskDecompositionError):
            loop.setup(SPEC_PADRAO, [f"task {i}" for i in range(6)])

    def test_setup_task_vazia_rejeitada(self):
        loop = DevLoop("feature-x", level=2)
        with pytest.raises(TaskDecompositionError):
            loop.setup(SPEC_PADRAO, ["task 1", "  ", "task 3"])


# ---------------------------------------------------------------------------
# N3 — Human Loop
# ---------------------------------------------------------------------------


class TestN3Human:
    def test_human_resolve_termina_ok(self):
        loop = DevLoop("feature-x", level=3)
        assert loop.state == "human"
        loop.human_resolve()
        assert loop.state == "resolved"
        assert loop.status == "done"
        assert loop.snapshot()["exit_status"] == "ok"

    def test_human_abandon_termina_failed(self):
        loop = DevLoop("feature-x", level=3)
        loop.human_abandon()
        assert loop.state == "abandoned"
        assert loop.status == "done"
        snap = loop.snapshot()
        assert snap["exit_status"] == "failed"

    def test_n3_eh_terminal(self):
        loop = DevLoop("feature-x", level=3)
        loop.human_resolve()
        with pytest.raises(InvalidTransitionError):
            loop.human_abandon()

    def test_rollback_em_n3_rejeitado(self):
        loop = DevLoop("feature-x", level=3)
        with pytest.raises(InvalidTransitionError):
            loop.rollback()


# ---------------------------------------------------------------------------
# Escalonamento — jornada completa N1 -> N2 -> N3
# ---------------------------------------------------------------------------


class TestEscalonamento:
    def test_jornada_completa_n1_n2_n3(self):
        loop = DevLoop("run-w2-feature")
        # N1: 3 falhas -> N2
        for i in range(3):
            loop.think(f"h{i}")
            loop.act()
            loop.observe(False)
        assert loop.level == 2
        # N2: 2 ciclos TDD sem completar -> N3
        _setup_n2(loop)
        for _ in range(2):
            for _ in range(3):
                _ciclo_tdd(loop)
            loop.verify(False)
        assert loop.level == 3
        # N3: humano decide
        loop.human_resolve()
        snap = loop.snapshot()
        assert snap["state"] == "resolved"
        assert [e["reason"] for e in snap["escalations"]] == [
            "3-falhas-consecutivas",
            "2-ciclos-tdd-sem-completar",
        ]
        assert [(e["from"], e["to"]) for e in snap["escalations"]] == [(1, 2), (2, 3)]

    def test_nivel_nunca_diminui(self):
        loop = DevLoop("feature-x")
        loop.think("")
        assert loop.level == 2
        with pytest.raises(InvalidTransitionError):
            loop.think("voltar a N1?")  # eventos N1 são inválidos em N2

    def test_todos_reasons_produzidos_estao_no_gabarito(self):
        g = json.loads((SKILL_DIR / "gabarito.json").read_text())
        canonicos = set(g["escalonamento"]["reasons"])
        produzidos = set()

        def reasons_de(loop):
            return {e["reason"] for e in loop.snapshot()["escalations"]}

        loop = DevLoop("a")
        loop.think("")
        produzidos |= reasons_de(loop)

        loop = DevLoop("b")
        for i in range(3):
            loop.think("h")
            loop.act()
            loop.observe(False)
        produzidos |= reasons_de(loop)

        loop = DevLoop("c")
        loop.think("h")
        loop.act(files=2)
        loop.observe(False)
        loop.think("h")
        loop.act(files=2)
        produzidos |= reasons_de(loop)

        loop = DevLoop("d")
        loop.think("h")
        loop.rollback()
        produzidos |= reasons_de(loop)

        loop = DevLoop("e", level=2)
        _setup_n2(loop)
        loop.spec_changed()
        produzidos |= reasons_de(loop)

        loop = DevLoop("f", level=2)
        _setup_n2(loop)
        loop.flag_uncertainty()
        produzidos |= reasons_de(loop)

        loop = DevLoop("g", level=2)
        _setup_n2(loop)
        loop.rollback()
        produzidos |= reasons_de(loop)

        loop = DevLoop("h", level=2)
        _setup_n2(loop)
        for _ in range(2):
            for _ in range(3):
                _ciclo_tdd(loop)
            loop.verify(False)
        produzidos |= reasons_de(loop)

        assert produzidos
        assert produzidos <= canonicos, f"reasons fora do gabarito: {produzidos - canonicos}"


# ---------------------------------------------------------------------------
# Counters, estado e snapshot
# ---------------------------------------------------------------------------


class TestCountersEstado:
    def test_snapshot_contrato_completo(self):
        snap = DevLoop("feature-x").snapshot()
        assert list(snap) == [
            "skill", "slug", "level", "state", "status",
            "counters", "escalations", "exit_status",
        ]
        assert snap["skill"] == "dev-loop"
        assert snap["slug"] == "feature-x"
        assert list(snap["counters"]) == [
            "steps", "consecutive_failures", "files_touched",
            "tdd_cycles", "task_index", "tasks_total",
        ]
        assert snap["escalations"] == []
        assert snap["exit_status"] == "running"

    def test_steps_incrementam_por_evento(self):
        loop = DevLoop("feature-x")
        assert loop.snapshot()["counters"]["steps"] == 0
        loop.think("h")
        loop.act()
        assert loop.snapshot()["counters"]["steps"] == 2

    def test_snapshot_copia_defensiva(self):
        loop = DevLoop("feature-x")
        loop.think("h")
        snap = loop.snapshot()
        snap["counters"]["steps"] = 999
        snap["escalations"].append({"from": 9, "to": 9, "reason": "x", "step": 9})
        snap2 = loop.snapshot()
        assert snap2["counters"]["steps"] == 1
        assert snap2["escalations"] == []

    def test_to_json_roundtrip(self):
        loop = DevLoop("feature-x")
        loop.think("h")
        assert json.loads(loop.to_json()) == loop.snapshot()

    def test_determinismo(self):
        def rodar():
            loop = DevLoop("feature-x")
            loop.think("h")
            loop.act(files=1)
            loop.observe(False)
            loop.think("h")
            loop.act(files=1)
            loop.observe(True)
            return loop.to_json()

        assert rodar() == rodar()

    def test_init_valida_argumentos(self):
        with pytest.raises(ValueError):
            DevLoop("  ")
        with pytest.raises(ValueError):
            DevLoop("x", level=4)
        with pytest.raises(ValueError):
            DevLoop("x", max_steps=0)


# ---------------------------------------------------------------------------
# Sem hang — limites e terminação garantida
# ---------------------------------------------------------------------------


class TestSemHang:
    def test_limite_de_passos_bloqueia(self):
        loop = DevLoop("feature-x", max_steps=3)
        loop.think("h")
        loop.act()
        loop.observe(False)
        with pytest.raises(LoopLimitError):
            loop.think("h")
        snap = loop.snapshot()
        assert snap["status"] == "blocked"
        assert snap["exit_status"] == "failed"

    def test_falhas_intercaladas_terminam_naturalmente(self):
        loop = DevLoop("feature-x")
        for i in range(10):
            loop.think("h")
            loop.act()
            if i == 2:
                loop.observe(True)
                break
            loop.observe(False)
        assert loop.status == "done"

    def test_cli_demo_termina_com_json_valido(self):
        r = subprocess.run(
            [sys.executable, str(MECANICA_PY), "demo-slug"],
            capture_output=True, text=True, timeout=10,
        )
        assert r.returncode == 0
        d = json.loads(r.stdout)
        assert d["skill"] == "dev-loop"
        assert d["slug"] == "demo-slug"
        assert d["state"] == "done"
        assert d["exit_status"] == "ok"

    def test_cli_sem_args_uso_e_exit_2(self):
        r = subprocess.run(
            [sys.executable, str(MECANICA_PY)],
            capture_output=True, text=True, timeout=10,
        )
        assert r.returncode == 2
        assert "uso" in r.stderr.lower()


# ---------------------------------------------------------------------------
# Parsing JSON — gabarito.json coerente com a mecânica
# ---------------------------------------------------------------------------


class TestGabarito:
    def test_gabarito_json_valido(self):
        g = json.loads((SKILL_DIR / "gabarito.json").read_text())
        assert g["feature"] == "dev-loop"

    def test_gabarito_limites_iguais_a_mecanica(self):
        g = json.loads((SKILL_DIR / "gabarito.json").read_text())
        lim = g["limites"]
        assert lim["max_consecutive_failures"] == mecanica.MAX_CONSECUTIVE_FAILURES
        assert lim["max_files_n1"] == mecanica.MAX_FILES_N1
        assert lim["max_tdd_cycles"] == mecanica.MAX_TDD_CYCLES
        assert lim["min_tasks"] == mecanica.MIN_TASKS
        assert lim["max_tasks"] == mecanica.MAX_TASKS
        assert lim["max_steps"] == mecanica.MAX_STEPS

    def test_gabarito_niveis_iguais_a_mecanica(self):
        g = json.loads((SKILL_DIR / "gabarito.json").read_text())
        assert g["niveis"]["n1"]["estados"] == list(mecanica.N1_STATES)
        assert g["niveis"]["n2"]["estados"] == list(mecanica.N2_STATES)
        assert g["niveis"]["n3"]["estados"] == list(mecanica.N3_STATES)

    def test_gabarito_output_cobre_snapshot(self):
        g = json.loads((SKILL_DIR / "gabarito.json").read_text())
        saida = g["outputs"]["snapshot"]
        for campo in ("skill", "slug", "level", "state", "status",
                      "counters", "escalations", "exit_status"):
            assert campo in saida


# ---------------------------------------------------------------------------
# Parsing GBNF — mini-parser + matcher reais (subset llama.cpp)
# ---------------------------------------------------------------------------

ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f",
           "\\": "\\", '"': '"', "/": "/", "]": "]", "-": "-"}


class GbnfError(Exception):
    pass


def _strip_comentarios(texto):
    saida, i, n, em_lit = [], 0, len(texto), False
    while i < n:
        c = texto[i]
        if em_lit:
            saida.append(c)
            if c == "\\" and i + 1 < n:
                saida.append(texto[i + 1])
                i += 2
                continue
            if c == '"':
                em_lit = False
            i += 1
        elif c == '"':
            em_lit = True
            saida.append(c)
            i += 1
        elif c == "#":
            while i < n and texto[i] != "\n":
                i += 1
        else:
            saida.append(c)
            i += 1
    return "".join(saida)


class _Parser:
    """Parser GBNF subset: regras de 1 linha, literal, classe, alt, seq, ?*+."""

    def __init__(self, linha):
        self.s, self.i, self.n = linha, 0, len(linha)

    def _ws(self):
        while self.i < self.n and self.s[self.i] in " \t":
            self.i += 1

    def _peek(self):
        self._ws()
        return self.s[self.i] if self.i < self.n else ""

    def _erro(self, msg):
        raise GbnfError(f"{msg} (col {self.i}: {self.s[self.i:self.i + 20]!r})")

    def parse(self):
        node = self._expr()
        self._ws()
        if self.i != self.n:
            self._erro("sobra no fim da regra")
        return node

    def _expr(self):
        ramos = [self._seq()]
        while self._peek() == "|":
            self.i += 1
            ramos.append(self._seq())
        return ("alt", ramos) if len(ramos) > 1 else ramos[0]

    def _seq(self):
        nodes = []
        while True:
            c = self._peek()
            if c in ("", "|", ")"):
                break
            nodes.append(self._postfix())
        if not nodes:
            self._erro("sequência vazia")
        return ("seq", nodes) if len(nodes) > 1 else nodes[0]

    def _postfix(self):
        node = self._atom()
        while self._peek() in ("?", "*", "+"):
            op = self.s[self.i]
            self.i += 1
            node = {"?": ("opt", node), "*": ("star", node), "+": ("plus", node)}[op]
        return node

    def _atom(self):
        c = self._peek()
        if c == '"':
            return ("lit", self._literal())
        if c == "[":
            return self._classe()
        if c == "(":
            self.i += 1
            node = self._expr()
            if self._peek() != ")":
                self._erro("esperado )")
            self.i += 1
            return node
        return ("ref", self._ident())

    def _ident(self):
        self._ws()
        j = self.i
        while j < self.n and (self.s[j].isalnum() or self.s[j] in "_-"):
            j += 1
        if j == self.i:
            self._erro("identificador esperado")
        nome = self.s[self.i:j]
        self.i = j
        return nome

    def _literal(self):
        self.i += 1  # consome aspas de abertura (i já aponta p/ ela)
        buf = []
        while self.i < self.n:
            c = self.s[self.i]
            if c == "\\":
                if self.i + 1 >= self.n:
                    self._erro("escape no fim")
                buf.append(ESCAPES.get(self.s[self.i + 1], self.s[self.i + 1]))
                self.i += 2
            elif c == '"':
                self.i += 1
                return "".join(buf)
            else:
                buf.append(c)
                self.i += 1
        self._erro("literal sem fechamento")

    def _classe(self):
        self.i += 1  # consome [
        neg = self.i < self.n and self.s[self.i] == "^"
        if neg:
            self.i += 1
        faixas = []
        while True:
            if self.i >= self.n:
                self._erro("classe sem fechamento")
            c = self.s[self.i]
            if c == "]":
                self.i += 1
                return ("class", neg, faixas)
            if c == "\\":
                if self.i + 1 >= self.n:
                    self._erro("escape no fim da classe")
                lo = ESCAPES.get(self.s[self.i + 1], self.s[self.i + 1])
                self.i += 2
            else:
                lo = c
                self.i += 1
            if self.i + 1 < self.n and self.s[self.i] == "-" and self.s[self.i + 1] != "]":
                self.i += 1
                c2 = self.s[self.i]
                if c2 == "\\":
                    hi = ESCAPES.get(self.s[self.i + 1], self.s[self.i + 1])
                    self.i += 2
                else:
                    hi = c2
                    self.i += 1
                faixas.append((lo, hi))
            else:
                faixas.append((lo, lo))


def _parse_grammar():
    import re

    regras = {}
    for linha in _strip_comentarios((SKILL_DIR / "schema.gbnf").read_text()).splitlines():
        linha = linha.strip()
        if not linha:
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*::=(.*)$", linha)
        if not m:
            raise GbnfError(f"linha não é regra válida: {linha[:40]!r}")
        nome, corpo = m.group(1), m.group(2)
        if nome in regras:
            raise GbnfError(f"regra duplicada: {nome}")
        regras[nome] = _Parser(corpo).parse()
    return regras


def _refs_de(node, regras, achados):
    tipo = node[0]
    if tipo == "ref":
        achados.append(node[1])
        if node[1] in regras:
            _refs_de(regras[node[1]], regras, achados)
    elif tipo in ("seq", "alt"):
        for filho in node[1]:
            _refs_de(filho, regras, achados)
    elif tipo in ("opt", "star", "plus"):
        _refs_de(node[1], regras, achados)


def _match(node, s, i, regras):
    tipo = node[0]
    if tipo == "lit":
        if s.startswith(node[1], i):
            yield i + len(node[1])
    elif tipo == "class":
        _, neg, faixas = node
        if i < len(s):
            ch = s[i]
            dentro = any(lo <= ch <= hi for lo, hi in faixas)
            if dentro != neg:
                yield i + 1
    elif tipo == "ref":
        if node[1] not in regras:
            raise GbnfError(f"regra referenciada mas indefinida: {node[1]}")
        yield from _match(regras[node[1]], s, i, regras)
    elif tipo == "seq":
        yield from _seq_match(node[1], 0, s, i, regras)
    elif tipo == "alt":
        for ramo in node[1]:
            yield from _match(ramo, s, i, regras)
    elif tipo == "opt":
        yield i
        yield from _match(node[1], s, i, regras)
    elif tipo in ("star", "plus"):
        yield from _rep_match(node[1], s, i, regras, tipo == "plus")


def _seq_match(nodes, k, s, i, regras):
    if k == len(nodes):
        yield i
        return
    for j in _match(nodes[k], s, i, regras):
        yield from _seq_match(nodes, k + 1, s, j, regras)


def _rep_match(filho, s, i, regras, minimo):
    if not minimo:
        yield i
    for j in _match(filho, s, i, regras):
        if j == i:
            if minimo:
                yield j
            continue  # guarda anti-épsilon: sem recursão infinita
        yield from _rep_match(filho, s, j, regras, False)


def _gbnf_aceita(regras, texto):
    return any(p == len(texto) for p in _match(regras["root"], texto, 0, regras))


class TestGBNF:
    def test_gramatica_parseia_e_refs_resolvidas(self):
        regras = _parse_grammar()
        assert "root" in regras
        achados = []
        _refs_de(regras["root"], regras, achados)
        indefinidas = {r for r in achados if r not in regras}
        assert not indefinidas, f"refs indefinidas: {indefinidas}"

    def test_aceita_snapshot_n1_running(self):
        regras = _parse_grammar()
        assert _gbnf_aceita(regras, DevLoop("feature-x").to_json())

    def test_aceita_snapshot_n1_done(self):
        regras = _parse_grammar()
        loop = DevLoop("feature-x")
        loop.think("h")
        loop.act()
        loop.observe(True)
        assert _gbnf_aceita(regras, loop.to_json())

    def test_aceita_snapshot_n2_em_curso(self):
        regras = _parse_grammar()
        loop = DevLoop("feature-x", level=2)
        _setup_n2(loop)
        loop.red()
        loop.green()
        assert _gbnf_aceita(regras, loop.to_json())

    def test_aceita_snapshot_n3_resolvido_com_escalonamentos(self):
        regras = _parse_grammar()
        loop = DevLoop("run-w2-feature")
        for i in range(3):
            loop.think(f"h{i}")
            loop.act()
            loop.observe(False)
        _setup_n2(loop)
        for _ in range(2):
            for _ in range(3):
                _ciclo_tdd(loop)
            loop.verify(False)
        loop.human_resolve()
        snap = loop.snapshot()
        assert len(snap["escalations"]) == 2
        assert _gbnf_aceita(regras, loop.to_json())

    def test_aceita_snapshot_n3_abandonado(self):
        regras = _parse_grammar()
        loop = DevLoop("feature-x", level=3)
        loop.human_abandon()
        assert _gbnf_aceita(regras, loop.to_json())

    def test_rejeita_estado_fora_da_topologia(self):
        regras = _parse_grammar()
        mau = DevLoop("feature-x").snapshot()
        mau["state"] = "limbo"
        assert not _gbnf_aceita(regras, json.dumps(mau))

    def test_rejeita_campo_faltando(self):
        regras = _parse_grammar()
        mau = DevLoop("feature-x").snapshot()
        del mau["counters"]
        assert not _gbnf_aceita(regras, json.dumps(mau))

    def test_rejeita_exit_status_invalido(self):
        regras = _parse_grammar()
        mau = DevLoop("feature-x").snapshot()
        mau["exit_status"] = "talvez"
        assert not _gbnf_aceita(regras, json.dumps(mau))

    def test_rejeita_ordem_de_chaves_trocada(self):
        regras = _parse_grammar()
        mau = dict(reversed(list(DevLoop("feature-x").snapshot().items())))
        assert not _gbnf_aceita(regras, json.dumps(mau))

    def test_rejeita_lixo_no_fim(self):
        regras = _parse_grammar()
        texto = DevLoop("feature-x").to_json() + "x"
        assert not _gbnf_aceita(regras, texto)

    def test_rejeita_skill_errada(self):
        regras = _parse_grammar()
        mau = DevLoop("feature-x").snapshot()
        mau["skill"] = "outra-skill"
        assert not _gbnf_aceita(regras, json.dumps(mau))


# ---------------------------------------------------------------------------
# Documentação e higiene — 4 arquivos parseáveis, sem dependência externa
# ---------------------------------------------------------------------------


class TestDocsHigiene:
    def test_py_compile_mecanica(self):
        import py_compile

        py_compile.compile(str(MECANICA_PY), cfile=str(Path("/tmp/opencode/_dev_loop.pyc")), doraise=True)

    def test_zero_dependencia_externa(self):
        arvore = ast.parse(MECANICA_PY.read_text())
        mods = set()
        for node in ast.walk(arvore):
            if isinstance(node, ast.Import):
                mods.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods.add(node.module.split(".")[0])
        assert mods <= {"json", "sys"}, f"imports fora da stdlib mínima: {mods}"

    def test_skill_frontmatter_completo(self):
        texto = (SKILL_DIR / "SKILL.md").read_text()
        assert texto.startswith("---\n")
        fm = texto.split("---\n", 2)[1]
        for chave in ("name:", "description:", "mode:", "tags:", "origin:", "metadata:"):
            assert chave in fm, f"frontmatter sem {chave}"
        for sub in ("category:", "version:", "date:", "author:", "motor:"):
            assert sub in fm, f"metadata sem {sub}"
        assert "dev-loop" in fm

    def test_skill_corpo_cobre_doutrina(self):
        corpo = (SKILL_DIR / "SKILL.md").read_text().lower()
        for termo in ("n1", "n2", "n3", "react", "tdd", "escalon",
                      "gate", "limite", "anti-padr", "hefesto", "gran-mestre", "mix"):
            assert termo in corpo, f"SKILL.md sem {termo!r}"

    def test_conceito_tem_n3(self):
        texto = (SKILL_DIR / "conceito.md").read_text().lower()
        assert "nível 3" in texto or "nivel 3" in texto
        assert "human" in texto

    def test_mecanica_md_alinhada_com_o_motor(self):
        texto = (SKILL_DIR / "mecanica.md").read_text()
        for termo in ("think", "act", "observe", "setup", "red", "green",
                      "refactor", "commit", "verify", "human_resolve",
                      "escal", "max_steps", "snapshot"):
            assert termo in texto, f"mecanica.md sem {termo!r}"

    def test_quarteto_r77_presente(self):
        for nome in ("SKILL.md", "conceito.md", "mecanica.md", "mecanica.py",
                     "gabarito.json", "schema.gbnf"):
            assert (SKILL_DIR / nome).exists(), f"faltando {nome}"
