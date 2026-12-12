#!/usr/bin/env python3
"""
mecanica.py — Loop de decisão contínua sobre stream append-only (R14, forja
Hefesto 2026-09-25).

Padrão destilado (autofagado) de três fontes convergentes:
  - Felipe Tâmbara (lxrbByIiRg8): objeções classificadas em tempo real numa
    call; 1 chamada tipada a cada frase; threshold é setting da aplicação.
  - Maziyar Panahi (LinkedIn): canvas atualizou 18x enquanto digitava;
    rotas ficam PROPOSTAS; evidência-fonte pinada ao lado de cada rota.
  - aiidelist/Laya-MLX: modelos p/ julgamento semântico; a probabilidade
    informa o branch, nunca vira permissão silenciosa; thresholds vêm do
    custo do erro.

Invariantes do motor (o resto era demo — foi descartado):
  1. janela deslizante em tokens sobre o stream;
  2. coalescing: a malha só é chamada quando a janela ganhou >= slide_tokens
     novos E o debounce_ms foi respeitado;
  3. histerese: transição de estado só quando a probabilidade cruza θ±δ
     (soar >= θ+δ; silenciar <= θ-δ) — oscilação na banda morta não transita;
  4. decisão = proposta (acao: "propor") — o motor NUNCA executa ação;
  5. evidência pinada: trecho <= 200 chars do fim da janela viaja no evento;
  6. fail-closed offline: malha morta => offline_skips++, zero invenção;
  7. determinismo: mesmo stream + stubs => mesmos eventos (ts é wall-clock).

Uso:
    mecanica.py [--stream FILE] [--janela N] [--selftest]
    mecanica.py < stream.txt          # 1 chunk por linha, eventos JSONL out

API:
    Loop(window_tokens=1200, slide_tokens=300, debounce_ms=1500,
         hysteresis=0.05, templates=[...], jev_url=...,
         consultar=None, clock=None)
    loop.feed(chunk) -> evento | None   # primeiro evento do disparo
    loop.eventos                         # histórico completo (auditável)
    loop.snapshot()                      # contrato de saída

stdlib pura — zero dependência externa. Testes: tests/test_decisao_continua.py.
"""

import argparse
import datetime
import json
import os
import sys
import time
import urllib.request

SKILL = "decisao-continua"
JEV_URL_PADRAO = "http://127.0.0.1:9198/v1/decisions"
TIMEOUT = 10
EVIDENCIA_MAX = 200

# Lâmina validada da casa (jev-mesh) — o loop CONSULTA a malha; templates
# usados ficam em sombra por padrão (R103: sombra antes de decidir).
TEMPLATES_PADRAO = [
    {
        "template": "watchdog.urgency",
        "questions": {"urgente": {"type": "noul",
                                  "instructions": "Requer acao humana imediata?"}},
        "threshold": 0.90,
    },
]


class ConfigError(ValueError):
    """Configuração inválida do Loop (args/templates fora do contrato)."""


def _tokens(texto):
    """Aproximação determinística de tokens: palavras separadas por espaço."""
    return len(texto.split())


