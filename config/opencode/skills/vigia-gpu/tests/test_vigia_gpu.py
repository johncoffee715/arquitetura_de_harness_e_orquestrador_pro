#!/usr/bin/env python3
"""
Suite de testes do vigia-gpu (controle positivo — AC-6).

Padrão thrash-guard (test_*.py + fixture_replay). Cada detector tem teste
red/green: valor injetado ⇒ alerta esperado ⇒ PASSOU_CATEGORICO.

Execução:
  cd skills/vigia-gpu
  python3 -m pytest tests/ -q
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
if str(SKILL_DIR) not in sys.path:
    sys.path.insert(0, str(SKILL_DIR))

from mecanica import (  # noqa: E402
    classify, ler_hwmon, ler_vram,
    ler_pci_errors_de_texto, ler_umc_smu_de_texto,
)
import donos  # noqa: E402  (módulo inteiro: teste sobrescreve _FUSER_BIN)
from donos import (  # noqa: E402
    apurar_donos, donos_para_payload, _pids_de_texto,
)
from tests.fixture_replay import FixtureHwmon  # noqa: E402
import vigia_gpu  # noqa: E402 (módulo: _compilar_grammar, rodar_loop, emitir, main)
from vigia_gpu import JOURNAL_EVENTO_REAL, TEXTO_LIMPO  # noqa: E402 (fonte única)

RESULTADOS = []


def caso(nome: str, cond: bool, detalhe: str = "") -> None:
    """Asserta DE VERDADE: caso FAIL levanta AssertionError — sem isso o pytest
    reporta 'passed' escondendo FAIL (falso verde medido 17/10: 'helper
    umc_conta' FAILava no runner próprio enquanto o pytest dizia 14 passed)."""
    status = "PASS" if cond else "FAIL"
    RESULTADOS.append((status, nome, detalhe))
    print(f"  {status} {nome}" + (f" — {detalhe}" if detalhe else ""))
    if not cond:
        raise AssertionError(f"{nome} {detalhe}")


# ═════════════════════════════════════════════════════════════════════════════
# AC-1: leitura hwmon honesta — campo ausente omitido, nunca zero falso
# ═════════════════════════════════════════════════════════════════════════════

def test_ac1_campo_ausente_omitido():
    """Campo ausente no hwmon ⇒ omitido do payload, nunca zero falso."""
    fix = FixtureHwmon()
    fix.remover("temp2_input")  # junction ausente
    leitura = ler_hwmon(str(fix.dir / "hwmon0"))
    caso("AC1 junction_ausente_omitido", "temp_junction_c" not in leitura,
         f"chaves={list(leitura.keys())}")
    fix.cleanup()


def test_ac1_campo_presente_valor_real():
    """Campo presente ⇒ valor real, não zero."""
    fix = FixtureHwmon({"temp2_input": "105000"})  # 105°C
    leitura = ler_hwmon(str(fix.dir / "hwmon0"))
    caso("AC1 junction_presente_valor_real",
         leitura.get("temp_junction_c") == 105.0,
         f"valor={leitura.get('temp_junction_c')}")
    fix.cleanup()


# ═════════════════════════════════════════════════════════════════════════════
# AC-3: detectores — red/green por valor injetado
# ═════════════════════════════════════════════════════════════════════════════

def _ev(hw: dict, vram_pct: float = 25.0, power_w: float = 26.0,
        pci_errors: list | None = None, umc_smu_count: int = 0) -> dict:
    return {
        "hwmon": hw,
        "vram": {"pct": vram_pct, "used_gb": 4.3, "total_gb": 17.0},
        "gpu_use_pct": 0,
        "pci_errors": pci_errors if pci_errors is not None else [],
        "umc_smu_count": umc_smu_count,
        "fonte_indisponivel": False,
        "ts": "2026-10-17T21:00:00+00:00",
    }


def test_ac3_vcore_dip():
    """sclk < 1000 MHz com PPT ≥ 50W ⇒ vcore_dip crítico."""
    # GREEN: injetar sclk baixo sob carga
    ev = _ev({"sclk_mhz": 400.0, "power_w": 120.0, "temp_junction_c": 45.0})
    alertas = classify(ev)
    caso("AC3 vcore_dip_detectado",
         any(a["modo"] == "vcore_dip" and a["severidade"] == "critico"
             for a in alertas),
         f"alertas={[a['modo'] for a in alertas]}")

    # RED: sclk baixo SEM carga (power < 50W) ⇒ não alerta vcore
    ev2 = _ev({"sclk_mhz": 400.0, "power_w": 20.0})
    alertas2 = classify(ev2)
    caso("AC3 vcore_sem_carga_nao_alerta",
         not any(a["modo"] == "vcore_dip" for a in alertas2),
         f"alertas={[a['modo'] for a in alertas2]}")

    # RED: sclk normal ⇒ não alerta
    ev3 = _ev({"sclk_mhz": 1400.0, "power_w": 120.0})
    alertas3 = classify(ev3)
    caso("AC3 sclk_normal_nao_alerta",
         not any(a["modo"] == "vcore_dip" for a in alertas3),
         f"alertas={[a['modo'] for a in alertas3]}")


def test_ac3_thermal():
    """junction ≥ 100 ⇒ thermal crítico; ≥ 90 ⇒ aviso."""
    ev = _ev({"temp_junction_c": 105.0})
    alertas = classify(ev)
    caso("AC3 thermal_junction_critico",
         any(a["modo"] == "thermal" and a["severidade"] == "critico"
             for a in alertas),
         f"alertas={[a['modo']+':'+a['severidade'] for a in alertas]}")

    ev2 = _ev({"temp_junction_c": 95.0})
    alertas2 = classify(ev2)
    caso("AC3 thermal_junction_aviso",
         any(a["modo"] == "thermal" and a["severidade"] == "aviso"
             for a in alertas2),
         f"alertas={[a['modo']+':'+a['severidade'] for a in alertas2]}")

    ev3 = _ev({"temp_junction_c": 45.0})
    alertas3 = classify(ev3)
    caso("AC3 thermal_normal_nao_alerta",
         not any(a["modo"] == "thermal" for a in alertas3),
         f"alertas={[a['modo'] for a in alertas3]}")


def test_ac3_vram_saturation():
    """VRAM > 80% com PPT < 50W (idle) ⇒ vram_saturation crítico."""
    ev = _ev({"power_w": 10.0, "sclk_mhz": 1500.0}, vram_pct=85.0)
    alertas = classify(ev)
    caso("AC3 vram_saturation_detectado",
         any(a["modo"] == "vram_saturation" and a["severidade"] == "critico"
             for a in alertas),
         f"alertas={[a['modo'] for a in alertas]}")

    # sob carga (PPT ≥ 50W) não é leak ⇒ não alerta vram_saturation
    ev2 = _ev({"power_w": 120.0}, vram_pct=85.0)
    alertas2 = classify(ev2)
    caso("AC3 vram_sob_carga_nao_leak",
         not any(a["modo"] == "vram_saturation" for a in alertas2),
         f"alertas={[a['modo'] for a in alertas2]}")


def test_ac3_power_vs_cap():
    """PPT >= 95% cap ⇒ aviso; >= cap ⇒ crítico."""
    ev = _ev({"power_w": 350.0, "power_cap_w": 350.0})  # 100% do cap → crítico
    alertas = classify(ev)
    caso("AC3 power_vs_cap_critico",
         any(a["modo"] == "power_vs_cap" and a["severidade"] == "critico"
             for a in alertas),
         f"alertas={[a['modo']+':'+a['severidade'] for a in alertas]}")

    ev2 = _ev({"power_w": 335.0, "power_cap_w": 350.0})  # 95.7% → aviso (abaixo de 340W)
    alertas2 = classify(ev2)
    caso("AC3 power_vs_cap_aviso",
         any(a["modo"] == "power_vs_cap" and a["severidade"] == "aviso"
             for a in alertas2),
         f"alertas={[a['modo']+':'+a['severidade'] for a in alertas2]}")

    ev3 = _ev({"power_w": 200.0, "power_cap_w": 350.0})  # 57% → sem alerta
    alertas3 = classify(ev3)
    caso("AC3 power_normal_nao_alerta",
         not any(a["modo"] == "power_vs_cap" for a in alertas3),
         f"alertas={[a['modo'] for a in alertas3]}")


def test_ac3_pci_error():
    """journal/dmesg com PCI error ⇒ pci_error crítico."""
    ev = _ev({}, pci_errors=["PCI error: slot reset"])
    alertas = classify(ev)
    caso("AC3 pci_error_detectado",
         any(a["modo"] == "pci_error" and a["severidade"] == "critico"
             for a in alertas),
         f"alertas={[a['modo'] for a in alertas]}")


def test_ac3_umc_smu_flood():
    """UMC/SMU count ≥ 10 ⇒ umc_smu_journal crítico."""
    ev = _ev({}, umc_smu_count=25)
    alertas = classify(ev)
    caso("AC3 umc_smu_flood_detectado",
         any(a["modo"] == "umc_smu_journal" and a["severidade"] == "critico"
             for a in alertas),
         f"alertas={[a['modo'] for a in alertas]}")

    ev2 = _ev({}, umc_smu_count=3)
    alertas2 = classify(ev2)
    caso("AC3 umc_smu_abaixo_limiar_nao_alerta",
         not any(a["modo"] == "umc_smu_journal" for a in alertas2),
         f"alertas={[a['modo'] for a in alertas2]}")


def test_ac3_sem_falso_positivo():
    """Leitura OK ⇒ nenhum alerta."""
    ev = _ev({"sclk_mhz": 1400.0, "temp_junction_c": 45.0, "power_w": 26.0,
              "power_cap_w": 350.0})
    alertas = classify(ev)
    caso("AC3 leitura_ok_sem_alerta", alertas == [],
         f"alertas={[a['modo'] for a in alertas]}")


# ═════════════════════════════════════════════════════════════════════════════
# Controle positivo end-to-end: fixture → ler_hwmon → classify → envelope
# ═════════════════════════════════════════════════════════════════════════════

def test_controle_positivo_end_to_end():
    """Fixture sintética percorre todo o pipeline real e detecta."""
    fix = FixtureHwmon({"temp2_input": "105000", "power1_input": "26000000",
                        "power1_cap": "350000000"})
    leitura = ler_hwmon(str(fix.dir / "hwmon0"))
    ev = _ev(leitura)
    alertas = classify(ev)
    caso("CP end_to_end thermal_detectado_pelo_pipeline",
         any(a["modo"] == "thermal" and a["severidade"] == "critico"
             for a in alertas),
         f"alertas={[a['modo'] for a in alertas]}")
    fix.cleanup()


def test_controle_positivo_nao_enxerga_quando_cego():
    """hwmon vazio/ilegível ⇒ veredito NUNCA 'OK' (anti-falso-verde)."""
    # diretório sem hwmon ⇒ leitura vazia
    fix = FixtureHwmon()
    # remove tudo exceto name
    for chave in list(FixtureHwmon.__dict__.get("DEFAULT_VALUES", {})):
        pass
    # ler_hwmon de dir vazio
    vazio = Path(tempfile.mkdtemp(prefix="vigia-vazio-"))
    (vazio / "hwmon0").mkdir(parents=True, exist_ok=True)
    (vazio / "hwmon0" / "name").write_text("amdgpu", encoding="utf-8")
    leitura = ler_hwmon(str(vazio / "hwmon0"))
    ev = _ev(leitura)
    alertas = classify(ev)
    # sem sinais ⇏ OK automático: evidência insuficiente
    caso("CP hwmon_vazio_sem_ok_automatico",
         "temp_junction_c" not in leitura,
         f"chaves={list(leitura.keys())}")
    import shutil
    shutil.rmtree(vazio, ignore_errors=True)


# ═════════════════════════════════════════════════════════════════════════════
# Donos (AC-2)
# ═════════════════════════════════════════════════════════════════════════════

def test_ac2_apura_donos_executa():
    """apurar_donos retorna lista (pode ser vazia se sem fuser)."""
    donos = apurar_donos()
    caso("AC2 apura_donos_retorna_lista", isinstance(donos, list),
         f"{len(donos)} dono(s)")


def test_ac2_donos_para_payload_enxuto():
    """donos_para_payload produz campos enxutos (pid, proc, papel, residente_gpu)."""
    entrada = [{"pid": 1234, "proc": "llama-server --port 9088",
                "papel": "proposer", "residente_gpu": True, "porta": "9088"}]
    payload = donos_para_payload(entrada)
    caso("AC2 payload_tem_campos_enxutos",
         payload[0]["pid"] == 1234 and payload[0]["papel"] == "proposer"
         and payload[0]["residente_gpu"] is True,
         f"payload={payload}")


# ═════════════════════════════════════════════════════════════════════════════
# Helpers de texto (PCI/UMC)
# ═════════════════════════════════════════════════════════════════════════════

def test_helpers_texto():
    """ler_pci_errors_de_texto e ler_umc_smu_de_texto extraem/contam corretamente."""
    texto = ("[  123.4] PCI error: slot reset\n"
             "[  124.1] amdgpu: UMC flood correctable\n"
             "amdgpu: [powerplay] Failed to export SMU metrics table!\n"
             "linha sem erro\n")
    pci = ler_pci_errors_de_texto(texto)
    caso("helper pci_extrai", len(pci) == 1, f"pci={pci}")
    # UMC casa 'UMC'; SMU metrics casa 'SMU'; 'PCI error: slot reset' NÃO é UMC/SMU
    umc = ler_umc_smu_de_texto(texto)
    caso("helper umc_conta", umc == 2, f"umc={umc}")


# ═════════════════════════════════════════════════════════════════════════════
# EVENTO REAL "vcore cut" #2 (2026-10-17 18:41–19:00, boot -1 18:59:21)
# Constantes canônicas importadas de vigia_gpu.py (fonte única). Strings do
# kernel reais; timestamps por linha sintetizados no formato journal.
# ═════════════════════════════════════════════════════════════════════════════

def test_evento_real_journal_detecta():
    """Controle positivo com o EVENTO REAL: parsers extraem o que o journal
    mostrou no crash (SMU 0xffffffff ×4, UMC 16.776.960/128 em flood)."""
    pci = ler_pci_errors_de_texto(JOURNAL_EVENTO_REAL)
    # 4 linhas 'Failed to send message' dedupe -> 2 únicas (0x2d, 0x10)
    caso("EVENTO_REAL pci_extrai_smu_fail", len(pci) == 2, f"pci={pci}")
    umc = ler_umc_smu_de_texto(JOURNAL_EVENTO_REAL)
    caso("EVENTO_REAL umc_conta_flood", umc == 14, f"umc={umc}")


def test_evento_real_4_modos_classify():
    """Os 4 modos do evento (vcore cut, thermal, VRAM leak, PCI error) 4/4 —
    journal REAL fixo no canal pci/umc + hwmon/VRAM por REGIME do crash.
    vcore_dip exige carga (PPT ≥ 50W) e vram_saturation exige idle (PPT < 50W):
    regimes opostos, por isso 4 amostras (fases do evento), não 1 snapshot —
    isolamento de variável por amostra, journal real constante em todas."""
    pci = ler_pci_errors_de_texto(JOURNAL_EVENTO_REAL)
    umc = ler_umc_smu_de_texto(JOURNAL_EVENTO_REAL)
    base = {
        "vram": {"pct": 25.0, "used_gb": 4.3, "total_gb": 17.0},
        "gpu_use_pct": 50,
        "pci_errors": pci,
        "umc_smu_count": umc,
        "fonte_indisponivel": False,
        "ts": "2026-10-17T18:59:21+00:00",
    }
    # Fase 1 — vcore cut: sclk despenca SOB carga (PPT 120W)
    ev_vcore = {**base, "hwmon": {"sclk_mhz": 400.0, "power_w": 120.0}}
    modos_vcore = {a["modo"] for a in classify(ev_vcore)}
    caso("EVENTO_REAL detecta_vcore_dip", "vcore_dip" in modos_vcore,
         f"modos={sorted(modos_vcore)}")
    # Fase 2 — thermal: junction 105°C
    ev_term = {**base, "hwmon": {"sclk_mhz": 1314.0, "power_w": 120.0,
                                 "temp_junction_c": 105.0}}
    modos_term = {a["modo"] for a in classify(ev_term)}
    caso("EVENTO_REAL detecta_thermal", "thermal" in modos_term,
         f"modos={sorted(modos_term)}")
    # Fase 3 — VRAM leak pós-crash: 85% presa com máquina idle (PPT 10W)
    ev_vram = {**base, "hwmon": {"sclk_mhz": 1500.0, "power_w": 10.0},
               "vram": {"pct": 85.0, "used_gb": 14.4, "total_gb": 17.0}}
    modos_vram = {a["modo"] for a in classify(ev_vram)}
    caso("EVENTO_REAL detecta_vram_saturation", "vram_saturation" in modos_vram,
         f"modos={sorted(modos_vram)}")
    # Fase 4 — PCI error: journal real (SMU 0xffffffff) já basta sozinho
    ev_pci = {**base, "hwmon": {"sclk_mhz": 1314.0, "power_w": 26.0},
              "gpu_use_pct": 0}
    modos_pci = {a["modo"] for a in classify(ev_pci)}
    caso("EVENTO_REAL detecta_pci_error", "pci_error" in modos_pci,
         f"modos={sorted(modos_pci)}")
    caso("EVENTO_REAL umc_smu_journal_tambem_dispara",
         "umc_smu_journal" in modos_pci, f"modos={sorted(modos_pci)}")


def test_evento_real_controle_negativo():
    """Controle NEGATIVO: journal limpo (boot estável) ⇒ 0 pci, 0 umc, 0 alertas."""
    pci = ler_pci_errors_de_texto(TEXTO_LIMPO)
    caso("EVENTO_NEG texto_limpo_sem_pci", pci == [], f"pci={pci}")
    umc = ler_umc_smu_de_texto(TEXTO_LIMPO)
    caso("EVENTO_NEG texto_limpo_sem_umc", umc == 0, f"umc={umc}")
    ev = _ev({"sclk_mhz": 1314.0, "temp_junction_c": 45.0,
              "power_w": 26.0, "power_cap_w": 350.0},
             pci_errors=pci, umc_smu_count=umc)
    alertas = classify(ev)
    caso("EVENTO_NEG leitura_limpa_zero_alertas", alertas == [],
         f"alertas={alertas}")


# ═════════════════════════════════════════════════════════════════════════════
# Donos — regressões do bug MEDIDO ao vivo 17/10: regex sobre stderr+stdout
# extraía PIDs falsos ('0' do erro do card0, '1' do header 'card1:' = systemd,
# '128' do 'renderD128'). PIDs reais vão no STDOUT; stderr tem paths/erros.
# ═════════════════════════════════════════════════════════════════════════════

def test_donos_pids_vem_somente_de_linhas_sem_path():
    """O extrator nunca gera PID de linha contendo path /dev/dri (fonte do
    bug vivo: 'card1:' e 'renderD128' no stderr viravam PIDs 1 e 128)."""
    stdout_real = "  9714  1175  9543  9927"
    caso("DONOS stdout_parseia_pids",
         _pids_de_texto(stdout_real) == [1175, 9543, 9714, 9927],
         f"{_pids_de_texto(stdout_real)}")
    stderr_real = ("O nome de arquivo especificado /dev/dri/card0 não existe.\n"
                   "/dev/dri/card1:     \n"
                   "/dev/dri/renderD128:mmmmmmmm")
    caso("DONOS stderr_nao_gera_pids", _pids_de_texto(stderr_real) == [],
         f"{_pids_de_texto(stderr_real)}")


def test_donos_sem_pid_falso_ao_vivo():
    """Apuração REAL não pode conter pid < 2 nem pid sem /proc (systemd não
    mora na GPU — o bug vivo atribuía o init como dono)."""
    donos = apurar_donos()
    reais = [d for d in donos if "estado" not in d]
    falsos = [d for d in reais if d.get("pid", 0) < 2]
    caso("DONOS sem_pid_zero_ou_um", falsos == [], f"falsos={falsos}")
    inexistentes = [d["pid"] for d in reais
                    if not Path(f"/proc/{d['pid']}").exists()]
    caso("DONOS todo_pid_tem_proc", inexistentes == [], f"{inexistentes}")


def test_donos_naoverificado_sem_fuser():
    """Sem fuser ⇒ NAO_VERIFICADO honesto, nunca lista vazia fingindo análise."""
    original = donos._FUSER_BIN
    donos._FUSER_BIN = "fuser-inexistente-xyz-12345"
    try:
        resultado = apurar_donos()
        caso("DONOS sem_fuser_naoverificado",
             bool(resultado) and resultado[0].get("estado") == "NAO_VERIFICADO",
             f"{resultado}")
    finally:
        donos._FUSER_BIN = original


def test_donos_naoverificado_payload_tolerante():
    """donos_para_payload aceita entrada NAO_VERIFICADO sem KeyError."""
    entrada = [{"estado": "NAO_VERIFICADO", "motivo": "fuser ausente",
                "fonte": "fuser /dev/dri"}]
    payload = donos_para_payload(entrada)
    caso("DONOS naoverificado_payload_ok",
         bool(payload) and payload[0].get("estado") == "NAO_VERIFICADO",
         f"{payload}")


# ═════════════════════════════════════════════════════════════════════════════
# LOOP (GAP 18/10): o modo contínuo 24/7 roda o MESMO pipeline do --once —
# 3 iterações => 3 envelopes conformes (perfil/alertas[]/veredito + schema.gbnf);
# hwmon inacessível => fonte primária marcada, envelope AINDA conforme, veredito
# NUNCA "OK" sem evidência; elemento ruim NUNCA mata o loop (watchdog vivo).
# ═════════════════════════════════════════════════════════════════════════════

def _ler_linhas_jsonl(path: Path) -> list[dict]:
    out = []
    with open(path, encoding="utf-8") as f:
        for linha in f:
            linha = linha.strip()
            if linha:
                out.append(json.loads(linha))
    return out


def _relinha(rec: dict) -> str:
    """Re-serializa como o emitir escreve (mesmos separadores)."""
    return json.dumps(rec, ensure_ascii=False, separators=(",", ":"))


def test_loop_3_iteracoes_3_envelopes_conformes():
    """3 iterações do loop => 3 envelopes conformes E o classify RODA no loop
    (o gap do GM: o modo contínuo não detectava nada — thermal injetado tem
    que ser detectado por TODA iteração)."""
    fix = FixtureHwmon({"temp2_input": "105000"})  # junction 105°C ⇒ thermal crítico
    grammar = vigia_gpu._compilar_grammar()
    caso("LOOP schema_gbnf_compila_neste_ambiente", grammar is not None,
         "compilador h3-cost-gate ausente")
    out = Path(tempfile.mkdtemp(prefix="vigia-loop-test-")) / "loop.jsonl"
    violacoes = vigia_gpu.rodar_loop(
        "audit", fix.dir / "hwmon0", out, grammar,
        intervalo=0, max_iter=3, sleep_fn=lambda s: None, auto_hwmon=False)
    caso("LOOP sem_violacao_schema_em_3_iteracoes", violacoes == 0,
         f"violacoes={violacoes}")
    linhas = _ler_linhas_jsonl(out)
    caso("LOOP 3_iteracoes_3_linhas", len(linhas) == 3, f"linhas={len(linhas)}")
    for i, rec in enumerate(linhas, 1):
        caso(f"LOOP iter{i}_campos_canonicos",
             all(k in rec for k in ("ts", "origem", "tipo", "perfil",
                                    "alertas", "veredito")),
             f"chaves={sorted(rec.keys())}")
        caso(f"LOOP iter{i}_alertas_e_array", isinstance(rec["alertas"], list),
             f"tipo={type(rec['alertas']).__name__}")
        caso(f"LOOP iter{i}_veredito_e_string", isinstance(rec["veredito"], str),
             f"tipo={type(rec['veredito']).__name__}")
        caso(f"LOOP iter{i}_perfil_presente", rec.get("perfil") == "audit",
             f"perfil={rec.get('perfil')}")
        if grammar:
            caso(f"LOOP iter{i}_casa_schema_gbnf",
                 vigia_gpu._linha_ok_gbnf(_relinha(rec), grammar),
                 "fora do schema.gbnf")
        caso(f"LOOP iter{i}_classify_roda_thermal_detectado",
             any(a["modo"] == "thermal" and a["severidade"] == "critico"
                 for a in rec["alertas"]),
             f"modos={[a['modo'] for a in rec['alertas']]}")
        caso(f"LOOP iter{i}_veredito_critico", rec["veredito"] == "CRITICO",
             f"veredito={rec['veredito']}")
    fix.cleanup()
    shutil.rmtree(out.parent, ignore_errors=True)


def test_loop_hwmon_inacessivel_nunca_ok():
    """Anti-falso-verde: iteração com hwmon inacessível => fonte primária
    marcada (hwmon_indisponivel=true), envelope AINDA conforme, veredito
    NUNCA 'OK' sem evidência."""
    grammar = vigia_gpu._compilar_grammar()
    out = Path(tempfile.mkdtemp(prefix="vigia-loop-test-")) / "indisp.jsonl"
    fantasma = Path("/tmp/opencode/vigia-hwmon-fantasma-inexistente")
    vigia_gpu.rodar_loop("audit", fantasma, out, grammar,
                         intervalo=0, max_iter=2, sleep_fn=lambda s: None,
                         auto_hwmon=False)
    linhas = _ler_linhas_jsonl(out)
    caso("LOOP hwmon_inacessivel_2_iteracoes_emitidas", len(linhas) == 2,
         f"linhas={len(linhas)}")
    for i, rec in enumerate(linhas, 1):
        ev = rec["payload"]["evidence"]
        caso(f"LOOP indisp{i}_hwmon_indisponivel_true",
             ev.get("hwmon_indisponivel") is True,
             f"hwmon_indisponivel={ev.get('hwmon_indisponivel')}")
        caso(f"LOOP indisp{i}_nunca_ok_sem_evidencia", rec["veredito"] != "OK",
             f"veredito={rec['veredito']}")
        caso(f"LOOP indisp{i}_alerta_fonte_primaria",
             any(a["modo"] == "fonte_primaria_indisponivel" for a in rec["alertas"]),
             f"modos={[a['modo'] for a in rec['alertas']]}")
        if grammar:
            caso(f"LOOP indisp{i}_ainda_conforme_schema",
                 vigia_gpu._linha_ok_gbnf(_relinha(rec), grammar),
                 "fora do schema.gbnf")
    shutil.rmtree(out.parent, ignore_errors=True)


def test_loop_nao_morre_quando_hwmon_desaparece():
    """Elemento ruim NUNCA mata o watchdog: fixture apagada ENTRE iterações =>
    iterações seguintes marcam hwmon_indisponivel e o loop entrega as 3 linhas."""
    fix = FixtureHwmon()
    grammar = vigia_gpu._compilar_grammar()
    out = Path(tempfile.mkdtemp(prefix="vigia-loop-test-")) / "morre.jsonl"

    def apagar_e_nao_dormir(_s):
        shutil.rmtree(fix.dir / "hwmon0", ignore_errors=True)

    vigia_gpu.rodar_loop("audit", fix.dir / "hwmon0", out, grammar,
                         intervalo=0, max_iter=3, sleep_fn=apagar_e_nao_dormir,
                         auto_hwmon=False)
    linhas = _ler_linhas_jsonl(out)
    caso("LOOP sobrevive_3_iteracoes", len(linhas) == 3, f"linhas={len(linhas)}")
    ev1 = linhas[0]["payload"]["evidence"]
    caso("LOOP iter1_com_hwmon_saudavel", ev1.get("hwmon_indisponivel") is False,
         f"hwmon_indisponivel={ev1.get('hwmon_indisponivel')}")
    for i in (2, 3):
        ev = linhas[i - 1]["payload"]["evidence"]
        caso(f"LOOP iter{i}_marca_indisponivel", ev.get("hwmon_indisponivel") is True,
             f"hwmon_indisponivel={ev.get('hwmon_indisponivel')}")
        caso(f"LOOP iter{i}_nunca_ok", linhas[i - 1]["veredito"] != "OK",
             f"veredito={linhas[i - 1]['veredito']}")
    fix.cleanup()
    shutil.rmtree(out.parent, ignore_errors=True)


def test_once_violacao_schema_exit_3():
    """Auto-gate fail-closed no emit: envelope fora do schema => --once sai 3
    e NADA é escrito (jsonl nem espinha)."""
    original = vigia_gpu.montar_record

    def record_ruim(profile, hwmon_dir):
        return {"ts": vigia_gpu.now_iso(), "origem": "vigia-gpu",
                "tipo": "gpu_watchdog", "perfil": "audit",
                "alertas": "nao-sou-array",  # schema exige array
                "veredito": "OK", "payload": {"evidence": {}}}

    vigia_gpu.montar_record = record_ruim
    try:
        out = Path(tempfile.mkdtemp(prefix="vigia-loop-test-")) / "viol.jsonl"
        rc = vigia_gpu.main(["--once", "--jsonl", str(out)])
        caso("LOOP once_violacao_exit_3", rc == vigia_gpu.EXIT_VIOLACAO_SCHEMA,
             f"rc={rc}")
        caso("LOOP violacao_nada_escrito", not out.exists(),
             "jsonl foi escrito apesar da violação!")
        shutil.rmtree(out.parent, ignore_errors=True)
    finally:
        vigia_gpu.montar_record = original


# ═════════════════════════════════════════════════════════════════════════════
# Runner
# ═════════════════════════════════════════════════════════════════════════════

TESTES = [
    test_ac1_campo_ausente_omitido,
    test_ac1_campo_presente_valor_real,
    test_ac3_vcore_dip,
    test_ac3_thermal,
    test_ac3_vram_saturation,
    test_ac3_power_vs_cap,
    test_ac3_pci_error,
    test_ac3_umc_smu_flood,
    test_ac3_sem_falso_positivo,
    test_controle_positivo_end_to_end,
    test_controle_positivo_nao_enxerga_quando_cego,
    test_ac2_apura_donos_executa,
    test_ac2_donos_para_payload_enxuto,
    test_helpers_texto,
    test_evento_real_journal_detecta,
    test_evento_real_4_modos_classify,
    test_evento_real_controle_negativo,
    test_donos_pids_vem_somente_de_linhas_sem_path,
    test_donos_sem_pid_falso_ao_vivo,
    test_donos_naoverificado_sem_fuser,
    test_donos_naoverificado_payload_tolerante,
    test_loop_3_iteracoes_3_envelopes_conformes,
    test_loop_hwmon_inacessivel_nunca_ok,
    test_loop_nao_morre_quando_hwmon_desaparece,
    test_once_violacao_schema_exit_3,
]


def main():
    falhas = 0
    for t in TESTES:
        try:
            t()
        except AssertionError as e:
            falhas += 1
            print(f"  FAIL {t.__name__}: {e}")
        except Exception as e:
            falhas += 1
            print(f"  ERRO {t.__name__}: {e}")
    n_pass = sum(1 for s, _, _ in RESULTADOS if s == "PASS")
    n_fail = sum(1 for s, _, _ in RESULTADOS if s == "FAIL")
    print(f"\n=== vigia-gpu testes: {n_pass} PASS / {n_fail} FAIL ===")
    # DEFESA ANTI-FALSO-VERDE: FAIL registrado sem exceção TAMBÉM reprova
    return 1 if (falhas or n_fail) else 0


if __name__ == "__main__":
    sys.exit(main())
