#!/usr/bin/env python3
"""test_silver.py — TDD do Protocolo Silver (two-phase commit do vault curado).

Provenance: helenizado de Wanderloots "What Is An Agentic Librarian?"
(E-7 idempotente, E-8 contested, E-11 two-phase, E-15 git transacional) +
Julian Goldie "Hermes Obsidian Is ABSURD!" (write-back loop por job).
Hefesto wave-1, 2026-09-28.

NUNCA toca no vault real: fixture tmp_path = vault fake + `git init` no tmp.
"""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import silver  # noqa: E402


# ---------------------------------------------------------------- fixture ---
@pytest.fixture
def vault(tmp_path):
    """Repo fake: raiz git = tmp_path, vault = 'cerebro com IA' dentro (fidelidade
    com produção, onde o vault é aninhado no repo {{DATA_DISK}})."""
    v = tmp_path / "cerebro com IA"
    v.mkdir()
    for cmd in (
        ["git", "init", "-q", str(tmp_path)],
        ["git", "-C", str(tmp_path), "config", "user.name", "Teste"],
        ["git", "-C", str(tmp_path), "config", "user.email", "teste@local"],
    ):
        subprocess.run(cmd, check=True, capture_output=True)
    return v


def call(vault, *args):
    """Roda silver.main com argv de CLI; retorna (rc, out, err)."""
    import io
    import contextlib
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = silver.main(list(args) + ["--vault", str(vault)])
    return rc, out.getvalue(), err.getvalue()


