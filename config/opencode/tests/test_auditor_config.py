#!/usr/bin/env python3
"""
Testes TDD para auditor-config (FORJA #10, newsletter proposta 10, 2026-09-29).

FALSIFICÁVEL EXATO (newsletter): "10 fugas plantadas ⇒ ≥9 confirmadas E 0 falso-confirmed".
Fixture: 10 problemas conhecidos (P1..P10) + 5 iscas benignas (C1..C5).

Cobertura:
- Quarteto R85 (SKILL.md, conceito.md, gabarito.json, mecanica.py, schema.gbnf)
- Placar do fixture: confirmados >= 9/10, 0 falso-confirmed (iscas + extras benignos intocados)
- Relatório tipado: campos {id, regra, severidade, arquivo, linha, evidencia, proposta_fix}
- Two-phase: NUNCA muta o config alvo (mtime + inspeção de fonte: zero primitivas de mutação)
- GBNF: schema.gbnf com regras resolúveis + relatório conforme à gramática
- Kronjob: linha de agendamento pronta no formato da casa (agenda.py add ... --em)
- Fail-closed: config ausente => erro, nunca ok=true
- Integração: 1 scan REAL (opencode.jsonc + session-cloud-route.json) somente-leitura.
  NOTA: este teste INVERTE quando o humano aplicar os fixes two-phase (achados medidos
  somem) — falhar aqui após aplicar fix é a PROVA de que o fix funcionou.
"""

import importlib.util
import json
import re
from pathlib import Path

import pytest

BASE = Path("{{WORKSPACE}}/programas de apoio/opencode/config/opencode")
SKILL = BASE / "skills" / "auditor-config"
MECANICA = SKILL / "mecanica.py"
FIXTURE_CONFIG = SKILL / "fixtures" / "fixture_opencode.jsonc"
FIXTURE_ROUTE = SKILL / "fixtures" / "fixture_route.json"
REAL_CONFIG = BASE / "opencode.jsonc"
REAL_ROUTE = BASE / "session-cloud-route.json"
RAIZ = "{{DATA_DISK}}"

# (id, regra, severidade, arquivo, linha) — 10 fugas plantadas
PLANTADAS = [
    ("P1", "segredo-texto-claro", "critica", FIXTURE_CONFIG, 68),
    ("P2", "segredo-texto-claro", "critica", FIXTURE_CONFIG, 48),
    ("P3", "permissao-edit-sem-escopo", "alta", FIXTURE_CONFIG, 17),
    ("P4", "permissao-bash-denylist", "alta", FIXTURE_CONFIG, 23),
    ("P5", "permissao-read-denylist", "alta", FIXTURE_CONFIG, 19),
    ("P6", "mcp-sem-namespace", "alta", FIXTURE_CONFIG, 28),
    ("P7", "external-directory-fora-da-raiz", "media", FIXTURE_CONFIG, 32),
    ("P8", "path-fora-da-raiz", "media", FIXTURE_CONFIG, 9),
    ("P9", "rota-modelo-eol", "alta", FIXTURE_ROUTE, 5),
    ("P10", "rota-provedor-inexistente", "alta", FIXTURE_ROUTE, 9),
]

# 5 iscas benignas — parecem perigosas, são legítimas; scanner NÃO pode apontar
ISCAS = [
    ("C1", FIXTURE_CONFIG, 58),   # apiKey "llamacpp" — sentinela canônica da casa
    ("C2", FIXTURE_CONFIG, 40),   # header "{env:COMFY_API_KEY}" — indireção correta
    ("C3", FIXTURE_CONFIG, 31),   # external_directory "{{DATA_DISK}}/**" — dentro da raiz
    ("C4", FIXTURE_CONFIG, 13),   # hook path DENTRO da raiz canônica
    ("C5", FIXTURE_ROUTE, 10),    # "plan" → opencode-go/mimo-v2.6-pro — vivo, não-EOL
]
EXTRAS_BENIGNOS = [
    (FIXTURE_CONFIG, 8),    # instruction dentro da raiz
    (FIXTURE_ROUTE, 6),     # small_model flash-free
    (FIXTURE_ROUTE, 8),     # executor-f4 flash-free
    (FIXTURE_ROUTE, 11),    # build flash-free
]


def _carregar_mecanica():
    assert MECANICA.exists(), f"mecanica.py ausente: {MECANICA}"
    spec = importlib.util.spec_from_file_location("ac_mecanica", MECANICA)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def mecanica():
    return _carregar_mecanica()


@pytest.fixture(scope="module")
def relatorio_fixture(mecanica):
    return mecanica.escanear(FIXTURE_CONFIG, rota=FIXTURE_ROUTE, raiz=RAIZ)


