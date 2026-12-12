---
name: modo-jev
description: "Modo System-1 de inferência sobre llama."
origin: >
  hefesto-mix 2026-09-21: vídeo Codacus "Can You Run Any LLM in Jev Mode Using llama.cpp?"
  (youtube.com/watch?v=bcGO7xre46o, legenda PT) — padrão absorvido, fork parallel-decision
  NÃO verificado (PARTIALLY UNDERSTOOD). Complementar a jev-eval (eval), não duplica.
mode: skill
tags: [jev, system1, logits, kv-prefix, llama-cpp, decisao, paralelo]
metadata:
  category: runtime
  version: 1.0.0
  date: 2026-09-21
  evidence:
    - "vault: aprendizados/2026-09-21-hefesto-mix-jev-gliner25.md"
    - "caption sha256: 58e112d229acdd55d47dc5bfaa94953978c3d225448883273dd01e096df1f2e2"
---

# modo-jev — Decisões System-1 por logits paralelos

## Ontologia

Todo LLM gera JSON token a token — centenas de forward passes para produzir aspas, chaves e nomes
de campo que já eram conhecidos. O modo Jev inverte: **o LLM é transformado em oráculo de
escolha**, não escritor. Para cada campo com N valores permitidos, pergunta-se "qual o valor?" e
lê-se APENAS os logits dos tokens onde as opções divergem. Resposta = 1 argmax + confiança
softmax sobre os candidatos. Isso é o System 1 do Kahneman: reflexo, não reflexão.

## Mecanismo (4 passos)

1. **Divergência de token**: tokenizar `campo + ":" + valor` completo por opção; cortar o ponto
   ONDE AS OPÇÕES REALMENTE DIVERGEM (falha clássica do fork original: cortar após `": "` como
   humano lê — o modelo nunca escreve `": " true`, escreve `": true"`; fronteira errada distorce
   confiança).
2. **KV prefix sharing**: instruções+schema entram UMA vez no cache KV; cada pergunta paralela
   acrescenta só alguns tokens (`campo:`) e aponta para o mesmo prefixo. Custo caro pago 1x.
3. **Batch de campos**: todas as perguntas num único forward — prefill é muito mais rápido que
   decode. 8 requisições em 1 chamada = ~12x mais rápido que 8 JSONs gerados; batcar dobra
   throughput de GPU (+ ~4x contando round-trips eliminados).
4. **Confiança normalizada**: logits SÓ sobre os tokens candidatos (nunca greedy no vocabulário
   inteiro) → softmax restrito → score por opção. Saída = JSON montado pelo MOTOR, não pelo LLM.

## Regras de ferro

- **Campos independentes apenas**: perguntas não se veem entre si. Se o campo B depende da resposta
  do campo A, o modo JSON-generativo venceu (evidência: modelo simples ganhou na maioria dos 30
  campos dependentes). Pipeline: campos independentes em batch → dependentes em LLM denso.
- **Formato válido ≠ decisão correta**: o JSON volta sempre schema-válido; o julgamento pode estar
  errado. Isso NÃO é alucinação — é erro de julgamento. Gate real = confiança calibrada (gate de
  confiança das jev-eval + crivo R103), nunca "passou no schema".
- **Escalonar por confiança**: acima do limiar → passa direto; abaixo → escala para System-2
  (LLM lento). É a arquitetura do vídeo e o espelho de roteador-hibrido L0/L0.5/F1/F2.

## Modelo certo (evidência empírica do vídeo)

| Tarefa | Modelo | Hardware |
|---|---|---|
| Classificação/roteamento (suporte, moderação) | ~2B | GPU 8GB |
| Decisão subjetiva (prioridade, sofisticação) | ~12B (Gemma) | GPU 12GB |
| Incerteza alta / aposta cara | Modelo lento (System-2) | — |

Benchmark interno do vídeo: 35B 18/18, 12B 15/18, 2B 3/18 em tarefa difícil — mas o 2B acertava
roteamento de e-mail nos mesmos ms. Confirma empiricamente R59/R60: **geometria ≠ custo**; t/s só
existe relativo ao tamanho do batch (MoE 35B com pesos em RAM: batch >~30 força cópia de 12GB pelo
bus PCIe INDEPENDENTE do tamanho do batch — o cliff do prefetch).

## Anti-padrões

- Híbridos (atenção+recorrente): camadas recorrentes exigem batch de mesmo comprimento → o motor
  quebra em runs separadas (perde o kernel fundido; ainda ~8x mais rápido, mas não o caminho
  limpo). Verificar arquitetura antes de prometer throughput.
- Enviar requisições uma a uma quando podem compor batch.
- Prometer latência sem medir no hardware real (crivo A/B R103).
- Usar modo-jev para campos com dependência cruzada ou valores abertos (não-enumeráveis).

## Integração nativa

- **roteador-hibrido**: RWKV7 classifica intenção → comandos operacionais podem cair no modo-jev
  (resposta em ms) em vez de acordar denso; raciocínio acorda F1/F2.
- **crivo-padrao**: candidatos a slot L0/L0.5 devem medir latência modo-jev além de t/s de geração.
- **Gate de confiança**: compor com jev-eval (done-gate) — modo-jev produz o valor, jev-eval avalia
  a decisão de prosseguir.
- Provas de conceito: `records médicos / contratos / e-mails em lote` (padrão 5-em-1 do GLiNER é
  EXTRAÇÃO; modo-jev é DECISÃO — compõem-se: extrator-gliner alimenta contexto, modo-jev decide).
