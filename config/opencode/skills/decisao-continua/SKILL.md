---
name: decisao-continua
description: "Loop de decisão contínua sobre stream (call, log, chat): janela deslizante, coalescing, histerese, decisão tipada via JEV :9198, fail-closed offline. Gatilhos: decisão em stream, monitorar call ao vivo."
mode: "skill"
tags: "decisao-continua, stream, janela-deslizante, coalescing, histerese, debounce, jev-mesh, sombra, hefesto-mix"
origin: "forja hefesto R14 2026-09-25 — padrão destilado de Felipe Tâmbara (lxrbByIiRg8) + Maziyar/Laya (autofagado: zero código copiado, só o padrão)"
metadata:
  category: methodology
  version: 1.0.0
  date: 2026-09-25
  author: Gran-Mestre
  motor: JEV :9198 (edgejev neural, CPU-only) via POST consultivo + fallback fail-closed offline
---

# DECISÃO CONTÍNUA — Loop de Decisão sobre Stream Append-Only

Um stream (call transcrita, log, chat) cresce sem parar; a pergunta não é
"o que decidir", é **quando decidir de novo sem quebrar o orçamento nem
oscilar**. Esta skill é o motor: janela deslizante + coalescing + histerese
+ decisão tipada via malha, com evidência pinada e proposta — nunca ação.

## Quando usar

- Transcrever/monitorar uma call ao vivo e classificar a cada poucos segundos
  (objeção? urgência? fase?) sem chamar LLM denso por frase.
- Acompanhar um log que cresce (watchdog, guard, sessão) e decidir
  escalação só quando a probabilidade REALMENTE cruza o limiar.
- Reagir a digitação/streaming de usuário (canvas, editor) com propostas
  atualizadas — como o caso clínico do LinkedIn (18 atualizações numa nota).
- Qualquer pipeline append-only onde a decisão é barata (malha :9198, ms)
  e a ação é cara (humano, LLM denso, tool).

## Os 7 invariantes (o resto era demo — foi descartado na autofagia)

1. **Janela deslizante em tokens** — a decisão lê só os últimos
   `window_tokens` do stream; o passado fora da janela não vota.
2. **Coalescing** — a malha só é chamada quando a janela ganhou
   `>= slide_tokens` novos E passou `debounce_ms` desde a última consulta.
   Tokens suprimidos ficam pendentes (nada se perde, nada se repete).
3. **Histerese anti-oscilação** — transição de estado só quando a
   probabilidade cruza θ±δ: soa em `p >= θ+δ`, silencia em `p <= θ-δ`.
   Oscilar 0.96/0.94 dentro da banda morta não transita.
4. **Decisão = proposta** — o evento sai com `acao: "propor"`. O motor
   NUNCA executa ação; quem consome a fila decide (ou pergunta ao humano).
5. **Evidência pinada** — o evento carrega `evidencia_trecho`
   (≤200 chars do fim da janela): a decisão nunca viaja sem a fonte.
6. **Fail-closed offline** — malha morta/resposta incompleta =>
   `offline_skips++`, zero evento, zero invenção, zero traceback.
7. **Determinismo auditável** — mesmo stream + stubs => mesmos eventos
   (ts é wall-clock, fora do contrato); contadores nunca resetam.

## Como usar

```bash
# stream de arquivo (1 chunk por linha) -> eventos JSONL no stdout
python3 ~/.config/opencode/skills/decisao-continua/mecanica.py --stream call.txt

# stream do stdin
tail -f sessao.log | python3 .../decisao-continua/mecanica.py --janela 800

# bateria offline determinística (stubs + url morta; nunca toca a malha real)
python3 .../decisao-continua/mecanica.py --selftest
```

