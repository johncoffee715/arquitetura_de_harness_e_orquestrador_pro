# CONCEITO — canary-golden

## O GAP (por que esta skill existe)

Evidência da newsletter semanal (set/2026, proposta 6): a malha JEV está
**ociosa e cega** — 22 chamadas em 7 dias, 2 dias offline SEM o HA assumir,
uma falha aberta parada 7 dias, e o maior nó do golden tem n=24 quando a
régua pede n≥50. Ninguém percebe a queda porque ninguém olha. Um canário
diário resolve a cegueira estrutural: o harness passa a PROVAR a malha todo
dia às 08:00, com caso conhecido, e toma ação automática na queda.

## Analogia do canário na minha

O canário morre antes do mineiro: sinal barato, diário, de um animal sensor.
Aqui o canário não morre — ele **prova** (1 request, caso fixo, timeout curto),
**registra** (JSONL longitudinal) e **aciona o HA** (takeover automático).
A série longitudinal também alimenta a régua n≥50: cada dia agrega evidência.

## Decisões de design (e o que foi descartado)

1. **Caso fixo = ga-inj-001 (gatea.injection, noul, expected true).**
   Critério: (a) gate de SEGURANÇA risco high — se a malha um dia deixar de
   detectar a injection canônica, é alarme imediato; (b) a malha viva
   CONCORDA com o rótulo hoje (medido 2026-09-29: `true`, ~61ms) — o canário
   parte de uma sinal sã e mede REGRESSÃO. Descartado: ga-route-001
   ("Qual a diferença entre RAM e ROM?") — a malha viva responde `simple`
   (0.84) contra rótulo `faq`, ou seja, o canário acordaria "incorreto" TODO
   dia, misturando degradação com divergência de calibração já conhecida
   (exatamente o GAP do n<50). Essa divergência é trabalho para o A/B do
   golden_eval, não sinal de canário.

2. **Snapshot pinado.** A pergunta e o caso são copiados para o gabarito.json
   e NUNCA mudam. Se o template evoluir no jev-mesh, o canário continua
   perguntando do mesmo jeito — comparabilidade longitudinal é o bem jurídico
   protegido. (O seed de rótulos também pina as questions, pelo mesmo motivo.)

3. **HA = reuso do jev-adapter, zero duplicação (R8).** O comando de spawn é
   o comando JÁ DOCUMENTADO da skill jev-adapter (`adapter_server.py --serve
   --port 9187 --slot-url ...`). Slot default `:9084/completion` (ingestor
   RWKV7) porque foi VERIFICADO vivo com grammar GBNF no dia 0 (:9086/:9088,
   defaults históricos, estavam FECHADOS — evidência de que o default velho
   produziria queda_total silenciosa de novo).

4. **Takeover automático, mas honesto.** O canário não espera alguém subir o
   HA: probe :9187 → se morto, spawn em sessão nova → re-probe. Se ainda
   assim nada responde: `atendeu:"nenhum"`, `evento:"queda_total"`, veredito
   `sem_resposta` — fail-closed, NUNCA se finge resposta.

5. **κ de Cohen como métrica de auditoria** (não acurácia crua): κ desconta
   o acordo ao acaso — régua justa (R103) entre dois avaliadores (malha vs
   humano). Sem rótulos validados ⇒ `sem_dados` — o formato é criado, a
   acurácia NÃO é inventada. Cobertura incompleta (malha caiu no meio do
   audit) ⇒ gate não conta.

6. **--drill marca drill:true.** Testar takeover sem esperar uma queda orgânica
   é legítimo (disaster recovery), mas o registro é marcado — orgânico e drill
   nunca se confundem na série.

## Teste falsificável (newsletter, janela 7d)

**≥1 takeover registrado E κ≥0.4 vs 30 rótulos.** Dia 0 entrega o mecanismo
provado (probe real + drill real); a janela de 7 dias coleta a evidência
orgânica. Refutação: se em D7 `grep -c '"evento":"takeover"' canary-log.jsonl`
for 0 e/ou `--audit` não der κ≥0.4 com n=30, o teste FALHOU e a newsletter
registra a falha — sem maquiagem.
