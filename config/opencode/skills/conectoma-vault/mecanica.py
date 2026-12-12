#!/usr/bin/env python3
"""
conectoma-vault — ÓRGÃO F (mente-coletiva-vault, SPEC-CEREBRO.md).

Cérebro sintético do próprio comportamento: extrai o CONECTOMA do vault
(nós = notas de aprendizados/decisoes/wiki/regras/pipeline; arestas tipadas
REFERENCIA 1.0 / SUPERSEDES 1.5 / CONTRADIZ -0.8 / COEVIDENCIA 0.6 /
VALIDA 0.7), roda espalhamento de ativação determinístico (zero LLM) e
DEFLAGRA E REFUTA a tese do dono: "se a topologia do histórico não melhora
o raciocínio medido vs grep/lexical, a tese morre NOS NÚMEROS"
(recall@5 em 3 braços; SPREAD c−a > +10pp ⇒ suportada; senão ⇒ refutada).

CLI:
  mecanica.py extrair [--vault DIR] [--data YYYY-MM-DD] [--saida PATH]
  mecanica.py query  "QUERY" [--modo tipado|topologia] [--top N] [--vault DIR]
  mecanica.py refutar [--vault DIR] [--probes PATH] [--paralelo N] [--timeout S]
  mecanica.py selftest

Stdout = 1 JSON validado contra schema.gbnf (self-gate R85; violação => exit 3,
nada de JSON solto). Tudo stdlib; zero LLM no caminho quente; zero GPU.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
SKILLS = SKILL_DIR.parent
GBNF_COMPILADOR = SKILLS / "h3-cost-gate" / "mecanica.py"        # R2: único global
EVENT_SPINE = SKILLS / "event-spine" / "mecanica.py"              # órgão A (R8)
VLOCK = SKILLS / "vault-io-lock" / "vault_lock.py"               # órgão B (R8)
CONSULTAR = SKILLS / "bibliotecario" / "tooling" / "consultar.py" # braço (a) vivo
SCHEMA_GBNF = SKILL_DIR / "schema.gbnf"
PROBES = SKILL_DIR / "data" / "probes.json"

VAULT_DEFAULT = Path("{{WORKSPACE}}/cerebro com IA")
DIRS_FONTE = ("aprendizados", "decisoes", "wiki", "regras", "pipeline")
PESOS = {"REFERENCIA": 1.0, "SUPERSEDES": 1.5, "CONTRADIZ": -0.8,
         "COEVIDENCIA": 0.6, "VALIDA": 0.7}
CAP_GRUPO_CCOEV = 32   # grupo maior = absorção em massa, NÃO sessão/batch (doc)

WIKILINK_RE = re.compile(r"\[\[([^\]\|#]+)(?:#[^\]\|]*)?(?:\|[^\]]*)?\]\]")
# path-citação: qualquer menção *.md (com dir ou bare), resolvida por path
# exato OU por nome-único; ambíguo/ausente => sem aresta (anti-invenção).
CITACAO_RE = re.compile(r"(?<![\w\u00C0-\u024F])([\w\u00C0-\u024F./\-]*\.md)")
SUPERSEDES_RE = re.compile(
    r"supersedes?\s*[:=]\s*\[?\[?\s*[\"']?([^\"'\]\n|]+)", re.IGNORECASE)
CONTRADIZ_FM_RE = re.compile(
    r"^\s*contradiz\s*:\s*\[?\[?\s*[\"']?([^\"'\]\n|]+)", re.IGNORECASE | re.MULTILINE)
VALIDA_RE = re.compile(r"\b(confirma|valida)\b", re.IGNORECASE)
PAR_SONHO_RE = re.compile(
    r"###\s*Par\s+\d+\s*—\s*\[\[([^\]]+)\]\][^\n]*?×\s*\[\[([^\]]+)\]\]")
BATCH_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})_(gm|b3|b4|doc)-", re.IGNORECASE)
TERMO_RE = re.compile(r"[\w\u00C0-\u024F][\w\u00C0-\u024F_\-]*")


# ---------------------------------------------------------------- utilidades

def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _sanear(x) -> str:
    s = str(x).replace("\r", " ").replace("\n", " | ").replace("\t", " ")
    s = "".join(ch for ch in s if ord(ch) >= 32)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:300] + ("..." if len(s) > 300 else "")


def _run_id() -> str:
    return hashlib.sha256(_iso().encode()).hexdigest()[:12]


def carregar_grammar():
    """Compila schema.gbnf no compilador da casa (R2, importlib). Ausente => None.
    Erro de COMPILAÇÃO propaga (bug desta skill => exit 3, fail-closed)."""
    if not GBNF_COMPILADOR.exists():
        return None
    spec = importlib.util.spec_from_file_location("h3cg_gbnf_compilador",
                                                  GBNF_COMPILADOR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.compilar_grammar(SCHEMA_GBNF.read_text(encoding="utf-8"))


def _emitir_spine(vault: Path, tipo: str, run_id: str, path: str,
                  payload: dict) -> tuple:
    """Telemetria duck-typed (SPEC §A): event-spine -> vault-io-lock -> append
    direto COM AVISO. 1 evento CONECTOMA_* por corrida."""
    ev = {"ts": _iso(), "origem": "conectoma-vault", "tipo": tipo}
    if path:
        ev["path"] = path
    if run_id:
        ev["ref"] = run_id
        ev["run_id"] = run_id
    ev["payload"] = payload
    events_dir = Path(vault) / "events"
    if EVENT_SPINE.exists():
        cmd = [sys.executable, str(EVENT_SPINE), "emit", "--origem",
               ev["origem"], "--tipo", tipo, "--run-id", run_id,
               "--payload", json.dumps(payload, ensure_ascii=False),
               "--vault", str(events_dir)]
        if path:
            cmd += ["--path", path]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            if r.returncode == 0:
                return tipo, "event_spine", ""
        except (subprocess.TimeoutExpired, OSError):
            pass
    if VLOCK.exists():
        try:
            r = subprocess.run([sys.executable, str(VLOCK), "evento",
                                json.dumps(ev, ensure_ascii=False)],
                               capture_output=True, text=True, timeout=15)
            if r.returncode == 0:
                return tipo, "vault_io_lock", ""
        except (subprocess.TimeoutExpired, OSError):
            pass
    try:
        events_dir.mkdir(parents=True, exist_ok=True)
        dest = events_dir / (ev["ts"][:10] + ".jsonl")
        with open(dest, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        return tipo, "append_direto", "event-spine/vault-io-lock indisponiveis"
    except OSError as e:
        return "", "", "telemetria falhou: %s" % _sanear(e)


# ---------------------------------------------------------------- extrator

def _listar_notas(vault: Path):
    """Nós = notas .md das 5 fontes da spec; id = path relativo POSIX."""
    ids = []
    for d in DIRS_FONTE:
        base = vault / d
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.md")):
            if p.is_file():
                ids.append(p.relative_to(vault).as_posix())
    return sorted(set(ids))


def _ler_bytes(vault: Path, nid: str) -> bytes:
    return (vault / nid).read_bytes()


def _resolver(ref: str, por_stem: dict, por_path: dict):
    """Resolve wikilink/citação em id de nó. Path relativo exato tem
    precedência; senão nome-único (stem). Ambíguo/ausente => None —
    o extrator NUNCA inventa aresta (anti-alucinação)."""
    ref = ref.strip().strip("\"'").strip("[]").strip()
    if not ref:
        return None
    limpo = ref.split("#")[0].strip()
    if limpo in por_path:
        return por_path[limpo]
    cand = limpo if limpo.endswith(".md") else limpo + ".md"
    if cand in por_path:
        return por_path[cand]
    stem = Path(limpo).name
    if stem.endswith(".md"):
        stem = stem[:-3]
    alvos = por_stem.get(stem, [])
    return alvos[0] if len(alvos) == 1 else None


def extrair(vault: Path, data: str) -> dict:
    """Snapshot do conectoma: {nodes, edges, sha_por_no, metricas}.

    Determinístico: mesmos arquivos => bytes idênticos (listas ordenadas,
    ordem de dicionários fixa, zero relógio no corpo do snapshot).
    """
    vault = Path(vault)
    ids = _listar_notas(vault)
    por_stem, por_path, sha_por_no, textos = {}, {}, {}, {}
    for nid in ids:
        b = _ler_bytes(vault, nid)
        sha_por_no[nid] = hashlib.sha256(b).hexdigest()
        textos[nid] = b.decode("utf-8", errors="ignore")
        por_path[nid] = nid
        por_stem.setdefault(Path(nid).stem, []).append(nid)

    arestas = set()
    stats = {"grupos_capados": 0, "grupos_coevidencia": 0}

    def _add(origem, destino, tipo):
        if not origem or not destino or origem == destino:
            return
        if tipo in ("CONTRADIZ", "COEVIDENCIA"):     # relações simétricas
            origem, destino = min(origem, destino), max(origem, destino)
        arestas.add((origem, destino, tipo))

    def _refs_do_texto(txt):
        """Wikilinks + citações *.md resolvidas (dedup, ordem estável)."""
        achados, vistos = [], set()
        bruto = list(WIKILINK_RE.finditer(txt)) + list(CITACAO_RE.finditer(txt))
        for m in bruto:
            r = _resolver(m.group(1), por_stem, por_path)
            if r and r not in vistos:
                vistos.add(r)
                achados.append(r)
        return achados

    for nid in ids:
        txt = textos[nid]
        tem_valida = bool(VALIDA_RE.search(txt))
        for alvo in _refs_do_texto(txt):
            _add(nid, alvo, "REFERENCIA")
            if tem_valida:                 # keyword + referência coexistem
                _add(nid, alvo, "VALIDA")
        for m in SUPERSEDES_RE.finditer(txt):
            _add(nid, _resolver(m.group(1), por_stem, por_path), "SUPERSEDES")
        for m in CONTRADIZ_FM_RE.finditer(txt):
            _add(nid, _resolver(m.group(1), por_stem, por_path), "CONTRADIZ")

    # CONTRADIZ (-0.8): pares do sonho estruturado — órgão E, fonte pronta
    pend = vault / "pending_review"
    if pend.is_dir():
        for sonho in sorted(pend.glob("sonho-*.md")):
            try:
                txt = sonho.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for m in PAR_SONHO_RE.finditer(txt):
                _add(_resolver(m.group(1), por_stem, por_path),
                     _resolver(m.group(2), por_stem, por_path), "CONTRADIZ")

    # COEVIDENCIA (0.6): mesmo (data, marcador _gm-/_b3-/_b4-/doc-) OU
    # mesmo subdiretório de pipeline/. Grupo > CAP = absorção em massa
    # (não é sessão): vira métrica grupos_capados, ZERO clique de 1,2M arestas.
    grupos = {}
    for nid in ids:
        m = BATCH_RE.match(Path(nid).name)
        if m and nid.startswith("aprendizados/"):
            grupos.setdefault(("batch", m.group(1), m.group(2).lower()),
                              []).append(nid)
        elif nid.startswith("pipeline/"):
            partes = nid.split("/")
            if len(partes) > 2:
                grupos.setdefault(("pipeline-dir", partes[1], ""), []).append(nid)
    for chave in sorted(grupos, key=lambda c: (c[0], c[1], c[2])):
        membros = sorted(grupos[chave])
        if len(membros) < 2:
            continue
        if len(membros) > CAP_GRUPO_CCOEV:
            stats["grupos_capados"] += 1
            continue
        stats["grupos_coevidencia"] += 1
        for i, a in enumerate(membros):
            for b in membros[i + 1:]:
                _add(a, b, "COEVIDENCIA")

    edges = [{"origem": o, "destino": d, "tipo": t, "peso": PESOS[t]}
             for (o, d, t) in sorted(arestas)]
    por_tipo = {t: 0 for t in PESOS}
    for e in edges:
        por_tipo[e["tipo"]] += 1
    pares = {(min(o, d), max(o, d)) for (o, d, _t) in arestas}
    em_par = {v for p in pares for v in p}
    pais = {}

    def _find(x):
        while pais.get(x, x) != x:
            x = pais[x]
        return x

    for a, b in sorted(pares):
        ra, rb = _find(a), _find(b)
        if ra != rb:
            pais[rb] = ra
    componentes = len({_find(n) if n in pais else n for n in ids})
    n = len(ids)
    densidade = round(2 * len(pares) / (n * (n - 1)), 6) if n > 1 else 0.0
    metricas = {
        "n_nos": n, "n_arestas": len(edges), "por_tipo": por_tipo,
        "n_pares_unicos": len(pares), "componentes": componentes,
        "densidade": densidade,
        "nos_isolados": sum(1 for x in ids if x not in em_par),
        "grupos_coevidencia": stats["grupos_coevidencia"],
        "grupos_capados": stats["grupos_capados"],
    }
    return {"data": data, "gerado_por": "conectoma-vault",
            "fontes": list(DIRS_FONTE),
            "nodes": [{"id": i} for i in ids],
            "edges": edges,
            "sha_por_no": {k: sha_por_no[k] for k in sorted(sha_por_no)},
            "metricas": metricas}


def serializar(snapshot: dict) -> str:
    return json.dumps(snapshot, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- motor

def _adjacencia(edges, modo: str):
    """Par (ordenado) -> vizinhos com peso. Tipado: por par vale a aresta de
    MAIOR |peso| (empate => tipo alfabeticamente menor). Topologia: tudo +1
    (braço b da spec — CONTRADIZ deixa de inibir)."""
    melhor = {}
    for e in edges:
        par = tuple(sorted((e["origem"], e["destino"])))
        if modo == "topologia":
            melhor.setdefault(par, (1.0, ""))
            continue
        chave = (abs(e["peso"]), e["tipo"])
        if par not in melhor:
            melhor[par] = (e["peso"], e["tipo"])
        else:
            atual = melhor[par]
            if (chave[0] > abs(atual[0])
                    or (chave[0] == abs(atual[0]) and chave[1] < atual[1])):
                melhor[par] = (e["peso"], e["tipo"])
    viz = {}
    for (a, b), (w, _t) in melhor.items():
        viz.setdefault(a, []).append((b, w))
        viz.setdefault(b, []).append((a, w))
    for k in viz:
        viz[k].sort(key=lambda x: (-abs(x[1]), x[0]))
    return viz


def _carregar_corpus(vault: Path, ids):
    """{id: texto_lower} — 1 leitura por nota (a mesmas bytes da extração)."""
    vault = Path(vault)
    return {nid: _ler_bytes(vault, nid).decode("utf-8", "ignore").lower()
            for nid in ids}


def motor(snapshot: dict, vault: Path, query: str, modo: str = "tipado",
          top: int = 5, fanout: int = 8, profundidade: int = 2,
          decaimento: float = 0.5, textos=None, teto_s: float = 10.0):
    """Espalhamento de ativação determinístico (zero LLM, SPEC §MOTOR).

    Sementes: match lexical simples (SUBSTRING — igual ao braço grep, para
    isolar o que o GRAFO adiciona) — termo (len>2, igual ao braço grep) no
    NOME do arquivo = 2 pontos, no conteúdo = 1 (nome é evidência mais
    forte; regra documentada). BFS por níveis com NORMALIZAÇÃO POR FAN
    (efeito fan de Anderson): contribuição =
    ativação_fonte * decaimento^nível * peso / grau_total(fonte) — cada nó
    DISTRIBUI sua energia entre todos os vizinhos; clusters densos
    (ex.: repos absorvidos) não amplificam. CONTRADIZ NEGATIVA inibe —
    subtrai; nó com ativação <= 0 NÃO propaga. Fan-out com teto: vizinhos
    por |peso| desc, id como tiebreak. Cada nó expande 1x (BFS clássico).
    """
    t0 = time.monotonic()
    ids = [n["id"] for n in snapshot["nodes"]]
    termos = [t for t in TERMO_RE.findall(query.lower()) if len(t) > 2][:6]
    if textos is None:
        textos = _carregar_corpus(vault, ids)
    sementes = {}
    if termos:
        for nid in ids:
            tl = textos.get(nid)
            if tl is None:
                continue
            nome = nid.lower()
            sc = sum((2 if t in nome else 0) + (1 if t in tl else 0)
                     for t in termos)
            if sc > 0:
                sementes[nid] = float(sc)
    ativacao = dict(sementes)
    viz = _adjacencia(snapshot["edges"], modo)
    expandidos = set()
    nivel_atual = sorted(sementes)
    for nivel in range(1, profundidade + 1):
        proximo = set()
        for no in nivel_atual:                 # ordem determinística
            if ativacao.get(no, 0.0) <= 0 or no in expandidos:
                continue
            expandidos.add(no)
            grau = max(1, len(viz.get(no, ())))          # fan do nó
            for alvo, w in viz.get(no, [])[:fanout]:
                ativacao[alvo] = ativacao.get(alvo, 0.0) + \
                    ativacao[no] * (decaimento ** nivel) * w / grau
                if alvo not in expandidos:
                    proximo.add(alvo)
        nivel_atual = sorted(proximo)
        if not nivel_atual or time.monotonic() - t0 > teto_s:
            break                              # guarda dura: nunca passa do teto
    ranking = sorted(ativacao.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    return {"termos": termos, "n_sementes": len(sementes),
            "modo_motor": modo,
            "tempo_ms": round((time.monotonic() - t0) * 1000, 1),
            "ranking": [{"id": i, "ativacao": round(a, 4),
                         "semente": i in sementes} for i, a in ranking]}


# ---------------------------------------------------------------- refutação

def _recall(top_ids, alvos_ids):
    if not alvos_ids:
        return 0.0
    return len(set(top_ids) & set(alvos_ids)) / len(alvos_ids)


def _braço_lexical(query: str, vault: Path, timeout: int):
    """Braço (a): o baseline VIVO — consultar.py via subprocess
    (grep -ril + payloads Qdrant; é o que as sessões realmente usam)."""
    if not CONSULTAR.exists():
        return [], "consultar ausente"
    try:
        r = subprocess.run(
            [sys.executable, str(CONSULTAR), query, "--top-n", "5"],
            capture_output=True, text=True, timeout=timeout, cwd=str(vault))
        linhas = (r.stdout or "").strip().splitlines()
        for i, ln in enumerate(linhas):
            if ln.startswith("{"):
                dados = json.loads("\n".join(linhas[i:]))
                ids = []
                for ref in dados.get("references", []):
                    p = Path(ref.get("path", ""))
                    if p.is_file():
                        try:
                            ids.append(p.relative_to(vault).as_posix())
                        except ValueError:
                            continue
                return ids[:5], ""
        return [], "zero-hit honesto"
    except subprocess.TimeoutExpired:
        return [], "timeout"
    except (OSError, json.JSONDecodeError) as e:
        return [], _sanear(e)


def refutar(vault: Path, probes_path: Path, paralelo: int = 4,
            timeout: int = 120):
    """O experimento falsificável (SPEC §REFUTAÇÃO — o coração da skill).

    Braços: (a) grep lexical VIVO (consultar.py subprocess) · (b) grafo
    topologia só (pesos=1, inibição desligada) · (c) grafo tipado (o cérebro).
    Métrica: recall@5 médio; SPREAD = (c−a) em pontos percentuais.
    SPREAD > +10 ⇒ TESE_SUPORTADA; ≤ +10 ⇒ TESE_REFUTADA (registra e arquiva).
    Baseline instável (>2 timeouts) ⇒ INCONCLUSIVO — nunca veredito furado.
    """
    vault = Path(vault)
    dataset = json.loads(Path(probes_path).read_text(encoding="utf-8"))
    probes = dataset["probes"]
    snap = extrair(vault, dataset.get("data_rotulagem", "2026-10-01"))
    corpus = _carregar_corpus(vault, [n["id"] for n in snap["nodes"]])
    trabalhos = [(i, p["query"], [a["path"] for a in p["alvos"]])
                 for i, p in enumerate(probes)]
    lexical = {}

    def _braço_a(trab):
        i, q, alvos = trab
        ids, aviso = _braço_lexical(q, vault, timeout)
        return i, _recall(ids, alvos), aviso

    with ThreadPoolExecutor(max_workers=paralelo) as ex:
        for i, r, aviso in ex.map(_braço_a, trabalhos):
            lexical[i] = (r, aviso)

    por_probe = []
    for i, q, alvos in trabalhos:
        topo = [x["id"] for x in motor(snap, vault, q, "topologia", 5,
                                       textos=corpus)["ranking"]]
        tip = [x["id"] for x in motor(snap, vault, q, "tipado", 5,
                                      textos=corpus)["ranking"]]
        por_probe.append({"probe": q, "alvos": len(alvos),
                          "r_lexical": round(lexical[i][0], 4),
                          "r_topologia": round(_recall(topo, alvos), 4),
                          "r_tipado": round(_recall(tip, alvos), 4)})
    n = len(por_probe)

    def _media(k):
        return sum(p[k] for p in por_probe) / n if n else 0.0

    r_a, r_b, r_c = _media("r_lexical"), _media("r_topologia"), _media("r_tipado")
    spread = (r_c - r_a) * 100.0
    erros = sum(1 for i in lexical if lexical[i][1] == "timeout")
    veredito = "TESE_SUPORTADA" if spread > 10.0 else "TESE_REFUTADA"
    if erros > 2:
        veredito = "INCONCLUSIVO_BASELINE_INSTAVEL"
    res = {"n_probes": n,
           "recall_lexical": round(r_a, 4),
           "recall_topologia": round(r_b, 4),
           "recall_tipado": round(r_c, 4),
           "spread_pp": round(spread, 2),
           "limiar_pp": 10.0,
           "erros_baseline": erros,
           "veredito_tese": veredito,
           "por_probe": por_probe}
    return res, snap


# ---------------------------------------------------------------- envelope

GRAFO_VAZIO = {"n_nos": 0, "n_arestas": 0,
              "por_tipo": {"REFERENCIA": 0, "SUPERSEDES": 0, "CONTRADIZ": 0,
                           "COEVIDENCIA": 0, "VALIDA": 0},
              "n_pares_unicos": 0, "componentes": 0, "densidade": 0,
              "nos_isolados": 0, "grupos_coevidencia": 0, "grupos_capados": 0}
QUERY_VAZIA = {"texto": "", "termos": [], "n_sementes": 0, "modo_motor": "",
               "tempo_ms": 0, "ranking": []}
REFUT_VAZIA = {"n_probes": 0, "recall_lexical": 0, "recall_topologia": 0,
               "recall_tipado": 0, "spread_pp": 0, "limiar_pp": 10,
               "erros_baseline": 0, "veredito_tese": "na", "por_probe": []}


def _grafo_da(snap):
    g = dict(GRAFO_VAZIO)
    g.update(snap["metricas"])
    return g


def _envelope(modo, run_id, data, grafo, snapshot_path, rebuild_ok, duracao,
              query_out, refut_out, tel, motivo, ok=True):
    return {
        "exit_status": "ok" if ok else "failed",
        "skill": "conectoma-vault",
        "modo": modo,
        "run_id": run_id,
        "data": data,
        "grafo": grafo,
        "snapshot_path": snapshot_path,
        "rebuild_byte_identico": rebuild_ok,
        "duracao_s": round(duracao, 2),
        "query": query_out,
        "refutacao": refut_out,
        "telemetria": {"evento": tel[0], "rota": tel[1], "aviso": _sanear(tel[2])},
        "motivo": _sanear(motivo),
    }


# ---------------------------------------------------------------- CLI

def cmd_extrair(args):
    t0 = time.monotonic()
    vault = Path(args.vault)
    data = args.data or datetime.now().strftime("%Y-%m-%d")
    snap = extrair(vault, data)
    saida = Path(args.saida) if args.saida else \
        vault / "cerebro-conectoma" / (data + ".json")
    saida.parent.mkdir(parents=True, exist_ok=True)
    corpo = serializar(snap)
    tmp = saida.with_suffix(saida.suffix + ".tmp")
    tmp.write_text(corpo, encoding="utf-8")
    os.replace(tmp, saida)
    rebuild_ok = serializar(extrair(vault, data)) == corpo   # determinismo
    tel = _emitir_spine(vault, "CONECTOMA_SNAPSHOT", args.run_id, str(saida),
                        {"n_nos": snap["metricas"]["n_nos"],
                         "n_arestas": snap["metricas"]["n_arestas"],
                         "data": data})
    out = _envelope("extrair", args.run_id, data, _grafo_da(snap), str(saida),
                    rebuild_ok, time.monotonic() - t0, QUERY_VAZIA, REFUT_VAZIA,
                    tel, "snapshot gravado; rebuild 2x byte-identico=%s"
                         % ("sim" if rebuild_ok else "NAO"))
    return out, 0


def cmd_query(args):
    t0 = time.monotonic()
    vault = Path(args.vault)
    data = datetime.now().strftime("%Y-%m-%d")
    snap = extrair(vault, data)
    m = motor(snap, vault, args.query, args.modo, args.top)
    q = {"texto": args.query, "termos": m["termos"],
         "n_sementes": m["n_sementes"], "modo_motor": m["modo_motor"],
         "tempo_ms": m["tempo_ms"], "ranking": m["ranking"]}
    out = _envelope("query", args.run_id, data, _grafo_da(snap), "em_memoria",
                    False, time.monotonic() - t0, q, REFUT_VAZIA, ("", "", ""),
                    "ranking espalhamento modo=%s top=%d em <10s"
                    % (args.modo, args.top))
    return out, 0


def cmd_refutar(args):
    t0 = time.monotonic()
    vault = Path(args.vault)
    res, snap = refutar(vault, Path(args.probes), args.paralelo, args.timeout)
    tel = _emitir_spine(vault, "CONECTOMA_REFUTACAO", args.run_id, "",
                        {"spread_pp": res["spread_pp"],
                         "veredito": res["veredito_tese"],
                         "n_probes": res["n_probes"]})
    out = _envelope("refutar", args.run_id,
                    datetime.now().strftime("%Y-%m-%d"), _grafo_da(snap),
                    "em_memoria", False, time.monotonic() - t0,
                    QUERY_VAZIA, res, tel,
                    "experimento da tese: recall@5 a=%.3f b=%.3f c=%.3f "
                    "spread=%.2fpp veredito=%s"
                    % (res["recall_lexical"], res["recall_topologia"],
                       res["recall_tipado"], res["spread_pp"],
                       res["veredito_tese"]))
    return out, 0


def cmd_selftest(args):
    """Prova barata do contrato (sem vault): fixture mínima + GBNF."""
    import tempfile
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="conectoma-st-") as td:
        fx = Path(td)
        (fx / "aprendizados").mkdir()
        (fx / "aprendizados/2026-09-30_gm-a.md").write_text(
            "nota a\n[[2026-09-30_gm-b]]\nvalida o conteudo", encoding="utf-8")
        (fx / "aprendizados/2026-09-30_gm-b.md").write_text(
            "nota b", encoding="utf-8")
        (fx / "aprendizados/2026-09-30_gm-c.md").write_text(
            "---\nsupersedes: [[2026-09-30_gm-b]]\n---\nnota c", encoding="utf-8")
        snap = extrair(fx, "2026-01-01")
        tipos = {e["tipo"] for e in snap["edges"]}
        ok = ({"REFERENCIA", "VALIDA", "SUPERSEDES", "COEVIDENCIA"} <= tipos
              and snap["metricas"]["n_nos"] == 3)
    out = _envelope("selftest", args.run_id, "2026-01-01", GRAFO_VAZIO, "",
                    False, time.monotonic() - t0, QUERY_VAZIA, REFUT_VAZIA,
                    ("", "", ""), "selftest ok=%s" % ("sim" if ok else "NAO"),
                    ok=ok)
    return out, (0 if ok else 1)


def main(argv=None):
    ap = argparse.ArgumentParser(description="conectoma-vault — órgão F")
    ap.add_argument("--run-id", default=_run_id())
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("extrair", help="extrai snapshot do conectoma")
    p.add_argument("--vault", default=str(VAULT_DEFAULT))
    p.add_argument("--data", default=None)
    p.add_argument("--saida", default=None)
    p.set_defaults(fn=cmd_extrair)
    p = sub.add_parser("query", help="espalhamento de ativação")
    p.add_argument("query")
    p.add_argument("--modo", default="tipado", choices=["tipado", "topologia"])
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--vault", default=str(VAULT_DEFAULT))
    p.set_defaults(fn=cmd_query)
    p = sub.add_parser("refutar", help="experimento falsificável da tese")
    p.add_argument("--vault", default=str(VAULT_DEFAULT))
    p.add_argument("--probes", default=str(PROBES))
    p.add_argument("--paralelo", type=int, default=4)
    p.add_argument("--timeout", type=int, default=120)
    p.set_defaults(fn=cmd_refutar)
    p = sub.add_parser("selftest", help="prova barata do contrato (sem vault)")
    p.set_defaults(fn=cmd_selftest)
    args = ap.parse_args(argv)
    if not getattr(args, "fn", None):
        ap.print_help()
        return 2
    try:
        g = carregar_grammar()
    except Exception as e:                                    # noqa: BLE001
        print("erro: schema.gbnf nao compila — bug da skill: %s" % e,
              file=sys.stderr)
        return 3
    out, code = args.fn(args)
    payload = json.dumps(out, ensure_ascii=False, indent=1)
    if g is not None and not g.match(payload):
        print("erro: saida fora do schema.gbnf — bug da skill (exit 3)",
              file=sys.stderr)
        return 3
    print(payload)
    return code


if __name__ == "__main__":
    sys.exit(main())
