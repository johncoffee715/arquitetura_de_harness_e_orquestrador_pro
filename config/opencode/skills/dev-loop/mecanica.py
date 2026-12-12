#!/usr/bin/env python3
"""
Mecanica — dev-loop
Máquina de estados determinística dos 3 níveis de iteração:
  N1 ReAct (think/act/observe) · N2 Mini Loop spec-driven TDD · N3 Human Loop.
Escalonamento automático N1->N2->N3, counters de auditoria, anti-hang (max_steps).
R77 tríplice + R85 gramática (schema.gbnf). Zero dependência externa (json+sys).
"""

import json
import sys

# --- Topologia (fonte única de verdade; _transition valida contra ela) ---

N1_STATES = ("think", "act", "observe", "done")
N2_STATES = ("setup", "red", "green", "refactor", "commit", "verify", "done")
N3_STATES = ("human", "resolved", "abandoned")

N1_TRANSITIONS = {
    "think": ("act",),
    "act": ("observe",),
    "observe": ("think", "done"),
    "done": (),
}
N2_TRANSITIONS = {
    "setup": ("red",),
    "red": ("green",),
    "green": ("refactor",),
    "refactor": ("commit",),
    "commit": ("red", "verify"),  # próxima task | última task -> verificar
    "verify": ("done", "red"),    # passou | novo ciclo TDD
    "done": (),
}
N3_TRANSITIONS = {
    "human": ("resolved", "abandoned"),
    "resolved": (),
    "abandoned": (),
}

LEVELS = {1: N1_STATES, 2: N2_STATES, 3: N3_STATES}
TRANSITIONS = {1: N1_TRANSITIONS, 2: N2_TRANSITIONS, 3: N3_TRANSITIONS}
ENTRY_STATE = {1: "think", 2: "setup", 3: "human"}

# --- Limites (gates; espelhados em gabarito.json) ---

MAX_CONSECUTIVE_FAILURES = 3  # N1 -> N2
MAX_FILES_N1 = 3               # N1 -> N2 (task cresceu acima de 3 arquivos)
MAX_TDD_CYCLES = 2             # N2 -> N3 (ciclos sem completar)
MIN_TASKS = 3                  # decomposição atômica 3-5
MAX_TASKS = 5
MAX_STEPS = 64                 # anti-hang: circuit breaker R18


class DevLoopError(Exception):
    """Erro base do dev-loop."""


class InvalidTransitionError(DevLoopError):
    """Evento inválido para o nível/estado atuais (topologia violada)."""


class SpecError(DevLoopError):
    """Spec fora do contrato: 1-3 sentenças de aceite, texto não-vazio."""


class TaskDecompositionError(DevLoopError):
    """Decomposição fora do contrato: 3-5 tasks com título não-vazio."""


class LoopLimitError(DevLoopError):
    """max_steps excedido — loop bloqueado (anti-hang)."""


