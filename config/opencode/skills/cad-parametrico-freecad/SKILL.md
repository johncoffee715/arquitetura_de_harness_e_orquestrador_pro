---
name: cad-parametrico-freecad
description: "LLM dirige FreeCAD parametrico via Python API executado em freecadcmd headless — gera peca 3D, valida ambiente."
category: skill-cad
version: 1.0.0
date: 2026-09-30
author: hefesto-forja (run e52a1b97-4d3c-4f8a-9b2e-7c6d01f59a24)
provenance: padrao absorvido de /tmp/opencode/hefesto-mix-2026-09-30/deltas/c-cad.json (videos M5KOgtk9VfI + 6trAkQY5_kc); app externo Neca-Nat/FreeCAD-mcp EXPURGADO (autofagia) — so o conceito vive aqui
---

# cad-parametrico-freecad — LLM gera Python, FreeCAD executa

> Pattern-native, zero dependencia externa. NENHUMA lib python alem stdlib.
> NUNCA importar FreeCAD-mcp ou qualquer repositorio externo (anti-padrao proibido).

## 1. Quando usar

- Pedido de peca 3D parametrica (suporte, bracket, caixa, flange, gabarito de furo).
- Gerar/editar modelo FreeCAD por prompt em linguagem natural (PT ou EN).
- Validar ambiente FreeCAD local antes de qualquer geracao (`mecanica.py`).
- Entregar `.FCStd` / `.stl` / `.step` via `freecadcmd` headless.

Nao usar para: diagramas 2D (archify), render de video (aprimoro-video),
validacao geometrica fina com tolerancia (nao_coberto_no_video — ver 5).

## 2. Padrao absorvido (fonte factual, sem copiar nomes externos)

Fonte: `c-cad.json`, deltas `2026-09-30-c-cad-mcp-rpc-bridge`,
`2026-09-30-c-cad-screenshot-feedback-loop`,
`2026-09-30-c-cad-python-api-text-vs-image`,
`2026-09-30-c-cad-parametric-feature-tree`,
`2026-09-30-c-cad-guard-rails-reais` (videos M5KOgtk9VfI, 6trAkQY5_kc).

O padrao, expurgado do app externo (autofagia, ver 3):

```
1. Usuario descreve a peca em linguagem natural (dimensoes em mm).
2. LLM raciocina o que construir e escreve codigo Python da API FreeCAD
   (workbench Part Design, feature tree propria — cada dimensao/feature
   segue parametrica e editavel por prompt posterior).
3. O codigo e executado pelo FreeCAD (aqui: freecadcmd headless local,
   NAO servidor RPC externo) e constroi a peca.
4. O FreeCAD devolve resultado texto (nomes de objetos, dimensoes,
   sucesso/erro). Opcional: screenshot do viewport para correcao visual
   passo a passo (modo texto-puro economiza tokens em sessoes longas).
5. Ambiguidades (raio de fillet, diametro/profundidade de furo) viram
   PERGUNTA ao usuario com default engenheirado — nunca chute silencioso.
6. Loop repete passo a passo ate a peca fechar; salvar explicito antes
   de fechar (o upstream fechava docs sem avisar — aqui e fail-closed).
```

## 3. Autofagia — o DEVIATHOR expurgado (nao instalar, nao importar)

Expurgado do delta `2026-09-30-c-cad-repo-instalacao-literal`, que fica
registrado APENAS como referencia do que NAO fazer:

- NAO instalar `github.com/Neca-Nat/FreeCAD-mcp` como workbench/Mod.
- NAO lancar via UVX (`uvx freecad-mcp`, tipo STDIO).
- NAO usar botao "Start RPC Server" nem pasta `Mod/` em AppData/Roaming.
- NAO depender de app desktop com servidor interno nem de ChatGPT/Claude
  especifico como controlador.

SO fica o padrao (secao 2). A skill vive sozinha: LLM gera Python,
`freecadcmd` executa, `mecanica.py` valida.

## 4. Checklist pre-run (obrigatorio, fail-closed)

1. `python3 mecanica.py` — valida `freecad` + `freecadcmd` via
   `shutil.which`. Sem binario => `exit_status: "incompleto"`, NAO assumir.
2. Dimensoes do pedido completas? Faltando raio/diametro/profundidade =>
   PERGUNTAR com default (ex. fillet < 10 mm p/ evitar erro geometrico,
   fonte: delta guard-rails-reais) — nunca chutar.
3. Codigo Python SOMENTE API `FreeCAD`/`PartDesign` documentada; sem
   `os.system`, `subprocess`, rede, ou escrita fora do path de saida.
4. Salvar explicito (`.FCStd`) antes de qualquer close; close-all sem save
   = recusado (fail-closed, fonte: delta guard-rails-reais).
5. Screenshot do viewport: NAO implementado aqui (ver 5) — declarar no
   relatorio, nao fingir feedback visual.

## 5. Formato de saida esperado

- **Codigo Python FreeCAD API**: script `.py`/`.FCMacro` que abre (ou cria)
  documento, modela no Part Design com feature tree nomeada, recomputa e
  salva `.FCStd`; exporta `.stl`/`.step` se pedido.
- **Comando em freecadcmd**: `freecadcmd script.py` (headless; GUI `freecad`
  so se o usuario pedir iteracao visual manual).
- **Retorno tipado**: JSON casando `schema.gbnf`
  (`exit_status` = `completo` | `incompleto` | `falha`, sem loop).

## 6. Limitacoes honestas

- **Screenshot loop nao implementado aqui.** `mecanica.py::render_screenshot()`
  declara `unsupported`: `freecadcmd` headless nao renderiza viewport sem GUI;
  feedback visual iterativo via `visao-guardrail` e caminho futuro, nao promessa.
- **nao_coberto_no_video**: chaining de operacoes multi-peca/assembly,
  macros `.FCMacro` reutilizaveis, medicao geometrica (Tools>Measure),
  tolerancias de impressao 3D, export `.3mf` — o delta nao cobre, nada aqui
  afirma cobrir.
- **Sem execucao na validacao**: `mecanica.py` NUNCA executa o FreeCAD
  (só `shutil.which`); gerar peca exige passo explícito posterior.

## 7. Recusas fail-closed

| Recusa | Motivo |
|---|---|
| binario ausente | `mecanica.py` => `incompleto`; instalar FreeCAD antes |
| dimensao ambigua | perguntar + default; chute silencioso proibido |
| close sem save | recusado; save explicito obrigatorio |
| importar FreeCAD-mcp / repo externo | anti-padrao proibido; skill pattern-native |
| afirmar screenshot sem GUI | `render_screenshot()` = `unsupported`; nao fingir |

## 8. Sexteto v9.3 — UI

UI: **N/A** — skill sem interface; contrato e CLI (`mecanica.py`) + codigo
Python gerado para `freecadcmd`. Nenhum `conceito.md`/`SKILLS.md` externo
tocado (escopo confinado a esta pasta).