```python
import sys; sys.path.insert(0, "skills/decisao-continua")
from mecanica import Loop

loop = Loop(window_tokens=1200, slide_tokens=300, debounce_ms=1500,
            hysteresis=0.05, templates=[{
                "template": "watchdog.urgency",
                "questions": {"urgente": {"type": "noul",
                                          "instructions": "Requer acao humana imediata?"}},
                "threshold": 0.90}])
for chunk in transcrição_da_call:      # append-only
    ev = loop.feed(chunk)              # primeiro evento do disparo | None
    if ev:
        mostrar_proposta(ev)           # consumidor decide — nunca o motor
print(loop.snapshot())                 # contadores + estados + exit_status
```

## Contrato de saída

Evento (JSONL, um por linha):

```json
{"seq": 1, "ts": "2026-09-25T14:03:22.481", "template": "watchdog.urgency",
 "decisao": "notificar", "prob": 0.96, "evidencia_trecho": "...<=200 chars...",
 "acao": "propor"}
```

Snapshot (auditoria; resumo do CLI vai no stderr):

```yaml
decisao_continua:
  skill: "decisao-continua"
  counters: {feed_calls, malha_calls, transicoes, suppressed_debounce,
             suppressed_histerese, offline_skips}
  estados: {template: neutro|proposto}
  eventos: n
  exit_status: ok|failed   # failed = invariante de sanidade quebrada
```

## Integração — jev-mesh e sombra (R103)

O loop **consulta** a malha (`POST $JEV_MESH_URL`, default
`http://127.0.0.1:9198/v1/decisions`) com as `questions` do template —
uma lâmina por template, como `mesh.py`. Templates usados por esta skill
ficam **em sombra por padrão**: promoção a validado é da régua W2/R103
(n ≥ amostras, acurácia, revisão humana) — nunca desta skill. Thresholds
são **settings da aplicação** (vêm do custo do erro, não são default
sagrado): risco alto => θ alto; card de demo => θ baixo (Felipe usou 0.6;
a casa usa 0.90 + δ=0.05 para escalação).

## Anti-padrões

- Decidir a cada chunk sem coalescing — queima a malha e a paciência.
- Oscilar com a probabilidade: sem banda morta θ±δ, o estado pisca.
- Executar ação a partir da decisão — decisão é proposta, sempre.
- Inventar decisão offline — fail-closed: skip contabilizado, evento nenhum.
- Confiança como permissão: "a probabilidade informa o branch; não vira
  permissão silenciosa" (Laya) — muito menos para ação irreversível.
- Reset de contadores para "melhorar" a razão chamadas/atualizações.
- Chamar LLM denso no lugar da malha para decisão de ms.
- Evidência sem pinar: decisão sem trecho-fonte é alucinação com sotaque.

## Referências (fontes da forja)

- Felipe Tâmbara — "Criei um Sistema com o JEV que Quebra Objeção em Tempo
  Real (Testei Numa Call Real)": https://www.youtube.com/watch?v=lxrbByIiRg8
  (transcrição: /tmp/opencode/r14-transcricoes/lxrbByIiRg8.pt.vtt — fonte primária)
- Maziyar Panahi (LinkedIn, 2026-09-22) — OpenMed+Jev: canvas 18x, rotas
  propostas, evidência pinada (post; URL não capturada no destilado —
  ver /tmp/opencode/r14-transcricoes/src-linkedin-maziyar.md)
- aiidelist — "What is Laya-MLX": https://aiidelist.com/blog/what-is-laya-mlx
- Hugging Face — convaiinnovations (laya/laya-multilingual/typed-decisions):
  https://huggingface.co/convaiinnovations
- Bilibili (título apenas, UNVERIFIED): https://www.bilibili.com/video/BV1CZe86yEst
- Medium (bloqueado 403, UNVERIFIED):
  https://medium.com/data-science-in-your-pocket/laya-bye-bye-typescript-jev-ai-bdefd25149e0

## Quarteto R77

`SKILL.md` (doutrina) · `conceito.md` (ontologia + decompilação das fontes +
checagem R8) · `mecanica.md`+`mecanica.py` (motor, stdlib pura) ·
`gabarito.json` (contrato allow/deny). Testes:
`tests/test_decisao_continua.py` (coalescing, debounce, histerese, evidência,
fail-closed, idempotência, contadores, contrato, CLI, higiene).
