---
name: guarda-cwd
description: "Portão de contenção de caminho: julga se um path está dentro da raiz de trabalho, resolvendo symlink, `."
tags: [guardrail, path, sandbox, cwd, symlink, fail-closed]
version: 1.0.0
date: 2026-09-25
origem: hefesto-mix DqXWZ4LB-20 (Min Agent) — gap provado, ver learnizado
---

# guarda-cwd

Contenção de caminho que o `permission` do opencode **não** faz.

## O gap (medido, não suposto)

O bloco `permission` do `~/.config/opencode/opencode.jsonc` é:

```jsonc
"edit": "allow",                          // ← plano, SEM escopo de caminho
"read": { "*": "allow", "*.env": "deny" },
"bash": { "*": "allow", "rm -rf /*": "deny", "sudo *": "deny" },
"external_directory": { "{{DATA_DISK}}/**": "allow", "/run/media/…/Ventoy/**": "allow" }
```

É **deny-list de padrão**, não fronteira. `"edit": "allow"` não tem escopo: um
agente escreve em qualquer path das partições liberadas — incluindo o USB
Ventoy, `.git/config` e os hooks. E a deny-list é contornável por construção:
`rm -rf /*` é negado, `rm -rf {{DATA_DISK}}/*` passa.

O Min Agent resolve isso desligando MCP/Skills/terminal por padrão:
*"solo va a poder leer, escribir, editar archivos y carpetas del directorio
actual, no puede salir de ahi"*.

## O que este skill entrega

`resolve()` → path **absoluto e real** (segue symlink, normaliza `..`, expande
`~` e `$VAR`; não exige existência).
`contido()` → comparação **por componente**, nunca por string.
`verifica()` → veredito categórico **fail-closed**, forma de dict idêntica em
todo caminho de código.

## A armadilha que ele fecha

```python
str(p).startswith(str(raiz))     # /srv/dados-segredo PASSA para raiz /srv/dados
p.is_relative_to(raiz)          # /srv/dados-segredo é NEGADO  ← isto
```

E a do symlink: `raiz/link → /etc` tem caminho **lexical** dentro e caminho
**real** fora. Julgar sem `realpath` deixa passar.

## Uso

```bash
python3 mecanica.py --raiz /caminho/raiz a.txt sub/b.txt ../fora.txt
# exit 0 = todos dentro | exit 2 = algum fora
```

```python
import importlib.util, pathlib
s = importlib.util.spec_from_file_location(
    "gc", pathlib.Path.home()/".config/opencode/skills/guarda-cwd/mecanica.py")
gc = importlib.util.module_from_spec(s); s.loader.exec_module(gc)

r = gc.verifica(["relatorio.md", "../fuga.txt"], ".", cwd=workdir)
if not r["ok"]:
    for b in r["bloqueados"]:
        print(f"BLOQUEADO {b['path']}  ({b['motivo']})")
```

## O que ele NÃO é

**Não impede nada.** É portão, e portão se pode não usar. A contenção de verdade
no opencode é a config — e essa mudança fica para quando o opencode estiver
**fechado**, porque errar o schema de `permission` tira o acesso à escrita do
agente no meio da sessão:

```jsonc
"edit": { "*": "deny", "<raiz de trabalho>/**": "allow" }
```

Não aplique isso com o agente vivo. Ver `aprendizados/2026-09-25-hefesto-mix-min-agent.md`.

## Testes

`harness/tests/test_guarda_cwd.py` — 11 checks, um por forma de fuga:
`..`, absoluto, **symlink**, prefixo-de-nome, path-a-criar, raiz inválida,
forma do dict, contaminação de lote, expansão de `~`/`$VAR`.

O do symlink é o que importa: ele exige que o caminho bloqueado seja o
**resolvido**. Sem essa segunda asserção o teste passaria pelo motivo errado —
aconteceu durante o TDD, e foi corrigido.