def fm_of(path):
    """Frontmatter dict de um arquivo de proposta."""
    return silver.parse_frontmatter(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ propor ---
def test_propor_cria_arquivo_pendente(vault, tmp_path):
    (vault / "lote.txt").write_text("conteudo proposto\n", encoding="utf-8")
    rc, out, err = call(vault, "propor", "--target", "aprendizados/nota-boa.md",
                        "--operacao", "criar", "--source", "gari:job-42",
                        "--arquivo", str(vault / "lote.txt"))
    assert rc == 0, f"out={out!r} err={err!r}"
    assert "PENDENTE" in out
    pend = vault / "revisao" / "pendente"
    files = list(pend.glob("*.md"))
    assert len(files) == 1, files
    fm = fm_of(files[0])
    for key in ("id", "ts_created", "target", "operacao", "source",
                "content_hash", "status", "links", "open_questions"):
        assert key in fm, f"falta {key} em {fm}"
    assert fm["target"] == "aprendizados/nota-boa.md"
    assert fm["operacao"] == "criar"
    assert fm["source"] == "gari:job-42"
    assert fm["status"] == "pendente"
    body = silver.body_of(files[0].read_text(encoding="utf-8"))
    assert body == "conteudo proposto\n"
    assert fm["content_hash"] == hashlib.sha256(b"conteudo proposto\n").hexdigest()
    assert files[0].name.endswith(f"-{fm['id']}.md")


def test_propor_nota_inline_equivale_arquivo(vault):
    rc, out, _ = call(vault, "propor", "--target", "wiki/x.md", "--operacao", "criar",
                      "--source", "teste", "--nota", "corpo inline")
    assert rc == 0
    files = list((vault / "revisao" / "pendente").glob("*.md"))
    assert len(files) == 1
    assert silver.body_of(files[0].read_text(encoding="utf-8")) == "corpo inline"


def test_propor_criar_sem_conteudo_erro(vault):
    rc, out, err = call(vault, "propor", "--target", "a.md", "--operacao", "criar",
                        "--source", "teste")
    assert rc != 0
    assert "conte" in (out + err).lower()  # 'conteúdo' com ou sem acento


def test_propor_conteudo_duplo_erro(vault, tmp_path):
    f = tmp_path / "c.md"
    f.write_text("x", encoding="utf-8")
    rc, _, err = call(vault, "propor", "--target", "a.md", "--operacao", "criar",
                      "--source", "teste", "--arquivo", str(f), "--nota", "y")
    assert rc != 0


def test_propor_operacao_invalida_erro(vault):
    rc, _, _ = call(vault, "propor", "--target", "a.md", "--operacao", "corromper",
                    "--source", "teste", "--nota", "x")
    assert rc != 0


def test_propor_target_absoluto_ou_escalante_erro(vault):
    rc, _, _ = call(vault, "propor", "--target", "/etc/passwd", "--operacao", "criar",
                    "--source", "t", "--nota", "x")
    assert rc != 0
    rc, _, _ = call(vault, "propor", "--target", "../fora.md", "--operacao", "criar",
                    "--source", "t", "--nota", "x")
    assert rc != 0


def test_propor_remover_sem_conteudo_ok(vault):
    rc, out, _ = call(vault, "propor", "--target", "velharia.md", "--operacao", "remover",
                      "--source", "gari:job-1")
    assert rc == 0
    fm = fm_of(list((vault / "revisao" / "pendente").glob("*.md"))[0])
    assert fm["content_hash"] == hashlib.sha256(b"").hexdigest()
    assert silver.body_of(list((vault / "revisao" / "pendente").glob("*.md"))[0]
                          .read_text(encoding="utf-8")) == ""


# ------------------------------------------------------------------ decidir ---
def id_do(out: str) -> str:
    """Extrai <id8> da linha 'PENDENTE <id8> <path>'."""
    m = re.search(r"PENDENTE ([0-9a-f]{8}) ", out)
    assert m, f"sem id em {out!r}"
    return m.group(1)


def gold_commitado(vault, rel: str, conteudo: str) -> None:
    """Cria arquivo no vault e o commit a (gold limpo)."""
    f = vault / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(conteudo, encoding="utf-8")
    repo = vault.parent
    subprocess.run(["git", "-C", str(repo), "add", "--", str(f.relative_to(repo))],
                   check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", f"gold: {rel}"],
                   check=True, capture_output=True)


def propor_e_decidir(vault, target, operacao, conteudo, veredito="aprovar",
                     source="teste") -> str:
    if operacao == "remover":
        rc, out, err = call(vault, "propor", "--target", target,
                            "--operacao", operacao, "--source", source)
    else:
        assert conteudo, "criar/atualizar exigem conteúdo"
        rc, out, err = call(vault, "propor", "--target", target, "--operacao", operacao,
                            "--source", source, "--nota", conteudo)
    assert rc == 0, err
    pid = id_do(out)
    rc, out, err = call(vault, "decidir", pid, "--veredito", veredito)
    assert rc == 0, err
    return pid


def test_decidir_aprovar_move_sem_tocar_gold(vault):
    rc, out, _ = call(vault, "propor", "--target", "aprendizados/nova.md",
                      "--operacao", "criar", "--source", "t", "--nota", "corpo")
    pid = id_do(out)
    rc, out, err = call(vault, "decidir", pid, "--veredito", "aprovar",
                        "--feedback", "conteúdo confiável")
    assert rc == 0, err
    assert not (vault / "aprendizados" / "nova.md").exists()  # gold INTACTO
    assert list((vault / "revisao" / "pendente").glob("*.md")) == []
    decididas = list((vault / "revisao" / "decididas").glob("*.md"))
    assert len(decididas) == 1
    fm = fm_of(decididas[0])
    assert fm["status"] == "aprovada"
    assert fm["decision"] == "aprovar"
    assert "ts_decided" in fm
    assert fm["human_feedback"] == "conteúdo confiável"


def test_decidir_rejeitar_e_adiar(vault):
    rc, out, _ = call(vault, "propor", "--target", "a.md", "--operacao", "criar",
                      "--source", "t", "--nota", "x")
    pid1 = id_do(out)
    rc, out, _ = call(vault, "propor", "--target", "b.md", "--operacao", "criar",
                      "--source", "t", "--nota", "y")
    pid2 = id_do(out)
    assert call(vault, "decidir", pid1, "--veredito", "rejeitar")[0] == 0
    assert call(vault, "decidir", pid2, "--veredito", "adiar")[0] == 0
    estados = {}
    for f in (vault / "revisao" / "decididas").glob("*.md"):
        fm = fm_of(f)
        estados[fm["id"]] = fm["status"]
    assert estados == {pid1: "rejeitada", pid2: "adiada"}


def test_decidir_veredito_invalido_erro(vault):
    rc, out, _ = call(vault, "propor", "--target", "a.md", "--operacao", "criar",
                      "--source", "t", "--nota", "x")
    pid = id_do(out)
    assert call(vault, "decidir", pid, "--veredito", "talvez")[0] != 0
    # gold da fila intacto: proposta segue pendente
    assert len(list((vault / "revisao" / "pendente").glob("*.md"))) == 1


def test_decidir_id_inexistente_erro(vault):
    assert call(vault, "decidir", "0000beef", "--veredito", "aprovar")[0] != 0


def test_decidir_frontmatter_corrompido_erro_fail_closed(vault):
    pend = vault / "revisao" / "pendente"
    pend.mkdir(parents=True)
    (pend / "corrupto.md").write_text(
        "---\nid: deadbeef\ntarget: x.md\n---\ncorpo\n", encoding="utf-8")
    rc, out, err = call(vault, "decidir", "deadbeef", "--veredito", "aprovar")
    assert rc == 2
    assert "incompleto" in err  # AVISO nomeia o defeito — nada silencioso
    assert (pend / "corrupto.md").exists()  # não moveu lixo


def test_decidir_gold_existente_bytes_intactos(vault):
    gold_commitado(vault, "gold/nota.md", "ouro original\n")
    pid = propor_e_decidir(vault, "gold/nota.md", "atualizar", "usurpador")
    assert (vault / "gold" / "nota.md").read_text(encoding="utf-8") == "ouro original\n"


# ------------------------------------------------------------------ aplicar ---
def arquivos_do_ultimo_commit(vault) -> set:
    repo = vault.parent
    r = subprocess.run(["git", "-C", str(repo), "show", "--name-only", "--format="],
                       capture_output=True, text=True, check=True)
    return {l for l in r.stdout.splitlines() if l.strip()}


def ultima_msg(vault) -> str:
    r = subprocess.run(["git", "-C", str(vault.parent), "log", "-1", "--format=%s"],
                       capture_output=True, text=True, check=True)
    return r.stdout.strip()


def test_aplicar_criar_escreve_e_commita_so_paths_meus(vault):
    pid = propor_e_decidir(vault, "aprendizados/nova.md", "criar", "corpo novo\n")
    rc, out, err = call(vault, "aplicar", "--id", pid)
    assert rc == 0, f"{out!r} {err!r}"
    assert (vault / "aprendizados" / "nova.md").read_text(encoding="utf-8") == "corpo novo\n"
    # data derivada do FS (glob), NÃO hard-codada: o produto carimba
    # date.today() no momento do `propor` — imune a virada de data
    decidida = list((vault / "revisao" / "decididas").glob(f"*nova-{pid}.md"))[0]
    fm = fm_of(decidida)
    assert fm["status"] == "aplicada" and "ts_applied" in fm
    assert ultima_msg(vault) == f"silver(apply): {pid} → aprendizados/nova.md"
    arqs = arquivos_do_ultimo_commit(vault)
    assert "cerebro com IA/aprendizados/nova.md" in arqs
    assert f"cerebro com IA/revisao/decididas/{decidida.name}" in arqs
    # atomicidade: NADA além dos paths tocados entrou no commit
    assert all(a.startswith("cerebro com IA/") for a in arqs), arqs


def test_aplicar_remover_git_rm(vault):
    gold_commitado(vault, "velho/lixo.md", "velharia\n")
    pid = propor_e_decidir(vault, "velho/lixo.md", "remover", "")
    rc, out, err = call(vault, "aplicar", "--id", pid)
    assert rc == 0, err
    assert not (vault / "velho" / "lixo.md").exists()
    assert "velho/lixo.md" in ultima_msg(vault)
    r = subprocess.run(["git", "-C", str(vault.parent), "ls-files"],
                       capture_output=True, text=True, check=True)
    assert "cerebro com IA/velho/lixo.md" not in r.stdout  # saiu do index


def test_aplicar_criar_target_existente_pula_nunca_sobrescreve(vault):
    gold_commitado(vault, "ja/existe.md", "conteudo original\n")
    pid = propor_e_decidir(vault, "ja/existe.md", "criar", "usurpador\n")
    rc, out, err = call(vault, "aplicar", "--id", pid)
    assert rc == 1  # nada aplicado
    assert (vault / "ja" / "existe.md").read_text(encoding="utf-8") == "conteudo original\n"


def test_aplicar_target_sujo_pula_com_aviso(vault):
    gold_commitado(vault, "gold/sujo.md", "versão commitada\n")
    (vault / "gold" / "sujo.md").write_text("modificada fora\n", encoding="utf-8")
    pid = propor_e_decidir(vault, "gold/sujo.md", "atualizar", "nova versão\n")
    rc, out, err = call(vault, "aplicar", "--id", pid)
    assert rc == 1
    assert "sujo" in (out + err)
    assert (vault / "gold" / "sujo.md").read_text(encoding="utf-8") == "modificada fora\n"
    fm = fm_of(list((vault / "revisao" / "decididas").glob(f"*{pid}.md"))[0])
    assert fm["status"] == "aprovada"  # proposta intacta, gold intacto


def n_commits(vault) -> int:
    r = subprocess.run(["git", "-C", str(vault.parent), "rev-list", "--count", "--all"],
                       capture_output=True, text=True, check=True)
    return int(r.stdout.strip() or 0)


def test_aplicar_dry_run_nao_muta_nada(vault):
    pid = propor_e_decidir(vault, "d/ry.md", "criar", "não escreve\n")
    antes = n_commits(vault)
    rc, out, err = call(vault, "aplicar", "--id", pid, "--dry-run")
    assert rc == 0, err
    assert "dry-run" in out
    assert not (vault / "d" / "ry.md").exists()          # gold não tocado
    assert n_commits(vault) == antes                     # nenhum commit novo
    fm = fm_of(list((vault / "revisao" / "decididas").glob(f"*{pid}.md"))[0])
    assert fm["status"] == "aprovada"                    # proposta não avançou


def test_aplicar_rejeitada_recusado(vault):
    rc, out, _ = call(vault, "propor", "--target", "r.md", "--operacao", "criar",
                      "--source", "t", "--nota", "x")
    pid = id_do(out)
    call(vault, "decidir", pid, "--veredito", "rejeitar")
    rc, _, err = call(vault, "aplicar", "--id", pid)
    assert rc == 2
    assert not (vault / "r.md").exists()


def test_aplicar_todas_aprovadas_batch(vault):
    propor_e_decidir(vault, "lote/a.md", "criar", "A\n")
    propor_e_decidir(vault, "lote/b.md", "criar", "B\n")
    rc, out, err = call(vault, "aplicar", "--todas-aprovadas")
    assert rc == 0, err
    assert (vault / "lote" / "a.md").exists() and (vault / "lote" / "b.md").exists()
    # duas aplicações = dois commits silver(apply)
    r = subprocess.run(["git", "-C", str(vault.parent), "log", "--format=%s"],
                       capture_output=True, text=True, check=True)
    assert r.stdout.count("silver(apply):") == 2


# ---------------------------------------------------------------- contested ---
def test_aplicar_atualizar_target_existente_vira_contested(vault):
    gold_commitado(vault, "gold/nota.md", "ouro original\n")
    pid = propor_e_decidir(vault, "gold/nota.md", "atualizar", "conteúdo novo\n")
    rc, out, err = call(vault, "aplicar", "--id", pid)
    assert rc == 0, err
    assert "CONTESTED" in out
    # gold INTACTO — uma decisão só jamais sobrescreve
    assert (vault / "gold" / "nota.md").read_text(encoding="utf-8") == "ouro original\n"
    nota = vault / "revisao" / "conflitos" / f"{pid}.md"
    conflito = nota.read_text(encoding="utf-8")
    assert "## Antes" in conflito and "ouro original" in conflito
    assert "## Proposto" in conflito and "conteúdo novo" in conflito
    fm = fm_of(list((vault / "revisao" / "decididas").glob(f"*{pid}.md"))[0])
    assert fm["contested"] is True
    assert fm["status"] == "aprovada"  # ainda não aplicada
    assert f"silver(conflict): {pid} → gold/nota.md" in log_msgs(vault)


def test_contested_reaplicar_sem_segunda_decisao_pula(vault):
    gold_commitado(vault, "gold/nota.md", "ouro\n")
    pid = propor_e_decidir(vault, "gold/nota.md", "atualizar", "novo\n")
    call(vault, "aplicar", "--id", pid)  # → contested
    rc, out, err = call(vault, "aplicar", "--id", pid)
    assert rc == 1
    assert "contested" in (out + err)
    assert (vault / "gold" / "nota.md").read_text(encoding="utf-8") == "ouro\n"


def test_aprovar_conflito_segunda_decisao_aplica(vault):
    gold_commitado(vault, "gold/nota.md", "ouro\n")
    pid = propor_e_decidir(vault, "gold/nota.md", "atualizar", "vencedor\n")
    call(vault, "aplicar", "--id", pid)  # contested
    rc, out, err = call(vault, "decidir", pid, "--veredito", "aprovar-conflito",
                        "--feedback", "humano leu o diff e assumiu")
    assert rc == 0, err
    fm = fm_of(list((vault / "revisao" / "decididas").glob(f"*{pid}.md"))[0])
    assert fm["decision"] == "aprovar-conflito"
    assert fm["human_feedback"] == "humano leu o diff e assumiu"
    rc, out, err = call(vault, "aplicar", "--id", pid)
    assert rc == 0, err
    assert (vault / "gold" / "nota.md").read_text(encoding="utf-8") == "vencedor\n"
    fm = fm_of(list((vault / "revisao" / "decididas").glob(f"*{pid}.md"))[0])
    assert fm["status"] == "aplicada"
    assert f"silver(apply): {pid} → gold/nota.md" in log_msgs(vault)


def test_aprovar_conflito_sem_contested_erro(vault):
    pid = propor_e_decidir(vault, "sem/gold.md", "criar", "x\n")  # aprovada normal
    rc, _, err = call(vault, "decidir", pid, "--veredito", "aprovar-conflito")
    assert rc == 2
    assert "contested" in err


def log_msgs(vault) -> str:
    r = subprocess.run(["git", "-C", str(vault.parent), "log", "--format=%s"],
                       capture_output=True, text=True, check=True)
    return r.stdout


# ------------------------------------------------------------ idempotência ---
def test_propor_idempotente_contra_aplicada(vault):
    pid = propor_e_decidir(vault, "idem/nota.md", "criar", "mesmo conteúdo\n")
    call(vault, "aplicar", "--id", pid)
    # re-propor o MESMO target+conteúdo já aplicado → IDEMPOTENTE, nada criado
    rc, out, err = call(vault, "propor", "--target", "idem/nota.md",
                        "--operacao", "criar", "--source", "outro-job",
                        "--nota", "mesmo conteúdo\n")
    assert rc == 0, err
    assert f"IDEMPOTENTE {pid}" in out
    assert list((vault / "revisao" / "pendente").glob("*.md")) == []


def test_propor_conteudo_diferente_nao_e_idempotente(vault):
    pid = propor_e_decidir(vault, "idem/nota.md", "criar", "conteúdo A\n")
    call(vault, "aplicar", "--id", pid)
    rc, out, err = call(vault, "propor", "--target", "idem/nota.md",
                        "--operacao", "criar", "--source", "job",
                        "--nota", "conteúdo B\n")
    assert rc == 0 and "IDEMPOTENTE" not in out
    assert len(list((vault / "revisao" / "pendente").glob("*.md"))) == 1


def test_propor_pendente_duplicada_nao_bloqueia(vault):
    """Só APLICADA bloqueia (E-7 literal); pendente igual não trava a fila."""
    call(vault, "propor", "--target", "fila/x.md", "--operacao", "criar",
         "--source", "job", "--nota", "igual\n")
    rc, out, _ = call(vault, "propor", "--target", "fila/x.md", "--operacao", "criar",
                      "--source", "job", "--nota", "igual\n")
    assert rc == 0
    assert len(list((vault / "revisao" / "pendente").glob("*.md"))) == 2


# ----------------------------------------------------------------- auditar ---
def test_auditar_conta_categorias(vault):
    gold_commitado(vault, "aud/gold.md", "x\n")
    call(vault, "propor", "--target", "aud/p1.md", "--operacao", "criar",
         "--source", "j", "--nota", "1\n")   # pendente
    call(vault, "propor", "--target", "aud/p2.md", "--operacao", "criar",
         "--source", "j", "--nota", "2\n")   # pendente
    pid_aprov = propor_e_decidir(vault, "aud/aprov.md", "criar", "3\n")
    pid_contest = propor_e_decidir(vault, "aud/gold.md", "atualizar", "4\n")
    call(vault, "aplicar", "--id", pid_contest)            # → contested
    pid_ok = propor_e_decidir(vault, "aud/ok.md", "criar", "5\n")
    call(vault, "aplicar", "--id", pid_ok)                # → aplicada
    rc, out, err = call(vault, "auditar")
    assert rc == 0, err
    assert re.search(r"^pendente\s+2\b", out, re.M)
    assert re.search(r"^aprovada_nao_aplicada\s+1\b", out, re.M)
    assert re.search(r"^contested\s+1\b", out, re.M)
    assert re.search(r"^aplicada_ultima10\s+1\b", out, re.M)
    assert pid_ok in out and pid_aprov in out and pid_contest in out
    # aplicada lista target e operacao
    assert "criar" in out and "aud/ok.md" in out


def test_auditar_vazio_ok(vault):
    rc, out, err = call(vault, "auditar")
    assert rc == 0
    assert re.search(r"^pendente\s+0\b", out, re.M)


# ------------------------------------------------------- smoke CLI (shell) ---
def test_cli_subprocess_end_to_end(vault):
    """Entry point real: python3 silver.py <cmd> --vault <fake> — shebang, argv,
    exit code e todas as fases num fluxo só."""
    silver_py = Path(silver.__file__)
    repo = str(vault.parent)

    def run(*args):
        r = subprocess.run([sys.executable, str(silver_py), *args, "--vault", str(vault)],
                           capture_output=True, text=True)
        return r.returncode, r.stdout, r.stderr

    rc, out, err = run("propor", "--target", "smoke/nova.md", "--operacao", "criar",
                       "--source", "smoke", "--nota", "do cli\n")
    assert rc == 0, err
    pid = id_do(out)
    rc, out, err = run("decidir", pid, "--veredito", "aprovar")
    assert rc == 0, err
    rc, out, err = run("aplicar", "--id", pid)
    assert rc == 0, err
    assert (vault / "smoke" / "nova.md").exists()
    rc, out, err = run("auditar")
    assert rc == 0 and re.search(r"^aplicada_ultima10\s+1\b", out, re.M)