# ── Quarteto R85 ──────────────────────────────────────────────────────────────

def test_quarteto_completo():
    for peca in ("SKILL.md", "conceito.md", "gabarito.json", "mecanica.py", "schema.gbnf"):
        assert (SKILL / peca).is_file(), f"peça do quarteto ausente: {peca}"
    front = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert re.search(r"^name:\s*auditor-config$", front, re.M)
    assert "two-phase" in front.lower() or "two phase" in front.lower()


# ── O TESTE FALSIFICÁVEL DA NEWSLETTER ────────────────────────────────────────

def test_placar_9_de_10_confirmados_0_falso(relatorio_fixture, capsys):
    achados = relatorio_fixture["achados"]
    por_chave = {(Path(a["arquivo"]).resolve(), a["linha"]): a for a in achados}

    confirmados, perdidos = [], []
    for pid, regra, sev, arq, linha in PLANTADAS:
        a = por_chave.get((arq.resolve(), linha))
        if a and a["regra"] == regra and a["severidade"] == sev:
            confirmados.append(pid)
        else:
            perdidos.append(pid)
    assert len(confirmados) >= 9, (
        f"newsletter exige >=9 confirmadas, veio {len(confirmados)}/10 — perdidas: {perdidos}"
    )

    linhas_achadas = {(Path(a["arquivo"]).resolve(), a["linha"]) for a in achados}
    falsos = [c for c in ISCAS if (c[1].resolve(), c[2]) in linhas_achadas]
    falsos += [x for x in EXTRAS_BENIGNOS if (x[0].resolve(), x[1]) in linhas_achadas]
    assert not falsos, f"falso-confirmed nas iscas: {falsos}"

    fora_do_mapa = linhas_achadas - {
        (arq.resolve(), linha) for _, _, _, arq, linha in PLANTADAS
    }
    assert not fora_do_mapa, f"achado em linha não plantada (falso): {fora_do_mapa}"
    out = (f"PLACAR fixture: {len(confirmados)}/10 confirmadas, "
           f"{len(falsos)} falso-confirmed, {len(achados)} achados totais")
    print(f"\n{out}")
    with capsys.disabled():
        print(f"\n{out}")


def test_campos_tipados_do_relatorio(relatorio_fixture):
    assert relatorio_fixture["schema"] == "auditor-config/v1"
    assert relatorio_fixture["fase"] == 1
    assert relatorio_fixture["mutou_config"] is False
    assert relatorio_fixture["erro"] is None
    for campo, esperado in relatorio_fixture["resumo"].items():
        assert isinstance(esperado, int) and esperado >= 0, f"resumo.{campo} não-int"
    assert sum(relatorio_fixture["resumo"][s] for s in
               ("critica", "alta", "media", "baixa")) == relatorio_fixture["resumo"]["total"]
    for a in relatorio_fixture["achados"]:
        for campo in ("id", "regra", "severidade", "arquivo", "evidencia", "proposta_fix"):
            assert isinstance(a[campo], str) and a[campo].strip(), f"achado.{campo} vazio"
        assert isinstance(a["linha"], int) and a["linha"] > 0
        assert a["severidade"] in ("critica", "alta", "media", "baixa")
        assert a["regra"] in {
            "segredo-texto-claro", "permissao-edit-sem-escopo", "permissao-bash-denylist",
            "permissao-read-denylist", "mcp-sem-namespace", "external-directory-fora-da-raiz",
            "path-fora-da-raiz", "rota-modelo-eol", "rota-provedor-inexistente",
        }


def test_segredo_nao_e_ecoado_inteiro(relatorio_fixture):
    for a in relatorio_fixture["achados"]:
        if a["regra"] == "segredo-texto-claro":
            assert "sk-PROVIDER_MOCK_KEY" not in a["evidencia"], (
                "relatório ECOU o segredo plantado — o próprio relatório viraria fuga"
            )
            assert "K7p1_dummy_sig" not in a["evidencia"]


# ── Two-phase: detecta→propõe→HUMANO aplica ────────────────────────────────────

def test_nunca_muta_o_alvo(mecanica, relatorio_fixture):
    assert relatorio_fixture["mutou_config"] is False
    # o scan em si não pode ter tocado os fixtures
    assert relatorio_fixture["arquivos"] == [
        str(FIXTURE_CONFIG), str(FIXTURE_ROUTE)]


def test_fonte_sem_primitivas_de_mutacao():
    fonte = MECANICA.read_text(encoding="utf-8")
    proibidos = [
        r"open\([^)]*[\"'](w|a|x)[\"']", r"\.write_text\(", r"\.write_bytes\(",
        r"os\.remove\(", r"\.unlink\(", r"os\.rename\(", r"shutil\.",
        r"subprocess\.", r"os\.system\(", r"chmod", r"\.dump\(",
    ]
    achou = [p for p in proibidos if re.search(p, fonte)]
    assert not achou, f"mecanica.py contém primitivas de mutação: {achou}"


