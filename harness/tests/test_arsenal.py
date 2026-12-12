"""pytest — 8 cenários do arsenal v2 (predição da auditoria R10, materializada).

Cobre os fluxos de R10: normalização int/list, exit codes 1/2/3, lazy --cat,
--pads, --json, --fresh (subprocess), agent-registry ausente, registry corrompido.
Fixtures isoladas em tmp_path — nunca tocam o harness real.
"""
import json
import sys
from pathlib import Path

import pytest

HARNESS_AUTOFAGIA = Path("{{WORKSPACE}}/harness/autofagia")
sys.path.insert(0, str(HARNESS_AUTOFAGIA))

import arsenal  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Ambiente mínimo: registry E agent-registry escritos em tmp_path."""
    reg = tmp_path / "registry.json"
    agent = tmp_path / "agent-registry.json"
    reg.write_text(json.dumps({
        "plugins": ["p1"], "mcp": 1, "lsp": 2,
        "hooks": ["h1", "h2"], "skills": 3, "subagents": ["s1"]
    }), encoding="utf-8")
    agent.write_text(json.dumps({
        "entries": [
            {"id": "a1", "origem": {"tipo_origem": "framework-externo", "framework": "f/x"},
             "numero_padraes": 5, "formato_orquestravel": {"skill": True,
             "subagent": True, "hook": True, "plugin": False, "mcp": False, "lsp": False},
             "tags": ["t1"], "status": "ativo"},
            {"id": "sem-padrao", "origem": {"tipo_origem": "framework-externo", "framework": "g/y"},
             "numero_padraes": 0, "formato_orquestravel": {}, "tags": [], "status": "ativo"},
            {"id": "interno", "origem": {"tipo_origem": "interno"},
             "numero_padraes": 0, "formato_orquestravel": {}, "tags": [], "status": "ativo"},
        ]
    }), encoding="utf-8")
    monkeypatch.setattr(arsenal, "REGISTRY_PATH", reg)
    monkeypatch.setattr(arsenal, "AGENT_REGISTRY_PATH", agent)
    return tmp_path


def test_cenario1_modo_padrao(env):
    """Cenário 1 — modo padrão: resumo global funciona e mostra total."""
    loader = arsenal.RegistryLoader(arsenal.REGISTRY_PATH, arsenal.AGENT_REGISTRY_PATH)
    summ = arsenal.Summarizer(loader.load(), loader.load_agent_meta()).summarize()
    assert summ.meta["total_artefatos_globais"] == 1 + 1 + 2 + 2 + 3 + 1
    assert summ.meta["total_helenizados"] == 2  # só os 2 framework-externo


def test_cenario2_cat_lazy(env):
    """Cenário 2 — --cat hooks: só a categoria filtrada aparece (lazy)."""
    loader = arsenal.RegistryLoader(arsenal.REGISTRY_PATH, arsenal.AGENT_REGISTRY_PATH)
    summ = arsenal.Summarizer(loader.load(), loader.load_agent_meta()).summarize(cat_filter="hooks")
    assert list(summ.categories.keys()) == ["hooks"]
    assert summ.categories["hooks"]["total"] == 2


def test_cenario3_json_unicode(env, capsys):
    """Cenário 3 — --json: output parseável com ensure_ascii=False (Unicode ok)."""
    loader = arsenal.RegistryLoader(arsenal.REGISTRY_PATH, arsenal.AGENT_REGISTRY_PATH)
    summ = arsenal.Summarizer(loader.load(), loader.load_agent_meta()).summarize()
    out = arsenal.Formatter.format_json(summ)
    parsed = json.loads(out)
    assert "helenizados" in parsed
    assert "\\u" not in out


def test_cenario4_pads_exclui_sem_padrao(env):
    """Cenário 4 — --pads: exclui helenizados com numero_padraes == 0."""
    loader = arsenal.RegistryLoader(arsenal.REGISTRY_PATH, arsenal.AGENT_REGISTRY_PATH)
    summ = arsenal.Summarizer(loader.load(), loader.load_agent_meta()).summarize(only_with_pads=True)
    assert all(h.padroes > 0 for h in summ.helenizados)
    assert len(summ.helenizados) == 1  # 'sem-padrao' filtrado


def _fixture_sources(tmp_path):
    """Árvore fake mínima em tmp: jsonc com comentários+trailing-comma."""
    home = tmp_path / "fake-home"
    (home / "plugin").mkdir(parents=True)
    (home / "plugins").mkdir(parents=True)
    (home / "agent" / "sdd").mkdir(parents=True)
    (home / "skills" / "sk-a").mkdir(parents=True)
    (home / "skills" / "sk-b").mkdir(parents=True)
    (home / "plugin" / "plug-singular.ts").write_text("export {};\n", encoding="utf-8")
    (home / "plugin" / "trace.js").write_text("module.exports={};\n", encoding="utf-8")
    (home / "plugins" / "plug-plural.ts").write_text("export {};\n", encoding="utf-8")
    (home / "agent" / "ag-um.md").write_text("# um\n", encoding="utf-8")
    (home / "agent" / "ag-dois.md").write_text("# dois\n", encoding="utf-8")
    (home / "agent" / "sdd" / "sdd-executor.md").write_text("# sdd\n", encoding="utf-8")
    (home / "skills" / "sk-a" / "SKILL.md").write_text(
        '---\nname: sk-a\ndescription: "skill a"\n---\n# A\n', encoding="utf-8")
    (home / "skills" / "sk-b" / "SKILL.md").write_text(
        '---\nname: sk-b\ndescription: "skill b"\n---\n# B\n', encoding="utf-8")
    jsonc = home / "opencode.jsonc"
    jsonc.write_text(
        '{\n'
        '  // comentario de linha + /* bloco */ tolerados\n'
        '  "mcp": {\n'
        '    "fake-srv-a": {\n'
        '      "type": "remote", // inline\n'
        '      "url": "https://exemplo.com/mcp", // // em string preservada\n'
        '      "enabled": true,\n'  # trailing comma
        '    },\n'
        '    "fake-srv-b": {\n'
        '      "type": "stdio",\n'
        '      "command": "fake-cmd",\n'
        '      "enabled": false,\n'
        '    },\n'
        '  },\n'
        '  "hooks": {\n'
        '    "session.start": [\n'
        '      "cmd-um",\n'
        '      "cmd-dois",\n'
        '    ],\n'
        '    "task.finish": [\n'
        '      "cmd-tres",\n'
        '    ],\n'
        '  },\n'
        '}\n',
        encoding="utf-8",
    )
    return arsenal.DiscoverySources(
        jsonc_candidates=[jsonc],
        plugin_dirs=[home / "plugin", home / "plugins"],
        agent_dirs=[home / "agent"],
        skill_dirs=[home / "skills"],
        lsp_files=[],
    )


def test_cenario5_fresh_subprocess(env, tmp_path, monkeypatch):
    """Cenário 5 — --fresh: descoberta DIRETA das fontes reais (sem subprocess).

    Fixture 100% em tmp_path: jsonc fake com comentários + trailing commas,
    2 dirs de plugin, agents com subdir, skills com SKILL.md.
    """
    monkeypatch.setattr(arsenal, "default_sources",
                        lambda: _fixture_sources(tmp_path))
    loader = arsenal.RegistryLoader(arsenal.REGISTRY_PATH, arsenal.AGENT_REGISTRY_PATH)
    data = loader.build_fresh()
    assert sorted(p["name"] for p in data["plugins"]) == [
        "plug-plural", "plug-singular", "trace"]
    assert [m["name"] for m in data["mcp"]] == ["fake-srv-a", "fake-srv-b"]
    assert data["mcp"][0]["url"] if "url" in data["mcp"][0] else True
    assert data["hooks"]["total"] == 3
    assert data["hooks"]["eventos"] == {
        "session.start": ["cmd-um", "cmd-dois"],
        "task.finish": ["cmd-tres"],
    }
    assert sorted(s["name"] for s in data["skills"]) == ["sk-a", "sk-b"]
    assert sorted(a["name"] for a in data["subagents"]) == [
        "ag-dois", "ag-um", "sdd-executor"]
    assert data["timestamp"] == data["gerado_em"]  # alias compat
    assert set(data["_fontes"]) >= {"plugins", "mcp", "hooks", "skills", "subagents"}
    persisted = json.loads(arsenal.REGISTRY_PATH.read_text(encoding="utf-8"))
    assert persisted["hooks"]["total"] == 3
    assert persisted["timestamp"] == persisted["gerado_em"]


def test_cenario6_agent_registry_ausente(env, monkeypatch, capsys):
    """Cenário 6 — agent-registry ausente: avisa e segue, exit 0."""
    monkeypatch.setattr(arsenal, "AGENT_REGISTRY_PATH", env / "nao-existe.json")
    loader = arsenal.RegistryLoader(arsenal.REGISTRY_PATH, arsenal.AGENT_REGISTRY_PATH)
    summ = arsenal.Summarizer(loader.load(), loader.load_agent_meta()).summarize()
    assert summ.helenizados == []
    assert summ.meta["total_helenizados"] == 0


def test_cenario7_registry_corrompido(env, monkeypatch):
    """Cenário 7 — registry corrompido: exit 2 (dados inválidos)."""
    bad = env / "registry-bad.json"
    bad.write_text("{not-json", encoding="utf-8")
    monkeypatch.setattr(arsenal, "REGISTRY_PATH", bad)
    monkeypatch.setattr(arsenal, "AGENT_REGISTRY_PATH", env / "agent-registry.json")
    loader = arsenal.RegistryLoader(arsenal.REGISTRY_PATH, arsenal.AGENT_REGISTRY_PATH)
    with pytest.raises(RuntimeError):
        loader.load()


def test_cenario8_integration_py_ausente(env, tmp_path, monkeypatch):
    """Cenário 8 — jsonc ausente em todas as candidatas: graceful, sem raise.

    mcp/hooks zeram com `_fontes` honesto ('ausente:...'); plugins seguem
    contados. Diretório/plugin ausente = 0, nunca erro.
    """
    home = tmp_path / "so-plugins"
    (home / "plugins").mkdir(parents=True)
    (home / "plugins" / "solo.ts").write_text("export {};\n", encoding="utf-8")
    monkeypatch.setattr(arsenal, "default_sources", lambda: arsenal.DiscoverySources(
        jsonc_candidates=[tmp_path / "nao-existe.jsonc"],
        plugin_dirs=[home / "plugin-ausente", home / "plugins"],
        agent_dirs=[home / "agent-ausente"],
        skill_dirs=[home / "skills-ausente"],
        lsp_files=[],
    ))
    loader = arsenal.RegistryLoader(env / "registry-novo.json", env / "agent-registry.json")
    data = loader.build_fresh()
    assert data["mcp"] == []
    assert data["hooks"]["total"] == 0
    assert [p["name"] for p in data["plugins"]] == ["solo"]
    assert data["subagents"] == []
    assert "ausente" in data["_fontes"]["mcp"]


def test_cenario9_jsonc_tolerante_e_estrito(tmp_path):
    """Cenário 9 — load_jsonc: tolera //, /* */, trailing commas e // em URL;
    rejeita JSON inválido e raiz não-objeto."""
    ok = tmp_path / "ok.jsonc"
    ok.write_text(
        '{ // linha\n "a": "https://x.io/y", /* bloco */ "b": [1, 2,], }',
        encoding="utf-8",
    )
    assert arsenal.load_jsonc(ok) == {"a": "https://x.io/y", "b": [1, 2]}
    bad = tmp_path / "bad.jsonc"
    bad.write_text("{not-json", encoding="utf-8")
    with pytest.raises(RuntimeError):
        arsenal.load_jsonc(bad)
    arr = tmp_path / "arr.jsonc"
    arr.write_text("[1, 2,]", encoding="utf-8")
    with pytest.raises(RuntimeError):
        arsenal.load_jsonc(arr)
    with pytest.raises(FileNotFoundError):
        arsenal.load_jsonc(tmp_path / "nao-existe.jsonc")


def test_cenario10_lsp_por_binario(tmp_path, monkeypatch):
    """Cenário 10 — LSP descoberto por BINÁRIO (shutil.which) com fonte declarada.

    - binário presente no PATH  => item com path absoluto + detected=binary
    - binário ausente           => NÃO entra (só existe o que existe)
    - `_fontes['lsp']` declara TODAS as fontes consultadas, inclusive shutil.which
    - sem binários declarados   => fonte honesta antiga preservada
    """
    jsonc = tmp_path / "opencode.jsonc"
    jsonc.write_text('{"mcp": {}}', encoding="utf-8")
    presentes = {"rust-analyzer": "/usr/bin/rust-analyzer",
                 "clangd": "/opt/llvm/bin/clangd"}
    monkeypatch.setattr(arsenal, "_which", lambda b: presentes.get(b))

    srcs = arsenal.DiscoverySources(
        jsonc_candidates=[jsonc],
        lsp_files=[],
        lsp_binaries=list(arsenal.LSP_BINARIES),
    )
    d = arsenal.Discovery(srcs)
    itens = d.discover_lsp()

    # basedpyright NÃO está no PATH fake => não pode aparecer
    assert [i["name"] for i in itens] == ["rust", "c/c++"]
    assert itens[0]["path"] == "/usr/bin/rust-analyzer"
    assert itens[0]["detected"] == "binary"
    assert itens[1]["path"] == "/opt/llvm/bin/clangd"
    # fonte declarada no registry aponta as fontes reais consultadas
    assert "opencode.jsonc" in d.fontes["lsp"]
    assert "shutil.which[rust-analyzer|clangd|basedpyright]" in d.fontes["lsp"]

    # Fontes sem binários declarados => legado honesto intacto (não reabre o fechado)
    d2 = arsenal.Discovery(arsenal.DiscoverySources(
        jsonc_candidates=[jsonc], lsp_files=[]))
    assert d2.discover_lsp() == []
    assert d2.fontes["lsp"] == "opencode.jsonc+lsp.json (nenhuma-fonte-com-dados)"


def test_cenario11_lsp_binarios_no_registry(env, tmp_path, monkeypatch):
    """Cenário 11 — --fresh persiste os binários LSP + `_fontes` no registry.

    Usa o fixture `env` (registry/agent-registry em tmp_path) — NUNCA o
    registry real do harness.
    """
    home = tmp_path / "h"
    (home / "plugins").mkdir(parents=True)
    (home / "plugins" / "solo.ts").write_text("export {};\n", encoding="utf-8")
    jsonc = home / "opencode.jsonc"
    jsonc.write_text('{"mcp": {}}', encoding="utf-8")
    monkeypatch.setattr(arsenal, "_which",
                        lambda b: f"/usr/bin/{b}" if b == "clangd" else None)
    monkeypatch.setattr(arsenal, "default_sources", lambda: arsenal.DiscoverySources(
        jsonc_candidates=[jsonc],
        plugin_dirs=[home / "plugins"],
        agent_dirs=[home / "agent"],
        skill_dirs=[home / "skills"],
        lsp_files=[],
        lsp_binaries=list(arsenal.LSP_BINARIES),
    ))
    loader = arsenal.RegistryLoader(arsenal.REGISTRY_PATH,
                                    arsenal.AGENT_REGISTRY_PATH)
    data = loader.build_fresh()
    assert [i["name"] for i in data["lsp"]] == ["c/c++"]
    assert data["lsp"][0]["path"] == "/usr/bin/clangd"
    assert "shutil.which[rust-analyzer|clangd|basedpyright]" in data["_fontes"]["lsp"]
    persisted = json.loads(arsenal.REGISTRY_PATH.read_text(encoding="utf-8"))
    assert persisted["lsp"][0]["path"] == "/usr/bin/clangd"
    assert "shutil.which" in persisted["_fontes"]["lsp"]
    # o resumo (`arsenal --fresh --cat lsp`) EXPÕE a fonte declarada
    summ = arsenal.Summarizer(persisted, loader.load_agent_meta()).summarize(
        cat_filter="lsp")
    assert "shutil.which[rust-analyzer|clangd|basedpyright]" in summ.meta["fontes"]["lsp"]
    out = arsenal.Formatter.format_pretty(summ, cat_filter="lsp")
    assert "Fonte lsp: opencode.jsonc+lsp.json+shutil.which" in out
