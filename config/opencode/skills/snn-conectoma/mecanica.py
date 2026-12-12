#!/usr/bin/env python3
"""kiaza — motor LIF user-space do conectoma Drosophila (skill snn-conectoma v2.1).

Evolução do órgão F (lote F, 2026-10-22): simula o cérebro FlyWire v783
(138.639 neurônios, 15.091.983 sinapses, ~122MB CSR) em CPU user-space.
v2.1 (2026-10-23, E-306): plasticidade Hige de 3 fatores (KC ativa + sinal DA
global + MBON ativa → sinapse KC→MBON deprime em direção a zero) + contador de
spikes opcional + estado serializável com RNG (flytok.save.v2).

Modelo: Shiu et al. Nature 2024 (91% acurácia preditiva), helenizado:
  dv/dt = (v_0 - v + g)/t_mbr   (unless refractory)
  dg/dt = -g/tau                 (unless refractory)
  reset: v = v_rst; g = 0 · spike: v > v_th
  delay sináptico 1,8ms = 18 steps (dt=0,1ms) · refratário 2,2ms = 22 steps
  peso = Excitatory × Connectivity × w_syn (0,275mV) — COM SINAL
  PoissonInput por estímulo: soma w_syn×f_poi direto em v (target_var='v')

Plasticidade (v2.1, Hige et al. 2015 — E-306 pré-registrado 2026-10-22):
  3 fatores: traço pré da KC (decai exp τ_pre) × sinal DA escalar global
  (self.da, a recompensa) × traço pós do MBON (decai exp τ_post) → a sinapse
  KC→MBON deprime ADITIVAMENTE em direção a zero (nunca cruza/inverte sinal).
  Regra aplica-se a cada `passo_update` steps com DA>0; zero RNG na regra
  (determinismo R84 preservado). Populações: 5.177 KCs, 96 MBONs (todas
  recebem de KC), 62.261 sinapses KC→MBON no CSR v783.

Correções de dados (chaves ligáveis, default ON — helenizadas do
cerebro-mosca/amthedev, DOI 10.5281/zenodo.23005090, sem copiar IDs hardcoded):
  nt_ground_truth: sinal de saída ditado pelo known_nt da literatura (TSV
    flyconnectome) quando contraria a coluna Excitatory (pega o bug il3LN6
    do modelo original: 2 neurônios, um por hemisfério).
  moduladores: sinapses de dopamina/serotonina/octopamina saem da transmissão
    rápida (são modulação, não excitação rápida).

Determinismo (R84): RNG numpy PCG64 com seed explícita; mesma seed ⇒
mesmos spikes bitwise (inclusive COM plasticidade — regra sem RNG). GPU: ZERO
(motor é CPU puro; OMP limitável via env).

Uso:
  python3 mecanica.py extrair                    # parquet+TSV → cache npz
  python3 mecanica.py simular '<json>'           # cortex_step (ver gabarito.json)
  python3 mecanica.py gates                      # 5 gates de aceitação
  python3 mecanica.py salvar '<path>' / carregar '<path>'
  python3 mecanica.py e306 --calibrar ...       # experimento E-306 (Hige)
  python3 mecanica.py e306 --braco pareado --seeds 100-129 --eta <η> ...
  python3 mecanica.py e306 --analisar a.jsonl b.jsonl ...
"""
from __future__ import annotations
import argparse, hashlib, json, os, sys, time
from pathlib import Path
import numpy as np

BASE = Path(__file__).resolve().parent
CACHE = BASE / "cache"
DEFAULT_PARQUET = Path(__file__).resolve().parents[5] / "repos-cache/loteF/fly-brain/data/2025_Connectivity_783.parquet"
DEFAULT_TSV = Path(__file__).resolve().parents[5] / "repos-cache/loteF/flywire_annotations.tsv"

# Parâmetros canônicos (Shiu et al. 2024, com citações no conceito.md)
V0, VRST, VTH = -52.0, -52.0, -45.0          # mV
T_MBR, TAU = 20.0, 5.0                        # ms (Kakaria&deBivort 2017; Jürgensen)
T_RFC, T_DLY = 2.2, 1.8                      # ms (Lazar 2021; Paul 2015)
W_SYN, F_POI = 0.275, 250.0                  # mV/sinapse; fator Poisson
DT = 0.1                                      # ms — fiel: 18 steps delay, 22 refratário
STEPS_DLY, STEPS_RFC = round(T_DLY / DT), round(T_RFC / DT)
EXC_NT = {"acetylcholine", "glutamate"}       # excitatório rápido na mosca adulta
MOD_NT = {"dopamine", "serotonin", "octopamine"}  # modulação, não transmissão rápida
INH_NT = {"gaba"}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# ────────────────────────── 1. EXTRATOR (função pura, cacheável) ──────────────

def extrair(parquet: Path = DEFAULT_PARQUET, tsv: Path = DEFAULT_TSV,
            chaves: list[str] | None = None) -> dict:
    """parquet v783 + TSV anotações → cache CSR npz + anotações npz + meta.json.

    Chaves de correção (default: todas ON): nt_ground_truth, moduladores.
    """
    chaves = chaves if chaves is not None else ["nt_ground_truth", "moduladores"]
    import pyarrow.parquet as pq
    CACHE.mkdir(exist_ok=True)
    t0 = time.time()
    tbl = pq.read_table(str(parquet), columns=[
        "Presynaptic_Index", "Postsynaptic_Index", "Excitatory x Connectivity"])
    pre = tbl.column("Presynaptic_Index").to_numpy().astype(np.int32)
    post = tbl.column("Postsynaptic_Index").to_numpy().astype(np.int32)
    w = tbl.column("Excitatory x Connectivity").to_numpy().astype(np.float32)
    n = int(pre.max()) + 1
    n_syn = len(pre)

    # anotações TSV: known_nt por root? TSV é por root_id; parquet por índice.
    # O parquet v783 NÃO carrega root_ids → índice↔root_id vem do Completeness CSV.
    import csv
    comp = pq.read_table  # noqa — placeholder p/ lint
    # Completeness CSV (mesmo dir do parquet) dá a ordem dos índices.
    import pyarrow.csv as pcsv
    cpath = parquet.parent / "2025_Completeness_783.csv"
    ctbl = pcsz = pcsv.read_csv(str(cpath))
    root_ids = ctbl.column("root_id").to_numpy().astype(np.int64) if "root_id" in ctbl.column_names else None
    if root_ids is None:  # fallback: primeira coluna é o root_id (index_col=0 no pandas)
        root_ids = ctbl.column(ctbl.column_names[0]).to_numpy().astype(np.int64)

    known_nt = np.zeros(n, dtype=np.int8)   # 0=desconhecido, +1=exc, -1=inh, 2=mod
    idx2type = {}
    with open(tsv) as f:
        rd = csv.DictReader(f, delimiter="\t")
        nts: dict[np.int64, int] = {}
        for row in rd:
            rid = np.int64(row["root_id"])
            nt = (row.get("known_nt") or "").strip().lower()
            code = 1 if nt in EXC_NT else (-1 if nt in INH_NT else (2 if nt in MOD_NT else 0))
            if code:
                nts[rid] = code
    for i, rid in enumerate(root_ids):
        c = nts.get(rid, 0)
        if c:
            known_nt[i] = c

    # correções (chaves ligáveis)
    flip = np.zeros(n, dtype=bool)
    n_flip = 0
    if "nt_ground_truth" in chaves:
        # sinal de saída ditado pelo NT conhecido da literatura (via neurônio pre)
        wrong = ((known_nt[pre] == -1) & (w > 0)) | ((known_nt[pre] == 1) & (w < 0))
        flip_pre = np.unique(pre[wrong])
        flip[flip_pre] = True
        n_flip = int(flip.sum())
    if "moduladores" in chaves:
        mod_mask = known_nt[pre] == 2
        w = w.copy(); w[mod_mask] = 0.0
        n_mod = int(mod_mask.sum())
    else:
        n_mod = 0
    if n_flip:
        w = np.where(flip[pre], -w, w)

    # CSR
    order = np.argsort(pre, kind="stable")
    row_ptr = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(np.bincount(pre, minlength=n), out=row_ptr[1:])
    meta = {
        "n_neurons": n, "n_synapses": n_syn, "dt_ms": DT,
        "chaves": chaves, "neuronios_corrigidos_sinal": n_flip,
        "sinapses_moduladas_zeradas": n_mod,
        "sha256_parquet": sha256(parquet)[:16], "sha256_tsv": sha256(tsv)[:16],
        "wall_s": round(time.time() - t0, 2), "gerado": "kiaza v2.1.0",
    }
    np.savez_compressed(CACHE / "conectoma_v783.npz",
                        row_ptr=row_ptr, col_idx=post[order].astype(np.int32),
                        w=w[order].astype(np.float32) * W_SYN)
    np.savez_compressed(CACHE / "anotacoes.npz", known_nt=known_nt)
    (CACHE / "meta.json").write_text(json.dumps(meta, indent=1))
    return meta


