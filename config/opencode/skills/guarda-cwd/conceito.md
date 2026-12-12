---
tipo: conceito
nome: guarda-cwd
setor: guardrail
date: 2026-09-25
tags: [concept, guardrail, path, sandbox, fail-closed, symlink]
relaciona: "[[4-selfs-biblioteca-canais]], [[2026-09-25-hefesto-mix-min-agent]]"
---

# Deny-list não é contenção

## Definição

Um `permission` que nega **padrões** Dangerous (`rm -rf /*`, `sudo *`) é uma
deny-list. Um path que resolve **fora da raiz de trabalho** é uma **fronteira**.

A deny-list responde *"esse comando específico é proibido?"*. A fronteira
responde *"esse caminho é meu?"*. São perguntas diferentes, e a segunda é a que
importa — porque a primeira se contorna escrevindo o mesmo efeito com outra
palavra.

## As três formas de escapar

1. **Prefixo de nome** — `str(p).startswith(str(raiz))` aceita
   `/srv/dados-segredo` para raiz `/srv/dados`. O nome `dados` é prefixo de
   `dados-segredo` como *string*, não como *componente de path*.
   → `Path.is_relative_to()`.

2. **Symlink** — `raiz/link → /etc`. O caminho **lexical** (`raiz/link/x`) está
   dentro; o caminho **real** (`/etc/x`) está fora. Julgar sem resolver
   transforma a fronteira em decorativa.
   → `os.path.realpath()` **antes** do juízo.

3. **`..` e resolução tardia** — o path pode ser julgado no momento do pedido e
   apontar para outro lugar no momento da escrita (TOCTOU). A fronteira real
   é o *file descriptor* aberto com `O_NOFOLLOW`, não o path — por isso
   contenção de verdade é kernel, e guards em linguagem são **defesa em
   profundidade**, não a barreira final.

## Princípio

Fail-closed não é "erro retorna vazio" — é **nenhuma resposta é resposta
válida**. Todo caminho de código devolve a mesma estrutura, senão o chamador
que trata o caso feliz trata diferente o caso de erro, e o caso de erro é o que
importa.

## Aplicações

- `guarda-cwd` — portão de contenção antes de um agente tocar path
- Toda validação de entrada de LLM que vira path em disco
- Qualquer `os.path.join(base, user_input)` sem `realpath` é uma vulnerabilidade

## A moral prática

> A pergunta "o agente pode sair do diretório?" não se responde lendo o
> `permission`. Responde-se **escrevendo o teste da fuga** e vendo se ele falha.
