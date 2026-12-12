#!/usr/bin/env python3
# rea-decompilacao-binaria — wrapper deterministico do CLI REA staged (R85/R77/R29)
# Quarteto R91: SKILL.md + gabarito.json + mecanica.py + schema.gbnf (ignicao).
# Compilador GBNF IMPORTADO de h3-cost-gate (R2 — recurso unico global).
# Stdlib pura, zero LLM no veredito, zero deps. Gates fail-closed:
#   alvo-local-apenas (URL/fora da raiz => recusa), capabilities check ANTES,
#   saida auto-gateada contra schema.gbnf (violacao => exit 3, nada solto).
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
SCHEMA_GBNF = BASE / "schema.gbnf"
GABARITO = BASE / "gabarito.json"
GBNF_COMPILADOR = BASE.parent / "h3-cost-gate" / "mecanica.py"  # R2

REA_BIN = Path("{{WORKSPACE}}/modelos LLM/rea-agents/node_modules/.bin/rea")
RAIZ_LOCAL = Path("{{DATA_DISK}}")          # gate alvo-local-apenas (REA-absorcao.md F2)
ESQUEMAS_REMOTOS = ("http://", "https://", "ftp://", "ssh://")
TIMEOUT_CAPABILITIES = 120
TIMEOUT_ANALYZE = 600

COMANDOS = ("capabilities", "analisar", "smoke")
ACOES = ("capabilities_listadas", "evidencia_emitida",
         "recusado_alvo_remoto", "recusado_fora_da_raiz", "recusado_alvo_ausente",
         "recusado_bin_ausente", "smoke_ok", "smoke_falhou", "erro")
CAMPOS = ("exit_status", "comando", "ok", "acao", "detalhes")


class SaidaInvalida(ValueError):
    """Violacao do proprio contrato (fail-closed -> exit 3, nada impresso)."""


# ── barreira GBNF (compilador importado de h3-cost-gate, R2) ──────────────────

def carregar_grammar():
    """-> Grammar | None. None = compilador R2 indisponivel (fail-closed no emitir)."""
    try:
        spec = importlib.util.spec_from_file_location("rea_gbnf_compilador", GBNF_COMPILADOR)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.compilar_grammar(SCHEMA_GBNF.read_text(encoding="utf-8"))
    except Exception:
        return None


def validar_std(obj):
    """Validador stdlib estrito: espelho da gramatica + invariantes da skill."""
    if not isinstance(obj, dict):
        return False, "saida_nao_e_objeto"
    if tuple(obj.keys()) != CAMPOS:
        return False, "campos_exatos_esperados:%s" % (tuple(obj.keys()),)
    if obj["exit_status"] not in (0, 1, 2, 3):
        return False, "exit_status_invalido:%r" % (obj["exit_status"],)
    if obj["comando"] not in COMANDOS:
        return False, "comando_invalido:%r" % (obj["comando"],)
    if not isinstance(obj["ok"], bool):
        return False, "ok_nao_e_boolean"
    if obj["acao"] not in ACOES:
        return False, "acao_invalida:%r" % (obj["acao"],)
    det = obj["detalhes"]
    if not isinstance(det, list) or any(not isinstance(s, str) for s in det):
        return False, "detalhes_nao_e_lista_de_strings"
    for s in det:
        if any(ord(c) < 0x20 for c in s):
            return False, "detalhe_com_char_de_controle"
    return True, ""


def emitir(obj) -> int:
    """Valida (stdlib -> GBNF) e imprime 1 linha JSON. Violacao -> exit 3, nada solto."""
    ok, motivo = validar_std(obj)
    if not ok:
        print("erro: violacao do contrato stdlib (exit 3): %s" % motivo, file=sys.stderr)
        return 3
    grammar = carregar_grammar()
    if grammar is None:
        print("erro: compilador GBNF (h3-cost-gate) indisponivel — saida NAO emitida (exit 3)",
              file=sys.stderr)
        return 3
    linha = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    if not grammar.match(linha):
        print("erro: saida viola schema.gbnf — nada solto na stdout (exit 3)", file=sys.stderr)
        return 3
    print(linha)
    return 0


def fechar(obj) -> int:
    """Emite (auto-gate) e propaga o exit_status SEMANTICO no processo.

    emitir devolve o rc da EMISSAO (0 ok / 3 violacao); o contrato da casa
    exige exit_status explicito (0/1) no processo. Bug medido 2026-10-13:
    c1/c2 emitiam exit_status:1 no JSON mas o processo exitava 0.
    """
    rc = emitir(obj)
    return rc if rc != 0 else obj["exit_status"]


def _saida(comando, ok, acao, detalhes, status):
    return {"exit_status": status, "comando": comando, "ok": ok,
            "acao": acao, "detalhes": detalhes}


# ── gates fail-closed ─────────────────────────────────────────────────────────

def gate_bin():
    """REA staged presente e executavel — capabilities check ANTES de tudo."""
    return REA_BIN.exists() and os_access_x(REA_BIN)


def os_access_x(p):
    import os
    return os.access(str(p), os.X_OK)


def gate_alvo(alvo):
    """-> (Path resolvido, None) | (None, acao_da_recusa). Alvo-local-apenas."""
    a = (alvo or "").strip()
    low = a.lower()
    if any(low.startswith(s) for s in ESQUEMAS_REMOTOS):
        return None, "recusado_alvo_remoto"
    try:
        p = Path(a).resolve(strict=False)
    except Exception:
        return None, "recusado_alvo_ausente"
    if not p.exists():
        return None, "recusado_alvo_ausente"
    if not str(p).startswith(str(RAIZ_LOCAL) + "/"):
        return None, "recusado_fora_da_raiz"
    return p, None


