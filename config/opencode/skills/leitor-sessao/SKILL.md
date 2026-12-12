---
name: leitor-sessao
description: "Lê sessões do host opencode em SQLite read-only. Comandos: listar, ler, buscar, partes."
---

# leitor-sessao

Lê as **sessões do host opencode** direto do SQLite, em modo **read-only**.
Nasceu de um erro (17/10): o GM disse *"não há tool de leitura de sessão"* e
depois leu a sessão na mão, com shell ad-hoc. **Capacidade que o primário usa
tem de ser ferramenta do harness** — senão vive e morre com a sessão.

## Comandos

```bash
cd skills/leitor-sessao

python3 mecanica.py listar --max 20                      # sessões recentes
python3 mecanica.py ler <session_id> --max 30            # mensagens
python3 mecanica.py ler <id> --tipo user                 # só o que o dono disse
python3 mecanica.py ler <id> --grep "erro 400"            # regex sobre o texto
python3 mecanica.py buscar "termo" --max 10              # busca em todas as sessões
python3 mecanica.py partes <id> --max 10                  # tool calls
python3 mecanica.py listar --smoke                        # auto-teste
```

Flags: `--db <caminho>` (default `~/.local/share/opencode/opencode.db`, ou
`$OPENCODE_DB`) · `--atual <id>` · `--com-reasoning` · `--max-texto N`.

## Segurança — a debit an real da feature

- abre com `file:...?mode=ro` — **escrita é fisicamente impossível**, não por política;
- **nunca** toca `auth.json` / `mcp-auth.json`;
- **nunca** consulta `account`, `account_state`, `control_account`, `credential`;
- o smoke tem controle positivo `consulta_bloqueada`: ele varre **todas as queries
  da ferramenta** e falha se alguma nomear tabela bloqueada.

Tabela existir no host é normal. O que seria falha é a **consulta** alcançá-la —
por isso o controle verifica as queries, não a existência das tabelas.

**Allowlist positiva + autorizador por tabela.** `mode=ro` impede **escrita**;
não impede **leitura** — um blocklist de 4 tabelas só protege o que eu imaginei.
Agora é allowlist (`session_v2`, `session_message`, `part`, `sqlite_master`) com
`set_authorizer` em `SQLITE_READ`, e o critério é a **tabela** (`arg1`).

> **O bug que quase entrou:** autorizar por **coluna** (`arg2`) barra *tudo*,
> porque `COUNT(*)` tem coluna vazia. Sintoma invisível — "parece instalado" e
> não nega nada. Reproduzido antes de implementar, e há teste que prova o
> comportamento para ninguém reintroduzir.

O smoke tem três controles: as queries não nomeiam tabela fora da allowlist;
o autorizador **nega de fato** (`credential`/`account`/`kv` barradas); e a
**leitura legítima continua passando** — allowlist que barra o útil é
over-blocking, que é falha, não segurança.

**Canário das linhagens.** `part JOIN session_message ON message_id` devolve
**0 sem erro nenhum**, enquanto `SELECT ... FROM part` isolado devolve 1323.
Nenhum dos dois mente; juntos produzem "o conteúdo está em `part`", falso para a
maioria das mensagens. O canário declara o `0` explicitamente no smoke — o dia
que virar `>0`, o merge silencioso aparece em vez de sumir.

**Camada 2 — censura por forma.** A camada 1 fecha por construção; o Aprendiz
mediu que os 4 segredos reais do host estão **4/4 ausentes** do texto das sessões.
Mas o filtro por *forma* existe como camada prospectiva: se alguém **colar** um
token num prompt, ele sai como `[REMOVIDO-pelo-leitor-sessao]`. O critério é
**estreito de propósito** — `sk-…`≥20, `ghp_…`, `xox[baprs]-…`, `Bearer …` —
porque filtrar demais esconde conteúdo legítimo, que é falha silenciosa tanto
quanto vazar. Há teste **negativo** para isso (`sk-falso-verdadeiro`, que existe
de verdade no host, tem de passar intacto).

**Snapshot.** O banco abre com `BEGIN` (deferred — não escreve, só fixa a
visão). Sem isso a base cresce no meio da leitura: `session_message` foi medido
indo de **1001 para 1022 durante a própria medição**, e uma leitura sem snapshot
pode relatar uma sessão que nunca chegou a existir. `immutable=1` foi considerado
e **descartado**: a base está viva, e immutable daria visão stale.

## Schema da mensagem MUDA por papel (medido, não adivinhado)

| papel | forma |
|---|---|
| `user` | `{"time","text","files","agents"}` — `text` é **string** |
| `assistant` | `{"time","agent","model","content":[…],` `finish","cost","tokens"}` — `content` é **lista de blocos** |

Blocos de `content`: `{type:"text",text}` · `{type:"reasoning",…}` · `{type:"tool",…}`.

**Ler só `text` devolve vazio para tudo que o assistente disse** — foi o bug da
versão 1: a busca achava a linha e devolvia trecho vazio, o que *parece* "não
encontrou" e é o oposto.

## Dois formatos de armazenamento convivem (medido)

- **`part`** = **legado**. 1323 linhas, `session_id` 100% preenchido — mas de
  apenas **2 sessões antigas**. Sessão nova: **zero** partes.
- **inline** = **atual**. As partes vivem em `session_message.data["content"]`.

O bloco de tool **não tem `state.title`**. Tem `name`, `executed`, e
`state.{status,input,content,metadata}`. A v1 procurou `title` e devolveu vazio
em 6/6 chamadas — sem erro, sem aviso. O resumo vem de `state.input`.

`partes` tenta o inline, cai no legado, e **declara qual fonte respondeu** no
campo `motivo`. Nunca devolve 0 sem dizer de onde veio.

## Lições embutidas (todas custaram bug em 17/10)

1. **gate == saída**: o auto-gate valida a *mesma variável* que é impressa
   (`ensure_ascii=False` nos dois lados). Gate que valida outra coisa é teatro.
2. **schema é contrato**: quando o gate reprovou, o erro era meu código, não o
   schema. Não se "corrige" o schema para aceitar saída errada.
3. **control positivo obrigatório**: o smoke tem que provar que enxerga
   (`consulta_bloqueada`, `tabelas_vistas`) **e** que rejeita lixo
   (`auto_gate_reprova_lixo`). Gate que nunca rejeita não é gate.

## Saída

Uma linha JSON ASCII-safe, auto-gateada contra `schema.gbnf`; violação ⇒
`exit 3` e nada de JSON solto. `exit 0` ok · `2` falha fechada (db ausente,
argumento faltando) · `3` violação de schema (bug na ferramenta).

**Falha fechada**: db inexistente ⇒ `exit 2` com
`"db ausente: falha fechada, nada inventado"`. Nunca inventa sessão.