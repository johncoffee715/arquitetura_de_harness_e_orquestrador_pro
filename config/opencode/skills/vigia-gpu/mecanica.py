#!/usr/bin/env python3
"""mecanica pura do vigia-gpu — thresholds, classificação, evidência."""

from __future__ import annotations

from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Thresholds (calibrados nos dados reais da casa, 17/10/2026)
# Fonte: gabarito.json seção thresholds (leitura real do arquivo)
# ---------------------------------------------------------------------------
THRESHOLDS = {
    # vcore cut: sclk cai abaixo de 1000 MHz sob carga
    "sclk_min_mhz": 1000.0,
    "power_carga_min_w": 50.0,      # PPT >= 50W indica carga real (proxy)
    "gpu_use_min_pct": 10,          # abaixo disso = idle, não alerta vcore
    # thermal: junction temp
    "temp_junction_warn_c": 90.0,
    "temp_junction_crit_c": 100.0,
    "temp_edge_crit_c": 95.0,
    "temp_mem_crit_c": 90.0,
    # VRAM saturation (leak): used > 80% com GPU use < 10%
    "vram_sat_pct": 80.0,
    # power: PPT > 300W (cap é 350W) → warning
    "power_warn_w": 300.0,
    "power_crit_w": 340.0,
    # power_vs_cap: PPT >= 95% cap ⇒ aviso; >= cap ⇒ crítico
    "power_vs_cap_aviso_pct": 95.0,
    # UMC/SMU journal: flood acima de 10 ⇒ alerta
    "umc_smu_flood_limiar": 10,
}


