#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""guardrail-prompt-10k — regra universal R110 do dono: input prompt inicial <= 10k caracteres.

REGRA (essência imutável — dono, 2026-10-09, canonização pré-autorizada):
    "O input prompt inicial não deve passar de 10k [caracteres]. Sempre que
    passar, hefesto, bibliotecario, secretario, cientista, aprendiz e gari
    devem examinar, estudar, analisar, gerenciar, corrigir, intervir e otimizar
    as instruções de maneira que caibam dentro ou abaixo da margem de 10k —
    visando o aperfeiçoamento do first shot e maximizando o tempo investido
    entre input e output."

Doutrina (anti "resumo cego", vício expurgado na autofagia): a regra manda
OTIMIZAR INSTRUÇÕES — extrair requisitos-chave, citar por path, fatiar
sub-instruções, declarar o comprimido — NUNCA descartar requisito.
Truncamento silencioso = omissão = violação. O teto vale para o prompt INICIAL
do usuário; packets/delegações seguem a mesma disciplina. "Não deve PASSAR de
5k" => 5.000 chars passam, 5.001 estoura (teto inclusivo).

Subcomandos (stdlib pura — ZERO LLM no veredito, ZERO dependência):
    medir <arquivo|->   conta chars REAIS (len do bruto decodificado UTF-8) e
                        devolve veredito tipado {chars, teto, estourou,
                        excedente, acao}; estourou => acao=protocolo_compressao
                        + checklist canônico dos 8 passos anexado.
    protocolo           checklist tipado da compressão assistida (8 passos).
    smoke               auto-teste com fixture em /tmp/opencode: fronteiras
                        4900/5000/5001/5100/50000, stdin, fonte ausente
                        (exit 2), barreira GBNF (exit 3, nada na stdout) e
                        determinismo (2 execuções byte-idênticas).

