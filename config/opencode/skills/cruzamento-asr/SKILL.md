---
name: cruzamento-asr
description: "Cruzamento ASR↔vault — corrige transcrições de QUALQUER ASR com glossário do vault (edit-distance d≤1, blocklist PT/EN 627+, language-gate, termo_nao_resolvido GBNF). Gatilhos: corrigir transcrição, termo técnico perdido, parakeet perde termo, comfy ui, vi ram, lorá."
version: "1.3.0"
tags: [transcricao, asr, glossario, edit-distance, R28, R81, R85, R94, forja9, forjaR1, cruzamento-asr]
origin: "newsletter-10-forjas-2026-09-29 (emenda: ranking forja do dia 2026-09-30, R1)"
date: "2026-09-30"
---

# cruzamento-asr — glossário-vault pós-ASR

**Categoria R75**: transcrição · **Origem**: forja própria (newsletter semanal 22–29/set, proposta 9)
**Fundamento empírico (gap medido)**: Parakeet Redux ONNX roda a **14× tempo real** em CPU,
mas perde termo técnico — `comfyui` e `vram` **0/12** contra Whisper **11/12** — e a fila tem
**333+ vídeos ComfyUI**. Decisão da semana: Whisper canônico, Parakeet índice temporal; o gap
de termos ficou **sem patch**. Esta skill É o patch: corrige a saída de **qualquer** ASR com o
glossário extraído do **próprio vault** — não troca backend, não re-renderiza nada.

## Contrato falsificável (newsletter, exato)

Fixture com 10 termos corrompidos (`comfy ui`, `vi ram`, `lorá`…) ⇒ acerto de `comfyui`
sobe **0→≥8** SEM regredir palavras comuns (diff das não-técnicas vazio).
**Medido em `tests/test_glossario.py` (2026-09-30, run real)**: FIXTURE_A alvos `0→10`
(comfyui `0→8`), FIXTURE_B (6 termos distintos) `0→6`, **regressões=0** nos dois,
rebuild byte-idêntico, relatório rejeita campo extra no mecanica.py.

## Garantias (fix de produção 2026-09-30 — falsificação empírica)

**O claim "blocklist PT/EN ~233 nunca é fonte nem alvo" foi FALSIFICADO** por duas
auditorias independentes sobre pares reais .txt×corrigido.txt do pipeline
granmestre-audit — o corretor era **NET-NEGATIVO**:

- `aprendizados/2026-09-30_gm-Hhey8XwowEA.md` (Delta 2): 75 substituições, ~75%
  degradações — timestamps `1106.60`→`R106.60` (dígito casado com ID de regra do
  vault), `pull request`→`Full request` ×14, `Em 10 minutos`→`E-010 minutos`,
  `decisões`→`decisoes` (typo de path do vault imposto sobre PT correto),
  `de novo`→`LENOVO`, `horas`→`LoRAs`.
- `aprendizados/2026-09-30_gm-hFjJ_woQ9Q8.md` (D5): `fácil`→FAIL, `grupo`→GRPO,
  `site`→LITE — GRPO e FAIL são termos reais do glossário da casa; a regra de
  proximidade colidiu com palavras PT comuns.

**Fix (5 guardas, TDD — `tests/test_regressao_golden.py`, 8 testes)**: G1 dígito
(origem OU alvo com dígito nunca substitui), G2 caixa (alvo all-caps só a casamento
exato), G3 blocklist engordada com as formas medidas + alvos palavra-comum fora do
índice, G4 abstenção fold×acento, G5 métrica `regressoes_estimadas` no relatório
(transparência R29 — estimativa, não gate; falso-positivo documentado: `vi ram`→VRAM
conta 1 porque `vi` é PT comum).

**Medido nos 3 pares reais (Hhey8XwowEA, hFjJ_woQ9Q8, I32Hy4AH_Bs), antes→depois**:
`114 substituições (93 regressões + 21 correções)` → `21 substituições (0 regressões
+ 21 correções)` — **100% das regressões mortas, 100% das correções preservadas**
(`Grock`→Grok ×7, `SARS`→SaaS, `Open Code`→opencode, `open spec`→OpenSpec,
`Spect Driven`→spec-driven, `Flash`→DFlash, `System On`→System-One, `open source`→
open-source). Casos-guia vivos: `lorá`→LoRA, `comfy ui`→ComfyUI, `vi ram`→VRAM,
`quen`→Qwen. Cache de glossário em VERSÃO 2 (caches V1 com canonical venenoso são
reconstruídos na hora).

