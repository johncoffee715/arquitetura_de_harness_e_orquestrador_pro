---
name: superpowers
description: "Mandatory skill-check dev loop — brainstorm→worktree→plan(decision-records)→exec."
category: skill
model: local-forge/proposer
version: 2.0.0
---

# superpowers

Metodologia dev em skills mandatórias: brainstorm antes do código, worktree isolada,
planos como REGISTRO DE DECISÕES (v6.4.2), execução subagent-driven com review em 2
estágios (spec, depois qualidade) OU native inline (v6.4.1), TDD RED-GREEN de verdade,
review entre tasks, finish com decisão merge/PR.
Helenizado de `obra/superpowers` (origem: https://github.com/obra/superpowers).

> Irmãs: `openspec`/`bmad-method` (planejamento), `andrej-karpathy-skills` (gates de
> diff), `fable-judge` (verificação). Aqui o FOCO é a checagem mandatória de skill
> antes de qualquer task + review duplo de subagents.

## Quando usar

- Antes de QUALQUER task (checar skills relevantes primeiro — mandatório, não sugestão)
- Execução subagent-driven (review por task) OU native inline (1 review whole-branch)
- TDD estrito, worktrees paralelas, finish limpo
- Sessão deu errado ⇒ diagnosing post-mortem (path:line por finding)

## Como usar

1. **Check**: skills relevantes antes da task (sempre)
2. **Brainstorm→Plan**: design em seções legíveis → plano = registro de decisões (assinaturas
   + asserções de teste + valores da spec, NÃO transcript de código); passo = **UMA AÇÃO com
   resultado verificável** (v6.4.2 aposentou o sizing "2–5min/task" — RELEASE-NOTES.md:11)
3. **Execute**: subagent por task + review duplo OU native inline; TDD RED-GREEN (código pré-teste é deletado)
4. **Review→Finish**: review por severidade (crítico bloqueia) → testes → merge/PR/discard + cleanup

## Princípio

Evidência sobre alegação: verificar antes de declarar done. Telemetria do original opt-out via env.

## v6.4.1/v6.4.2 reabsorvidos (FORJA R11, 2026-09-30)

Fonte: `obra/superpowers` v6.4.2 (`8ca22db`, 2026-09-25) — RELEASE-NOTES.md:3-13 + skills
executing-plans/writing-plans/diagnosing-superpowers SKILL.md. Drift medido:
`2026-09-30_drift-4-repos-absorvidos.md` par 3 (v6.4.2 é pós-absorção; v6.4.1 pré).

**Native execution** (v6.4.1 #2318): `executing-plans` tem DUAS modalidades —
subagent-driven (implementer+reviewer frescos por task; o que a skill cobria) e
**Native/inline**: a própria sessão executa TODAS as tasks sem pausar p/ check-in, sob os
MESMOS workspace/ledger/regras de parada, e despacha UMA review whole-branch no fim
(fresh, modelo mais capaz — o único lugar onde o modelo topo paga o custo). Handoff oferece
AS DUAS, diz o custo de cada e recomenda uma com razão do plano (`handoff()` em mecanica.py).
Rulings, not stalls: conflito/ambiguidade/defeito de plano ⇒ DECIDE (spec é a autoridade,
o plano é o argumento), registra `Ruling: <o quê> — <por quê> — <custo se errar>` no ledger
e segue — desviar sem ruling ledgered é decisão em segredo. Só 4 coisas param: operação
irreversível/destrutiva; ação security-sensitive; side-effect fora da worktree que normas
mandam perguntar antes (merge/push/publish); plano tão quebrado que todo caminho é chute.

**Plano = registro de decisões** (v6.4.2 #2333): passo de teste nomeia o teste e suas
asserções; passo de código dá a assinatura exata + arquivo + valores da spec (corpo só
para algoritmo que os três não determinam); passo de verificação dá o comando e seu output
de passagem. Self-review de PROPORÇÃO: plano várias vezes maior que a spec é transcript —
corpos dominantes ⇒ substituir por assinaturas + asserções (`plan_proportion_check()`).
Leitor do plano = engenheiro capaz que escreve código idiomático uma vez que conhece a
interface exata e o teste. 9/9 dos planos novos executaram contra probes de defeito-plantado
no Sonnet 5 — igual a plano com código completo.

**Review Focus** (v6.4.1 #2319): plano carrega seção Review Focus — até CINCO inputs ou
modos de falha que a spec implica mas NENHUM teste de task exercita, cada um PINADO por um
teste na task que possui o código (`review_focus()` em mecanica.py). Motivo: no eval, todo
implementador shipou o MESMO crash num input que a spec implicava mas nunca nomeava.

**diagnosing-superpowers** (v6.4.1, skill nova): sessão deu errado (trabalho repetido,
plano ignorado, skill que não disparou, bill surpresa, "por que tão caro") ⇒ post-mortem:
lê transcripts em disco, reporta com evidência `path:line` POR finding — sem citação, sem
finding; número nunca de memória, sempre do transcript ou de comando rodado. On request:
bundle scrubado ou draft de issue p/ aprovação, com as citações intactas.