def _leitura_ou_none(hw: dict, chave: str) -> float | None:
    """Devolve o valor se presente; None se ausente."""
    v = hw.get(chave)
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def classify(evidence: dict) -> list[dict]:
    """Classifica a evidência em lista de alertas (pode ser vazia)."""
    alertas = []
    hw = evidence.get("hwmon", {})
    vram = evidence.get("vram", {})
    gpu_use = evidence.get("gpu_use_pct")
    pci_errors = evidence.get("pci_errors", [])
    umc_smu_count = evidence.get("umc_smu_count")
    fonte_indisponivel = evidence.get("fonte_indisponivel", False)

    # ------------------------------------------------------------------
    # 1. vcore cut: sclk baixo sob carga (PPT ≥ 50W = proxy de carga real)
    # ------------------------------------------------------------------
    sclk = _leitura_ou_none(hw, "sclk_mhz")
    power = _leitura_ou_none(hw, "power_w")
    under_load = power is not None and power >= THRESHOLDS["power_carga_min_w"]
    if (sclk is not None and sclk > 0
            and sclk < THRESHOLDS["sclk_min_mhz"] and under_load):
        alertas.append({
            "modo": "vcore_dip",
            "severidade": "critico",
            "sinal": f"sclk={sclk:.0f} MHz < {THRESHOLDS['sclk_min_mhz']:.0f} MHz "
                     f"sob carga (PPT={power:.0f}W)",
            "acao": "verificar thermal/power, reduzir carga",
        })

    # ------------------------------------------------------------------
    # 2. thermal (junction, edge, mem)
    # ------------------------------------------------------------------
    tj = _leitura_ou_none(hw, "temp_junction_c")
    te = _leitura_ou_none(hw, "temp_edge_c")
    tm = _leitura_ou_none(hw, "temp_mem_c")

    if tj is not None and tj >= THRESHOLDS["temp_junction_crit_c"]:
        alertas.append({
            "modo": "thermal",
            "severidade": "critico",
            "sinal": f"junction={tj:.0f}°C >= {THRESHOLDS['temp_junction_crit_c']:.0f}°C",
            "acao": "reduzir carga imediatamente, verificar cooling",
        })
    elif tj is not None and tj >= THRESHOLDS["temp_junction_warn_c"]:
        alertas.append({
            "modo": "thermal",
            "severidade": "aviso",
            "sinal": f"junction={tj:.0f}°C >= {THRESHOLDS['temp_junction_warn_c']:.0f}°C",
            "acao": "monitorar, reduzir se subir",
        })

    if te is not None and te >= THRESHOLDS["temp_edge_crit_c"]:
        alertas.append({
            "modo": "thermal_edge",
            "severidade": "critico",
            "sinal": f"edge={te:.0f}°C >= {THRESHOLDS['temp_edge_crit_c']:.0f}°C",
            "acao": "verificar cooling",
        })

    if tm is not None and tm >= THRESHOLDS["temp_mem_crit_c"]:
        alertas.append({
            "modo": "thermal_mem",
            "severidade": "critico",
            "sinal": f"mem={tm:.0f}°C >= {THRESHOLDS['temp_mem_crit_c']:.0f}°C",
            "acao": "verificar cooling de memória",
        })

    # ------------------------------------------------------------------
    # 3. VRAM saturation (leak): used > 80% com PPT < 50W (idle)
    # ------------------------------------------------------------------
    vram_pct = vram.get("pct")
    power_w = _leitura_ou_none(hw, "power_w")
    idle = power_w is None or power_w < THRESHOLDS["power_carga_min_w"]
    if (vram_pct is not None and vram_pct >= THRESHOLDS["vram_sat_pct"] and idle):
        alertas.append({
            "modo": "vram_saturation",
            "severidade": "critico",
            "sinal": f"VRAM {vram_pct:.1f}% usado com PPT="
                     f"{power_w if power_w is not None else 'nd'}W (idle) "
                     f"({vram.get('used_gb', 'nd')}/{vram.get('total_gb', 'nd')} GB)",
            "acao": "identificar processo com fd em /dev/dri, liberar VRAM",
        })

    # ------------------------------------------------------------------
    # 4. power_vs_cap (NOVO): PPT >= 95% cap ⇒ aviso; >= cap ⇒ crítico
    # ------------------------------------------------------------------
    cap = _leitura_ou_none(hw, "power_cap_w")
    if cap is not None and cap > 0 and power_w is not None:
        razao = power_w / cap * 100.0
        if razao >= 100.0:
            alertas.append({
                "modo": "power_vs_cap",
                "severidade": "critico",
                "sinal": f"PPT={power_w:.0f}W >= cap={cap:.0f}W ({razao:.0f}%)",
                "acao": "reduzir carga imediatamente, verificar power cap",
            })
        elif razao >= THRESHOLDS["power_vs_cap_aviso_pct"]:
            alertas.append({
                "modo": "power_vs_cap",
                "severidade": "aviso",
                "sinal": f"PPT={power_w:.0f}W >= {THRESHOLDS['power_vs_cap_aviso_pct']:.0f}% "
                         f"do cap={cap:.0f}W ({razao:.0f}%)",
                "acao": "monitorar, preparar redução de carga",
            })

    # ------------------------------------------------------------------
    # 5. power (absoluto): mantido como retrocompatível
    # ------------------------------------------------------------------
    if power_w is not None and power_w >= THRESHOLDS["power_crit_w"]:
        alertas.append({
            "modo": "power",
            "severidade": "critico",
            "sinal": f"PPT={power_w:.0f}W >= {THRESHOLDS['power_crit_w']:.0f}W",
            "acao": "reduzir carga, verificar power cap",
        })
    elif power_w is not None and power_w >= THRESHOLDS["power_warn_w"]:
        alertas.append({
            "modo": "power",
            "severidade": "aviso",
            "sinal": f"PPT={power_w:.0f}W >= {THRESHOLDS['power_warn_w']:.0f}W",
            "acao": "monitorar",
        })

    # ------------------------------------------------------------------
    # 6. PCI errors (jornal secundário)
    # ------------------------------------------------------------------
    if pci_errors:
        alertas.append({
            "modo": "pci_error",
            "severidade": "critico",
            "sinal": f"{len(pci_errors)} erro(s) PCI/amdgpu detectado(s): "
                     f"{pci_errors[0][:120]}",
            "acao": "GPU pode estar fora do barramento — verificar dmesg, "
                    "reboot pode ser necessário",
        })

    # ------------------------------------------------------------------
    # 7. UMC/SMU journal (NOVO, fonte secundária): contagem de eventos
    # ------------------------------------------------------------------
    if umc_smu_count is not None and umc_smu_count >= THRESHOLDS["umc_smu_flood_limiar"]:
        alertas.append({
            "modo": "umc_smu_journal",
            "severidade": "critico",
            "sinal": f"flood UMC/SMU no journal: {umc_smu_count} evento(s) >= "
                     f"limiar {THRESHOLDS['umc_smu_flood_limiar']}",
            "acao": "verificar dmesg/journalctl -k, HBM/UMC marginal sob ROCm",
        })

    # ------------------------------------------------------------------
    # 8. fonte secundária indisponível (nunca silêncio)
    # ------------------------------------------------------------------
    if fonte_indisponivel:
        alertas.append({
            "modo": "fonte_secundaria_indisponivel",
            "severidade": "aviso",
            "sinal": "journalctl -k e dmesg inacessíveis — detecção UMC/SMU/PCI cega",
            "acao": "verificar permissão systemd-journal / acesso a dmesg",
        })

    # ------------------------------------------------------------------
    # 9. fonte PRIMÁRIA indisponível (hwmon sysfs) — nunca OK sem evidência
    #    (GAP 18/10: hwmon ilegível produzia veredito "OK" com evidência vazia)
    # ------------------------------------------------------------------
    if evidence.get("hwmon_indisponivel", False):
        alertas.append({
            "modo": "fonte_primaria_indisponivel",
            "severidade": "aviso",
            "sinal": "hwmon sysfs ausente/ilegível — iteração sem sinal primário; "
                     "silêncio aqui seria falso verde",
            "acao": "verificar driver amdgpu/path hwmon; o loop segue vivo",
        })

    return alertas