**Limitações residuais (honestidade)**: recall gaps do Delta 3 parcialmente
abertos seguem: `Kleiner` (d=2 de GLiNER — além da allowlist d=1; sinalizado
no `termo_nao_resolvido` com alvo_sugerido), `Gemnai` (d=2 de Gemini, idem),
`13.0`→`Wan 3.0` (dígito — G1 intocável por princípio; o ground truth do
título não vence o guard de número); `LIAD`→`Load` (empate d=1 com 'lead' —
o corretor não é vidente, escolheu o alvo técnico; sinalizável no detector);
'olha'/'brasil'/'release' aparecem no `termo_nao_resolvido` como
falso-positivos de repetição — a lista é SUSPEITA p/ revisão
(claim_sem_evidencia), não veredito; chaves genuinamente ambíguas do vault
(`evidencia`×635 vs `evidência`×465) abstêm — o corretor cala onde o próprio
vault não tem grafia canônica.

## Garantias v1.2.0 (language-gate — EN sangrava, fix de produção 2026-09-30)

**A guarda PT funcionou, mas EN sangrava** — três notas de auditoria independentes
mediram o V2 corrompendo transcripts INGLESES ao vivo, com 4 mecanismos que os
guardas G1-G5 não cobriam:

- `aprendizados/2026-09-30_gm-tV4VJpnXbPs.md` (Delta 1): re-run V2 AO VIVO =
  **15 regressões em 16 substituições** — merges de function words EN
  (`run it`→RunID×4, `so we`→sobe, `to be`→sobe, `an AI`→ANSI, `now as`→novas)
  e proximidade sobre comuns EN (`show`→Shot, `Okay`→CKay, `window`→Windows,
  `typed`→Type-C); `regressoes_estimadas` contou **6 de ~15** (métrica cega
  p/ EN).
- `aprendizados/2026-09-30_gm-2HZOBs4sJlQ.md` (Delta 1): merge path vivo
  pós-fix G1-G5 num EN real — `do it`→dois×9, `add it`/`and it`→audit×9,
  `so it`→SORT×11, CKay×10, Shot×13, OSes×3, sobe×23; veredito: "blocklist-última
  é whack-a-mole (3ª leva medida)" ⇒ language-gate ESTRUTURAL.
- `aprendizados/2026-09-30_gm-vvHkFbjJf8A.md` (D6): **glossário envenenado** —
  canonicals `MUCHO`/`ImageN`/`OSes` colhidos de transcritos corrompidos citados
  em notas (loop auto-reforçante: ASR erra → nota ingere → glossário canoniza →
  corretor reescreve texto limpo); e o caso-alvo-PT-em-texto-EN: `camera`→`câmera`
  ×5 (normaliza d=0, PT-ização invisível aos guardas V2).

**Fix V3 (4 guardas, TDD — `tests/test_language_gate.py`, 16 testes)**:

| Guarda | Mecanismo | Medido nos 4 reais |
|---|---|---|
| **L1 language-gate** | detector de idioma por marcadores PT vs EN (threshold documentado: ≥16 hits e ≥10× o outro; curto/misto ⇒ `inseguro` ⇒ modo PT-conservador). EN ⇒ ULTRA-CONSERVADOR: só casamento EXATO casefold (normaliza + merge d=0), edit-distance JAMAIS, alvo grafia PT/ES JAMAIS | tV4: 17→1 subs (15 regressões→0) · 2HZO: 144→24 (120→0) · vvHk: 46→16 (30→0) |
| **L2 fonte-limpa** | rebuild EXCLUI transcritos (partes `pipeline`/`transcritos`, `*transcricao*`, `*.corrigido.txt`) e PURGA canonicals lixo (`MUCHO`/`ImageN`/`OSes`/`CKay`/`confyui`) do cache V3 — glossário NÃO se alimenta de ASR | 5 chaves venenosas AUSENTES do cache reconstruído (2979 termos) |
| **L3 métrica bilingue** | blocklist engordada: function words EN medidos (it/we/an/be/run/need/most/show/okay/window/typed/ones/uses/club/add/feel/face/life/probably/images/edit...) + PT comuns canonizados por caixa-alta de diffs (sobe/dois/novas/morto) — nunca fonte nem alvo; `regressoes_estimadas` conta PT+EN | 'run id'→RunID agora CONTA ('run' EN); 2HZO: estimadas 72→1 (a 1 = falso-positivo 'ai' documentado) |
| **L4 veredito** | relatório ganha `idioma_detectado` (pt|en|inseguro) + `modo` (pt|en) — mecanica.py e schema.gbnf em paridade (quarteto R85) | 4/4 arquivos reais reportam idioma correto |