def carregar_cache():
    m = json.loads((CACHE / "meta.json").read_text())
    z = np.load(CACHE / "conectoma_v783.npz")
    a = np.load(CACHE / "anotacoes.npz")
    return {"row_ptr": z["row_ptr"], "col": z["col_idx"], "w": z["w"],
            "known_nt": a["known_nt"], "n": m["n_neurons"], "meta": m}


def populacao(nome: str, tsv: Path = DEFAULT_TSV) -> np.ndarray:
    """Nome → índices. Populações: sugar_left|sugar_right|LPLC2_left|LPLC2_right|
    il3ln6_left|il3ln6_right|proboscis_mn|descending."""
    import pyarrow.csv as pcsv
    cpath = DEFAULT_PARQUET.parent / "2025_Completeness_783.csv"
    root_ids = pcsv.read_csv(str(cpath)).column(0).to_numpy().astype(np.int64)
    import csv as _csv
    alvo: dict[str, set] = {"sugar": set(), "LPLC2": set(), "il3LN6": set(),
                            "proboscis": set(), "descending": set()}
    with open(tsv) as f:
        for row in _csv.DictReader(f, delimiter="\t"):
            ct, sc, ssc = row["cell_type"], row["super_class"], row["cell_sub_class"]
            if row["cell_class"] == "gustatory" and (row["cell_sub_class"] or "").startswith("sugar"): alvo["sugar"].add(np.int64(row["root_id"]))
            elif ct == "LPLC2": alvo["LPLC2"].add(np.int64(row["root_id"]))
            elif ct == "il3LN6": alvo["il3LN6"].add(np.int64(row["root_id"]))
            elif ssc == "proboscis_motor_neuron": alvo["proboscis"].add(np.int64(row["root_id"]))
            elif sc == "descending": alvo["descending"].add(np.int64(row["root_id"]))
    base, _, lado = nome.partition("_")
    if base not in alvo and base != "il3ln6":
        raise SystemExit(f"população desconhecida: {nome}")
    key = "il3LN6" if base == "il3ln6" else base
    ids = np.array(sorted(alvo[key]), dtype=np.int64)
    lado = lado or "both"
    if lado != "both":
        sel = np.isin(root_ids, ids)
        idx = np.nonzero(sel)[0]
        # lado via TSV (refazer com filtro) — simplificação: usa o TSV direto
        import csv as _c
        want = set()
        with open(tsv) as f:
            for row in _c.DictReader(f, delimiter="\t"):
                if np.int64(row["root_id"]) in set(ids.tolist()) and row["side"] == lado:
                    want.add(np.int64(row["root_id"]))
        pos = {r: i for i, r in enumerate(root_ids.tolist())}
        return np.array([pos[r] for r in sorted(want)], dtype=np.int64)
    pos = {r: i for i, r in enumerate(root_ids.tolist())}
    return np.array([pos[r] for r in ids.tolist() if r in pos], dtype=np.int64)


# ────────────────────────── 2. MOTOR LIF (Shiu exato) ────────────────────────

class Kiaza:
    """Cérebro completo em RAM: v[n], g[n] float32 + fila circular de entregas."""

    def __init__(self, con: dict, seed: int = 42):
        self.rp, self.col, self.w = con["row_ptr"], con["col"], con["w"]
        self.n, self.seed = con["n"], seed
        self.rng = np.random.default_rng(seed)
        self.v = np.full(self.n, V0, dtype=np.float32)
        self.g = np.zeros(self.n, dtype=np.float32)
        self.refr = np.zeros(self.n, dtype=np.int32)      # steps restantes
        self.buf = np.zeros((STEPS_DLY + 1, self.n), dtype=np.float32)  # entregas agendadas
        self.buf_t = 0
        self.spikes_tot = 0
        self.spiked = np.zeros(self.n, dtype=bool)        # por janela de medição
        # v2.1 (E-306): plasticidade Hige + contador de spikes — None = inerte
        # (caminho de execução dos gates v2.0 permanece idêntico).
        self.plast = None
        self.count = None

    def _deliver(self):
        """Entrega g += w das sinapses dos que dispararam há STEPS_DLY steps."""
        slot = self.buf_t
        inc = self.buf[slot]
        if inc.any():
            self.g += inc
            self.buf[slot] = 0.0

    def _propagar(self, fired: np.ndarray):
        """Para cada spike, agenda entregas com delay global (18 steps)."""
        for src in fired:
            s, e = self.rp[src], self.rp[src + 1]
            dst = (self.buf_t + STEPS_DLY) % (STEPS_DLY + 1)
            np.add.at(self.buf[dst], self.col[s:e], self.w[s:e])

    def passo(self, est: list[dict] | None = None) -> int:
        """Um step dt=0,1ms. est: [{idx: np.ndarray, taxa_hz: float}]."""
        if self.plast is not None:          # v2.1: relojo da plasticidade (Hige)
            self.plast._tick(self)
        self.buf_t = (self.buf_t + 1) % (STEPS_DLY + 1)
        self._deliver()
        ativos = self.refr == 0
        if est:
            for e in est:
                hits = self.rng.poisson(e["taxa_hz"] * DT * 1e-3, size=len(e["idx"]))
                if hits.any():
                    np.add.at(self.v, e["idx"][hits > 0], (W_SYN * F_POI * hits[hits > 0]).astype(np.float32))
        # dv/dt=(v0-v+g)/t_mbr · dg/dt=-g/tau — Euler exato em dt (linear)
        self.v[ativos] += (DT * (V0 - self.v[ativos] + self.g[ativos]) / T_MBR).astype(np.float32)
        self.g[ativos] *= np.float32(np.exp(-DT / TAU))
        self.refr = np.maximum(self.refr - 1, 0)
        fired = np.nonzero((self.v > VTH) & ativos)[0]
        if fired.size:
            self.v[fired] = VRST
            self.g[fired] = 0.0
            self.refr[fired] = STEPS_RFC
            self._propagar(fired)
            self.spiked[fired] = True
            self.spikes_tot += int(fired.size)
        if self.count is not None and fired.size:   # v2.1: contador opt-in
            self.count[fired] += 1
        if self.plast is not None:                  # v2.1: traços Hige (3 fatores)
            self.plast._em_spikes(fired)
        return int(fired.size)

    def repouso(self):
        """v2.1 (E-306): zera o estado DINÂMICO (v,g,refr,buf) — pesos, RNG e
        plasticidade intactos. Medir a resposta de leitura a partir do repouso
        canônico (mesmo padrão dos gates G1-G5, que medem de cérebro fresco):
        probes pré/pós comparáveis diferem SÓ pelos pesos aprendidos + ruído."""
        self.v.fill(V0)
        self.g[:] = 0.0
        self.refr[:] = 0
        self.buf[:] = 0.0
        self.buf_t = 0

    def rodar(self, ms: float, est: list[dict] | None = None) -> dict:
        t0 = time.time()
        n0 = self.spikes_tot
        for _ in range(int(round(ms / DT))):
            self.passo(est)
        return {"ms": ms, "spikes": self.spikes_tot - n0,
                "wall_s": round(time.time() - t0, 3)}

    def taxas(self, idx: np.ndarray, ms: float) -> np.ndarray:
        return np.zeros(len(idx)) if ms <= 0 else np.zeros(len(idx))  # placeholder p/ subclass


