---
name: comfy-truth
description: "Cruzamento fail-closed (<10s) das fontes de verdade do ComfyUI local: object_inf."
version: 1.0.0
date: 2026-09-29
origem: "FORJA #2 — newsletter semanal, proposta 2 (gap medido na semana: 4 fontes mentiram no mesmo dia)"
motor: "stdlib pura (urllib/ast/subprocess) — zero LLM no veredito"
tags: [ops-stack, comfyui, truth, fail-closed, R28, R45, R85, R2, R75]
---

# comfy-truth

Quatro fontes de verdade mentiram na mesma semana. Este skill cruza três
testemunhas e nomeia o node exato que sumiu — sem inventar nada.

## O gap (MEDIDO 2026-09-29, não suposto)

| Fonte | O que disse | A verdade |
|---|---|---|
| UI fantasma | "server online" | servidor era outro boot |
| `rocm-smi` | 0.0 GB VRAM | GPU cheia de pesos |
| `git status` | "limpo" | nodes.py truncado COMMITADO — clean compara stat vs index, não conteúdo |
| log raiz `comfyui-server.log` | versão 0.36.0 | boot VELHO de 2026-09-18; o vivo roda 0.37.0 |

**Cânon da casa**: `object_info` + log do ComfyUI vivo é a única verdade.
Todo o resto (disco, git, rocm-smi, UI) é suspeito até cruzado.

## Porta canônica (medida, não suposta)

A porta da casa é **8189** (`--listen 127.0.0.1 --port 8189` medido em
`/proc/<pid>/cmdline`; ver `comfyui_8189.log` na skill comfyui-jev).
Packets que citam :8188 estão desatualizados — o tool descobre o PID
lendo `/proc/*/cmdline` (procura `main.py` + `--port`), nunca adivinha.

## O que ele faz (orçamento total <10s, fail-closed)

1. **object_info vivo**: GET `/object_info` + `/system_stats`. Morto ⇒
   `UNREACHABLE` com `n_nodes: null` — ZERO invenção, nem contagem.
2. **log do servidor**: o ONDE real via `readlink /proc/<pid>/fd/1`
   (medido: `comfyui-toggle.log`, não o log stale da raiz). Vale o
   ÚLTIMO boot (o log acumula 32+ boots); ANSI limpo.
3. **arquivo físico** (default: `nodes.py` do cwd do PID): bytes vs
   AST parseável vs chaves da `NODE_CLASS_MAPPINGS`; `git status
   --porcelain` + `diff --stat` + blob HEAD como referência.
4. **cruzamento**: `verdade_confiavel=true` SÓ com object_info E log
   vivos E coerentes (versão viva == versão do último boot). Divergência
   do disco é LISTADA, não escondida. O `node_exato` nomeia o nó que o
   arquivo perdeu e o servidor ainda serve.

## Uso

```bash
# veredito completo contra o servidor vivo da casa (8189)
python3 mecanica.py

# arquivo específico + referência íntegra + node alvo
python3 mecanica.py --arquivo /path/nodes.py --referencia integro.py --node KSampler

# log/arquivo plantados (o teste falsificável da forja)
python3 mecanica.py --arquivo tests/fixtures/nodes_truncado.py \
    --referencia tests/fixtures/nodes_inteiro.py --sem-git

# 5 checks herméticos (sobe fake ComfyUI ele próprio)
python3 mecanica.py --selftest
```

Exit: `0` = verdade confiável | `2` = divergência/mentira | `1` = selftest vermelho.

## Saída (schema comfy-truth/v1, GBNF em schema.gbnf)

```json
{"fonte": "object_info+log|object_info|log|NENHUMA",
 "verdade_confiavel": false,
 "divergencias": [{"campo": "parse_ast", "esperado": "...", "medido": "...",
                   "fonte_viva": "disco|git|log|object_info|referencia"}],
 "node_exato": "GammaNode",
 "object_info": {"estado": "VIVA|UNREACHABLE", "n_nodes": null, ...},
 "log": {"estado": "PRESENTE|AUSENTE|SEM_BOOT", "boots": 32, ...},
 "arquivo": {"bytes": 1337, "parseavel": false, "git_status": "clean", ...}}
```

## O que ele NÃO é

- Não bloqueia render, não restarta servidor, não edita arquivo.
- Não confia em `git status` como prova de conteúdo são (a armadilha:
  truncado commitado é "limpo" para o git e quebrado para o AST).
- Não inventa NUNCA: sem object_info ⇒ `UNREACHABLE` + `node_exato: null`.
- Zero LLM no veredito — stdlib pura, determinístico.

## Testes (TDD write-first, herméticos + 1 ao vivo)

`tests/test_comfy_truth.py` — 14 checks: fail-closed zero-invenção,
orçamento <10s, **truncado plantado ⇒ nomeia "GammaNode"** (o da forja),
git limpo flagrado, git honesto absolvido, log stale quebra o cânon,
truncamento parcial parseável, parser multi-boot ANSI, lints GBNF,
enums casando com gabarito, validador rejeita envelope corrompido.
Caso 9 (ao vivo) roda só com o servidor :8189 respondendo.