**Casos-guia preservados (medidos)**: PT segue com `lorá`→LoRA, `comfy ui`→ComfyUI,
`vi ram`→VRAM, `quen`→Qwen, `Grock`→Grok×7, `Open Code`→opencode×4,
`open spec`→OpenSpec×2, `Flash`→DFlash (Hhey8XwowEA re-run: 22 subs IDÊNTICAS
ao pré-fix). EN mantém merges EXATOS legítimos: `web mcp`→WebMCP×18,
`browser use`→browser-use×2, `read-only hint`→readOnlyHint, `comfy UI`→ComfyUI,
`linked in`→LinkedIn, `set up`→setup.

**Custo do ultra-conservadorismo (recall loss documentado)**: em texto EN morrem
TODAS as correções por edit-distance — incluindo legítimas como
`keggle`→Kaggle, `Grock`→Grok, `Comf UI`→ComfyUI (d=1). Decisão consciente:
nos EN reais a razão regressão/benefício do edit-distance era 15/1 — precisão
sobre recall; garbles EN d≥1 ficam para o candidato `titles.tsv` (D7 de
gm-vvHkFbjJf8A) ou para o `termo_nao_resolvido` tipado.

## Garantias v1.3.0 (FORJA R1 — emenda: a V1.2 zerou o recall técnico EN)

**A lacuna V1.2, medida no dia (3 notas independentes)**: o language-gate
funcionou DEMAIS — texto EN ⇒ zero edit-distance ⇒ **zero recall técnico no
corpus onde vivem os vídeos técnicos da casa**. Evidência: `b4-4E1zzxORhWo`
D7 previu (e o run confirmou) 0/5 correções de `Liner`×3/`Guiner`×1/`Kleiner`
×1→GLiNER num vídeo CUJO TEMA é GLiNER; o `titles.tsv` (ground truth de
proper nouns declarado antes do download) nunca teve consumer (`C Dance` ficou
`CDance` ×12 — garble CANONIZADO, gm-vvHkFbjJf8A D7); e o corretor silenciava
sobre garble não-casado, que o downstream citava como fato (R29 corroído na
raiz — Delta 3 de gm-Hhey8XwowEA).

**Fix V1.3 (3 entregas + 4 guardas, TDD — `tests/test_v13_titles_allowlist.py`,
12 testes; suite total 41/41)**:

| Entrega | Mecanismo | Medido nos arquivos reais |
|---|---|---|
| **A1 allowlist técnica (EN)** | edit-distance d=1 volta no modo EN SÓ para alvos casefold-exatos da lista `gliner/comfyui/grok/kaggle/gemini/seedance` (entrada = garble medido ou recall-loss documentado; `qwen`/`minimax` VETADOS por colisão: 'Owen'/'minima' a d=1 — R79, nada especulativo) | 4E1zzxORhWo: **GLiNER 4/5** (Liner×3+Guiner×1; Kleiner d=2 fica honesto); `run it`→RunID, `add it`→audit, `so we`→sobe, `problem is`→PROBLEMS SEGUEM mortos |
| **A2 pass titles.tsv** | `titles.tsv` ao lado do transcrito (id↔título) injeta proper nouns do título DO PRÓPRIO vídeo no glossário efêmero daquela correção; op **`titulo` d≤3** com gates (dígito G1, blocklist, caixa-interna p/ token único — `CDance`; bigrama `C Dance`/`Confi UI`; casamento único; `cdance`→`seedance` = d=3: o ASR OUVIU 'See dance') | vvHkFbjJf8A L2: **"This one is Seedance 2.5 and this one is 13.0."** — 12× titulo→Seedance + 4× titulo→ComfyUI + 2× merge→ComfyUI; `13.0` intocado (G1); ligação no campo `titulo_fonte` |
| **A3 termo_nao_resolvido[]** | saída tipada GBNF `{linha, segmento, motivo: quase_termo\|maiusculo_desconhecido\|repetido_desconhecido, ocorrencias, alvo_sugerido}` — o corretor SINALIZA o que não casou (cap 40 documentado; quase_termo = d≤1 de canonical técnico; maiusculo = ASR capitaliza o que acha proper noun) | Hhey8XwowEA: **40 segmentos** com os garbles do Delta 3 presentes (Selício, PSIC×3, DPSIC, brand×17, Colders, Baronil, Trilês, Fremio); aprendiz consome como claim_sem_evidencia |