def _consultar_malha(template, texto, jev_url, timeout=TIMEOUT):
    """POST consultivo na malha JEV (:9198). Retorna {decisao, prob, backend}
    ou None se offline/resposta incompleta — fail-closed, nunca inventa."""
    try:
        body = json.dumps({"state": texto,
                           "questions": template["questions"]}).encode()
        req = urllib.request.Request(jev_url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            out = json.loads(resp.read())
        results = out.get("results") or {}
        q = next(iter(template["questions"]))
        r = results.get(q) or {}
        valor = r.get("choice", r.get("value"))
        prob = r.get("confidence")
        if valor is None or prob is None:
            return None
        return {"decisao": valor, "prob": float(prob),
                "backend": out.get("backend", "?")}
    except Exception:
        return None


class Loop:
    """Loop de decisão contínua: feed() por chunk, evento tipado por disparo."""

    def __init__(self, window_tokens=1200, slide_tokens=300, debounce_ms=1500,
                 hysteresis=0.05, templates=None, jev_url=None,
                 consultar=None, clock=None):
        if window_tokens <= 0:
            raise ConfigError("window_tokens deve ser > 0")
        if slide_tokens <= 0:
            raise ConfigError("slide_tokens deve ser > 0")
        if debounce_ms < 0:
            raise ConfigError("debounce_ms deve ser >= 0")
        if not 0.0 < hysteresis < 1.0:
            raise ConfigError("hysteresis deve estar em (0, 1)")
        self.window_tokens = int(window_tokens)
        self.slide_tokens = int(slide_tokens)
        self.debounce_ms = float(debounce_ms)
        self.hysteresis = float(hysteresis)
        self.templates = list(templates) if templates is not None \
            else [dict(t) for t in TEMPLATES_PADRAO]
        self._validar_templates()
        self.jev_url = jev_url or os.environ.get("JEV_MESH_URL", JEV_URL_PADRAO)
        self._consultar = consultar or (
            lambda tpl, texto: _consultar_malha(tpl, texto, self.jev_url))
        self._clock = clock or (lambda: time.monotonic() * 1000.0)
        # estado interno
        self._chunks = []            # [(texto, tokens)] — append-only, com trim
        self._novos_tokens = 0       # tokens ganhos desde a última consulta
        self._ultima_consulta_ms = None
        self._estados = {t["template"]: "neutro" for t in self.templates}
        self._seq = 0
        self.eventos = []            # histórico completo (auditável)
        self.counters = {
            "feed_calls": 0, "malha_calls": 0, "transicoes": 0,
            "suppressed_debounce": 0, "suppressed_histerese": 0,
            "offline_skips": 0,
        }

    def _validar_templates(self):
        if not self.templates:
            raise ConfigError("templates não pode ser vazio")
        for t in self.templates:
            if not isinstance(t, dict):
                raise ConfigError("template deve ser dict")
            nome = t.get("template")
            if not isinstance(nome, str) or not nome.strip():
                raise ConfigError("template.template deve ser str não-vazio")
            if not isinstance(t.get("questions"), dict) or not t["questions"]:
                raise ConfigError(f"{nome}: questions deve ser dict não-vazio")
            th = t.get("threshold")
            if not isinstance(th, (int, float)) or not 0.0 <= float(th) <= 1.0:
                raise ConfigError(f"{nome}: threshold deve estar em [0, 1]")

    # ---------------------------------------------------------------- janela
    def _janela(self):
        """Últimos window_tokens do stream (do fim para trás)."""
        partes, total = [], 0
        for texto, ntok in reversed(self._chunks):
            partes.append(texto)
            total += ntok
            if total >= self.window_tokens:
                break
        return "\n".join(reversed(partes))

    def _trim(self):
        """Descarta chunks que já saíram da janela (memória bornida)."""
        total, corte = 0, 0
        for i in range(len(self._chunks) - 1, -1, -1):
            total += self._chunks[i][1]
            if total >= self.window_tokens:
                corte = i
                break
        if corte > 0:
            del self._chunks[:corte]

    @staticmethod
    def _resposta_valida(res):
        """Resposta da malha (real ou stub) só vale com decisao + prob em [0,1]
        — qualquer coisa incompleta é fail-closed, nunca vira decisão."""
        if not isinstance(res, dict):
            return False
        if res.get("decisao") is None:
            return False
        prob = res.get("prob")
        if not isinstance(prob, (int, float)) or not 0.0 <= float(prob) <= 1.0:
            return False
        return True

    # ------------------------------------------------------------------ feed
    def feed(self, chunk):
        """Ingere um chunk do stream. Devolve o primeiro evento do disparo
        (ou None). O histórico completo do disparo fica em self.eventos."""
        if not isinstance(chunk, str):
            raise TypeError("chunk deve ser str")
        self.counters["feed_calls"] += 1
        if chunk.strip():
            n = _tokens(chunk)
            self._chunks.append((chunk, n))
            self._novos_tokens += n
        # coalescing: gate de tokens primeiro, depois o temporal
        if self._novos_tokens < self.slide_tokens:
            return None
        agora = self._clock()
        if self._ultima_consulta_ms is not None and \
                (agora - self._ultima_consulta_ms) < self.debounce_ms:
            self.counters["suppressed_debounce"] += 1
            return None  # tokens ficam pendentes para o próximo disparo
        return self._disparo(agora)

    def _disparo(self, agora_ms):
        janela = self._janela()
        evidencia = janela[-EVIDENCIA_MAX:]
        primeiro = None
        for tpl in self.templates:
            self.counters["malha_calls"] += 1
            res = self._consultar(tpl, janela)
            if not self._resposta_valida(res):
                self.counters["offline_skips"] += 1  # incompleto = fail-closed
                continue
            nome = tpl["template"]
            prob = float(res["prob"])
            theta, delta = float(tpl["threshold"]), self.hysteresis
            if self._estados[nome] == "neutro":
                if prob >= theta + delta:  # soa só quando cruza θ+δ
                    self._estados[nome] = "proposto"
                    self.counters["transicoes"] += 1
                    self._seq += 1
                    ev = {
                        "seq": self._seq,
                        "ts": datetime.datetime.now().isoformat(
                            timespec="milliseconds"),
                        "template": nome,
                        "decisao": res["decisao"],
                        "prob": prob,
                        "evidencia_trecho": evidencia,
                        "acao": "propor",
                    }
                    self.eventos.append(ev)
                    if primeiro is None:
                        primeiro = ev
                else:
                    self.counters["suppressed_histerese"] += 1
            else:  # proposto
                if prob <= theta - delta:  # silencia só quando cruza θ-δ
                    self._estados[nome] = "neutro"
                    self.counters["transicoes"] += 1  # sem evento: proposta caiu
                else:
                    self.counters["suppressed_histerese"] += 1
        self._novos_tokens = 0
        self._ultima_consulta_ms = agora_ms
        self._trim()
        return primeiro

    # ------------------------------------------------------------- snapshot
    def snapshot(self):
        """Contrato de saída (gabarito.json trava a forma)."""
        sao = (
            self._seq == len(self.eventos)
            and all(v >= 0 for v in self.counters.values())
            and all(e in ("neutro", "proposto") for e in self._estados.values())
        )
        return {
            "skill": SKILL,
            "counters": dict(self.counters),
            "estados": dict(self._estados),
            "eventos": len(self.eventos),
            "exit_status": "ok" if sao else "failed",
        }


# ------------------------------------------------------------------ selftest

class _FakeClock:
    def __init__(self, passo_ms):
        self.agora = 0.0
        self.passo = float(passo_ms)

    def __call__(self):
        self.agora += self.passo
        return self.agora


def _stub_script(probs):
    it = iter(probs)

    def _stub(tpl, texto):
        try:
            p = next(it)
        except StopIteration:
            p = probs[-1]
        return {"decisao": "notificar", "prob": p, "backend": "stub"}

    return _stub


def _stub_conteudo(tpl, texto):
    if "urgente" in texto.lower():
        return {"decisao": "notificar", "prob": 0.96, "backend": "stub"}
    return {"decisao": "ignorar", "prob": 0.10, "backend": "stub"}


def _chunk(n=40, palavra="palavra", sufixo=""):
    return " ".join([palavra] * n) + sufixo


def _sem_ts(ev):
    return {k: v for k, v in ev.items() if k != "ts"}


def _rodar_canonico():
    """Cenário canônico: soa -> silencia -> soa (12 chunks, 3 disparos)."""
    loop = Loop(window_tokens=160, slide_tokens=160, debounce_ms=1500,
                hysteresis=0.05, templates=[TEMPLATES_PADRAO[0]],
                consultar=_stub_conteudo, clock=_FakeClock(2000))
    stream = ([_chunk(40, "urgente")] * 4 + [_chunk(40, "resolvido")] * 4
              + [_chunk(40, "urgente")] * 4)
    for c in stream:
        loop.feed(c)
    return loop


def selftest():
    """Bateria offline: stubs injetados + url morta (fail-closed real).
    Nunca depende da malha :9198; nunca levanta traceback."""
    ok = True

    def check(nome, cond, detalhe=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + nome, detalhe, flush=True)
        ok = ok and cond

    tpl = TEMPLATES_PADRAO[0]

    # 1. coalescing: 10 chunks pequenos -> pouquíssimas chamadas à malha
    loop = Loop(window_tokens=1200, slide_tokens=300, debounce_ms=1500,
                hysteresis=0.05, templates=[tpl], clock=_FakeClock(2000),
                consultar=_stub_script([0.10] * 10))
    for _ in range(10):
        loop.feed(_chunk(40))
    check("coalescing-10-chunks-1-chamada",
          loop.counters["malha_calls"] == 1 and loop.counters["feed_calls"] == 10,
          f"malha={loop.counters['malha_calls']}")

    # 2. debounce: suprime até a janela temporal passar
    loop = Loop(window_tokens=1200, slide_tokens=1, debounce_ms=1500,
                hysteresis=0.05, templates=[tpl], clock=_FakeClock(100),
                consultar=_stub_script([0.10] * 20))
    for _ in range(16):
        loop.feed(_chunk(1))
    check("debounce-suprime-e-dispara",
          loop.counters["malha_calls"] == 2
          and loop.counters["suppressed_debounce"] == 14,
          f"sup={loop.counters['suppressed_debounce']}")

    # 3. histerese: oscilação 0.96/0.94 não transita (δ=0.05)
    probs = [0.97, 0.96, 0.94, 0.96, 0.94, 0.96, 0.94]
    loop = Loop(window_tokens=1200, slide_tokens=1, debounce_ms=1500,
                hysteresis=0.05, templates=[tpl], clock=_FakeClock(2000),
                consultar=_stub_script(probs))
    for _ in probs:
        loop.feed(_chunk(1))
    check("histerese-oscilacao-nao-transita",
          loop.counters["transicoes"] == 1 and len(loop.eventos) == 1
          and loop.counters["suppressed_histerese"] == 6,
          f"trans={loop.counters['transicoes']}")

    # 4. soar só quando cruza θ+δ (0.93 não soa; 0.96 soa)
    loop = Loop(window_tokens=1200, slide_tokens=1, debounce_ms=1500,
                hysteresis=0.05, templates=[tpl], clock=_FakeClock(2000),
                consultar=_stub_script([0.93, 0.96]))
    loop.feed(_chunk(1))
    sem_evento = len(loop.eventos) == 0
    loop.feed(_chunk(1))
    check("soar-so-acima-theta-mais-delta",
          sem_evento and len(loop.eventos) == 1
          and loop.eventos[0]["prob"] == 0.96)

    # 5. silenciar só quando cruza θ-δ (0.86 mantém; 0.84 silencia)
    loop = Loop(window_tokens=1200, slide_tokens=1, debounce_ms=1500,
                hysteresis=0.05, templates=[tpl], clock=_FakeClock(2000),
                consultar=_stub_script([0.97, 0.86, 0.84]))
    for _ in range(3):
        loop.feed(_chunk(1))
    check("silenciar-so-abaixo-theta-menos-delta",
          loop.counters["transicoes"] == 2 and len(loop.eventos) == 1)

    # 6. evidência pinada <= 200 chars, no fim da janela
    loop = Loop(window_tokens=1200, slide_tokens=300, debounce_ms=1500,
                hysteresis=0.05, templates=[tpl], clock=_FakeClock(2000),
                consultar=_stub_script([0.96]))
    for _ in range(8):
        loop.feed(_chunk(40, sufixo=" FIMXYZ"))
    ev = loop.eventos[0]
    check("evidencia-pinada-max-200",
          0 < len(ev["evidencia_trecho"]) <= 200 and "FIMXYZ" in ev["evidencia_trecho"],
          f"len={len(ev['evidencia_trecho'])}")

    # 7. fail-closed offline: url morta -> offline_skips, zero invenção
    loop = Loop(window_tokens=1200, slide_tokens=1, debounce_ms=0,
                hysteresis=0.05, templates=[tpl],
                jev_url="http://127.0.0.1:1/v1/decisions",
                clock=_FakeClock(2000))  # consultar default = POST real
    for _ in range(3):
        loop.feed(_chunk(1))
    check("fail-closed-offline",
          loop.counters["offline_skips"] == 3 and loop.eventos == []
          and loop.snapshot()["exit_status"] == "ok",
          f"skips={loop.counters['offline_skips']}")

    # 8. idempotência: mesmo stream 2x = mesmos eventos (ts fora do contrato)
    a, b = _rodar_canonico(), _rodar_canonico()
    check("idempotencia-mesmo-stream-2x",
          [_sem_ts(e) for e in a.eventos] == [_sem_ts(e) for e in b.eventos]
          and a.counters == b.counters)

    # 9. contadores do cenário canônico fecham
    loop = _rodar_canonico()
    c = loop.counters
    check("contadores-fecham",
          c["feed_calls"] == 12 and c["malha_calls"] == 3
          and c["transicoes"] == 3 and len(loop.eventos) == 2
          and [e["seq"] for e in loop.eventos] == [1, 2],
          f"{c}")

    # 10. snapshot: contrato + exit ok
    snap = loop.snapshot()
    check("snapshot-contrato",
          list(snap) == ["skill", "counters", "estados", "eventos",
                         "exit_status"]
          and snap["skill"] == SKILL and snap["exit_status"] == "ok"
          and snap["estados"] == {"watchdog.urgency": "proposto"})

    print("SELFTEST " + ("OK" if ok else "FALHOU"), flush=True)
    return 0 if ok else 1


# ---------------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Loop de decisão contínua sobre stream append-only "
                    "(janela deslizante + coalescing + histerese; malha JEV)")
    ap.add_argument("--stream", help="arquivo com 1 chunk por linha "
                                     "(default: stdin)")
    ap.add_argument("--janela", type=int, default=1200,
                    help="window_tokens da janela deslizante (default 1200)")
    ap.add_argument("--selftest", action="store_true",
                    help="bateria offline determinística (stubs + url morta)")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()

    loop = Loop(window_tokens=args.janela)
    impressos = 0

    def _drenar():
        nonlocal impressos
        while impressos < len(loop.eventos):
            print(json.dumps(loop.eventos[impressos], ensure_ascii=False),
                  flush=True)
            impressos += 1

    if args.stream:
        with open(args.stream, encoding="utf-8") as fonte:
            for linha in fonte:
                loop.feed(linha.rstrip("\n"))
                _drenar()
    else:
        for linha in sys.stdin:
            loop.feed(linha.rstrip("\n"))
            _drenar()
    # resumo de auditoria no stderr (stdout fica JSONL puro)
    print(json.dumps(loop.snapshot(), ensure_ascii=False),
          file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