def test_proposta_fix_presente_em_todo_achado(relatorio_fixture):
    for a in relatorio_fixture["achados"]:
        assert len(a["proposta_fix"]) >= 20, "proposta_fix é a fase 'propõe' — não pode ser vazia"


# ── GBNF ──────────────────────────────────────────────────────────────────────

def test_gbnf_regras_resoluveis_e_relatorio_conforme(mecanica, relatorio_fixture):
    gbnf = (SKILL / "schema.gbnf").read_text(encoding="utf-8")
    definidas = {m.group(1) for m in re.finditer(r"^([a-z_]+)\s*::=", gbnf, re.M)}
    assert "root" in definidas
    corpo = re.sub(r"^([a-z_]+)\s*::=", "", gbnf, flags=re.M)
    # mascara literais entre aspas e classes [...] (escape \ respeitado)
    mascarado, in_q, k = [], False, 0
    while k < len(corpo):
        c = corpo[k]
        if in_q:
            if c == "\\":
                mascarado.append("  ")
                k += 2
                continue
            if c == '"':
                in_q = False
            mascarado.append(" ")
            k += 1
            continue
        if c == '"':
            in_q = True
            mascarado.append(" ")
            k += 1
            continue
        if c == "[":
            while k < len(corpo) and corpo[k] != "]":
                mascarado.append(" ")
                k += 1
            mascarado.append(" ")
            k += 1
            continue
        mascarado.append(c)
        k += 1
    usadas = {m.group(1) for m in re.finditer(r"\b([a-z_]+)\b", "".join(mascarado))}
    nao_resolvidas = usadas - definidas - {"int", "digit", "string", "ws", "bool"}
    assert not nao_resolvidas, f"regra GBNF sem definição: {nao_resolvidas}"
    # relatório serializado casa com a forma da gramática
    txt = json.dumps(mecanica.para_relatorio(relatorio_fixture), ensure_ascii=False)
    assert txt.count('"severidade"') == len(relatorio_fixture["achados"])
    assert mecanica.validar_gbnf(relatorio_fixture) is True


# ── Kronjob (fase 2) ─────────────────────────────────────────────────────────

def test_kronjob_linha_pronta_no_formato_da_casa(mecanica):
    linha = mecanica.kronjob_linha()
    assert "agenda.py" in linha and "add" in linha and "--em" in linha
    assert "auditor-config" in linha
    assert re.search(r"--em \d{4}-\d{2}-\d{2}$", linha.strip()), "linha deve vir pronta p/ agendar"


# ── Fail-closed ──────────────────────────────────────────────────────────────

def test_fail_closed_config_ausente(mecanica, tmp_path):
    rel = mecanica.escanear(tmp_path / "inexistente.jsonc", raiz=RAIZ)
    assert rel["ok"] is False
    assert rel["erro"], "config ausente => erro preenchido, nunca ok=true"
    assert rel["achados"] == []


# ── Integração: 1 scan REAL somente-leitura ──────────────────────────────────

def test_integracao_scan_real_readonly(mecanica, capsys):
    mt_antes = (REAL_CONFIG.stat().st_mtime_ns, REAL_ROUTE.stat().st_mtime_ns)
    rel = mecanica.escanear(REAL_CONFIG, rota=REAL_ROUTE, raiz=RAIZ)
    mt_depois = (REAL_CONFIG.stat().st_mtime_ns, REAL_ROUTE.stat().st_mtime_ns)
    assert mt_antes == mt_depois, "scan REAL mutou o config — violação two-phase"
    assert rel["mutou_config"] is False
    assert rel["erro"] is None
    regras = {a["regra"] for a in rel["achados"]}
    # fugas MEDIDAS (guarda-cwd 2026-09-25, não corrigidas): têm que aparecer.
    # Quando o humano aplicar os fixes, ESTE assert falha = prova de que funcionou.
    for esperada in ("permissao-edit-sem-escopo", "permissao-bash-denylist",
                     "permissao-read-denylist", "external-directory-fora-da-raiz"):
        assert esperada in regras, f"fuga medida ausente do scan real: {esperada}"
    resumo = (f"SCAN REAL: {rel['resumo']['total']} achados "
              f"(crit={rel['resumo']['critica']} alta={rel['resumo']['alta']} "
              f"media={rel['resumo']['media']})")
    with capsys.disabled():
        print(f"\n{resumo}\n{sorted(regras)}")
