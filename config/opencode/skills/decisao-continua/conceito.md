---
setor: skills/decisao-continua
tipo: conceito
data: 2026-09-25
pipeline: hefesto-r14 (decompilação → autofagia → helenização → forja)
---

# Conceito — Loop de Decisão Contínua sobre Stream

## Ontologia

| Termo | Definição |
|---|---|
| **stream append-only** | Fonte que só cresce (call transcrita, log, chat). O motor nunca reescreve o passado — só desliza a janela. |
| **janela deslizante** | Últimos `window_tokens` do stream. É o ÚNICO texto que fundamenta a decisão do momento. |
| **coalescing** | Gatilho duplo para consultar a malha: `novos_tokens >= slide_tokens` E `agora - última_consulta >= debounce_ms`. Suprimido por debounce => tokens ficam pendentes. |
| **debounce** | Janela temporal mínima entre consultas (ms). Impede metralhadora de chamadas quando o stream corre rápido. |
| **histerese (θ±δ)** | Banda morta: soa em `p >= θ+δ`, silencia em `p <= θ-δ`. Dentro da banda, nada transita — é o anti-piscar do estado. |
| **decisão tipada** | Valor fechado (choice/noul/score) + probabilidade calibrada, devolvido pela malha :9198 em ms. Não é prosa, não é LLM denso. |
| **proposta** | O evento sai com `acao: "propor"`. O motor nunca executa: quem consome a fila JSONL decide (ou escala ao humano). |
| **evidência pinada** | `evidencia_trecho` (≤200 chars, fim da janela) viaja DENTRO do evento — decisão sem fonte não sai de casa. |
| **fail-closed** | Malha morta/resposta incompleta => `offline_skips++`, zero evento, zero invenção, zero traceback. |
| **sombra (R103)** | Templates consultados por esta skill ficam em sombra por padrão; promoção é da régua W2 (calibrate + revisão humana), nunca do motor. |

## Decomposição do padrão (o que as fontes dizem, citadas)

### 1. Felipe Tâmbara — call real, decisão a cada frase (FONTE PRIMÁRIA)

> arquivo: /tmp/opencode/r14-transcricoes/lxrbByIiRg8.pt.vtt
> URL: https://www.youtube.com/watch?v=lxrbByIiRg8

- "Ele não te responde, ele apenas decide." (00:01:56) — decisão tipada,
  não geração.
- "A cada frase do cliente, uma chamada só ao JV, com quatro perguntas em
  paralelo. Tem objeção? Qual é a objeção? Diagnóstico de dor? Fase da call?"
  (00:11:44) — **cadência por unidade de sentido** (frase), **uma** chamada
  com perguntas batch.
- "Mostrar o card se tem objeção, se for pelo menos 0,6 de confiança."
  (00:11:52) — **threshold é setting da aplicação**, regra no código.
- "O Jev não escreve nada, ele só decide qual objeção é; o texto do argumento
  é meu." (00:11:21) — **decisão=proposta**: o conteúdo é humano, o motor
  só aponta.
- "Em menos de um segundo já apareceu aqui a quebra de objeção de Tá caro."
  (00:14:52) — latência de ms; o humano nem terminou de falar.
- "20 decisões... dá um custo de basicamente 0,008 [USD]." (00:09:34) —
  decisão contínua só é viável porque é barata.
- "Você poderia colocar para o JV só agir em etapas de fechamento..."
  (00:09:54) — **gating por fase**: nem todo segmento do stream merece consulta.

### 2. Maziyar Panahi (LinkedIn) — canvas que decide enquanto digita

> arquivo: /tmp/opencode/r14-transcricoes/src-linkedin-maziyar.md
> URL: post LinkedIn 2026-09-22 (URL não capturada no destilado)

- "Canvas atualizou 18x durante a digitação de 1 nota sintética" — decisão
  contínua sobre stream de digitação, não por turno.
- "Rotas ficaram PROPOSTAS; thresholds são settings da aplicação;
  evidência-fonte pinada ao lado de cada rota; nenhuma tool clínica rodou" —
  os 4 invariantes de segurança do padrão, num caso real de risco alto.
- Pipeline: extração local (privada) → decisão (só o protegido) — o que
  sai da borda é o mínimo necessário para julgar.

### 3. aiidelist/Laya-MLX — a régua dos thresholds

