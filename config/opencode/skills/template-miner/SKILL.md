---
name: template-miner
description: "Minera templates oficiais do ComfyUI × inventário de pesos local: catálogo oficial + tabela arquivo→bytes→sha + pesos FALTANTES por query tipada. Gatilhos: template miner, pesos faltantes, workflow oficial."
tags: [comfyui, templates, inventario, pesos, miner, fail-closed]
version: 1.0.0
date: 2026-09-29
origem: "FORJA #3 — newsletter semanal, proposta 3 (gap: render = script avulso, templates oficiais nunca consultados × inventário de pesos)"
---

# template-miner

Cruza o catálogo de templates OFICIAIS do ComfyUI instalado com o inventário
de pesos da casa e diz, por query tipada, o que falta para rodar.

## O gap (medido, não suposto)

O ComfyUI local vive em `programas de apoio/ConfyUI` — **typo histórico** que
escapa do glob `ComfyUI*` case-sensitive — e o venv (`venv-rocm57`) traz o
pacote oficial `comfyui_workflow_templates` com **594 templates** em
`site-packages/comfyui_workflow_templates_json/templates/`. Os pesos (~190 GB)
moram FORA da árvore do servidor, em `~/pesos confyui`, ligados por
`extra_model_paths.yaml`. Nenhuma ferramenta da casa respondia "o que falta
para o template oficial X rodar aqui?" — o render anda por script avulso.

Prova da primeira query real (`query "minimax reference"`, 2026-09-29): o
template oficial `video_minimax_h3_multiframe_reference` pede 5 pesos; 4
presentes (vae vídeo 3,17 GB, vae áudio 605 MB, clip qwen3vl 15,68 GB, lora
turbo 1,95 GB) e **1 faltante**: `minimax_h3_ref2va_pruned_int8_convrot.safetensors`
— o unet ref2va. A casa tem o caminho turbo-LoRA dos workflows à mão, mas o
template oficial de referência multiframe não roda sem o peso que ele declara.

## O que este skill entrega

`descobre_comfyui()` → raiz do servidor por estratégias em ordem documentada
(comfy-cli config.ini > glob ~/ e {{DATA_DISK}} > scan R102 programas de apoio),
sempre validando o marker `folder_paths.py`. Glob é **case-insensitive** — é o
que pega o "ConfyUI" da casa.

`resolve_templates()` → dir dos JSONs oficiais: venv do servidor primeiro;
offline sem venv ⇒ pacote `comfyui_workflow_templates` do python3 global se
instalado; senão **falha honesta** com erro preenchido.

`inventario()` → tabela `arquivo → bytes → sha curto` sobre todos os dirs de
models (extra_model_paths.yaml + models/ nativo). sha curto =
`sha256(head 1 MiB)[:8]` — fingerprint de identificação rápido para 190 GB;
NÃO é hash de integridade (use `--sha-full` quando precisar conferir download).

`query(consulta)` → veredito tipado: template JSON inteiro + `pesos`
(esperado × presente × caminho × bytes × sha8) + `faltantes`. Tokens em AND:
"minimax reference" exige os DOIS; alias documentado (`r2v`/`ref2v` =
reference-to-video) pontua 0,5 — literal vence alias, id mais curto desempata.

## A armadilha que ele fecha

```python
por_base.get(esperado)              # KeyError ou None — sem veredito
"ref2va_pruned" in disco_arquivo    # "ref2va_outro" PASSA — prefixo vaza
```

Aqui o match é de **basename exato casefold** (`Path(...).name.casefold()`):
`minimax_h3_ref2va_outro.safetensors` NO disco NÃO satisfaz
`minimax_h3_ref2va_pruned_int8_convrot.safetensors`. Assets de input
(`h3_frame_ref_1.png`) ficam fora por filtro de extensão de peso
(.safetensors/.gguf/.ckpt/.pt/.pth/.sft/.bin/.onnx).

## Uso

```bash
python3 mecanica.py resolve                                  # acha o servidor
python3 mecanica.py inventario                                # tabela de pesos
python3 mecanica.py query "minimax reference"                 # template + faltantes
python3 mecanica.py query "wan ti2v" --sha-full               # com hash integro
# exit 0 = veredito ok | exit 2 = falha honesta (nunca sucesso vazio)
```

```python
import importlib.util, pathlib
s = importlib.util.spec_from_file_location(
    "tm", pathlib.Path.home()/".config/opencode/skills/template-miner/mecanica.py")
tm = importlib.util.module_from_spec(s); s.loader.exec_module(tm)

r = tm.query("minimax reference")
for p in r["pesos"]:
    print("FALTA" if not p["presente"] else "OK   ", p["esperado"])
```

## O que ele NÃO é

**Não baixa peso, não edita workflow, não toca config do servidor.** Miner só
lê e reporta. Baixar o peso faltante é decisão do orquestrador (e passa pela
`porta-modelo`); rodar o template é com o `comfyui-jev` (orçamento de VRAM
primeiro — o ref2va int8 acima deve ser julgado por lá, não assumido).

## Testes

`harness/tests/test_template_miner.py` — 10 checks sobre fixture hermético
(mini-ComfyUI com venv simulado): descoberta por marker, rejeição de irmão sem
marker, tabela bytes/sha, query da newsletter, **prefixo-de-nome não vaza**,
case-insensitive sem vazar, png de input fora da lista de pesos, falha fechada
sem ComfyUI, query fantasma não inventa template, AND de tokens parcial falha.