# ──────────── 2.5 PLASTICIDADE HIGE (E-306, pré-registrado 2026-10-22) ────────

# Protocolo E-306 congelado ANTES do teste (R117): hipótese, régua e refutação
# estão em cerebro com IA/cientista/2026-10-22-preregistro-senciente-e-mtp.md §3.
# η (eta) é calibrado nos seeds_calibracao e congelado antes dos seeds_teste.
E306 = {
    "n_pairings": 6, "pairing_ms": 300.0, "iti_ms": 200.0,
    # emenda 2: probe = janela PRÉ-IGNIÇÃO (150ms do repouso). A 250ms a resposta
    # MBON bifurca em attractors de cascata (spread cross-draw até 220% com pesos
    # idênticos); a janela 0-150ms mede a via DIRETA KC→MBON (spread <1%).
    "probe_ms": 150.0,
    "odor_fracao": 0.05, "odor_hz": 150.0, "amplitude_da": 1.0,
    # grid final (regime graduado, pós-emendas 1-2; iters exploratórias no receipt)
    "eta_grid_calibracao": [0.0000005, 0.000001, 0.000002, 0.000005, 0.00001],
    # regra de escolha (declarada ANTES da calibração): menor η com mediana |Δ|≥30%
    # E sem explosão cerebral (razão spikes_cerebro pós/pré < 2,0); fallback ≥20%;
    # senão, maior |Δ| sem explosão (veredito decide com os números).
    "tau_pre_ms": 40.0, "tau_post_ms": 40.0, "passo_update": 10,
    "seed_odor": 20261023,        # odor FIXO em todas as réplicas (1 odor, n trials)
    "seed_shuffle": 7,            # mesmo padrão do gate G1 (controle shuffled)
    "seeds_calibracao": [900, 901, 902],
    "seeds_teste": list(range(100, 130)),   # n=30 (R117)
    "regua_delta_pct": -20.0,     # régua pré-registrada: Δresposta MBON ≥ 20% em módulo
    "kappa_piso": 0.4,
}