> arquivo: /tmp/opencode/r14-transcricoes/src-aiidelist-laya-mlx.md
> URL: https://aiidelist.com/blog/what-is-laya-mlx

- "Use modelos para julgamento semântico. Use código para computação exata."
- "A probabilidade informa o branch; não vira permissão silenciosa."
- "Thresholds vêm do custo real de erro, não são default" (>=0.90 automatiza,
  0.60-0.90 LLM mais forte, <0.60 revisão manual) — θ é político, δ é a
  banda morta que impede o estado de piscar na fronteira.
- Perf knobs: batch/cache_prompts — no nosso caso, o coalescing É o batching:
  acumula slide_tokens antes de gastar uma chamada.

### 4. Hugging Face — convaiinnovations (o motor da casa)

> arquivo: /tmp/opencode/r14-transcricoes/src-hf-convaiinnovations.md
> URL: https://huggingface.co/convaiinnovations

- Nosso :9198 foi buildado de `laya-multilingual` (2026-09-22) — a malha
  que este loop consulta é exatamente a família Laya/Jev dos artigos.
- Upstream atualizou 2026-09-24: rebuild pega revisão nova (nota de drift,
  não de bloqueio).

### 5. Bilibili / Medium / YouTube restantes — UNVERIFIED

> arquivos: src-bilibili.md, src-medium-blocked.md, src-youtube-metadata.md

- Bilibili (BV1CZe86yEst): só título — "cockpit de decisão empresarial,
  análise em 30 segundos" (UNVERIFIED, mas o sinal de adoção CN bate com o
  padrão: dashboard de decisão sobre API compatível).
- Medium: bloqueado 403 — tese "Laya torna Jev dispensável" pelo título,
  sem conteúdo (UNVERIFIED).
- YouTube: 3 transcrições bloqueadas 429×4 (David Ondrej, ViktorKav, Ray
  Codes) — só títulos, nada inferido além deles.

## Autofagia — o que foi descartado vs. preservado

| Descartado (específico-de-demo) | Preservado (invariante) |
|---|---|
| UI clínica, canvas web, cards visuais | Evento JSONL tipado consumível por qualquer UI |
| Google Meet, Chrome, Web Speech API, 2 canais | Stream append-only genérico: `feed(chunk)` |
| Objeções de venda ("tá caro", "vou pensar") | Templates da casa (watchdog.urgency etc.) |
| OpenRouter/API key/USD por decisão | Malha local :9198 (CPU-only, R$ 0,0000) |
| "A cada frase" como cadência fixa | Coalescing parametrizável (slide_tokens + debounce_ms) |
| Threshold 0.6 hardcoded do card | θ por template, setting da aplicação |
| Agir só em etapas de vendas | Gating genérico: quem consome a fila filtra |

## Checagem R8 (catálogo primeiro — dedupe, 2026-09-25)

`ls {{HOME}}/.config/opencode/skills/` (150+ skills) — **NÃO existe**
skill de decisão contínua/streaming. Vizinhas mais próximas, nenhuma cobre
o loop sobre stream:

- **jev-mesh**: consulta PONTUAL (1 chamada = 1 decisão); sem janela
  deslizante, sem coalescing, sem histerese, sem loop.
- **modo-jev**: COMO consultar (leitura de logits, System-1); não QUANDO
  consultar num stream que cresce.
- **roteador-hibrido**: roteia a ENTRADA de um turno (L0/L0.5); não decide
  continuamente sobre um fluxo append-only.
- **sdd**: condensa fluxos em tempo real; não emite decisão tipada com
  histerese nem evidência pinada por evento.

**Veredito R8: GAP real. Construir (não duplicar).**

## Helenização — termos da casa

- **malha** = JEV :9198 (`POST $JEV_MESH_URL`), mesma interface de mesh.py.
- **sombra R103** = templates usados ficam em sombra; promoção é humana.
- **quarteto R77** = SKILL.md + conceito.md + mecanica.md/.py + gabarito.json.
- **fail-closed** = mesma doutrina do golden_eval (offline => correct:null,
  aqui offline => evento nenhum).
- **determinismo** = mesma régua do dev-loop: contadores nunca resetam,
  snapshot auditável, ts fora do contrato de idempotência (precedente
  golden_eval: wall-clock não faz parte do contrato).