# ── rea ao vivo (subprocess real, capturado) ──────────────────────────────────

def rea_capabilities():
    """-> (texto_stdout, rc) | (None, motivo). Engine executa codigo real no host."""
    try:
        r = subprocess.run([str(REA_BIN), "capabilities"], capture_output=True,
                           text=True, timeout=TIMEOUT_CAPABILITIES)
        return r.stdout, r.returncode
    except subprocess.TimeoutExpired:
        return None, "timeout_capabilities"
    except Exception as e:
        return None, "erro_subprocess:%s" % type(e).__name__


def parse_capabilities(texto):
    """Parser deterministico SO da secao `capabilities[N]:` (sem YAML dep).

    O output ao vivo tem OUTRAS secoes nivel-0 (analysis_provider_candidates,
    server_identity...) que tambem listam `- operation:` — sem este recorte o
    parser contaria 59 entradas em vez das 18 capabilities (medido 2026-10-13).
    """
    ops = {}
    na_secao = False
    corrente = None
    for ln in texto.splitlines():
        if ln and not ln[0].isspace():          # nivel-0: abre/fecha secao
            na_secao = ln.startswith("capabilities[")
            corrente = None
            continue
        s = ln.strip()
        if not na_secao:
            continue
        if s.startswith("- operation:"):
            corrente = s[len("- operation:"):].strip()
            ops[corrente] = None
        elif s.startswith("available:") and corrente:
            ops[corrente] = s[len("available:"):].strip() == "true"
    return ops


# ── comandos ──────────────────────────────────────────────────────────────────

def cmd_capabilities():
    if not gate_bin():
        return fechar(_saida("capabilities", False, "recusado_bin_ausente",
                            ["bin_staged_ausente:%s" % REA_BIN], 1))
    texto, rc = rea_capabilities()
    if texto is None:
        return fechar(_saida("capabilities", False, "erro", [rc], 1))
    ops = parse_capabilities(texto)
    disp = sum(1 for v in ops.values() if v)
    det = ["operacoes:%d" % len(ops), "disponiveis:%d" % disp,
           "indisponiveis:%d" % (len(ops) - disp), "rea_exit:%d" % rc,
           "fonte:rea capabilities ao vivo (staged 6.4.0)"]
    return fechar(_saida("capabilities", bool(ops), "capabilities_listadas", det, 0))


def cmd_analisar(alvo):
    if not gate_bin():
        return fechar(_saida("analisar", False, "recusado_bin_ausente",
                            ["bin_staged_ausente:%s" % REA_BIN], 1))
    p, recusa = gate_alvo(alvo)
    if recusa:
        return fechar(_saida("analisar", False, recusa,
                            ["alvo:%s" % alvo, "gate:alvo-local-apenas (REA-absorcao.md F2)"], 1))
    try:
        r = subprocess.run([str(REA_BIN), "analyze", str(p)], capture_output=True,
                           text=True, timeout=TIMEOUT_ANALYZE)
    except subprocess.TimeoutExpired:
        return fechar(_saida("analisar", False, "erro",
                             ["timeout_analyze:%ds" % TIMEOUT_ANALYZE, "alvo:%s" % p.name], 1))
    evid = Path(str(p) + ".rea-analysis.txt")
    bruto = (r.stdout or "") + "\n" + (r.stderr or "")
    evid.write_text(bruto, encoding="utf-8")
    det = ["alvo:%s" % p.name, "evidencia_bruta:%s" % evid.name,
           "rea_exit:%d" % r.returncode, "bytes_evidencia:%d" % len(bruto),
           "nota:analise bruta salva como irma do alvo; este JSON e o veredito tipado"]
    ok = r.returncode == 0
    return fechar(_saida("analisar", ok, "evidencia_emitida", det, 0 if ok else 1))


def cmd_smoke():
    det = []
    grammar = carregar_grammar()
    if grammar is None:
        return fechar(_saida("smoke", False, "smoke_falhou",
                             ["gbnf_nao_compilou (compilador h3-cost-gate R2)"], 1))
    det.append("gbnf_compilado")
    try:
        gab = json.loads(GABARITO.read_text(encoding="utf-8"))
        assert "feature" in gab and "allow" in gab and "deny" in gab
        det.append("gabarito_parseavel")
    except Exception:
        return fechar(_saida("smoke", False, "smoke_falhou", ["gabarito_invalido"], 1))
    if not gate_bin():
        return fechar(_saida("smoke", False, "smoke_falhou",
                             ["gbnf_compilado", "gabarito_parseavel",
                              "bin_staged_ausente:%s" % REA_BIN], 1))
    det.append("bin_staged_presente")
    texto, rc = rea_capabilities()
    if texto is None:
        return fechar(_saida("smoke", False, "smoke_falhou", det + [rc], 1))
    ops = parse_capabilities(texto)
    if not ops:
        return fechar(_saida("smoke", False, "smoke_falhou",
                             det + ["capabilities_nao_parsearam"], 1))
    det.append("capabilities_reais_parseadas:%d_operacoes" % len(ops))
    return fechar(_saida("smoke", True, "smoke_ok", det, 0))


def main(argv):
    if len(argv) < 2 or argv[1] not in COMANDOS:
        print("uso: mecanica.py <capabilities|analisar <alvo-local>|smoke>", file=sys.stderr)
        return 2
    cmd = argv[1]
    try:
        if cmd == "capabilities":
            return cmd_capabilities()
        if cmd == "analisar":
            return cmd_analisar(argv[2] if len(argv) > 2 else "")
        return cmd_smoke()
    except SaidaInvalida as e:
        print("erro: %s" % e, file=sys.stderr)
        return 3
    except Exception as e:
        return fechar(_saida(cmd, False, "erro",
                             ["excecao:%s" % type(e).__name__], 1))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