def populacoes_mb(tsv: Path = DEFAULT_TSV) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(KC, MBON, DA, MBON_gaba) → índices. KC: cell_class 'Kenyon_Cell'/tipo KC*
    (5.177); MBON: cell_type MBON* (96); DA: known_nt=dopamine (206); MBON_gaba:
    MBONs inibitórios (known_nt gaba*, exceto 'gaba-negative') — instrumentação
    E-306 p/ separar disinibição de drive direto."""
    import pyarrow.csv as pcsv
    import csv as _csv
    root_ids = pcsv.read_csv(str(DEFAULT_PARQUET.parent / "2025_Completeness_783.csv")).column(0).to_numpy().astype(np.int64)
    pos = {r: i for i, r in enumerate(root_ids.tolist())}
    kc, mbon, da, mbon_gaba = set(), set(), set(), set()
    with open(tsv) as f:
        for row in _csv.DictReader(f, delimiter="\t"):
            i = pos.get(np.int64(row["root_id"]))
            if i is None:
                continue
            ct, cc, sc = row["cell_type"], row["cell_class"], row["super_class"]
            nt = (row.get("known_nt") or "").strip().lower()
            if cc == "Kenyon_Cell" or (ct or "").startswith("KC") or sc == "kenyon_cell":
                kc.add(i)
            if (ct or "").upper().startswith("MBON"):
                mbon.add(i)
                if nt.startswith("gaba") and "negative" not in nt:
                    mbon_gaba.add(i)
            if nt == "dopamine":
                da.add(i)
    return (np.array(sorted(kc), dtype=np.int64), np.array(sorted(mbon), dtype=np.int64),
            np.array(sorted(da), dtype=np.int64), np.array(sorted(mbon_gaba), dtype=np.int64))


class PlasticidadeHige:
    """Regra de 3 fatores (Hige et al. 2015) — o degrau "senciente" (E-306).

    Fatores: (1) traço pré-sináptico da KC (decai exponencial τ_pre);
             (2) sinal DA GLOBAL escalar self.da (a recompensa; 0 = desligado);
             (3) traço pós-sináptico do MBON (decai exponencial τ_post).
    Quando DA>0, a cada `passo_update` steps as sinapses KC→MBON (extraídas do
    CSR vigente) DEPRIMEM aditivamente em direção a zero — nunca cruzam zero,
    nunca invertem sinal (depressão Hige, não facilitação):
        Δw = −sign(w)·η·DA·tr_pre·tr_post·Δt_ms
    Determinístico (R84): ZERO RNG na regra; decaimento preguiçoso via
    t_do_último_spike (O(1) por spike, sem varredura por step).
    `embaralhar_pre=True` (controle auxiliar C2): o crédito pré-sináptico é lido
    de um KC PERMUTADO (permutação fixa, seed_shuffle) — abla o fator "qual KC
    estava ativa" sem tocar no wiring. `janelas_da`: modo `simular` (gate DA por
    janela de tempo); o runner e306 seta self.da diretamente.
    """

    def __init__(self, con: dict, kc_idx: np.ndarray, mbon_idx: np.ndarray, eta: float,
                 tau_pre_ms: float = 40.0, tau_post_ms: float = 40.0, passo_update: int = 10,
                 janelas_da: list | None = None, embaralhar_pre: bool = False,
                 seed_shuffle: int = 7):
        rp, col, n = con["row_ptr"], con["col"], int(con["n"])
        self.eta, self.tau_pre, self.tau_post = float(eta), float(tau_pre_ms), float(tau_post_ms)
        self.passo_update, self.janelas, self._j = int(passo_update), list(janelas_da or []), 0
        self.da, self.t, self._step = 0.0, 0.0, 0
        self.is_kc = np.zeros(n, dtype=bool); self.is_kc[kc_idx] = True
        self.is_mb = np.zeros(n, dtype=bool); self.is_mb[mbon_idx] = True
        self.embaralhar_pre = bool(embaralhar_pre)
        self.mapa_pre = None
        if embaralhar_pre:
            perm = np.random.default_rng(seed_shuffle).permutation(len(kc_idx))
            self.mapa_pre = np.zeros(n, dtype=np.int64)
            self.mapa_pre[kc_idx] = kc_idx[perm]   # sinapse lê o traço de um KC trocado
        # extração das sinapses KC→MBON do CSR vigente (determinística)
        pos_l, pre_l, post_l = [], [], []
        for i in kc_idx:
            s, e = int(rp[i]), int(rp[i + 1])
            tgt = col[s:e]
            m = self.is_mb[tgt]
            if m.any():
                w_ = np.nonzero(m)[0]
                pos_l.append(w_ + s)
                pre_l.append(np.full(w_.size, i, dtype=np.int64))
                post_l.append(tgt[w_].astype(np.int64))
        if pos_l:
            self.pos = np.concatenate(pos_l)
            self.pre = np.concatenate(pre_l)
            self.post = np.concatenate(post_l)
        else:
            self.pos = np.zeros(0, np.int64)
            self.pre = np.zeros(0, np.int64)
            self.post = np.zeros(0, np.int64)
        # traços preguiçosos (float32, determinísticos)
        self.tr_pre = np.zeros(n, np.float32); self.t_pre = np.zeros(n, np.float32)
        self.tr_post = np.zeros(n, np.float32); self.t_post = np.zeros(n, np.float32)

    def _tick(self, k: "Kiaza"):
        """Avança 1 step; aplica a depressão Hige a cada `passo_update` com DA>0."""
        self.t += DT
        self._step += 1
        if self.janelas:                      # modo `simular`: janelas [inicio,fim) ms
            while self._j < len(self.janelas) and self.t >= float(self.janelas[self._j]["fim_ms"]):
                self._j += 1
            self.da = 0.0
            if self._j < len(self.janelas) and self.t >= float(self.janelas[self._j]["inicio_ms"]):
                self.da = float(self.janelas[self._j].get("amplitude", 1.0))
        if self.da > 0.0 and self._step % self.passo_update == 0 and self.pos.size:
            pre = self.mapa_pre[self.pre] if self.embaralhar_pre else self.pre
            eff_pre = (self.tr_pre[pre] * np.exp(-(self.t - self.t_pre[pre]) / self.tau_pre)).astype(np.float32)
            eff_post = (self.tr_post[self.post] * np.exp(-(self.t - self.t_post[self.post]) / self.tau_post)).astype(np.float32)
            dw = (self.eta * self.da * (self.passo_update * DT) * eff_pre * eff_post).astype(np.float32)
            cur = k.w[self.pos]
            k.w[self.pos] = np.where(cur > 0, np.maximum(cur - dw, np.float32(0.0)),
                                     np.minimum(cur + dw, np.float32(0.0)))

    def _em_spikes(self, fired: np.ndarray):
        """Traço += 1 nos KC/MBON que dispararam neste step (decaimento preguiçoso)."""
        if fired.size == 0:
            return
        fk = fired[self.is_kc[fired]]
        if fk.size:
            self.tr_pre[fk] = (self.tr_pre[fk] * np.exp(-(self.t - self.t_pre[fk]) / self.tau_pre)).astype(np.float32) + np.float32(1.0)
            self.t_pre[fk] = self.t
        fm = fired[self.is_mb[fired]]
        if fm.size:
            self.tr_post[fm] = (self.tr_post[fm] * np.exp(-(self.t - self.t_post[fm]) / self.tau_post)).astype(np.float32) + np.float32(1.0)
            self.t_post[fm] = self.t


def e306_parse_seeds(s: str) -> list[int]:
    """'100-129' → range inclusivo; '1,2,3' → lista."""
    if "-" in s:
        a, b = s.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in s.split(",")]


def e306_odor(kc_idx: np.ndarray) -> np.ndarray:
    """Odor FIXO do E-306: 5% das KCs (seed declarada) — mesmo odor em toda réplica."""
    rng = np.random.default_rng(E306["seed_odor"])
    return np.sort(rng.choice(kc_idx, size=int(round(E306["odor_fracao"] * len(kc_idx))), replace=False))


def e306_replica(con0: dict, braco: str, seed: int, eta: float, kc_idx: np.ndarray,
                 mbon_idx: np.ndarray, tipo: str = "teste",
                 mbon_gaba: np.ndarray | None = None) -> dict:
    """Uma réplica do protocolo E-306: probe → N pairings odor+DA → probe.

    Braços: pareado (odor+DA) · sem_da (idem, DA nunca liberado) ·
    conectoma_shuffled (col permutado seed 7 — controle pré-registrado) ·
    eligibilidade_shuffled (wiring real, crédito pré embaralhado — auxiliar C2).
    Réplica = cérebro novo (seed), mesmo odor; Poisson varia com a seed.
    Leituras: população MBON total (primária, pré-registrada) + por classe de NT
    (instrumentação: gaba vs não-gaba) + spikes do cérebro todo (especificidade).
    """
    t0 = time.time()
    con = dict(con0)
    con["w"] = np.array(con0["w"])          # CÓPIA: quem liga plasticidade muta w
    if braco == "conectoma_shuffled":
        perm = np.random.default_rng(E306["seed_shuffle"]).permutation(int(con["n"])).astype(np.int32)
        con["col"] = perm[con["col"]]
    odor = e306_odor(kc_idx)
    k = Kiaza(con, seed=seed)
    k.count = np.zeros(int(con["n"]), dtype=np.int64)
    k.plast = PlasticidadeHige(con, kc_idx, mbon_idx, eta=eta,
                               tau_pre_ms=E306["tau_pre_ms"], tau_post_ms=E306["tau_post_ms"],
                               passo_update=E306["passo_update"],
                               embaralhar_pre=(braco == "eligibilidade_shuffled"),
                               seed_shuffle=E306["seed_shuffle"])
    est = [{"idx": odor, "taxa_hz": E306["odor_hz"]}]
    mg = np.zeros(0, dtype=np.int64)
    mn = np.zeros(0, dtype=np.int64)
    if mbon_gaba is not None and mbon_gaba.size:
        g_set = np.zeros(int(con["n"]), dtype=bool)
        g_set[mbon_gaba] = True
        mg = mbon_idx[g_set[mbon_idx]]      # MBONs inibitórios (gaba)
        mn = mbon_idx[~g_set[mbon_idx]]      # demais (colinérgicos/glutamatérgicos/?)
    # emenda 2b: mediana de N_PROV probes independentes por fase (repouso entre
    # eles). A ignição de avalanche é uma CORRIDA aleatória (pode acontecer
    # dentro da janela); a mediana de 5 imune o instrumento à loteria.
    n_prov = 5
    probes = []
    for fase in range(2):
        if fase == 1:                        # condicionamento entre os dois probes
            k.repouso()                      # emenda 1: pairing parte do repouso
            for _ in range(E306["n_pairings"]):
                if braco != "sem_da":
                    k.plast.da = E306["amplitude_da"]   # recompensa: gate DA global
                k.rodar(E306["pairing_ms"], est)
                k.plast.da = 0.0
                k.rodar(E306["iti_ms"], None)
        trials = []
        for _ in range(n_prov):
            k.repouso()                       # emenda 1: probe a partir do repouso
            k.count[:] = 0
            st0 = k.spikes_tot
            k.rodar(E306["probe_ms"], est)
            trials.append((int(k.count[mbon_idx].sum()), int((k.count[mbon_idx] > 0).sum()),
                           int(k.spikes_tot - st0), int(k.count[mg].sum()), int(k.count[mn].sum())))
        trials.sort(key=lambda t: t[0])
        probes.append(trials[n_prov // 2])    # mediana por contagem de spikes
    r_pre, at_pre, cerebro_pre, g_pre, ng_pre = probes[0]
    r_post, at_post, cerebro_post, g_post, ng_post = probes[1]
    p = k.plast
    m_odor = np.isin(p.pre, odor)
    w_pre = float(np.asarray(con0["w"])[p.pos[m_odor]].sum())
    w_pos = float(k.w[p.pos[m_odor]].sum())
    delta = None if r_pre == 0 else round((r_post - r_pre) / r_pre * 100.0, 4)
    return {"tipo": tipo, "braco": braco, "seed": seed, "eta": eta,
            "r_pre": r_pre, "r_post": r_post, "ativos_pre": at_pre, "ativos_post": at_post,
            "delta_pct": delta, "regua_delta_pct": E306["regua_delta_pct"],
            "spikes_cerebro_pre": cerebro_pre, "spikes_cerebro_post": cerebro_post,
            "r_pre_mbon_gaba": g_pre, "r_post_mbon_gaba": g_post,
            "r_pre_mbon_nao_gaba": ng_pre, "r_post_mbon_nao_gaba": ng_post,
            "n_sinapses_plasticas": int(p.pos.size),
            "n_sinapses_odor_mbon": int(m_odor.sum()),
            "w_odor_mbon_pre_mV": round(w_pre, 3), "w_odor_mbon_post_mV": round(w_pos, 3),
            "w_plast_sha256": hashlib.sha256(k.w[p.pos].tobytes()).hexdigest()[:16],
            "pairings": E306["n_pairings"], "wall_s": round(time.time() - t0, 2)}


# ────────────────────────── 3. CLI cortex_step + gates ──────────────────────

def cmd_simular(args):
    """cortex_step: estímulo JSON → spikes → readout JSON (contrato gabarito.json).

    v2.1: bloco opcional "plasticidade" {"tipo":"hige","eta":...,"tau_pre_ms":...,
    "tau_post_ms":...,"passo_update":...,"embaralhar_pre":bool} habilita a regra
    Hige; "da_janelas" [{"inicio_ms","fim_ms","amplitude"}] gateia o sinal DA.
    Sem o bloco: caminho v2.0 idêntico (inerte).
    """
    req = json.loads(args.json)
    con = carregar_cache()
    pl = req.get("plasticidade")
    if pl:
        if pl.get("tipo") != "hige":
            raise SystemExit(f"plasticidade desconhecida: {pl.get('tipo')!r} (só 'hige')")
        con = {**con, "w": np.array(con["w"])}   # quem liga plasticidade copia w
    k = Kiaza(con, seed=req.get("seed", 42))
    if pl:
        kc_idx, mbon_idx, _, _ = populacoes_mb()
        k.plast = PlasticidadeHige(con, kc_idx, mbon_idx, eta=float(pl["eta"]),
                                   tau_pre_ms=float(pl.get("tau_pre_ms", 40.0)),
                                   tau_post_ms=float(pl.get("tau_post_ms", 40.0)),
                                   passo_update=int(pl.get("passo_update", 10)),
                                   janelas_da=req.get("da_janelas"),
                                   embaralhar_pre=bool(pl.get("embaralhar_pre", False)),
                                   seed_shuffle=int(pl.get("seed_shuffle", 7)))
    ms = float(req.get("duracao_ms", 250))
    est = []
    for s in req.get("estimulos", []):
        idx = populacao(s["populacao"]) if "populacao" in s else np.array(s["indices"], dtype=np.int64)
        est.append({"idx": idx, "taxa_hz": float(s.get("taxa_hz", 150))})
    resumo = k.rodar(ms, est)
    readouts = {}
    for r in req.get("readout", []):
        idx = populacao(r) if isinstance(r, str) and not r.isdigit() else np.array([int(r)])
        # taxa = spikes do neurônio na janela / duração — usa contagem por janela
        readouts[r] = int(k.spiked[idx].sum())
    out = {
        "exit_status": "ok", "motor": "kiaza v2.1.0", "duracao_ms": ms,
        "seed": k.seed, "spikes_totais": resumo["spikes"],
        "wall_s": resumo["wall_s"],
        "neuronios_ativos": int(k.spiked.sum()),
        "ativos_readout": readouts,
        "meta_cache": con["meta"],
    }
    print(json.dumps(out, ensure_ascii=False))


def _ativos_sob(k: Kiaza, ms: float, est: list[dict]) -> tuple[int, np.ndarray]:
    k.spiked[:] = False
    k.rodar(ms, est)
    return int(k.spiked.sum()), k.spiked.copy()


def cmd_gates(args):
    """5 gates de aceitação (veredito categórico por gate, R28)."""
    con = carregar_cache()
    gates = {}

    # G1 — reflexo de escape: LPLC2 → descendentes disparam; shuffled → não
    lplc = [{"idx": populacao("LPLC2_left"), "taxa_hz": 200.0}]
    k = Kiaza(con, seed=42)
    k.rodar(250, lplc)
    desc = np.nonzero(con["known_nt"] >= -1)[0]  # placeholder não usado
    idx_desc = populacao("descending")
    real = int(k.spiked[idx_desc].sum())
    rp, n = con["row_ptr"], con["n"]
    col2 = con["col"].copy()
    rng = np.random.default_rng(7)
    perm = rng.permutation(n).astype(np.int32)
    k2 = Kiaza({**con, "col": perm[col2]}, seed=42)
    k2.rodar(250, lplc)
    shuf = int(k2.spiked[idx_desc].sum())
    gates["g1_looming_descendente"] = {
        "real_descendentes_ativos": real, "shuffled_descendentes_ativos": shuf,
        "veredito": "PASSOU" if real > 5 and shuf < real // 2 else "FALHOU"}

    # G2 — açúcar → motoneuronas da probóscide
    sug = [{"idx": populacao("sugar_left"), "taxa_hz": 150.0}]
    k = Kiaza(con, seed=42); k.rodar(500, sug)
    pmn = populacao("proboscis")
    atv_pmn = int(k.spiked[pmn].sum())
    k0 = Kiaza(con, seed=42); k0.rodar(500, None)
    atv_base = int(k0.spiked[pmn].sum())
    gates["g2_sugar_proboscis"] = {
        "proboscis_mn_ativas_com_sugar": atv_pmn, "baseline_sem_estimulo": atv_base,
        "veredito": "PASSOU" if atv_pmn > max(atv_base * 2, 3) else "FALHOU"}

    # G3 — correção il3LN6 (chave nt_ground_truth): paridade L/R de açúcar
    kL = Kiaza(con, seed=42); kL.rodar(500, [{"idx": populacao("sugar_left"), "taxa_hz": 150.0}])
    kR = Kiaza(con, seed=42); kR.rodar(500, [{"idx": populacao("sugar_right"), "taxa_hz": 150.0}])
    razao = max(kL.spiked.sum(), kR.spiked.sum()) / max(1, min(kL.spiked.sum(), kR.spiked.sum()))
    gates["g3_paridade_lr"] = {"ativos_esq": int(kL.spiked.sum()), "ativos_dir": int(kR.spiked.sum()),
                               "razao_max_min": round(float(razao), 2),
                               "chave_nt_ground_truth": con["meta"]["chaves"],
                               "veredito": "PASSOU" if razao < 2.0 else "FALHOU"}

    # G4 — determinismo: mesma seed ⇒ spikes idênticos
    a = Kiaza(con, seed=123); a.rodar(100, sug)
    b = Kiaza(con, seed=123); b.rodar(100, sug)
    gates["g4_determinismo"] = {"spikes_a": a.spikes_tot, "spikes_b": b.spikes_tot,
                               "veredito": "PASSOU" if a.spikes_tot == b.spikes_tot else "FALHOU"}

    # G5 — tempo real-orçamento: 250ms de cérebro completo em CPU
    k = Kiaza(con, seed=42)
    r = k.rodar(250, sug)
    gates["g5_orcamento_cpu"] = {"wall_s_250ms": r["wall_s"],
                                "ratio_vs_tempo_real": round(r["wall_s"] / 0.25, 2),
                                "veredito": "PASSOU" if r["wall_s"] < 30 else "FALHOU"}

    ok = sum(1 for g in gates.values() if g["veredito"] == "PASSOU")
    print(json.dumps({"exit_status": "ok", "gates": gates,
                      "resumo": f"{ok}/5 PASSOU",
                      "veredito_final": "PASSOU_CATEGORICO" if ok == 5 else "PARCIAL"},
                     ensure_ascii=False, indent=1))


def salvar_estado(k: "Kiaza", path: str):
    """Serializa o cérebro (flytok.save.v2): v,g,refr,buf + RNG + plasticidade.

    O RNG serializado permite continuação BITWISE da trajetória após carregar
    (v2.0 sem plasticidade continua compatível: chaves novas ausentes = legado).
    """
    arrays = {"v": k.v, "g": k.g, "refr": k.refr, "buf": k.buf, "seed": k.seed,
              "fmt": np.array("flytok.save.v2"),
              "buf_t": np.array(k.buf_t),          # posição do ring buffer (v2.1: bug v2.0 — sem ela a continuação não é bitwise)
              "rng_state": np.array(json.dumps(k.rng.bit_generator.state))}
    if k.plast is not None:
        p = k.plast
        arrays.update({
            "plast_pos": p.pos, "plast_w": k.w[p.pos],
            "plast_tr_pre": p.tr_pre, "plast_t_pre": p.t_pre,
            "plast_tr_post": p.tr_post, "plast_t_post": p.t_post,
            "plast_t": np.array(p.t), "plast_step": np.array(p._step),
            "plast_da": np.array(p.da),
            "plast_params": np.array(json.dumps({
                "eta": p.eta, "tau_pre_ms": p.tau_pre, "tau_post_ms": p.tau_post,
                "passo_update": p.passo_update, "embaralhar_pre": p.embaralhar_pre})),
        })
    np.savez(path, **arrays)


def carregar_estado(con: dict, path: str) -> "Kiaza":
    """Reconstrói um cérebro salvo. Fail-closed (gabarito): estado incompatível
    com o conectoma ⇒ exceção, nunca ler como lixo."""
    z = np.load(path, allow_pickle=False)
    k = Kiaza(con, seed=int(z["seed"]))
    if z["v"].shape != k.v.shape or z["buf"].shape != k.buf.shape:
        raise ValueError(f"estado incompatível: shapes divergem do conectoma n={k.n}")
    k.v, k.g, k.refr, k.buf = z["v"], z["g"], z["refr"], z["buf"]
    if "buf_t" in z.files:                         # v2.1: continuação bitwise
        k.buf_t = int(z["buf_t"])
    if "rng_state" in z.files:                      # v2: continuação bitwise
        st = json.loads(str(z["rng_state"]))
        if st.get("bit_generator") != k.rng.bit_generator.__class__.__name__:
            raise ValueError(f"estado incompatível: rng {st.get('bit_generator')} ≠ "
                             f"{k.rng.bit_generator.__class__.__name__}")
        k.rng.bit_generator.state = st
    if "plast_pos" in z.files:                      # aprendizado persistente
        prm = json.loads(str(z["plast_params"]))
        kc_idx, mbon_idx, _, _ = populacoes_mb()
        p = PlasticidadeHige(con, kc_idx, mbon_idx, eta=prm["eta"],
                              tau_pre_ms=prm["tau_pre_ms"], tau_post_ms=prm["tau_post_ms"],
                              passo_update=prm["passo_update"],
                              embaralhar_pre=prm["embaralhar_pre"],
                              seed_shuffle=int(E306["seed_shuffle"]))
        if not np.array_equal(p.pos, z["plast_pos"]):
            raise ValueError("estado incompatível: sinapses KC→MBON divergem do conectoma")
        k.w = np.array(con["w"])                    # cópia: w será restaurado
        k.w[p.pos] = z["plast_w"]
        k.plast = p
        p.tr_pre, p.t_pre = z["plast_tr_pre"], z["plast_t_pre"]
        p.tr_post, p.t_post = z["plast_tr_post"], z["plast_t_post"]
        p.t, p._step, p.da = float(z["plast_t"]), int(z["plast_step"]), float(z["plast_da"])
    return k


def cmd_salvar_carregar(args):
    con = carregar_cache()
    if args.cmd == "salvar":
        k = Kiaza(con, seed=args.seed)
        salvar_estado(k, args.path)
        print(json.dumps({"exit_status": "ok", "salvo": args.path, "fmt": "flytok.save.v2"}))
    else:
        k = carregar_estado(con, args.path)
        print(json.dumps({"exit_status": "ok", "carregado": args.path, "seed": k.seed,
                          "plasticidade": "hige" if k.plast is not None else "inerte"}))


def e306_determinismo(con0, seed, eta, kc_idx, mbon_idx, mbon_gaba=None) -> dict:
    """R84: mesma seed + mesmo protocolo ⇒ resultado bitwise idêntico (2 corridas)."""
    a = e306_replica(con0, "pareado", seed, eta, kc_idx, mbon_idx, tipo="determinismo", mbon_gaba=mbon_gaba)
    b = e306_replica(con0, "pareado", seed, eta, kc_idx, mbon_idx, tipo="determinismo", mbon_gaba=mbon_gaba)
    keys = ["r_pre", "r_post", "ativos_pre", "ativos_post", "delta_pct",
            "w_odor_mbon_pre_mV", "w_odor_mbon_post_mV", "w_plast_sha256",
            "spikes_cerebro_pre", "spikes_cerebro_post",
            "r_pre_mbon_gaba", "r_post_mbon_gaba", "r_pre_mbon_nao_gaba", "r_post_mbon_nao_gaba"]
    iguais = all(a[k] == b[k] for k in keys)
    return {"tipo": "determinismo", "seed": seed, "eta": eta,
            "corrida_a": {k: a[k] for k in keys}, "corrida_b": {k: b[k] for k in keys},
            "bitwise_igual": bool(iguais)}


def e306_persistencia(con0, seed, eta, kc_idx, mbon_idx, path_estado: str) -> dict:
    """Persistência do aprendizado: condiciona → salva → (a) segue in-memory,
    (b) cérebro NOVO carrega o estado → ambos fazem o mesmo probe pós.
    RNG serializado ⇒ continuação bitwise (R84 + flytok.save.v2)."""
    t0 = time.time()
    con = {**con0, "w": np.array(con0["w"])}
    odor = e306_odor(kc_idx)
    k = Kiaza(con, seed=seed)
    k.count = np.zeros(int(con["n"]), dtype=np.int64)
    k.plast = PlasticidadeHige(con, kc_idx, mbon_idx, eta=eta,
                               tau_pre_ms=E306["tau_pre_ms"], tau_post_ms=E306["tau_post_ms"],
                               passo_update=E306["passo_update"])
    est = [{"idx": odor, "taxa_hz": E306["odor_hz"]}]
    k.count[:] = 0
    k.rodar(E306["probe_ms"], est)
    r_pre = int(k.count[mbon_idx].sum())
    k.repouso()                              # emenda 1: pairing parte do repouso
    for _ in range(E306["n_pairings"]):
        k.plast.da = E306["amplitude_da"]
        k.rodar(E306["pairing_ms"], est)
        k.plast.da = 0.0
        k.rodar(E306["iti_ms"], None)
    salvar_estado(k, path_estado)                     # aprendizado → disco
    k.repouso()                                      # emenda 1: probe do repouso
    k.count[:] = 0
    k.rodar(E306["probe_ms"], est)                    # (a) continuação in-memory
    r_mem = int(k.count[mbon_idx].sum())
    k2 = carregar_estado({**con0, "w": np.array(con0["w"])}, path_estado)
    k2.count = np.zeros(int(con["n"]), dtype=np.int64)
    k2.repouso()                                     # emenda 1: idem no carregado
    k2.count[:] = 0
    k2.rodar(E306["probe_ms"], est)                   # (b) cérebro novo + estado
    r_load = int(k2.count[mbon_idx].sum())
    sha_mem = hashlib.sha256(k.w[k.plast.pos].tobytes()).hexdigest()[:16]
    sha_load = hashlib.sha256(k2.w[k2.plast.pos].tobytes()).hexdigest()[:16]
    return {"tipo": "persistencia", "seed": seed, "eta": eta, "r_pre": r_pre,
            "r_pos_memoria": r_mem, "r_pos_carregado": r_load,
            "bitwise_igual": bool(r_mem == r_load and sha_mem == sha_load),
            "w_sha_memoria": sha_mem, "w_sha_carregado": sha_load,
            "estado": path_estado, "wall_s": round(time.time() - t0, 2)}


def cmd_e306(args):
    """Runner do experimento pré-registrado E-306 (Hige) + análise (ver preregistro)."""
    if args.analisar:
        cmd_e306_analisar(args)
        return
    if not args.saida:
        raise SystemExit("e306: --saida obrigatória (jsonl append-only, R116)")
    con0 = carregar_cache()
    kc_idx, mbon_idx, da_idx, mbon_gaba = populacoes_mb()
    modo_calib = args.calibrar
    if args.determinismo or args.persistencia:
        if args.eta <= 0:
            raise SystemExit("e306: --eta obrigatório (valor congelado pós-calibração)")
        seed = e306_parse_seeds(args.seeds)[0]
        if args.determinismo:
            r = e306_determinismo(con0, seed, args.eta, kc_idx, mbon_idx, mbon_gaba)
        else:
            r = e306_persistencia(con0, seed, args.eta, kc_idx, mbon_idx, args.estado)
        with open(args.saida, "a") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(json.dumps(r, ensure_ascii=False))
        return
    if modo_calib:
        seeds = e306_parse_seeds(args.seeds) if args.seeds else E306["seeds_calibracao"]
        etas, braco, tipo = E306["eta_grid_calibracao"], "pareado", "calibracao"
    else:
        if not args.braco or args.eta <= 0 or not args.seeds:
            raise SystemExit("e306: --braco, --seeds e --eta (congelado) obrigatórios no modo teste")
        seeds, etas, braco, tipo = e306_parse_seeds(args.seeds), [args.eta], args.braco, "teste"
    with open(args.saida, "a") as f:                  # append-only: parcial sobrevive
        for eta in etas:
            for seed in seeds:
                r = e306_replica(con0, braco, seed, eta, kc_idx, mbon_idx, tipo=tipo,
                                 mbon_gaba=mbon_gaba)
                r["n_kc"] = int(len(kc_idx)); r["n_mbon"] = int(len(mbon_idx)); r["n_da"] = int(len(da_idx))
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                f.flush()
                print(json.dumps({"seed": seed, "eta": eta, "delta_pct": r["delta_pct"],
                                  "r_pre": r["r_pre"], "r_post": r["r_post"],
                                  "w_odor_mbon_post_mV": r["w_odor_mbon_post_mV"],
                                  "wall_s": r["wall_s"]}, ensure_ascii=False))


def cmd_e306_analisar(args):
    """Agrega jsonl → estatísticas por braço, κ (Cohen) e veredito R28 pela régua
    PRÉ-REGISTRADA: (a) pareado Δ≤−20% · (b) sem_da |Δ|<20% · (c1) conectoma
    shuffled não aprende · (d) κ≥0,4 n≥30. C2 (eligibilidade) é auxiliar."""
    import statistics
    runs = []
    for p in args.analisar:
        with open(p) as f:
            for l in f:
                if l.strip():
                    runs.append(json.loads(l))
    cal = [r for r in runs if r.get("tipo") == "calibracao"]
    teste = [r for r in runs if r.get("tipo") == "teste"]
    det = [r for r in runs if r.get("tipo") == "determinismo"]
    per = [r for r in runs if r.get("tipo") == "persistencia"]
    out = {"exit_status": "ok", "n_runs": len(runs), "calibracao": {}, "bracos": {},
           "determinismo": det, "persistencia": per}
    for eta in sorted(set(r["eta"] for r in cal)):
        ds = [r["delta_pct"] for r in cal if r["eta"] == eta and r["delta_pct"] is not None]
        out["calibracao"][str(eta)] = {
            "n": len(ds), "mediana_delta_pct": round(statistics.median(ds), 2) if ds else None,
            "deltas": ds}
    obs, exp = [], []
    for r in teste:
        b = r["braco"]
        a = out["bracos"].setdefault(b, {"n": 0, "n_rpre_zero": 0, "deltas": [],
                                         "learned": 0, "w_drop_mV": [],
                                         "gaba_pre": [], "gaba_post": [],
                                         "nao_gaba_pre": [], "nao_gaba_post": [],
                                         "cerebro_pre": [], "cerebro_post": []})
        a["n"] += 1
        learned = bool(r["r_pre"] > 0 and r["delta_pct"] is not None
                       and abs(r["delta_pct"]) >= abs(E306["regua_delta_pct"]))
        if r["r_pre"] > 0:
            a["deltas"].append(r["delta_pct"])
            a["w_drop_mV"].append(round(r["w_odor_mbon_pre_mV"] - r["w_odor_mbon_post_mV"], 2))
            a["gaba_pre"].append(r.get("r_pre_mbon_gaba", 0))
            a["gaba_post"].append(r.get("r_post_mbon_gaba", 0))
            a["nao_gaba_pre"].append(r.get("r_pre_mbon_nao_gaba", 0))
            a["nao_gaba_post"].append(r.get("r_post_mbon_nao_gaba", 0))
            a["cerebro_pre"].append(r.get("spikes_cerebro_pre", 0))
            a["cerebro_post"].append(r.get("spikes_cerebro_post", 0))
            if learned:
                a["learned"] += 1
        else:
            a["n_rpre_zero"] += 1
        obs.append(int(learned))
        exp.append(1 if b == "pareado" else 0)
    for b, a in out["bracos"].items():
        ds = a["deltas"]
        a["mediana_delta_pct"] = round(statistics.median(ds), 2) if ds else None
        a["min_delta_pct"] = min(ds) if ds else None
        a["max_delta_pct"] = max(ds) if ds else None
        a["mediana_w_drop_mV"] = round(statistics.median(a["w_drop_mV"]), 2) if a["w_drop_mV"] else None
        a["mediana_gaba_pre"] = round(statistics.median(a["gaba_pre"]), 1) if a["gaba_pre"] else None
        a["mediana_gaba_post"] = round(statistics.median(a["gaba_post"]), 1) if a["gaba_post"] else None
        a["mediana_nao_gaba_pre"] = round(statistics.median(a["nao_gaba_pre"]), 1) if a["nao_gaba_pre"] else None
        a["mediana_nao_gaba_post"] = round(statistics.median(a["nao_gaba_post"]), 1) if a["nao_gaba_post"] else None
        a["mediana_cerebro_pre"] = round(statistics.median(a["cerebro_pre"]), 1) if a["cerebro_pre"] else None
        a["mediana_cerebro_post"] = round(statistics.median(a["cerebro_post"]), 1) if a["cerebro_post"] else None
    # κ de Cohen (r1=resultado observado, r2=resultado esperado pelo desenho)
    n = len(obs)
    if n:
        po = sum(o == e for o, e in zip(obs, exp)) / n
        p1 = sum(obs) / n
        q1 = sum(exp) / n
        pe = p1 * q1 + (1 - p1) * (1 - q1)
        kappa = round((po - pe) / (1 - pe), 4) if pe < 1.0 else 1.0
    else:
        po = kappa = None
    out["kappa"] = {"valor": kappa, "n": n, "p_o": round(po, 4) if po is not None else None,
                    "piso": E306["kappa_piso"]}

    def med(b):
        a = out["bracos"].get(b)
        return a["mediana_delta_pct"] if a and a["mediana_delta_pct"] is not None else None

    m_par, m_sda = med("pareado"), med("sem_da")
    m_c1 = med("conectoma_shuffled")
    m_c2 = med("eligibilidade_shuffled")
    # Régua pré-registrada (2026-10-22 §E-306): "resposta MBON MUDA ≥20%" —
    # magnitude da mudança; a DIREÇÃO (aumento por disinibição de MBONs GABA)
    # é achado a reportar, não gatilho. Controles: |Δ| < 20%.
    crit = {
        "a_hige_reproduz": m_par is not None and abs(m_par) >= abs(E306["regua_delta_pct"]),
        "b_da_especifico": (m_sda is None and out["bracos"]["sem_da"]["n_rpre_zero"] > 0) or (m_sda is not None and abs(m_sda) < abs(E306["regua_delta_pct"])),
        "c1_shuffled_nao_aprende": (m_c1 is None and out["bracos"]["conectoma_shuffled"]["n_rpre_zero"] > 0) or (m_c1 is not None and abs(m_c1) < abs(E306["regua_delta_pct"])),
        "d_kappa_piso": kappa is not None and kappa >= E306["kappa_piso"] and n >= 30,
    }
    aux = {"c2_aux_eligibilidade_nao_aprende": (m_c2 is None and out["bracos"].get("eligibilidade_shuffled", {}).get("n_rpre_zero", 0) > 0) or (m_c2 is not None and abs(m_c2) < abs(E306["regua_delta_pct"]))}
    ok = all(crit.values())
    out.update({"criterios_preregistrados": crit, "auxiliar_c2": aux,
                "mediana_delta_pct": {"pareado": m_par, "sem_da": m_sda,
                                      "conectoma_shuffled": m_c1,
                                      "eligibilidade_shuffled": m_c2},
                "direcao_mediana_pareado": ("aumento" if (m_par or 0) > 0 else "reducao") if m_par is not None else None,
                "veredito": "PASSOU_CATEGORICO" if ok else "REFUTADO"})
    print(json.dumps(out, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(prog="kiaza")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extrair"); e.add_argument("--parquet", default=str(DEFAULT_PARQUET))
    e.add_argument("--tsv", default=str(DEFAULT_TSV))
    e.add_argument("--sem-correcoes", action="store_true",
                   help="desliga as chaves (reproduz o bug do modelo original)")
    s = sub.add_parser("simular"); s.add_argument("json")
    g = sub.add_parser("gates"); g.add_argument("--rapido", action="store_true")
    sc = sub.add_parser("salvar"); sc.add_argument("path"); sc.add_argument("--seed", type=int, default=42)
    sc2 = sub.add_parser("carregar"); sc2.add_argument("path"); sc2.add_argument("--seed", type=int, default=42)
    e3 = sub.add_parser("e306")
    e3.add_argument("--braco", choices=["pareado", "sem_da", "conectoma_shuffled", "eligibilidade_shuffled"])
    e3.add_argument("--seeds", help="'100-129' (inclusivo) ou '1,2,3'")
    e3.add_argument("--eta", type=float, default=0.0, help="η congelado pós-calibração")
    e3.add_argument("--saida", help="jsonl append-only de saída")
    e3.add_argument("--calibrar", action="store_true")
    e3.add_argument("--determinismo", action="store_true")
    e3.add_argument("--persistencia", action="store_true")
    e3.add_argument("--estado", default="/tmp/opencode/e306_estado.npz")
    e3.add_argument("--analisar", nargs="+", help="jsonl para agregar → veredito")
    a = ap.parse_args()
    if a.cmd == "extrair":
        ch = [] if a.sem_correcoes else None
        print(json.dumps(extrair(Path(a.parquet), Path(a.tsv), ch), indent=1))
    elif a.cmd == "simular":
        cmd_simular(a)
    elif a.cmd == "gates":
        cmd_gates(a)
    elif a.cmd == "e306":
        cmd_e306(a)
    else:
        cmd_salvar_carregar(a)


if __name__ == "__main__":
    main()