**Guardas novos (medição nos goldens PT com o cache V5 inchado pelas notas do
dia — o glossário cresceu e expôs 4 classes novas)**: merge com **function
word PT na 1ª metade** morto (`sem rush da vida`→SemRush, hFjJ L67); merge
com **1-letra artigo/conjunção blocklistada** morto em qualquer d
(`Agent e`→agente, L9k L4 — `k sampler`→KSampler segue vivo: 'k' não é
blocklist); **canonical minúsculo não engole stopword em d≥1**
(`vou ter`→router, Hhey L206); **desempate por grafia do CANONICAL**
(`Liner`→GLiNER vence 'linear' — falso-acrônimo por ênfase ALL-CAPS de nota);
**purge L2 engordado**: `CDance`/`DPSIC`/`PSIC` (garbles de Seedance/DeepSeek
canonizados por notas que citavam transcritos) + `deUA` (lixo histórico
remedido); **blocklist engordada**: `cola`/`veta`/`pega`/`spark` (verbo PT
rapaceado + outro produto). Resultado: **regressoes_estimadas=0 nos 3
goldens PT** (Hhey chegou a 4 com o cache novo antes dos guardas).

**Cache V5** (rebuild automático de caches V3/V4 stale): 3284 termos,
`cdance`/`dpsic`/`psic`/`deua` AUSENTES. **schema.gbnf V1.3 compila INTEIRO
no mini-compilador Thompson-NFA da casa** (a regra `string` da V1.2
`"\\" .` era incompatível — corrigida para `"\\" [ -~]`; achado pré-existente
descoberto na verificação R85).

## As 3 operações (ordem de aplicação por linha) e seus 10 guardas

| # | Op | Exemplo | Guardas (nunca corrige demais) |
|---|---|---|---|
| 1 | **merge** — 2 tokens adjacentes cuja concatenação normalizada fica a d≤1 de um termo | `comfy ui`→ComfyUI, `vi ram`→VRAM, `k sampler`→KSampler | bloqueia se ambos tokens são palavras comuns curtas (≤3 chars); d=1 com token de 1 letra (protege `o comfy`); alvo genérico (`termo`) exige concatenação EXATA e nenhuma metade stopword (`log do`→logo NUNCA); alvo técnico com troca de 1 DÍGITO = outro produto (`RTX 5060`→RTX5090 NUNCA); **G1**: metade ou alvo com dígito nunca (`Em 10`→E-010, `de 20`→D820 medidos e mortos) |
| 2 | **normaliza** — token já É o termo, com acento/hífen errado | `lorá`→LoRA, `comfy-ui`→ComfyUI | diferença só de caixa NÃO é tocada (`comfyui` fica como está); chave <3 chars e blocklist nunca; **G1**: token numérico (timestamp/quantidade) é intocável |
| 3 | **proximidade** — token a distância EXATAMENTE 1 de um termo | `quen`→Qwen | ambos ≥4 chars, nem fonte nem alvo são palavras comuns, alvo com grafia técnica (≥1 maiúscula) — mata `travar`→tratar, `salva`→salvar; **G1**: dígito na fonte ou no alvo nunca (`1106`→R106, `1007`→100K, `1251`→125B medidos e mortos); **G2**: alvo CAIXA-ALTA pura exige casamento EXATO pós strip de acentos — `grupo`≠GRPO, `fácil`≠FAIL, `importantes`≠IMPORTANTE, `Rive`≠RIFE, `DPSIC`≠PSIC mortos; `lorá`→LoRA (d=0) e `quen`→Qwen (alvo não-all-caps) preservados; **L1**: OP MORTA em texto EN (edit-distance JAMAIS no modo ultra-conservador) |

**Modo por idioma (L1, V1.2)**: o relatório declara `idioma_detectado`
(pt|en|inseguro) e `modo` aplicado. EN ⇒ só casamento EXATO casefold: as ops
merge e normaliza ficam, mas merge exige concatenação d=0 (`comfy ui`→ComfyUI
e `web mcp`→WebMCP seguem vivos; `run it`→RunID, `do it`→dois, `add it`→audit
morrem) e alvo de grafia PT/ES (acentuado sem caixa técnica) nunca
(`camera`→`câmera` morto); proximidade desliga inteira. PT/inseguro ⇒ as 3 ops
com os guardas acima.

Alvos nunca-indexados (higiene do índice, vale até para cache V1 stale): canonical
palavra-comum da blocklist (`acao`/`fase`/`Full`/`IMPORTANTE`/`rápido`/`Esqueça`/`Banana`/
`Guide`/`jamais`/`melhores`), canonical com dígito (`R106`/`E-011`/`L2VA`/`D820`) e
canonical dessincronizado da chave. Chave cujo canonical vencedor é ASCII-fold
minúsculo com forma acentuada concorrente (`decisoes`×67 vs `decisões`×60;
`limite`×46 vs `límite`×1) é AMBÍGUA: **abstém** — nunca desacentua PT correto
(`decisões`→`decisoes` ×6 medido), nunca impõe typo alheio (`limite`→`límite`).