Saída: 1 linha JSON validada PRIMEIRO pelo validador stdlib estrito (espelho da
gramática + invariantes R110: estourou == chars > teto, excedente == max(0,
chars - teto), passos == checklist canônico) e DEPOIS contra schema.gbnf —
compilador IMPORTADO de h3-cost-gate (R2, recurso único global); violação =>
exit 3, NADA solto na stdout. Auto-aprovação impossível: o veredito é aritmética,
não opinião. Exit: 0 ok · 1 assert do smoke falhou · 2 uso/fonte ausente/ilegível
· 3 violação do próprio schema.gbnf ou compilador R2 indisponível (fail-closed).
"""
import argparse
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
SCHEMA_GBNF = BASE / "schema.gbnf"
GBNF_COMPILADOR = BASE.parent / "h3-cost-gate" / "mecanica.py"  # R2: compilador único global

# ── a lei (essência imutável da regra do dono) ────────────────────────────────
TETO = 5_000           # caracteres do input prompt inicial (R110; 17/10: 10k->5k por ordem do dono)
COMANDOS = ("medir", "protocolo", "smoke")
ACOES = ("dentro_do_teto", "protocolo_compressao", "checklist_protocolo",
         "smoke_ok", "smoke_falhou", "erro")
CAMPOS_TOP = ("comando", "ok", "chars", "teto", "estourou", "excedente", "acao")
CAMPOS_OPT = ("fonte", "passos", "motivo", "detalhes")
CAMPOS_PASSO = ("id", "passo", "obrigatoria")
CORRETORES = ("hefesto", "bibliotecario", "secretario", "cientista",
              "aprendiz", "gari")

# Protocolo de compressão assistida — 8 passos fixos, determinísticos (R110).
# O validador exige que TODA saída com passos seja EXATAMENTE este checklist:
# drift entre código e contrato => exit 3 (fail-closed, nunca passa cego).
PASSOS = (
    ("extrair-requisitos",
     "Extrair os requisitos-chave do input — o que é OBRIGATÓRIO, sem narrativa", True),
    ("citar-por-path",
     "Trocar dumps por referências por path — pointer, não cópia (R2/R70)", True),
    ("fatiar-sub-instrucoes",
     "Fatiar em sub-instruções/packets com dono e entrega verificável", True),
    ("declarar-comprimido",
     "Declarar explicitamente o que foi comprimido — nunca omissão silenciosa", True),
    ("preservar-requisitos",
     "Requisito nunca é descartado — dúvida => manter (anti resumo cego)", True),
    ("medir-novamente",
     "Re-medir e só fechar com veredito tipado: chars <= 5000", True),
    ("rotear-corretores",
     "Rotear aos 6 corretores: hefesto, bibliotecario, secretario, cientista, aprendiz, gari", True),
    ("first-shot",
     "Conferir o first shot: aperfeiçoar o primeiro disparo e maximizar o tempo investido entre input e output", True),
)


class SaidaInvalida(ValueError):
    """Violação do próprio contrato (fail-closed -> exit 3, nada impresso)."""


# ── barreira GBNF (compilador importado de h3-cost-gate, R2) ─────────────────

def carregar_grammar():
    """-> Grammar | None. None = compilador R2 indisponível (fail-closed no emitir)."""
    try:
        spec = importlib.util.spec_from_file_location("gp10k_gbnf_compilador", GBNF_COMPILADOR)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.compilar_grammar(SCHEMA_GBNF.read_text(encoding="utf-8"))
    except Exception:
        return None


def validar_std(obj) -> "tuple[bool, str]":
    """Validador stdlib estrito: espelho da gramática + invariantes R110.

    Motivo nomeia a violação (nunca silencia). Invariantes:
      - teto é A LEI: qualquer valor != 5000 é rejeitado (anti-mutação);
      - estourou == (chars > teto) e excedente == max(0, chars - teto)
        (auto-aprovação impossível: o veredito é aritmética);
      - passos existe SÓ em veredito de protocolo e é SEMPRE o checklist canônico.
    """
    if not isinstance(obj, dict):
        return False, "saida_nao_e_objeto"
    chaves = list(obj.keys())
    if tuple(chaves[:7]) != CAMPOS_TOP:
        return False, f"ordem_campos_obrigatorios:{chaves[:7]}"
    extras = chaves[7:]
    if len(set(extras)) != len(extras):
        return False, "campo_opcional_duplicado"
    for c in extras:
        if c not in CAMPOS_OPT:
            return False, f"campo_desconhecido:{c}"
    if obj["comando"] not in COMANDOS:
        return False, f"comando_invalido:{obj['comando']!r}"
    if not isinstance(obj["ok"], bool):
        return False, "ok_nao_e_bool"
    for c in ("chars", "teto", "excedente"):
        v = obj[c]
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            return False, f"{c}_nao_e_inteiro_nao_negativo"
    if obj["teto"] != TETO:
        return False, f"teto_mutado:{obj['teto']} — a lei R110 é 5000"
    if not isinstance(obj["estourou"], bool):
        return False, "estourou_nao_e_bool"
    if obj["estourou"] != (obj["chars"] > obj["teto"]):
        return False, "estourou_nao_casa_com_chars"
    if obj["excedente"] != max(0, obj["chars"] - obj["teto"]):
        return False, "excedente_nao_casa_com_chars"
    if obj["acao"] not in ACOES:
        return False, f"acao_invalida:{obj['acao']!r}"
    tem_passos = "passos" in obj
    if tem_passos != (obj["acao"] in ("protocolo_compressao", "checklist_protocolo")):
        return False, f"passos_incoerente_com_acao:{obj['acao']}"
    if tem_passos:
        if not isinstance(obj["passos"], list):
            return False, "passos_nao_e_lista"
        if obj["passos"] != [dict(zip(CAMPOS_PASSO, ps)) for ps in PASSOS]:
            return False, "passos_diferem_do_checklist_canonico"
    for c in ("fonte", "motivo"):
        if c in obj and not (obj[c] is None or isinstance(obj[c], str)):
            return False, f"{c}_nao_e_string_ou_null"
    if "detalhes" in obj:
        d = obj["detalhes"]
        if not isinstance(d, list):
            return False, "detalhes_nao_e_lista"
        for x in d:
            if not (x is None or isinstance(x, (str, int, float, bool))):
                return False, "detalhes_item_nao_e_primitivo"
    return True, "ok"


def emitir(obj) -> int:
    """Valida (stdlib -> GBNF) e imprime 1 linha JSON. Violação -> exit 3, nada solto."""
    ok, motivo = validar_std(obj)
    if not ok:
        print(f"erro: violação do contrato stdlib (exit 3): {motivo}", file=sys.stderr)
        return 3
    grammar = carregar_grammar()
    if grammar is None:
        print("erro: compilador GBNF (h3-cost-gate) indisponível — saída NÃO emitida (exit 3)",
              file=sys.stderr)
        return 3
    linha = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    if not grammar.match(linha):
        print("erro: saída viola schema.gbnf — nada solto na stdout (exit 3)", file=sys.stderr)
        return 3
    print(linha)
    return 0


# ── veredito (a aritmética da lei) ────────────────────────────────────────────

def _checklist():
    return [dict(zip(CAMPOS_PASSO, ps)) for ps in PASSOS]


def _veredito(comando: str, texto: str, origem: str) -> dict:
    chars = len(texto)
    estourou = chars > TETO
    obj = {"comando": comando, "ok": True, "chars": chars, "teto": TETO,
           "estourou": estourou,
           "excedente": chars - TETO if estourou else 0,
           "acao": "protocolo_compressao" if estourou else "dentro_do_teto",
           "fonte": origem}
    if estourou:
        obj["passos"] = _checklist()
        obj["motivo"] = (f"estourou o teto por {chars - TETO} chars — protocolo de "
                         "compressão assistida OBRIGATÓRIO (R110)")
    else:
        obj["motivo"] = f"{chars}/{TETO} chars — dentro do teto, first shot liberado"
    return obj


def _erro(comando: str, motivo: str, fonte=None) -> dict:
    obj = {"comando": comando, "ok": False, "chars": 0, "teto": TETO,
           "estourou": False, "excedente": 0, "acao": "erro", "motivo": motivo}
    if fonte is not None:
        obj["fonte"] = fonte
    return obj


# ── subcomandos ───────────────────────────────────────────────────────────────

def cmd_medir(a) -> int:
    fonte = a.fonte if a.fonte is not None else ""
    if not str(fonte).strip():
        return emitir(_erro("medir", "uso: medir <arquivo|-> (faltou a fonte)")) or 2
    if fonte == "-":
        texto = sys.stdin.read()
        return emitir(_veredito("medir", texto, "stdin"))
    p = Path(fonte)
    if not p.is_file():
        return emitir(_erro("medir", f"fonte_ausente:{fonte}", fonte)) or 2
    try:
        texto = p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return emitir(_erro("medir", f"fonte_ilegivel:{e}", str(p))) or 2
    return emitir(_veredito("medir", texto, str(p)))


def cmd_protocolo(_a) -> int:
    obj = {"comando": "protocolo", "ok": True, "chars": 0, "teto": TETO,
           "estourou": False, "excedente": 0, "acao": "checklist_protocolo",
           "passos": _checklist(),
           "motivo": ("protocolo R110 — otimizar INSTRUÇÕES, NUNCA resumir cego: "
                      "requisito não se descarta, fatia-se")}
    return emitir(obj)


# ── smoke (fixture em /tmp — TDD falsificável) ────────────────────────────────

def _run(args, stdin_data=None):
    import subprocess
    proc = subprocess.run([sys.executable, str(BASE / "mecanica.py")] + args,
                          capture_output=True, text=True, input=stdin_data)
    try:
        linhas = proc.stdout.strip().splitlines()
        obj = json.loads(linhas[-1]) if linhas else {}
    except (ValueError, IndexError):
        obj = {"_stdout": proc.stdout, "_stderr": proc.stderr}
    return proc.returncode, obj, proc.stdout


def _falha_smoke(motivo: str, fixture: Path) -> int:
    print(f"smoke fixture: {fixture}", file=sys.stderr)
    obj = {"comando": "smoke", "ok": False, "chars": 0, "teto": TETO,
           "estourou": False, "excedente": 0, "acao": "smoke_falhou",
           "motivo": motivo, "detalhes": [str(fixture)]}
    return emitir(obj) or 1


def cmd_smoke(_a) -> int:
    raiz = Path(tempfile.mkdtemp(prefix="gp10k-", dir="/tmp/opencode"
                                 if Path("/tmp/opencode").is_dir() else "/tmp"))

    def chk(cond, nome, det=""):
        if not cond:
            raise AssertionError(f"{nome}: {det}")
        return 1

    n = 0
    try:
        # A. fronteira 4900 (dentro do teto)
        f99 = raiz / "prompt-4900.txt"
        f99.write_text("a" * 4900, encoding="utf-8")
        rc, out, _ = _run(["medir", str(f99)])
        chk(rc == 0, "A_rc0", f"rc={rc}")
        chk(out.get("chars") == 4900 and out.get("estourou") is False, "A_veredito", str(out))
        chk(out.get("excedente") == 0 and out.get("acao") == "dentro_do_teto", "A_acao", str(out))
        chk("passos" not in out, "A_sem_passos", str(out.get("passos"))[:80])
        n += 4
        # B. fronteira exata 5000 ("não deve PASSAR de 5k" => teto inclusivo)
        f10k = raiz / "prompt-5000.txt"
        f10k.write_text("b" * 5000, encoding="utf-8")
        rc, out, _ = _run(["medir", str(f10k)])
        chk(rc == 0 and out.get("chars") == 5000 and out.get("estourou") is False
            and out.get("acao") == "dentro_do_teto",
            "B_5000_dentro", f"rc={rc} out={out}")
        n += 1
        # C. fronteira 5001 (estoura por exatamente 1)
        f10k1 = raiz / "prompt-5001.txt"
        f10k1.write_text("c" * 5001, encoding="utf-8")
        rc, out, _ = _run(["medir", str(f10k1)])
        chk(rc == 0 and out.get("estourou") is True and out.get("excedente") == 1,
            "C_5001_estoura_1", f"rc={rc} out={out}")
        chk(out.get("acao") == "protocolo_compressao", "C_acao", str(out))
        n += 2
        # D. 5100: estoura por 100, checklist canônico completo
        f101 = raiz / "prompt-5100.txt"
        f101.write_text("d" * 5100, encoding="utf-8")
        rc, out, _ = _run(["medir", str(f101)])
        chk(rc == 0 and out.get("excedente") == 100, "D_excedente_100", f"rc={rc} out={out}")
        ps = out.get("passos") or []
        chk(len(ps) == 8, "D_checklist_8_passos", f"len={len(ps)}")
        chk([p.get("id") for p in ps] == [s[0] for s in PASSOS], "D_ids_canonicos", str(ps)[:120])
        chk(all(p.get("obrigatoria") is True for p in ps), "D_todos_obrigatorios", str(ps)[:120])
        chk(all(c in ps[6].get("passo", "") for c in CORRETORES),
            "D_corretores_no_passo_7", str(ps[6:7]))
        n += 6
        # E. 50000: input gigante estoura por 45000
        f50k = raiz / "prompt-50000.txt"
        f50k.write_text("e" * 50000, encoding="utf-8")
        rc, out, _ = _run(["medir", str(f50k)])
        chk(rc == 0 and out.get("chars") == 50000 and out.get("excedente") == 45000,
            "E_50k_estoura_45000", f"rc={rc} out={out}")
        n += 1
        # F. stdin
        rc, out, _ = _run(["medir", "-"], stdin_data="x" * 350)
        chk(rc == 0 and out.get("chars") == 350 and out.get("fonte") == "stdin",
            "F_stdin_350", f"rc={rc} out={out}")
        n += 1
        # G. fonte ausente => exit 2 tipado
        rc, out, _ = _run(["medir", str(raiz / "nao-existe.md")])
        chk(rc == 2 and out.get("ok") is False and out.get("acao") == "erro"
            and str(out.get("motivo", "")).startswith("fonte_ausente"),
            "G_fonte_ausente_exit2", f"rc={rc} out={out}")
        n += 1
        # H. uso sem fonte => exit 2 tipado
        rc, out, _ = _run(["medir"])
        chk(rc == 2 and out.get("ok") is False, "H_uso_exit2", f"rc={rc} out={out}")
        n += 1
        # I. protocolo: checklist tipado
        rc, out, _ = _run(["protocolo"])
        chk(rc == 0 and out.get("acao") == "checklist_protocolo", "I_acao", f"rc={rc} out={out}")
        chk(out.get("passos") == _checklist(), "I_checklist_canonico", str(out)[:120])
        n += 2
        # J. determinismo: 2 execuções => stdout byte-idêntica
        rc1, _, s1 = _run(["medir", str(f101)])
        rc2, _, s2 = _run(["medir", str(f101)])
        chk(rc1 == rc2 == 0 and s1 == s2 and s1.strip() != "",
            "J_determinismo_byte_identico", f"{s1[:60]!r} != {s2[:60]!r}")
        n += 1
        # K. barreira GBNF: campo estranho => exit 3 e NADA na stdout
        spec = importlib.util.spec_from_file_location("gp10k_mod_barreira", str(BASE / "mecanica.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_b = mod.emitir({"comando": "hack", "ok": True, "chars": 0, "teto": TETO,
                               "estourou": False, "excedente": 0, "acao": "erro",
                               "campo_estranho": 1})
        chk(rc_b == 3 and buf.getvalue() == "",
            "K_barreira_exit3_nada_na_stdout", f"rc={rc_b} out={buf.getvalue()[:80]!r}")
        n += 1
    except AssertionError as e:
        return _falha_smoke(f"assert:{e}", raiz)

    if carregar_grammar() is None:
        return _falha_smoke("compilador_r2_indisponivel (h3-cost-gate)", raiz)

    print(f"smoke fixture (evidência): {raiz}", file=sys.stderr)
    obj = {"comando": "smoke", "ok": True, "chars": 0, "teto": TETO,
           "estourou": False, "excedente": 0, "acao": "smoke_ok",
           "motivo": f"smoke_ok:{n}_asserts_verdes",
           "detalhes": [str(raiz),
                        "fronteiras 4900/5000/5001/5100/50000 + stdin + exit2 + exit3 + determinismo"]}
    return emitir(obj)


# ── CLI ────────────────────────────────────────────────────────────────────────

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="guardrail-prompt-10k/mecanica.py",
        description="Regra R110: input prompt inicial <= 5000 caracteres "
                    "(veredito tipado determinístico, zero LLM)")
    sub = ap.add_subparsers(dest="comando", required=True)
    p_m = sub.add_parser("medir", help="mede chars do prompt: medir <arquivo|->")
    p_m.add_argument("fonte", nargs="?", default=None,
                     help="arquivo com o prompt, ou '-' para stdin")
    sub.add_parser("protocolo", help="checklist tipado da compressão assistida (8 passos)")
    p_c = sub.add_parser("cadeia", help="QUINTETO COGNITIVO (R111): 5 elos no input/saída")
    p_c.add_argument("--lado", choices=["entrada", "saida"], default="entrada")
    p_c.add_argument("--arquivo"); p_c.add_argument("--dry-run", action="store_true")
    sub.add_parser("smoke", help="auto-teste com fixture em /tmp (fronteiras 9.9k/10.1k/50k)")
    a = ap.parse_args(argv)
    if a.comando == "medir":
        return cmd_medir(a)
    if a.comando == "protocolo":
        return cmd_protocolo(a)
    if a.comando == "cadeia":
        import importlib.util as _iu
        _sp = _iu.spec_from_file_location("gp10k_cadeia", BASE / "cadeia.py")
        _mod = _iu.module_from_spec(_sp); _sp.loader.exec_module(_mod)
        _argv = ["--lado", a.lado] + (["--arquivo", a.arquivo] if a.arquivo else []) + (["--dry-run"] if a.dry_run else [])
        return _mod.main(_argv)
    return cmd_smoke(a)


if __name__ == "__main__":
    sys.exit(main())