def ler_hwmon(hwmon_dir: str) -> dict:
    """Wrapper para teste (lê do path dado). Ausente ⇒ omitido, nunca zero falso."""
    d = Path(hwmon_dir)

    def _read(key: str) -> int | None:
        p = d / key
        if p.exists():
            try:
                return int(p.read_text().strip())
            except (ValueError, OSError):
                return None
        return None

    out: dict[str, Any] = {}
    _t = _read("temp1_input")
    if _t is not None:
        out["temp_edge_c"] = _t / 1000.0
    _t = _read("temp2_input")
    if _t is not None:
        out["temp_junction_c"] = _t / 1000.0
    _t = _read("temp3_input")
    if _t is not None:
        out["temp_mem_c"] = _t / 1000.0
    _f = _read("freq1_input")
    if _f is not None:
        out["sclk_mhz"] = _f / 1e6
    _f = _read("freq2_input")
    if _f is not None:
        out["mclk_mhz"] = _f / 1e6
    _v = _read("in0_input")
    if _v is not None:
        out["vddgfx_v"] = _v / 1000.0
    _p = _read("power1_input")
    if _p is not None:
        out["power_w"] = _p / 1e6
    _c = _read("power1_cap")
    if _c is not None:
        out["power_cap_w"] = _c / 1e6
    _f = _read("fan1_input")
    if _f is not None:
        out["fan_rpm"] = _f
    return out


def ler_vram(total_gb: float, used_gb: float) -> dict:
    """Wrapper para teste (valores já em GB)."""
    pct = (used_gb / total_gb * 100) if total_gb > 0 else 0
    return {"total_gb": total_gb, "used_gb": used_gb, "pct": pct}


def ler_pci_errors_de_texto(texto: str) -> list[str]:
    """Extrai erros PCI de um texto (dmesg/journalctl)."""
    import re as _re
    errors = []
    patterns = [
        r"PCI error", r"slot reset", r"Failed to send message",
        r"GPU.*reset", r"amdgpu.*hang", r"ring.*timeout",
    ]
    for line in texto.splitlines():
        for pat in patterns:
            if _re.search(pat, line, _re.IGNORECASE):
                errors.append(line.strip())
                break
    seen = set()
    unique = []
    for e in errors:
        if e not in seen:
            seen.add(e)
            unique.append(e)
    return unique[:20]


def ler_umc_smu_de_texto(texto: str) -> int:
    """Conta eventos UMC/SMU em um texto de journal/dmesg."""
    import re as _re
    count = 0
    for line in texto.splitlines():
        if _re.search(
            r"correctable|uncorrectable|UMC|SMU|Failed to send message",
            line, _re.IGNORECASE,
        ):
            count += 1
    return count