Empate técnico: acrônimo (VRAM/GGUF) e nó ComfyUI (KSampler) vencem termo genérico
minúsculo — evita que verbo PT casual rapace um merge técnico.

## Uso (CLI standalone)

```bash
# corrigir uma transcrição => .corrigido.txt + .diff na mesma pasta, log antes→depois no stderr
python3 tooling/glossario.py corrigir transcricao.txt
python3 tooling/glossario.py corrigir transcricao.txt --json   # relatório estrito (mecanica.py)
# (re)construir o glossário do vault — determinístico byte-a-byte, cache por sha256
python3 tooling/glossario.py build   # => tooling/glossario.json
```

Transcrições ASR são **excluídas das fontes** do glossário (L2 fonte-limpa, V1.2):
são a ENTRADA da ferramenta, não referência — medido no run real: lixo de ASR
canônizado (`deUA`, `CIVAI`) corrigia prosa PARA DENTRO do lixo; e em 2026-09-30
o envenenamento voltou por citações de transcritos corrompidos em notas
(`MUCHO`/`ImageN`/`OSes` canonizados — gm-vvHkFbjJf8A D6). O source-filter agora
exclui por PATH (partes `pipeline`/`transcritos`, nomes `*transcricao*`/
`*transcrito*`, `*.corrigido.txt`, `*.diff`) E por CONTEÚDO (purge de
`POISON_CANONICALS` medidos: MUCHO/ImageN/OSes/CKay/confyui) — o cache V3
nasce limpo de qualquer glob.

## Quarteto (R85) + testes

| Arquivo | Papel |
|---|---|
| `tooling/glossario.py` | CLI build/corrigir; glossário do vault (cache V5) + 4 operações com guardas (G1-G5 + L1-L4 + V1.3: allowlist EN, pass titles.tsv, PT_FUNCTION_MERGE, purge estendido) + detector de idioma + detector termo_nao_resolvido |
| `mecanica.py` | Relatório pydantic ESTRICTO (extra=forbid; distância 0-1 nas ops clássicas, ≤3 só na op 'titulo'; TermoNaoResolvido tipado; idioma_detectado/modo/titulo_fonte) |
| `gabarito.json` | Defaults, allow/deny e o gabarito dos contratos falsificáveis medidos (v1.0+v1.2+v1.3) |
| `schema.gbnf` | Espelho GBNF do relatório (R81/R82 — compila no mini-compilador Thompson-NFA da casa; termo_nao_resolvido + titulo_fonte + op titulo) |
| `tests/test_glossario.py` | Teste falsificável: fixtures A/B + determinismo + mecanica estrito |
| `tests/test_regressao_golden.py` | Regressões medidas (fix G1-G5): guardas + golden real dos 3 pares PT do granmestre-audit |
| `tests/test_language_gate.py` | V1.2: detector de idioma nos 6 transcripts reais, golden EN, purge do cache, source-filter, métrica bilingue, idioma_detectado+modo |
| `tests/test_v13_titles_allowlist.py` | **V1.3 (FORJA R1)**: allowlist EN (GLiNER 4/5 sem reabrir mortos), pass titles.tsv (C Dance→Seedance d=3 + Confi UI→ComfyUI), termo_nao_resolvido ≥10 no Hhey, mecanica/schema paridade d≤3, goldens PT reg_est=0, batch4 real |
| `tooling/patch-transcrever.md` | Registro do diff APLICADO da flag `--glossario` em harness/tooling/transcrever.py (2026-09-30, autorização do dono; caveat: venv parakeet sem pydantic ⇒ fail-open loud) |
| `tooling/glossario.json` | Cache do glossário V5 (rebuild automático se fontes mudarem por sha256; caches V1-V4 com canonicals lixo são reconstruídos na hora) |

## Integração aplicada (2026-09-30)

`harness/tooling/transcrever.py` era config compartilhada — a skill não o
tocava sem aprovação. O dono aprovou a aplicação (modo autônomo, 2º disparo
F6): a flag `--glossario` (pós-transcrição opcional, best-effort: falta do
skill NÃO derruba o batch) foi aplicada do diff validado em
`tooling/patch-transcrever.md` (sha256 depois `a147ef58…1169`; smokes no
registro). Caveat medido: sob o venv do parakeet (sem pydantic) o gate do
mecanica.py quebra LOUD no stderr e a transcrição permanece como está —
fail-open por design.
%%llms-harness: fim%%

---

## [sem-categoria] fotografo