class DevLoop:
    """Loop de desenvolvimento em 3 níveis com escalonamento automático.

    N1 ReAct: think -> act -> observe -> (think | done).
    N2 Mini Loop: setup -> [red -> green -> refactor -> commit]* -> verify -> (done | red).
    N3 Human: human -> (resolved | abandoned).
    Escalonamento é one-way (nunca desce de nível) e fica auditável em `escalations`.
    """

    def __init__(self, slug, level=1, max_steps=MAX_STEPS):
        if not isinstance(slug, str) or not slug.strip():
            raise ValueError("slug obrigatório (ex.: 'feature-x')")
        if level not in LEVELS:
            raise ValueError(f"nível inválido {level!r}; use 1, 2 ou 3")
        if not isinstance(max_steps, int) or max_steps < 1:
            raise ValueError("max_steps deve ser inteiro >= 1")
        self.slug = slug.strip()
        self.level = level
        self.max_steps = max_steps
        self.state = ENTRY_STATE[level]
        self.status = "running"  # running | done | blocked
        self.spec = None
        self.tasks = []
        # counters (auditoria; expostos no snapshot)
        self.steps = 0
        self.consecutive_failures = 0
        self.files_touched = 0
        self.tdd_cycles = 0
        self.task_index = 0
        self.tasks_total = 0
        self._escalations = []

    # --- núcleo ---

    def _step(self):
        if self.status != "running":
            raise InvalidTransitionError(
                f"loop não está running (status={self.status!r}, state={self.state!r})"
            )
        self.steps += 1
        if self.steps > self.max_steps:
            self.status = "blocked"
            raise LoopLimitError(
                f"limite de passos excedido ({self.max_steps}); loop bloqueado"
            )

    def _require(self, level, state):
        if self.level != level or self.state != state:
            raise InvalidTransitionError(
                f"evento inválido em N{self.level}/{self.state!r}; esperado N{level}/{state!r}"
            )

    def _transition(self, new_state):
        if new_state not in TRANSITIONS[self.level][self.state]:
            raise InvalidTransitionError(
                f"aresta N{self.level} {self.state!r}->{new_state!r} fora da topologia"
            )
        self.state = new_state

    def _escalate(self, reason):
        target = self.level + 1
        self._escalations.append(
            {"from": self.level, "to": target, "reason": reason, "step": self.steps}
        )
        self.level = target
        self.state = ENTRY_STATE[target]

    # --- N1: ReAct ---

    def think(self, hypothesis):
        self._require(1, "think")
        self._step()
        if not hypothesis.strip():
            self._escalate("sem-hipotese-clara")
            return
        self._transition("act")

    def act(self, files=0):
        self._require(1, "act")
        if not isinstance(files, int) or files < 0:
            raise ValueError("files deve ser inteiro >= 0")
        self._step()
        self.files_touched += files
        if self.files_touched > MAX_FILES_N1:
            self._escalate("task-cresceu-acima-de-3-arquivos")
            return
        self._transition("observe")

    def observe(self, ok):
        self._require(1, "observe")
        self._step()
        if ok:
            self.consecutive_failures = 0
            self._transition("done")
            self.status = "done"
            return
        self.consecutive_failures += 1
        if self.consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
            self._escalate("3-falhas-consecutivas")
            return
        self._transition("think")

    # --- N2: Mini Loop (spec-driven TDD) ---

    def setup(self, spec, tasks):
        self._require(2, "setup")
        spec_ok = self._validate_spec(spec)
        tasks_ok = self._validate_tasks(tasks)
        self._step()
        self.spec = spec_ok
        self.tasks = tasks_ok
        self.tasks_total = len(tasks_ok)
        self.task_index = 0
        self.tdd_cycles = 0
        self._transition("red")

    @staticmethod
    def _validate_spec(spec):
        if not isinstance(spec, str) or not spec.strip():
            raise SpecError("spec deve ser texto não-vazio (1-3 sentenças de aceite)")
        sentences = [part for part in spec.split(".") if part.strip()]
        if not 1 <= len(sentences) <= 3:
            raise SpecError(
                f"spec deve ter 1-3 sentenças de aceite; encontradas {len(sentences)}"
            )
        return spec.strip()

    @staticmethod
    def _validate_tasks(tasks):
        if not isinstance(tasks, (list, tuple)):
            raise TaskDecompositionError("tasks deve ser lista de 3-5 títulos atômicos")
        titles = list(tasks)
        if not all(isinstance(t, str) and t.strip() for t in titles):
            raise TaskDecompositionError("toda task precisa de título não-vazio")
        if not MIN_TASKS <= len(titles) <= MAX_TASKS:
            raise TaskDecompositionError(
                f"decomposição deve ter {MIN_TASKS}-{MAX_TASKS} tasks; encontradas {len(titles)}"
            )
        return titles

    def red(self):
        self._require(2, "red")
        self._step()
        self._transition("green")

    def green(self):
        self._require(2, "green")
        self._step()
        self._transition("refactor")

    def refactor(self):
        self._require(2, "refactor")
        self._step()
        self._transition("commit")

    def commit(self):
        self._require(2, "commit")
        self._step()
        if self.task_index + 1 < self.tasks_total:
            self.task_index += 1
            self._transition("red")
        else:
            self._transition("verify")

    def verify(self, ok):
        self._require(2, "verify")
        self._step()
        if ok:
            self._transition("done")
            self.status = "done"
            return
        self.tdd_cycles += 1
        if self.tdd_cycles >= MAX_TDD_CYCLES:
            self._escalate("2-ciclos-tdd-sem-completar")
            return
        self.task_index = 0
        self._transition("red")

    def spec_changed(self):
        if self.level != 2:
            raise InvalidTransitionError(
                f"spec_changed é evento de N2; nível atual N{self.level}"
            )
        self._step()
        self._escalate("spec-mudou")

    def flag_uncertainty(self, reason="incerteza-arquitetural"):
        if self.level != 2:
            raise InvalidTransitionError(
                f"flag_uncertainty é evento de N2; nível atual N{self.level}"
            )
        self._step()
        self._escalate(reason)

    # --- cross-level ---

    def rollback(self):
        if self.level == 3:
            raise InvalidTransitionError("rollback inválido em N3 (terminal)")
        self._step()
        self._escalate("rollback")

    # --- N3: Human Loop ---

    def human_resolve(self):
        self._require(3, "human")
        self._step()
        self._transition("resolved")
        self.status = "done"

    def human_abandon(self):
        self._require(3, "human")
        self._step()
        self._transition("abandoned")
        self.status = "done"

    # --- saída (contrato: gabarito.json + schema.gbnf) ---

    def _exit_status(self):
        if self.status == "running":
            return "running"
        if self.status == "blocked":
            return "failed"
        return "ok" if self.state in ("done", "resolved") else "failed"

    def snapshot(self):
        return {
            "skill": "dev-loop",
            "slug": self.slug,
            "level": self.level,
            "state": self.state,
            "status": self.status,
            "counters": {
                "steps": self.steps,
                "consecutive_failures": self.consecutive_failures,
                "files_touched": self.files_touched,
                "tdd_cycles": self.tdd_cycles,
                "task_index": self.task_index,
                "tasks_total": self.tasks_total,
            },
            "escalations": [dict(e) for e in self._escalations],
            "exit_status": self._exit_status(),
        }

    def to_json(self):
        return json.dumps(self.snapshot(), ensure_ascii=False)


def _demo(slug):
    """Demo determinística: caminho feliz N1 (think -> act -> observe ok)."""
    loop = DevLoop(slug)
    loop.think("hipótese: ajuste pontual resolve")
    loop.act(files=1)
    loop.observe(True)
    return loop


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("uso: python3 mecanica.py <slug-da-feature>", file=sys.stderr)
        sys.exit(2)
    print(_demo(sys.argv[1]).to_json())
